# py-tdx-mcp 设计文档

**日期:** 2026-06-15
**项目:** Python 实现 TDX MCP Server
**参考:** node-tdx-mcp

## 1. 概述

纯 Python 实现的通达信 TQ 数据接口 MCP Server，无 UI，通过命令行启动。支持 Stdio 和 HTTP 两种传输模式，使用动态进程池实现并发。

## 2. 架构

```
┌─────────────────────────────────────────────────────────┐
│                      Main Process                        │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────┐  │
│  │ PoolManager │  │ HealthCheck │  │ MCP Transport   │  │
│  │             │  │   Loop      │  │ (Stdio/HTTP)    │  │
│  └──────┬──────┘  └──────┬──────┘  └────────┬────────┘  │
│         │                │                  │            │
│         └────────────────┼──────────────────┘            │
│                          │                               │
│         ┌────────────────┼──────────────────┐            │
│         ▼                ▼                  ▼            │
│  ┌──────────┐      ┌──────────┐      ┌──────────┐       │
│  │ TQ Proc 1│      │ TQ Proc 2│ ...  │ TQ Proc N│       │
│  │ (child)  │      │ (child)  │      │ (child)  │       │
│  └──────────┘      └──────────┘      └──────────┘       │
└─────────────────────────────────────────────────────────┘
```

### 组件职责

| 组件 | 职责 |
|------|------|
| PoolManager | 进程池生命周期管理、任务分发、动态扩缩容 |
| HealthCheckLoop | 定期检查子进程健康状态、触发熔断 |
| StdioTransport | 标准输入输出 MCP 协议处理 |
| HttpTransport | Streamable HTTP MCP 协议处理 |
| TQWorker | 子进程，运行 TQ DLL 连接 |

## 3. 进程池配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| min_workers | 2 | 最小进程数 |
| max_workers | 8 | 最大进程数 |
| idle_timeout | 300 | 空闲回收时间（秒） |
| max_tasks_per_worker | 1000 | 单进程最大任务数 |
| health_check_interval | 10 | 健康检查间隔（秒） |
| health_check_timeout | 30 | 健康检查超时（秒） |
| circuit_breaker_threshold | 3 | 熔断连续失败次数 |
| circuit_breaker_reset | 60 | 熔断恢复时间（秒） |

**扩缩容规则:**
- 请求排队 > 5 → 扩容（不超过 max_workers）
- 健康检查连续失败 ≥ circuit_breaker_threshold → 熔断
- worker idle > idle_timeout → 缩容（不低于 min_workers）

## 4. MCP 协议

**使用库:** `mcp-server` (Model Context Protocol Python SDK)

### Stdio 模式

```bash
python -m py_tdx_mcp
# 读取 stdin JSON-RPC，输出 stdout JSON-RPC
```

### HTTP 模式

```bash
python -m py_tdx_mcp --http --port 5555
```

| 端点 | 方法 | 说明 |
|------|------|------|
| `/mcp` | POST | MCP JSON-RPC 请求 |
| `/mcp` | GET | SSE 连接（可选） |
| `/health` | GET | 健康状态 |

**认证:**
- `MCP_AUTH_TOKEN` 环境变量启用 Bearer Token 认证
- 本地请求（127.0.0.1）自动放行

## 5. 工具集

首批实现 10 个核心工具:

| 工具 | 参数 | 返回 |
|------|------|------|
| `get_market_data` | stockList, period, startTime, endTime, count, dividendType, fillData | K线数据 |
| `get_market_snapshot` | stockCode, fieldList | 实时行情 |
| `get_stock_list` | market, list_type | 股票列表 |
| `get_trading_calendar` | market, startTime, endTime | 交易日历 |
| `get_sector_list` | listType | 板块列表 |
| `get_stock_list_in_sector` | blockCode, blockType, listType | 板块成份股 |
| `get_stock_info` | stockCode, fieldList | 股票信息 |
| `get_financial_data` | stockList, fieldList, startTime, endTime, reportType | 财务数据 |
| `get_relation` | stockCode | 股票板块关联 |
| `get_more_info` | stockCode | 更多股票信息 |

**错误响应格式:**
```python
{"ErrorId": "0", "Error": ""}  # 成功
{"ErrorId": "-1", "Error": "TQ not ready"}  # 错误
{"ErrorId": "-2", "Error": "Timeout after 30000ms"}  # 超时
```

## 6. 日志

- **级别:** ERROR / WARN / INFO
- **输出:** stderr + 文件 `logs/tdx-YYYY-MM-DD.log`
- **内容:** 简洁模式，仅记录错误、警告和重要状态变更

## 7. 项目结构

```
py-tdx-mcp/
├── py_tdx_mcp/
│   ├── __init__.py
│   ├── main.py              # 入口
│   ├── pool.py              # 进程池管理
│   ├── worker.py             # TQ Worker 实现
│   ├── health.py            # 健康检查
│   ├── transport/
│   │   ├── __init__.py
│   │   ├── stdio.py          # Stdio 传输
│   │   └── http.py           # HTTP 传输
│   ├── tools/
│   │   ├── __init__.py
│   │   └── registry.py       # 工具注册
│   ├── tq/
│   │   ├── __init__.py
│   │   └── wrapper.py        # TQ DLL 封装
│   └── config.py             # 配置
├── tests/
├── docs/
└── pyproject.toml
```

## 8. 启动参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--http` | 启用 HTTP 模式 | False |
| `--port` | HTTP 端口 | 5555 |
| `--log-level` | 日志级别 | INFO |

**环境变量:**
- `MCP_AUTH_TOKEN` - 认证 Token
- `TDX_DLL_PATH` - TQ DLL 路径
- `TDX_MIN_WORKERS` - 最小进程数
- `TDX_MAX_WORKERS` - 最大进程数