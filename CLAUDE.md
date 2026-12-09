# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Python TDX MCP Server — a Python implementation of the Node.js `node-tdx-mcp` project. Provides Chinese stock market data via the TQ (通达信) DLL, exposed as an MCP (Model Context Protocol) server using JSON-RPC 2.0 over HTTP.

Reference implementation: `H:\code\node-tdx-mcp`

## Commands

```bash
# Install in editable mode
pip install -e .

# Run server (requires TDX_DLL_PATH or --dll-path)
python -m py_tdx_mcp.main --dll-path "C:/path/to/TdxW.exe" --port 3100 3101

# Or via environment
export TDX_DLL_PATH="C:/path/to/TdxW.exe"
tdx-mcp --port 3100

# Run acceptance tests (against node-tdx-mcp test suite)
cd H:/code/node-tdx-mcp && python src/bin/mcp-test-all.py --host localhost --port 3100

# Windows 一键启动（仓库内脚本，日志写 %TEMP%\tdx_mcp_startup.log）
scripts\start_tdx_mcp.cmd

# 打包（sdist + wheel；产物在 dist/，已 gitignore）
python -m build && twine check dist/*
```

**Environment variables:**
- `TDX_DLL_PATH` — path to `TdxW.exe` (also sets `tdxw_path` automatically)
- `TDX_TDXW_PATH` — explicit path to `TdxW.exe` (overrides `TDX_DLL_PATH`)
- `TDX_PORT` — default port(s), comma-separated (default: 3100)
- `TDX_HOST` — bind host (default: 127.0.0.1；对外服务用 `--host 0.0.0.0` 或 `TDX_HOST=0.0.0.0`)
- `TDX_MIN_WORKERS` / `TDX_MAX_WORKERS` — worker pool size (default: 2/4)
- `MCP_AUTH_TOKEN` — optional Bearer token for API auth

**Config file (auto-discovered):**
- User config: `%USERPROFILE%\.config\TdxMcpServer\config.ini`
- Project fallback: `<repo>/config.ini`
- Reads `[tdx] new_tdx_mock_folder` to auto-derive `dll_path` (`new_tdx_mock_folder/PYPlugins/TPythClient.dll`) and `tdxw_path` (`new_tdx_mock_folder/TdxW.exe`)
- Env vars override ini; `--dll-path` overrides both

## Architecture

```
py_tdx_mcp/
├── main.py        # aiohttp HTTP server, MCP request routing, HealthCheckLoop
├── pool.py        # PoolManager — asyncio task queue over multiprocessing Queues
├── worker.py      # TqWorker (mp.Process) — spawns TqWrapper in subprocess
├── wrapper.py     # TqWrapper — cffi bindings to TdxW DLL
├── tools.py       # MCP tool definitions (get_tools())
├── config.py     # Config dataclass, reads from_env()
├── log.py        # setup_logging()
├── monitor.py     # TdxMonitor — watches tdxw.exe process
└── tq/
    └── wrapper.py # re-exports TqWrapper (package boundary)
```

**Request flow:**
```
HTTP POST /mcp → handle_mcp() → route_tool_call()
    → PoolManager.submit() → asyncio Future
    → main process puts Task onto the *selected* worker's own mp.Queue
    → that TqWorker (subprocess) picks up Task, calls TqWrapper method
    → TqWorker puts Result onto the shared result_queue
    → PoolManager._result_loop() drains result_queue, resolves Future
    → JSON-RPC response
```

**Key design decisions:**
- Multiprocessing (not threading) for true parallelism — the TQ DLL is not thread-safe
- **Per-worker task queues**: each worker owns a private `mp.Queue`. `submit()` picks the least loaded *alive*
  worker and puts the task straight into its queue, so task ownership is real (not a guess) and the stop sentinel
  can only reach its own target. `stop()`/`scale_down()` terminate a worker that does not exit within the join
  timeout — otherwise it would linger as a zombie process the pool no longer tracks.
