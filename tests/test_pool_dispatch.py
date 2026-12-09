"""池的任务投递路径回归测试（不需要真实 DLL）。

覆盖 2026-12-09 深度审核里"池生命周期"一组的问题：

A) 投递失败（worker 的队列已关闭）时，任务会留在 ``_pending`` 里，
   任务计数也不归零 —— 池以为还有在途任务，既不缩容也误判过载；
   调用方还要白等整个超时。
B) worker 在"选中"与"投递"之间死掉时，任务进了死进程的队列，
   调用方只能干等到超时（而不是换一个 worker 重投）。
"""
import multiprocessing
import time

import pytest

from py_tdx_mcp.config import Config
from py_tdx_mcp.pool import PoolManager, WorkerInfo, WorkerState


class FakeProc:
    """只会"活着"的假 worker 进程。"""

    def is_alive(self):
        return True

    def exitcode(self):
        return 0

    def join(self, timeout=None):
        return 0

    def terminate(self):
        return None


class DyingProc(FakeProc):
    """第一次问"活着吗"说活着，之后就死了。

    用来复现"选中 worker 之后、真正投递之前进程退出"的窗口。
    """

    def __init__(self):
        self.calls = 0

    def is_alive(self):
        self.calls += 1
        return self.calls <= 1


def make_pool(min_w=2, max_w=4) -> PoolManager:
    cfg = Config()
    cfg.min_workers = min_w
    cfg.max_workers = max_w
    pool = PoolManager(cfg)
    pool._running = True
    pool._bootstrap_done = True
    return pool


def add_worker(pool: PoolManager, wid: int, proc=None, ready: bool = True) -> WorkerInfo:
    info = WorkerInfo(
        id=wid,
        process=proc or FakeProc(),
        state=WorkerState.IDLE if ready else WorkerState.INITIALIZING,
        task_queue=multiprocessing.Queue(),
    )
    pool.workers[wid] = info
    pool._spawned_at[wid] = time.time()
    if ready:
        pool._worker_ready.add(wid)
    return info


def _cleanup(pool: PoolManager):
    for info in list(pool.workers.values()):
        try:
            pool._close_queue(info.task_queue)
        except Exception:
            pass
    pool.workers.clear()
    pool._worker_ready.clear()
    pool._pending.clear()
    pool._pending_task_workers.clear()
    pool._worker_task_counts.clear()


@pytest.mark.asyncio
async def test_put_failure_cleans_up_bookkeeping():
    """A) 投递失败要立刻失败并清理干净，不能留下悬空的 pending / 计数。"""
    pool = make_pool()
    info = add_worker(pool, 0)
    # 队列已关闭 → put 会抛错
    info.task_queue.close()
    try:
        result = await pool.submit("get_stock_info", "600000.SH", _timeout=5)
        assert result["ErrorId"] == "-1", result
        assert "任务投递失败" in result["Error"], result
        # 不能留下悬空状态
        assert pool._pending == {}, pool._pending
        assert pool._pending_task_workers == {}, pool._pending_task_workers
        assert pool._worker_task_counts == {}, pool._worker_task_counts
    finally:
        _cleanup(pool)


@pytest.mark.asyncio
async def test_dead_worker_at_dispatch_fails_fast():
    """B) 选中之后 worker 死掉：没有别的 worker 可用时立刻报错，不等超时。"""
    pool = make_pool()
    add_worker(pool, 0, proc=DyingProc())
    try:
        result = await pool.submit("get_stock_info", "600000.SH", _timeout=5)
        assert result["ErrorId"] == "-1", result
        assert "任务投递失败" in result["Error"], result
        assert pool._pending == {}, pool._pending
        assert pool._pending_task_workers == {}, pool._pending_task_workers
        assert pool._worker_task_counts == {}, pool._worker_task_counts
    finally:
        _cleanup(pool)


@pytest.mark.asyncio
async def test_dead_worker_at_dispatch_retries_other_worker():
    """B) 选中之后 worker 死掉：换另一个就绪 worker 重投。"""
    pool = make_pool()
    add_worker(pool, 0, proc=DyingProc())
    healthy = add_worker(pool, 1)
    try:
        # 没有 worker 消费任务 → 会等到超时返回 -2；关键是任务确实投到了健康 worker
        result = await pool.submit("get_stock_info", "600000.SH", _timeout=1)
        assert result["ErrorId"] == "-2", result  # 超时（没有 worker 处理）
        task = healthy.task_queue.get_nowait()
        assert task.method == "get_stock_info", task
        # 计数跟着任务走：死掉的 worker 不该背着这个任务
        assert pool._worker_task_counts.get(0, 0) == 0, pool._worker_task_counts
        assert pool._worker_task_counts.get(1, 0) == 1, pool._worker_task_counts
    finally:
        _cleanup(pool)


@pytest.mark.asyncio
async def test_no_ready_worker_error_is_explicit():
    """没有就绪 worker 时的报错要能看出原因（存活但未初始化 vs 全部死了）。"""
    pool = make_pool()
    add_worker(pool, 0, ready=False)  # 活着但没完成 TQ 初始化
    try:
        result = await pool.submit("get_stock_info", "600000.SH", _timeout=2)
        assert result["ErrorId"] == "-1", result
        assert "就绪" in result["Error"], result
        assert pool._pending == {}, pool._pending
    finally:
        _cleanup(pool)
