# MCP 接口差异对比：上游文档 vs 本地实现

对比对象：

| 角色 | 位置 | 说明 |
|------|------|------|
| **A. 上游文档** | `docs/mcp-api/*.md`（源自 `node-tdx-mcp/docs/mcp-api`） | 描述 `tqcenter` 底层 Python API：snake_case 入参、直接返回值、无 MCP 信封 |
| **B. Node 参考实现** | `node-tdx-mcp/src/mcp/mcp-tools.ts` / `handle-tool-call.ts` / `utils/unified-response.ts` | MCP 层的参数映射与返回信封，是本地实现的移植来源 |
| **C. 本地实现** | `py_tdx_mcp/tools.py` + `py_tdx_mcp/main.py`(`route_tool_call`) + `py_tdx_mcp/tq/wrapper.py` | 本项目 Python 版 MCP Server |

> 本文档回答一个问题：**按上游文档 A 理解一个接口，实际调用本地 C 会得到什么、差在哪。**
> B 作为"权威中间层"参与判定，标注 `C≠B` 表示本地移植时引入了偏差。

---

## 1. 总体差异（适用于所有接口）

### 1.1 参数命名风格

| 来源 | 风格 | 示例 |
|------|------|------|
| A 上游文档 | `snake_case`（Python 原生） | `stock_list`、`field_list`、`start_time` |
| B Node MCP | `camelCase` | `stockList`、`fieldList`、`startTime` |
| C 本地实现 | `camelCase`（个别例外） | `stockList`、`fieldList`、`startTime` |

本地与 B 一致；调用方**不能**直接照抄上游文档里的参数名，必须改成驼峰。
例外：`get_stock_list` 的 `list_type` 在 B/C 中都是蛇形（与其它工具不统一）。

### 1.2 返回信封

| 来源 | 形态 |
|------|------|
| A 上游文档 | 直接返回业务数据（`List[str]` / `Dict` / `pd.DataFrame`） |
| B Node MCP | 统一 `{"ErrorId": "0", "Data": <业务数据>}`；异常时 `{"ErrorId": "-1", "Data": null, "Error": "..."}` |
| C 本地实现 | 大体同 B，但**归一化不完整**（见 §4） |

C 的归一化逻辑集中在 `main.py:_normalize_response` 与 `route_tool_call`，只对 4 个工具做了
`Data` 包装；其余工具直接把 DLL 原始 JSON（含 `ErrorId`/`Value` 双层）透传给客户端。

### 1.3 错误语义

| 场景 | A 文档 | B Node | C 本地 |
|------|--------|--------|--------|
| 成功 | 直接返回数据 | `ErrorId:"0"` | `ErrorId:"0"`（批量类工具全部子请求失败时为 `"-7"` + `Errors`：`get_market_data`、`price_df`、专业数据族） |
| 入参非法 | 抛异常 | 抛异常 → `ErrorId:"-1"` | **统一 `ErrorId:"-5"`**：必填参数缺失（按 `tools/list` 的 schema 判定）、周期/复权/市场代码非法、整数参数转不了（见 §1.5） |
| DLL 空指针 | — | `ErrorId:"-1"` + `Error` | `_parse()` 兜底为 `{"ErrorId":"-1","Error":"Invalid: ..."}` |
| TQ 会话失效（上游 `ErrorId=20`） | — | — | **原样保留 `ErrorId:"20"`** + `Error`（对齐官方 `tqcenter.py`：命中即关连接；本地映射为"该 worker 退出、池补新 worker"，见 §5 第 37 条） |

### 1.5 协议层（JSON-RPC）的错误码

MCP 走 JSON-RPC 2.0 over HTTP，**请求本身不合法**时按 JSON-RPC 规范回错误对象
（HTTP 400 + `error`），不再抛 500：

| 情况 | HTTP | JSON-RPC code |
|------|------|---------------|
| 请求体不是合法 JSON | 400 | `-32700` Parse error |
| 请求体不是对象 / `method` 不是字符串 | 400 | `-32600` Invalid Request |
| `params` 或 `arguments` 不是对象 | 400 | `-32602` Invalid params |
| 方法不存在 | 200 | `-32601` Method not found |
| `notifications/*`（如 `notifications/initialized`） | 202 | 无响应体 |

工具调用**内部**出错时，仍按 `{ErrorId, Error}` 信封返回（`ErrorId:"-1"`），
异常原文只写日志、不回给客户端（避免泄露本机路径等内部信息）。

### 1.4 字段筛选（`field_list` / `fieldList`）

上游文档中 `get_market_data`、`get_market_snapshot`、`get_stock_info`、`get_more_info`
均支持 `field_list` 字段筛选。当前状态：

- `get_market_data`：✅ 本地已实现（`_filter_fields()`，大小写不敏感）。
- `get_market_snapshot` / `get_stock_info`：参数会被接收但 DLL 无对应能力，**筛选无效**（B 同样未实现）。
- `get_more_info`：schema 中没有该参数（B 也没有）。

---

## 2. 工具清单差异

### 2.1 上游文档有、本地未实现（13 个）

`cancel_order_stock`、`order_stock`、`query_stock_orders`、`query_stock_positions`、
`query_stock_asset`、`stock_account`、
`download_file`、`exe_to_tdx`、`print_to_tdx`、
`get_subscribe_hq_stock_list`、`subscribe_hq`、`unsubscribe_hq`、`get_trackzs_etf_info`

均为交易/委托类能力，本项目定位为**只读行情服务**，未实现。
B（Node）同样未实现这些为 MCP 工具。

> 2026-12-09 核对时从这份清单里划掉五个：`get_user_sector`（本地新增，见 §9.4）、
> `get_kzz_info`（本地以 `get_cb_info` 承接，见 §9.3）、
> `send_warn` / `send_file` / `send_bt_data`（本地已接入，见 §9.7）。
>
> 注意：这三个 `send_*` 会**改变客户端状态**（建预警 / 登记文件 / 写入回测数据），
> 与其它只读接口不同，回归用例只覆盖它们的入参校验，不做实调。

### 2.2 B（Node）有、本地未实现（1 个）

| 工具 | 说明 | 影响 |
|------|------|------|
| `download_financial_data` | 手动下载财务数据包（08:30）/股票数据包（19:30），`type: financial\|stock\|all`，`force: boolean` | 本地缺失后，`get_financial_data` / `get_gpjy_value` / `get_bkjy_value` / `get_scjy_value` 所依赖的数据包无法由 MCP 侧触发下载 |

### 2.3 本地有、上游文档无（4 个）

| 工具 | 说明 | 文档依据 |
|------|------|----------|
| `get_market_updown_count` | 市场整体涨跌家数 | `node-tdx-mcp/src/mcp/mcp-tools.ts` |
| `price_df` | K 线 DataFrame 形式 | 同上 |
| `get_trading_calendar` | 交易日历（`get_trading_dates` 的别名形态） | 同上 |
| `get_cb_info` | 可转债基础信息（对应官网 `get_kzz_info`，见 §9.3） | 同上 |

---

## 3. 输入（入参）差异

### 3.1 行情类

