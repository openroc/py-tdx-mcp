"""进程池管理"""
import asyncio
import multiprocessing as mp
import queue
from dataclasses import dataclass
from enum import Enum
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
        self.workers: dict[int, WorkerInfo] = {}
        self.task_queue: mp.Queue = mp.Queue()
        self.result_queue: mp.Queue = mp.Queue()
        self.next_worker_id = 0
        self._next_task_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._running = False

    async def start(self):
        self._running = True
        asyncio.create_task(self._result_loop())
        for _ in range(self.config.min_workers):
            await self._add_worker()

    async def stop(self):
        self._running = False
        for info in self.workers.values():
            try:
                self.task_queue.put(None)
            except:
                pass
        for info in self.workers.values():
            try:
                info.process.join(timeout=3)
            except:
                pass
        self.workers.clear()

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
        info = WorkerInfo(id=worker_id, process=process, state=WorkerState.INITIALIZING)
        self.workers[worker_id] = info
        process.start()

        loop = asyncio.get_event_loop()
        try:
            result = await loop.run_in_executor(
                None, lambda: self.result_queue.get(timeout=30)
            )
            if result.id == -1 and not result.success:
                return None
        except (queue.Empty, Exception):
            return None

        info.state = WorkerState.IDLE
        return worker_id

    async def submit(self, method: str, *args, **kwargs) -> dict:
        if not self._running:
            return {"ErrorId": "-1", "Error": "Pool not running"}

        task_id = self._next_task_id
        self._next_task_id += 1

        future = asyncio.Future()
        self._pending[task_id] = future

        task = Task(id=task_id, method=method, args=args, kwargs=kwargs)
        self.task_queue.put(task)

        try:
            result = await asyncio.wait_for(future, timeout=30)
            return result if isinstance(result, dict) else {"ErrorId": "0", "Data": result}
        except asyncio.TimeoutError:
            self._pending.pop(task_id, None)
            return {"ErrorId": "-2", "Error": f"Task {method} timeout"}
        finally:
            self._pending.pop(task_id, None)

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
            if future and not future.done():
                if result.success:
                    future.set_result(result.data)
                else:
                    future.set_exception(Exception(result.error))

            # 清理过期的 pending
            expired = [tid for tid, f in self._pending.items() if f.done()]
            for tid in expired:
                self._pending.pop(tid, None)

    async def scale_up(self):
        if len(self.workers) < self.config.max_workers:
            await self._add_worker()