"""进程池管理"""
import asyncio
import glob
import logging
import multiprocessing as mp
import os
import queue
import threading
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from .config import Config
from .worker import TQ_FATAL_EXIT_CODE, TqWorker, Task


WATCHDOG_INTERVAL = 5          # 存活巡检间隔（秒）
SPAWN_GRACE = 30               # 新建 worker 的宽限期（秒），期内退出视为初始化失败
MAX_CONSECUTIVE_INIT_FAILURES = 3   # 连续初始化失败达到该次数后停止自动补充
SCALE_UP_BACKOFF = 60.0             # 初始化失败后多久不再扩容（客户端可能已拒绝新连接）

#: 常驻读线程的轮询间隔（秒）。读线程阻塞在 mp.Queue.get(timeout=…) 上，
#: 用它来感知"该退出了"，避免往共享队列里塞哨兵（会被 _drain_queue 抢先消费）。
READER_POLL_INTERVAL = 0.2


class QueueBridge:
    """常驻读线程：把 ``mp.Queue`` 的阻塞 get 搬到专用线程，再桥接进事件循环。

    原来是在事件循环里 ``run_in_executor(result_queue.get)``，有两个问题：

    1. 阻塞的 get **占住线程池的线程**直到超时（原先每 0.5s 换一次），
       池的 ``process.join()``、监控的 PowerShell 调用都得排在这些读调用后面；
       核数少的机器上线程池很容易被"永远占着"的读调用占满，
       真正的阻塞活（join 等）只能干等。
    2. 每个结果都要多一次"executor → 事件循环"的往返，徒增延迟。

    改法：一个专用（守护）线程阻塞在 ``mp.Queue.get()`` 上，取到数据后用
    ``loop.call_soon_threadsafe`` 塞进 ``asyncio.Queue``，事件循环侧直接 await。
    线程不来自默认线程池，也不会占用它。
    """

    def __init__(self, mp_queue, name: str):
        self._mp_queue = mp_queue
        self._name = name
        self._loop: asyncio.AbstractEventLoop | None = None
        self._bridge: asyncio.Queue | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self, loop: asyncio.AbstractEventLoop | None = None) -> None:
        """启动读线程（必须在事件循环线程里调用）。

        每次启动都是**新一代**读线程：事件/桥接队列都绑在这代线程上，
        上一代的线程即便没被 join 干净，也只会往它自己那代（已废弃的）
        桥接队列里投递，不会污染新一代。
        """
        if self._thread is not None and self._thread.is_alive() and self._bridge is not None:
            return   # 幂等：这一代还在跑
        # 否则（上一代没被 join 干净）起新一代：上一代的线程会因自己的
        # stop 事件已置位而自行退出，不会和新一代抢同一个桥接队列。
        self._loop = loop or asyncio.get_event_loop()
        self._bridge = asyncio.Queue()
        stop_event = threading.Event()
        bridge = self._bridge
        loop_ref = self._loop
        self._stop = stop_event
        self._thread = threading.Thread(
            target=self._run,
            args=(stop_event, bridge, loop_ref),
            name=f"tdx-{self._name}-reader",
            daemon=True,
        )
        self._thread.start()

    def _run(self, stop_event: threading.Event, bridge: asyncio.Queue,
             loop_ref: asyncio.AbstractEventLoop) -> None:
        while not stop_event.is_set():
            try:
                item = self._mp_queue.get(timeout=READER_POLL_INTERVAL)
            except queue.Empty:
                continue
            except Exception:
                continue
            # 优先投到"当前这一代"的桥接队列：上一代没被 join 干净的线程
            # 不会把数据投进已经被丢弃的旧队列里（否则会丢结果）。
            target = self._bridge or bridge
            if target is None:
                break
            try:
                loop_ref.call_soon_threadsafe(target.put_nowait, item)
            except RuntimeError:
                # 事件循环已关闭 → 没有接收方了，退出读线程
                break

    def stop(self, timeout: float = 2.0) -> None:
        """停止读线程（等待它从阻塞的 get 里醒来）。"""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                # 没 join 干净：让它带着"已废弃"的桥接队列自行退出，
                # 下一代会另起线程，不会共用同一个桥接队列。
                logging.getLogger("tdx").warning(
                    "队列读线程未在 %.1fs 内退出（%s）", timeout, self._name
                )
        self._thread = None
        self._bridge = None
        self._loop = None

    async def get(self):
        """取一条数据；读线程已停止时返回 ``None``。"""
        bridge = self._bridge
        if bridge is None:
            return None
        return await bridge.get()


def _parse_conn_file_pid(filename: str) -> int | None:
    """从 tms_remote_<时间戳>_<pid>_<随机数>.py 中解析属主进程 pid。"""
    parts = filename[:-3].split("_") if filename.endswith(".py") else filename.split("_")
    if len(parts) < 4:
        return None
    try:
        return int(parts[-2])
    except ValueError:
        return None


