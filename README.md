# py-tdx-mcp

Python 实现的 **通达信（TDX）MCP Server**：把 TQ 客户端 DLL 的行情/财务/板块能力
以 **MCP 工具**的形式暴露给 AI 客户端（Claude Code / Claude Desktop / 任何能对
`POST /mcp` 发 JSON-RPC 的客户端）。

> 传输形态说明：本服务在 `POST /mcp` 上直接讲 **JSON-RPC 2.0**
> （`initialize` / `tools/list` / `tools/call`），**不是**完整的 Streamable-HTTP 传输
> （没有 SSE 推送、没有 `Mcp-Session-Id` 会话协商），需要客户端按"裸 JSON-RPC over HTTP"
> 对接。

- **55 个 MCP 工具**：K 线、实时快照、交易日历、财务/经营/一致预期数据、板块成份股、
  批量接口（一次请求多只）、自选股与自建板块（会真的操作通达信客户端界面）。
- **多进程工作池**：TQ DLL 不是线程安全的，因此每个请求跑在独立的 worker 进程里；
  worker 池支持弹性伸缩（2→4→2）、死 worker 自愈、客户端崩溃后自动重建。
- **以文档为基准**：`docs/mcp-api/` 收录了上游 tqcenter 的 47 篇原始文档 + 本项目按官网
  补写的 18 篇，共 65 篇；本项目逐接口核对入参/出参并有回归用例锁定
  （见 [API_TEST_REPORT.md](docs/mcp-api/API_TEST_REPORT.md)）。

> 参考实现：`H:\code\node-tdx-mcp`（Node 版）。本项目是它的 Python 对应实现，
> 差异见 [COMPARISON.md](docs/mcp-api/COMPARISON.md)。

---

## 目录

