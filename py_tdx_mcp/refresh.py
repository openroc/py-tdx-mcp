"""refresh_cache 的隔离执行。

TQ DLL 的 ``ReFreshCacheAll`` 在当前客户端上会**让调用进程访问违例退出**
（exitcode 0xC0000005，已用独立进程复现，见 docs/mcp-api/API_TEST_REPORT.md）。
worker 里直接调用会把整个 worker 打死，在途请求只能拿到
"Worker-N 已退出，任务中断"，既不是文档形状，也没有可用数据。

这里改成：起一个一次性子进程去调。DLL 崩了只崩子进程，worker 存活，
调用方拿到文档形状的 ``{ErrorId, Error, run_id}``。
"""
from __future__ import annotations

import multiprocessing as mp
import os
import time

from .tq.wrapper import FATAL_ERROR_ID, TqFatalError, TqWrapper

#: 子进程里的 DLL 调用超时（毫秒）
REFRESH_TIMEOUT = 6000
#: 子进程额外等待客户端就绪的最长时间（秒）
READY_WAIT = 8
#: 父进程等待子进程的上限（秒）——必须小于池的任务超时（30s），
#: 否则调用方先拿到 "Task refresh_cache timeout"，拿不到 run_id
JOIN_TIMEOUT = 18


def _refresh_child(dll_path: str, conn_dir: str, conn_file: str, timeout: int, q,
                   market: str = "AG", force: bool = False) -> None:
    """子进程：自己连一次客户端，然后调 ReFreshCacheAll。"""
    w = None
    try:
        w = TqWrapper(dll_path=dll_path, connection_path=conn_dir, conn_filename=conn_file)
        r = w.initialize()
        if str(r.get("ErrorId")) not in ("0", "12"):
            q.put({"ErrorId": "-1",
                   "Error": f"刷新缓存失败：无法连接客户端（{r.get('Error') or r.get('ErrorId')}）"})
            return
        # 先把 run_id 送出去：DLL 崩溃时子进程来不及回结果，父进程靠它拼出
        # 文档形状的 {ErrorId, Error, run_id}
        q.put({"__run_id__": r.get("run_id", "")})
        # 客户端登录后才真正可用，探针确认能取到数据再调
        for _ in range(READY_WAIT):
            probe = w.get_trading_calendar("SH", "", "", count=1, timeout=5000)
            if probe.get("ErrorId") == "0":
                break
            time.sleep(1)
        q.put(w.refresh_cache(market=market, force=force, timeout=timeout))
    except TqFatalError as e:
        # 上游 ErrorId=20：会话失效。按"上游 ErrorId 原样保留"的规矩，
        # 这里不能吞成通用的 -1。
        q.put({"ErrorId": FATAL_ERROR_ID, "Error": f"刷新缓存失败：{e}"})
    except Exception as e:
        q.put({"ErrorId": "-1", "Error": f"刷新缓存失败：{e}"})
    finally:
        if w is not None:
            try:
                w.close()
            except Exception:
                pass


def refresh_cache_isolated(dll_path: str, conn_dir: str, timeout: int = REFRESH_TIMEOUT,
                           market: str = "AG", force: bool = False) -> dict:
    """在一次性子进程里执行刷新缓存，返回 DLL 的原始响应或错误信封。"""
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    conn_file = f"tms_remote_refresh_{os.getpid()}_{int(time.time() * 1000)}.py"
    p = ctx.Process(target=_refresh_child,
                    args=(dll_path, conn_dir, conn_file, timeout, q, market, force),
                    daemon=True)
    p.start()
    try:
        p.join(JOIN_TIMEOUT)
        run_id = ""
        result = None
        while True:
            try:
                msg = q.get_nowait()
            except Exception:
                break
            if isinstance(msg, dict) and "__run_id__" in msg:
                run_id = str(msg.get("__run_id__") or "")
            else:
                result = msg
        if p.is_alive():
            p.terminate()
            p.join(5)
            return _with_run_id({"ErrorId": "-1", "Error": "刷新缓存超时"}, run_id)
        if p.exitcode != 0:
            return _with_run_id(
                {"ErrorId": "-1",
                 "Error": f"刷新缓存失败：TQ DLL 调用进程异常退出（exitcode={p.exitcode}）"},
                run_id)
        if result is None:
            return _with_run_id({"ErrorId": "-1", "Error": "刷新缓存失败：子进程未返回结果"}, run_id)
        return result
    finally:
        # 子进程被 DLL 弄崩时来不及删连接文件，这里补删
        try:
            path = os.path.join(conn_dir, conn_file)
            if os.path.exists(path):
                os.unlink(path)
        except Exception:
            pass


def _with_run_id(result: dict, run_id: str) -> dict:
    """错误信封也带上 run_id（文档的返回值表是 {ErrorId, Error, run_id}）。"""
    if run_id and isinstance(result, dict):
        result.setdefault("run_id", run_id)
    return result
