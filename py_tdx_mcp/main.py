"""主入口，aiohttp HTTP 服务器"""
# 注意：Windows 证书库损坏的容错补丁在 py_tdx_mcp/__init__.py 里（必须早于
# `import aiohttp` 生效），不要在这里再单独 import 仓库根目录的 ssl_patch。

import asyncio
import json
import logging
import re
import time
from aiohttp import web

from pathlib import Path

from . import __version__
from .config import Config
from .log import setup_logging
from .login_helper import TdxLoginHelper
from .monitor import TdxMonitor
from .pool import PoolManager
from .tools import get_tools


class HealthCheckLoop:
    # 客户端重启节流：避免与客户端自身的启动/登录流程互相打架
    CLIENT_RESTART_COOLDOWN = 600.0     # 两次客户端重启之间的最小间隔（秒）
    CLIENT_RESTART_MAX_PER_HOUR = 3     # 滑动窗口内最多重启客户端次数
    CLIENT_RESTART_WINDOW = 3600.0      # 滑动窗口长度（秒）

    def __init__(self, pool: PoolManager, connections: dict, interval: float = 30.0):
        self.pool = pool
        self.connections = connections
        self.interval = interval
        self._running = False
        self._task: asyncio.Task | None = None
        self._consecutive_failures = 0
        self._last_reinit_time = 0.0
        self._reinit_cooldown = 60.0
        self._max_cooldown = 300.0
        self._conn_log_interval = 120.0
        self._last_conn_log = 0.0
        self.monitor = None                       # TdxMonitor，用于升级为重启客户端
        self._client_restarts: list[float] = []   # 客户端重启时间戳

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self):
        logger = logging.getLogger("tdx")
        while self._running:
            try:
                await asyncio.sleep(self.interval)
            except asyncio.CancelledError:
                return

            try:
                # 清理过期连接（超过 5 分钟无请求）
                now = time.time()
                stale = [k for k, v in self.connections.items() if now - v > 300]
                for k in stale:
                    logger.info("客户端断开: %s", k)
                    self.connections.pop(k, None)

                # 定时输出连接概况
                if now - self._last_conn_log > self._conn_log_interval:
                    n_conn = len(self.connections)
                    n_workers = len(self.pool.workers)
                    if n_conn > 0:
                        logger.info("连接概况: %d 客户端, %d worker — %s", n_conn, n_workers, ", ".join(self.connections.keys()))
                    self._last_conn_log = now

                if self.pool._monitor_restart_pending:
                    logger.debug("Health check skipped: monitor restart in progress")
                    continue

                if self.pool._reinitializing:
                    logger.debug("Health check skipped: pool reinitializing")
                    continue

                if not self.pool._bootstrap_done:
                    # 首次建池由启动流程负责（它自己会退避重试），健康检查不要插手
                    logger.debug("Health check skipped: pool bootstrap in progress")
                    continue

                if not self.pool._running:
                    # 池停摆：不能直接跳过——否则池一旦不可用，健康检查永远不工作，
                    # 服务器会"进程活着但服务已死"。
                    if now - self._last_reinit_time < self._reinit_cooldown:
                        logger.debug(
                            "Health check skipped: pool not running, reinit cooling down (%.0fs remaining)",
                            self._reinit_cooldown - (now - self._last_reinit_time),
                        )
                        continue
                    logger.warning("工作池未运行，尝试重建")
                    self._last_reinit_time = now
                    if await self.pool.reinitialize():
                        self._consecutive_failures = 0
                        self._reinit_cooldown = 60.0
                    else:
                        self._reinit_cooldown = min(self._reinit_cooldown * 2, self._max_cooldown)
                        # 池重建不起来 → 同样是客户端侧故障，升级为重启客户端
                        await self._escalate_client_restart(
                            now, "池重建后 TQ 连接仍不可用（工作池未运行）"
                        )
                    continue

                result = await self.pool.submit("get_trading_calendar", "SH", "", "", 5, 8000, _internal=True)
                if result.get("ErrorId") == "0" and result.get("Date"):
                    self._consecutive_failures = 0
                    self._reinit_cooldown = 60.0
                    logger.debug("Health check OK")
                    continue

                logger.warning("Health check primary probe failed (ErrorId=%s), trying fallback", result.get("ErrorId"))
                # fallback 用轻量的单股查询（get_market_data 要拉 K 线，明显更重）
                fallback = await self.pool.submit("get_stock_info", "000001.SZ", 5000, _internal=True)
                if fallback.get("ErrorId") == "0":
                    logger.info("Health check fallback OK, skipping reinit")
                    self._consecutive_failures = 0
                    continue

                self._consecutive_failures += 1
                # P1-6: 单次探针失败可能是瞬时抖动，而全池重建会打断所有在途请求，
                # 因此要求连续失败 2 次才重建。
                if self._consecutive_failures < 2:
                    logger.warning(
                        "Health check failed (ErrorId=%s, consecutive=%d), 等待下一次确认",
                        result.get("ErrorId"), self._consecutive_failures,
                    )
                    continue

                if now - self._last_reinit_time < self._reinit_cooldown:
                    logger.warning(
                        "Health check failed (consecutive=%d), reinit cooling down (%.0fs remaining), skipping",
                        self._consecutive_failures,
                        self._reinit_cooldown - (now - self._last_reinit_time),
                    )
                    continue

                logger.warning(
                    "Health check failed (ErrorId=%s, consecutive=%d), reinitializing pool",
                    result.get("ErrorId"), self._consecutive_failures,
                )
                self._last_reinit_time = now
                reinit_ok = await self.pool.reinitialize()
                if reinit_ok:
                    self._consecutive_failures = 0
                    self._reinit_cooldown = 60.0
                    continue

                self._reinit_cooldown = min(self._reinit_cooldown * 2, self._max_cooldown)
                # 池重建后 TQ 仍不可用 → 重建池对客户端侧故障无效，升级为重启客户端
                await self._escalate_client_restart(
                    now, f"池重建后 TQ 连接仍不可用（ErrorId={result.get('ErrorId')}）"
                )
            except asyncio.CancelledError:
                return
            except Exception as e:
                # 用 exception 打全栈：此前只打 str(e)，KeyError(' $_') 这类信息
                # 完全看不出是哪一步炸的，直接掩盖了故障。
                logger.exception("Health check exception: %s", e)

    def _client_restart_allowed(self, now: float) -> bool:
        """客户端重启节流判断"""
        self._client_restarts = [
            t for t in self._client_restarts if now - t < self.CLIENT_RESTART_WINDOW
        ]
        if self._client_restarts and now - self._client_restarts[-1] < self.CLIENT_RESTART_COOLDOWN:
            return False
        return len(self._client_restarts) < self.CLIENT_RESTART_MAX_PER_HOUR

    async def _escalate_client_restart(self, now: float, reason: str) -> bool:
        """升级处理：重启 TdxW.exe 客户端（由 monitor 走标准启动/登录流程）"""
        logger = logging.getLogger("tdx")
        if self.monitor is None:
            logger.error("TQ 连接不可用且池重建无效，但未启用客户端监控，无法自动恢复: %s", reason)
            return False
        if not self._client_restart_allowed(now):
            logger.error(
                "TQ 连接不可用且池重建无效，但客户端重启已达节流上限"
                "（%d 次/%d 秒），不再重启: %s",
                self.CLIENT_RESTART_MAX_PER_HOUR, int(self.CLIENT_RESTART_WINDOW), reason,
            )
            return False
        logger.error("TQ 连接不可用且池重建无效，重启 TdxW.exe 客户端: %s", reason)
        try:
            ok = await self.monitor.request_restart(reason)
        finally:
            # 无论是否成功结束进程都计入节流，避免反复重启。
            # 必须放在 finally：request_restart 抛异常时若跳过这里，
            # "≥10 分钟/≤3 次每小时"的节流会被完全绕过（重启风暴）。
            self._client_restarts.append(now)
            self._reinit_cooldown = 60.0
        return ok