def _pid_alive(pid: int) -> bool:
    """判断 pid 是否对应一个活着的进程（判断不了时保守认为活着）。"""
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if handle:
                kernel32.CloseHandle(handle)
                return True
            if ctypes.get_last_error() == 5:  # ERROR_ACCESS_DENIED → 进程存在，只是没权限
                return True
            return False
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


class WorkerState(Enum):
    INITIALIZING = "initializing"
    IDLE = "idle"
    BUSY = "busy"
    ERROR = "error"


@dataclass
class WorkerInfo:
    id: int
    process: TqWorker
    state: WorkerState
    # 每个 worker 一条独立任务队列：
    # 共享队列时"任务归属哪个 worker"只是猜测，缩容时的停止哨兵也会被任意 worker 抢走
    task_queue: "mp.Queue | None" = None


class PoolManager:
    def __init__(self, config: Config):
        self.config = config
        self.logger = logging.getLogger("tdx")
        self.workers: dict[int, WorkerInfo] = {}
        self.result_queue: mp.Queue = mp.Queue()
        self.init_queue: mp.Queue = mp.Queue()   # worker 初始化状态上报通道
        self.log_queue: mp.Queue = mp.Queue()     # worker 日志上报通道（父进程统一写日志文件）
        # 三条队列各配一个常驻读线程（阻塞的 get 不再占用默认线程池）
        self._result_reader = QueueBridge(self.result_queue, "result")
        self._init_reader = QueueBridge(self.init_queue, "init")
        self._log_reader = QueueBridge(self.log_queue, "log")
        self.next_worker_id = 0
        self._next_task_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._running = False
        self._reinitializing = False
        self._result_loop_task: asyncio.Task | None = None
        self._scaling_task: asyncio.Task | None = None
        self._watchdog_task: asyncio.Task | None = None
        self._init_watch_task: asyncio.Task | None = None
        self._log_loop_task: asyncio.Task | None = None
        self._log_running = False
        self._spawned_at: dict[int, float] = {}      # worker_id -> 启动时间
        self._consecutive_init_failures = 0
        self._bootstrap_done = False   # 首次建池是否已由启动流程尝试过
        self._last_activity_time = 0.0  # time.time() of last _pending change
        self._scale_up_streak = 0       # 连续"满负荷"采样次数（扩容需持续压力）
        self._worker_ready: set[int] = set()      # 初始化成功的 worker（可接单）
        self._init_status: dict[int, tuple[bool, str]] = {}   # worker -> 最近一次初始化上报
        self._last_init_failure_time = 0.0         # 最近一次 worker 初始化失败的时间
        self._monitor_restart_pending = False
        # P0-1: track which worker is assigned which task so scale_down can skip busy workers
        self._pending_task_workers: dict[int, int] = {}  # task_id -> worker_id
        self._worker_task_counts: dict[int, int] = {}     # worker_id -> pending task count
        self._reinit_lock = asyncio.Lock()  # P1-1: prevent concurrent reinitialize
        self._init_wait_timeout = 20.0   # 等待 worker 上报初始化结果的上限（秒）
        self._probe_timeout = 15        # 健康探针调用超时（秒）

    async def start(self):
        if self._running:
            return
        self._running = True
        # 先起读线程，再起消费者任务：否则消费者会先 await 一个空桥接队列
        self._result_reader.start()
        self._init_reader.start()
        self._log_reader.start()
        if self._result_loop_task is None or self._result_loop_task.done():
            self._result_loop_task = asyncio.create_task(self._result_loop())
        if self._scaling_task is None or self._scaling_task.done():
            self._scaling_task = asyncio.create_task(self._scaling_loop())
        if self._watchdog_task is None or self._watchdog_task.done():
            self._watchdog_task = asyncio.create_task(self._watchdog_loop())
        if self._init_watch_task is None or self._init_watch_task.done():
            self._init_watch_task = asyncio.create_task(self._init_watch_loop())
        self._log_running = True
        if self._log_loop_task is None or self._log_loop_task.done():
            self._log_loop_task = asyncio.create_task(self._log_loop())
        for _ in range(self.config.min_workers):
            await self._add_worker()

    async def stop(self):
        self._running = False
        for task_name in ("_result_loop_task", "_scaling_task", "_watchdog_task", "_init_watch_task"):
            t = getattr(self, task_name, None)
            if t and not t.done():
                t.cancel()
                try:
                    await asyncio.wait_for(t, timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass
                setattr(self, task_name, None)
        # 消费者任务停了 → 读线程也停（否则它们会一直阻塞在 mp.Queue.get 上）
        self._result_reader.stop()
        self._init_reader.stop()
        workers = list(self.workers.values())
        # 每个 worker 只在自己的队列里收到停止哨兵 → 退出的一定是它自己
        for info in workers:
            try:
                if info.task_queue is not None:
                    info.task_queue.put(None)
            except Exception:
                pass
        loop = asyncio.get_event_loop()
        join_tasks = [
            loop.run_in_executor(None, lambda p=info.process: p.join(timeout=3))
            for info in workers
        ]
        if join_tasks:
            await asyncio.gather(*join_tasks, return_exceptions=True)
        # 超时未退出的 worker 直接终止：否则会留下"活着但不受池管理"的僵尸进程
        stragglers = [info for info in workers if info.process.is_alive()]
        for info in stragglers:
            try:
                info.process.terminate()
            except Exception:
                pass
        if stragglers:
            await asyncio.gather(*[
                loop.run_in_executor(None, lambda p=info.process: p.join(timeout=2))
                for info in stragglers
            ], return_exceptions=True)
            self.logger.warning("强制结束了 %d 个未退出的 worker", len(stragglers))
        for info in workers:
            self._close_queue(info.task_queue)
        self.workers.clear()
        self._spawned_at.clear()
        self._worker_task_counts.clear()
        self._pending_task_workers.clear()
        # F: worker 已全部退出，日志通道最后关闭，保证收尾日志也写进主日志文件
        self._log_running = False
        log_task = self._log_loop_task
        if log_task and not log_task.done():
            log_task.cancel()
            try:
                await asyncio.wait_for(log_task, timeout=5.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
        self._log_loop_task = None
        # 日志读线程先停，再把队列里剩下的日志读完（否则两个消费者会互相抢）
        self._log_reader.stop()
        self._drain_log_queue()
        for tid, f in list(self._pending.items()):
            if not f.done():
                f.set_exception(Exception("Pool stopped"))
        self._pending.clear()
        self._worker_ready.clear()
        self._init_status.clear()

    @staticmethod
    def _close_queue(q):
        """关闭并丢弃一个 mp.Queue。

        必须 cancel_join_thread()：否则队列被 GC 时 feeder 线程会阻塞在
        "把缓冲区写满的管道"上（worker 已死时管道写不进去），把事件循环卡住。
        """
        if q is None:
            return
        try:
            q.cancel_join_thread()
        except Exception:
            pass
        try:
            q.close()
        except Exception:
            pass

    def _cleanup_stale_conn_files(self):
        """清理 TdxW 目录中残留的 tms_remote_*.py 连接文件。

        只删"属主进程已经不存在"的文件：同一台机器上可能有别的实例
        （例如用户自己跑的另一个端口）在用这些文件，全删会打断它们的 IPC。
        """
        try:
            conn_dir = str(Path(self.config.dll_path).parent.parent)
            pattern = os.path.join(conn_dir, "tms_remote_*.py")
            stale = []
            for f in glob.glob(pattern):
                pid = _parse_conn_file_pid(os.path.basename(f))
                if pid is None:
                    continue  # 认不出来的文件名一律保留
                if not _pid_alive(pid):
                    stale.append(f)
            if stale:
                for f in stale:
                    try:
                        os.unlink(f)
                    except Exception:
                        pass
                self.logger.info("清理了 %d 个残留连接文件", len(stale))
        except Exception as e:
            self.logger.debug("清理连接文件时出错: %s", e)

    async def reinitialize(self, max_retries: int = 3, retry_delay: float = 1.0) -> bool:
        """重启所有工作进程。

        返回 True 表示 TQ 连接**确实可用**（worker 初始化成功 + 一次真实探针调用成功），
        不再只看进程是否存活。
        """
        async with self._reinit_lock:
            return await self._reinitialize_impl(max_retries, retry_delay)

    async def _wait_worker_init(self, worker_ids: list[int]) -> dict[int, tuple[bool, str]]:
        """等待本轮 worker 上报 TQ 初始化结果。

        返回 {worker_id: (ok, message)}；超时未上报的 worker 不会出现在结果里。
        初始化上报由 `_init_watch_loop` 统一消费（它是 init_queue 的唯一读者），
        这里只读它整理好的状态表。
        """
        if not worker_ids:
            return {}
        deadline = time.time() + self._init_wait_timeout
        status: dict[int, tuple[bool, str]] = {}
        while len(status) < len(worker_ids):
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            await asyncio.sleep(0.05)
            for wid in worker_ids:
                if wid in status:
                    continue
                item = self._init_status.get(wid)
                if item is not None:
                    status[wid] = item
                    self._init_status.pop(wid, None)
        return status

    async def _init_watch_loop(self):
        """消费 worker 的初始化上报，维护"就绪"集合与最近失败时间。

        任务**只能**派发给已就绪的 worker：初始化失败（或还没完成）的 worker
        接到任务后会连同在途请求一起退出——2026-12-06 压测实测：扩容时新 worker
        的 InitConnect 被客户端拒绝（"返回ID小于0"），该 worker 随即退出，
        它的 4 个在途请求被中断，客户端拿到错误。
        """
        self._init_reader.start()   # 幂等
        while self._running:
            item = await self._init_reader.get()
            if item is None:
                break
            try:
                wid, ok, msg = item
                wid = int(wid)
                ok = bool(ok)
            except Exception:
                continue
            self._init_status[wid] = (ok, str(msg))
            info = self.workers.get(wid)
            if ok:
                self._worker_ready.add(wid)
                if info is not None:
                    info.state = WorkerState.IDLE
            else:
                self._worker_ready.discard(wid)
                if info is not None:
                    info.state = WorkerState.ERROR
                # 客户端拒绝新连接（连接数打满/客户端繁忙）——短期内不要再扩容
                self._last_init_failure_time = time.time()

    def _is_worker_ready(self, wid: int) -> bool:
        """worker 是否可以接单。

        优先看初始化上报；若上报迟迟不来（初始化异常慢），超过等待时间后按
        "可用"处理，避免因为丢了一条上报就让整个池不可用。
        """
        if wid in self._worker_ready:
            return True
        spawned = self._spawned_at.get(wid)
        if spawned is not None and time.time() - spawned > self._init_wait_timeout:
            return True
        return False

    async def _probe_healthy(self) -> tuple[bool, str]:
        """用一次真实的 DLL 调用验证池是否真的可用（不能只看进程存活）。"""
        # 显式给 DLL 层设短超时：TQ 挂死时调用会一直占着 worker，
        # 默认 60s 的超时会让 worker 被"假死"调用长期占住（池越小越致命）。
        try:
            result = await self.submit(
                "get_trading_calendar", "SH", "", "", 5, 8000,
                _timeout=self._probe_timeout, _internal=True,
            )
        except Exception as e:
            return False, f"探针异常: {e}"
        if result.get("ErrorId") == "0" and result.get("Date"):
            return True, "get_trading_calendar OK"

        primary_err = result.get("ErrorId")
        try:
            # fallback 用轻量的单股查询（get_market_data 要拉 K 线，明显更重），
            # 同样带 DLL 层短超时
            fallback = await self.submit(
                "get_stock_info", "000001.SZ", 5000,
                _timeout=self._probe_timeout, _internal=True,
            )
        except Exception as e:
            return False, f"探针异常: {e}"
        if fallback.get("ErrorId") == "0":
            return True, "get_stock_info OK"
        return False, (
            f"get_trading_calendar ErrorId={primary_err}, "
            f"get_stock_info ErrorId={fallback.get('ErrorId')}"
        )

    def _prune_dead_workers(self) -> list[int]:
        """移除已退出的 worker（初始化失败时进程会退出），避免任务被分配给死进程"""
        dead = [wid for wid, info in self.workers.items() if not info.process.is_alive()]
        for wid in dead:
            info = self.workers.pop(wid)
            self._worker_task_counts.pop(wid, None)
            self._spawned_at.pop(wid, None)
            self._worker_ready.discard(wid)
            self._init_status.pop(wid, None)
            try:
                info.process.join(timeout=0)   # 进程已退出，非阻塞回收
            except Exception:
                pass
            self.logger.warning(
                "Worker-%d 已退出（exitcode=%s），从池中移除", wid, info.process.exitcode
            )
            self._close_queue(info.task_queue)
        return dead

    async def _reinitialize_impl(self, max_retries: int = 3, retry_delay: float = 1.0) -> bool:
        """实际的重初始化逻辑（须在 _reinit_lock 保护下调用）

        成功判据：worker 初始化成功 且 一次真实探针调用成功。
        失败时返回 False，调用方（健康检查）可据此升级为重启客户端。
        """
        self.logger.info("正在重新初始化 TQ 工作池...")
        last_reason = "未知原因"
        self._reinitializing = True
        try:
            for attempt in range(max_retries):
                await self.stop()
                self._cleanup_stale_conn_files()
                await asyncio.sleep(0.5)
                self._drain_queue(self.result_queue)
                self._drain_queue(self.init_queue)
                await self.start()

                new_ids = list(self.workers.keys())
                status = await self._wait_worker_init(new_ids)
                failed = {wid: msg for wid, (ok, msg) in status.items() if not ok}
                self._prune_dead_workers()
                alive = sum(1 for info in self.workers.values() if info.process.is_alive())

                if failed:
                    last_reason = "; ".join(f"Worker-{wid}: {msg}" for wid, msg in failed.items())
                    self.logger.warning(
                        "TQ 池重试 %d/%d: worker 初始化失败 -> %s", attempt + 1, max_retries, last_reason
                    )
                elif alive < self.config.min_workers:
                    last_reason = f"仅 {alive}/{self.config.min_workers} worker 存活"
                    self.logger.warning("TQ 池重试 %d/%d: %s", attempt + 1, max_retries, last_reason)
                else:
                    ok, detail = await self._probe_healthy()
                    if ok:
                        self._consecutive_init_failures = 0
                        self.logger.info(
                            "TQ 工作池重新初始化成功（重试 %d/%d，探针: %s）",
                            attempt + 1, max_retries, detail,
                        )
                        return True
                    last_reason = f"探针失败（{detail}）"
                    self.logger.warning("TQ 池重试 %d/%d: %s", attempt + 1, max_retries, last_reason)

                await asyncio.sleep(retry_delay)
        finally:
            self._reinitializing = False

        self.logger.error("TQ 工作池重新初始化失败，已达最大重试次数: %s", last_reason)
        return False

    def _drain_queue(self, q: mp.Queue):
        try:
            while True:
                q.get_nowait()
        except queue.Empty:
            pass
        except Exception:
            pass

    async def _add_worker(self) -> int | None:
        if len(self.workers) >= self.config.max_workers:
            return None

        worker_id = self.next_worker_id
        self.next_worker_id += 1

        # 每个 worker 独立的任务队列：任务真正投递给被选中的那个 worker
        worker_queue: mp.Queue = mp.Queue()
        process = TqWorker(
            worker_id=worker_id,
            dll_path=self.config.dll_path,
            task_queue=worker_queue,
            result_queue=self.result_queue,
            init_queue=self.init_queue,
            log_queue=self.log_queue,
            log_level=self.config.log_level,
        )
        info = WorkerInfo(
            id=worker_id, process=process, state=WorkerState.INITIALIZING, task_queue=worker_queue
        )
        self.workers[worker_id] = info
        self._spawned_at[worker_id] = time.time()
        process.start()
        return worker_id

    async def _watchdog_loop(self):
        """D: worker 存活巡检 —— 死进程立即剔除并补充新 worker"""
        while self._running:
            try:
                await asyncio.sleep(WATCHDOG_INTERVAL)
            except asyncio.CancelledError:
                return
            if not self._running:
                return
            try:
                await self._watchdog_tick()
            except asyncio.CancelledError:
                return
            except Exception as e:
                self.logger.error("存活巡检异常: %s", e)

    async def _watchdog_tick(self):
        """一次巡检：剔除死 worker，必要时补充"""
        if self._reinitializing:
            # 重建期间由 reinitialize 统一管理 worker，巡检不要插手
            return
        now = time.time()
        dead = [wid for wid, info in self.workers.items() if not info.process.is_alive()]

        # P1-4: 只要"存活且已过宽限期"的 worker 数量达标，就复位连续失败计数
        # （不再要求"完全没有死 worker"，否则一次无关崩溃就会让计数一直挂着）
        healthy = sum(
            1 for wid, info in self.workers.items()
            if info.process.is_alive() and now - self._spawned_at.get(wid, now) > SPAWN_GRACE
        )
        if healthy >= self.config.min_workers:
            self._consecutive_init_failures = 0

        if not dead:
            return

        for wid in dead:
            info = self.workers.pop(wid, None)
            if info is None:
                continue
            self._worker_task_counts.pop(wid, None)
            spawned = self._spawned_at.pop(wid, now)
            age = now - spawned
            try:
                info.process.join(timeout=0)   # 进程已退出，非阻塞回收
            except Exception:
                pass
            code = info.process.exitcode
            # exitcode=20 是 worker 自己标的"TQ 会话失效"（上游 ErrorId=20），
            # 与普通崩溃区分开，日志和在途任务的提示都写清楚。
            fatal = code == TQ_FATAL_EXIT_CODE
            why = "TQ 会话失效（上游 ErrorId=20）" if fatal else f"exitcode={code}"
            if age < SPAWN_GRACE:
                self._consecutive_init_failures += 1
                self.logger.error(
                    "Worker-%d 启动后 %.1fs 内退出（%s），判定为初始化失败（连续 %d 次）",
                    wid, age, why, self._consecutive_init_failures,
                )
            else:
                self.logger.error(
                    "Worker-%d 异常退出（%s，已运行 %.0fs）", wid, why, age
                )
            self._fail_tasks_of_worker(wid, why if fatal else "")
            self._close_queue(info.task_queue)

        if self._consecutive_init_failures >= MAX_CONSECUTIVE_INIT_FAILURES:
            if self._consecutive_init_failures == MAX_CONSECUTIVE_INIT_FAILURES:
                self.logger.error(
                    "连续 %d 次 worker 初始化失败，暂停自动补充与扩容，等待健康检查重建池",
                    self._consecutive_init_failures,
                )
            return

        missing = self.config.min_workers - len(self.workers)
        for _ in range(max(0, missing)):
            wid = await self._add_worker()
            if wid is None:
                break
            self.logger.info("补充 worker: Worker-%d（当前 %d/%d）",
                             wid, len(self.workers), self.config.min_workers)

    def _fail_tasks_of_worker(self, wid: int, reason: str = ""):
        """worker 进程已死 → 立即让它在途的任务失败，而不是干等 30s 超时

        reason 非空时说明死因（如"TQ 会话失效（上游 ErrorId=20）"），
        提示里带上原因，调用方能分清"会话失效"与"普通崩溃中断"。
        """
        detail = reason or "已退出"
        for tid, owner in list(self._pending_task_workers.items()):
            if owner != wid:
                continue
            future = self._pending.get(tid)
            if future is not None and not future.done():
                future.set_exception(Exception(f"Worker-{wid} {detail}，任务中断"))
            self._pending_task_workers.pop(tid, None)
            self._pending.pop(tid, None)

    async def _wait_until_serving(self, timeout: float, internal: bool) -> bool:
        """等待池可以接收任务。

        建池要等客户端就绪（可能几十秒），这期间的请求应该等待而不是立刻失败。
        外部请求还要等重建结束（重建期间不接受新任务），
        以及首次建池彻底完成（半成品池不应受理外部请求）。
        """
        deadline = time.monotonic() + timeout
        while True:
            if self._running and (internal or (not self._reinitializing and self._bootstrap_done)):
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(0.1)

    def _dec_worker_count(self, wid: int):
        """任务计数 -1；归零时删掉这个 key（不留下 {"wid": 0} 的幽灵计数）。"""
        current = self._worker_task_counts.get(wid, 0) - 1
        if current <= 0:
            self._worker_task_counts.pop(wid, None)
        else:
            self._worker_task_counts[wid] = current

    async def submit(self, method: str, *args, _timeout: int = 30, _internal: bool = False, **kwargs) -> dict:
        deadline = time.monotonic() + _timeout
        # 首次建池未完成时，外部请求一律等待：半成品池（进程活着但 TQ 没连上）
        # 受理请求只会得到一堆失败，不如等到建池真正完成。
        pending_bootstrap = not _internal and not self._bootstrap_done
        if not self._running or (self._reinitializing and not _internal) or pending_bootstrap:
            if self._bootstrap_done:
                # 池已经建过：重建/停止期间快速失败（保持原有语义）
                if not self._running:
                    return {"ErrorId": "-1", "Error": "Pool not running"}
                return {"ErrorId": "-1", "Error": "Pool reinitializing, try again later"}
            # 首次建池期间（要等客户端就绪）→ 有限等待，而不是立刻失败
            if not await self._wait_until_serving(_timeout, _internal):
                return {"ErrorId": "-1", "Error": "Pool not ready"}

        task_id = self._next_task_id
        self._next_task_id += 1

        # 只在**存活且已就绪**的 worker 中挑负载最小的一个，任务直接投到它自己的队列
        # （共享队列时代"归属"只是猜测，任务可能落到别的 worker 上）
        # 就绪 = TQ 初始化成功：未就绪的 worker 可能随时初始化失败退出，
        # 投给它的任务会跟着一起死。
        candidates = [
            (wid, info) for wid, info in self.workers.items()
            if info.process.is_alive() and info.task_queue is not None
            and self._is_worker_ready(wid)
        ]
        if not candidates:
            self._next_task_id -= 1
            alive = sum(1 for i in self.workers.values() if i.process.is_alive())
            return {
                "ErrorId": "-1",
                "Error": (f"没有就绪的 worker（存活 {alive} 个，但都没完成 TQ 初始化）"
                          if alive else "No alive worker available"),
            }

        def _load(item):
            wid, info = item
            qsize = 0
            try:
                qsize = info.task_queue.qsize()
            except Exception:
                pass
            return self._worker_task_counts.get(wid, 0) + qsize

        assigned_worker, _worker_info = min(candidates, key=_load)

        future = asyncio.Future()
        self._pending[task_id] = future
        if not _internal:
            # 只有**外部请求**算"用户活动"：健康检查/探针是内部任务，
            # 若它们也刷新这个时间戳，池就永远等不到空闲，缩容永远不会触发
            # （2026-12-06 压测实测：压测结束后 90s 仍是 8 个 worker）。
            self._last_activity_time = time.time()

        self._pending_task_workers[task_id] = assigned_worker
        self._worker_task_counts[assigned_worker] = self._worker_task_counts.get(assigned_worker, 0) + 1

        task = Task(id=task_id, method=method, args=args, kwargs=kwargs)
        loop = asyncio.get_event_loop()
        # 投递。worker 可能正好在这一瞬间死掉（选 worker 与投递之间虽然没有 await，
        # 但进程随时会退出）：投给死进程 = 任务石沉大海，调用方只能干等到超时；
        # 投递本身失败（队列已关闭）时若不清理，_pending / 任务计数会一直挂着，
        # 让池以为还有在途任务（既不缩容也误判过载）。
        dispatched = False
        dispatch_err = ""
        for _ in range(2):
            info = self.workers.get(assigned_worker)
            if info is None or info.task_queue is None:
                dispatch_err = f"Worker-{assigned_worker} 已从池中移除"
            elif not info.process.is_alive():
                dispatch_err = f"Worker-{assigned_worker} 已退出"
            else:
                try:
                    await loop.run_in_executor(None, info.task_queue.put, task)
                    dispatched = True
                    break
                except Exception as exc:
                    dispatch_err = f"投递到 Worker-{assigned_worker} 失败: {exc}"

            # 换一个就绪的 worker 重投（最多一次）
            alternatives = [
                (wid, i) for wid, i in self.workers.items()
                if wid != assigned_worker and i.process.is_alive()
                and i.task_queue is not None and self._is_worker_ready(wid)
            ]
            if not alternatives:
                break
            previous = assigned_worker
            assigned_worker, _info = min(alternatives, key=_load)
            # 计数跟着任务一起转移
            self._dec_worker_count(previous)
            self._worker_task_counts[assigned_worker] = (
                self._worker_task_counts.get(assigned_worker, 0) + 1
            )
            self._pending_task_workers[task_id] = assigned_worker

        if not dispatched:
            # 清理悬空状态：不能留下永远等不到的 pending 和任务计数
            self._pending.pop(task_id, None)
            self._pending_task_workers.pop(task_id, None)
            self._dec_worker_count(assigned_worker)
            self.logger.warning("任务投递失败（%s）：%s", method, dispatch_err)
            return {"ErrorId": "-1", "Error": f"任务投递失败：{dispatch_err}"}

        try:
            # 等待池就绪已经花掉了一部分超时预算，任务本身只能用剩下的时间
            remain = max(0.1, deadline - time.monotonic())
            result = await asyncio.wait_for(future, timeout=remain)
            return result if isinstance(result, dict) else {"ErrorId": "0", "Data": result}
        except asyncio.TimeoutError:
            return {"ErrorId": "-2", "Error": f"Task {method} timeout"}
        finally:
            self._pending.pop(task_id, None)
            # 任务计数由结果回路统一扣减（_result_loop）：超时的任务其实还在
            # worker 上跑，提前扣减会让仍在忙碌的 worker 被误判为空闲 →
            # 缩容时把它杀掉。因此这里只清 future，映射留给结果回路（或
            # worker 死亡时的 _fail_tasks_of_worker）收尾。

    async def _result_loop(self):
        """在 asyncio 事件循环中处理 result_queue

        数据由常驻读线程（QueueBridge）送进 asyncio.Queue，这里直接 await，
        不再在事件循环里做阻塞的 get（那会占用默认线程池的线程）。
        """
        self._result_reader.start()   # 幂等：已在跑就直接返回
        while self._running:
            result = await self._result_reader.get()
            if result is None:
                break

            future = self._pending.get(result.id)
            # P0-1: 检查 future 是否仍存在且未完成（超时则已被 finally 块移除）
            if future and not future.done():
                if result.success:
                    future.set_result(result.data)
                else:
                    future.set_exception(Exception(result.error))
            # P0-1: 无论结果是否被正常处理，都需要清理 worker 任务计数
            wid = self._pending_task_workers.pop(result.id, None)
            if wid is not None and wid >= 0:
                self._dec_worker_count(wid)

            # 清理过期的 pending
            expired = [tid for tid, f in self._pending.items() if f.done()]
            for tid in expired:
                self._pending.pop(tid, None)

    async def _log_loop(self):
        """F: 接收 worker 上报的日志，由主进程写入主日志文件"""
        self._log_reader.start()   # 幂等
        while self._log_running:
            item = await self._log_reader.get()
            if item is None:
                break
            self._write_worker_log(item)

    def _write_worker_log(self, item):
        try:
            level, text = item
            self.logger.log(int(level), "%s", text)
        except Exception:
            pass

    def _drain_log_queue(self):
        """把队列里剩余的 worker 日志写完（关闭日志通道前调用）"""
        while True:
            try:
                item = self.log_queue.get_nowait()
            except queue.Empty:
                return
            except Exception:
                return
            self._write_worker_log(item)

    async def _scaling_loop(self):
        """后台自动伸缩：按**持续积压**扩容、空闲缩容。

        扩容不能只看 5s 瞬时采样：一次并发突发（恰好 pending == workers）就会
        白白拉起一个 worker，之后还要等 30s 空闲才缩回去。
        规则：
          - pending ≥ workers 且**连续**满足 SCALE_UP_STREAK 次（默认 10s）才扩容；
          - pending ≥ workers × SCALE_UP_OVERLOAD（明显过载）时立即扩容，按需爬坡；
          - 空池（workers == 0）不扩容——只会白起注定失败的 worker。
        """
        SCALE_INTERVAL = 5       # 检查间隔（秒）
        SCALE_DOWN_IDLE = 30     # 空闲多久后缩容（秒）
        SCALE_UP_STREAK = 2      # 连续满负荷采样几次才扩容（2 × 5s = 10s）
        SCALE_UP_OVERLOAD = 2    # pending ≥ workers × 2 视为过载，立即扩容
        try:
            while self._running:
                await asyncio.sleep(SCALE_INTERVAL)
                if not self._running or self._reinitializing:
                    continue
                n_workers = len(self.workers)
                n_pending = len(self._pending)
                # 注意：这里**不**刷新 _last_activity_time —— 活动时间只在 submit()
                # 里为外部请求刷新；内部探针/健康检查不算用户活动。

                if n_workers > 0 and n_pending >= n_workers and n_workers < self.config.max_workers:
                    self._scale_up_streak += 1
                    overloaded = n_pending >= n_workers * SCALE_UP_OVERLOAD
                    if overloaded or self._scale_up_streak >= SCALE_UP_STREAK:
                        added = await self.scale_up()
                        if added:
                            self.logger.info("弹性扩容: worker=%d→%d, pending=%d", n_workers, n_workers + 1, n_pending)
                        self._scale_up_streak = 0
                else:
                    self._scale_up_streak = 0

                if n_pending == 0 and n_workers > self.config.min_workers:
                    idle_secs = time.time() - self._last_activity_time
                    if idle_secs > SCALE_DOWN_IDLE:
                        removed = await self.scale_down()
                        if removed:
                            self.logger.info("弹性缩容: worker=%d→%d", n_workers, n_workers - 1)
        except asyncio.CancelledError:
            pass

    async def scale_up(self):
        # 连续初始化失败时不再盲目扩容（否则会不断拉起注定失败的 worker）
        if self._consecutive_init_failures >= MAX_CONSECUTIVE_INIT_FAILURES:
            self.logger.debug(
                "scale_up 跳过: 连续 %d 次 worker 初始化失败", self._consecutive_init_failures
            )
            return False
        # 刚发生过初始化失败 → 多半是客户端拒绝新连接（连接数打满/客户端繁忙）。
        # 实测（2026-12-06 压测）：TdxW 客户端在 ~7 个并发连接时会拒绝新的
        # InitConnect（"返回ID小于0"）。此时继续扩容只会撞墙，先歇一会儿。
        since_failure = time.time() - self._last_init_failure_time
        if self._last_init_failure_time and since_failure < SCALE_UP_BACKOFF:
            self.logger.debug(
                "scale_up 跳过: %.0fs 前刚发生过初始化失败（退避 %.0fs）",
                since_failure, SCALE_UP_BACKOFF,
            )
            return False
        if len(self.workers) < self.config.max_workers:
            await self._add_worker()
            return True
        return False

    async def scale_down(self):
        if len(self.workers) <= self.config.min_workers:
            return False
        # 只选择没有待处理任务的 worker（_worker_task_counts == 0）
        idle_workers = [wid for wid, info in self.workers.items() if self._worker_task_counts.get(wid, 0) == 0]
        if not idle_workers:
            self.logger.debug("scale_down 跳过: 所有 worker 仍有待处理任务")
            return False
        wid = idle_workers[0]
        info = self.workers[wid]
        # 停止哨兵投到该 worker 自己的队列 → 只有它会退出
        try:
            if info.task_queue is not None:
                info.task_queue.put(None)
        except Exception:
            pass
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, lambda: info.process.join(timeout=3))
        if info.process.is_alive():
            # 没在 3s 内退出（还在处理任务）→ 强制结束，避免留下僵尸进程
            try:
                info.process.terminate()
            except Exception:
                pass
            await loop.run_in_executor(None, lambda: info.process.join(timeout=2))
        self.workers.pop(wid, None)
        self._worker_task_counts.pop(wid, None)
        self._spawned_at.pop(wid, None)
        self._close_queue(info.task_queue)
        self.logger.info("Worker-%d 已缩容", wid)
        return True