- Worker warmup: each worker pre-calls `get_market_data` and `get_trading_calendar` up to 5 times on startup to ensure TQ data is loaded before serving requests
- Health check loop: every 30s calls `get_trading_calendar`; **two consecutive** failures are required before
  triggering a full `reinitialize()` (a single transient hiccup must not interrupt live requests)
- `reinitialize()` stops workers, drains queues, restarts — used after tdxw.exe restarts
- **Startup window**: the pool is only built once the client is ready, so `submit()` waits (bounded by the task
  timeout) instead of failing fast with "Pool not running". Once the pool has been built (`_bootstrap_done`),
  a rebuild again rejects external requests fast with "Pool reinitializing".
- **Errors are never masked**: `main._normalize_response()` keeps a non-"0" `ErrorId` as-is (like Node's
  `toUnified`), so "DLL 未连接" surfaces as an error instead of "success with empty data".
- Connection file: each worker creates a unique `tms_remote_<timestamp>_<pid>_<random>.py` file in the TdxW directory for IPC
- **新版 TPythClient.dll 走 JSON RPC**（2026-12-09 起）：`InitConnect(json)` 单参、
  `GetTdxDataStr(run_id, json, timeout)`、`SetMsgToMain(run_id, json, timeout)`、
  `GetProDataInStr(run_id, json, timeout)`。旧的按位置传参导出（`GetHISDATsInStr` 等）一律返回
  `ErrorId=7 server return none`，已全量迁移；**`GetProDataInStr` 的 `type` 必须传整数**（传字符串报 `json has no id`）；
  **`CloseConnect` 在外部进程调用必定 0xC0000005**，故不调用、只清理连接文件。
  官方参考实现：`S:\win-apps\new_tdx_mock\PYPlugins\user\tqcenter.py`（type 映射见 `docs/mcp-api/COMPARISON.md` §8）。
- **分钟线取不到数据 = 客户端没有 L2 权限**：新版 DLL 对小于日线的周期返回
  `ErrorId=5 客户端没有L2权限…`（旧版 DLL 直接让 worker 0xC0000005 崩溃）。日线及以上正常。
- **上游 `ErrorId=20` = TQ 会话失效**（2026-12-09 起对齐官方 `tqcenter.py`）：
  官方 `_json_loads_with_errorid_guard` 在三处解析点（首段/续段/分页合并，461-521 行）命中
  `ErrorId=20` 即 `close()` + `SystemExit` 终止整个程序；本地**不整体自杀**（会连带打断其它
  worker 的在途请求），映射为"该 worker 关闭连接并退出（退出码 `TQ_FATAL_EXIT_CODE`），池补一个新
  worker（新的 run_id）"。在途任务回**保留 `ErrorId=20`** 的错误信封（不吞成通用错误）。
  拦截点放在 `tq/wrapper.py::_call()`；`initialize()` **不查**（对齐官方绕过拦截器）。
- **入参按上游文档校验**（`main.py`，统一 `ErrorId:"-5"`）：`get_stock_list.market` 必须是数字市场代码
  （非数字时 DLL 不报错，只会静默返回固定 9 条列表）；`get_market_data.dividendType` 只允许
  `none/front/back`（非法值不再静默回落成 `0`；**新版 DLL 按字符串解析复权类型**，路由层直接透传字符串）；
  `get_market_data` 的股票代码本地校验
  `^\d{6}\.(SH|SZ|BJ)$`，非法代码不进 DLL、错误写进 `Errors`（部分合法仍返回合法那部分）；
  `get_gb_info` 校验 `count>=1`、`dateList` 非空且 `len(dateList)>=count`（不校验时 DLL 会自行补数据）。
- **`list_type` / `listType` 双写法兼容**：文档用蛇形、本地 schema 用驼峰，路由两种都读
  （`_pick_list_type()`，schema 里的那个优先），避免"按文档传参被静默忽略、取默认值 0"。