def _normalize_response(name: str, result: dict) -> dict:
    """Normalize response to match Node server's toUnified + per-tool format."""
    if not isinstance(result, dict):
        return {"ErrorId": "0", "Data": result}
    error_id = result.get("ErrorId")
    if error_id is None or error_id == "":
        # DLL 少数接口不带 ErrorId（直接返回业务字段）→ 视为成功
        return {"ErrorId": "0", "Data": result}
    if str(error_id) != "0":
        # 工具层错误必须原样保留（与 Node 的 toUnified 一致）：
        # 否则"DLL 未连接"这类故障会被伪装成"成功但数据为空"。
        # 用 str() 比较：ErrorId 可能是整数（ErrorId=5），
        # 按类型判断（非 str 就当成功）会把非 0 错误判成成功。
        return {"ErrorId": str(error_id), "Data": result.get("Data"), "Error": result.get("Error", "")}

    if name in ("get_stock_list", "get_stock_list_in_sector", "get_sector_list"):
        return {"ErrorId": "0", "Data": result.get("Value", result.get("Data", []))}

    if name in ("get_trading_calendar", "get_trading_dates"):
        return {"ErrorId": "0", "Data": result.get("Date", [])}

    return result


def _unwrap(result) -> dict:
    """把 DLL 原始返回统一成 {ErrorId, Data} 信封（与 Node 的 toUnified 一致）。"""
    if not isinstance(result, dict):
        return {"ErrorId": "0", "Data": result}
    error_id = result.get("ErrorId")
    if error_id is None or error_id == "":
        return {"ErrorId": "0", "Data": result}
    if str(error_id) != "0":
        return {"ErrorId": str(error_id), "Data": result.get("Data"), "Error": result.get("Error", "")}
    data = result.get("Value")
    if data is None:
        data = result.get("Data")
    if data is None:
        data = result
    return {"ErrorId": "0", "Data": data}


def _filter_fields(raw: dict, field_list: list) -> dict:
    """按字段名过滤 K 线结果（大小写不敏感）。

    TQ DLL 的 K 线返回有三种形态：
    - 平铺字段（实际观察到的）：`{"Date": [...], "Open": [...], ..., "ErrorId": "0"}`
    - `Value` 包裹的字段字典：`{"ErrorId": "0", "Value": {"Date": [...]}}`
    - 记录数组：`{"ErrorId": "0", "Value": [{"date": ..., "open": ...}]}`

    `Date` 属于索引字段，始终保留，否则行数据失去意义。
    若请求的字段一个都匹配不到，则原样返回（避免误伤）。
    """
    if not field_list or not isinstance(raw, dict):
        return raw
    wanted = {str(f).lower() for f in field_list}
    value = raw.get("Value")

    if isinstance(value, dict):
        matched = [k for k in value if k.lower() in wanted]
        if not matched:
            return raw
        kept = {k: value[k] for k in value if k.lower() in wanted or k.lower() == "date"}
        out = dict(raw)
        out["Value"] = kept
        return out

    if isinstance(value, list):
        filtered = []
        for rec in value:
            if not isinstance(rec, dict):
                filtered.append(rec)
                continue
            hit = {k for k in rec if k.lower() in wanted}
            if not hit:
                # 请求的字段一个都匹配不上 -> 原样返回，避免误伤
                filtered.append(rec)
                continue
            keep = set(hit)
            if "date" in rec:
                keep.add("date")  # 索引字段始终保留
            filtered.append({k: rec[k] for k in keep})
        out = dict(raw)
        out["Value"] = filtered
        return out

    # 平铺形态：字段直接在顶层
    matched = [k for k in raw if k.lower() in wanted]
    if not matched:
        return raw
    return {k: v for k, v in raw.items()
            if k.lower() in wanted or k.lower() == "date" or k == "ErrorId"}


def _strip_run_id(result):
    """去掉 prodata 返回中的 run_id 字段（与 Node 的 getScjyValue 一致）。"""
    if isinstance(result, dict):
        result.pop("run_id", None)
    return result


def _msg_to_error(result):
    """把客户端交互类接口的 Msg 字段改名为 Error。

    TQ DLL 的客户端交互接口（板块操作 / 自选股 / 刷新）用 `Msg` 回消息，
    而上游文档（docs/mcp-api/create_sector.md 等）的返回值表
    统一是 `{ErrorId, Error, run_id}`，这里只改字段名，值不变。
    """
    if not isinstance(result, dict) or "Msg" not in result:
        return result
    out = dict(result)
    out["Error"] = out.pop("Msg")
    return out


def _shape_divid_factors(result):
    """把分红配送的返回整形成文档里的列结构。

    DLL 返回：`{"Date": [...], "Type": [...], "Value": [[Bonus, AllotPrice, ShareBonus, Allotment], ...]}`
    文档（get_divid_factors.md）的返回是一张表：Date 索引 + Type/Bonus/AllotPrice/
    ShareBonus/Allotment 五列，这里把 Value 拆成四个具名列。
    """
    if not isinstance(result, dict):
        return result
    value = result.get("Value")
    if not isinstance(value, list) or not value:
        return result
    columns = ("Bonus", "AllotPrice", "ShareBonus", "Allotment")
    out = {k: v for k, v in result.items() if k != "Value"}
    for i, name in enumerate(columns):
        out[name] = [row[i] if isinstance(row, list) and len(row) > i else ""
                     for row in value]
    return out


#: 市场后缀 → 市场代码（IPO 的 setcode，见 get_ipo_info.md）
_MARKET_CODE = {"SZ": "0", "SH": "1", "BJ": "2"}


def _shape_ipo_info(result):
    """新股申购：文档里的字段名是小写的 code/name/setcode。

    新版 TQ DLL 返回的 code 带市场后缀（如 688815.SH），文档约定的是裸代码
    加 setcode（市场代码 0=深 1=沪 2=京），这里按后缀还原。
    """
    if not isinstance(result, dict):
        return result
    value = result.get("Value")
    if not isinstance(value, list):
        return result
    rename = {"Code": "code", "Name": "name", "SetCode": "setcode"}
    items = []
    for item in value:
        if not isinstance(item, dict):
            items.append(item)
            continue
        row = {rename.get(k, k): v for k, v in item.items()}
        code = row.get("code")
        if isinstance(code, str) and "." in code:
            base, suffix = code.rsplit(".", 1)
            market = _MARKET_CODE.get(suffix.upper())
            if market:
                row["code"] = base
                row.setdefault("setcode", market)
        items.append(row)
    out = dict(result)
    out["Value"] = items
    return out


