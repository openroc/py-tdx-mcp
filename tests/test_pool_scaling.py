"""池的弹性伸缩 / worker 就绪门控 回归测试。

覆盖 2026-12-06 压测暴露的三个缺陷：

A) 缩容不生效：内部任务（健康检查探针）刷新了"活动时间"，池永远等不到空闲
B) 任务被派发给尚未初始化完成的 worker：它初始化失败退出时，在途请求一起死
C) 初始化失败后仍继续扩容：客户端已拒绝新连接，再扩只会撞墙

运行：pytest tests/test_pool_scaling.py
"""
import asyncio
import contextlib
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


def make_pool(min_w=2, max_w=4) -> PoolManager:
    cfg = Config()
    cfg.min_workers = min_w
    cfg.max_workers = max_w
    pool = PoolManager(cfg)
    pool._running = True
    pool._bootstrap_done = True
    return pool


def add_fake_worker(pool: PoolManager, wid: int, ready: bool = True) -> WorkerInfo:
    info = WorkerInfo(
        id=wid,
        process=FakeProc(),
        state=WorkerState.IDLE if ready else WorkerState.INITIALIZING,
        task_queue=multiprocessing.Queue(),
    )
    pool.workers[wid] = info
    pool._spawned_at[wid] = time.time()
    if ready:
        pool._worker_ready.add(wid)
    return info


@pytest.mark.asyncio
async def test_internal_task_does_not_refresh_activity():
    """A) 只有外部请求算"用户活动"。"""
    pool = make_pool()
    add_fake_worker(pool, 1, ready=True)
    try:
        pool._last_activity_time = 1000.0
        await pool.submit("noop", _timeout=0.3, _internal=True)
        assert pool._last_activity_time == 1000.0, "内部任务不应刷新活动时间"

        await pool.submit("noop", _timeout=0.3)
        assert pool._last_activity_time > 1000.0, "外部请求应刷新活动时间"
    finally:
        _cleanup(pool)


@pytest.mark.asyncio
async def test_idle_pool_scales_down():
    """A) 空闲后能缩容。"""
    pool = make_pool(min_w=2, max_w=4)
    for wid in (1, 2, 3):
        add_fake_worker(pool, wid, ready=True)
    pool._pending = {}
    pool._last_activity_time = time.time() - 300      # 早就空闲了
    downs = []

    async def fake_scale_down():
        downs.append(1)
        pool.workers.pop(next(iter(pool.workers)))
        return True

    pool.scale_down = fake_scale_down
    task = asyncio.create_task(pool._scaling_loop())
    try:
        await asyncio.sleep(5.5)
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        _cleanup(pool)
    assert downs, "空闲时应触发缩容"


@pytest.mark.asyncio
async def test_no_dispatch_to_unready_worker():
    """B) 初始化未完成的 worker 不接单。"""
    pool = make_pool()
    add_fake_worker(pool, 1, ready=False)
    try:
        res = await pool.submit("noop", _timeout=0.3)
        assert res.get("ErrorId") == "-1", res
        # 报错要说清原因：worker 活着但还没完成 TQ 初始化
        assert "就绪" in res.get("Error", ""), res

        pool._worker_ready.add(1)          # 初始化上报到达
        res2 = await pool.submit("noop", _timeout=0.3)
        assert "No alive worker" not in res2.get("Error", ""), res2
    finally:
        _cleanup(pool)


@pytest.mark.asyncio
async def test_ready_flag_from_init_report():
    """B) 初始化上报驱动就绪状态。"""
    pool = make_pool()
    add_fake_worker(pool, 7, ready=False)
    watcher = asyncio.create_task(pool._init_watch_loop())
    try:
        pool.init_queue.put((7, True, "run_id=1"))
        await asyncio.sleep(0.5)
        assert 7 in pool._worker_ready
        assert pool._is_worker_ready(7) is True

        pool.init_queue.put((8, False, "初始化错误"))
        await asyncio.sleep(0.5)
        assert 8 in pool._init_status
        assert 8 not in pool._worker_ready
        assert pool._last_init_failure_time > 0
    finally:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
        _cleanup(pool)


@pytest.mark.asyncio
async def test_scale_up_backoff_after_init_failure():
    """C) 初始化失败后短期内不再扩容。"""
    pool = make_pool(min_w=2, max_w=8)
    try:
        pool._last_init_failure_time = time.time()
        assert await pool.scale_up() is False

        pool._last_init_failure_time = time.time() - 3600
        assert await pool.scale_up() is True
    finally:
        _cleanup(pool)


def _cleanup(pool: PoolManager):
    for wid in list(pool.workers):
        info = pool.workers.pop(wid)
        try:
            info.task_queue.close()
        except Exception:
            pass
    pool._worker_ready.clear()
    pool._init_status.clear()
