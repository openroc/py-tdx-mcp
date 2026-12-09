# MCP API 文档索引

本目录收录自 `H:\code\node-tdx-mcp\docs\mcp-api`（`tqcenter` Python API 原始文档，47 篇），
另外按官网《通达信量化平台文档》补写了本项目新接入的接口文档，现共 **65 篇**，
作为本项目 `py-tdx-mcp` 实现 MCP 接口时的**上游参考**。

> 重要：这些文档描述的是 **tqcenter 底层 Python API**（snake_case 参数、直接返回值），
> **不是** MCP 工具的入参/出参契约。MCP 层的参数命名与返回信封见
> [`COMPARISON.md`](./COMPARISON.md)。

## 文档清单与实现状态

状态列含义：

- ✅ 已实现：本地 `py-tdx-mcp/tools.py` 有同名 MCP 工具，且**入参（参数名/必填性）与出参
  （返回值字段）与本文档一致**（DLL 多返回的文档未列字段不算偏差）。逐接口核对结果见
  [`API_TEST_REPORT.md`](./API_TEST_REPORT.md)
- ❌ 未实现：本地无该工具（多为交易/委托类，本项目只做行情数据）
- ⚠️ 存在偏差：工具存在，但仍有与文档不一致之处（见下表）

仍标 ⚠ 的接口及原因：

| 接口 | 原因 |
|------|------|
| `get_market_data` | 字段方向与文档相反：文档 `{字段: {代码: [值]}}`，本地 `{代码: {字段: [值]}}`（COMPARISON §3.6） |
| `get_more_info` / `get_relation` | 比文档多一层 `Value`（COMPARISON §4.1） |
| `get_scjy_value` / `get_scjy_value_by_date` | 比文档多一层 `Value`（COMPARISON §4.1） |
| `get_gpjy_value_by_date` / `get_bkjy_value_by_date` | 底层 DLL 忽略 `year`/`mmdd`，按期筛选无效（COMPARISON §3.5） |
| `refresh_cache` | TQ DLL 的 `ReFreshCacheAll` 会弄崩调用进程；已隔离到一次性子进程（worker 不再被打死），但刷新动作仍失败（COMPARISON §6） |

> 带副作用（会改变客户端状态）的接口：`set_mainwnd_gp`、`send_file`、`send_warn`、
> `send_bt_data`、板块族。自动用例只覆盖它们的入参校验，不做实调。

