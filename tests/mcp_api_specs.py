"""docs/mcp-api 下接口文档的解析器 + 每个接口的测试规格。

**规格的"入参/出参"都以文档为准**：
- 入参来自文档 `## 参数` 表（snake_case）；MCP 层用驼峰，映射规则见 `PARAM_ALIASES`
- 出参字段来自文档 `## 返回值` 表；没有该表时取 `## 返回示例` 里的字段名
- 规格里写死的 `fields` / `args` 只负责"怎么调"，字段名本身会在测试里
  与文档交叉校验（`test_spec_matches_doc`），防止规格与文档脱节

已知偏差（`KNOWN_*`）来自 docs/mcp-api/COMPARISON.md 与实测结果：
测试断言"实际偏差 == 已知偏差"，出现新偏差即失败。
"""
from __future__ import annotations

import pathlib
import re
from dataclasses import dataclass, field

DOCS_DIR = pathlib.Path(__file__).resolve().parents[1] / "docs" / "mcp-api"

#: 文档里描述的是"响应信封"层面的字段，不算业务字段
ENVELOPE_KEYS = {"ErrorId", "Error", "Msg", "run_id", "Data", "Value", "Errors"}

#: 文档参数名（snake_case）→ MCP 参数名 的例外；其余按 snake→camel 转换
PARAM_ALIASES = {
    ("get_stock_list", "list_type"): "list_type",        # 该工具保持蛇形（与 Node 一致）
    ("get_sector_list", "list_type"): "listType",
    ("get_stock_list_in_sector", "list_type"): "listType",
    ("send_message", "msg_str"): "message",              # 文档叫 msg_str，MCP 叫 message
}

#: 文档里没有、本地实现的工具（对照 COMPARISON.md §2.3）
LOCAL_ONLY_TOOLS = {
    "get_market_updown_count": {"fields_at": "data_code", "fields": ["upHome", "downHome"]},
    "price_df": {"fields_at": "price_df", "fields": ["Date", "Open", "High", "Low", "Close"]},
    "get_trading_calendar": {"fields_at": "data_item_str", "fields": []},
    "get_cb_info": {"fields_at": "envelope", "fields": []},
}


@dataclass
class DocInfo:
    """从 markdown 里解析出来的接口信息。"""

    name: str
    params: list[tuple[str, str, bool]] = field(default_factory=list)   # (名, 类型, 必填)
    fields: list[str] = field(default_factory=list)                       # 返回值表里的字段
    text: str = ""                                                       # 原文（做字段名交叉校验用）

    @property
    def required_params(self) -> list[str]:
        return [p for p, _, req in self.params if req]

    @property
    def optional_params(self) -> list[str]:
        return [p for p, _, req in self.params if not req]


def _section(text: str, heading: str) -> str:
    """取出 `## heading` 小节的内容，遇到任何级别的下一个标题就停。"""
    m = re.search(r"##\s*" + re.escape(heading) + r"\s*\n(.*?)(?=\n#+\s|\Z)", text, re.S)
    return m.group(1) if m else ""


def _section_by_keyword(text: str, keyword: str) -> str:
    """取出标题里含 keyword 的小节（部分文档写成 `# 输入参数`）。"""
    m = re.search(r"#+[^\n]*" + re.escape(keyword) + r"[^\n]*\n(.*?)(?=\n#+\s|\Z)", text, re.S)
    return m.group(1) if m else ""


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _table_rows(section: str) -> list[list[str]]:
    """解析 markdown 表格，只保留首列是合法标识符的行（过滤说明行/枚举表）。"""
    rows = []
    for line in section.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        if not _IDENT.match(cells[0]):
            continue
        rows.append(cells)
    return rows


