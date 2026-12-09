"""错误可见性：失败不能再被伪装成"成功 + 空数据"。

对应深度审核（2026-12）里"错误不被掩盖"那一组的修复：

- 专业数据族（``get_financial_data`` / ``get_gpjy_value`` / ``get_bkjy_value`` /
  ``get_gp_one_data`` 等）之前把每只股票的失败**静默丢弃**，并且恒定返回
  ``ErrorId:"0"``；现在全部失败返回 ``ErrorId:"-7"``，部分失败附带 ``Errors``。
- ``price_df`` 同上（之前全部失败也是"成功 + 空数据"）。
- ``get_market_updown_count`` 之前把池故障 / DLL 报错折算成 0，
  现在逐个指数检查，失败写进 ``Errors``。
- ``get_sector_list`` 之前恒返回 ``ErrorId:"0"``，客户端掉线会被伪装成
  "今天没有板块"。

用法::

    python -m pytest tests/test_error_visibility.py -v

服务地址取环境变量 ``TDX_MCP_URL``（默认 ``http://localhost:3100``）；
服务不可达时整组用例跳过。
"""
from __future__ import annotations

import json
import os

import httpx
import pytest

BASE_URL = os.environ.get("TDX_MCP_URL", "http://localhost:3100").rstrip("/")

#: DLL 对非法股票代码的固定报错（codestr error / stock_code error）
BAD_CODE = "BADCODE1"
GOOD_CODE = "688318.SH"


@pytest.fixture(scope="session")
def client():
    with httpx.Client(timeout=120) as c:
        try:
            c.get(BASE_URL + "/health", timeout=5)
        except Exception as exc:  # 服务没起 → 跳过，不算失败
            pytest.skip(f"MCP 服务不可达 {BASE_URL}（{exc}）")
        yield c


def call_tool(client, tool: str, args: dict) -> dict:
    """调用一个 MCP 工具，返回解析后的响应信封。"""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool, "arguments": args},
    }
    r = client.post(BASE_URL + "/mcp", json=payload, timeout=120)
    r.raise_for_status()
    body = r.json()
    if "error" in body:
        raise AssertionError(f"JSON-RPC 错误: {body['error']}")
    text = body["result"]["content"][0]["text"]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise AssertionError(f"响应不是 JSON: {text[:200]}")


# --------------------------------------------------------------------------- 专业数据族


def test_prodata_all_failed_is_not_success(client):
    """全部失败必须报错，不能返回"成功 + 空数据"。"""
    resp = call_tool(client, "get_financial_data", {
        "stockList": [BAD_CODE],
        "fieldList": ["FN193"],
        "startTime": "20240101",
    })
    assert resp.get("ErrorId") == "-7", f"全部失败却返回了成功: {resp}"
    assert BAD_CODE in (resp.get("Errors") or {}), f"失败明细里没有 {BAD_CODE}: {resp}"


def test_prodata_partial_failure_reports_errors(client):
    """部分失败：成功的那只照常返回，失败的那只进 Errors（不再静默消失）。"""
    resp = call_tool(client, "get_financial_data", {
        "stockList": [GOOD_CODE, BAD_CODE],
        "fieldList": ["FN193"],
        "startTime": "20240101",
    })
    assert resp.get("ErrorId") == "0", f"部分失败不该算整体失败: {resp}"
    data = resp.get("Data") or {}
    assert GOOD_CODE in data, f"成功的那只没返回: {resp}"
    assert BAD_CODE not in data, f"失败的股票不该出现在 Data 里: {resp}"
    assert BAD_CODE in (resp.get("Errors") or {}), f"失败明细里没有 {BAD_CODE}: {resp}"


def test_prodata_all_success_has_no_errors(client):
    """全部成功：保持旧形状（ErrorId:"0" + Data），不引入多余的 Errors。"""
    resp = call_tool(client, "get_financial_data", {
        "stockList": [GOOD_CODE],
        "fieldList": ["FN193"],
        "startTime": "20240101",
    })
    assert resp.get("ErrorId") == "0", resp
    assert GOOD_CODE in (resp.get("Data") or {}), resp
    assert not resp.get("Errors"), f"全部成功时不该有 Errors: {resp}"


# --------------------------------------------------------------------------- price_df


def test_price_df_all_failed_is_not_success(client):
    resp = call_tool(client, "price_df", {"stockList": [BAD_CODE], "period": "1d"})
    assert resp.get("ErrorId") == "-7", f"全部失败却返回了成功: {resp}"
    assert BAD_CODE in (resp.get("Errors") or {}), f"失败明细里没有 {BAD_CODE}: {resp}"


def test_price_df_partial_failure_reports_errors(client):
    resp = call_tool(client, "price_df", {"stockList": [GOOD_CODE, BAD_CODE], "period": "1d"})
    assert resp.get("ErrorId") == "0", resp
    data = (resp.get("Data") or {}).get("data") or {}
    assert GOOD_CODE in data, resp
    assert BAD_CODE in (resp.get("Errors") or {}), resp


# --------------------------------------------------------------------------- 聚合 / 板块


def test_updown_count_ok(client):
    """正常路径回归：三大指数 + Total 都要在。"""
    resp = call_tool(client, "get_market_updown_count", {})
    assert resp.get("ErrorId") == "0", resp
    data = resp.get("Data") or {}
    for label in ("Shanghai", "Shenzhen", "Beijing", "Total"):
        assert label in data, f"缺少 {label}: {resp}"
    assert not resp.get("Errors"), f"全部成功时不该有 Errors: {resp}"


def test_sector_list_ok(client):
    """板块列表正常返回（回归：改走 _normalize_response 后形状不变）。"""
    resp = call_tool(client, "get_sector_list", {"listType": 1})
    assert resp.get("ErrorId") == "0", resp
    data = resp.get("Data") or []
    assert isinstance(data, list) and data, f"板块列表为空: {resp}"
    assert "Code" in data[0] and "Name" in data[0], f"板块项形状变了: {data[0]}"
