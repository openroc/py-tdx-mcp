# TDX MCP Python 实现计划

> **For agentic workers:** Use superpowers:subagent-driven-development to implement this plan task-by-task.

**Goal:** Python 实现 TDX MCP Server，通过 `mcp-test-all.py` 测试

**Architecture:**
- HTTP 服务器监听 3100 端口，`/mcp` 端点处理 JSON-RPC 2.0 请求
- 多进程 TQ Worker 池（multiprocessing），主进程管理任务分发
- 标准 MCP 1.0 协议（protocolVersion: 2024-11-05）

**Tech Stack:** Python 3.10+, cffi (DLL调用), aiohttp (HTTP), asyncio

---

## 文件结构

```
py_tdx_mcp/
├── __init__.py
├── main.py           # 入口，aiohttp HTTP 服务器
├── config.py         # 配置
├── log.py            # 日志
├── pool.py           # 进程池管理
├── worker.py         # TQ Worker 子进程
├── tools.py          # 工具定义
└── tq/
    ├── __init__.py
    └── wrapper.py    # TQ DLL cffi 封装
```

---

## Task 1: 项目初始化

**Files:**
- Create: `pyproject.toml`
- Create: `py_tdx_mcp/__init__.py`

- [ ] **Step 1: 创建 pyproject.toml**

```toml
[project]
name = "py-tdx-mcp"
version = "0.1.0"
description = "Python TDX MCP Server"
requires-python = ">=3.10"
dependencies = [
    "cffi>=1.15.0",
    "aiohttp>=3.9.0",
]

[project.scripts]
tdx-mcp = "py_tdx_mcp.main:main"

[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"
```

- [ ] **Step 2: 创建 py_tdx_mcp/__init__.py**

```python
"""py-tdx-mcp: Python TDX MCP Server"""
__version__ = "0.1.0"
```

---

## Task 2: 配置和日志

**Files:**
- Create: `py_tdx_mcp/config.py`
- Create: `py_tdx_mcp/log.py`

- [ ] **Step 1: 创建 py_tdx_mcp/config.py**

```python
"""配置管理"""
import os
from dataclasses import dataclass

@dataclass
class Config:
    host: str = "0.0.0.0"
    port: int = 3100
    min_workers: int = 2
    max_workers: int = 8
    dll_path: str = ""
    auth_token: str | None = None
    
    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            host=os.environ.get("TDX_HOST", "0.0.0.0"),
            port=int(os.environ.get("TDX_PORT", "3100")),
            min_workers=int(os.environ.get("TDX_MIN_WORKERS", "2")),
            max_workers=int(os.environ.get("TDX_MAX_WORKERS", "8")),
            dll_path=os.environ.get("TDX_DLL_PATH", ""),
            auth_token=os.environ.get("MCP_AUTH_TOKEN"),
        )
```

- [ ] **Step 2: 创建 py_tdx_mcp/log.py**

```python
"""日志管理"""
import logging
import sys
from pathlib import Path
from datetime import date

def setup_logging(level: str = "INFO"):
    logger = logging.getLogger("tdx")
    logger.setLevel(getattr(logging, level))
    
    if logger.handlers:
        return logger
    
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
    
    ch = logging.StreamHandler(sys.stderr)
    ch.setLevel(logging.DEBUG)
    ch.setFormatter(fmt)
    logger.addHandler(ch)
    
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    fh = logging.FileHandler(log_dir / f"tdx-{date.today()}.log", encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    
    return logger
```

---

## Task 3: TQ DLL 封装

**Files:**
- Create: `py_tdx_mcp/tq/__init__.py`
- Create: `py_tdx_mcp/tq/wrapper.py`

