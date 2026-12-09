"""TQ Worker 子进程"""
import logging
import multiprocessing as mp
import queue
import sys
import time
from dataclasses import dataclass
from typing import Any

from .tq.wrapper import FATAL_ERROR_ID, TqFatalError, TqWrapper


#: worker 因上游 ErrorId=20（会话失效）退出时使用的退出码。
#: 父进程据此区分"TQ 会话失效"与普通崩溃，给在途任务更准确的提示。
TQ_FATAL_EXIT_CODE = 20


@dataclass
class Task:
    id: int
    method: str
    args: tuple
    kwargs: dict

@dataclass
class Result:
    id: int
    worker_id: int
    success: bool
    data: Any = None
    error: str = ""


class _WorkerLogHandler(logging.Handler):
    """把 worker 的日志记录送到父进程。

    由父进程统一写入主日志文件，避免多个子进程并发写同一个文件造成日志交错/丢行。
    """

    def __init__(self, log_queue: "mp.Queue"):
        super().__init__(logging.DEBUG)
        self.log_queue = log_queue

    def emit(self, record: logging.LogRecord):
        try:
            self.log_queue.put(
                (record.levelno, "[W-%d] %s" % (record.process, record.getMessage()))
            )
        except Exception:
            pass


class TqWorker(mp.Process):
    def __init__(self, worker_id: int, dll_path: str, task_queue: mp.Queue, result_queue: mp.Queue,
                 init_queue: "mp.Queue | None" = None, log_queue: "mp.Queue | None" = None,
                 log_level: str = "INFO"):
        super().__init__()
        self.worker_id = worker_id
        self.dll_path = dll_path
        self.task_queue = task_queue
        self.result_queue = result_queue
        # 初始化状态上报通道：父进程据此判断 TQ 连接是否真的建立成功
        self.init_queue = init_queue
        # 日志上报通道：父进程据此把 worker 日志写进主日志文件
        self.log_queue = log_queue
        self.log_level = log_level
        self.tq: TqWrapper | None = None

    def _report_init(self, ok: bool, message: str):
        """向父进程上报 TQ 初始化结果"""
        if self.init_queue is None:
            return
        try:
            self.init_queue.put((self.worker_id, bool(ok), str(message)))
        except Exception:
            pass

    def run(self):
        logger = logging.getLogger("tdx")
        for h in list(logger.handlers):
            logger.removeHandler(h)
        if self.log_queue is not None:
            # F: 日志交给父进程统一写入主日志文件
            logger.addHandler(_WorkerLogHandler(self.log_queue))
        else:
            h = logging.StreamHandler(sys.stderr)
            h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] [W-%(process)d] %(message)s", datefmt="%H:%M:%S"))
            logger.addHandler(h)
        logger.setLevel(getattr(logging, str(self.log_level).upper(), logging.INFO))
        logger.propagate = False

        self.tq = TqWrapper(self.dll_path)
        try:
            init_result = self.tq.initialize()
            if init_result.get("ErrorId") != "0":
                logger.error("Worker-%d initialize failed: %s", self.worker_id, init_result.get("Error"))
                self._report_init(False, init_result.get("Error") or "初始化失败")
                self.result_queue.put(Result(
                    id=-1, worker_id=self.worker_id, success=False, error=f"初始化失败: {init_result.get('Error')}"
                ))
                return
            logger.info("Worker-%d initialize success (run_id=%s)", self.worker_id, init_result.get("run_id"))
            self._report_init(True, f"run_id={init_result.get('run_id')}")
        except Exception as e:
            logger.error("Worker-%d DLL load failed: %s", self.worker_id, e)
            self._report_init(False, f"DLL加载失败: {e}")
            self.result_queue.put(Result(id=-1, worker_id=self.worker_id, success=False, error=f"DLL加载失败: {e}"))
            return

        # 预热 + 重试：与 Node health check 对齐，多次 InitConnect 直到数据可用
        for attempt in range(5):
            try:
                # 显式短超时：TQ 挂死时默认 60s 的 DLL 超时会把这个 worker 拖住好几分钟，
                # 远超池的 init 等待时间（20s），不如快速失败让池重新拉起。
                r = self.tq.get_market_data("000001.SH", "", "", "1d", count=1, timeout=10000)
                ok = r.get("ErrorId") == "0"
                # 额外预热交易日历（Node health check 也调用 getTradingCalendar）
                if ok:
                    self.tq.get_trading_calendar("SH", "", "", count=1)
                if ok:
                    logger.info("Worker-%d warmup OK on attempt %d", self.worker_id, attempt)
                    break
                logger.warning("Worker-%d warmup attempt %d failed: %s", self.worker_id, attempt, r)
            except Exception as e:
                logger.warning("Worker-%d warmup attempt %d exception: %s", self.worker_id, attempt, e)
            self.tq.reinitialize()
            time.sleep(1)
        else:
            logger.error("Worker-%d warmup failed after 5 attempts", self.worker_id)
            # B: 预热失败说明这个 worker 不可用，退出进程让 pool 重新拉起，
            # 而不是继续用一个连不上 TQ 的 worker 服务请求
            self._report_init(False, "预热失败（5 次尝试均未取到数据）")
            return

        fatal = False
        while True:
            try:
                task = self.task_queue.get(timeout=1)
            except queue.Empty:
                continue
            except Exception as e:
                logger.error("Worker-%d task queue error: %s", self.worker_id, e)
                break

            if task is None:
                break

            logger.debug("Worker-%d 开始处理: %s (task=%d)", self.worker_id, task.method, task.id)
            try:
                data = self._call_method(task.method, task.args, task.kwargs)
                self.result_queue.put(Result(id=task.id, worker_id=self.worker_id, success=True, data=data))
                logger.debug("Worker-%d 完成: %s (task=%d)", self.worker_id, task.method, task.id)
            except TqFatalError as e:
                # 官方语义（tqcenter.py::_json_loads_with_errorid_guard）：ErrorId=20
                # 表示 TQ 会话已失效，官方直接 close() + SystemExit 终止整个程序。
                # 本服务不能让整体自杀（会连带打断其它 worker 的在途请求），
                # 改为：本次调用回一个保留 ErrorId=20 的错误信封 → 关闭连接 →
                # 退出本 worker，由池补一个新 worker（新的 run_id）。
                logger.error("Worker-%d 命中上游 ErrorId=20（会话失效）: %s", self.worker_id, e)
                self.result_queue.put(Result(
                    id=task.id, worker_id=self.worker_id, success=True,
                    data={"ErrorId": FATAL_ERROR_ID, "Error": str(e)},
                ))
                fatal = True
                break
            except KeyboardInterrupt:
                raise
            except SystemExit:
                raise
            except Exception as e:
                logger.error("Worker-%d 处理 %s 失败: %s", self.worker_id, task.method, e)
                self.result_queue.put(Result(id=task.id, worker_id=self.worker_id, success=False, error=str(e)))

        if self.tq:
            try:
                self.tq.close()
            except KeyboardInterrupt:
                raise
            except SystemExit:
                raise
            except Exception as e:
                logger.warning("Worker-%d close error (ignored): %s", self.worker_id, e)

        if fatal:
            # 用退出码告诉父进程：这是"TQ 会话失效"，不是普通崩溃
            raise SystemExit(TQ_FATAL_EXIT_CODE)

    def _call_method(self, method: str, args: tuple, kwargs: dict) -> Any:
        if self.tq is None:
            return {"ErrorId": "-1", "Error": "TQ not initialized"}
        if not hasattr(self.tq, method):
            return {"ErrorId": "-1", "Error": f"Unknown method: {method}"}
        if method == "refresh_cache":
            # ReFreshCacheAll 会让调用进程访问违例退出，放到一次性子进程里跑，
            # 崩了只崩子进程，worker 不会被打死（见 refresh.py）
            from .refresh import refresh_cache_isolated
            market = str(args[0]) if args else "AG"
            force = bool(args[1]) if len(args) > 1 else False
            return refresh_cache_isolated(self.dll_path, self.tq.connection_dir,
                                          market=market, force=force)
        func = getattr(self.tq, method)
        return func(*args, **kwargs)