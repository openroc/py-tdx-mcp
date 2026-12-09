# MCP 接口与上游文档的一致性核对报告

> 生成方式：`tests/test_mcp_api_docs.py`（数据驱动，规格在 `tests/mcp_api_specs.py`）
> 运行：`python -m pytest tests/test_mcp_api_docs.py -v -s`
> 服务地址：环境变量 `TDX_MCP_URL`（默认 `http://localhost:3100`），服务不可达时整组跳过。
>
> 本轮实测环境：Python 3.11 / py-tdx-mcp（生产实例，端口 3100）/ TdxW 客户端未重启。

## 核对什么

上游 `docs/mcp-api/*.md` 描述的是 **tqcenter 底层 Python API**（snake_case 入参、直接返回值），
不是 MCP 工具契约。本轮以文档为**事实基准**，逐个接口核对三件事：

| 核对项 | 方法 |
|--------|------|
| **入参** | 文档 `## 参数` 表 → 驼峰映射 → 与 `tools/list` 公布的 `inputSchema` 比对（参数名 + 必填性） |
| **出参** | 实调接口 → 文档 `## 返回值` 表（或 `## 返回示例`）里的字段必须出现在响应中（位置按接口族区分） |
| **覆盖** | 65 篇文档每篇都要有用例；README 标 ❌ 的 13 个接口必须**没有**暴露成 MCP 工具；每个暴露出来的工具都要有用例 |

已知偏差写在 `tests/mcp_api_specs.py` 的 `known_*` 里，用例断言"实际偏差 == 已知偏差"，
**出现新偏差即失败**（等于给文档/实现的一致性上了回归锁）。

## 总览

```
191 passed, 11 skipped        # 全量 pytest tests
```

其中文档一致性用例 `168 passed, 11 skipped`（`tests/test_mcp_api_docs.py`），
其余为入参校验/参数别名行为用例与池伸缩用例。

| 分类 | 数量 | 说明 |
|------|------|------|
| ✅ 入参出参都与文档一致 | 43 | 见下表 |
| ✅ 上一轮的入参偏差 | 8 | **已消除**（见「已消除的偏差」） |
| ✅ 上一轮的出参偏差 | 5 类 | **已消除**（见「已消除的偏差」） |
| ❌ 文档标注未实现 | 13 | 未暴露成 MCP 工具（符合预期） |
| ⏭️ 跳过实调 | 11 | `refresh_cache`（DLL 会崩调用进程，已隔离）+ 5 个有副作用的板块接口 + `del_user_block` + 4 个客户端交互接口（`set_mainwnd_gp`/`send_file`/`send_warn`/`send_bt_data`，只校验入参） |

> 上一轮（`9e86f19`）的结果是 19 一致 / 8 入参偏差 / 5 类出参偏差；本轮把这些偏差全部改到与文档一致。
>
> 2026-12-09 第二批：官网补齐的 12 个接口（含自选板/批量/量价/涨跌停/日线统计/主窗口/
> 发文件发预警发回测数据）全部补上文档页与用例，工具数 43 → 55。

## 一致（入参出参全部命中）

| 接口 | 文档字段 | 实测 |
|------|----------|------|
| `get_stock_info` | 11 | 全部命中（DLL 另多返回 52 个文档未列的字段） |
| `get_market_snapshot` | 15 | 全部命中（另多 11 个） |
| `get_market_data` | 10 | 全部命中 |
| `get_stock_list` | Code/Name | 全部命中 |
| `get_stock_list_in_sector` | Code/Name | 全部命中 |
| `get_trading_dates` | `List[str]` | 返回 `20251201` 等 8 位日期串 |
| `get_financial_data` | 7 | 全部命中（含 `announce_time`/`tag_time`） |
| `get_financial_data_by_date` | 5 | 全部命中 |
| `get_gpjy_value` | GP3 | 命中（另多 4 个 GP 字段） |
| `get_gpjy_value_by_date` | GP1–GP5 | 全部命中 |
| `get_bkjy_value` | BK5/BK6/BK9 | 全部命中 |
| `get_bkjy_value_by_date` | BK9–BK13 | 全部命中 |
| `get_scjy_value` | SC1/SC3/SC4/SC5 | 全部命中 |
| `get_scjy_value_by_date` | SC6–SC10 | 全部命中 |
| `get_gp_one_data` | GO1–GO5 | 全部命中 |
| `get_relation` | 4 | 全部命中 |
| `get_gb_info` | 3 | 全部命中 |
| `send_message` | 文档无返回值表 | 返回标准信封 |

### 本轮由「偏差」转为「一致」