- [环境要求](#环境要求)
- [当前对接的客户端版本](#当前对接的客户端版本)
- [快速开始](#快速开始)
- [MCP 接口](#mcp-接口)
- [工具清单](#工具清单)
- [配置](#配置)
- [架构](#架构)
- [健壮性设计](#健壮性设计)
- [测试](#测试)
- [打包与发布](#打包与发布)
- [已知限制](#已知限制)
- [排障](#排障)
- [目录结构](#目录结构)

---

## 环境要求

| 组件 | 要求 |
|------|------|
| 操作系统 | Windows（依赖通达信客户端的 DLL 与进程） |
| 通达信客户端 | 已安装并**处于登录状态**，进程名 `TdxW.exe` |
| TQ DLL | `<通达信目录>/PYPlugins/TPythClient.dll` |
| Python | ≥ 3.10（开发环境 3.11） |
| 依赖 | `cffi`、`aiohttp`（测试另需 `pytest` / `httpx` / `psutil`） |

> 通达信客户端必须先启动并登录。DLL 与客户端之间的握手在客户端刚启动时约需 90s，
> 服务会等待并退避重试，不会因为"客户端还没准备好"就报错。

### 当前对接的客户端版本

本项目当前在下面这版通达信客户端上开发与实测：

| 项 | 值 |
|----|----|
| 产品 | 模拟交易 |
| 模块 | 金融终端（量化模拟） |
| 版本 | `V7.73` |
| 客户端构建时间 | 2026/11/12 20:42 |
| 安装大小 | 162.74 MB |

配套的 TQ DLL 是 `<通达信目录>/PYPlugins/TPythClient.dll`，走**新版 JSON RPC 协议**
（`InitConnect(json)` / `GetTdxDataStr(run_id, json, timeout)` 等），
旧的按位置传参导出已全部失效，协议对照与 type 映射见
[COMPARISON.md](docs/mcp-api/COMPARISON.md) §8。

---

## 快速开始

### 1. 安装

```bash
pip install -e .          # 运行时
pip install -e ".[dev]"   # 含测试依赖
```

### 2. 配置路径

服务按 **config.ini → 环境变量 → 命令行** 的优先级解析路径（后者覆盖前者）。

`config.ini` 放在 `%USERPROFILE%\.config\TdxMcpServer\config.ini`（推荐）
或仓库根目录：

```ini
[tdx]
; 通达信安装目录（内含 PYPlugins\TPythClient.dll 与 TdxW.exe）
new_tdx_mock_folder = D:\new_tdx_mock
; 可选：客户端 GUI 自动登录
; tdxw_username = 你的通达信账号
; tdxw_password = 你的通达信密码
; tdxw_login_method = sendkeys
```

由 `new_tdx_mock_folder` 自动推导：
- `dll_path` = `<folder>/PYPlugins/TPythClient.dll`
- `tdxw_path` = `<folder>/TdxW.exe`

### 3. 启动

```bash
# 方式一：命令行（默认只监听 127.0.0.1）
python -m py_tdx_mcp.main --port 3100 3101 3102

# 需要让局域网内其它机器访问时：显式指定 --host 0.0.0.0（建议同时设置 MCP_AUTH_TOKEN）
python -m py_tdx_mcp.main --port 3100 --host 0.0.0.0

# 方式二：仓库脚本（Windows，日志写 %TEMP%\tdx_mcp_startup.log）
# 脚本默认用 S:\win-apps\Anaconda3\python.exe，可用环境变量 PYTHON 覆盖
scripts\start_tdx_mcp.cmd
```

启动后：

```bash
curl http://localhost:3100/health
# {"status":"ok","version":"1.1.0","workers":2,"alive_workers":2,"running":true}
```

`/health` 带版本号，**服务没起来时**用命令行查：

```bash
tdx-mcp --version          # → tdx-mcp 1.1.0（exit code 0，不碰 DLL、不建池）
tdx-mcp.exe --version      # 冻结版同样支持
```

### 4. 接到 MCP 客户端

MCP 客户端需要指向 `POST /mcp` 并发送 JSON-RPC 2.0。常见配置形如：

```json
{
  "mcpServers": {
    "tdx": {
      "url": "http://127.0.0.1:3100/mcp",
      "headers": { "Authorization": "Bearer <MCP_AUTH_TOKEN>" }
    }
  }
}
```

`MCP_AUTH_TOKEN` 未设置时不需要 `Authorization` 头（此时服务不做鉴权，请勿暴露到公网）。

> **安全提示**：默认只监听 `127.0.0.1` 且不带鉴权 —— 对外提供服务需要显式
> `--host 0.0.0.0`（或 `TDX_HOST=0.0.0.0`），此时任何能连到该端口的人都能调用**全部**工具，
> 包括 `send_file`（把本机文件登记到通达信客户端）。
> 生产环境请设置 `MCP_AUTH_TOKEN`，
> 并用 `TDX_SEND_FILE_ROOTS` 限定 `send_file` 可发送的目录。
> 服务启动时若检测到"无鉴权 + 非本机监听"，会打印一条警告。

---

## MCP 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/mcp` | JSON-RPC 2.0：`initialize` / `tools/list` / `tools/call` |
| `GET` | `/health` | 健康检查（版本号、worker 数、存活数、池状态） |
| `GET` | `/mcp` | SSE 未实现，返回 400（请用 POST） |

调用示例：

```bash
curl -s -X POST http://localhost:3100/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call",
       "params":{"name":"get_stock_info","arguments":{"stockCode":"688318.SH"}}}'
```

`tools/call` 的结果在 `result.content[0].text` 里，是一段 **JSON 字符串**（需要再 parse 一次）：

```json
{
  "jsonrpc": "2.0", "id": 1,
  "result": {
    "content": [{ "type": "text", "text": "{\"ErrorId\":\"0\",\"Data\":{...}}" }]
  }
}
```

出错时不会抛 JSON-RPC error，而是把 `{"ErrorId":"-1","Error":"..."}` 放进 `text` 里。

---

## 工具清单（55 个）

### 行情 / K 线

| 工具 | 说明 | 必填参数 |
|------|------|----------|
| `get_market_data` | K 线历史行情（支持日/周/月/年线、复权、字段筛选、`fillData` 补空缺） | `stockList`, `period` |
| `price_df` | K 线 DataFrame 形式（含日期索引） | `stockList`, `period` |
| `get_market_snapshot` | 实时行情快照 | `stockCode` |
| `get_market_snapshot_batch` | 批量行情快照（一次请求多只） | `stockList` |
| `get_market_updown_count` | 市场整体涨跌家数（沪/深/京） | — |
| `get_trading_calendar` | 交易日历 | `market` |
| `get_trading_dates` | 交易日列表（`count` 返回最近的 N 个） | `market` |
| `get_divid_factors` | 分红配送（Bonus/AllotPrice/ShareBonus/Allotment） | `stockCode` |
| `get_gb_info` | 股本数据（按日期列表） | `stockCode`, `dateList`, `count` |
| `get_gb_info_by_date` | 股本数据（按日期区间，省略日期则返回全部历史） | `stockCode` |
| `get_pricevol` | 批量前收盘价/现价/涨幅/总量 | `stockList` |
| `get_zdt_data` | 批量涨跌停数据（开板次数、封板时间、封单量） | `stockList` |
| `get_exday_data` | 日线资金统计（委托/撤单/成交/均价） | `stockCode` |
| `get_exday_data_by_date` | 日线资金统计（按日期区间） | `stockCode` |

### 证券 / 板块列表

| 工具 | 说明 | 必填参数 |
|------|------|----------|
| `get_stock_list` | 股票/板块/基金代码列表（`market` 如 `SH`/`SZ`/`10`） | `market` |
| `get_stock_list_in_sector` | 指定板块的成份股 | `blockCode`, `listType` |
| `get_sector_list` | A 股全部板块代码列表 | — |
| `get_sector_list_ds` | 扩展市场（港股等）板块列表（`listType=1` 带名称） | — |
| `get_stock_info` | 证券基本信息 | `stockCode` |
| `get_stock_info_batch` | 批量证券基本信息 | `stockList` |
| `get_more_info` | 股票扩展信息（82 个字段，可按 `fieldList` 筛选） | `stockCode` |
| `get_more_info_batch` | 批量股票扩展信息 | `stockList` |
| `get_relation` | 股票所属板块 | `stockCode` |
| `get_cb_info` | 可转债基础信息 | `stockCode` |
| `get_kzz_info_batch` | 批量可转债基础信息（转股价/评级/赎回回售条款） | `stockList` |
| `get_stock_mark` | 批量股票标记（标记标志位与文字） | `stockList` |
| `get_ipo_info` | 新股/新债申购 | `ipoType`, `ipoDate` |

### 财务 / 经营 / 一致预期

| 工具 | 说明 | 必填参数 |
|------|------|----------|
| `get_financial_data` | 专业财务数据（按时间段） | `stockList`, `fieldList`, `startTime` |
| `get_financial_data_by_date` | 专业财务数据（按日期） | `stockList`, `fieldList`, `year`, `mmdd` |
| `get_gpjy_value` | 股票经营数据（按时间段） | `stockList`, `fieldList` |
| `get_gpjy_value_by_date` | 股票经营数据（按日期） | `stockList`, `fieldList`, `year`, `mmdd` |
| `get_bkjy_value` | 板块经营数据（按时间段） | `stockList`, `fieldList` |
| `get_bkjy_value_by_date` | 板块经营数据（按日期） | `stockList`, `fieldList`, `year`, `mmdd` |
| `get_scjy_value` | 市场经营数据（按时间段） | `fieldList` |
| `get_scjy_value_by_date` | 市场经营数据（按日期） | `fieldList`, `year`, `mmdd` |
| `get_gp_one_data` | 一致预期数据 | `stockList`, `fieldList` |

### 客户端交互（会真的操作通达信界面）

| 工具 | 说明 | 必填参数 |
|------|------|----------|
| `send_user_block` | 写入自选股到指定板块 | `stocks`, `blockCode` |
| `del_user_block` | 从自选板块删除成份股 | `stocks`, `blockCode` |
| `get_user_sector` | 用户自选板块列表 | — |
| `create_sector` | 创建自定义板块 | `blockCode`, `blockName` |
| `rename_sector` | 重命名自定义板块 | `blockCode`, `blockName` |
| `clear_sector` | 清空自定义板块成份股 | `blockCode` |
| `delete_sector` | 删除自定义板块 | `blockCode` |
| `send_message` | 在客户端弹出一条消息 | `message` |
| `get_mainwnd_info` | 客户端主窗口当前显示的证券与视图信息 | — |
| `set_mainwnd_gp` | 把主窗口切换到指定证券 | `stockCode` |
| `send_warn` | 向客户端发送预警信号（客户端会弹提示） | `stockList`, `timeList` |
| `send_file` | 向客户端发送文件（登记到 TQ 策略数据浏览） | `filePath` |
| `send_bt_data` | 向客户端发送回测数据 | `stockCode`, `timeList` |
| `refresh_cache` | 刷新行情缓存（`market` 指定市场，`force` 强制刷新） | `market`, `force` |
| `refresh_kline` | 刷新 K 线缓存 | `stockList`, `period` |

### 通达信公式

| 工具 | 说明 | 必填参数 |
|------|------|----------|
| `formula_zb` | 调用技术指标公式（如 MACD） | `formulaName`, `stockCode` |
| `formula_xg` | 调用条件选股公式（如 UPN） | `formulaName`, `stockCode` |
| `formula_exp` | 调用专家系统公式（如 CCI） | `formulaName`, `stockCode` |
| `formula_get_all` | 公式清单（客户端已安装的公式） | — |

> 公式族把"设置公式数据"和"计算公式"合并成一次调用：公式数据设置状态保存在
> 客户端**连接**里，多 worker 的连接池无法跨调用保持，所以必须一次调用内完成两步。
> 公式必须已在客户端里安装（`formula_get_all` 可查清单）。

> 板块族与刷新族统一返回 `{ErrorId, Error, run_id}`（与上游文档一致）。
>
> 批量族（`get_market_snapshot_batch`、`get_stock_info_batch`、`get_more_info_batch`、
> `get_kzz_info_batch`、`get_stock_mark`、`get_pricevol`、`get_zdt_data`）统一返回
> `{ErrorId, Data: {代码: 记录}}`，客户端的"股票池业务分页"已在服务端合并成一次结果。
>
> `list_type` / `listType` 两种写法都接受（`get_stock_list`、`get_sector_list`、
> `get_stock_list_in_sector`、`get_sector_list_ds`），按上游文档传参不会被静默忽略。

---

## 配置

### 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `TDX_DLL_PATH` | — | TQ DLL 路径（`TPythClient.dll`） |
| `TDX_TDXW_PATH` | — | 通达信客户端路径（`TdxW.exe`），优先级高于 `TDX_DLL_PATH` 推导值 |
| `TDX_HOST` | `127.0.0.1` | 监听地址（默认只对本机可见；对外提供服务改 `0.0.0.0`） |
| `TDX_PORT` | `3100` | 监听端口（逗号分隔可多个） |
| `TDX_MIN_WORKERS` | `2` | 工作池最小 worker 数 |
| `TDX_MAX_WORKERS` | `4` | 工作池最大 worker 数（实测 4 个即见顶） |
| `MCP_AUTH_TOKEN` | — | 开启后要求 `Authorization: Bearer <token>` |
| `TDX_SEND_FILE_ROOTS` | — | `send_file` 允许发送的目录白名单（`;` 分隔多个）；**不设置 = 不限制**（保持默认行为） |
| `TDX_TDXW_USERNAME` / `TDX_TDXW_PASSWORD` | — | 客户端 GUI 自动登录凭据 |
| `TDX_LOGIN_METHOD` | `sendkeys` | 登录方式 |

### 命令行参数

```
--port 3100 3101 3102   监听端口（可多个）
--host 127.0.0.1        监听地址（默认只监听本机；对外提供服务用 0.0.0.0，覆盖 TDX_HOST）
--dll-path <path>       TQ DLL 路径（覆盖环境变量与 config.ini）
--version               打印版本号后退出（服务未启动也能查）
--log-level DEBUG|INFO|WARN|ERROR
```

### 日志

- 文件：`<cwd>/logs/tdx-<date>.log`（多进程统一由主进程写入，worker 记录带 `[W-<pid>]` 前缀）
- stderr 同时输出；`scripts\start_tdx_mcp.cmd` 会把 stdout/stderr 重定向到 `%TEMP%\tdx_mcp_startup.log`

---

## 架构

```
HTTP POST /mcp
      │
      ▼
  main.py  route_tool_call()        # 参数校验 / 返回整形（Msg→Error、字段拆分…）
      │  pool.submit(method, args)
      ▼
  pool.py  PoolManager               # 每 worker 私有队列；选最闲的存活 worker
      │  put Task
      ▼
  worker.py (子进程 × N)             # TQ DLL 非线程安全 → 进程隔离
      │
      ▼
  tq/wrapper.py  TqWrapper           # cffi 绑定 TPythClient.dll
      │
      ▼
  通达信客户端 TdxW.exe
```

| 模块 | 职责 |
|------|------|
| `main.py` | aiohttp 服务、MCP 路由、返回归一化、健康检查循环、客户端重启升级 |
| `pool.py` | worker 池：任务分发、结果回收、探针、自愈、弹性伸缩 |
| `worker.py` | worker 子进程：初始化 + 预热 + 任务执行 + 日志转发 |
| `tq/wrapper.py` | DLL 封装（cffi 声明、连接文件、返回值整理） |
| `refresh.py` | `refresh_cache` 的隔离执行（一次性子进程） |
| `monitor.py` | 监控 `TdxW.exe`，必要时重启客户端 |
| `login_helper.py` | 客户端 GUI 自动登录 |
| `config.py` | config.ini / 环境变量 / 命令行三级配置 |
| `tools.py` | 55 个 MCP 工具的 `inputSchema` |
| `log.py` | 日志初始化 |

---

## 健壮性设计

| 场景 | 行为 |
|------|------|
| 入参不合法 | 按上游文档校验（`market`/`dividendType`/股票代码格式/`count`/`dateList`），返回 `ErrorId:"-5"` + 可读的说明，不静默取默认值 |
| worker 初始化失败 | worker 退出，池自动补充；连续 3 次失败后停止自愈，转交健康检查重建池 |
| worker 运行中崩溃 | 池立刻补位；在途任务返回"Worker-N 已退出，任务中断"，不挂死 |
| TQ 连接失效 | 健康检查每 30s 探针，**连续 2 次**失败才重建池（单次抖动不打断业务） |
| 上游返回 `ErrorId=20`（会话失效） | 对齐官方 `tqcenter.py`：本次调用回**保留 `ErrorId=20`** 的错误信封，该 worker 关连接并退出，池补一个新 worker（新的 `run_id`）；不整体自杀，不打断其它 worker 的在途请求 |
| 重建池后 TQ 仍不可用 | 升级为**重启通达信客户端**，节流：≥10 分钟一次、≤3 次/小时 |
| 客户端进程存活但服务已死 | 健康检查在池停摆时仍会重建池（不跳过） |
| 通达信客户端刚启动 | 等待就绪 + 5s→20s 退避重试建池；建池完成前外部请求等待而非快速失败 |
| 扩容 | 只看**持续积压**（连续 2 次满负荷 10s），积压达 worker 数 2 倍立即扩容；初始化失败后 60s 内不扩容 |
| 缩容 | 空闲 30s 自动缩回最小 worker 数 |
| `refresh_cache` 弄崩 DLL | 隔离到一次性子进程执行：DLL 崩了只崩子进程，worker 存活 |
| 结果/日志/初始化上报的收取 | **常驻读线程**（专用线程阻塞在 `mp.Queue.get`）+ `asyncio.Queue` 桥接：不再用 `run_in_executor` 做阻塞 get，不会占住默认线程池的线程（`process.join()`、PowerShell 调用不再排在读调用后面） |
| Windows 证书库损坏 | 包内 `py_tdx_mcp/__init__.py` 打补丁，避免 `import aiohttp` 直接失败 |

**压测实测**

- 2026-12-06（改造前，阶梯并发 1/4/8/16/32/64 每级 200 请求 + 32 并发持续 90s）：
  5304 次请求 **0 失败**，55.7 rps，p50 536ms / p99 709ms / max 1.03s，无崩溃、日志零 ERROR/WARNING。
- 2026-12-09（常驻读线程改造后，阶梯并发 1/4/8/16/32 每级 200 请求）：
  1000 次请求 **0 失败**，40 → 96 rps（并发越高吞吐越高），p50 20.5ms@1 / 36.8ms@4。
- 2026-12-09（持续压测，32 并发 × 45s）：**9966 次请求 0 失败**，209 rps，p50 131ms / p99 388ms；
  池按积压弹性扩容 2→3→4 worker，空闲 30s 后自动缩回 2 ✓。

---

## 测试

```bash
# 全量单元 + 一致性用例
python -m pytest tests -q
# 286 passed, 11 skipped

# 只看逐接口一致性汇总表（需要服务在 3100 端口可用）
python -m pytest tests/test_mcp_api_docs.py -q -s

# 压测（手动脚本，不参与 pytest 收集）
python tests/stress_mcp.py --port 3100 --requests 200 --phases 1,4,8,16,32,64
python tests/stress_mcp.py --port 3100 --phases 0 --sustain 90 --sustain-conc 32

# Node 版验收套件（跑在本服务上，32 项）
python H:\code\node-tdx-mcp\src\bin\mcp-test-all.py --host localhost --port 3100
```

`tests/test_mcp_api_docs.py` 是**文档一致性回归锁**：以 `docs/mcp-api/*.md` 为事实基准，
逐接口核对入参（参数名 + 必填性）与出参（返回值字段），出现偏差即失败。

> 压测/测试请用 `httpx` 而不是 `aiohttp`（本机系统证书库损坏会让 `import aiohttp` 失败；
> 服务端已由包内补丁兜住）。

---

## 打包与发布

### 本地打包

```bash
# 1) Python 包（sdist + wheel）
python -m pip install build twine
python -m build            # 产出 dist/*.whl 与 dist/*.tar.gz
twine check dist/*
pip install dist/py_tdx_mcp-1.1.0-py3-none-any.whl
tdx-mcp --help             # 控制台入口

# 2) 单文件 exe（给没装 Python 的同事用）
python -m pip install pyinstaller
pyinstaller --clean --noconfirm pyinstaller.spec
# 产出 dist/tdx-mcp.exe（约 9 MB，含 Python 运行时）
dist\tdx-mcp.exe --port 3100
```

> 通达信客户端与 TQ DLL **不打包进产物**：服务在运行时从本机通达信安装目录加载
> （路径见[配置](#配置)）。
>
> exe 的入口是 `scripts/pyinstaller_entry.py`：冻结后 `multiprocessing` 的 spawn
> 子进程（worker 池）会重跑入口脚本，所以那里必须先调 `multiprocessing.freeze_support()`。

### CI（GitHub Actions）

工作流：`.github/workflows/ci.yml`，四个 job：

| job | 触发 | 内容 |
|---|---|---|
| `test` | push / PR | Windows + Python 3.10/3.11/3.12 跑 `pytest tests`（CI 上没有通达信客户端，需要实调服务的一致性用例会自行跳过，只看 schema/文档的部分照常运行） |
| `build` | push / PR | `python -m build` → `twine check` → 装一遍 wheel 验证 `tdx-mcp` 入口 → 上传 `dist/` 为 workflow artifact |
| `exe` | push / PR | `pyinstaller pyinstaller.spec` → `tdx-mcp.exe --help` 冒烟 → 上传 `tdx-mcp-win-x64` artifact |
| `publish` | 推 `v*` tag | 把 artifact 发布到 PyPI（见下） |

**发布到 PyPI 的两种方式**（工作流自动二选一）：

| 方式 | 条件 | 步骤 |
|---|---|---|
| **API token** | 仓库里配了 secret `PYPI_API_TOKEN` | PyPI → Account → API tokens → 建一个带 `pypi` scope 的 token（**首次发版用这个**：Trusted Publishing 要求 PyPI 上已存在该项目才能配置授权）→ 存进仓库 Settings → Secrets → Actions → `PYPI_API_TOKEN` |
| **Trusted Publishing** | 没有该 secret | PyPI 项目页 → Publishing → add a trusted publisher：owner `openroc`、repo `py-tdx-mcp`、workflow `ci.yml`、environment `pypi`（零长期凭据） |

发布前记得先改 `pyproject.toml` 里的 `version`（PyPI 不允许重复版本号）；发 tag 前
先确认 `py_tdx_mcp/__init__.py` 的 `__version__` 与之一致（MCP `serverInfo` 用的是它）。

---

## 已知限制

- **多个服务实例共享同一个 TdxW 客户端时，一个实例的"重启客户端"会打断另一个**：
  客户端被重启后，旧 `run_id` 全部失效（实测报 `run_id：166不存在` / `sever no return`），
  受影响实例要等自己的健康检查重建工作池才能恢复（约 1 个检查周期 + 重建时间）。
  客户端重启有节流（≥10 分钟一次、≤3 次/小时），但跨实例不共享节流状态。
  **建议**：同一台机器上只跑一个服务实例；确实要跑多个时，关掉其中一个的监控
  （不配置 `TDX_TDXW_PATH`）或接受偶发的重建窗口。
- **上游 13 个接口未实现**，分三类（有用例断言它们不出现在 `tools/list` 里）：
  - 交易/委托类 6 个（`order_stock`、`cancel_order_stock`、`query_stock_orders`、
    `query_stock_positions`、`query_stock_asset`、`stock_account`）——本项目定位为
    **只读行情服务**，且**刻意不暴露**，避免误下真单；
  - 客户端内部功能 3 个（`download_file`、`exe_to_tdx`、`print_to_tdx`）——可接但暂未接；
  - 行情订阅/选股 4 个（`subscribe_hq`、`unsubscribe_hq`、
    `get_subscribe_hq_stock_list`、`get_trackzs_etf_info`）——属官网云端能力，
    本地客户端没有对应 DLL 导出。
- **有副作用的工具会真的改客户端状态**：`set_mainwnd_gp`（切换主窗口显示的证券）、
  `send_warn`（在客户端建立预警并弹提示）、`send_file`（把文件登记到 TQ 策略数据浏览）、
  `send_bt_data`（写入客户端回测数据区）。回归用例只覆盖它们的**入参校验**，
  不做实调，避免测试时反复打扰正在使用客户端的人。
- **云端（TdxAiData）专有接口本地拿不到**：`get_minute_data`、`get_tick_data`、
  `get_call_auction` 等属于官网云端服务的能力，本地客户端没有对应 DLL 导出。
- **官网枚举比客户端多**（详见 [COMPARISON.md](docs/mcp-api/COMPARISON.md) §9.2）：
  官网《常量枚举》列了 5 种复权类型（`none/front/back/front_ratio/back_ratio`）和
  6 个云端周期（`5s/10s/15s/20s/fst/auc`，标注"云端公式计算有效"），**本地客户端只支持**
  `none/front/back` 与 `1m/5m/10m/15m/30m/1h/1d/1w/1mon/1q/1y/45d`；传其它值本地直接
  返回 `ErrorId:"-5"`，不会带着含义不明的默认行为去调客户端。
- **`refresh_cache` 已在子进程里隔离**：刷新动作在新版 DLL 下可以成功（返回
  `Refresh Cache Success.`）；仍放在一次性子进程里执行，客户端异常也不会打伤 worker。
  `market`（AG/HK/US…）与 `force`（无视 10 分钟冷却期）已按官方签名真正透传。
- **分钟线（`1m`/`5m`/`15m`/`30m`/`1h`）取不到数据**：客户端**没有 L2 权限**时，
  新版 TQ DLL 明确返回 `ErrorId=5`「客户端没有L2权限，无法获取小于日线的数据，
  请获取L2权限后重启客户端再尝试」。日线及以上周期正常。旧版 DLL 在这种情况下
  会直接让 worker 进程崩溃（0xC0000005），新版改为明确报错。
  - **另一条路**：绕开客户端，直连 **TDX 服务器的 TCP 协议**（classic protocol）
    同样能拿到 1/5/15/30/60 分钟线，**不受 L2 权限限制**（`easy-tdx-rust` 实测可用，
    单次 800 根、可翻页回溯）。本项目目前只走 TQ DLL，尚未接这条 fallback，
    详见 [COMPARISON.md](docs/mcp-api/COMPARISON.md) §9.6。
- **`get_gpjy_value_by_date` / `get_bkjy_value_by_date` 的按期筛选已按官方 type 修正**
  （改用 type 4/6，不再复用 3/5），实测能返回指定报告期的数据。
- **与上游文档的少量结构差异**：`get_market_data` 的字段方向相反；
  `get_more_info` / `get_relation` / `get_scjy_value(_by_date)` 比文档多一层 `Value`。
  详见 [COMPARISON.md](docs/mcp-api/COMPARISON.md) §3.5 / §3.6 / §4.1。
- **与 Node 版（node-tdx-mcp）的返回形状分歧**：本项目以 `docs/mcp-api/` 文档为基准，
  Node 版以实现为基准（`Msg` vs `Error`、`Code` vs `code` 等），差异见
  [COMPARISON.md](docs/mcp-api/COMPARISON.md) §7。
- **依赖新版 TPythClient.dll 的 JSON RPC 协议**：2026/12/9 起通达信新客户端把
  连接/数据接口改成了 JSON RPC，旧的按位置传参导出（`GetHISDATsInStr` 等）全部失效，
  本项目已全量迁移；协议对照与 type 映射见
  [COMPARISON.md](docs/mcp-api/COMPARISON.md) §8。

---

## 排障

| 现象 | 原因 / 处理 |
|------|------------|
| `Worker DLL load failed: [WinError 87]` | `dll_path` 为空或不是 `.exe` 文件；必须指向 `TPythClient.dll` |
| `Worker warmup failed after 5 attempts` | TQ 没连上：确认客户端已启动并登录、`TDX_DLL_PATH` 正确 |
| 工具调用全部超时 | worker 初始化失败；看 `logs/tdx-<date>.log` 里 `[W-<pid>]` 的记录 |
| `import aiohttp` 报 `[ASN1: NOT_ENOUGH_DATA]` | 系统证书库损坏；服务端已由 `py_tdx_mcp/__init__.py` 兜底，**测试脚本请改用 httpx** |
| `get_market_updown_count` 全是 0 | TQ 的 `GetREPORTInStr` 直接返回快照 dict，不要从 `Value`/`Data` 里取 |
| 分钟线（`1m`/`5m`…）返回 `ErrorId=5` | **客户端没有 L2 权限**，无法获取小于日线的数据；给客户端开 L2 权限并重启客户端 |
| TdxW 目录堆积 `tms_remote_*.py` | 连接文件；worker 正常退出会清理，崩溃残留由池/刷新隔离逻辑兜底 |
| 客户端重启太频繁 | 客户端登录失败或 DLL 不兼容；看日志里的 `重启 TdxW.exe 客户端` 与节流提示 |

---

## 目录结构

```
py-tdx-mcp/
├── py_tdx_mcp/
│   ├── main.py          # aiohttp 服务 + MCP 路由 + 健康检查
│   ├── pool.py          # worker 池（分发/回收/伸缩/自愈）
│   ├── worker.py        # worker 子进程
│   ├── refresh.py       # refresh_cache 隔离执行
│   ├── tq/wrapper.py    # TQ DLL 封装
│   ├── monitor.py       # TdxW.exe 监控与重启
│   ├── login_helper.py  # 客户端 GUI 登录
│   ├── config.py        # 配置解析
│   ├── tools.py         # 55 个 MCP 工具 schema
│   └── log.py           # 日志
├── docs/mcp-api/        # 65 篇文档（上游 47 + 本项目补写 18）+ 一致性核对报告
│   ├── README.md        # 文档索引与实现状态
│   ├── COMPARISON.md    # 与上游文档 / Node 版的差异
│   └── API_TEST_REPORT.md
├── .github/workflows/ci.yml   # CI：测试 + 打包（sdist/wheel）+ 发版
├── scripts/start_tdx_mcp.cmd
├── scripts/pyinstaller_entry.py   # PyInstaller 冻结入口（含 freeze_support）
├── pyinstaller.spec               # 单文件 exe 打包配置
├── tests/
│   ├── mcp_api_specs.py     # 逐接口规格 + 已知偏差表
│   ├── test_mcp_api_docs.py # 文档一致性用例
│   ├── test_pool_scaling.py
│   └── stress_mcp.py        # 压测脚本
└── pyproject.toml
```

---

## 许可

内部项目，未附带开源许可。
