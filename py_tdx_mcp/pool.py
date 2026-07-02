"""进程池管理"""
import asyncio
import glob
import logging
import multiprocessing as mp
import os
import queue
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from .config import Config
from .worker import TqWorker, Task, Result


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
    task_count: int = 0


class PoolManager:
    def __init__(self, config: Config):
        self.config = config
        self.logger = logging.getLogger("tdx")
        self.workers: dict[int, WorkerInfo] = {}
        self.task_queue: mp.Queue = mp.Queue()
        self.result_queue: mp.Queue = mp.Queue()
        self.next_worker_id = 0
        self._next_task_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._running = False
        self._reinitializing = False
        self._result_loop_task: asyncio.Task | None = None
        self._scaling_task: asyncio.Task | None = None
        self._last_activity_time = 0.0  # time.time() of last _pending change
        self._monitor_restart_pending = False
        # P0-1: track which worker is assigned which task so scale_down can skip busy workers
        self._pending_task_workers: dict[int, int] = {}  # task_id -> worker_id
        self._worker_task_counts: dict[int, int] = {}     # worker_id -> pending task count
        self._reinit_lock = asyncio.Lock()  # P1-1: prevent concurrent reinitialize

    async def start(self):
        if self._running:
            return
        self._running = True
        if self._result_loop_task is None or self._result_loop_task.done():
            self._result_loop_task = asyncio.create_task(self._result_loop())
        if self._scaling_task is None or self._scaling_task.done():
            self._scaling_task = asyncio.create_task(self._scaling_loop())
        for _ in range(self.config.min_workers):
            await self._add_worker()

    async def stop(self):
        self._running = False
        for task_name in ("_result_loop_task", "_scaling_task"):
            t = getattr(self, task_name, None)
            if t and not t.done():
                t.cancel()
                try:
                    await asyncio.wait_for(t, timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass
                setattr(self, task_name, None)
        for info in self.workers.values():
            try:
                self.task_queue.put(None)
            except:
                pass
        loop = asyncio.get_event_loop()
        join_tasks = [
            loop.run_in_executor(None, lambda p=info.process: p.join(timeout=3))
            for info in self.workers.values()
        ]
        if join_tasks:
            await asyncio.gather(*join_tasks, return_exceptions=True)
        self.workers.clear()
        for tid, f in list(self._pending.items()):
            if not f.done():
                f.set_exception(Exception("Pool stopped"))
        self._pending.clear()

    def _cleanup_stale_conn_files(self):
        """清理 TdxW 目录中残留的 tms_remote_*.py 连接文件"""
        try:
            conn_dir = str(Path(self.config.dll_path).parent.parent)
            pattern = os.path.join(conn_dir, "tms_remote_*.py")
            stale = glob.glob(pattern)
            if stale:
                for f in stale:
                    try:
                        os.unlink(f)
                    except Exception:
                        pass
                self.logger.info("清理了 %d 个残留连接文件", len(stale))
        except Exception as e:
            self.logger.debug("清理连接文件时出错: %s", e)

    async def reinitialize(self, max_retries: int = 3, retry_delay: float = 1.0):
        """重启所有工作进程，内部重试直到 worker 全部启动（tdxw.exe 重试后调用）"""
        async with self._reinit_lock:
            return await self._reinitialize_impl(max_retries, retry_delay)

    async def _reinitialize_impl(self, max_retries: int = 3, retry_delay: float = 1.0):
        """实际的重初始化逻辑（须在 _reinit_lock 保护下调用）"""
        self.logger.info("正在重新初始化 TQ 工作池...")
        for attempt in range(max_retries):
            await self.stop()
            self._cleanup_stale_conn_files()
            await asyncio.sleep(0.5)
            self._drain_queue(self.task_queue)
            self._drain_queue(self.result_queue)
            await self.start()
            await asyncio.sleep(2)
            alive = sum(1 for info in self.workers.values() if info.process.is_alive())
            if alive >= self.config.min_workers:
                self.logger.info("TQ 工作池重新初始化成功（重试 %d/%d）", attempt + 1, max_retries)
                return
            self.logger.warning(
                "TQ 池重试 %d/%d: 仅 %d/%d worker 存活",
                attempt + 1, max_retries, alive, self.config.min_workers,
            )
            await asyncio.sleep(retry_delay)
        self.logger.error("TQ 工作池重新初始化失败，已达最大重试次数")

    def _drain_queue(self, q: mp.Queue):
        try:
            while True:
                q.get_nowait()
        except:
            pass

    async def _add_worker(self) -> int | None:
        if len(self.workers) >= self.config.max_workers:
            return None

        worker_id = self.next_worker_id
        self.next_worker_id += 1

        process = TqWorker(
            worker_id=worker_id,
            dll_path=self.config.dll_path,
            task_queue=self.task_queue,
            result_queue=self.result_queue,
        )
        info = WorkerInfo(id=worker_id, process=process, state=WorkerState.IDLE)
        self.workers[worker_id] = info
        process.start()
        return worker_id

    async def submit(self, method: str, *args, _timeout: int = 30, **kwargs) -> dict:
        if not self._running:
            return {"ErrorId": "-1", "Error": "Pool not running"}
        if self._reinitializing:
            return {"ErrorId": "-1", "Error": "Pool reinitializing, try again later"}

        task_id = self._next_task_id
        self._next_task_id += 1

        future = asyncio.Future()
        self._pending[task_id] = future
        self._last_activity_time = time.time()

        # P0-1: 轮询分配任务到空闲 worker（task_count 最低者）以支持 scale_down
        # 注意：多 worker 时选中的 worker 可能还在处理上一个任务，scale_down 仍需检查 task_count
        workers_by_count = sorted(self.workers.keys(), key=lambda wid: self._worker_task_counts.get(wid, 0))
        assigned_worker = workers_by_count[0] if workers_by_count else -1
        self._pending_task_workers[task_id] = assigned_worker
        if assigned_worker >= 0:
            self._worker_task_counts[assigned_worker] = self._worker_task_counts.get(assigned_worker, 0) + 1

        task = Task(id=task_id, method=method, args=args, kwargs=kwargs)
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self.task_queue.put, task)

        try:
            result = await asyncio.wait_for(future, timeout=_timeout)
            return result if isinstance(result, dict) else {"ErrorId": "0", "Data": result}
        except asyncio.TimeoutError:
            return {"ErrorId": "-2", "Error": f"Task {method} timeout"}
        finally:
            self._pending.pop(task_id, None)
            # P0-1: 如果 future 已从 _pending 移除（超时），对应 worker 的计数仍需清理
            self._pending_task_workers.pop(task_id, None)
            if assigned_worker >= 0:
                self._worker_task_counts[assigned_worker] = max(0, self._worker_task_counts.get(assigned_worker, 1) - 1)

    async def _result_loop(self):
        """在 asyncio 事件循环中处理 result_queue"""
        loop = asyncio.get_event_loop()
        while self._running:
            try:
                result = await loop.run_in_executor(
                    None, lambda: self.result_queue.get(timeout=0.5)
                )
            except queue.Empty:
                continue
            except Exception:
                continue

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
                self._worker_task_counts[wid] = max(0, self._worker_task_counts.get(wid, 1) - 1)

            # 清理过期的 pending
            expired = [tid for tid, f in self._pending.items() if f.done()]
            for tid in expired:
                self._pending.pop(tid, None)

    async def _scaling_loop(self):
        """后台自动伸缩：积压tasks扩容、空闲缩容"""
        SCALE_INTERVAL = 5       # 检查间隔（秒）
        SCALE_DOWN_IDLE = 30     # 空闲多久后缩容（秒）
        try:
            while self._running:
                await asyncio.sleep(SCALE_INTERVAL)
                if not self._running or self._reinitializing:
                    continue
                n_workers = len(self.workers)
                n_pending = len(self._pending)
                if n_pending >= n_workers and n_workers < self.config.max_workers:
                    added = await self.scale_up()
                    if added:
                        self.logger.info("弹性扩容: worker=%d→%d, pending=%d", n_workers, n_workers + 1, n_pending)
                elif n_pending == 0 and n_workers > self.config.min_workers:
                    idle_secs = time.time() - self._last_activity_time
                    if idle_secs > SCALE_DOWN_IDLE:
                        removed = await self.scale_down()
                        if removed:
                            self.logger.info("弹性缩容: worker=%d→%d", n_workers, n_workers - 1)
                elif n_pending > 0:
                    self._last_activity_time = time.time()
        except asyncio.CancelledError:
            pass

    async def scale_up(self):
        if len(self.workers) < self.config.max_workers:
            await self._add_worker()
            return True
        return False

    async def scale_down(self):
        if len(self.workers) <= self.config.min_workers:
            return False
        # P0-1: 只选择没有待处理任务的 worker（_worker_task_counts == 0）
        idle_workers = [wid for wid, info in self.workers.items() if self._worker_task_counts.get(wid, 0) == 0]
        if not idle_workers:
            self.logger.debug("scale_down 跳过: 所有 worker 仍有待处理任务")
            return False
        wid = idle_workers[0]
        info = self.workers[wid]
        try:
            self.task_queue.put(None)
        except:
            pass
        info.process.join(timeout=3)
        self.workers.pop(wid, None)
        self._worker_task_counts.pop(wid, None)
        self.logger.info("Worker-%d 已缩容", wid)
        return True