def _filter_value_fields(raw: dict, field_list: list) -> dict:
    """按字段名过滤 Value 字典（大小写不敏感），用于 get_more_info 的 field_list。"""
    if not isinstance(raw, dict) or not field_list:
        return raw
    value = raw.get("Value")
    if not isinstance(value, dict):
        return raw
    wanted = {str(f).lower() for f in field_list}
    matched = [k for k in value if k.lower() in wanted]
    if not matched:
        return raw
    out = dict(raw)
    out["Value"] = {k: value[k] for k in matched}
    return out


def _shape_cb_info(result: dict, field_list: list) -> dict:
    """可转债信息：官方返回一条扁平记录（docs/mcp-api/get_kzz_info.md）。

    DLL 返回 ``{"ErrorId": "0", "Value": [{...}]}``，这里取第一条摊平成
    顶层字段，并支持 field_list 字段筛选。
    """
    if not isinstance(result, dict):
        return {"ErrorId": "-1", "Error": "无效响应"}
    if str(result.get("ErrorId", "0")) != "0":
        return result
    value = result.get("Value")
    record: dict = {}
    if isinstance(value, list) and value and isinstance(value[0], dict):
        record = dict(value[0])
    elif isinstance(value, dict):
        record = dict(value)
    if field_list:
        wanted = {str(f).lower() for f in field_list}
        matched = {k: v for k, v in record.items() if k.lower() in wanted}
        if matched:
            record = matched
    out = {"ErrorId": str(result.get("ErrorId", "0"))}
    out.update(record)
    return out


def _pick_list_type(args: dict, canonical: str, default: int = 0) -> int:
    """读取 list_type / listType（两种写法都接受，canonical 优先）。

    上游文档用蛇形 `list_type`，本地 MCP 历史上用驼峰 `listType`
    （见 COMPARISON §1.1）。两种都读，避免"按文档传了 list_type 却被静默忽略、
    悄悄取默认值 0"这种坑。
    """
    alias = "list_type" if canonical == "listType" else "listType"
    for key in (canonical, alias):
        value = args.get(key)
        if value is None:
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    return default


#: 各工具的必填参数——直接取自 tools.py 的 schema（单一事实来源，不两处维护）
def _required_params() -> dict:
    out: dict = {}
    for tool in get_tools():
        schema = tool.get("inputSchema") or {}
        required = schema.get("required") or []
        if required:
            out[tool["name"]] = tuple(required)
    return out


REQUIRED_PARAMS = _required_params()

#: 必填参数的双写法：schema 用驼峰，上游文档用蛇形（见 COMPARISON §1.1）。
#: 路由两种写法都接受，所以必填校验也要两种都算"传了"。
_REQUIRED_ALIASES = {
    "get_stock_list_in_sector": {"listType": ("list_type",)},
    "get_sector_list": {"listType": ("list_type",)},
}


def _has_value(value) -> bool:
    """入参是否有"有效值"：None / 空串 / 空列表都算没传（0 与 False 算有值）。"""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return len(value) > 0
    return True


def _missing_required(name: str, args: dict) -> list:
    """找出缺失的必填参数。"""
    missing = []
    aliases = _REQUIRED_ALIASES.get(name, {})
    for key in REQUIRED_PARAMS.get(name, ()):
        candidates = (key,) + tuple(aliases.get(key, ()))
        if not any(_has_value(args.get(c)) for c in candidates):
            missing.append(key)
    return missing

#: 需要按"列表"处理的入参（字符串按单个元素处理，不拆成字符）
_LIST_ARGS = ("stockList", "stocks", "fieldList", "timeList", "priceList",
              "closeList", "volumList", "bsFlagList", "warnTypeList", "reasonList",
              "dataList")


def _int_arg(args: dict, field: str, default: int):
    """取整数参数，返回 ``(值, 错误信息)``。

    转换失败不再静默改成另一个语义的值（比如 count="10" 变成 -1 = 拉全量历史），
    而是让调用方回 ``ErrorId:"-5"``。
    """
    raw = args.get(field, default)
    if raw is None:
        return default, None
    try:
        return int(raw), None
    except (TypeError, ValueError):
        return None, f"{field} 必须是整数：{raw!r}"


def _list_arg(args: dict, field: str) -> list:
    """取列表参数。

    字符串按"单个元素"处理，不再隐式 ``list("600519.SH")`` 拆成 9 个字符
    （那样会静默发出 9 个"股票"给 DLL）。
    """
    value = args.get(field)
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [value]


def _is_loopback(host: str) -> bool:
    """监听地址是否只对本机可见。"""
    h = (host or "").strip().lower()
    return h in ("127.0.0.1", "::1", "localhost") or h.startswith("127.")


def _check_path_allowed(file_path: str, roots: list) -> str | None:
    """检查文件路径是否落在允许的目录内。

    返回 ``None`` 表示允许；否则返回给调用方的错误说明。
    路径按绝对路径比较（``resolve`` 消掉 ``..``），避免目录穿越。
    """
    try:
        resolved = Path(file_path).resolve()
    except OSError as exc:
        return f"filePath 无法解析：{exc}"
    for root in roots:
        try:
            root_resolved = Path(root).resolve()
        except OSError:
            continue
        if resolved == root_resolved or root_resolved in resolved.parents:
            return None
    return (f"filePath 不在允许的目录内（允许：{', '.join(roots)}）；"
            f"如需放开请调整 TDX_SEND_FILE_ROOTS")


def _extract_dates(results: dict) -> list:
    """从各股票的原始 K 线结果中提取日期列表。

    兼容三种形态：平铺字段（`{"Date": [...]}`，实际观察到）、
    `Value` 包裹的字段字典、以及记录数组（`[{"date": ...}]`）。
    """
    dates: list = []
    for raw in results.values():
        if not isinstance(raw, dict):
            continue
        value = raw.get("Value")
        seq = []
        if isinstance(value, dict):
            for key in ("Date", "date"):
                if isinstance(value.get(key), list):
                    seq = value[key]
                    break
        elif isinstance(value, list):
            seq = [rec.get("date") for rec in value
                   if isinstance(rec, dict) and rec.get("date")]
        elif isinstance(raw.get("Date"), list):
            seq = raw["Date"]
        for date in seq:
            if date and date not in dates:
                dates.append(date)
    return dates


# TQ DLL 支持的 K 线周期（见 docs/mcp-api/get_market_data.md）
VALID_PERIODS = {"5m", "15m", "30m", "1h", "1d", "1w", "1mon", "1m", "10m", "45d", "1q", "1y"}
# TQ DLL 仅支持这三种周期的历史数据下载（其它周期由这三种生成）
VALID_KLINE_PERIODS = {"1d", "1m", "5m"}
# 复权类型（见 docs/mcp-api/get_market_data.md）：none=不复权, front=前复权, back=后复权
VALID_DIVIDEND_TYPES = {"none", "front", "back"}
# 证券代码格式：6 位数字 + 交易所后缀（.SH/.SZ/.BJ）
STOCK_CODE_RE = re.compile(r"^\d{6}\.(SH|SZ|BJ)$", re.IGNORECASE)
# 参数错误统一用这个 ErrorId（与周期校验保持一致）
ERR_INVALID_PARAM = "-5"