| 工具 | A 文档入参 | C 本地入参 | 差异说明 |
|------|-------------|-------------|----------|
| `get_market_data` | `stock_list`*, `period`*, `start_time`, `end_time`, `count`, `field_list`, `dividend_type`, `fill_data` | `stockList`*, `period`*, `startTime`, `endTime`, `count`, `dividendType`, `fieldList`, `fillData` | ① 命名风格差异（见 §1.1）；② `fieldList` **已实现**（大小写不敏感，`date` 索引字段始终保留；请求字段全部匹配不上时原样返回）；③ `period` schema 已扩展为文档的 12 种周期并**在路由层校验**（非法值返回 `ErrorId:"-5"`）；④ `fillData` 仍无底层能力（TQ DLL 的 `GetHISDATsInStr` 无填充参数），schema 已注明"传入将被忽略"；⑤ `count` 会转成整数后透传；⑥ `dividendType` **已校验**（只允许 `none/front/back`，非法值返回 `ErrorId:"-5"`，不再静默回落成 `0`）；⑦ 股票代码**已做本地格式校验**（`^\d{6}\.(SH|SZ|BJ)$`）：非法代码不进 DLL、错误写进 `Errors`（部分合法时仍返回合法那部分的数据） |
| `get_market_snapshot` | `stock_code`*, `field_list` | `stockCode`*, `fieldList` | `fieldList` 传入但 `wrapper.get_market_snapshot` 丢弃 → 字段筛选无效（B 同样丢弃） |
| `get_stock_list` | `market`*（`'5'`/`'10'` 等数字串）, `list_type` | `market`*, `list_type` | 命名一致；本地**已做 market 校验**（必须是数字市场代码，非数字返回 `ErrorId:"-5"`——实测 DLL 对非数字不报错，只会静默返回固定 9 条列表）；`list_type` 两种写法都接受（见 §3.2） |
| `get_trading_dates` | `market`*, `start_time`, `end_time`, `count` | `market`*, `startTime`*, `endTime`* | ① **本地缺 `count`** → 无法限制"最近 N 个交易日"（B 也缺）；② 本地 `startTime`/`endTime` 标为必填，A 文档为可选（实际传空串即可）；③ 本地 `get_trading_dates` 与 `get_trading_calendar` 落到**完全相同的底层调用**，`count` 一律为默认值 `-1` |
| `get_divid_factors` | `stock_code`*, `start_time`, `end_time` | `stockCode`*, `startTime`*, `endTime`* | 本地把 `startTime`/`endTime` 标为必填（A 为可选）；功能一致 |
| `price_df` | （文档无） | `stockList`*, `period`*, `startTime`, `endTime` | 见 §4 输出差异 |

### 3.2 板块类

| 工具 | A 文档入参 | C 本地入参 | 差异说明 |
|------|-------------|-------------|----------|
| `get_sector_list` | `list_type` | `listType` | **命名不一致**：A 用蛇形，B/C 用驼峰。本地 schema 用 `listType`，但**路由两种写法都接受**（`listType` 优先），按 A 文档传 `list_type` 不再被静默忽略 |
| `get_stock_list_in_sector` | `block_code`*, `block_type`, `list_type` | `blockCode`*, `blockType`, `listType` | 同上，`list_type` → `listType`（两种写法都接受）。`blockType` 的 0/1/2 前缀规则（`BKCODE.` / `QH.`）本地与 B 一致 |

### 3.3 财务 / 经营数据类

| 工具 | A 文档入参 | C 本地入参 | 差异说明 |
|------|-------------|-------------|----------|
| `get_stock_info` | `stock_code`*, `field_list` | `stockCode`*, `fieldList` | `fieldList` 未透传给 DLL → 筛选无效（B 同样） |
| `get_financial_data` | `stock_list`*, `field_list`*, `start_time`*, `end_time`, `report_type`（默认 **`announce_time`**） | `stockList`*, `fieldList`*, `startTime`, `endTime`, `reportType`（默认 **`announce_time`**，已对齐文档） | ✅ 默认值已与文档一致 |
| `get_financial_data_by_date` | `stock_list`*, `field_list`*, `year`*, `mmdd`* | `stockList`*, `fieldList`*, `year`*, `mmdd`* | 一致；`year`/`mmdd` 的组合语义（0/0=最新、mmdd=331/630/930/1231=季报、mmdd=0=向前推 year 年同期）由 DLL 负责，两侧一致 |
| `get_gpjy_value` | `stock_list`*, `field_list`*, `start_time`, `end_time` | `stockList`*, `fieldList`, `startTime`, `endTime` | `fieldList` 在本地 schema 中**非必填**，A 文档标为必填且"不能为空"；本地 `wrapper` 也不校验空列表 |
| `get_gpjy_value_by_date` | `stock_list`*, `field_list`*, `year`*, `mmdd`* | `stockList`*, `fieldList`, `year`, `mmdd` | ✅ 已改为把 `year`/`mmdd` **原样透传给 DLL**（与 `get_scjy_value_by_date` 一致），并在唯一可确定日期时附加 `date`（见 §3.5） |
| `get_bkjy_value` | `stock_list`*, `field_list`*, `start_time`, `end_time` | `stockList`*, `fieldList`, `startTime`, `endTime` | 同 `get_gpjy_value` |
| `get_bkjy_value_by_date` | `stock_list`*, `field_list`*, `year`*, `mmdd`* | `stockList`*, `fieldList`, `year`, `mmdd` | ✅ 同 `get_gpjy_value_by_date`（`year`/`mmdd` 原样透传 + 可确定时附加 `date`） |
| `get_scjy_value` | `field_list`*（**无 stock_list**）, `start_time`, `end_time` | `fieldList`*, `startTime`, `endTime` | 一致；本地在 `wrapper` 中固定 `code="999999.SH"`、`type="7"` |
| `get_scjy_value_by_date` | `field_list`*, `year`*, `mmdd`* | `fieldList`*, `year`*, `mmdd`* | 本地传 `year`/`mmdd` 整数（`type="8"`）；与 gpjy/bkjy 的 by_date 用 date 字符串不同 → **本地内部不一致**，但与 B 一致 |
| `get_gp_one_data` | `stock_list`*, `field_list`* | `stockList`*, `fieldList`* | 一致 |

### 3.4 其余工具

| 工具 | A 文档入参 | C 本地入参 | 差异说明 |
|------|-------------|-------------|----------|
| `get_more_info` | `stock_code`*, `field_list` | `stockCode`* | 本地**无 `fieldList`**（B 也无） |
| `get_ipo_info` | `ipo_type`*, `ipo_date`* | `ipoType`*, `ipoDate`* | 命名风格差异；`ipo_type` 0/1/2、`ipo_date` 0/1 语义一致 |
| `get_cb_info` | （文档无） | `stockCode`* | 以 B 为准 |
| `get_relation` | `stock_code`* | `stockCode`* | 一致 |
| `get_gb_info` | `stock_code`*, `date_list`*, `count`* | `stockCode`*, `dateList`*, `count`* | ✅ **本地已按文档校验**：`count >= 1`、`dateList` 非空且 `len(dateList) >= count`，否则返回 `ErrorId:"-5"`（不校验时 DLL 会自行补数据，与文档语义不符） |
| `send_user_block` | `block_code`*, `stocks`*, `show` | `stocks`*, `blockCode`, `show` | 参数名顺序与 A 文档的函数签名书写顺序不同（A 是 `block_code, stocks`），但 **MCP 是命名参数，与顺序无关**，对调用方无影响；A 文档"传空列表清空板块"的行为本地保持一致；B 有 `\|\|` 分隔符校验，本地无 |
| `send_message` | `msg_str`* | `message`* | 参数名不同（本地/B 用 `message`）；底层都拼 `"MSG\|\|"` 前缀 |
| `create_sector` | `block_code`*, `block_name`* | `blockCode`*, `blockName`* | 命名风格差异 |
| `delete_sector` | `block_code`* | `blockCode`* | 同上 |
| `rename_sector` | `block_code`*, `block_name`* | `blockCode`*, `blockName`* | 同上 |
| `clear_sector` | `block_code`* | `blockCode`* | 同上；底层 `UserBlockControl` 第 4 操作码的第 4 个参数本地传 `"CLEAR"`（与 B 一致，A 文档未说明） |
| `refresh_cache` | `market`（默认 `'AG'`）, `force` | `market`, `force`（**接收但忽略**） | TQ DLL 只有 `ReFreshCacheAll`（全量刷新），无按市场/强制刷新能力 → schema 已显式注明两个参数被忽略（文档能力无法实现） |
| `refresh_kline` | `stock_list`*, `period`（仅 `1d`/`1m`/`5m`） | `stockList`*, `period`（enum `1d`/`1m`/`5m`，**路由层校验**） | ✅ 已按文档收窄枚举并对非法周期返回 `ErrorId:"-5"`（B 的 schema 反而与 DLL 支持集不一致） |