**Self-healing (pool rebuild → client restart):**
- `PoolManager.reinitialize()` returns **True only when TQ is actually usable** — worker init status reported
  over `init_queue` + one real probe call (`get_trading_calendar`, fallback `get_stock_info`).
  Process liveness alone is *not* a success criterion (a worker can be alive while its DLL connection is broken).
- Dead workers are pruned from the pool (`_prune_dead_workers`) so tasks are never assigned to a dead process.
- Health check escalation: probe fails → pool rebuild → rebuild still unusable → **restart TdxW.exe client**
  (`TdxMonitor.request_restart()`, kills the process matching `config.tdxw_path` by full path, then the monitor's
  normal loop starts/登录/重建池). Throttled: ≥10 min between restarts, ≤3 per hour.
  The throttle entry is recorded in a `finally` — a failing `request_restart()` must still count, otherwise the
  "≤3/hour" limit is bypassed and the escalation turns into a restart storm.
- `HealthCheckLoop.monitor` must be assigned (`health_check.monitor = monitor`) for escalation to work.
- If the pool is **not running** (but was built before), the health check rebuilds it instead of skipping — otherwise
  a dead pool means the health check never works again ("process alive, service dead"). During the *initial*
  bootstrap (`pool._bootstrap_done == False`) it still skips, to avoid a concurrent rebuild.

**Worker lifecycle (fail fast, self-repair):**
- A worker that cannot initialize the DLL **or fails its 5 warmup attempts exits** instead of serving errors;
  the pool pulls up a replacement (`_watchdog_loop`, every 5s). Tasks assigned to a dead worker fail immediately
  (`_fail_tasks_of_worker`) instead of hanging for the 30s submit timeout.
- A worker that dies within `SPAWN_GRACE` (30s) counts as an init failure. After `MAX_CONSECUTIVE_INIT_FAILURES` (3)
  the pool stops auto-replenishing *and* stops auto-scaling, waiting for the health check to rebuild the pool —
  otherwise a broken client would cause an endless spawn loop.
- The failure counter is reset as soon as enough workers are alive past the grace period (an unrelated crash of a
  single worker must not permanently disable auto-replenish).
- Startup order: `_bootstrap_pool()` waits for the client to be running before building the pool, so the pool is
  never built against a not-yet-ready client. Readiness means "the client process is running and no GUI login is
  pending" — **not** "a login succeeded in this process" (the client may have been logged in long before we started).
  `pool._bootstrap_done` marks that first build; the monitor skips its own rebuild until then.
- **"客户端进程在跑" ≠ "TQ 可连接"**：通达信启动后 DLL 握手实测还要 ~90s。因此 `_bootstrap_pool()` 不是一次性的，
  失败后按 5s→20s 的退避重试（独立于"等客户端"的期限），直到探针通过或超过期限。
  建池未完成时（`_bootstrap_done == False`）**外部请求一律等待**（`PoolManager.submit()` 门控），
  半成品池（进程活着但 TQ 没连上）只会被健康检查/监控的内部探针使用。
- **探针必须给 DLL 层设短超时**（`get_trading_calendar` 8s、fallback `get_stock_info` 5s）：TQ 挂死时调用会一直占着
  worker，默认 60s 超时会让小池被"假死"调用占满。探针 fallback 也要**轻量**（单股查询，不要用要拉 K 线的
  `get_market_data`）；worker 预热的 `get_market_data` 也要显式 `timeout=10000`。
- **扩容看持续积压，不看瞬时采样**：`_scaling_loop()` 要求"满负荷"连续 2 次（10s）才扩容；积压达到 worker 数的
  2 倍视为过载则立即扩容；空池（`n_workers == 0`）不扩容，否则会不停白起注定失败的 worker。