def _jsonrpc_error(msg_id, code: int, message: str, status: int = 200):
    """JSON-RPC 2.0 错误响应。

    错误码按 JSON-RPC 规范：
    -32700 解析错误（请求体不是合法 JSON）
    -32600 非法请求（请求体不是对象 / method 不是字符串）
    -32602 非法参数（params / arguments 不是对象）
    -32601 方法不存在
    """
    return web.json_response({
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": code, "message": message},
    }, status=status)


async def handle_mcp(request):
    config: Config = request.app["config"]
    pool: PoolManager = request.app["pool"]
    logger = request.app["logger"]

    # 认证检查
    if config.auth_token:
        auth_header = request.headers.get("Authorization", "")
        expected = f"Bearer {config.auth_token}"
        if auth_header != expected:
            return web.json_response({"error": "Unauthorized"}, status=401)

    # 读请求体：不用 request.json()，避免 Content-Type 不是 json 时直接抛错
    try:
        raw = await request.text()
    except Exception as exc:  # 读 body 失败（含客户端中途断开）
        logger.warning("读取请求体失败: %s", exc)
        return _jsonrpc_error(None, -32700, "Parse error: cannot read request body", status=400)

    try:
        body = json.loads(raw) if raw.strip() else None
    except ValueError:  # json.JSONDecodeError 是 ValueError 的子类
        return _jsonrpc_error(None, -32700, "Parse error: Invalid JSON", status=400)

    if not isinstance(body, dict):
        # 之前这里直接 body.get(...) → AttributeError → HTTP 500，
        # 客户端会当成"服务挂了"。
        return _jsonrpc_error(None, -32600,
                              "Invalid Request: body must be a JSON object", status=400)

    method = body.get("method")
    msg_id = body.get("id")
    if method is None or not isinstance(method, str):
        return _jsonrpc_error(msg_id, -32600,
                              "Invalid Request: method must be a string", status=400)
    params = body.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _jsonrpc_error(msg_id, -32602,
                              "Invalid params: params must be an object", status=400)

    # MCP 通知（没有 id，不该有响应体）；initialized 是标准握手流程的一环，
    # 之前会被回 -32601，客户端会认为初始化失败。
    if isinstance(method, str) and method.startswith("notifications/"):
        logger.debug("MCP notification: %s", method)
        return web.Response(status=202)

    # MCP 初始化
    if method == "initialize":
        logger.info("MCP initialize")
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tdx-mcp", "version": __version__}
            }
        })

    # 工具列表
    if method == "tools/list":
        logger.debug("MCP tools/list")
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": get_tools()}
        })

    # 工具调用 - 需要映射工具名到 TqWrapper 方法
    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _jsonrpc_error(msg_id, -32602,
                                  "Invalid params: arguments must be an object", status=400)
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(msg_id, -32602,
                                  "Invalid params: name must be a non-empty string", status=400)
        logger.debug("MCP tools/call: %s", tool_name)

        try:
            result = await route_tool_call(pool, tool_name, arguments)
        except Exception:
            # 异常原文只进日志：回给客户端会泄露本机路径、队列细节等内部信息
            logger.exception("工具调用失败: %s", tool_name)
            result = {"ErrorId": "-1", "Error": f"工具 {tool_name} 调用失败，请查看服务端日志"}

        content = [{"type": "text", "text": json.dumps(result)}]
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"content": content}
        })

    return _jsonrpc_error(msg_id, -32601, "Method not found")


def _shape_user_sector(result: dict) -> dict:
    """自选板块列表：Value 是 ``[{"Code": ..., "Name": ...}, ...]``。"""
    if not isinstance(result, dict):
        return {"ErrorId": "-1", "Error": "无效响应"}
    if str(result.get("ErrorId", "0")) != "0":
        return result
    value = result.get("Value")
    return {"ErrorId": "0", "Data": value if isinstance(value, list) else []}


def _shape_batch(result: dict, field_list: list) -> dict:
    """批量接口：Value 是 ``{代码: 记录}``，整理成 ``{ErrorId, Data: {代码: 记录}}``。"""
    if not isinstance(result, dict):
        return {"ErrorId": "-1", "Error": "无效响应"}
    error_id = str(result.get("ErrorId", "0") or "0")
    if error_id not in ("0", "19"):
        return result
    value = result.get("Value")
    data: dict = {}
    if isinstance(value, dict):
        for code, record in value.items():
            if isinstance(record, dict) and field_list:
                wanted = {str(f).lower() for f in field_list}
                matched = {k: v for k, v in record.items() if k.lower() in wanted}
                if matched:
                    record = matched
            data[code] = record
    if error_id == "19":
        # 官方语义：数据过大，无法完全返回（已合并能取到的部分）。
        # 保留上游 ErrorId=19 让调用方知道数据被截断，但部分数据仍按
        # 成功形状放在 Data 里，不要因为是"部分成功"就丢掉已取到的数据。
        return {"ErrorId": "19", "Data": data,
                "Error": "数据过大，返回结果不完整（已返回可取到的部分）"}
    return {"ErrorId": "0", "Data": data}