### 3.5 `year` / `mmdd` 语义与日期串拼接（已修复）

上游文档（A）对 `*_by_date` 族的 `year`/`mmdd` 组合语义有明确约定：

| 组合 | 含义 |
|------|------|
| `year=0, mmdd=0` | 最新一期数据 |
| `year=0, mmdd<300` | 最近一期向前推 `mmdd` 期（如 `mmdd=1` → 倒数第 2 期） |
| `year=0, mmdd∈{331,630,930,1231}` | 最近一期的对应季报（季报分界点 `0331/0630/0930/1231`） |
| `year>0, mmdd=0` | 最近一期向前推 `year` 年的同期数据 |

历史缺陷：本地曾用 `f"{y}{md:02d}"` 把 `(year, mmdd)` 拼成日期串传给 DLL，
`mmdd=331` 会得到 7 位串 `"2025331"`，且"倒数第 N 期""向前推 N 年同期"两种语义根本无法用日期串表达。

现实现（`tq/wrapper.py::_quarter_date` + `get_gpjy_value_by_date` / `get_bkjy_value_by_date`）：

- `year`/`mmdd` **原样透传给 DLL**（与 `get_scjy_value_by_date`、`get_financial_data_by_date` 同一路径，
  也与 B 的 `getScjyValueByDate` 一致）→ 由 DLL 解释"最新一期/倒数第 N 期/同期"等语义；
- 仅当 `year > 0` 且 `mmdd ∈ {331,630,930,1231}`（唯一可确定某一天）时，额外附加 `date="YYYYMMDD"`
  作为兼容字段（如 `year=2025, mmdd=331` → `date="20250331"`）；
- `year=0, mmdd=0` 时不附加 `date`（空串 = 最新一期）。

> 备注：B（Node）侧 `getGpjyValueByDate` 读的是 `params.date`，而其 MCP schema 只声明 `year`/`mmdd`
> → B 侧 `date` 恒为空串，实际只能取到最新一期。本地修复后语义强于 B。

**实测结论（对 `S:\win-apps\new_tdx_mock` 的 TPythClient.dll 验证）**：

| 调用 | `year/mmdd` 是否生效 |
|------|--------------------|
| `get_scjy_value_by_date`（prodata `type=8`） | ✅ 生效（`0/0` 与 `2025/331` 返回不同数值） |
| `get_gpjy_value_by_date`（prodata `type=3`） | ❌ 不生效，三种参数组合均返回同一份全量历史（107 条，19991231~20260331） |
| `get_bkjy_value_by_date`（prodata `type=5`） | ❌ 同上 |

即：**该 DLL 的 `type=3/5` 不支持按期筛选**（传 `year`/`mmdd`/`date` 均被忽略），
只有 `type=8` 支持。此为底层限制，本地无法在应用层补齐 —— 需要按期取数时请用
`get_scjy_value_by_date` / `get_financial_data_by_date`。

### 3.6 K 线数据的真实结构（实测）

`GetHISDATsInStr` 返回的是**平铺字段字典**（不是 `Value` 包裹，也不是记录数组）：

```json
{"ErrorId": "0",
 "Date": ["20251201", "20251202"], "Time": ["0", "0"],
 "Open": ["11.41", "11.51"], "High": [...], "Low": [...], "Close": [...],
 "Volume": [...], "Amount": [...], "VolInStock": [...], "ForwardFactor": [...]}
```

这与上游文档 A 描述的 `Dict{字段: {代码: [值]}}`（字段优先、代码在内层）**方向相反**：
本地是"代码在外层、字段在内层"的单股票视图；多只股票时由 MCP 层聚合成
`{代码: {字段: [值]}}`。

推论：Node 的 `price_df` 按 `data[stock].Value` 取日期，在该 DLL 上取不到任何日期
（`Value` 不存在）→ Node 的 `price_df.dates` 恒为空。本地已改为从 `Date` 字段提取。

---

## 4. 输出（返回值）差异

### 4.1 归一化不一致（最重要的结构性差异）

C 的 `main.py` 里只有 4 个工具走了 `_normalize_response`（`get_stock_list`、`get_stock_list_in_sector`、`get_trading_calendar`、`get_trading_dates`），其余工具直接透传 DLL 原始 JSON。