| 文档 | 接口 | 状态 |
|------|------|------|
| [cancel_order_stock.md](./cancel_order_stock.md) | 撤单 | ❌ |
| [clear_sector.md](./clear_sector.md) | 清空自定义板块 | ✅ |
| [create_sector.md](./create_sector.md) | 创建自定义板块 | ✅ |
| [del_user_block.md](./del_user_block.md) | 删除自定义板块成份股 | ✅ |
| [delete_sector.md](./delete_sector.md) | 删除自定义板块 | ✅ |
| [download_file.md](./download_file.md) | 下载指定品种文件 | ❌ |
| [exe_to_tdx.md](./exe_to_tdx.md) | 客户端内部功能跳转 | ❌ |
| [formula_exp.md](./formula_exp.md) | 专家系统公式 | ✅ |
| [formula_get_all.md](./formula_get_all.md) | 公式清单 | ✅ |
| [formula_xg.md](./formula_xg.md) | 条件选股公式 | ✅ |
| [formula_zb.md](./formula_zb.md) | 技术指标公式 | ✅ |
| [get_bkjy_value.md](./get_bkjy_value.md) | 板块交易数据（按时间段） | ✅ |
| [get_bkjy_value_by_date.md](./get_bkjy_value_by_date.md) | 板块交易数据（按日期） | ⚠️ |
| [get_divid_factors.md](./get_divid_factors.md) | 分红配送 | ✅ |
| [get_exday_data.md](./get_exday_data.md) | 日线资金统计 | ✅ |
| [get_exday_data_by_date.md](./get_exday_data_by_date.md) | 日线资金统计（按区间） | ✅ |
| [get_financial_data.md](./get_financial_data.md) | 专业财务数据 | ✅ |
| [get_financial_data_by_date.md](./get_financial_data_by_date.md) | 专业财务数据（按日期） | ✅ |
| [get_gb_info.md](./get_gb_info.md) | 股本数据 | ✅ |
| [get_gb_info_by_date.md](./get_gb_info_by_date.md) | 股本数据（按区间） | ✅ |
| [get_gp_one_data.md](./get_gp_one_data.md) | 一致预期数据 | ✅ |
| [get_gpjy_value.md](./get_gpjy_value.md) | 股票交易数据（按时间段） | ✅ |
| [get_gpjy_value_by_date.md](./get_gpjy_value_by_date.md) | 股票交易数据（按日期） | ⚠️ |
| [get_ipo_info.md](./get_ipo_info.md) | 新股/新债申购 | ✅ |
| [get_kzz_info.md](./get_kzz_info.md) | 可转债信息 | ✅（MCP 工具名 `get_cb_info`） |
| [get_kzz_info_batch.md](./get_kzz_info_batch.md) | 可转债信息（批量） | ✅ |
| [get_mainwnd_info.md](./get_mainwnd_info.md) | 客户端主窗口信息 | ✅ |
| [get_market_data.md](./get_market_data.md) | K 线历史行情 | ⚠️ |
| [get_market_snapshot.md](./get_market_snapshot.md) | 实时行情快照 | ✅ |
| [get_market_snapshot_batch.md](./get_market_snapshot_batch.md) | 行情快照（批量） | ✅ |
| [get_more_info.md](./get_more_info.md) | 股票扩展信息 | ⚠️ |
| [get_more_info_batch.md](./get_more_info_batch.md) | 股票扩展信息（批量） | ✅ |
| [get_pricevol.md](./get_pricevol.md) | 批量价格与成交量 | ✅ |
| [get_relation.md](./get_relation.md) | 所属板块 | ⚠️ |
| [get_scjy_value.md](./get_scjy_value.md) | 市场交易数据（按时间段） | ⚠️ |
| [get_scjy_value_by_date.md](./get_scjy_value_by_date.md) | 市场交易数据（按日期） | ⚠️ |
| [get_sector_list.md](./get_sector_list.md) | 板块代码列表 | ✅ |
| [get_sector_list_ds.md](./get_sector_list_ds.md) | 扩展市场板块列表 | ✅ |
| [get_stock_info.md](./get_stock_info.md) | 证券基本信息 | ✅ |
| [get_stock_info_batch.md](./get_stock_info_batch.md) | 证券基本信息（批量） | ✅ |
| [get_stock_list.md](./get_stock_list.md) | 证券代码列表 | ✅ |
| [get_stock_list_in_sector.md](./get_stock_list_in_sector.md) | 板块成份股 | ✅ |
| [get_stock_mark.md](./get_stock_mark.md) | 股票标记 | ✅ |
| [get_subscribe_hq_stock_list.md](./get_subscribe_hq_stock_list.md) | 订阅行情列表 | ❌ |
| [get_trackzs_etf_info.md](./get_trackzs_etf_info.md) | 跟踪指数 ETF | ❌ |
| [get_trading_dates.md](./get_trading_dates.md) | 交易日列表 | ✅ |
| [get_user_sector.md](./get_user_sector.md) | 自定义板块列表 | ✅ |
| [get_zdt_data.md](./get_zdt_data.md) | 涨跌停数据 | ✅ |
| [order_stock.md](./order_stock.md) | 下单 | ❌ |
| [print_to_tdx.md](./print_to_tdx.md) | 客户端打印 | ❌ |
| [query_stock_asset.md](./query_stock_asset.md) | 资金查询 | ❌ |
| [query_stock_orders.md](./query_stock_orders.md) | 委托查询 | ❌ |
| [query_stock_positions.md](./query_stock_positions.md) | 持仓查询 | ❌ |
| [refresh_cache.md](./refresh_cache.md) | 刷新行情缓存 | ⚠️ |
| [refresh_kline.md](./refresh_kline.md) | 刷新 K 线缓存 | ✅ |
| [rename_sector.md](./rename_sector.md) | 重命名自定义板块 | ✅ |
| [send_bt_data.md](./send_bt_data.md) | 发送回测数据 | ✅ |
| [send_file.md](./send_file.md) | 发送文件到客户端 | ✅ |
| [send_message.md](./send_message.md) | 客户端消息 | ✅ |
| [send_user_block.md](./send_user_block.md) | 自选股写入板块 | ✅ |
| [send_warn.md](./send_warn.md) | 客户端预警 | ✅ |
| [set_mainwnd_gp.md](./set_mainwnd_gp.md) | 设置主窗口股票 | ✅ |
| [stock_account.md](./stock_account.md) | 资金账户 | ❌ |
| [subscribe_hq.md](./subscribe_hq.md) | 订阅实时行情 | ❌ |
| [unsubscribe_hq.md](./unsubscribe_hq.md) | 取消订阅 | ❌ |

## 本地实现中"有文档缺失"的工具

以下 MCP 工具在本地已实现，但上游 `mcp-api` 目录没有对应文档，需以
`node-tdx-mcp/src/mcp/mcp-tools.ts` 的 schema 为准：

| 工具 | 说明 | 参考 |
|------|------|------|
| `get_market_updown_count` | 市场整体涨跌家数 | node `mcp-tools.ts` |
| `price_df` | K 线 DataFrame 形式 | node `mcp-tools.ts` |
| `get_trading_calendar` | 交易日历 | node `mcp-tools.ts` |
| `get_cb_info` | 可转债基础信息 | node `mcp-tools.ts`（对应官网 `get_kzz_info`） |
| `download_financial_data` | 数据包下载（**本地未实现**） | node `mcp-tools.ts` |

> 详细的输入/输出差异、以及本轮 P0/P1 修复记录见 [`COMPARISON.md`](./COMPARISON.md)。
> 每个接口与本文档的**实测一致性结果**（入参/出参逐项核对）见
> [`API_TEST_REPORT.md`](./API_TEST_REPORT.md)，用例在 `tests/test_mcp_api_docs.py`。

## 相关文档

- 差异对比：[`COMPARISON.md`](./COMPARISON.md)
- Node 参考实现：`H:\code\node-tdx-mcp\src\mcp\mcp-tools.ts`（工具 schema）、`src\mcp\handle-tool-call.ts`（参数映射）、`src\mcp\utils\unified-response.ts`（返回信封）
- 本地实现：`py_tdx_mcp/tools.py`（schema）、`py_tdx_mcp/main.py`（`route_tool_call`）、`py_tdx_mcp/tq/wrapper.py`（DLL 封装）