```python
"""TQ DLL cffi 封装"""
import cffi
import json
from typing import Any

_ffi = cffi.FFI()

_ffi.cdef("""
    const char* InitConnect(const char* fileName, const char* dllPath, int runMode, int pythonVersion, int reInitialized);
    void CloseConnect(int runId, int runMode);
    const char* GetStockListInStr(int runId, const char* market, int timeout);
    const char* GetHISDATsInStr(int runId, const char* code, const char* startTime, const char* endTime, 
                                const char* period, int dividendType, int count, int timeout);
    const char* GetREPORTInStr(int runId, const char* code, int timeout);
    const char* GetSTOCKInStr(int runId, const char* code, int timeout);
    const char* GetBlockListInStr(int runId, int timeout);
    const char* GetBlockStocksInStr(int runId, const char* blockCode, int timeout);
    const char* GetProDataInStr(int runId, const char* jsonStr, int timeout);
    const char* ReFreshCacheAll(int runId, int timeout);
    const char* ReFreshCacheKLine(int runId, const char* codes, const char* period, int timeout);
    const char* UserBlockControl(int runId, int type, const char* code, const char* name, int timeout);
    const char* GetCBINFOInStr(int runId, const char* code, int timeout);
    const char* GetMoreInfoInStr(int runId, const char* code, int timeout);
    const char* GetGbInfoInStr(int runId, const char* code, int timeout);
    const char* GetIPOINFOInStr(int runId, int type, int date, int timeout);
    const char* GetUserBlockInStr(int runId, int timeout);
    const char* GetGPBlockInStr(int runId, const char* code, int timeout);
    const char* GetTradeCalendarInStr(int runId, const char* market, const char* startTime, const char* endTime, int count, int timeout);
    const char* TdxFuncMain(int runId, int type, const char* jsonStr, int timeout);
    const char* ExecToTdx(int runId, const char* cmd, int timeout);
""")


def _b(s) -> bytes:
    return s.encode("utf-8") if isinstance(s, str) else s or b""

def _s(b) -> str:
    return b.decode("utf-8") if isinstance(b, bytes) else b

def _parse(raw) -> dict:
    text = _s(raw) if isinstance(raw, bytes) else raw
    try:
        return json.loads(text)
    except:
        return {"ErrorId": "-1", "Error": f"Invalid: {text[:200]}"}


class TqWrapper:
    def __init__(self, dll_path: str, connection_path: str = ""):
        self.dll_path = dll_path
        self.connection_path = connection_path
        self._lib = None
        self._run_id = None
        
    def load(self):
        if self._lib is not None:
            return
        self._lib = _ffi.dlopen(self.dll_path)
        
    def initialize(self) -> dict:
        self.load()
        result = self._lib.InitConnect(_b(self.connection_path), _b(self.dll_path), 1, 0, 0)
        data = _parse(result)
        if data.get("ErrorId") == "0":
            self._run_id = data.get("RunId")
        return data
    
    def close(self):
        if self._lib and self._run_id is not None:
            self._lib.CloseConnect(self._run_id, 1)
            self._run_id = None
    
    def get_stock_list(self, market: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetStockListInStr(self._run_id, _b(market), timeout))
    
    def get_market_data(self, code: str, start_time: str, end_time: str, period: str, 
                        dividend_type: int = 0, count: int = -1, timeout: int = 30) -> dict:
        return _parse(self._lib.GetHISDATsInStr(
            self._run_id, _b(code), _b(start_time), _b(end_time), _b(period), dividend_type, count, timeout))
    
    def get_trading_calendar(self, market: str, start_time: str, end_time: str, 
                             count: int = -1, timeout: int = 30) -> dict:
        return _parse(self._lib.GetTradeCalendarInStr(
            self._run_id, _b(market), _b(start_time), _b(end_time), count, timeout))
    
    def get_sector_list(self, timeout: int = 30) -> dict:
        return _parse(self._lib.GetBlockListInStr(self._run_id, timeout))
    
    def get_stock_list_in_sector(self, block_code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetBlockStocksInStr(self._run_id, _b(block_code), timeout))
    
    def get_stock_info(self, code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetSTOCKInStr(self._run_id, _b(code), timeout))
    
    def get_market_snapshot(self, code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetREPORTInStr(self._run_id, _b(code), timeout))
    
    def get_more_info(self, code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetMoreInfoInStr(self._run_id, _b(code), timeout))
    
    def get_relation(self, code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetGPBlockInStr(self._run_id, _b(code), timeout))
    
    def get_gb_info(self, code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetGbInfoInStr(self._run_id, _b(code), timeout))
    
    def refresh_cache(self, timeout: int = 30) -> dict:
        return _parse(self._lib.ReFreshCacheAll(self._run_id, timeout))
    
    def refresh_kline(self, codes: list[str], period: str, timeout: int = 30) -> dict:
        return _parse(self._lib.ReFreshCacheKLine(self._run_id, _b(",".join(codes)), _b(period), timeout))
    
    def get_financial_data(self, json_str: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))
    
    def send_user_block(self, stocks: list, block_code: str, block_name: str, op_type: int, timeout: int = 30) -> dict:
        return _parse(self._lib.UserBlockControl(self._run_id, op_type, _b(",".join(stocks)), _b(block_name), timeout))
    
    def send_message(self, msg: str, timeout: int = 30) -> dict:
        return _parse(self._lib.TdxFuncMain(self._run_id, 1, _b(msg), timeout))
    
    def get_cb_info(self, code: str, timeout: int = 30) -> dict:
        return _parse(self._lib.GetCBINFOInStr(self._run_id, _b(code), timeout))
    
    def get_ipo_info(self, ipo_type: int, ipo_date: int, timeout: int = 30) -> dict:
        return _parse(self._lib.GetIPOINFOInStr(self._run_id, ipo_type, ipo_date, timeout))
    
    def get_user_block(self, timeout: int = 30) -> dict:
        return _parse(self._lib.GetUserBlockInStr(self._run_id, timeout))
    
    def create_sector(self, block_code: str, block_name: str, timeout: int = 30) -> dict:
        return self.send_user_block([], block_code, block_name, 1, timeout)
    
    def delete_sector(self, block_code: str, block_name: str = "", timeout: int = 30) -> dict:
        return self.send_user_block([], block_code, block_name, 3, timeout)
    
    def rename_sector(self, block_code: str, new_name: str, timeout: int = 30) -> dict:
        return self.send_user_block([], block_code, new_name, 2, timeout)
    
    def clear_sector(self, block_code: str, timeout: int = 30) -> dict:
        return self.send_user_block([], block_code, "", 4, timeout)
    
    def health_check(self) -> bool:
        try:
            result = self.get_trading_calendar("SH", "", "")
            return result.get("ErrorId") == "0"
        except:
            return False
```