def _param_rows(text: str) -> list[tuple[str, str, bool]]:
    """解析文档的入参表，返回 (名, 类型, 必填)。

    两种写法都支持：
    - markdown 表格 `| 参数 | 类型 | 必填 | 说明 |`（必填列为"是"）
    - 制表符分隔 `参数\\t是否必选\\t参数类型\\t参数说明`（必选列为 Y）
    """
    rows = _table_rows(_section(text, "参数") or _section_by_keyword(text, "输入参数"))
    if rows:
        out = []
        for cells in rows:
            required = len(cells) > 2 and cells[2].strip() == "是"
            out.append((cells[0], cells[1], required))
        return out
    out = []
    for line in text.splitlines():
        if "\t" not in line:
            continue
        cells = [c.strip() for c in line.split("\t")]
        if len(cells) < 3 or not _IDENT.match(cells[0]):
            continue
        required = cells[1].strip() in ("Y", "是", "必选")
        out.append((cells[0], cells[2], required))
    return out


def _example_keys(text: str) -> list[str]:
    """从 `## 返回示例`（或文档里的数据样例）抠出字段名。"""
    body = _section(text, "返回示例")
    if not body:
        body = text
    keys: list[str] = []
    for m in re.finditer(r"['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*:", body):
        if m.group(1) not in keys:
            keys.append(m.group(1))
    return [k for k in keys if k not in ENVELOPE_KEYS]


def parse_doc(path: pathlib.Path) -> DocInfo:
    text = path.read_text(encoding="utf-8")
    params = _param_rows(text)
    fields = [c[0] for c in _table_rows(_section(text, "返回值"))]
    if not fields:
        fields = _example_keys(text)
    return DocInfo(name=path.stem, params=params, fields=fields, text=text)


#: 本目录里不是"单个接口文档"的文件（索引/差异对比/核对报告）
NON_API_DOCS = {"README.md", "COMPARISON.md", "API_TEST_REPORT.md"}


def load_docs() -> dict[str, DocInfo]:
    docs = {}
    for p in sorted(DOCS_DIR.glob("*.md")):
        if p.name in NON_API_DOCS:
            continue
        info = parse_doc(p)
        docs[info.name] = info
    return docs


def camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(w.capitalize() for w in rest)


def map_param(api: str, doc_param: str) -> str:
    """文档参数名 → MCP 参数名。"""
    return PARAM_ALIASES.get((api, doc_param), camel(doc_param))


@dataclass
class Spec:
    """单个接口的测试规格。"""

    api: str
    tool: str | None                      # MCP 工具名；None 表示本地未实现
    args: dict = field(default_factory=dict)
    fields_at: str = "top"                # 文档字段在响应里的位置
    fields: list[str] = field(default_factory=list)
    allow_partial: bool = False           # 允许 DLL 没有该字段的数据（数据缺失≠契约不符）
    empty_ok: bool = False                # 允许返回空列表/空字典（数据本身没有）
    known_missing: list[str] = field(default_factory=list)   # 已知缺失字段（已知偏差）
    known_extra: list[str] = field(default_factory=list)     # 已知多出的字段（已知偏差）
    known_absent_params: list[str] = field(default_factory=list)  # 文档有、MCP schema 没有的参数
    known_required_diff: list[str] = field(default_factory=list)  # 必填性与文档不一致的参数
    note: str = ""
    skip: str = ""                        # 非空则跳过实调（写明原因）


def _s(api, tool, args, fields_at, fields, **kw):
    return Spec(api=api, tool=tool, args=args, fields_at=fields_at, fields=list(fields), **kw)


