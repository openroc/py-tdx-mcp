"""入参校验与 list_type/listType 双写法的行为用例。

这些是**行为**用例（不是文档一致性核对），覆盖：
- 非法入参要明确报错，而不是静默取默认值或返回不明所以的数据
- 上游文档的蛇形 ``list_type`` 与本地的驼峰 ``listType`` 两种写法都能用

用法::

    python -m pytest tests/test_param_validation.py -v -s

服务地址取环境变量 ``TDX_MCP_URL``（默认 ``http://localhost:3100``），
服务不可达时整组用例跳过。
"""
from __future__ import annotations

import json
import os

import httpx
import pytest

BASE_URL = os.environ.get("TDX_MCP_URL", "http://localhost:3100").rstrip("/")

VALID_CODE = "688318.SH"
VALID_SECTOR = "880081.SH"


def call(client, name: str, args: dict) -> dict:
    r = client.post(
        BASE_URL + "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        },
        timeout=120,
    )
    r.raise_for_status()
    return json.loads(r.json()["result"]["content"][0]["text"])


@pytest.fixture(scope="session")
def client():
    with httpx.Client(timeout=120) as c:
        try:
            c.get(BASE_URL + "/health", timeout=5)
        except Exception as exc:  # 服务没起 → 跳过，不算失败
            pytest.skip(f"MCP 服务不可达 {BASE_URL}（{exc}）")
        yield c


# --------------------------------------------------------------------------- market


def test_stock_list_rejects_non_numeric_market(client):
    """文档的 market 是数字市场代码；传字母时 DLL 会静默返回固定小列表。"""
    resp = call(client, "get_stock_list", {"market": "abc"})
    assert resp.get("ErrorId") == "-5", resp
    assert "market" in resp.get("Error", ""), resp


def test_stock_list_accepts_numeric_market(client):
    resp = call(client, "get_stock_list", {"market": "10"})
    assert resp.get("ErrorId") == "0", resp
    assert len(resp.get("Data") or []) > 100, resp


# --------------------------------------------------------------------------- list_type


def test_stock_list_accepts_both_list_type_spellings(client):
    """文档用 list_type，本地历史用 listType，两者都要生效。"""
    a = call(client, "get_stock_list", {"market": "10", "list_type": 1})
    b = call(client, "get_stock_list", {"market": "10", "listType": 1})
    assert a.get("ErrorId") == "0" and b.get("ErrorId") == "0", (a, b)
    assert a.get("Data") == b.get("Data"), "两种写法结果应一致"
    assert a.get("Data") and isinstance(a["Data"][0], dict), "list_type=1 应返回 Code/Name"


def test_sector_list_accepts_snake_case_list_type(client):
    """按文档传 list_type 不能被静默忽略（否则会取默认值 0，只返回代码）。"""
    snake = call(client, "get_sector_list", {"list_type": 1})
    camel = call(client, "get_sector_list", {"listType": 1})
    assert snake.get("ErrorId") == "0" and camel.get("ErrorId") == "0", (snake, camel)
    assert snake.get("Data") == camel.get("Data"), "两种写法结果应一致"
    assert snake.get("Data") and isinstance(snake["Data"][0], dict), "list_type=1 应返回 Code/Name"


def test_stock_list_in_sector_accepts_snake_case_list_type(client):
    snake = call(client, "get_stock_list_in_sector",
                 {"blockCode": VALID_SECTOR, "list_type": 1})
    camel = call(client, "get_stock_list_in_sector",
                 {"blockCode": VALID_SECTOR, "listType": 1})
    assert snake.get("ErrorId") == "0" and camel.get("ErrorId") == "0", (snake, camel)
    assert snake.get("Data") == camel.get("Data"), "两种写法结果应一致"


# --------------------------------------------------------------------------- dividend_type


def test_market_data_rejects_unknown_dividend_type(client):
    """文档只允许 none/front/back；非法值不能再静默回落成 0。"""
    resp = call(client, "get_market_data",
                {"stockList": [VALID_CODE], "period": "1d", "count": 1,
                 "dividendType": "xyz"})
    assert resp.get("ErrorId") == "-5", resp
    assert "复权" in resp.get("Error", ""), resp


def test_market_data_accepts_documented_dividend_types(client):
    for dt in ("none", "front", "back"):
        resp = call(client, "get_market_data",
                    {"stockList": [VALID_CODE], "period": "1d", "count": 1,
                     "dividendType": dt})
        assert resp.get("ErrorId") == "0", (dt, resp)


# --------------------------------------------------------------------------- 股票代码格式


def test_market_data_rejects_malformed_codes(client):
    """代码格式不对时给能看懂的错误，而不是 DLL 的 codestr error。"""
    resp = call(client, "get_market_data",
                {"stockList": ["600519", "ABC"], "period": "1d", "count": 1})
    assert resp.get("ErrorId") == "-5", resp
    assert "代码格式" in resp.get("Error", ""), resp
    assert set(resp.get("Errors") or {}) == {"600519", "ABC"}, resp


def test_market_data_still_accepts_valid_codes(client):
    """加了格式校验不能误伤正常请求。"""
    resp = call(client, "get_market_data",
                {"stockList": [VALID_CODE], "period": "1d", "count": 1})
    assert resp.get("ErrorId") == "0", resp
    assert VALID_CODE in (resp.get("Data") or {}), resp


def test_market_data_keeps_partial_results(client):
    """一部分代码非法时，合法的那部分照常返回，错误进 Errors。"""
    resp = call(client, "get_market_data",
                {"stockList": ["600519", VALID_CODE], "period": "1d", "count": 1})
    assert resp.get("ErrorId") == "0", resp
    assert VALID_CODE in (resp.get("Data") or {}), resp
    assert "600519" in (resp.get("Errors") or {}), resp


# --------------------------------------------------------------------------- get_gb_info


def test_gb_info_rejects_count_below_one(client):
    resp = call(client, "get_gb_info",
                {"stockCode": VALID_CODE, "dateList": ["20250102"], "count": 0})
    assert resp.get("ErrorId") == "-5", resp


def test_gb_info_rejects_empty_date_list(client):
    resp = call(client, "get_gb_info",
                {"stockCode": VALID_CODE, "dateList": [], "count": 1})
    assert resp.get("ErrorId") == "-5", resp


def test_gb_info_rejects_count_greater_than_date_list(client):
    """文档：date_list 的有效数据个数须不小于 count。"""
    resp = call(client, "get_gb_info",
                {"stockCode": VALID_CODE, "dateList": ["20250102"], "count": 2})
    assert resp.get("ErrorId") == "-5", resp


def test_gb_info_accepts_valid_arguments(client):
    resp = call(client, "get_gb_info",
                {"stockCode": VALID_CODE, "dateList": ["20250102"], "count": 1})
    assert resp.get("ErrorId") == "0", resp
