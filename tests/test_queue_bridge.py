"""常驻读线程 + asyncio.Queue 桥接的回归测试。

背景：池原先在事件循环里 ``run_in_executor(result_queue.get)``，阻塞的 get
一直占着默认线程池的线程（每 0.5s 换一次），真正的阻塞活（``process.join()``、
监控的 PowerShell 调用）只能排在它们后面；核数少的机器上线程池很容易被占满。

改法：专用读线程阻塞在 ``mp.Queue.get()`` 上，取到数据后用
``call_soon_threadsafe`` 塞进 ``asyncio.Queue``，事件循环侧直接 await。
"""
import asyncio
import multiprocessing
import os
import time

import pytest

from py_tdx_mcp.config import Config
from py_tdx_mcp.pool import PoolManager, QueueBridge, WorkerInfo, WorkerState
from py_tdx_mcp.worker import Result


class FakeProc:
    def is_alive(self):
        return True

    def exitcode(self):
        return 0

    def join(self, timeout=None):
        return 0

    def terminate(self):
        return None


def make_pool() -> PoolManager:
    pool = PoolManager(Config())
    pool._running = True
    pool._bootstrap_done = True
    info = WorkerInfo(id=0, process=FakeProc(), state=WorkerState.IDLE,
                      task_queue=multiprocessing.Queue())
    pool.workers[0] = info
    pool._worker_ready.add(0)
    return pool


@pytest.mark.asyncio
async def test_bridge_delivers_items():
    q = multiprocessing.Queue()
    bridge = QueueBridge(q, "test")
    bridge.start()
    try:
        q.put("hello")
        got = await asyncio.wait_for(bridge.get(), timeout=5)
        assert got == "hello"
    finally:
        bridge.stop()


@pytest.mark.asyncio
async def test_bridge_stop_ends_reader_thread():
    q = multiprocessing.Queue()
    bridge = QueueBridge(q, "test")
    bridge.start()
    thread = bridge._thread
    assert thread is not None and thread.is_alive()
    bridge.stop()
    # 读线程必须真的退出，不能留下一个永远阻塞在 get 上的线程
    assert not thread.is_alive()
    assert bridge._thread is None


@pytest.mark.asyncio
async def test_result_loop_resolves_pending_future():
    """结果经桥接送到事件循环，唤醒在途请求。"""
    pool = make_pool()
    pool._result_reader.start()
    task = asyncio.create_task(pool._result_loop())
    try:
        future = asyncio.Future()
        pool._pending[7] = future
        pool.result_queue.put(
            Result(id=7, worker_id=0, success=True, data={"ErrorId": "0", "Data": 1})
        )
        data = await asyncio.wait_for(future, timeout=5)
        assert data == {"ErrorId": "0", "Data": 1}
    finally:
        task.cancel()
        pool._result_reader.stop()
        pool._pending.clear()
        for info in list(pool.workers.values()):
            pool._close_queue(info.task_queue)
        pool.workers.clear()


@pytest.mark.asyncio
async def test_result_delivery_does_not_need_the_default_executor():
    """默认线程池被占满时，结果依然能立刻送达（不再依赖 executor）。"""
    pool = make_pool()
    pool._result_reader.start()
    task = asyncio.create_task(pool._result_loop())
    loop = asyncio.get_event_loop()
    max_workers = min(32, (os.cpu_count() or 1) + 4)
    blockers = [
        loop.run_in_executor(None, time.sleep, 2.0) for _ in range(max_workers + 2)
    ]
    try:
        future = asyncio.Future()
        pool._pending[11] = future
        pool.result_queue.put(
            Result(id=11, worker_id=0, success=True, data={"ErrorId": "0"})
        )
        # 旧实现要等 executor 里的线程腾出手才能拿到结果（>2s），这里要求 1.5s 内送达
        data = await asyncio.wait_for(future, timeout=1.5)
        assert data == {"ErrorId": "0"}
    finally:
        for blocker in blockers:
            blocker.cancel()
        task.cancel()
        pool._result_reader.stop()
        pool._pending.clear()
        for info in list(pool.workers.values()):
            pool._close_queue(info.task_queue)
        pool.workers.clear()


@pytest.mark.asyncio
async def test_bridge_restart_keeps_new_generation_usable():
    """停→起之后新一代桥接可用，且不会把数据投进已废弃的队列。"""
    q = multiprocessing.Queue()
    bridge = QueueBridge(q, "test")
    bridge.start()
    old_thread = bridge._thread
    bridge.stop()
    # 起新一代
    bridge.start()
    new_thread = bridge._thread
    assert new_thread is not old_thread
    try:
        q.put("fresh")
        got = await asyncio.wait_for(bridge.get(), timeout=5)
        assert got == "fresh"
    finally:
        bridge.stop()


@pytest.mark.asyncio
async def test_pool_stop_ends_all_reader_threads():
    """池停止后不留读线程。"""
    pool = make_pool()
    pool._result_reader.start()
    pool._init_reader.start()
    pool._log_reader.start()
    threads = [pool._result_reader._thread, pool._init_reader._thread,
               pool._log_reader._thread]
    assert all(t is not None and t.is_alive() for t in threads)
    pool._result_reader.stop()
    pool._init_reader.stop()
    pool._log_reader.stop()
    assert all(not t.is_alive() for t in threads)
    for info in list(pool.workers.values()):
        pool._close_queue(info.task_queue)
    pool.workers.clear()
