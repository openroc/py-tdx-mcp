"""上游 ErrorId=20（TQ 会话失效）的语义对齐。

官方 ``tqcenter.py::_json_loads_with_errorid_guard`` 在三处解析点拦截 ErrorId=20，
命中后 ``close()`` 连接并 ``SystemExit`` 终止整个程序。本服务是多 worker 常驻进程，
整体自杀会连带打断其它 worker 的在途请求，因此映射为：

* 当前 worker 关闭连接并退出（退出码 ``TQ_FATAL_EXIT_CODE``），由池补一个新 worker；
* 在途任务回一个**保留 ErrorId=20** 的错误信封（不能吞成通用错误）。

官方对初始化不走拦截器（原始 ``json.loads``），这里保持一致。
"""
import asyncio
import json
import logging
import queue

import pytest

from py_tdx_mcp.config import Config
from py_tdx_mcp.pool import PoolManager
from py_tdx_mcp.tq.wrapper import (
    FATAL_ERROR_ID,
    TqFatalError,
    TqWrapper,
    _check_fatal,
)
from py_tdx_mcp.worker import TQ_FATAL_EXIT_CODE, Task, TqWorker


def _resp(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def _wrapper() -> TqWrapper:
    """一个不加载 DLL、只把 run_id 设好的 wrapper。"""
    w = TqWrapper("dummy.dll")
    w._run_id = 7
    return w


class FakeLib:
    """假的 DLL 导出集合。"""

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def GetTdxDataStr(self, run_id, body, timeout):
        self.calls.append(body)
        return _resp(self.payload)

    def SetMsgToMain(self, run_id, body, timeout):
        self.calls.append(body)
        return _resp(self.payload)

    def InitConnect(self, body):
        self.calls.append(body)
        return _resp(self.payload)


# ======== _check_fatal ========

@pytest.mark.parametrize("error_id", ["20", 20])
def test_check_fatal_raises_on_errorid_20(error_id):
    with pytest.raises(TqFatalError) as ei:
        _check_fatal({"ErrorId": error_id, "Error": "会话已失效"})
    assert "TQ接口返回ErrorId=20" in str(ei.value)
    assert "会话已失效" in str(ei.value)
    assert ei.value.error_id == FATAL_ERROR_ID


def test_check_fatal_falls_back_to_msg_field():
    """官方取消息的顺序：Error → Msg → 固定文案。"""
    with pytest.raises(TqFatalError) as ei:
        _check_fatal({"ErrorId": "20", "Msg": "run_id 已失效"})
    assert "run_id 已失效" in str(ei.value)


def test_check_fatal_default_message():
    with pytest.raises(TqFatalError) as ei:
        _check_fatal({"ErrorId": "20"})
    assert str(ei.value) == "TQ接口返回ErrorId=20: ErrorId=20"


@pytest.mark.parametrize("data", [
    {"ErrorId": "0", "Value": {"a": 1}},
    {"ErrorId": "5", "Error": "客户端没有L2权限"},
    {"ErrorId": "19"},
    {"Value": {"a": 1}},
    "not-a-dict",
    None,
])
def test_check_fatal_ignores_other_payloads(data):
    """非 20 的应答（包括没有 ErrorId 的正常应答）不能误伤。"""
    _check_fatal(data)


# ======== _call 的三个拦截点 ========

def test_call_raises_on_first_page_errorid_20():
    """拦截点 1（官方 tqcenter.py:482）：首段应答。"""
    w = _wrapper()

    def func(run_id, body, timeout):
        return _resp({"ErrorId": "20", "Error": "会话已失效"})

    with pytest.raises(TqFatalError):
        w._call(func, {"type": 1}, 1000)


def test_call_raises_on_continuation_page_errorid_20():
    """拦截点 2（官方 tqcenter.py:519）：续段应答。"""
    w = _wrapper()
    responses = [
        _resp({"TPythPaged": True, "page_token": "t1", "has_more": True,
               "next_page_offset": 100,
               "page_data": json.dumps({"ErrorId": "0", "Value": {"a": 1}})}),
        _resp({"ErrorId": "20", "Error": "会话已失效"}),
    ]

    def func(run_id, body, timeout):
        return responses.pop(0)

    with pytest.raises(TqFatalError):
        w._call(func, {"type": 1}, 1000)


def test_call_raises_on_merged_payload_errorid_20():
    """拦截点 3（官方 tqcenter.py:521）：分页拼接后的业务应答。"""
    w = _wrapper()

    def func(run_id, body, timeout):
        return _resp({"TPythPaged": True, "page_token": "t1", "has_more": False,
                      "page_data": json.dumps({"ErrorId": "20", "Error": "会话已失效"})})

    with pytest.raises(TqFatalError):
        w._call(func, {"type": 1}, 1000)


def test_call_passes_through_normal_response():
    """正常应答不能被拦截。"""
    w = _wrapper()

    def func(run_id, body, timeout):
        return _resp({"ErrorId": "0", "Value": {"a": 1}})

    out = w._call(func, {"type": 1}, 1000)
    assert out["ErrorId"] == "0"
    assert out["Value"] == {"a": 1}


def test_batch_path_is_intercepted():
    """批量路径同样命中拦截（官方 _call_stock_batch_json_all_pages 走同一个分页函数）。"""
    w = TqWrapper("dummy.dll")
    w._run_id = 7
    w._lib = FakeLib({"ErrorId": "20", "Error": "会话已失效"})
    with pytest.raises(TqFatalError):
        w.get_stock_info_batch(["600000.SH"])


def test_initialize_does_not_raise_on_errorid_20(tmp_path):
    """官方初始化走原始 json.loads（tqcenter.py:884-900），不经过拦截器。"""
    w = TqWrapper("dummy.dll", connection_path=str(tmp_path))
    w._lib = FakeLib({"ErrorId": "20", "Error": "会话已失效"})
    data = w.initialize()
    assert data["ErrorId"] == "20"
    assert w._run_id == -1


# ======== worker 侧 ========

class _FakeQueue:
    """够用的假队列：get 按顺序吐，put 收起来。"""

    def __init__(self, items=None):
        self.items = list(items or [])
        self.puts = []

    def get(self, timeout=None):
        if not self.items:
            raise queue.Empty
        return self.items.pop(0)

    def put(self, item):
        self.puts.append(item)


class FakeTq:
    """替身：初始化与预热都成功，``boom`` 抛 TqFatalError。"""

    instances = []

    def __init__(self, dll_path):
        self.dll_path = dll_path
        self.closed = False
        FakeTq.instances.append(self)

    def initialize(self):
        return {"ErrorId": "0", "run_id": 1}

    def get_market_data(self, *args, **kwargs):
        return {"ErrorId": "0"}

    def get_trading_calendar(self, *args, **kwargs):
        return {"ErrorId": "0"}

    def boom(self):
        raise TqFatalError("TQ接口返回ErrorId=20: 会话已失效")

    def close(self):
        self.closed = True


def test_worker_reports_errorid_20_and_exits(monkeypatch):
    """命中 ErrorId=20：在途任务拿到保留 ErrorId 的信封，连接关闭，worker 退出。"""
    monkeypatch.setattr("py_tdx_mcp.worker.TqWrapper", FakeTq)
    FakeTq.instances.clear()
    task_queue = _FakeQueue([Task(id=42, method="boom", args=(), kwargs={})])
    result_queue = _FakeQueue()
    log_queue = _FakeQueue()

    logger = logging.getLogger("tdx")
    saved_handlers = list(logger.handlers)
    saved_level = logger.level
    saved_propagate = logger.propagate
    try:
        worker = TqWorker(1, "dummy.dll", task_queue, result_queue, log_queue=log_queue)
        with pytest.raises(SystemExit) as ei:
            worker.run()
    finally:
        logger.handlers = saved_handlers
        logger.setLevel(saved_level)
        logger.propagate = saved_propagate

    # 退出码标明"TQ 会话失效"，父进程据此区分普通崩溃
    assert ei.value.code == TQ_FATAL_EXIT_CODE

    # 在途任务的结果保留上游 ErrorId=20（不吞成通用错误）
    assert len(result_queue.puts) == 1
    result = result_queue.puts[0]
    assert result.id == 42
    assert result.success is True
    assert result.data["ErrorId"] == FATAL_ERROR_ID
    assert "ErrorId=20" in result.data["Error"]

    # 连接已关闭
    assert FakeTq.instances[-1].closed is True


@pytest.mark.asyncio
async def test_fail_tasks_of_worker_message_names_session_loss():
    """worker 因会话失效退出时，在途任务的提示要写明原因。"""
    pool = PoolManager(Config())
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    pool._pending[7] = future
    pool._pending_task_workers[7] = 3

    pool._fail_tasks_of_worker(3, "TQ 会话失效（上游 ErrorId=20）")

    assert future.done()
    with pytest.raises(Exception) as ei:
        await future
    assert "TQ 会话失效" in str(ei.value)
    assert "ErrorId=20" in str(ei.value)
    assert pool._pending == {}
    assert pool._pending_task_workers == {}


@pytest.mark.asyncio
async def test_fail_tasks_of_worker_default_message_unchanged():
    """普通崩溃的提示保持原样（不牵扯无关改动）。"""
    pool = PoolManager(Config())
    loop = asyncio.get_running_loop()
    future = loop.create_future()
    pool._pending[7] = future
    pool._pending_task_workers[7] = 3

    pool._fail_tasks_of_worker(3)

    with pytest.raises(Exception) as ei:
        await future
    assert str(ei.value) == "Worker-3 已退出，任务中断"
