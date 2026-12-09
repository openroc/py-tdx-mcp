"""协议健壮性：畸形 JSON-RPC 请求与缺参请求都要有明确的错误，不许 500。

对应深度审核（2026-12）里"协议健壮性"那一组：

- 请求体不是对象 / ``params`` 不是对象 / ``arguments`` 不是对象
  → JSON-RPC ``-32600`` / ``-32602``（之前是 HTTP 500 或把 Python 的
  异常字符串回给客户端）
- 非法 JSON → ``-32700``
- ``notifications/initialized`` → 202（之前回 ``-32601 Method not found``）
- schema 声明必填的参数没传 → ``ErrorId:"-5"``
- ``count="abc"`` 之类非法整数 → ``ErrorId:"-5"``（不再静默变成 -1 = 拉全量）
- 列表参数传字符串 → 视为单个元素（不再被拆成字符）

用法::

    python -m pytest tests/test_protocol_robustness.py -v

服务地址取环境变量 ``TDX_MCP_URL``（默认 ``http://localhost:3100``）；
服务不可达时整组用例跳过。
"""
from __future__ import annotations

import json
import os

import httpx
import pytest

BASE_URL = os.environ.get("TDX_MCP_URL", "http://localhost:3100").rstrip("/")

VALID_CODE = "688318.SH"


@pytest.fixture(scope="session")
def client():
    with httpx.Client(timeout=120) as c:
        try:
            c.get(BASE_URL + "/health", timeout=5)
        except Exception as exc:  # 服务没起 → 跳过，不算失败
            pytest.skip(f"MCP 服务不可达 {BASE_URL}（{exc}）")
        yield c


def post_raw(client, payload, **kw):
    """原样 POST 一个请求体（不保证是合法 JSON-RPC）。"""
    return client.post(BASE_URL + "/mcp", content=payload, **kw)


def call_tool(client, tool: str, args: dict) -> dict:
    r = client.post(
        BASE_URL + "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": args},
        },
        timeout=120,
    )
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        raise AssertionError(f"JSON-RPC 错误: {body['error']}")
    return json.loads(body["result"]["content"][0]["text"])


# --------------------------------------------------------------------------- JSON-RPC 层


def test_invalid_json_returns_parse_error(client):
    r = post_raw(client, b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == -32700, r.text


def test_body_not_object_returns_invalid_request(client):
    r = post_raw(client, b"[1,2,3]", headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == -32600, r.text


def test_null_params_returns_invalid_params(client):
    r = post_raw(client, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": None}),
                 headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == -32602, r.text


def test_null_arguments_is_treated_as_no_arguments(client):
    """arguments=null 按"没传参数"处理：报缺参，而不是 500 或内部异常原文。"""
    r = post_raw(client, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": "get_stock_info",
                                                "arguments": None}}),
                 headers={"Content-Type": "application/json"})
    assert r.status_code == 200, r.text
    resp = json.loads(r.json()["result"]["content"][0]["text"])
    assert resp.get("ErrorId") == "-5", resp
    assert "必填" in resp.get("Error", ""), resp


def test_string_arguments_returns_invalid_params(client):
    r = post_raw(client, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": "get_stock_info",
                                                "arguments": "oops"}}),
                 headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    assert r.json()["error"]["code"] == -32602, r.text


def test_notifications_initialized_is_accepted(client):
    """MCP 握手必经的 initialized 通知，不该被回 Method not found。"""
    r = post_raw(client, json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                 headers={"Content-Type": "application/json"})
    assert r.status_code == 202, r.text
    assert r.content == b"", r.text


def test_unknown_method_still_method_not_found(client):
    r = post_raw(client, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "no/such/method"}),
                 headers={"Content-Type": "application/json"})
    assert r.json()["error"]["code"] == -32601, r.text


# --------------------------------------------------------------------------- 必填参数


@pytest.mark.parametrize("tool,args", [
    ("get_market_snapshot", {}),
    ("get_trading_calendar", {}),
    ("get_trading_dates", {}),
    ("get_divid_factors", {}),
    ("get_stock_info", {}),
    ("get_more_info", {}),
    ("get_relation", {}),
    ("get_cb_info", {}),
    ("get_scjy_value", {}),
    ("formula_zb", {"formulaName": "MACD"}),
])
def test_missing_required_param_is_invalid_param(client, tool, args):
    """schema 声明了必填的，没传就该回 -5，而不是带着默认值继续调 DLL。"""
    resp = call_tool(client, tool, args)
    assert resp.get("ErrorId") == "-5", f"{tool}: {resp}"
    assert "必填" in resp.get("Error", ""), f"{tool}: {resp}"


def test_empty_stock_list_is_invalid_param(client):
    resp = call_tool(client, "get_market_data", {"stockList": [], "period": "1d"})
    assert resp.get("ErrorId") == "-5", resp


def test_missing_period_is_invalid_param(client):
    resp = call_tool(client, "get_market_data", {"stockList": [VALID_CODE]})
    assert resp.get("ErrorId") == "-5", resp


# --------------------------------------------------------------------------- 数值/列表入参


def test_non_integer_count_is_invalid_param(client):
    """count="abc" 不能再静默变成 -1（= 拉全量历史）。"""
    resp = call_tool(client, "get_market_data",
                     {"stockList": [VALID_CODE], "period": "1d", "count": "abc"})
    assert resp.get("ErrorId") == "-5", resp


def test_string_count_is_accepted_as_number(client):
    """count="10" 是合法的数字写法，不该被当成非法。"""
    resp = call_tool(client, "get_market_data",
                     {"stockList": [VALID_CODE], "period": "1d", "count": "10"})
    assert resp.get("ErrorId") == "0", resp


def test_non_integer_trading_dates_count_is_invalid_param(client):
    resp = call_tool(client, "get_trading_dates",
                     {"market": "SH", "startTime": "20251201",
                      "endTime": "20251231", "count": "abc"})
    assert resp.get("ErrorId") == "-5", resp


def test_stock_list_string_is_not_split_into_characters(client):
    """stockList 传字符串应视为 1 只股票，而不是被拆成 9 个字符。"""
    resp = call_tool(client, "get_market_data",
                     {"stockList": VALID_CODE, "period": "1d", "count": 1})
    assert resp.get("ErrorId") == "0", resp
    data = resp.get("Data") or {}
    assert list(data) == [VALID_CODE], f"股票代码被拆开了: {list(data)}"