---

## Task 4: Worker 子进程

**Files:**
- Create: `py_tdx_mcp/worker.py`

```python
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
```

---

## Task 5: 进程池管理

**Files:**
- Create: `py_tdx_mcp/pool.py`

```python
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
        self._result_loop_task: asyncio.Task | None = None
        
    async def start(self):
        self._running = True
        for _ in range(self.config.min_workers):
            await self._add_worker()
        self._result_loop_task = asyncio.create_task(self._result_loop())
    
    async def stop(self):
        self._running = False
        if self._result_loop_task:
            self._result_loop_task.cancel()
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
        
        try:
            result = self.result_queue.get(timeout=30)
            if result.id == -1 and not result.success:
                return None
        except queue.Empty:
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
            return {"ErrorId": "-2", "Error": f"Task {method} timeout"}
        finally:
            self._pending.pop(task_id, None)
    
    async def _result_loop(self):
        while self._running:
            try:
                while True:
                    try:
                        result: Result = self.result_queue.get_nowait()
                    except queue.Empty:
                        break
                    
                    future = self._pending.get(result.id)
                    if future and not future.done():
                        if result.success:
                            future.set_result(result.data)
                        else:
                            future.set_exception(Exception(result.error))
            except Exception:
                pass
            await asyncio.sleep(0.01)
    
    async def scale_up(self):
        if len(self.workers) < self.config.max_workers:
            await self._add_worker()
```

---

## Task 6: 工具定义

**Files:**
- Create: `py_tdx_mcp/tools.py`