async def route_tool_call(pool: PoolManager, name: str, args: dict) -> dict:
    """将 MCP 工具调用路由到 TQ 方法"""
    # 列表类入参先归一：字符串按单个元素处理，
    # 避免 list("600519.SH") 被拆成 9 个"股票"静默发给 DLL。
    for key in _LIST_ARGS:
        if key in args:
            args[key] = _list_arg(args, key)
    # 必填参数校验：schema 声明了必填的，路由层也要真的拦下来。
    # 之前是"带着默认值继续调 DLL"，报错五花八门（甚至静默返回全量历史日历）。
    missing = _missing_required(name, args)
    if missing:
        return {
            "ErrorId": ERR_INVALID_PARAM,
            "Error": f"缺少必填参数：{', '.join(missing)}",
        }
    # get_market_data
    if name == "get_market_data":
        stock_list = args.get("stockList", [])
        period = args.get("period", "1d")
        start_time = args.get("startTime", "")
        end_time = args.get("endTime", "")
        count = args.get("count", -1)
        dividend_type = args.get("dividendType", "none")
        field_list = args.get("fieldList", [])
        # fill_data: 多只股票一起取K线时是否向后填充空缺（DLL 接受该键）
        fill_data = args.get("fillData")

        if not stock_list:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockList 不能为空"}
        if str(period).lower() not in VALID_PERIODS:
            return {
                "ErrorId": "-5",
                "Error": f"周期格式错误：{period}（支持 {', '.join(sorted(VALID_PERIODS))}）",
            }

        # dividend_type: none/front/back（新版 TQ DLL 按字符串解析复权类型）
        # 文档只允许 none/front/back；非法值不再静默回落成 0（实测 DLL 根本不区分）
        dt_text = str(dividend_type).strip().lower()
        if dt_text and dt_text not in VALID_DIVIDEND_TYPES:
            return {
                "ErrorId": ERR_INVALID_PARAM,
                "Error": f"复权类型错误：{dividend_type}（支持 {', '.join(sorted(VALID_DIVIDEND_TYPES))}）",
            }
        dt = dt_text or "none"
        count, count_err = _int_arg(args, "count", -1)
        if count_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": count_err}

        results = {}
        errors = {}
        for code in stock_list:
            # 代码格式先本地校验：省掉一次必然失败的 DLL 调用，也给出能看懂的错误
            if not STOCK_CODE_RE.match(str(code)):
                errors[code] = "股票代码格式错误：应为 6 位数字 + .SH/.SZ/.BJ（如 688318.SH）"
                continue
            r = await pool.submit("get_market_data", code, start_time, end_time, period, dt, count, fill_data)
            if isinstance(r, dict) and r.get("ErrorId") == "0":
                results[code] = _filter_fields(r, field_list)
            else:
                errors[code] = (r.get("Error") if isinstance(r, dict) else None) or "未知错误"
        if not results and errors:
            if len(errors) == len(stock_list) and all(
                "股票代码格式错误" in msg for msg in errors.values()
            ):
                return {
                    "ErrorId": ERR_INVALID_PARAM,
                    "Error": "股票代码格式错误：应为 6 位数字 + .SH/.SZ/.BJ（如 688318.SH）",
                    "Errors": errors,
                }
            return {"ErrorId": "-7", "Error": "所有股票行情获取失败", "Errors": errors}
        out = {"ErrorId": "0", "Data": results}
        if errors:
            out["Errors"] = errors
        return out

    # get_market_snapshot
    if name == "get_market_snapshot":
        result = await pool.submit("get_market_snapshot", args.get("stockCode", ""), args.get("fieldList", []))
        return _unwrap(result)

    # get_market_updown_count - 聚合三大指数涨跌家数
    if name == "get_market_updown_count":
        indices = ["000001.SH", "399001.SZ", "899050.BJ"]
        labels = ["Shanghai", "Shenzhen", "Beijing"]
        data = {}
        errors = {}
        total_up = 0
        total_down = 0
        for code, label in zip(indices, labels):
            r = await pool.submit("get_market_snapshot", code, [])
            # pool.submit returns raw TQ dict directly: {'ErrorId': '0', 'ItemNum': '4672', 'UpHome': '972', ...}
            if not isinstance(r, dict):
                errors[label] = "无响应"
                continue
            error_id = r.get("ErrorId")
            if error_id is not None and str(error_id) != "0":
                # 池未运行 / 任务超时 / DLL 报错都不能折算成 0：
                # 否则"客户端挂了"会被调用方读成"今天没有人上涨"。
                errors[label] = r.get("Error") or f"ErrorId={error_id}"
                continue
            if "UpHome" not in r or "DownHome" not in r:
                errors[label] = "返回缺少 UpHome/DownHome"
                continue
            up = int(r.get("UpHome", 0) or 0)
            down = int(r.get("DownHome", 0) or 0)
            data[label] = {"upHome": up, "downHome": down}
            total_up += up
            total_down += down
        if not data:
            return {"ErrorId": "-1", "Error": "涨跌家数获取失败", "Errors": errors}
        data["Total"] = {"upHome": total_up, "downHome": total_down}
        out = {"ErrorId": "0", "Data": data}
        if errors:
            out["Errors"] = errors
        return out

    # get_stock_list
    # 文档的 market 是数字市场代码（0/1/5/6/.../103，见 get_stock_list.md）：
    # 传非数字时 DLL 不报错，而是静默返回一份固定的小列表（实测 9 条），
    # 这里直接拦下来报错，免得调用方拿到不明所以的数据。
    if name == "get_stock_list":
        market = str(args.get("market", "")).strip()
        if not market.isdigit():
            return {
                "ErrorId": ERR_INVALID_PARAM,
                "Error": "market 必须是数字市场代码（见 get_stock_list.md，"
                         "如 5=所有A股、10=所有板块指数、50=沪深A股）",
            }
        return _normalize_response(name, await pool.submit("get_stock_list",
                                  market,
                                  _pick_list_type(args, "list_type")))

    # get_trading_calendar
    if name == "get_trading_calendar":
        return _normalize_response(name, await pool.submit("get_trading_calendar",
                                  args.get("market", ""),
                                  args.get("startTime", ""),
                                  args.get("endTime", "")))

    # get_trading_dates
    # 文档：count>0 时返回从结束日期往前最近的 count 个交易日（DLL 原生支持）
    if name == "get_trading_dates":
        count, count_err = _int_arg(args, "count", -1)
        if count_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": count_err}
        return _normalize_response(name, await pool.submit("get_trading_calendar",
                                  args.get("market", ""),
                                  args.get("startTime", ""),
                                  args.get("endTime", ""),
                                  count))

    # get_divid_factors
    if name == "get_divid_factors":
        return _shape_divid_factors(await pool.submit("get_divid_factors",
                                  args.get("stockCode", ""),
                                  args.get("startTime", ""),
                                  args.get("endTime", "")))

    # price_df
    if name == "price_df":
        stock_list = args.get("stockList", [])
        results = {}
        errors = {}
        for code in stock_list:
            r = await pool.submit("get_market_data", code,
                                  args.get("startTime", ""),
                                  args.get("endTime", ""),
                                  args.get("period", "1d"),
                                  "none")  # dividend_type=none，与 Node 的默认一致
            if isinstance(r, dict) and r.get("ErrorId") == "0":
                results[code] = r
            else:
                errors[code] = (r.get("Error") if isinstance(r, dict) else None) or "未知错误"
        if not results and errors:
            # 与 get_market_data 一致：全部失败不再返回"成功 + 空数据"
            return {"ErrorId": "-7", "Error": "所有股票行情获取失败", "Errors": errors}
        out = {"ErrorId": "0", "Data": {"dates": _extract_dates(results), "data": results}}
        if errors:
            out["Errors"] = errors
        return out

    # get_sector_list
    if name == "get_sector_list":
        return _normalize_response(name, await pool.submit("get_sector_list",
                                   _pick_list_type(args, "listType")))

    # get_stock_list_in_sector
    if name == "get_stock_list_in_sector":
        return _normalize_response(name, await pool.submit("get_stock_list_in_sector",
                                  args.get("blockCode", ""),
                                  args.get("blockType", 0),
                                  _pick_list_type(args, "listType")))

    # get_stock_info
    if name == "get_stock_info":
        return _unwrap(await pool.submit("get_stock_info", args.get("stockCode", "")))

    # get_financial_data - type 1
    if name == "get_financial_data":
        return await pool.submit("get_financial_data",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", ""),
                                args.get("reportType", "announce_time"))

    # get_financial_data_by_date - type 2
    if name == "get_financial_data_by_date":
        return await pool.submit("get_financial_data_by_date",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("year", 0),
                                args.get("mmdd", 0))

    # get_gpjy_value - type 3
    if name == "get_gpjy_value":
        return await pool.submit("get_gpjy_value",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", ""))

    # get_gpjy_value_by_date - type 3 + year/mmdd
    if name == "get_gpjy_value_by_date":
        return await pool.submit("get_gpjy_value_by_date",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("year", 0),
                                args.get("mmdd", 0))

    # get_bkjy_value - type 5
    if name == "get_bkjy_value":
        return await pool.submit("get_bkjy_value",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", ""))

    # get_bkjy_value_by_date - type 5 + year/mmdd
    if name == "get_bkjy_value_by_date":
        return await pool.submit("get_bkjy_value_by_date",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("year", 0),
                                args.get("mmdd", 0))

    # get_scjy_value - type 7
    if name == "get_scjy_value":
        return _strip_run_id(await pool.submit("get_scjy_value",
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", "")))

    # get_scjy_value_by_date - type 8
    if name == "get_scjy_value_by_date":
        return _strip_run_id(await pool.submit("get_scjy_value_by_date",
                                args.get("fieldList", []),
                                args.get("year", 0),
                                args.get("mmdd", 0)))

    # get_gp_one_data - type 9
    if name == "get_gp_one_data":
        return await pool.submit("get_gp_one_data",
                                args.get("stockList", []),
                                args.get("fieldList", []))

    # get_cb_info（官方对应 get_kzz_info：返回一条扁平记录）
    if name == "get_cb_info":
        return _shape_cb_info(await pool.submit("get_cb_info", args.get("stockCode", "")),
                              args.get("fieldList", []))

    # get_ipo_info
    if name == "get_ipo_info":
        ipo_type, type_err = _int_arg(args, "ipoType", 0)
        if type_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": type_err}
        ipo_date, date_err = _int_arg(args, "ipoDate", 0)
        if date_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": date_err}
        return _shape_ipo_info(await pool.submit("get_ipo_info", ipo_type, ipo_date))

    # get_more_info
    if name == "get_more_info":
        result = await pool.submit("get_more_info", args.get("stockCode", ""))
        return _filter_value_fields(result, args.get("fieldList", []))

    # send_user_block - 新版 TQ DLL 走 SetMsgToMain（type=1, modify_type=0）
    if name == "send_user_block":
        stocks = args.get("stocks", [])
        block_code = args.get("blockCode", "")
        show = args.get("show", False)
        return _msg_to_error(await pool.submit("send_user_block",
                                  list(stocks or []),
                                  block_code,
                                  bool(show)))

    # send_message
    if name == "send_message":
        return _msg_to_error(await pool.submit("send_message", args.get("message", "")))

    # create_sector - UserBlockControl op_type=1
    if name == "create_sector":
        return _msg_to_error(await pool.submit("user_block_control",
                                  1,  # op_type
                                  args.get("blockCode", ""),
                                  args.get("blockName", "")))

    # delete_sector - UserBlockControl op_type=2
    if name == "delete_sector":
        return _msg_to_error(await pool.submit("user_block_control", 2, args.get("blockCode", ""), "none"))

    # rename_sector - UserBlockControl op_type=3
    if name == "rename_sector":
        return _msg_to_error(await pool.submit("user_block_control",
                                  3,
                                  args.get("blockCode", ""),
                                  args.get("blockName", "")))

    # clear_sector - UserBlockControl op_type=4
    if name == "clear_sector":
        return _msg_to_error(await pool.submit("user_block_control", 4, args.get("blockCode", ""), "CLEAR"))

    # get_relation
    if name == "get_relation":
        return await pool.submit("get_relation", args.get("stockCode", ""))

    # get_user_sector - 用户自选板块列表
    if name == "get_user_sector":
        block_bond, bond_err = _int_arg(args, "blockBond", 0)
        if bond_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": bond_err}
        return _shape_user_sector(await pool.submit("get_user_block", block_bond))

    # del_user_block - 从自选板块里删除成份股（modify_type=1）
    if name == "del_user_block":
        return _msg_to_error(await pool.submit("del_user_block",
                                  list(args.get("stocks", []) or []),
                                  args.get("blockCode", ""),
                                  bool(args.get("show", False))))

    # get_gb_info_by_date - 按日期区间取股本变动
    if name == "get_gb_info_by_date":
        stock_code = args.get("stockCode", "")
        if not stock_code:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockCode 不能为空"}
        return await pool.submit("get_gb_info_by_date",
                                  stock_code,
                                  args.get("startDate", ""),
                                  args.get("endDate", ""))

    # get_market_snapshot_batch / get_stock_info_batch / get_more_info_batch
    # / get_kzz_info_batch / get_stock_mark
    if name in ("get_market_snapshot_batch", "get_stock_info_batch", "get_more_info_batch",
                "get_kzz_info_batch", "get_stock_mark"):
        stock_list = list(args.get("stockList", []) or [])
        if not stock_list:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockList 不能为空"}
        return _shape_batch(await pool.submit(name, stock_list),
                            args.get("fieldList", []))

    # get_sector_list_ds - 扩展市场板块代码列表
    if name == "get_sector_list_ds":
        list_type, type_err = _int_arg(args, "listType", 0)
        if type_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": type_err}
        return _unwrap(await pool.submit("get_sector_list_ds", list_type))

    # get_pricevol - 批量取价格与成交量
    if name == "get_pricevol":
        stock_list = list(args.get("stockList", []) or [])
        if not stock_list:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockList 不能为空"}
        return _unwrap(await pool.submit("get_pricevol", stock_list))

    # get_zdt_data - 批量取涨跌停数据
    if name == "get_zdt_data":
        stock_list = list(args.get("stockList", []) or [])
        if not stock_list:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockList 不能为空"}
        return _unwrap(await pool.submit("get_zdt_data", stock_list))

    # get_exday_data - 日线统计数据
    if name == "get_exday_data":
        stock_code = args.get("stockCode", "")
        if not stock_code:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockCode 不能为空"}
        count, count_err = _int_arg(args, "count", 1)
        if count_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": count_err}
        return _unwrap(await pool.submit("get_exday_data", stock_code, count))

    # get_exday_data_by_date - 按日期区间取日线统计数据
    if name == "get_exday_data_by_date":
        stock_code = args.get("stockCode", "")
        if not stock_code:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockCode 不能为空"}
        return _unwrap(await pool.submit("get_exday_data_by_date", stock_code,
                                          args.get("startDate", ""),
                                          args.get("endDate", "")))

    # get_mainwnd_info - 客户端主窗口信息
    if name == "get_mainwnd_info":
        return _unwrap(await pool.submit("get_mainwnd_info"))

    # set_mainwnd_gp - 设置主窗口股票
    if name == "set_mainwnd_gp":
        stock_code = args.get("stockCode", "")
        if not stock_code:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockCode 不能为空"}
        return _msg_to_error(await pool.submit("set_mainwnd_gp", stock_code))

    # send_file - 发送文件到客户端
    if name == "send_file":
        file_path = args.get("filePath", "")
        if not file_path:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "filePath 不能为空"}
        roots = getattr(pool.config, "send_file_roots", None)
        if roots:
            # 配置了白名单：只允许发白名单目录下的文件（默认不配置 = 不限制）
            path_err = _check_path_allowed(file_path, list(roots))
            if path_err:
                return {"ErrorId": ERR_INVALID_PARAM, "Error": path_err}
        return _msg_to_error(await pool.submit("send_file", file_path))

    # send_warn - 发送预警信息到客户端
    if name == "send_warn":
        stock_list = list(args.get("stockList", []) or [])
        if not stock_list:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockList 不能为空"}
        count, count_err = _int_arg(args, "count", 1)
        if count_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": count_err}
        if count <= 0:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "count 必须大于 0"}
        return _msg_to_error(await pool.submit("send_warn", stock_list,
                                               list(args.get("timeList", []) or []),
                                               list(args.get("priceList", []) or []),
                                               list(args.get("closeList", []) or []),
                                               list(args.get("volumList", []) or []),
                                               list(args.get("bsFlagList", []) or []),
                                               list(args.get("warnTypeList", []) or []),
                                               list(args.get("reasonList", []) or []),
                                               count))

    # send_bt_data - 发送回测数据到客户端
    if name == "send_bt_data":
        stock_code = args.get("stockCode", "")
        if not stock_code:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "stockCode 不能为空"}
        count, count_err = _int_arg(args, "count", 1)
        if count_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": count_err}
        if count <= 0:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "count 必须大于 0"}
        data_list = args.get("dataList", []) or []
        rows = [row if isinstance(row, list) else [row] for row in data_list]
        return _msg_to_error(await pool.submit("send_bt_data", stock_code,
                                               list(args.get("timeList", []) or []),
                                               rows, count))

    # formula_zb / formula_xg / formula_exp - 调用通达信公式
    # 公式数据设置状态保存在客户端连接里，而 worker 池是多连接的，
    # 所以"设置公式数据"和"计算公式"必须放在同一次调用里（见 wrapper.formula_run）。
    if name in ("formula_zb", "formula_xg", "formula_exp"):
        formula_type = {"formula_zb": 0, "formula_xg": 1, "formula_exp": 2}[name]
        count, count_err = _int_arg(args, "count", 20)
        if count_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": count_err}
        dividend_type, div_err = _int_arg(args, "dividendType", 1)
        if div_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": div_err}
        xsflag, xs_err = _int_arg(args, "xsflag", -1)
        if xs_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": xs_err}
        return await pool.submit("formula_run",
                                  formula_type,
                                  args.get("formulaName", ""),
                                  args.get("formulaArg", ""),
                                  xsflag,
                                  args.get("stockCode", ""),
                                  args.get("stockPeriod", "1d"),
                                  args.get("startTime", ""),
                                  args.get("endTime", ""),
                                  count,
                                  dividend_type,
                                  _timeout=300)

    # formula_get_all - 公式列表
    if name == "formula_get_all":
        formula_type, type_err = _int_arg(args, "formulaType", 0)
        if type_err:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": type_err}
        return await pool.submit("formula_get_all", formula_type, _timeout=300)

    # get_gb_info
    # 文档：count 不能小于 1，且 date_list 的有效数据个数须不小于 count。
    # 不校验时 DLL 会自己补数据（dateList 1 条 + count 2 → 返回 2 行），
    # 语义与文档不符，这里提前报错。
    if name == "get_gb_info":
        date_list = args.get("dateList", [])
        count = args.get("count", 1)
        try:
            count = int(count)
        except (TypeError, ValueError):
            return {"ErrorId": ERR_INVALID_PARAM, "Error": f"count 必须是整数：{count}"}
        if count < 1:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": f"count 不能小于 1（当前 {count}）"}
        if not isinstance(date_list, list) or not date_list:
            return {"ErrorId": ERR_INVALID_PARAM, "Error": "dateList 不能为空"}
        if len(date_list) < count:
            return {
                "ErrorId": ERR_INVALID_PARAM,
                "Error": f"dateList 的有效数据个数（{len(date_list)}）不能小于 count（{count}）",
            }
        return await pool.submit("get_gb_info",
                                  args.get("stockCode", ""),
                                  date_list,
                                  count)

    # refresh_cache
    # 官方签名 refresh_cache(market='AG', force=False)：market 指定刷新的市场，
    # force=True 时无视 10 分钟冷却期强制刷新。
    # 该 DLL 调用会弄崩进程，已隔离到一次性子进程里执行（见 refresh.py）
    if name == "refresh_cache":
        market = str(args.get("market", "AG") or "AG")
        force = bool(args.get("force", False))
        return _msg_to_error(await pool.submit("refresh_cache", market, force))

    # refresh_kline
    if name == "refresh_kline":
        period = args.get("period", "1d")
        if str(period).lower() not in VALID_KLINE_PERIODS:
            return {
                "ErrorId": "-5",
                "Error": f"周期格式错误：{period}（刷新K线仅支持 {', '.join(sorted(VALID_KLINE_PERIODS))}）",
            }
        return _msg_to_error(await pool.submit("refresh_kline",
                                  args.get("stockList", []),
                                  period))

    return {"ErrorId": "-1", "Error": f"Unknown tool: {name}"}