| 工具 | A 文档返回 | B Node 返回 | C 本地返回 | 差异 |
|------|-------------|-------------|-------------|------|
| `get_market_data` | `Dict{字段: {代码: [值]}}`（DataFrame 展开） | `{ErrorId:"0", Data:{代码: 原始dict}, Errors?}` | `{ErrorId:"0", Data:{代码: 原始dict}, Errors?}` | C 与 B 一致，但**与 A 文档结构方向相反**：A 是"字段优先、代码在内层"，C 是"代码优先、字段在内层"（见 §3.6）。C 已补上 B 的 `Errors` 字段与"全部失败返回 `ErrorId:"-7"`"逻辑 |
| `get_market_snapshot` | 扁平 dict（`LastClose`/`Now`/`Buyp`…，示例中混有 `ErrorId`） | `{ErrorId:"0", Data: 快照dict}` | `{ErrorId:"0", Data: 快照dict}` | C 与 B 一致；A 文档示例把 `ErrorId` 混在业务字段里，C 会把它提到顶层 |
| `get_market_updown_count` | （文档无） | `{ErrorId:"0", Data:{Shanghai:{upHome,downHome}, Shenzhen:…, Beijing:…, Total:{…}}}` | `{ErrorId:"0", Data:{Shanghai:…, Shenzhen:…, Beijing:…, Total:{…}}}` | ✅ 已与 B 对齐（补上 `Data` 包装）；**失败不再折算成 0**：某个指数取不到时写进 `Errors`，三个全失败返回 `ErrorId:"-1"` |
| `get_stock_list` | `List[str]` 或 `[{Code,Name}]` | `{ErrorId:"0", Data:[…]}` | `{ErrorId:"0", Data:[…]}` | 一致 |
| `get_trading_calendar` / `get_trading_dates` | `List[str]` | `{ErrorId:"0", Data:[…]}` | `{ErrorId:"0", Data:[…]}` | 一致 |
| `get_divid_factors` | `pd.DataFrame`（列 `Type/Bonus/AllotPrice/ShareBonus/Allotment`，索引 `Date`） | 原始 dict（`ErrorId` + `Value`） | 原始 dict（`ErrorId` + `Value`） | C 与 B 一致，但与 A 文档的 DataFrame 描述不同（**列名 `AllotPrice` vs B 描述里的 `AlloPrice`**，上游两处本身也不一致） |
| `price_df` | （文档无） | `{dates:[…], data:{…}}` | `{ErrorId:"0", Data:{dates:[…], data:{代码: 原始dict}}}` | ✅ 已实现：`dates` 从各股票原始结果的 `Date` 字段去重提取（实测 23 条）；`data` 结构与 B 一致（代码 → 原始 dict）。⚠️ B 的实现按 `data[stock].Value` 取日期，在该 DLL 上恒为空数组。**失败不再被吞**：部分失败附 `Errors`，全部失败返回 `ErrorId:"-7"` |
| `get_sector_list` | `List[str]` / `[{Code,Name}]` | `{ErrorId:"0", Data:[…]}` | `{ErrorId:"0", Data:[…]}`（`wrapper` 内部已构造） | 一致；注意本地 `wrapper` 只在 `list_type==0` 时做 `.1→.SH` 后缀转换，与 B 一致。**DLL 报错不再伪装成空列表**（之前恒返回 `ErrorId:"0"` + `Data:[]`，客户端掉线会被读成"今天没有板块"） |
| `get_stock_list_in_sector` | `List[str]` / `[{Code,Name}]` | `{ErrorId:"0", Data:[…]}`；`listType=0` 时把 `.1/.0/.2` 转成 `.SH/.SZ/.BJ` | `{ErrorId:"0", Data:[…]}`；`listType=0` 时已做同样的后缀转换 | ✅ 已与 B 对齐 |
| `get_stock_info` | 扁平 dict（`Name`/`Unit`/…） | `{ErrorId, Data: result.Value}` | `{ErrorId:"0", Data: result.Value}` | ✅ 已与 B 对齐（`Value` 层被提到 `Data`） |
| `get_more_info` | 扁平 dict（90+ 字段） | 原始 dict | 原始 dict | 与 B 一致，与 A 的扁平示例有层级差 |
| `get_financial_data` | `Dict{代码: {字段: [值…], announce_time:[…], tag_time:[…]}}` | `{ErrorId:"0", Data:{代码:{字段:值}}}` | `{ErrorId:"0", Data:{代码:{字段:值}}}` | C 与 B 一致；**A 文档中的 `announce_time`/`tag_time` 两列本地不会返回**（B 也不返回）。**失败不再静默丢弃**：部分失败附 `Errors`，全部失败返回 `ErrorId:"-7"` |
| `get_financial_data_by_date` | `Dict{代码: {字段: 标量}}` | `{ErrorId:"0", Data:{代码:{字段:值}}}` | 同左 | 一致（错误语义同 `get_financial_data`） |
| `get_gpjy_value` / `get_bkjy_value` | `Dict{代码: {字段: [{Date, Value}]}}` | `{ErrorId:"0", Data:{代码:{字段:值}}}` | 同左 | C 与 B 一致；A 文档的 `[{Date,Value}]` 包装层级与实际不同（错误语义同 `get_financial_data`） |
| `get_gpjy_value_by_date` / `get_bkjy_value_by_date` | `Dict{代码: {字段: [值, 值]}}` | `{ErrorId:"0", Data:{代码:{字段:值}}}` | 同左 | 一致（错误语义同 `get_financial_data`） |
| `get_scjy_value` / `get_scjy_value_by_date` | `{字段: [{Date, Value}]}`（**顶层直接是字段**，无代码层） | 原始 dict（去掉 `run_id`，`Value = Value \|\| Data`） | 原始 dict（已去掉 `run_id`） | ✅ 与 B 对齐；注意该族**没有 `Data` 层**（顶层即 `Value` 内容），与 A 文档"顶层即字段"的直觉一致但信封不同 |
| `get_gp_one_data` | `Dict{代码: {GO1:'…'}}` | `{ErrorId:"0", Data:{代码:{…}}}` | 同左 | 一致 |
| `get_ipo_info` | `List[Dict]`（`SGCode`/`SGDate`/…） | 原始 dict | 原始 dict | 与 B 一致；A 文档的列表在两侧都被包在 `Value` 里 |
| `get_cb_info` | （文档无） | 原始 dict | 原始 dict | 一致 |
| `get_relation` | `List[Dict]`（`BlockCode`/`BlockName`/`BlockType`/`GPNume`） | 原始 dict | 原始 dict | 与 B 一致 |
| `get_gb_info` | `List[Dict]`（`Date`/`Zgb`/`Ltgb`） | 原始 dict | 原始 dict | 与 B 一致 |
| `send_user_block` / `send_message` / `create_sector` / `delete_sector` / `rename_sector` / `clear_sector` / `refresh_cache` / `refresh_kline` | `{ErrorId, Error, run_id}` | 原始 dict（含 `run_id`） | 原始 dict | 与 B 一致 |

### 4.2 归一化覆盖度小结

| 归一化状态 | 工具 |
|-----------|------|
| ✅ 正确包装为 `{ErrorId:"0", Data:...}` | `get_stock_list`、`get_stock_list_in_sector`、`get_trading_calendar`、`get_trading_dates`、`get_sector_list`、`get_market_snapshot`、`get_market_updown_count`、`get_market_data`、`price_df`、`get_stock_info`、`get_financial_data(_by_date)`、`get_gpjy_value(_by_date)`、`get_bkjy_value(_by_date)`、`get_gp_one_data` |
| ✅ 有意透传 DLL 原始信封（与 B 一致） | `get_more_info`、`get_divid_factors`、`get_ipo_info`、`get_cb_info`、`get_relation`、`get_gb_info`、`get_scjy_value(_by_date)`、`refresh_cache`、`refresh_kline`、`send_user_block`、`send_message`、`create_sector`、`delete_sector`、`rename_sector`、`clear_sector` |

> 说明：后一组工具的原始返回本身就是 `{ErrorId, Error, run_id}` 或 `{ErrorId, Value: {...}}`，
> 与 B（Node）以及上游文档描述的形态一致，属于**有意不额外包装**，
> 以免与 Node 参考实现产生新的结构差异。

---

## 5. 修复记录

### 已修复（本次改动）

