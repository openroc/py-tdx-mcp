"""TQ Worker 子进程"""
import multiprocessing as mp
import queue
from dataclasses import dataclass
from typing import Any

from .tq.wrapper import TqWrapper


@dataclass
class Task:
    id: int
    method: str
    args: tuple
    kwargs: dict

@dataclass
class Result:
    id: int
    success: bool
    data: Any = None
    error: str = ""


class TqWorker(mp.Process):
    def __init__(self, worker_id: int, dll_path: str, task_queue: mp.Queue, result_queue: mp.Queue):
        super().__init__()
        self.worker_id = worker_id
        self.dll_path = dll_path
        self.task_queue = task_queue
        self.result_queue = result_queue
        self.tq: TqWrapper | None = None
        self.task_count = 0

    def run(self):
        self.tq = TqWrapper(self.dll_path)
        try:
            init_result = self.tq.initialize()
            if init_result.get("ErrorId") != "0":
                self.result_queue.put(Result(
                    id=-1, success=False, error=f"初始化失败: {init_result.get('Error')}"
                ))
                return
        except Exception as e:
            self.result_queue.put(Result(id=-1, success=False, error=f"DLL加载失败: {e}"))
            return

        while True:
            try:
                task = self.task_queue.get(timeout=1)
            except queue.Empty:
                continue

            if task is None:
                break

            try:
                result = self._call_method(task.method, task.args, task.kwargs)
                self.result_queue.put(Result(id=task.id, success=True, data=result))
            except Exception as e:
                self.result_queue.put(Result(id=task.id, success=False, error=str(e)))

            self.task_count += 1

        if self.tq:
            self.tq.close()

    def _call_method(self, method: str, args: tuple, kwargs: dict) -> Any:
        if self.tq is None:
            return {"ErrorId": "-1", "Error": "TQ not initialized"}
        if not hasattr(self.tq, method):
            return {"ErrorId": "-1", "Error": f"Unknown method: {method}"}
        func = getattr(self.tq, method)
        return func(*args, **kwargs)