| 接口 | 文档字段/参数 | 实测 |
|------|---------------|------|
| `get_trading_dates` | `count`（返回最近的 count 个交易日） | 传 `count=10` 返回区间最后 10 个交易日 |
| `get_more_info` | `field_list` | 传 `fieldList` 只返回指定字段，不传返回全部 |
| `get_financial_data` | `start_time` 必填 | schema 已标必填 |
| `get_gpjy_value` / `get_bkjy_value` | `field_list` 必填 | schema 已标必填 |
| `get_stock_list_in_sector` | `list_type` 必填 | schema 已标必填 |
| `send_user_block` | `block_code` 必填 | schema 已标必填 |
| `refresh_cache` | `market`/`force` 必填 | schema 已标必填 |
| `get_divid_factors` | `Type`/`Bonus`/`AllotPrice`/`ShareBonus`/`Allotment` | 5 列全部命中（`Date` 作索引） |
| `get_ipo_info` | `code`/`name`/`setcode`（小写） | 小写字段命中 |
| `get_sector_list` | 等价 `get_stock_list('10')` | 587 个板块（`Code`/`Name`），非空 |
| 板块族 / `send_user_block` / `send_message` / `refresh_cache` / `refresh_kline` | `ErrorId`/`Error`/`run_id` | `Error` 命中，`Msg` 不再出现 |

本地独有工具（上游无文档）同样可用：`get_market_updown_count`、`price_df`、
`get_trading_calendar`、`get_cb_info`。

## 已消除的偏差（上一轮 → 本轮）

### 入参（8 个接口）

| 接口 | 上一轮偏差 | 本轮处理 |
|------|-----------|---------|
| `get_trading_dates` | 文档有 `count`，schema 没有；`start_time`/`end_time` 文档可选、MCP 标为必填 | 补 `count`（透传 DLL），`startTime`/`endTime` 改可选 |
| `get_more_info` | 文档有 `field_list`，schema 没有（COMPARISON §3.4） | 补 `fieldList`，MCP 层按字段名过滤 `Value` |
| `get_financial_data` | `start_time` 文档必填、MCP 标为可选 | schema 改必填 |
| `get_gpjy_value` / `get_bkjy_value` | `field_list` 文档必填、MCP 标为可选 | schema 改必填 |
| `get_stock_list_in_sector` | `list_type` 文档必填、MCP 标为可选 | schema 改必填 |
| `send_user_block` | `block_code` 文档必填、MCP 只把 `stocks` 标为必填 | schema 补 `blockCode` 必填 |
| `refresh_cache` | `market`/`force` 文档标必填、MCP 标为可选 | schema 改必填 |

> 除 `get_stock_list` 的 `list_type`（保持蛇形）、`send_message` 的 `msg_str → message`，
> 以及 `get_sector_list`/`get_stock_list_in_sector` 的 `list_type → listType` 这几个
> 已知例外外，其余 snake_case 参数都按驼峰映射。

### 出参（5 类）

| 接口 | 上一轮实测 | 本轮处理 |
|------|-----------|---------|
| `get_divid_factors` | 扁平 dict（`Date`/`Type`/`Value`），4 个字段不存在 | 把 `Value` 拆成 `Bonus`/`AllotPrice`/`ShareBonus`/`Allotment` 四列 |
| `get_ipo_info` | 字段是大写 `Code`/`Name`/`SetCode` | 改名成文档的小写 `code`/`name`/`setcode` |
| `create_sector`/`rename_sector`/`clear_sector`/`delete_sector`/`send_user_block`/`refresh_cache`/`refresh_kline` | `Error` 不存在，实际是 `Msg` | MCP 层把 `Msg` 改名为 `Error`（值不变） |
| `get_sector_list` | 调 `GetBlockListInStr`（自建板块），返回 `[]` | 按文档语义改调 `GetStockListInStr('10')`，返回 587 个板块 |
| `refresh_cache`（稳定性） | `ReFreshCacheAll` 弄崩调用进程（exitcode=3221225477） | 隔离到一次性子进程执行，worker 不再被打死 |

> 与 Node 实现的分歧（Node 仍返回旧的 `Msg`/`Code` 等形状、仍直连会崩的 DLL）：
> 见 `COMPARISON.md` §7。本地以 `docs/mcp-api/` 文档为基准。

### 结构性差异（不算失败，但调用方要知道）

- `get_market_data` 方向与文档相反：文档 `{字段: {代码: [值]}}`，本地 `{代码: {字段: [值]}}`（COMPARISON §3.6）。
- `get_more_info`、`get_relation`、`get_scjy_value(_by_date)` 比文档多一层 `Value`（与 Node 一致）。
- 多个接口的 DLL 返回字段比文档多（`get_stock_info` 多 52 个、`get_more_info` 多 6 个），文档只列了主要字段。

## 未实现（13 个，README 标 ❌）

`cancel_order_stock`、`order_stock`、`query_stock_orders`、`query_stock_positions`、
`query_stock_asset`、`stock_account`、
`download_file`、`exe_to_tdx`、`print_to_tdx`、
`get_subscribe_hq_stock_list`、`subscribe_hq`、`unsubscribe_hq`、`get_trackzs_etf_info`

用例断言这些接口**没有**出现在 `tools/list` 里（防止交易类接口被误暴露）。