| # | 问题 | 处理方式 |
|---|------|----------|
| 1 | `get_market_updown_count` 缺 `Data` 包装 | 路由改为返回 `{"ErrorId":"0","Data":{Shanghai,Shenzhen,Beijing,Total}}` |
| 2 | `get_stock_list_in_sector` 缺 `.1/.0/.2 → .SH/.SZ/.BJ` 后缀转换 | `tq/wrapper.py` 在 `list_type==0` 时做转换（与 `get_sector_list` 一致） |
| 3 | `price_df` 恒返回 `dates: []` | 新增 `_extract_dates()`，从各股票原始结果的 `Date` 字段去重提取（实测 23 条） |
| 4 | `get_stock_info` 未归一化（多一层 `Value`） | 新增 `_unwrap()`，与 B 的 `{ErrorId, Data: Value}` 对齐 |
| 5 | `get_gpjy_value_by_date` / `get_bkjy_value_by_date` 日期串拼接错误 | 改为 `year`/`mmdd` 原样透传 DLL，仅在唯一可确定日期时附加 `date`（`_quarter_date()`） |
| 6 | `get_financial_data` 的 `reportType` 默认值 | 默认改为 `announce_time`（与文档一致） |
| 7 | `get_market_data` 缺 `fieldList` | 新增 `_filter_fields()`，按字段名大小写不敏感过滤；`Date` 索引字段始终保留；请求字段全不匹配时原样返回（实测 `[Date,Open,Close]` → 仅剩 `Date/Open/Close/ErrorId`） |
| 8 | `get_market_data` 的 `period` 未校验 | 路由层校验文档支持的 12 种周期，非法值返回 `ErrorId:"-5"` |
| 9 | `get_market_data` 全部失败仍返回 `ErrorId:"0"` | 全部失败返回 `ErrorId:"-7"` + `Errors`；部分失败附 `Errors` 字段（与 B 一致） |
| 10 | `refresh_kline` 的 `period` 枚举与 DLL 支持集不符 | schema 收窄为 `1d/1m/5m`，路由层校验，非法值返回 `ErrorId:"-5"` |
| 11 | `refresh_cache` 缺 `market`/`force` 参数 | schema 补充两参数（2026-12-09 起按官方签名**真正透传**，`market` 指定市场、`force` 无视 10 分钟冷却期；隔离子进程一并带上） |
| 12 | `get_market_data` 的 `fillData` 静默失效 | schema 补充说明（2026-12-09 起按传入值**真正透传**给客户端，客户端接受该键） |
| 13 | `get_scjy_value(_by_date)` 返回里残留 `run_id` | 新增 `_strip_run_id()`（与 B 一致） |
| 14 | `_filter_fields` / `_extract_dates` 按错误的"记录数组"结构实现 | 依据实测（K 线为**平铺字段字典**）重写，三种形态均兼容，见 §3.6 |
| 15 | **专业数据族**（`get_financial_data` / `get_gpjy_value` / `get_bkjy_value` / `get_gp_one_data` 等）把每只股票的失败静默丢弃，且恒返回 `ErrorId:"0"` | `tq/wrapper.py` 的 `_prodata_multi()` 改为返回 `(成功, 失败明细)`，上层按"全失败 → `ErrorId:"-7"` + `Errors`；部分失败 → `ErrorId:"0"` + `Errors`"出信封（与 `get_market_data` 一致） |
| 16 | `price_df` 静默丢弃失败项，返回"成功 + 空数据" | 路由层照 `get_market_data` 的双桶模式补 `Errors`；全部失败返回 `ErrorId:"-7"` |
| 17 | `get_market_updown_count` 把池故障 / DLL 报错折算成 0（"今天没人上涨"） | 路由层逐个指数检查 `ErrorId` 与 `UpHome/DownHome`，失败写进 `Errors`；三个全失败返回 `ErrorId:"-1"` |
| 18 | `get_sector_list` 恒返回 `ErrorId:"0"` + 空列表（DLL 报错被伪装成"今天没有板块"） | `tq/wrapper.py` 保留 DLL 的 `ErrorId`/`Error`；路由改走 `_normalize_response` |
| 19 | `_normalize_response` / `_unwrap` 按类型判断 `ErrorId`（非字符串一律当成功），整数 `ErrorId=5` 会被判成成功 | 改为 `str(ErrorId)` 比较：`None`/空串视为成功，其余非 `"0"` 一律按错误透出 |
| 20 | K 线接口把单只股票的失败放在 DLL 返回的 `Error` 字典里、顶层 `ErrorId` 仍是 `"0"`，上层读成"成功但没有数据" | `tq/wrapper.py` 的 `get_market_data()` 挑出该 `Error` 字典，返回 `ErrorId:"2"` + 错误原文 |
| 21 | 畸形 JSON-RPC 请求 → HTTP 500（body 是数组、`params` 为 null 等），调用方会当成"服务挂了" | `main.py` 按 JSON-RPC 规范回 `-32700` / `-32600` / `-32602`（HTTP 400），见 §1.5 |
| 22 | 裸 `except:` 吞掉 `asyncio.CancelledError`（3.8+ 起它继承 `BaseException`），破坏协作式取消 | 只捕获 `Exception`；读 body 失败单独兜底 |
| 23 | 工具调用异常时把 `str(e)` 原样回给客户端（泄露本机绝对路径、队列细节） | 对外只回固定文案 + 错误码，异常原文进日志（`logger.exception`） |
| 24 | 18+ 个工具 schema 声明必填、路由层不校验（缺参会带着默认值继续调 DLL，返回五花八门的 DLL 错误甚至静默返回全量数据） | 新增表驱动必填校验层，**必填项直接取自 `tools.py` 的 schema**（单一事实来源）；缺参统一 `ErrorId:"-5"` |
| 25 | 整数入参转换失败被静默改成另一个语义的值（`count="10"` → `-1` = 拉全量历史） | 统一用 `_int_arg()`：转换不了就回 `ErrorId:"-5"` |
| 26 | 列表入参传字符串时被 `list()` 拆成字符（`stockList="600519.SH"` → 9 个"股票"） | 路由入口统一归一：字符串按单个元素处理 |
| 27 | MCP 握手必经的 `notifications/initialized` 被回 `-32601 Method not found` | 通知类请求回 202（无响应体），见 §1.5 |
| 28 | 默认监听 `0.0.0.0` + 无鉴权，组合起来等于"谁能连上就能用全部工具"（含 `send_file` 读取本机文件），且启动时没有任何提示 | 启动时检测"无 `MCP_AUTH_TOKEN` + 非本机监听"并打印警告；README 补安全提示 |
| 29 | `send_file` 的 `filePath` 无任何限制 | 新增可选目录白名单 `TDX_SEND_FILE_ROOTS`（`;` 分隔）；**默认不配置 = 不限制**（保持历史行为），配置后越界（含 `..` 穿越）回 `ErrorId:"-5"` |
| 30 | `TDX_PORT=abc` / `TDX_PORT=3100,` 直接抛裸 `ValueError` 栈崩在启动阶段；`TDX_MIN_WORKERS=abc` 同理 | 端口/worker 数量改为可读报错（`SystemExit` 带原因）或回落到默认值 |
| 31 | 池投递失败（worker 的队列已关闭）时任务悬在 `_pending` 里、任务计数不归零 → 池误判"还有在途任务"（不缩容、误判过载），调用方还要白等到超时 | `pool.py` 的 `submit()`：投递失败立即清理 pending/计数并回 `ErrorId:"-1"`；worker 在"选中 → 投递"之间死掉时换一个就绪 worker 重投 |
| 32 | "没有就绪的 worker"只有一句 `No alive worker available`，看不出是"worker 死了"还是"还没初始化完" | 报错带上存活数与"未完成 TQ 初始化"的说明；任务计数归零时删掉 key（不留 `{"wid": 0}` 幽灵计数） |
| 33 | 监控判断"客户端是否启动成功"用的是 **10 秒陈旧缓存**（缓存里存的是启动**之前**的 `False`）→ 必然误判启动失败 → 走备选方案又启动一个客户端实例 → 两个实例抢同一个 TQ 会话 → 所有 `run_id` 失效（实测 2026-12-09 13:27） | 启动后改用**新鲜检测**（`_check_running_fresh` / `_wait_running`，最多等 12s 确认进程真的出现） |
| 34 | 三处裸 `except:`（`_parse` / `_cleanup_conn_file` / `health_check`）会连 `KeyboardInterrupt`、`SystemExit` 一起吞掉 | 改为精确捕获（`ValueError, TypeError` / `OSError` / `Exception`） |
| 35 | 结果/日志/初始化上报的收取用 `run_in_executor(mp_queue.get)`：阻塞的 get **一直占着默认线程池的线程**（每 0.5s 换一次），`process.join()`、监控的 PowerShell 调用都得排在后面；核数少时线程池容易被占满，每个结果还要多一次"executor → 事件循环"往返 | 新增 `QueueBridge`：**常驻读线程**（专用守护线程阻塞在 `mp.Queue.get`）+ `asyncio.Queue` 桥接（`call_soon_threadsafe` 投递），事件循环侧直接 await；池停止时读线程一并退出，不留悬挂线程 |
| 36 | 批量分页没对齐官方 `ErrorId=19`（"数据过大，无法完全返回"）语义：遇 19 仍继续翻页，且最终 ErrorId 取自最后一页 → 数据被截断却被报成"成功" | `_batch` 命中 19 即停止翻页并保留 `ErrorId=19`；`_shape_batch` 对 19 仍按成功形状把已取到的部分放进 `Data`，并附"返回结果不完整"说明 |
| 37 | 上游 `ErrorId=20`（TQ 会话失效）没有专门语义：当成普通错误应答返回，而连接其实已经死了（下一个请求必然再错），调用方也看不出是"会话失效" | 对齐官方 `tqcenter.py::_json_loads_with_errorid_guard`：`_call()` 的三处解析点（首段 / 续段 / 分页合并，官方 482/519/521）命中 `ErrorId=20` 即抛 `TqFatalError`；worker 捕获后回**保留 `ErrorId=20`** 的错误信封 → 关闭 TQ 连接 → 以退出码 `TQ_FATAL_EXIT_CODE` 退出，池补一个新 worker（新的 `run_id`）。初始化**不走**拦截器（官方 884-900 用原始 `json.loads`） |
| 38 | 默认监听 `0.0.0.0` + 默认无鉴权 = **默认对外开放全部工具**（含 `send_file` 读本机文件），只能靠"启动时打一条警告"提醒；命令行也无法改监听地址 | 默认监听地址改为 `127.0.0.1`（`Config.host` 与 `TDX_HOST` 的默认值），对外提供服务时显式 `--host 0.0.0.0`（命令行优先于环境变量）；"无鉴权 + 非本机监听"的启动告警保留 |

