"""主入口，aiohttp HTTP 服务器"""
import ssl_patch  # noqa: E402 修复 Windows 证书存储损坏问题

import asyncio
import json
import logging
from aiohttp import web

from pathlib import Path

from .config import Config
from .log import setup_logging
from .monitor import TdxMonitor
from .pool import PoolManager
from .tools import get_tools


class HealthCheckLoop:
    def __init__(self, pool: PoolManager, interval: float = 30.0):
        self.pool = pool
        self.interval = interval
        self._running = False
        self._task: asyncio.Task | None = None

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
        while self._running:
            try:
                await asyncio.sleep(self.interval)
            except asyncio.CancelledError:
                return
            try:
                if self.pool._monitor_restart_pending:
                    logging.getLogger("tdx").debug("Health check skipped: monitor restart in progress")
                    continue
                result = await self.pool.submit("get_trading_calendar", "SH", "", "", 5)
                if result.get("ErrorId") != "0":
                    logging.getLogger("tdx").warning("Health check failed (ErrorId=%s), reinitializing pool", result.get("ErrorId"))
                    await self.pool.reinitialize()
                elif not result.get("Date"):
                    logging.getLogger("tdx").warning("Health check returned empty Date, reinitializing pool")
                    await self.pool.reinitialize()
                else:
                    logging.getLogger("tdx").debug("Health check OK")
            except asyncio.CancelledError:
                return
            except Exception as e:
                logging.getLogger("tdx").warning("Health check exception: %s, reinitializing pool", e)
                await self.pool.reinitialize()


def _convert_stocks_to_str(stocks: list) -> str:
    """将股票代码列表转换为 'market#code|market#code' 格式"""
    suffix_map = {'SZ': '0', 'SH': '1', 'BJ': '2'}
    result = []
    for code in stocks:
        if '.' in code:
            code_part, suffix = code.rsplit('.', 1)
            market_num = suffix_map.get(suffix.upper(), suffix.upper())
            result.append(f"{market_num}#{code_part}")
    return "|".join(result)


def _normalize_response(name: str, result: dict) -> dict:
    """Normalize response to match Node server's toUnified + per-tool format."""
    if not isinstance(result, dict):
        return {"ErrorId": "0", "Data": result}
    if "ErrorId" not in result or not isinstance(result.get("ErrorId"), str) or not result["ErrorId"]:
        return {"ErrorId": "0", "Data": result}

    if name in ("get_stock_list", "get_stock_list_in_sector", "get_sector_list"):
        return {"ErrorId": "0", "Data": result.get("Value", result.get("Data", []))}

    if name in ("get_trading_calendar", "get_trading_dates"):
        return {"ErrorId": "0", "Data": result.get("Date", [])}

    return result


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

    try:
        body = await request.json()
    except:
        return web.json_response({"error": "Invalid JSON"}, status=400)

    method = body.get("method")
    msg_id = body.get("id")
    params = body.get("params", {})

    # MCP 初始化
    if method == "initialize":
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "tdx-mcp", "version": "0.1.0"}
            }
        })

    # 工具列表
    if method == "tools/list":
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": get_tools()}
        })

    # 工具调用 - 需要映射工具名到 TqWrapper 方法
    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments", {})

        try:
            result = await route_tool_call(pool, tool_name, arguments)
        except Exception as e:
            logger.error(f"Tool call error: {e}")
            result = {"ErrorId": "-1", "Error": str(e)}

        content = [{"type": "text", "text": json.dumps(result)}]
        return web.json_response({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"content": content}
        })

    return web.json_response({
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": "Method not found"}
    })