> `send_warn` / `send_file` / `send_bt_data` / `get_user_sector` / `get_kzz_info`
> 已在 2026-12-09 接入，不再属于未实现清单（`get_kzz_info` 由 `get_cb_info` 承接）。

## 跳过的实调（6 个）

| 接口 | 原因 |
|------|------|
| `refresh_cache` | **TQ DLL 的 `ReFreshCacheAll` 会让调用进程访问违例退出**（实测 `exitcode=3221225477`，独立进程复现），或把调用挂死。本轮已把它隔离到一次性子进程执行（`py_tdx_mcp/refresh.py`）：DLL 崩了只崩子进程，worker 存活，调用方拿到文档形状的 `{ErrorId, Error, run_id}`。但刷新动作本身仍无法成功，因此"出参字段"检查仍跳过，改由 `test_refresh_cache_isolated` 专门验证隔离效果与信封形状 |
| `create_sector`/`rename_sector`/`clear_sector`/`delete_sector`/`send_user_block` | 有副作用（改客户端自建板块），由 `test_sector_lifecycle` 统一覆盖：建板块 → 写入 → 查成份股 → 改名 → 清空 → 删除，结束删除自建板块不留残留 |
| `del_user_block` | 有副作用（改客户端自选板块），由 `test_sector_lifecycle` 一并覆盖 |
| `set_mainwnd_gp`/`send_file`/`send_warn`/`send_bt_data` | 有副作用（切主窗口 / 登记文件 / 建预警 / 写回测数据），自动用例只覆盖**入参校验**（`test_client_interaction_param_validation`：非法入参统一 `ErrorId="-5"`，不落到客户端），不做实调 |

## 错误可见性与协议健壮性回归（2026-12-09 新增）

深审之后新增四组**行为**用例（不依赖文档，只看行为契约）：

| 用例文件 | 条数 | 覆盖 |
|----------|------|------|
| `tests/test_error_visibility.py` | 7 | 失败不再被伪装成"成功 + 空数据"：专业数据族与 `price_df` 全部失败回 `ErrorId:"-7"`、部分失败附 `Errors`；`get_market_updown_count` 不再把池故障/DLL 报错折算成 0；`get_sector_list` 不再把 DLL 报错伪装成空板块列表 |
| `tests/test_protocol_robustness.py` | 23 | JSON-RPC 层：非法 JSON → `-32700`、body 非对象 → `-32600`、`params`/`arguments` 非对象 → `-32602`、`notifications/initialized` → 202；必填参数缺失 → `ErrorId:"-5"`；整数入参不再被静默改成另一个语义（`count="10"` → 10，转不了 → `-5`）；列表入参传字符串不再被拆成字符 |
| `tests/test_security_config.py` | 28 | `send_file` 目录白名单（越界 / `..` 穿越被挡）；`TDX_PORT` / worker 数量的非法值给可读报错而不是裸栈；监听地址判定；**默认监听 `127.0.0.1`**（默认无鉴权，不能默认对外开放），`--host` 可显式覆盖（含覆盖 `TDX_HOST`） |
| `tests/test_pool_dispatch.py` + `tests/test_monitor_start.py` | 6 | 池的任务投递：投递失败不再泄漏 pending/计数，投递到死 worker 会换一个重投；客户端启动判据不再用 10 秒陈旧缓存（否则会重复启动第二个客户端实例） |
| `tests/test_queue_bridge.py` | 5 | 常驻读线程 + `asyncio.Queue` 桥接：结果能在**默认线程池被占满**时依然立刻送达（旧实现要等 2s 才送达，实测），池停止后不留悬挂读线程 |
| `tests/test_batch_errorid19.py` | 6 | 批量分页对齐官方 `ErrorId=19`（"数据过大，无法完全返回"）：遇 19 停止翻页并保留 ErrorId，部分数据仍按成功形状返回，不被报成"成功" |
| `tests/test_errorid20.py` | 19 | 上游 `ErrorId=20`（TQ 会话失效）语义对齐官方 `tqcenter.py`：三处解析点（首段/续段/分页合并）命中即拦截、初始化不走拦截器、批量路径同样命中；worker 侧回**保留 ErrorId=20** 的错误信封 + 关连接 + 以 `TQ_FATAL_EXIT_CODE` 退出，池据此给在途任务更准确的提示 |

```bash
python -m pytest tests -q        # 286 passed, 11 skipped
```

> 基线是 `191 passed, 11 skipped`；本轮新增 95 条（7 + 23 + 28 + 6 + 5 + 6 + 1 + 19）。

## 复现

```bash
# 起服务（生产实例请用 scripts\start_tdx_mcp.cmd，不要在测试里重启 TdxW.exe）
python -m py_tdx_mcp.main --port 3100

# 跑一致性核对
python -m pytest tests/test_mcp_api_docs.py -v -s

# 只看汇总表
python -m pytest tests/test_mcp_api_docs.py -q -s
```