### 实测验证（真实 DLL：`S:\win-apps\new_tdx_mock\PYPlugins\TPythClient.dll`）

| 项目 | 结果 |
|------|------|
| `node-tdx-mcp` 验收测试（32 项） | ✅ 32/32 PASS |
| `get_market_updown_count` | `{"ErrorId":"0","Data":{"Shanghai":{"upHome":236,"downHome":2113},...,"Total":{...}}}` |
| `get_stock_info` | `{"ErrorId":"0","Data":{"Name":"浦发银行",...}}` |
| `get_stock_list_in_sector`（`listType=0`） | `["999999.SH","399001.SZ",...]`（后缀已还原） |
| `price_df` | `dates` 23 条，`data[code]` 含 `Date/Open/High/Low/Close/...` |
| `get_market_data` + `fieldList` | 字段按请求过滤生效 |
| `refresh_kline`（`period=1w`） | `ErrorId:"-5"` + 说明（仅支持 `1d/1m/5m`） |

### 本轮已修复（P2，入参校验与参数别名）

- **入参校验补齐**（统一用 `ErrorId:"-5"`，与周期校验一致）：
  - `get_stock_list`：`market` 必须是数字市场代码（实测非数字时 DLL 不报错，只会静默返回固定 9 条）
  - `get_market_data`：`dividendType` 只允许 `none/front/back`（非法值不再静默回落成 `0`）；
    股票代码本地校验 `^\d{6}\.(SH|SZ|BJ)$`，非法代码不进 DLL，错误写进 `Errors`
  - `get_gb_info`：`count >= 1`、`dateList` 非空且 `len(dateList) >= count`（不校验时 DLL 会自行补数据）
- **`list_type` / `listType` 双写法兼容**：`get_stock_list` / `get_sector_list` /
  `get_stock_list_in_sector` 的路由两种写法都接受（schema 里的那个优先），按文档传参不再被忽略。
- 回归用例：`tests/test_param_validation.py`（14 条）。

### 本轮已修复（P3，必填参数与协议层）

- **必填参数统一校验**：新增表驱动校验层，必填项**直接取自 `tools.py` 的 schema**
  （单一事实来源，不会两处漂移）。缺参统一 `ErrorId:"-5"`，不再带着默认值继续调 DLL
  （之前 `get_trading_calendar` 会静默忽略 `market` 返回全量历史日历，
  `send_warn` 会回 DLL 的 `time_list length = 0`）。
- **协议层按 JSON-RPC 规范回错**：畸形请求不再 500，见 §1.5。
- **整数/列表入参不再静默改语义**：`count="10"` 按 10 处理，转不了就 `-5`；
  列表传字符串按单个元素处理，不再被拆成字符。
- 回归用例：`tests/test_error_visibility.py`（7 条）、`tests/test_protocol_robustness.py`（23 条）。

### 仍未修复（P2，健壮性与命名一致性）

- **`list_type` / `listType` 命名不一致**：schema 层仍按本地惯例用驼峰（`get_sector_list` /
  `get_stock_list_in_sector`）与蛇形（`get_stock_list`）各一半；但**路由两种写法都接受**，
  按文档传参不会再被静默忽略。schema 未统一是为了不破坏既有调用方。
- **`get_stock_info` 的 `fieldList`**：仍未透传给 DLL（B 同样未实现）。
- **上游 18 个交易/委托类接口**未实现（本项目定位为只读行情服务）。
- **`download_financial_data`**（B 有）未实现 → 财务/经营数据包无法由 MCP 侧触发下载。
- **`get_gpjy_value_by_date` / `get_bkjy_value_by_date` 的按期筛选在底层无效**：实测该 DLL 的
  prodata `type=3/5` 忽略 `year`/`mmdd`/`date`，恒返回全量历史（见 §3.5）；属底层限制。

### 附：当前"本地 ≠ B"剩余清单

仅剩命名与个别底层能力差异（见上"仍未修复"），**返回结构层面已全部与 B 对齐**。

## 6. 文档一致性核对（2026-12-06）

新增 `tests/test_mcp_api_docs.py` + `tests/mcp_api_specs.py`：以本目录 47 篇文档为基准，
逐个接口核对 **入参**（参数名 + 必填性）与 **出参**（返回值字段），并断言"实际偏差 == 已知偏差"
（防止实现或文档漂移）。完整结果见 [`API_TEST_REPORT.md`](./API_TEST_REPORT.md)。

核对**新发现**（此前未记录）及本轮处理：

| # | 问题 | 说明 | 本轮处理 |
|---|------|------|---------|
| 1 | **`refresh_cache` 会让 worker 进程崩溃** | TQ DLL 的 `ReFreshCacheAll` 实测 `exitcode=3221225477`（访问违例）或把调用挂死到 30s 超时；池可自愈（补 worker、在途请求返回"已退出，任务中断"），但该接口不能常规调用 | **已隔离**：改到一次性子进程里执行（`py_tdx_mcp/refresh.py`），DLL 崩了只崩子进程，worker 存活，调用方拿到文档形状的 `{ErrorId, Error, run_id}`。刷新动作本身仍失败（DLL 缺陷，需上游修复） |
| 2 | **`get_sector_list` 语义与文档不符** | 文档写"等价 `get_stock_list('10')`（全部板块代码）"，实现调的是 `GetBlockListInStr`（客户端自建板块列表），当前客户端该列表为空 → 返回 `[]`；**与 B 一致**，非本地 bug | **已按文档改**：改调 `GetStockListInStr('10')`，实测返回 587 个板块 |
| 3 | **板块/刷新类接口的返回字段是 `Msg` 而不是 `Error`** | 文档的 `## 返回值` 表声明 `ErrorId`/`Error`/`run_id`，实测为 `ErrorId`/`Msg`/`run_id` | **已改**：MCP 层把 `Msg` 改名为 `Error`（值不变） |
| 4 | **`get_ipo_info` 字段大小写不符** | 文档写小写 `code`/`name`/`setcode`，实测为大写 `Code`/`Name`/`SetCode` | **已改**：MCP 层改名为小写 |
| 5 | **`get_divid_factors` 缺 4 个文档字段** | 文档声明 `Bonus`/`AllotPrice`/`ShareBonus`/`Allotment`，实测扁平 dict 只有 `Date`/`Type`/`Value` 三个数组 | **已改**：把 `Value` 数组拆成四个具名列 |

另有 8 项**入参**偏差（`count`/`field_list` 缺失、必填性不一致等）一并消除，详见
[`API_TEST_REPORT.md`](./API_TEST_REPORT.md) 的「已消除的偏差」。

## 7. 与 B（node-tdx-mcp）的返回值分歧（2026-12-06）

第 2–5 项的改动使本地的返回形状**与 B 不再一致**。取舍：以本目录 `docs/mcp-api/*.md`
（上游 tqcenter 文档）为事实基准，本地跟文档走；B 跟实现走。

| 接口 | 本地（跟文档） | B（node-tdx-mcp） |
|------|---------------|-------------------|
| `get_divid_factors` | `{Date, Type, Bonus, AllotPrice, ShareBonus, Allotment}` | `{Date, Type, Value}`（`Value` 为二维数组） |
| `get_ipo_info` | `code` / `name` / `setcode`（小写） | `Code` / `Name` / `SetCode`（大写） |
| 板块族 / `send_user_block` / `send_message` / `refresh_cache` / `refresh_kline` | `Error` | `Msg` |
| `get_sector_list` | `GetStockListInStr('10')` → 587 个板块 | `GetBlockListInStr` → 客户端自建板块（当前为空） |
| `refresh_cache` | 一次性子进程隔离，worker 不被打死 | 直连 DLL，调用进程会崩 |

