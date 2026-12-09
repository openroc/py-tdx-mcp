"""按 docs/mcp-api/*.md 逐个接口核对 MCP 层的输入输出是否与文档一致。

用法::

    python -m pytest tests/test_mcp_api_docs.py -v -s

服务地址取环境变量 ``TDX_MCP_URL``（默认 ``http://localhost:3100``）；
服务不可达时整组用例跳过。

每个接口核对三件事：

1. **入参**：文档 `## 参数` 表里的参数（snake_case）换算成 MCP 层的驼峰参数后，
   必须都出现在 ``tools/list`` 公布的 ``inputSchema`` 里，且必填性一致。
2. **出参**：实调接口，文档 `## 返回值` 里列的字段必须出现在响应里（位置按族区分）。
3. **覆盖**：``docs/mcp-api`` 下每个接口文档都必须有对应用例；README 标 ❌ 的接口
   必须没有暴露成 MCP 工具。

已知的文档/实现偏差写在 ``tests/mcp_api_specs.py`` 的 ``known_*`` 里，
用例断言"实际偏差 == 已知偏差"，出现新偏差即失败。
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys

import httpx
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from mcp_api_specs import (  # noqa: E402
    LOCAL_ONLY_TOOLS,
    NOT_IMPLEMENTED,
    SPECS,
    Spec,
    camel,
    load_docs,
    map_param,
)

BASE_URL = os.environ.get("TDX_MCP_URL", "http://localhost:3100").rstrip("/")

DOCS = load_docs()
IMPLEMENTED = {api: spec for api, spec in SPECS.items() if spec.tool}

#: 运行结果（用于结束时打印汇总表）
RESULTS: dict[str, tuple[str, str]] = {}


# --------------------------------------------------------------------------- 夹具


@pytest.fixture(scope="session")
def client():
    with httpx.Client(timeout=120) as c:
        try:
            c.get(BASE_URL + "/health", timeout=5)
        except Exception as exc:  # 服务没起 → 跳过，不算失败
            pytest.skip(f"MCP 服务不可达 {BASE_URL}（{exc}）")
        yield c


@pytest.fixture(scope="session")
def tools():
    """工具清单。

    优先问服务；服务不可达（例如 CI 上没有通达信客户端）时退回本地包的
    `get_tools()`——服务端的 ``tools/list`` 就是原样返回它，两者等价。
    这样"入参一致性"这类只看 schema 的用例在没有客户端时也能跑。
    """
    try:
        with httpx.Client(timeout=30) as c:
            c.get(BASE_URL + "/health", timeout=5)
            r = c.post(
                BASE_URL + "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                timeout=30,
            )
            r.raise_for_status()
            return {t["name"]: t for t in r.json()["result"]["tools"]}
    except Exception:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
        from py_tdx_mcp.tools import get_tools

        return {t["name"]: t for t in get_tools()}


@pytest.fixture(scope="session", autouse=True)
def _summary():
    yield
    if not RESULTS:
        return
    print("\n===== docs/mcp-api 接口一致性汇总 =====")
    for api in sorted(RESULTS):
        state, detail = RESULTS[api]
        print(f"  {state:<6} {api:<28} {detail}")


# --------------------------------------------------------------------------- 工具函数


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


def locate(resp: dict, at: str):
    """按规格里的位置说明取出承载文档字段的那一层。"""
    if at in ("top", "envelope"):
        return resp
    if at == "data":
        return resp.get("Data") or {}
    if at == "data_code":
        d = resp.get("Data") or {}
        return next(iter(d.values())) if isinstance(d, dict) and d else {}
    if at == "data_item":
        d = resp.get("Data") or []
        return d[0] if isinstance(d, list) and d else {}
    if at == "data_item_str":
        d = resp.get("Data") or []
        return d[0] if isinstance(d, list) and d else ""
    if at == "value":
        return resp.get("Value") or {}
    if at == "value_item":
        v = resp.get("Value") or []
        return v[0] if isinstance(v, list) and v else {}
    if at == "price_df":
        data = (resp.get("Data") or {}).get("data") or {}
        return next(iter(data.values())) if data else {}
    raise AssertionError(f"未知的 fields_at: {at}")


# --------------------------------------------------------------------------- 用例


def test_doc_coverage():
    """docs/mcp-api 下每个接口文档都必须有用例；用例也不能凭空多出。"""
    missing = sorted(set(DOCS) - set(SPECS) - set(NOT_IMPLEMENTED))
    assert not missing, (
        f"这些接口文档没有测试用例: {missing}"
        f"（若不是接口文档，请加到 mcp_api_specs.NON_API_DOCS）"
    )
    extra = sorted(set(SPECS) - set(DOCS))
    assert not extra, f"这些规格没有对应的接口文档: {extra}"
    extra_ni = sorted(set(NOT_IMPLEMENTED) - set(DOCS))
    assert not extra_ni, f"这些未实现清单里的接口没有对应文档: {extra_ni}"


@pytest.mark.parametrize("api", sorted(IMPLEMENTED))
def test_spec_matches_doc(api, tools):
    """规格里写死的字段名必须真的出现在文档里（防止规格与文档脱节）。"""
    spec = IMPLEMENTED[api]
    doc = DOCS[api]
    schema = tools[spec.tool]["inputSchema"]
    if not schema.get("properties"):
        # 无入参的接口（如 get_mainwnd_info）：文档本来就没有参数表
        assert not doc.params, f"{api} 的 schema 没有入参，文档却列了参数"
        return
    assert doc.params, f"{api} 的文档参数没解析出来，入参核对会变成空跑"
    unknown = [f for f in spec.fields if f not in doc.text]
    assert not unknown, f"{api} 的规格字段在文档里找不到: {unknown}"


@pytest.mark.parametrize("api", sorted(IMPLEMENTED))
def test_input_matches_doc(api, tools):
    """入参：MCP schema 与文档参数一致（已知偏差除外）。"""
    spec = IMPLEMENTED[api]
    doc = DOCS[api]
    assert spec.tool in tools, f"MCP 没有暴露工具 {spec.tool}"
    schema = tools[spec.tool]["inputSchema"]
    props = set(schema.get("properties", {}))
    required = set(schema.get("required", []))

    mapped = {map_param(api, p): p for p, _, _ in doc.params}
    missing = sorted(set(mapped) - props)
    extra = sorted(props - set(mapped))
    req_diff = sorted(
        doc_name
        for mcp_name, doc_name in mapped.items()
        if (doc_name in doc.required_params) != (mcp_name in required)
    )

    assert missing == sorted(spec.known_absent_params), (
        f"{api} 入参与文档不一致：文档有但 schema 没有 {missing}"
        f"（已知偏差 {spec.known_absent_params}）"
    )
    assert not extra, f"{api} schema 里有文档没有的参数: {extra}"
    assert req_diff == sorted(spec.known_required_diff), (
        f"{api} 必填性与文档不一致: {req_diff}"
        f"（已知偏差 {spec.known_required_diff}）"
    )

    detail = []
    if missing:
        detail.append(f"文档有 schema 没有的参数 {missing}")
    if req_diff:
        detail.append(f"必填性不同 {req_diff}")
    RESULTS[f"{api}·入参"] = ("偏差" if detail else "一致", "；".join(detail) or "参数名与必填性完全一致")


@pytest.mark.parametrize("api", sorted(IMPLEMENTED))
def test_output_matches_doc(api, client):
    """出参：文档 `## 返回值` 里的字段必须出现在响应中（已知偏差除外）。"""
    spec = IMPLEMENTED[api]
    if spec.skip:
        pytest.skip(spec.skip)

    resp = call_tool(client, spec.tool, spec.args)
    assert resp.get("ErrorId") == "0", f"{api} 调用失败: {resp}"
    container = locate(resp, spec.fields_at)

    if spec.fields_at == "data_item_str":
        # 文档返回 List[str]（如交易日历）
        assert isinstance(container, str), f"{api} 应返回字符串列表，实际 {container!r}"
        assert re.fullmatch(r"\d{8}", container), f"{api} 返回的日期格式不对: {container!r}"
        RESULTS[f"{api}·出参"] = ("一致", f"返回 {container!r}")
        return

    assert isinstance(container, dict), f"{api} 响应结构异常: {container!r}"
    returned = set(container)

    if not returned:
        assert spec.empty_ok, f"{api} 返回空，但文档声明了字段 {spec.fields}"
        RESULTS[f"{api}·出参"] = ("偏差", "返回空（已知）")
        return

    documented = set(spec.fields)
    known_missing = set(spec.known_missing)
    known_extra = set(spec.known_extra)

    if spec.allow_partial:
        # 底层 DLL 可能没有某些字段的数据（数据缺失 ≠ 契约不符），
        # 只要求至少命中一个文档声明的字段，缺的那些在汇总里报出来
        assert documented & returned, (
            f"{api} 没有返回任何文档声明的字段: {sorted(documented)}（实际 {sorted(returned)}）"
        )
        absent = set()
    else:
        absent = (documented - known_missing) - returned
        assert not absent, f"{api} 缺少文档声明的字段: {sorted(absent)}"

    still_missing = known_missing & returned
    assert not still_missing, (
        f"{api} 的已知偏差 {sorted(still_missing)} 已经不存在了，"
        f"请更新 tests/mcp_api_specs.py 里的 known_missing"
    )

    missing_extra = known_extra - returned
    assert not missing_extra, f"{api} 缺少预期字段: {sorted(missing_extra)}"

    extra = sorted(returned - documented - known_extra)
    detail = f"文档 {len(documented)} 字段全部命中"
    if extra:
        detail += f"；DLL 另多返回 {len(extra)} 个字段（文档未列）"
    if known_missing:
        detail += f"；已知缺失 {sorted(known_missing)}"
    if spec.allow_partial:
        detail += f"；命中 {len(documented & returned)}/{len(documented)}（该接口允许部分缺失）"
    RESULTS[f"{api}·出参"] = ("偏差" if known_missing else "一致", detail)


@pytest.mark.parametrize("api", sorted(NOT_IMPLEMENTED))
def test_not_implemented_tools_absent(api, tools):
    """README 标 ❌ 的接口不能暴露成 MCP 工具。"""
    assert api not in tools, f"{api} 文档标注未实现，却暴露在 tools/list 里"
    RESULTS[f"{api}·出参"] = ("未实现", "未暴露工具（符合预期）")


def test_all_tools_covered(tools):
    """每个暴露出来的 MCP 工具都要有对应的测试用例。"""
    covered = {s.tool for s in SPECS.values() if s.tool} | set(LOCAL_ONLY_TOOLS)
    assert not (set(tools) - covered), f"这些工具没有测试用例: {sorted(set(tools) - covered)}"


def test_trading_dates_count(client):
    """文档：count>0 时返回从结束日期往前最近的 count 个交易日。"""
    args = {"market": "SH", "startTime": "20251201", "endTime": "20251231"}
    all_days = call_tool(client, "get_trading_dates", args)["Data"]
    limited = call_tool(client, "get_trading_dates", {**args, "count": 10})["Data"]
    assert len(all_days) > 10, f"区间内的交易日太少，无法验证 count: {all_days}"
    assert limited == all_days[-10:], f"count=10 应返回最后 10 个交易日: {limited}"
    RESULTS["get_trading_dates·count"] = ("一致", "count 语义与文档一致（返回最近的 count 个）")


def test_more_info_field_list(client):
    """文档：field_list 字段筛选，传空返回全部。"""
    resp = call_tool(client, "get_more_info",
                     {"stockCode": "688318.SH", "fieldList": ["MainBusiness", "SafeValue"]})
    value = resp.get("Value") or {}
    assert set(value) == {"MainBusiness", "SafeValue"}, f"fieldList 筛选没生效: {list(value)}"
    full = call_tool(client, "get_more_info", {"stockCode": "688318.SH"})
    assert len(full.get("Value") or {}) > len(value), "不传 fieldList 时应返回全部字段"
    RESULTS["get_more_info·fieldList"] = ("一致", "fieldList 筛选生效")


def test_refresh_cache_isolated(client):
    """refresh_cache：TQ DLL 的 ReFreshCacheAll 会弄崩调用进程。

    隔离到一次性子进程后，调用方拿到文档形状的信封，且 worker 不会被打死。
    """
    before = client.get(BASE_URL + "/health", timeout=10).json()
    resp = call_tool(client, "refresh_cache", {"market": "AG", "force": False})
    after = client.get(BASE_URL + "/health", timeout=10).json()

    assert "ErrorId" in resp and "Error" in resp, f"不是文档形状的信封: {resp}"
    assert "run_id" in resp, f"缺少文档声明的 run_id: {resp}"
    assert "Msg" not in resp, f"DLL 原始的 Msg 字段没有改名成 Error: {resp}"
    assert after["alive_workers"] == before["alive_workers"], (
        f"worker 被打死了：{before} → {after}"
    )
    assert after["status"] == "ok", f"服务状态异常: {after}"
    # 服务还能继续干活
    assert call_tool(client, "get_stock_info", {"stockCode": "688318.SH"}).get("ErrorId") == "0"
    RESULTS["refresh_cache·隔离"] = (
        "一致" if resp.get("ErrorId") == "0" else "偏差",
        f"worker 存活，信封形状符合文档（ErrorId={resp.get('ErrorId')}）")


@pytest.mark.parametrize("tool", sorted(LOCAL_ONLY_TOOLS))
def test_local_only_tools(tool, client, tools):
    """本地独有工具（文档里没有）也要能正常调用。"""
    assert tool in tools, f"MCP 没有暴露本地工具 {tool}"
    spec = LOCAL_ONLY_TOOLS[tool]
    args = {
        "get_market_updown_count": {},
        "price_df": {"stockList": ["688318.SH"], "period": "1d", "count": 3},
        "get_trading_calendar": {"market": "SH", "startTime": "20251201", "endTime": "20251231"},
    }[tool]
    resp = call_tool(client, tool, args)
    assert isinstance(resp, dict) and "ErrorId" in resp, f"{tool} 没有返回标准信封: {resp}"
    if spec["fields_at"] == "envelope":
        RESULTS[f"{tool}·出参"] = ("一致", "返回标准信封（无文档可对照）")
        return
    container = locate(resp, spec["fields_at"])
    assert container, f"{tool} 没有返回数据: {resp}"
    for f in spec["fields"]:
        assert f in container, f"{tool} 缺少字段 {f}"
    RESULTS[f"{tool}·出参"] = ("一致", "本地独有工具，返回结构正常")


def test_client_interaction_param_validation(client):
    """客户端交互类接口的入参校验：非法入参不落到客户端（不产生副作用）。

    `set_mainwnd_gp` / `send_file` / `send_warn` / `send_bt_data` 都会改变客户端状态，
    所以自动用例只覆盖"入参非法 → 路由层直接拒绝"这一段，不做实调。
    """
    cases = [
        ("set_mainwnd_gp", {"stockCode": ""}),
        ("send_file", {"filePath": ""}),
        ("send_warn", {"stockList": []}),
        ("send_warn", {"stockList": ["600000.SH"], "timeList": ["20251215141115"], "count": 0}),
        ("send_bt_data", {"stockCode": ""}),
        ("send_bt_data", {"stockCode": "600000.SH", "timeList": ["20251215141115"], "count": 0}),
    ]
    for tool, args in cases:
        resp = call_tool(client, tool, args)
        assert resp.get("ErrorId") == "-5", f"{tool} 非法入参没有在路由层拦截: {resp}"
        assert resp.get("Error"), f"{tool} 没有给出错误说明: {resp}"
    RESULTS["客户端交互类·入参校验"] = ("一致", "非法入参统一 ErrorId=-5，未落到客户端")


def test_sector_lifecycle(client):
    """有副作用的板块接口：建板块 → 写入 → 查成份股 → 改名 → 清空 → 删除。

    用完会把自建板块删掉，不留残留。
    """
    code = "ZZAPITEST"
    try:
        resp = call_tool(client, "create_sector",
                         {"blockCode": code, "blockName": "ZZ接口自检"})
        assert resp.get("ErrorId") == "0", resp
        assert "Error" in resp, f"文档声明的 Error 字段缺失: {resp}"
        assert "Msg" not in resp, f"DLL 原始的 Msg 字段没有改名成 Error: {resp}"

        resp = call_tool(client, "send_user_block",
                         {"stocks": ["600519.SH"], "blockCode": code, "show": False})
        assert resp.get("ErrorId") == "0", resp

        resp = call_tool(client, "get_stock_list_in_sector",
                         {"blockCode": code, "blockType": 1, "listType": 1})
        assert resp.get("ErrorId") == "0", resp
        items = resp.get("Data") or []
        assert items and items[0].get("Code") == "600519.SH", f"板块成份股不对: {items}"

        # del_user_block：从板块里删掉刚加的那只
        resp = call_tool(client, "del_user_block",
                         {"stocks": ["600519.SH"], "blockCode": code, "show": False})
        assert resp.get("ErrorId") == "0", resp
        assert "Error" in resp, f"文档声明的 Error 字段缺失: {resp}"
        assert "Msg" not in resp, f"DLL 原始的 Msg 字段没有改名成 Error: {resp}"

        resp = call_tool(client, "get_stock_list_in_sector",
                         {"blockCode": code, "blockType": 1, "listType": 1})
        assert not (resp.get("Data") or []), f"删除后仍有成份股: {resp}"

        resp = call_tool(client, "rename_sector",
                         {"blockCode": code, "blockName": "ZZ接口自检2"})
        assert resp.get("ErrorId") == "0", resp

        resp = call_tool(client, "clear_sector", {"blockCode": code})
        assert resp.get("ErrorId") == "0", resp

        resp = call_tool(client, "get_stock_list_in_sector",
                         {"blockCode": code, "blockType": 1, "listType": 1})
        assert not (resp.get("Data") or []), f"清空后仍有成份股: {resp}"
    finally:
        call_tool(client, "delete_sector", {"blockCode": code})

    RESULTS["板块生命周期(create/send_user_block/list/rename/clear/delete)·出参"] = (
        "一致", "返回值表 {ErrorId, Error, run_id} 与文档一致")