- **只把任务派发给"已就绪"的 worker**：worker 刚 spawn 时还没完成 TQ 初始化（可能马上失败退出）。把任务投给
  未就绪的 worker，它初始化失败退出时**在途请求一起死**（2026-12-06 压测实测：扩容时新 worker 的
  `InitConnect` 被客户端拒绝 → 4 个请求报"Worker-N 已退出"）。`_init_watch_loop()` 是 `init_queue` 的唯一
  读者，维护 `_worker_ready` 就绪集合；`_wait_worker_init()` 读它整理的状态表，不与它抢队列。
- **只有外部请求算"用户活动"**：`submit()` 里 `_internal=True` 的任务（健康检查探针、池内探针）**不**刷新
  `_last_activity_time`。否则内部探针每 30s 就把空闲计时器清零，池永远等不到空闲、**永远不缩容**
  （2026-12-06 压测实测：压测结束 90s 后仍停在 8 个 worker）。伸缩循环里也不再刷新活动时间
  （`n_pending == 0` 已经能覆盖"还有在途请求"的情况）。
- **初始化失败后要退避**：客户端拒绝新连接（`InitConnect` 返回ID小于0）说明它已经吃不下了，
  此时继续扩容只会继续撞墙。`SCALE_UP_BACKOFF = 60s`：初始化失败后 60s 内不扩容。

**Blocking calls:**
- Anything that blocks (PowerShell/subprocess in `monitor.py`, `process.join()` in `pool.py`) must run through
  `loop.run_in_executor(...)`. `monitor.is_running_cached()`, `monitor.kill_tdxw_async()` and
  `monitor._ensure_shortcut_async()` are the async wrappers; the raw sync methods must not be awaited directly.
- **但 mp.Queue 的收取不走 executor**：`pool.QueueBridge` 用专用守护线程阻塞在 `mp.Queue.get()` 上，
  取到数据后 `loop.call_soon_threadsafe` 塞进 `asyncio.Queue`，事件循环侧直接 await。
  原因：阻塞 get 会**一直占着默认线程池的线程**（原先每 0.5s 换一次），`process.join()`、PowerShell 调用
  都得排在后面，核数少时线程池会被占满；实测线程池占满时旧实现的结果送达要等 2.0s，改造后立即送达。
  池停止时读线程必须一并退出（`stop()` 里先取消消费任务再停读线程），否则会留下悬挂线程。

**PowerShell scripts:**
- Build them with **string concatenation, never `.format()`/f-string**. PowerShell is full of `{ }`
  (`Where-Object { ... }`, `ForEach-Object { ... }`); a `.format()` template must double every brace, and a single
  missed pair turns `"{ $_.Path -eq $target }"` into a field lookup → `KeyError(' $_')` — which silently disabled the
  "restart TdxW.exe client" escalation for hours (2026-12-06 incident).

**Logging:**
- Main-process and worker logs end up in the same file: `<cwd>/logs/tdx-<date>.log` (plus stderr).
- Workers do **not** write the file themselves (avoids concurrent writes from multiple processes): they ship every
  record over `pool.log_queue`, and `PoolManager._log_loop()` writes it through the `tdx` logger, tagged
  `[W-<pid>]`. The log channel is closed last in `stop()` so shutdown messages are flushed too.
- The worker's log level follows `--log-level` (`config.log_level`); records below the level are dropped by the parent.

## 并发能力（2026-12-06 压测实测）

压测脚本：仓库内 `tests/stress_mcp.py`（手动脚本，不参与 pytest 收集；用 httpx，
因为 `import aiohttp` 在本机会被坏证书库打断），
阶梯并发 1/4/8/16/32/64（每阶段 200 请求）+ 持续压测（并发 32、90s）。

```bash
python tests/stress_mcp.py --port 3100 --requests 200 --phases 1,4,8,16,32,64
python tests/stress_mcp.py --port 3100 --phases 0 --sustain 90 --sustain-conc 32 --server-pid <pid>
```