async def route_tool_call(pool: PoolManager, name: str, args: dict) -> dict:
    """将 MCP 工具调用路由到 TQ 方法"""
    # get_market_data
    if name == "get_market_data":
        stock_list = args.get("stockList", [])
        period = args.get("period", "1d")
        start_time = args.get("startTime", "")
        end_time = args.get("endTime", "")
        count = args.get("count", -1)
        dividend_type = args.get("dividendType", "none")
        fill_data = args.get("fillData", False)

        # dividend_type: none=10, front=1, back=2 (as per tqcenter.py)
        dt_map = {"none": 10, "front": 1, "back": 2}
        dt = dt_map.get(dividend_type, 0)

        results = {}
        for code in stock_list:
            r = await pool.submit("get_market_data", code, start_time, end_time, period, dt, count)
            if isinstance(r, dict) and r.get("ErrorId") == "0":
                results[code] = r
        return {"ErrorId": "0", "Data": results}

    # get_market_snapshot
    if name == "get_market_snapshot":
        result = await pool.submit("get_market_snapshot", args.get("stockCode", ""), args.get("fieldList", []))
        if not isinstance(result, dict):
            return {"ErrorId": "0", "Data": result}
        if "ErrorId" not in result or not isinstance(result.get("ErrorId"), str) or not result["ErrorId"]:
            return {"ErrorId": "0", "Data": result}
        return {"ErrorId": result.get("ErrorId", "0"), "Data": result.get("Value", result)}

    # get_market_updown_count - 聚合三大指数涨跌家数
    if name == "get_market_updown_count":
        indices = ["000001.SH", "399001.SZ", "899050.BJ"]
        labels = ["Shanghai", "Shenzhen", "Beijing"]
        snaps = []
        for code in indices:
            r = await pool.submit("get_market_snapshot", code, [])
            # pool.submit -> route_tool_call -> get_market_snapshot handler
            # returns {"ErrorId":"0","Data":{"ErrorId":"0","Value":{...}}}
            # So r["Data"]["Value"] is the inner snapshot dict with UpHome/DownHome
            snap_data = {}
            if isinstance(r, dict) and r.get("ErrorId") == "0":
                inner = r.get("Data", {})
                snap_data = inner.get("Value", inner) if isinstance(inner, dict) else inner
            snaps.append(snap_data)
        def to_val(snap: dict, field: str) -> int:
            if isinstance(snap, dict):
                return int(snap.get(field, 0) or 0)
            return 0
        result = {"ErrorId": "0"}
        total_up = 0
        total_down = 0
        for i, label in enumerate(labels):
            up = to_val(snaps[i], "UpHome")
            down = to_val(snaps[i], "DownHome")
            result[label] = {"upHome": up, "downHome": down}
            total_up += up
            total_down += down
        result["Total"] = {"upHome": total_up, "downHome": total_down}
        return result

    # get_stock_list
    if name == "get_stock_list":
        return _normalize_response(name, await pool.submit("get_stock_list", args.get("market", ""), args.get("list_type", 0)))

    # get_trading_calendar
    if name == "get_trading_calendar":
        return _normalize_response(name, await pool.submit("get_trading_calendar",
                                  args.get("market", ""),
                                  args.get("startTime", ""),
                                  args.get("endTime", "")))

    # get_trading_dates
    if name == "get_trading_dates":
        return _normalize_response(name, await pool.submit("get_trading_calendar",
                                  args.get("market", ""),
                                  args.get("startTime", ""),
                                  args.get("endTime", "")))

    # get_divid_factors
    if name == "get_divid_factors":
        return await pool.submit("get_divid_factors",
                                  args.get("stockCode", ""),
                                  args.get("startTime", ""),
                                  args.get("endTime", ""))

    # price_df
    if name == "price_df":
        stock_list = args.get("stockList", [])
        results = {}
        for code in stock_list:
            r = await pool.submit("get_market_data", code,
                                  args.get("startTime", ""),
                                  args.get("endTime", ""),
                                  args.get("period", "1d"))
            if isinstance(r, dict) and r.get("ErrorId") == "0":
                results[code] = r
        return {"ErrorId": "0", "Data": {"dates": [], "data": results}}

    # get_sector_list
    if name == "get_sector_list":
        return await pool.submit("get_sector_list", args.get("listType", 0))

    # get_stock_list_in_sector
    if name == "get_stock_list_in_sector":
        return _normalize_response(name, await pool.submit("get_stock_list_in_sector",
                                  args.get("blockCode", ""),
                                  args.get("blockType", 0),
                                  args.get("listType", 0)))

    # get_stock_info
    if name == "get_stock_info":
        return await pool.submit("get_stock_info", args.get("stockCode", ""))

    # get_financial_data - type 1
    if name == "get_financial_data":
        return await pool.submit("get_financial_data",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", ""),
                                args.get("reportType", "report_time"))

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

    # get_gpjy_value_by_date - type 3 + date field
    if name == "get_gpjy_value_by_date":
        y, md = args.get("year", 0), args.get("mmdd", 0)
        date_str = f"{y}{md:02d}" if (y or md) else ""
        return await pool.submit("get_gpjy_value_by_date",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                date_str)

    # get_bkjy_value - type 5
    if name == "get_bkjy_value":
        return await pool.submit("get_bkjy_value",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", ""))

    # get_bkjy_value_by_date - type 5 + date field
    if name == "get_bkjy_value_by_date":
        y, md = args.get("year", 0), args.get("mmdd", 0)
        date_str = f"{y}{md:02d}" if (y or md) else ""
        return await pool.submit("get_bkjy_value_by_date",
                                args.get("stockList", []),
                                args.get("fieldList", []),
                                date_str)

    # get_scjy_value - type 7
    if name == "get_scjy_value":
        return await pool.submit("get_scjy_value",
                                args.get("fieldList", []),
                                args.get("startTime", ""),
                                args.get("endTime", ""))

    # get_scjy_value_by_date - type 8
    if name == "get_scjy_value_by_date":
        return await pool.submit("get_scjy_value_by_date",
                                args.get("fieldList", []),
                                args.get("year", 0),
                                args.get("mmdd", 0))

    # get_gp_one_data - type 9
    if name == "get_gp_one_data":
        return await pool.submit("get_gp_one_data",
                                args.get("stockList", []),
                                args.get("fieldList", []))

    # get_cb_info
    if name == "get_cb_info":
        return await pool.submit("get_cb_info", args.get("stockCode", ""))

    # get_ipo_info
    if name == "get_ipo_info":
        return await pool.submit("get_ipo_info",
                                  args.get("ipoType", 0),
                                  args.get("ipoDate", 0))

    # get_more_info
    if name == "get_more_info":
        return await pool.submit("get_more_info", args.get("stockCode", ""))

    # send_user_block - uses SetResToMain with format: XG,block_code||stocks_str||show
    if name == "send_user_block":
        stocks = args.get("stocks", [])
        block_code = args.get("blockCode", "")
        show = args.get("show", False)
        # Convert stocks to market#code format
        stocks_str = _convert_stocks_to_str(stocks)
        data = f"XG,{block_code}||{stocks_str}||{'1' if show else '0'}"
        return await pool.submit("set_res_to_main", data)

    # send_message
    if name == "send_message":
        return await pool.submit("send_message", args.get("message", ""))

    # create_sector - UserBlockControl op_type=1
    if name == "create_sector":
        return await pool.submit("user_block_control",
                                  1,  # op_type
                                  args.get("blockCode", ""),
                                  args.get("blockName", ""))

    # delete_sector - UserBlockControl op_type=2
    if name == "delete_sector":
        return await pool.submit("user_block_control", 2, args.get("blockCode", ""), "none")

    # rename_sector - UserBlockControl op_type=3
    if name == "rename_sector":
        return await pool.submit("user_block_control",
                                  3,
                                  args.get("blockCode", ""),
                                  args.get("blockName", ""))

    # clear_sector - UserBlockControl op_type=4
    if name == "clear_sector":
        return await pool.submit("user_block_control", 4, args.get("blockCode", ""), "CLEAR")

    # get_relation
    if name == "get_relation":
        return await pool.submit("get_relation", args.get("stockCode", ""))

    # get_gb_info
    if name == "get_gb_info":
        return await pool.submit("get_gb_info",
                                  args.get("stockCode", ""),
                                  args.get("dateList", []),
                                  args.get("count", 1))

    # refresh_cache
    if name == "refresh_cache":
        return await pool.submit("refresh_cache")

    # refresh_kline
    if name == "refresh_kline":
        return await pool.submit("refresh_kline",
                                  args.get("stockList", []),
                                  args.get("period", "1d"))

    return {"ErrorId": "-1", "Error": f"Unknown tool: {name}"}


async def handle_health(request):
    pool: PoolManager = request.app["pool"]
    return web.json_response({
        "status": "ok" if pool._running else "stopped",
        "workers": len(pool.workers),
        "running": pool._running
    })


async def init_app(config: Config, pool: PoolManager, logger):
    app = web.Application()
    app["config"] = config
    app["pool"] = pool
    app["logger"] = logger

    app.router.add_post("/mcp", handle_mcp)
    app.router.add_get("/health", handle_health)

    return app


async def main():
    import argparse
    parser = argparse.ArgumentParser(description="TDX MCP Server")
    parser.add_argument("--http", action="store_true", help="启用 HTTP 模式")
    parser.add_argument("--port", type=int, nargs="+", default=[3100], help="端口（可指定多个，如 3100 3101）")
    parser.add_argument("--dll-path", type=str, default="", help="TQ DLL 路径")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARN", "ERROR"])
    args = parser.parse_args()

    logger = setup_logging(args.log_level)
    config = Config.from_env()
    config.ports = args.port
    if args.dll_path:
        config.dll_path = args.dll_path
        # Derive tdxw_path from dll_path (dll is in PYPlugins/, tdxw is one level up)
        config.tdxw_path = str(Path(args.dll_path).parent.parent / "TdxW.exe")

    logger.info(f"TDX MCP Server 启动 (ports={config.ports})")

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

    # 后台初始化工作进程池，不阻塞服务器
    asyncio.create_task(pool.start())

    # 监控 tdxw.exe（仅在路径存在时启用）
    monitor = None
    if config.tdxw_path:
        monitor = TdxMonitor(config.tdxw_path, pool)
        await monitor.start()
        logger.info("tdxw.exe 监控已启用: %s", config.tdxw_path)

    # Keep-alive 健康检查（每 30s 调用 get_trading_calendar 验证 TQ 连接）
    health_check = HealthCheckLoop(pool, interval=30.0)
    await health_check.start()
    logger.info("Keep-alive 健康检查已启用（间隔 30s）")

    try:
        await asyncio.Event().wait()
    finally:
        if monitor:
            await monitor.stop()
        await health_check.stop()
        await pool.stop()


if __name__ == "__main__":
    asyncio.run(main())