```python
"""MCP 工具定义"""

def get_tools():
    return [
        {"name": "get_market_data", "description": "获取K线数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "period": {"type": "string"}, "startTime": {"type": "string"}, "endTime": {"type": "string"}, "count": {"type": "number"}, "dividendType": {"type": "string"}, "fillData": {"type": "boolean"}}, "required": ["stockList", "period"]}},
        {"name": "get_market_snapshot", "description": "获取市场快照", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}, "fieldList": {"type": "array", "items": {"type": "string"}}}, "required": ["stockCode"]}},
        {"name": "get_market_updown_count", "description": "获取市场涨跌家数", "inputSchema": {"type": "object", "properties": {}}},
        {"name": "get_stock_list", "description": "获取股票列表", "inputSchema": {"type": "object", "properties": {"market": {"type": "string"}, "list_type": {"type": "number"}}, "required": ["market"]}},
        {"name": "get_trading_calendar", "description": "获取交易日历", "inputSchema": {"type": "object", "properties": {"market": {"type": "string"}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["market", "startTime", "endTime"]}},
        {"name": "get_trading_dates", "description": "获取交易日列表", "inputSchema": {"type": "object", "properties": {"market": {"type": "string"}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["market", "startTime", "endTime"]}},
        {"name": "get_divid_factors", "description": "获取分红数据", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["stockCode", "startTime", "endTime"]}},
        {"name": "price_df", "description": "获取K线DataFrame", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "period": {"type": "string"}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["stockList", "period"]}},
        {"name": "get_sector_list", "description": "获取板块列表", "inputSchema": {"type": "object", "properties": {"listType": {"type": "number"}}}},
        {"name": "get_stock_list_in_sector", "description": "获取板块成份股", "inputSchema": {"type": "object", "properties": {"blockCode": {"type": "string"}, "blockType": {"type": "number"}, "listType": {"type": "number"}}, "required": ["blockCode"]}},
        {"name": "get_stock_info", "description": "获取股票信息", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}, "fieldList": {"type": "array", "items": {"type": "string"}}}, "required": ["stockCode"]}},
        {"name": "get_financial_data", "description": "获取财务数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}, "startTime": {"type": "string"}, "endTime": {"type": "string"}, "reportType": {"type": "string"}}, "required": ["stockList", "fieldList"]}},
        {"name": "get_financial_data_by_date", "description": "按日期获取财务数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}, "year": {"type": "number"}, "mmdd": {"type": "number"}}, "required": ["stockList", "fieldList", "year", "mmdd"]}},
        {"name": "get_gpjy_value", "description": "获取股票经营数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["stockList"]}},
        {"name": "get_gpjy_value_by_date", "description": "按日期获取经营数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}, "year": {"type": "number"}, "mmdd": {"type": "number"}}, "required": ["stockList", "fieldList", "year", "mmdd"]}},
        {"name": "get_bkjy_value", "description": "获取板块经营数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["stockList"]}},
        {"name": "get_bkjy_value_by_date", "description": "按日期获取板块经营数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}, "year": {"type": "number"}, "mmdd": {"type": "number"}}, "required": ["stockList", "fieldList", "year", "mmdd"]}},
        {"name": "get_scjy_value", "description": "获取市场经营数据", "inputSchema": {"type": "object", "properties": {"fieldList": {"type": "array", "items": {"type": "string"}}, "startTime": {"type": "string"}, "endTime": {"type": "string"}}, "required": ["fieldList"]}},
        {"name": "get_scjy_value_by_date", "description": "按日期获取市场经营数据", "inputSchema": {"type": "object", "properties": {"fieldList": {"type": "array", "items": {"type": "string"}}, "year": {"type": "number"}, "mmdd": {"type": "number"}}, "required": ["fieldList", "year", "mmdd"]}},
        {"name": "get_gp_one_data", "description": "获取一致预期数据", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "fieldList": {"type": "array", "items": {"type": "string"}}}, "required": ["stockList", "fieldList"]}},
        {"name": "get_cb_info", "description": "获取可转债信息", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}}, "required": ["stockCode"]}},
        {"name": "get_ipo_info", "description": "获取新股信息", "inputSchema": {"type": "object", "properties": {"ipoType": {"type": "number"}, "ipoDate": {"type": "number"}}, "required": ["ipoType", "ipoDate"]}},
        {"name": "get_more_info", "description": "获取更多股票信息", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}}, "required": ["stockCode"]}},
        {"name": "send_user_block", "description": "发送自选股", "inputSchema": {"type": "object", "properties": {"stocks": {"type": "array", "items": {"type": "string"}}, "blockCode": {"type": "string"}, "show": {"type": "boolean"}}, "required": ["stocks"]}},
        {"name": "send_message", "description": "发送消息", "inputSchema": {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}},
        {"name": "create_sector", "description": "创建板块", "inputSchema": {"type": "object", "properties": {"blockCode": {"type": "string"}, "blockName": {"type": "string"}}, "required": ["blockCode", "blockName"]}},
        {"name": "delete_sector", "description": "删除板块", "inputSchema": {"type": "object", "properties": {"blockCode": {"type": "string"}}, "required": ["blockCode"]}},
        {"name": "rename_sector", "description": "重命名板块", "inputSchema": {"type": "object", "properties": {"blockCode": {"type": "string"}, "blockName": {"type": "string"}}, "required": ["blockCode", "blockName"]}},
        {"name": "clear_sector", "description": "清空板块", "inputSchema": {"type": "object", "properties": {"blockCode": {"type": "string"}}, "required": ["blockCode"]}},
        {"name": "get_relation", "description": "获取股票板块关联", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}}, "required": ["stockCode"]}},
        {"name": "get_gb_info", "description": "获取股本数据", "inputSchema": {"type": "object", "properties": {"stockCode": {"type": "string"}, "dateList": {"type": "array", "items": {"type": "string"}}, "count": {"type": "number"}}, "required": ["stockCode", "dateList", "count"]}},
        {"name": "refresh_cache", "description": "刷新缓存", "inputSchema": {"type": "object", "properties": {}}},
        {"name": "refresh_kline", "description": "刷新K线", "inputSchema": {"type": "object", "properties": {"stockList": {"type": "array", "items": {"type": "string"}}, "period": {"type": "string"}}, "required": ["stockList", "period"]}},
    ]
```