| 指标 | 结果 |
|---|---|
| 阶梯并发 1~64 | **0 失败**；吞吐 ~52 rps 封顶，p50 随并发线性上升（35ms@1 → 1094ms@64） |
| 持续压测 32 并发 / 90s | 5304 请求 **0 失败**，55.7 rps，p50 536ms / p99 709ms / max 1.0s |
| 崩溃 | 无（服务未崩溃、worker 无异常退出、日志无 ERROR/WARNING） |
| 内存 | 主进程 ~47MB + 每 worker ~45MB（4 worker 时合计 ~230MB） |
| 弹性伸缩 | 压力下 2→4（`max_workers` 上限），空闲 30s 后自动缩回 2 ✓ |

**瓶颈在 TdxW 客户端，不在池**：固定 worker 数对照（同一客户端、并发 8、30s）
2→51 rps、4→64 rps、6→59 rps —— 4 个 worker 见顶，再加反而变慢，且客户端会拒绝更多连接
（`InitConnect` 返回ID小于0）。因此 `max_workers` 默认值定为 4。

## Common Issues

**`Worker DLL load failed: [WinError 87]`** — `dll_path` is empty or invalid. Must point to `TdxW.exe`. The DLL path cannot be a directory; it must be the `.exe` file itself.

**`Worker warmup failed after 5 attempts`** — TQ DLL not connecting. Ensure tdxw.exe has been launched at least once to initialize its connection files, or that `TDX_DLL_PATH` points to a working TdxW installation.

**Server starts but all tool calls timeout** — workers failed to initialize; check logs for DLL or initialization errors. Run `get_trading_calendar` via health endpoint to see real error.

**`get_market_updown_count` returns all zeros** — TQ `GetREPORTInStr` returns snapshot data directly without `ErrorId`/`Value` wrapping. The response is `{'ItemNum': '...', 'UpHome': '972', 'DownHome': '1308', ...}` — extract fields directly from the dict, not from nested `Value` or `Data` layers.

**`TQ 工作池重新初始化失败，已达最大重试次数`** — the pool was rebuilt but TQ is still unusable. The log line above it states the reason (worker 初始化失败 / 探针失败). The health check then escalates to restarting the TdxW.exe client; if that also fails, check whether the client is logged in (GUI) and whether `tms_remote_*.py` connection files pile up in the TdxW directory.

**入口 `tdx-mcp` 装上后什么都不干** — `[project.scripts]` 的 entry point 必须指向**同步**函数。
`main()` 是 `async def`，直接把它写进 entry point 会只返回一个协程、什么都不执行
（"coroutine was never awaited"）。同步包装在 `main.cli()`，entry point 指向它。

**冻结成 exe 后 worker 起不来** — 冻结模式下 `multiprocessing` 的 spawn 子进程会重跑
入口脚本，必须先调 `multiprocessing.freeze_support()`（见 `scripts/pyinstaller_entry.py`），
否则子进程报 "An attempt has been made to start a new process before the current process
has finished its bootstrapping phase"。另：包内 `_patch_console_encoding()` 把
stdout/stderr 改成 UTF-8，否则英文 Windows（cp437）上打印中文会 UnicodeEncodeError。

**`import aiohttp` 报 `[ASN1: NOT_ENOUGH_DATA]`** — Windows 系统证书库里有一张结构损坏的证书，
`ssl.create_default_context()` 抛 `SSLError`，而 aiohttp 在 **import 时**就会调用它 → 服务起不来。
`py_tdx_mcp/__init__.py` 已内置容错补丁（降级为忽略系统信任库；本服务只提供明文 HTTP，不校验证书链），
补丁必须**随包安装**且早于 `import aiohttp` 生效，所以不能再依赖仓库根目录的 `ssl_patch.py`。
若要用其它 Python 跑压测脚本，注意同样会被这条卡住（改用 `httpx`/`requests`）。