async def handle_health(request):
    pool: PoolManager = request.app["pool"]
    alive = sum(1 for info in pool.workers.values() if info.process.is_alive())
    return web.json_response({
        "status": "ok" if pool._running else "stopped",
        "version": __version__,
        "workers": len(pool.workers),
        "alive_workers": alive,
        "running": pool._running
    })


@web.middleware
async def access_log_middleware(request, handler):
    logger = request.app.get("logger", logging.getLogger("tdx"))
    connections = request.app.get("_connected_peers", {})

    # 从传输层取客户端地址（兼容 aiohttp 所有版本）
    peer = "unknown"
    try:
        conn = getattr(request, "_connection", None) or getattr(request, "connection", None)
        if conn is not None:
            transport = getattr(conn, "transport", None) or getattr(conn, "_transport", None)
            if transport:
                info = transport.get_extra_info("peername")
                if info:
                    peer = f"{info[0]}:{info[1]}"
    except Exception:
        pass
    if peer == "unknown":
        peer = request.headers.get("X-Forwarded-For") or request.headers.get("Host", "unknown")

    if peer not in connections:
        logger.info("客户端连接: %s", peer)
    connections[peer] = time.time()

    logger.debug("[%s] %s %s", peer, request.method, request.path)
    return await handler(request)