---

## Task 7: 主入口 HTTP 服务器

**Files:**
- Create: `py_tdx_mcp/main.py`

```python
"""主入口，aiohttp HTTP 服务器"""
import asyncio
import json
import uuid
from aiohttp import web

from .config import Config
from .log import setup_logging
from .pool import PoolManager
from .tools import get_tools


async def handle_mcp(request):
    config: Config = request.app["config"]
    pool: PoolManager = request.app["pool"]
    logger = request.app["logger"]
    
    # 认证检查
    if config.auth_token:
        auth_header = request.headers.get("Authorization", "")
        expected = f"Bearer {config.auth_token}"
        if auth_header != expected:
            return web.json_response({"error": "Unauthorized"}, status=401)
    
    try:
        body = await request.json()
    except:
        return web.json_response({"error": "Invalid JSON"}, status=400)
    
    method = body.get("method")
    msg_id = body.get("id")
    params = body.get("params", {})
    
    # MCP 初始化
    if method == "initialize":
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tdx-mcp", "version": "0.1.0"}
            }
        })
    
    # 工具列表
    if method == "tools/list":
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": get_tools()}
        })
    
    # 工具调用
    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        
        try:
            result = await pool.submit(tool_name, arguments)
        except Exception as e:
            logger.error(f"Tool call error: {e}")
            result = {"ErrorId": "-1", "Error": str(e)}
        
        # 统一响应格式
        content = [{"type": "text", "text": json.dumps(result)}]
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"content": content}
        })
    
    return web.json_response({
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": "Method not found"}
    })


async def handle_health(request):
    pool: PoolManager = request.app["pool"]
    return web.json_response({
        "status": "ok",
        "workers": len(pool.workers) if pool.workers else 0,
        "running": pool._running if hasattr(pool, '_running') else False
    })


async def init_app(config: Config, pool: PoolManager, logger):
    app = web.Application()
    app["config"] = config
    app["pool"] = pool
    app["logger"] = logger
    
    app.router.add_post("/mcp", handle_mcp)
    app.router.add_get("/health", handle_health)
    
    return app


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="TDX MCP Server")
    parser.add_argument("--http", action="store_true", help="启用 HTTP 模式")
    parser.add_argument("--port", type=int, default=3100, help="端口")
    parser.add_argument("--dll-path", type=str, default="", help="TQ DLL 路径")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARN", "ERROR"])
    args = parser.parse_args()
    
    logger = setup_logging(args.log_level)
    config = Config.from_env()
    config.port = args.port
    if args.dll_path:
        config.dll_path = args.dll_path
    
    logger.info(f"TDX MCP Server 启动 (port={config.port})")
    
    pool = PoolManager(config)
    await pool.start()
    
    try:
        app = await init_app(config, pool, logger)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, config.host, config.port)
        await site.start()
        logger.info(f"服务运行在 http://{config.host}:{config.port}")
        
        # 保持运行
        await asyncio.Event().wait()
    finally:
        await pool.stop()


if __name__ == "__main__":
    asyncio.run(main())
```

---

## Task 8: 验证和测试

- [ ] **Step 1: 启动服务器**

```bash
cd H:/code/py-tdx-mcp
python -m py_tdx_mcp.main --dll-path "C:/path/to/TdxW.exe" --port 3100
```

- [ ] **Step 2: 运行测试**

```bash
cd H:/code/node-tdx-mcp
python src/bin/mcp-test-all.py --host localhost --port 3100
```

Expected: 所有测试通过