B 的验收套件（`src/bin/mcp-test-all.py`）在本轮改动后仍 **32/32 PASS**（断言较宽松，
只检查关键字段存在），因此两边的行为差异不会破坏既有调用方。

## 8. 新版 TPythClient.dll 协议迁移（2026-12-09）

### 8.1 背景

mock 客户端于 2026/12/9 09:20 升级了 `PYPlugins\TPythClient.dll`（同刻
`PYPlugins\user\tqcenter.py`、`tqserver.py` 也更新，`user/` 与 `sys/` 内容哈希相同）。
新版 DLL 把连接与数据接口全部改成 **JSON RPC**，旧版按位置传参的导出在新版下统一返回
`{"ErrorId":"7","Error":"server return none"}`。

旧版 5 参 `InitConnect` 会被新版 DLL 判为 `ErrorId=10 初始化连接 JSON 入参错误` ——
这正是生产实例（3100/3101/3102）与 rust 版实例全面不可用的直接原因，与分钟线数据本身无关。

### 8.2 导出对照

| 导出 | 旧版签名 | 新版签名 | 本项目处理 |
|------|----------|----------|-----------|
| `InitConnect` | `(run_id, dll_path, conn_path, run_mode, py_version)` | `(json)` 单参 JSON | 改为 JSON：`path`/`dll_path`/`run_mode`/`py_version`/`isReInit` |
| `GetTdxDataStr` | — | `(run_id, json, timeout)` | 通用查询入口 |
| `SetMsgToMain` | — | `(run_id, json, timeout)` | 消息 / 自选股 / 自定义板块 |
| `GetProDataInStr` | `(run_id, json, timeout)` | 同左 | 保持不变，但 `type` 必须传**整数**（传字符串会报 `json has no id`） |
| `CloseConnect` | `(run_id, run_mode)` | 外部进程调用必定 0xC0000005 | **不再调用**，只清理连接文件 |
| `GetHISDATsInStr` / `GetREPORTInStr` / `GetStockListInStr` / `GetTradeCalendarInStr` … | 位置参数 | 全部失效 | 改走 `GetTdxDataStr` |

`py_version` 按官方 `tqcenter.py` 的做法由 `sys.version_info` 动态生成（主次版本拼接，如 311）。

### 8.3 `GetTdxDataStr` 的 type 映射

| type | 用途 | type | 用途 |
|------|------|------|------|
| 0 | 股票列表 | 12 | 交易日历 |
| 1 | K 线 | 16 | `refresh_cache` |
| 2 | 股票信息 | 17 | `refresh_kline` |
| 3 | 快照 | 19 | 用户自选股板块 |
| 4 | 除权除息 | 20 | `more_info` |
| 5 | 板块列表 | 21 | 股本信息（`gb_info`，需带 `gb_type`） |
| 6 | 板块成分股 | 23 | 所属板块 |
| 8 | 可转债基础信息 | 9 | 新股/新债申购 |

`SetMsgToMain` 的 type：`1` 自选股增删（`modify_type` 0=加 1=删）、`2` 发消息、
`11/12/13/14` 建/删/改名/清空自定义板块。

专业数据族（财务/经营/成交）仍走 `GetProDataInStr`，type 为 1..9：
1=财务、2=按期财务、3=经营业绩、4=按期经营、5=板块经营、6=按期板块、7=市场成交、8=按期成交、9=个股单期。

### 8.4 新版协议带来的行为差异（已在 MCP 层抹平）

| 差异 | 新版 DLL 行为 | 本项目处理 |
|------|---------------|-----------|
| 复权类型 | 按**字符串**解析（`none`/`front`/`back`） | 路由层直接透传字符串（封装层兼容旧的整数写法） |
| `count>0` | 忽略 `start_time`，只给 `end_time` | 封装层与官方一致 |
| K 线返回 | `Value` 变成**按股票代码索引的字典** | 封装层取出本次请求那只股票的字段表，MCP 层形状不变 |
| 交易日历 | 成功应答**不带 `ErrorId`** | 封装层补 `"ErrorId":"0"`（否则健康检查探针会误判失败并反复重建池） |
| `get_ipo_info` | `code` 带市场后缀、无 `setcode` | MCP 层还原为裸代码 + `setcode`（市场码 0=深 1=沪 2=京） |
| 分钟线（1m/5m/…） | 客户端**无 L2 权限**时返回 `ErrorId=5`「客户端没有L2权限，无法获取小于日线的数据」 | 原样透传（不再崩溃）；**分钟线无数据的根因即客户端缺 L2 权限** |

> 旧版 DLL 在取小于日线的数据且 `count>0` 时会直接 0xC0000005 崩溃（worker 被打死）。
> 新版改为返回明确的 L2 权限错误，这也是本次崩溃消失的直接原因。

### 8.5 参考实现

官方新版参考代码位于 `S:\win-apps\new_tdx_mock\PYPlugins\user\tqcenter.py`（与 `sys/` 内容相同），
是本次协议与载荷的唯一权威来源。

---

## 9. 官网文档核对与接口补齐（2026-12-09）

### 9.1 核对范围与结论

以官网《通达信量化平台文档》快照（2026-12-09）为基准，逐条比对了本项目已实现的
**55 个接口**的入参与出参：

- 入参：除下文 §9.3 的三处外，已实现接口的参数名、必填性、默认值与官网一致
  （本项目用驼峰参数名，路由同时接受官网的蛇形写法，见 §1.1）。
- 出参：已实现接口的返回字段与官网一致（结构差异见 §4）。

结论：**已实现接口的入参/出参无实质变更**，缺口集中在"官网有、本地没有"的接口，
以及"声明了但没生效"的参数（本节 §9.3 / §9.4）。

### 9.2 枚举差异：官网列举 vs 客户端实际支持

官网《常量枚举》页（<https://help.tdx.com.cn/quant/docs/markdown/Dict.html>）枚举了一部分
**云端服务**的取值，本地客户端并不接受。本项目按"客户端实际支持"收敛，并在 schema /
路由层显式拒绝，避免调用方拿到含义不明的默认行为。

| 枚举 | 官网列举 | 客户端实际支持 | 处理 |
|------|----------|----------------|------|
| `dividend_type` | `none` / `front` / `back` / `front_ratio`（等比前复权）/ `back_ratio`（等比后复权） | 只有 `none` / `front` / `back` | 只接受前 3 个；传 `front_ratio`/`back_ratio` 客户端报 `ErrorId=5 dividend_type error`，本地直接返回 `ErrorId:"-5"` |
| `period` | 10 个：`1m`/`5m`/`15m`/`30m`/`1h`/`1d`/`1w`/`1mon`/`1q`/`1y`，另有 6 个标注"云端公式计算有效"：`5s`/`10s`/`15s`/`20s`/`fst`/`auc` | 12 个：官网那 10 个 + `10m` + `45d`；**不接受**那 6 个云端周期 | 本地枚举 = 客户端支持集；云端周期在路由层就以 `ErrorId:"-5"`（周期格式错误）拒绝 |
| `market`（`refresh_cache`） | `AG`/`HK`/`US`/`QH`/`QQ`/`NQ`/`ZZ`/`OF`/`ZS`/`OJ` | 接受并按官方签名透传 | 见 §9.3 |

> 官网《常量枚举》里其它几族（`order_type` 下单方向、`price_type` 委托价类型、
> `Status` 委托状态、`domain` 沪深京市场/板块/分类域）都属于**交易与云端选股**能力，
> 本地没有对应实现，见 §2.1 与 §9.6。

### 9.3 本轮修复的三处"声明了但没生效"