async def handle_mcp_get(request):
    """处理 MCP Streamable HTTP 的 SSE 握手请求"""
    logger = request.app.get("logger", logging.getLogger("tdx"))
    logger.info("MCP SSE 握手请求")
    return web.json_response({"jsonrpc": "2.0", "error": {"code": -32000, "message": "SSE not implemented, use POST"}}, status=400)


async def init_app(config: Config, pool: PoolManager, logger):
    app = web.Application(middlewares=[access_log_middleware])
    app["config"] = config
    app["pool"] = pool
    app["logger"] = logger
    app["_connected_peers"] = {}

    app.router.add_post("/mcp", handle_mcp)
    app.router.add_get("/mcp", handle_mcp_get)
    app.router.add_get("/health", handle_health)

    return app


async def _client_ready(monitor) -> bool:
    """客户端是否已就绪：进程在运行，且没有待完成的 GUI 登录。

    注意：判据是"没有待处理的登录"而不是"登录成功过"——客户端可能早就由用户
    登录好了，此时本进程内从未执行过登录，用 succeeded 判断会永远等不到。
    """
    if monitor is None:
        return True
    if not await monitor.is_running_cached():
        return False
    helper = monitor.login_helper
    if helper is not None and helper.pending:
        return False
    return True


async def _bootstrap_pool(pool, monitor, wait_timeout: float = 300.0):
    """E: 等待客户端就绪后再建立工作池。

    旧行为：服务器一启动就建池，而客户端此时通常还没启动/没登录，
    worker 初始化必然失败一次，随后健康检查再重建一次（并打断在途请求）。
    新行为：先等客户端就绪，再用 reinitialize() 建池（内部带探针校验）。

    注意："客户端进程在跑"≠"TQ 可以连接"——通达信启动后 DLL 握手可能还要
    几十秒（实测约 90s）。因此建池不是一次性的：失败后按退避间隔重试，
    直到探针通过或超过总期限，避免留下一个"进程活着但服务已死"的池。
    """
    logger = logging.getLogger("tdx")
    deadline = time.time() + wait_timeout
    try:
        while time.time() < deadline:
            if await _client_ready(monitor):
                break
            await asyncio.sleep(3)
        else:
            logger.warning("等待 TdxW.exe 客户端就绪超时（%.0fs），仍尝试建立工作池", wait_timeout)

        # 建池阶段独立计时：等客户端可能已经耗掉大部分 wait_timeout
        build_deadline = time.time() + wait_timeout
        attempt = 0
        while True:
            attempt += 1
            ok = await pool.reinitialize()
            if ok:
                logger.info("TQ 工作池已就绪（探针通过）")
                break
            if time.time() >= build_deadline:
                logger.error(
                    "TQ 工作池建立失败，已重试 %d 次且超过 %.0fs 期限，等待健康检查或监控流程重试",
                    attempt, wait_timeout,
                )
                break
            delay = min(5.0 * attempt, 20.0)
            logger.warning(
                "TQ 工作池尚未就绪（第 %d 次尝试失败），%.0fs 后重试（客户端可能仍在初始化）",
                attempt, delay,
            )
            await asyncio.sleep(delay)
        pool._bootstrap_done = True
    except asyncio.CancelledError:
        raise
    except Exception as e:
        pool._bootstrap_done = True
        logger.error("建立工作池时发生异常: %s", e)