#: 每个接口的测试规格（未列出的接口默认视为"本地未实现"）
SPECS: dict[str, Spec] = {
    # ---------------- 行情类 ----------------
    "get_stock_info": _s(
        "get_stock_info", "get_stock_info", {"stockCode": "688318.SH"}, "data",
        ["Name", "Unit", "MinPrice", "ActiveCapital", "BelongHS300", "BelongRZRQ",
         "BelongHSGT", "IsSTGP", "HSStockKind", "rs_hyname", "tdx_dyname"],
        note="文档字段取自返回值表；DLL 实际还多返回几十个字段（文档只列了主要字段）",
    ),
    "get_market_snapshot": _s(
        "get_market_snapshot", "get_market_snapshot", {"stockCode": "688318.SH"}, "data",
        ["LastClose", "Open", "Max", "Min", "Now", "Volume", "Amount", "Inside",
         "Outside", "Buyp", "Buyv", "Sellp", "Sellv", "Average", "Zangsu"],
        note="文档 field_list 在 MCP 层接收但 DLL 无对应能力（筛选无效）",
    ),
    "get_market_data": _s(
        "get_market_data", "get_market_data",
        {"stockList": ["688318.SH"], "period": "1d", "count": 3}, "data_code",
        ["Date", "Time", "Open", "High", "Low", "Close", "Volume", "Amount",
         "ForwardFactor", "VolInStock"],
        known_extra=["ErrorId"],
        note="文档方向是 {字段: {代码: [值]}}，本地是 {代码: {字段: [值]}}（COMPARISON §3.6）",
    ),
    # ---------------- 列表 / 板块 ----------------
    "get_stock_list": _s(
        "get_stock_list", "get_stock_list", {"market": "5", "list_type": 1}, "data_item",
        ["Code", "Name"],
        note="文档 market 取值表很大，本地未做白名单校验",
    ),
    "get_sector_list": _s(
        "get_sector_list", "get_sector_list", {"listType": 1}, "data_item", ["Code", "Name"],
        known_missing=["Code", "Name"],
        empty_ok=True,
        note="偏差：文档说本接口等价于 get_stock_list('10')（全部板块代码），"
             "本地实现调的是 GetBlockListInStr（客户端自建板块列表），"
             "当前客户端该列表为空 → 返回 []；与 Node 实现一致，非本地 bug",
    ),
    "get_stock_list_in_sector": _s(
        "get_stock_list_in_sector", "get_stock_list_in_sector",
        {"blockCode": "880081.SH", "blockType": 0, "listType": 1}, "data_item", ["Code", "Name"],
        known_required_diff=["list_type"],
        note="文档说 block_code 只支持自定义板块或 15 板块指数；实测 880081.SH 可用",
    ),
    "get_trading_dates": _s(
        "get_trading_dates", "get_trading_dates",
        {"market": "SH", "startTime": "20251201", "endTime": "20251231"}, "data_item_str", [],
        known_absent_params=["count"],
        known_required_diff=["start_time", "end_time"],
        note="文档有 count 参数，MCP schema 没有（COMPARISON §3.1）",
    ),
    # ---------------- 经营 / 财务 ----------------
    "get_divid_factors": _s(
        "get_divid_factors", "get_divid_factors",
        {"stockCode": "600519.SH", "startTime": "20240101", "endTime": "20261231"}, "top",
        ["Type", "Bonus", "AllotPrice", "ShareBonus", "Allotment"],
        known_missing=["Bonus", "AllotPrice", "ShareBonus", "Allotment"],
        known_extra=["Date", "Value"],
        known_required_diff=["start_time", "end_time"],
        note="文档是 DataFrame 列，本地是扁平 dict（Type 数组 + Value 数组）",
    ),
    "get_more_info": _s(
        "get_more_info", "get_more_info", {"stockCode": "688318.SH"}, "value",
        ["MainBusiness", "SafeValue", "ShineValue", "ShapeValue", "TPFlag", "ZTPrice",
         "DTPrice", "HqDate", "fHSL", "fLianB", "Wtb", "Zsz", "Ltsz", "vzangsu", "Fzhsl",
         "FzAmo", "VOpenZAF", "ZAF", "ZAFYesterday", "ZAFPre2D", "ZAFPre5", "ZAFPre10",
         "ZAFPre20", "ZAFPre30", "ZAFPre60", "ZAFYear", "ZAFPreMyMonth", "ZAFPreOneYear",
         "Zjl", "Zjl_HB", "TotalBVol", "TotalSVol", "BCancel", "SCancel", "L2TicNum",
         "L2OrderNum", "FCAmo", "FCb", "OpenAmo", "OpenZTBuy", "OpenAmoPre1", "OpenVolPre1",
         "CJJEPre1", "CJJEPre3", "FDEPre1", "FDEPre2", "ZTGPNum", "LastStartZT",
         "LastZTHzNum", "EverZTCount", "ConZAFDateNum", "YearZTDay", "MA5Value", "HisHigh",
         "HisLow", "IPO_Price", "More_YJL", "BetaValue", "DynaPE", "MorePE", "StaticPE_TTM",
         "DYRatio", "PB_MRQ", "IsT0Fund", "IsZCZGP", "IsKzz", "Kzz_HSCode", "FreeLtgb",
         "Yield", "KfEarnMoney", "RDInputFee", "CashZJ", "PreReceiveZJ", "OtherQYJzc",
         "StaffNum", "RecentReleaseDate", "RecentDZDate", "ReportDate", "ZTDate_Recent",
         "DTDate_Recent", "TopDate_Recent", "StopJYDate_Recent"],
        known_absent_params=["fieldList"],
        note="文档是扁平 dict，MCP 层多一层 Value（COMPARISON §4.1，与 Node 一致）",
    ),
    "get_financial_data": _s(
        "get_financial_data", "get_financial_data",
        {"stockList": ["600519.SH"], "fieldList": ["FN193", "FN194", "FN195", "FN196", "FN197"],
         "startTime": "20240101", "endTime": "20261231"}, "data_code",
        ["FN193", "FN194", "FN195", "FN196", "FN197", "announce_time", "tag_time"],
        known_required_diff=["start_time"],
        note="文档 start_time 必填，本地 schema 标为可选（COMPARISON §3.2）",
    ),
    "get_financial_data_by_date": _s(
        "get_financial_data_by_date", "get_financial_data_by_date",
        {"stockList": ["600519.SH"], "fieldList": ["FN193", "FN194", "FN195", "FN196", "FN197"],
         "year": 0, "mmdd": 0}, "data_code",
        ["FN193", "FN194", "FN195", "FN196", "FN197"],
        note="文档用制表符表格写法，参数与本接口一致",
    ),
    "get_gpjy_value": _s(
        "get_gpjy_value", "get_gpjy_value",
        {"stockList": ["688318.SH"], "fieldList": ["GP1", "GP2", "GP3", "GP4", "GP5"]},
        "data_code", ["GP3"],
        known_required_diff=["field_list"],
        note="文档是 {字段: [{Date, Value}]}，本地是 {字段: [值]}（COMPARISON §4.1）",
    ),
    "get_gpjy_value_by_date": _s(
        "get_gpjy_value_by_date", "get_gpjy_value_by_date",
        {"stockList": ["688318.SH"], "fieldList": ["GP1", "GP2", "GP3", "GP4", "GP5"],
         "year": 0, "mmdd": 0}, "data_code", ["GP1", "GP2", "GP3", "GP4", "GP5"],
        allow_partial=True,
        note="该 DLL 的 type=3 不支持按期筛选（COMPARISON §3.5）",
    ),
    "get_bkjy_value": _s(
        "get_bkjy_value", "get_bkjy_value",
        {"stockList": ["880660.SH"], "fieldList": ["BK5", "BK6", "BK9"]}, "data_code",
        ["BK5", "BK6", "BK9"],
        known_required_diff=["field_list"],
    ),
    "get_bkjy_value_by_date": _s(
        "get_bkjy_value_by_date", "get_bkjy_value_by_date",
        {"stockList": ["880660.SH"], "fieldList": ["BK9", "BK10", "BK11", "BK12", "BK13"],
         "year": 0, "mmdd": 0}, "data_code", ["BK9", "BK10", "BK11", "BK12", "BK13"],
        allow_partial=True,
        note="该 DLL 的 type=5 不支持按期筛选（COMPARISON §3.5）",
    ),
    "get_scjy_value": _s(
        "get_scjy_value", "get_scjy_value", {"fieldList": ["SC1", "SC3", "SC4", "SC5"]},
        "value", ["SC1", "SC3", "SC4", "SC5"], allow_partial=True,
        note="该族没有 Data 层，顶层即 Value 内容（COMPARISON §4.1）",
    ),
    "get_scjy_value_by_date": _s(
        "get_scjy_value_by_date", "get_scjy_value_by_date",
        {"fieldList": ["SC6", "SC7", "SC8", "SC9", "SC10"], "year": 0, "mmdd": 0},
        "value", ["SC6", "SC7", "SC8", "SC9", "SC10"], allow_partial=True,
    ),
    "get_gp_one_data": _s(
        "get_gp_one_data", "get_gp_one_data",
        {"stockList": ["688318.SH"], "fieldList": ["GO1", "GO2", "GO3", "GO4", "GO5"]},
        "data_code", ["GO1", "GO2", "GO3", "GO4", "GO5"],
    ),
    "get_ipo_info": _s(
        "get_ipo_info", "get_ipo_info", {"ipoType": 0, "ipoDate": 1}, "value_item",
        ["SGCode", "SGDate", "SGPrice", "MaxSG", "PE_Issue", "code", "name", "setcode"],
        known_missing=["code", "name", "setcode"],
        known_extra=["Code", "Name", "SetCode"],
        note="文档写小写 code/name/setcode，实测是大写 Code/Name/SetCode",
    ),
    "get_relation": _s(
        "get_relation", "get_relation", {"stockCode": "688318.SH"}, "value_item",
        ["BlockCode", "BlockName", "BlockType", "GPNume"],
    ),
    "get_gb_info": _s(
        "get_gb_info", "get_gb_info",
        {"stockCode": "688318.SH", "dateList": ["20250102"], "count": 1}, "value_item",
        ["Date", "Zgb", "Ltgb"],
    ),
    # ---------------- 板块 / 客户端交互 ----------------
    # 这几个有副作用（改客户端的自建板块），由 test_sector_lifecycle 统一覆盖
    "create_sector": _s(
        "create_sector", "create_sector", {"blockCode": "ZZAPITEST", "blockName": "ZZ接口自检"},
        "top", ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
        skip="有副作用，由 test_sector_lifecycle 统一覆盖",
        note="文档返回 Error 字段，实际是 Msg",
    ),
    "rename_sector": _s(
        "rename_sector", "rename_sector", {"blockCode": "ZZAPITEST", "blockName": "ZZ接口自检2"},
        "top", ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
        skip="有副作用，由 test_sector_lifecycle 统一覆盖",
    ),
    "clear_sector": _s(
        "clear_sector", "clear_sector", {"blockCode": "ZZAPITEST"}, "top",
        ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
        skip="有副作用，由 test_sector_lifecycle 统一覆盖",
    ),
    "delete_sector": _s(
        "delete_sector", "delete_sector", {"blockCode": "ZZAPITEST"}, "top",
        ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
        skip="有副作用，由 test_sector_lifecycle 统一覆盖",
    ),
    "send_user_block": _s(
        "send_user_block", "send_user_block",
        {"blockCode": "ZZAPITEST", "stocks": ["600519.SH"], "show": False}, "top",
        ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
        known_required_diff=["block_code"],
        skip="有副作用，由 test_sector_lifecycle 统一覆盖",
        note="文档参数顺序是 (block_code, stocks)，MCP 是 (stocks, blockCode)（与 Node 一致）",
    ),
    "send_message": _s(
        "send_message", "send_message", {"message": "py-tdx-mcp 接口自检"}, "envelope", [],
        known_extra=["ErrorId", "Msg", "run_id"],
        note="文档没有返回值表；只在客户端弹一条消息",
    ),
    "refresh_cache": _s(
        "refresh_cache", "refresh_cache", {}, "top", ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
        known_required_diff=["market", "force"],
        skip="TQ DLL 的 ReFreshCacheAll 会让 worker 访问违例退出（实测 exitcode=3221225477）"
             "或把调用挂死到超时；实调会破坏 worker，不能作为常规用例",
    ),
    "refresh_kline": _s(
        "refresh_kline", "refresh_kline", {"stockList": ["688318.SH"], "period": "1d"}, "top",
        ["ErrorId", "Error", "run_id"],
        known_missing=["Error"], known_extra=["Msg"],
    ),
}

#: 本地未实现的接口（README 标 ❌）：本项目定位为只读行情服务
NOT_IMPLEMENTED = [
    "cancel_order_stock", "order_stock", "query_stock_orders", "query_stock_positions",
    "query_stock_asset", "stock_account", "send_bt_data", "send_warn", "send_file",
    "download_file", "exe_to_tdx", "print_to_tdx", "get_kzz_info", "get_user_sector",
    "get_subscribe_hq_stock_list", "subscribe_hq", "unsubscribe_hq", "get_trackzs_etf_info",
]