| 接口 | 现象 | 修复 |
|------|------|------|
| `refresh_cache(market, force)` | schema 要求传这两个参数，路由却丢弃、封装里硬编码 `market="AG"`/`force=False` | 按官方签名真正透传（隔离子进程一并带上）；`force=True` 时无视 10 分钟冷却期 |
| `get_market_data(fill_data)` | 官方 `get_market_data` 有 `fill_data`（多股取 K 线时向后填充空缺），客户端接受该键，本地只声明没传 | 按传入值透传 |
| `get_cb_info(field_list)` | 官网对应 `get_kzz_info(stock_code, field_list)`；本地工具无 `fieldList`，返回的是 `Value` 列表而非记录本身 | 返回一条**扁平记录**（与官网 `tqcenter` 同形状）并支持字段筛选；工具名沿用 Node 版的 `get_cb_info` |

### 9.4 本轮新增的 10 个接口

| MCP 工具 | 官网接口 | DLL 载荷 |
|-----------|----------|-----------|
| `get_user_sector` | `get_user_sector(block_bond)` | `GetTdxDataStr` type=19（`block_bond`：0=股票 1=债券 2=主体） |
| `del_user_block` | `del_user_block(block_code, stocks, show)` | `SetMsgToMain` type=1 `modify_type=1` |
| `get_gb_info_by_date` | `get_gb_info_by_date(stock_code, start_date, end_date)` | `GetTdxDataStr` type=21 `gb_type=1`（按区间取股本变动） |
| `get_market_snapshot_batch` | 同名 | `GetTdxDataStr` type=27 |
| `get_stock_info_batch` | 同名 | `GetTdxDataStr` type=28 |
| `get_more_info_batch` | 同名 | `GetTdxDataStr` type=29 |
| `formula_zb` | `formula_zb(formula_name, formula_arg, xsflag)` | `TdxFuncMain` type=3（技术指标） |
| `formula_xg` | `formula_xg(...)` | `TdxFuncMain` type=3（条件选股） |
| `formula_exp` | `formula_exp(...)` | `TdxFuncMain` type=3（专家系统） |
| `formula_get_all` | `formula_get_all(formula_type)` | `TdxFuncMain` type=5（公式清单） |

两点实现说明：

- **公式族必须"先设数据再计算"**，而数据设置状态保存在客户端**连接**里；本项目是多
  worker 的连接池，跨调用会落到另一条连接上，客户端只会回 `no find formula setting`。
  因此 `formula_*` 把"设置公式数据"（`TdxFuncMain` type=1）与"计算公式"（type=3）
  合并成**同一次 worker 调用**（`wrapper.formula_run`），并因此比官网多出
  `stockCode` / `stockPeriod` / `count` / `dividendType` 等取数参数。
- **批量族**（type=27/28/29）的返回值是 `{代码: 记录}` 字典，响应里还带
  `StockBatchPaged` / `has_more_stock_batch` / `next_stock_batch_index`；客户端的
  "股票池业务分页"已按官方做法合并，MCP 层统一整理成 `{ErrorId, Data: {代码: 记录}}`。

### 9.5 客户端自带 MCP 桥（127.0.0.1:17709）

新版客户端（`TdxW.exe`）自己监听了一个 HTTP 桥：`http://127.0.0.1:17709/`，
请求体是 `{"method": ..., "params": ...}`，白名单约 55 个 `tqcenter` 方法。
它**不需要 DLL、不需要 worker 池**，可以直接调起客户端里的方法。

- 它印证了本项目用的载荷与官方 `tqcenter.py` 一致（两边结果一致）。
- 其中 `tqserver` / `TdxAiData` 的专有函数（`get_minute_data`、`get_tick_data`、
  `get_call_auction` 等）属于**云端**能力，本地客户端侧没有对应实现，
  通过该桥调用同样拿不到。

### 9.6 仍未实现 / 本地不可用

| 接口 | 原因 |
|------|------|
| 13 个交易/委托类接口（§2.1） | 本项目定位为只读行情服务，刻意不暴露 |
| `get_minute_data` / `get_tick_data` / `get_call_auction` 等 | 官网云端（TdxAiData）能力，本地客户端无对应实现 |
| 分钟线（`1m`/`5m`/…）数据 | **客户端没有 L2 权限**，TQ DLL 明确返回 `ErrorId=5`；需要给客户端开 L2 后重启客户端 |

> **分钟线还有另一条路**：绕开通达信客户端，直接用 **TDX 服务器的 TCP 协议**
> （classic protocol，`GetSecurityBars` 的 category 0/1/2/3/7 = 5/15/30/60/1 分钟线）。
> 这条路**不需要 L2 权限**，与本地客户端是否登录无关——`easy-tdx-rust`
> （`H:\code\rust-easy-tdx`）实测可用：单次最多 800 根，`start` 偏移可往前翻页
> （实测 1 分钟线可回溯到 2026-11-25），沪深两市都正常，日线数值与本项目的
> TQ 通道逐字段吻合（如 600000.SH 2026-12-08：O 10.48 / H 10.50 / L 10.18 /
> C 10.27 / 量 67675584 / 额 69674.83 万）。
> 本项目目前只走 TQ DLL，尚未接这条 fallback。

### 9.7 官网第二批新增接口（2026-12-09，提交 `3fdaf29`）

按官网《通达信量化平台文档》补齐的第二批接口，载荷与官方 `tqcenter.py` 逐条核对一致：

| MCP 工具 | 官网接口 | DLL 载荷 |
|-----------|----------|---------|
| `get_kzz_info_batch` | `get_kzz_info_batch(stock_list, field_list)` | `GetTdxDataStr` type=30（批量可转债信息） |
| `get_stock_mark` | `get_stock_mark(stock_list)` | `SetMsgToMain` type=18（股票标记） |
| `get_sector_list_ds` | `get_sector_list_ds(list_type)` | `GetTdxDataStr` type=5 `market=110`（扩展市场板块） |
| `get_pricevol` | `get_pricevol(stock_list)` | `GetTdxDataStr` type=24（量价） |
| `get_zdt_data` | `get_zdt_data(stock_list)` | `GetTdxDataStr` type=26（涨跌停） |
| `get_exday_data` | `get_exday_data(stock_code, count)` | `GetTdxDataStr` type=25 `request_type=1` |
| `get_exday_data_by_date` | `get_exday_data_by_date(stock_code, start_date, end_date)` | `GetTdxDataStr` type=25 `request_type=2` |
| `get_mainwnd_info` | `get_mainwnd_info()` | `GetTdxDataStr` type=31（主窗口信息） |
| `set_mainwnd_gp` | `set_mainwnd_gp(stock_code)` | `SetMsgToMain` type=19（设置主窗口股票） |
| `send_file` | `send_file(file_path)` | `SetMsgToMain` type=3 |
| `send_warn` | `send_warn(stock_list, time_list, …)` | `SetMsgToMain` type=4 |
| `send_bt_data` | `send_bt_data(stock_code, time_list, data_list, count)` | `SetMsgToMain` type=5 |

三点说明：

- **批量族**（type=24/26/30、`SetMsgToMain` type=18）的返回值是 `{代码: 记录}` 字典，
  MCP 层统一整理成 `{ErrorId, Data: {代码: 记录}}`；`_batch` 同时支持
  `GetTdxDataStr` 与 `SetMsgToMain` 两个入口，并按客户端的"股票池业务分页"
  （`stock_batch_start_index` / `has_more_stock_batch` / `next_stock_batch_index`）
  合并所有批次。
- **客户端交互族**（`set_mainwnd_gp` / `send_file` / `send_warn` / `send_bt_data`）
  会**改变客户端状态**，与其它只读接口不同：自动用例只覆盖它们的**入参校验**
  （非法入参统一 `ErrorId:"-5"`，不落到客户端），不做实调，避免测试时打扰
  正在使用客户端的人。
- **`get_gb_info_by_date` 的日期参数是可选项**：实测省略 `startDate` / `endDate`
  时客户端返回该股票的**全部**股本变动历史（上游签名里这两个参数本来就有默认值），
  因此 schema 按可选暴露，文档同步标注（HTTP 桥 `127.0.0.1:17709` 仍要求这两个键）。