def _build_arg_parser():
    """构造命令行解析器（单独抽出来便于用例直接验证 CLI 契约）。"""
    import argparse
    parser = argparse.ArgumentParser(description="TDX MCP Server")
    parser.add_argument("--http", action="store_true", help="启用 HTTP 模式")
    parser.add_argument("--port", type=int, nargs="+", default=[3100], help="端口（可指定多个，如 3100 3101）")
    parser.add_argument("--dll-path", type=str, default="", help="TQ DLL 路径")
    # 默认只监听本机（服务默认没有鉴权）；对外提供服务时显式指定 0.0.0.0
    parser.add_argument("--host", type=str, default=None,
                        help="监听地址（默认 127.0.0.1；对外提供服务用 0.0.0.0）")
    # 服务未启动时也能查版本：argparse 直接打印并退出（exit code 0），
    # 不碰 DLL / 不建池，纯本地动作。
    parser.add_argument("--version", action="version", version=f"tdx-mcp {__version__}")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARN", "ERROR"])
    return parser


def _apply_cli_overrides(config: Config, args) -> Config:
    """把命令行参数覆盖到配置上（命令行 > 环境变量 > 默认值）。

    单独抽出来便于用例直接验证 CLI 契约，不必真的起服务。
    """
    config.ports = args.port
    config.log_level = args.log_level
    if args.host:
        # 命令行优先于环境变量（与 --dll-path 的优先级一致）
        config.host = args.host.strip() or config.host
    if args.dll_path:
        config.dll_path = args.dll_path
        # Derive tdxw_path from dll_path (dll is in PYPlugins/, tdxw is one level up)
        config.tdxw_path = str(Path(args.dll_path).parent.parent / "TdxW.exe")
    return config


async def main():
    parser = _build_arg_parser()
    args = parser.parse_args()

    logger = setup_logging(args.log_level)
    config = _apply_cli_overrides(Config.from_env(), args)

    logger.info(f"TDX MCP Server 启动 (ports={config.ports}, host={config.host})")

    # 安全提示：默认没有认证、默认只监听本机 —— 绑到所有网卡时等于
    # "谁能连上就能用全部工具"，所以对外监听时必须提醒。
    if not config.auth_token and not _is_loopback(config.host):
        logger.warning(
            "安全提示：未配置 MCP_AUTH_TOKEN，且监听 %s（外部可达）；"
            "任何能连到该端口的人都可调用全部工具（含 send_file 发送本机文件）。"
            "生产环境请设置 MCP_AUTH_TOKEN 或改绑 127.0.0.1。",
            config.host,
        )
    if config.send_file_roots:
        logger.info("send_file 路径白名单: %s", "; ".join(config.send_file_roots))
    else:
        logger.warning(
            "send_file 未配置路径白名单（TDX_SEND_FILE_ROOTS），任意本机文件都可能被发送"
        )

    pool = PoolManager(config)

    # 先启动 HTTP 服务器，再初始化工作进程（后台）
    app = await init_app(config, pool, logger)
    runner = web.AppRunner(app)
    await runner.setup()
    sites = []
    for p in config.ports:
        site = web.TCPSite(runner, config.host, p)
        await site.start()
        sites.append(site)
        logger.info(f"服务运行在 http://{config.host}:{p}")

    # 监控 tdxw.exe（仅在路径存在时启用）
    monitor = None
    if config.tdxw_path:
        monitor = TdxMonitor(config.tdxw_path, pool)

        # 构建 GUI 登录辅助模块（仅在配置了凭据时生效）
        if config.tdxw_username:
            login_helper = TdxLoginHelper(
                username=config.tdxw_username,
                password=config.tdxw_password,
                login_method=config.tdxw_login_method,
                coordinate_overrides=config.tdxw_coordinate_overrides(),
            )
            monitor.login_helper = login_helper
            logger.info(
                "tdxw GUI 登录已启用（用户: %s, 方法: %s）",
                config.tdxw_username, config.tdxw_login_method,
            )

        await monitor.start()
        logger.info("tdxw.exe 监控已启用: %s", config.tdxw_path)

    # 后台初始化工作进程池，不阻塞服务器
    # E: 等客户端就绪后再建池，避免"池先起、客户端未登录"的启动竞态
    bootstrap_task = asyncio.create_task(_bootstrap_pool(pool, monitor))

    # Keep-alive 健康检查（每 30s 调用 get_trading_calendar 验证 TQ 连接）
    health_check = HealthCheckLoop(pool, app.get("_connected_peers", {}), interval=30.0)
    health_check.monitor = monitor  # 探针+池重建均无效时，升级为重启客户端
    await health_check.start()
    logger.info("Keep-alive 健康检查已启用（间隔 30s）")

    try:
        await asyncio.Event().wait()
    finally:
        bootstrap_task.cancel()
        try:
            await bootstrap_task
        except (asyncio.CancelledError, Exception):
            pass
        if monitor:
            await monitor.stop()
        await health_check.stop()
        await pool.stop()


def cli():
    """控制台入口（同步包装）。

    `pyproject.toml` 的 `[project.scripts] tdx-mcp` 指向这里：entry point 是**同步**调用，
    直接指向 async 的 `main()` 会只返回一个协程、什么都不干（"coroutine was never awaited"）。
    """
    asyncio.run(main())


if __name__ == "__main__":
    cli()