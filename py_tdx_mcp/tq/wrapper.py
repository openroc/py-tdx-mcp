"""TQ DLL cffi 封装

新版 TPythClient.dll（通达信新客户端）改用 **JSON RPC** 协议：

====================  ==========================================================
导出                   签名
====================  ==========================================================
InitConnect           ``(json)`` —— 单参 JSON，含 path/dll_path/run_mode/
                      py_version/isReInit
GetTdxDataStr         ``(run_id, json, timeout)`` —— 通用查询
SetMsgToMain          ``(run_id, json, timeout)`` —— 客户端交互（消息/自选股/板块）
GetProDataInStr       ``(run_id, json, timeout)`` —— 专业数据（财务/经营/成交）
TdxFuncMain           ``(run_id, json, timeout)`` —— 通达信公式（公式列表/计算）
====================  ==========================================================

旧版按位置传参的导出（``GetHISDATsInStr`` / ``GetREPORTInStr`` /
``GetStockListInStr`` / …）在新版 DLL 下统一返回
``{"ErrorId":"7","Error":"server return none"}``，已全部改走 JSON RPC。

两个已知的新版 DLL 行为（实测）：

* ``CloseConnect`` 在**外部进程**调用时必定触发 0xC0000005 访问违例（官方
  ``tqcenter.py`` 只在客户端内进程里用），因此这里不再调用它，只清理连接文件。
* 专业数据（``GetProDataInStr``）的 ``type`` 必须是**整数**，写成字符串会被
  DLL 判为 ``{"ErrorId":"10","Error":"json has no id:..."}``。
"""
import cffi
import json
import os
import sys
import time
import random
from pathlib import Path
from typing import Any

_ffi = cffi.FFI()


def _add_dll_dir(dll_path: str):
    """将 DLL 所在目录加入 Windows DLL 搜索路径"""
    if sys.platform == 'win32':
        dll_dir = str(Path(dll_path).parent)
        if hasattr(os, 'add_dll_directory'):
            handle = os.add_dll_directory(dll_dir)
            handle.__enter__()
            global _dll_dir_handles
            if '_dll_dir_handles' not in globals():
                _dll_dir_handles = []
            _dll_dir_handles.append(handle)
        current_path = os.environ.get('PATH', '')
        if dll_dir not in current_path:
            os.environ['PATH'] = current_path + ';' + dll_dir

_ffi.cdef("""
    const char* InitConnect(const char* jsonStr);
    const char* GetTdxDataStr(int runId, const char* jsonStr, int timeout);
    const char* SetMsgToMain(int runId, const char* jsonStr, int timeout);
    const char* GetProDataInStr(int runId, const char* jsonStr, int timeout);
    const char* TdxFuncMain(int runId, const char* jsonStr, int timeout);
""")


def _b(s) -> bytes:
    return s.encode("utf-8") if isinstance(s, str) else s or b""

def _decode(raw: bytes) -> str:
    """解码 DLL 应答。

    新版 DLL 的多数接口返回 UTF-8，但**专业数据**（GetProDataInStr）返回的是
    GBK（代码页 936）。整段按 UTF-8 解会失败，必须回退到 GBK，否则专业数据
    相关的接口全部解析失败。
    """
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gbk", errors="replace")


def _s(b) -> str:
    # cffi returns char* as cdata, not bytes
    if isinstance(b, bytes):
        return _decode(b)
    # Handle cffi CData pointers
    try:
        raw = _ffi.string(b)
    except Exception:
        return str(b) if b else ""
    return _decode(raw)

def _parse(raw) -> dict:
    text = _s(raw)
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return {"ErrorId": "-1", "Error": f"Invalid: {text[:200] if text else 'empty'}"}
    # 新版 DLL 的少数成功应答不带 ErrorId（例如交易日历只回 {"Date":[...]}），
    # 补成成功，避免上层把正常应答当成失败。
    if isinstance(data, dict) and "ErrorId" not in data and "Error" not in data:
        data["ErrorId"] = "0"
    return data


#: 上游 ErrorId=20 的特殊语义：TQ 会话失效。
FATAL_ERROR_ID = "20"


class TqFatalError(RuntimeError):
    """上游返回 ErrorId=20：TQ 会话已失效，必须重建连接。

    官方 ``tqcenter.py::_json_loads_with_errorid_guard`` 命中后 close() 连接并
    ``SystemExit`` 终止整个程序。本服务是多 worker 常驻进程，整体自杀会连带
    打断其它 worker 的在途请求，因此映射为"当前 worker 关闭连接并退出，
    由池补一个新 worker"。
    """

    def __init__(self, message: str, error_id: str = FATAL_ERROR_ID):
        super().__init__(message)
        self.error_id = error_id
        self.message = message


def _check_fatal(data) -> None:
    """命中上游 ErrorId=20 → 抛 TqFatalError（与官方同语义）。

    官方在三个解析点拦截：首页、续页、分页合并后的业务数据
    （``tqcenter.py`` 482/519/521）；初始化不走拦截器（884-900 原始 json.loads）。
    """
    if not isinstance(data, dict):
        return
    if str(data.get("ErrorId", "")) != FATAL_ERROR_ID:
        return
    err_msg = data.get("Error") or data.get("Msg") or "ErrorId=20"
    raise TqFatalError(f"TQ接口返回ErrorId=20: {err_msg}")


class TqWrapper:
    def __init__(self, dll_path: str, connection_path: str = "", conn_filename: str = ""):
        self.dll_path = dll_path
        # connection_path is the TdxW directory where connection files are created
        self.connection_dir = connection_path or str(Path(dll_path).parent.parent)
        self.conn_filename = conn_filename
        self._conn_file = None
        self._lib = None
        self._run_id = None
        self._run_mode = -1
        # DLL 用这个数字判断宿主 Python 版本（官方 tqcenter.py：主版本+次版本拼接）
        self._py_version = int(f"{sys.version_info.major}{sys.version_info.minor}")

    def _create_conn_file(self) -> str:
        """创建连接文件"""
        if self.conn_filename:
            filename = self.conn_filename
        else:
            ts = int(time.time() * 1000)
            rand = random.randint(100000, 999999)
            pid = os.getpid()
            filename = f"tms_remote_{ts}_{pid}_{rand}.py"
        path = os.path.join(self.connection_dir, filename)
        with open(path, 'w') as f:
            f.write('')
        self._conn_file = path
        return path

    def _cleanup_conn_file(self):
        """删除连接文件"""
        if self._conn_file and os.path.exists(self._conn_file):
            try:
                os.unlink(self._conn_file)
            except OSError:
                pass
            self._conn_file = None

    def load(self):
        if self._lib is not None:
            return
        _add_dll_dir(self.dll_path)
        self._lib = _ffi.dlopen(self.dll_path)

    def initialize(self) -> dict:
        self.load()
        self._create_conn_file()
        request = {
            "path": self._conn_file,
            "dll_path": self.dll_path,
            "run_mode": self._run_mode,
            "py_version": self._py_version,
            "isReInit": False,
        }
        result = self._lib.InitConnect(_b(json.dumps(request, ensure_ascii=False)))
        data = _parse(result)
        if data.get("ErrorId") == "0" or data.get("ErrorId") == "12":
            self._run_id = int(data.get("run_id", "-1"))
        else:
            self._run_id = -1
        return data

    def close(self):
        # 新版 DLL 的 CloseConnect 在外部进程调用必定 0xC0000005 崩溃，
        # 因此只清理连接文件，不发关闭请求。
        self._run_id = None
        self._cleanup_conn_file()

    def reinitialize(self) -> dict:
        try:
            self.close()
        except Exception:
            pass
        self._cleanup_conn_file()
        self._create_conn_file()
        return self.initialize()

    # ======== JSON RPC ========

    def _call(self, func, payload: dict, timeout: int) -> dict:
        """调用 DLL 导出函数，并按游标拼接传输分页（TPythPaged）。

        新版 DLL 在应答过大时会返回传输分页信封
        ``{"TPythPaged": true, "page_token": ..., "page_data": "<json 片段>", ...}``，
        需要用 ``_tpyth_page_token`` / ``_tpyth_page_offset`` 继续取下一段，
        再把各段拼起来解析（与官方 tqcenter.py 的 ``_call_rpc_json_paged`` 一致）。
        """
        body = dict(payload)
        body["id"] = self._run_id
        result = func(self._run_id, _b(json.dumps(body, ensure_ascii=False)), timeout)
        data = _parse(result)
        # 拦截点 1（官方 tqcenter.py:482）：首段应答
        _check_fatal(data)
        if not isinstance(data, dict) or not data.get("TPythPaged"):
            return data
        token = data.get("page_token", "")
        if not token:
            return data
        chunks = []
        while True:
            chunks.append(data.get("page_data", "") or "")
            if not data.get("has_more"):
                break
            next_offset = data.get("next_page_offset")
            if next_offset is None:
                break
            page_req = {
                "id": self._run_id,
                "_tpyth_page_token": token,
                "_tpyth_page_offset": str(next_offset),
            }
            result = func(self._run_id, _b(json.dumps(page_req, ensure_ascii=False)), timeout)
            data = _parse(result)
            # 拦截点 2（官方 tqcenter.py:519）：续段应答
            _check_fatal(data)
        try:
            merged = json.loads("".join(chunks))
        except Exception:
            return {"ErrorId": "-1", "Error": "分页数据拼接失败"}
        # 拦截点 3（官方 tqcenter.py:521）：拼接后的业务应答
        _check_fatal(merged)
        if isinstance(merged, dict):
            merged.setdefault("ErrorId", "0")
        return merged

    def _rpc(self, payload: dict, timeout: int) -> dict:
        """通用查询（GetTdxDataStr）"""
        return self._call(self._lib.GetTdxDataStr, payload, timeout)

    def _rpc_msg(self, payload: dict, timeout: int) -> dict:
        """客户端交互（SetMsgToMain）：消息、自选股、自定义板块"""
        return self._call(self._lib.SetMsgToMain, payload, timeout)

    def _rpc_pro(self, payload: dict, timeout: int) -> dict:
        """专业数据（GetProDataInStr）：财务/经营/成交数据"""
        return self._call(self._lib.GetProDataInStr, payload, timeout)

    def _rpc_func(self, payload: dict, timeout: int) -> dict:
        """通达信公式（GetTdxDataStr 之外的 TdxFuncMain 导出）"""
        return self._call(self._lib.TdxFuncMain, payload, timeout)

    @staticmethod
    def _convert_time(t: str) -> str:
        if not t:
            return ''
        text = str(t).strip()
        if len(text) == 8 and text.isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]} 00:00:00"
        if len(text) >= 14 and text.isdigit():
            text = text[:14]
            return f"{text[:4]}-{text[4:6]}-{text[6:8]} {text[8:10]}:{text[10:12]}:{text[12:14]}"
        # 已经带分隔符的格式：补足到 YYYY-MM-DD HH:MM:SS
        if len(text) == 10:
            return f"{text} 00:00:00"
        if len(text) == 16:
            return f"{text}:00"
        return text

    @staticmethod
    def _restore_suffix(code: str) -> str:
        suffix_map = {'.1': '.SH', '.0': '.SZ', '.2': '.BJ'}
        for old, new in suffix_map.items():
            if code.endswith(old):
                return code[:-len(old)] + new
        return code

    @staticmethod
    def _normalize_dividend(dividend_type) -> str:
        """复权类型统一成字符串（none/front/back），DLL 按字符串解析。"""
        if isinstance(dividend_type, str):
            text = dividend_type.strip().lower()
            return text if text in ("none", "front", "back") else "none"
        # 兼容旧版的整数写法（none=10, front=1, back=2）
        return {10: "none", 1: "front", 2: "back"}.get(dividend_type, "none")

    # ======== 行情 ========

    def get_stock_list(self, market: str, list_type: int = 0, timeout: int = 60000) -> dict:
        return self._rpc({"type": 0, "market": market, "list_type": list_type}, timeout)

    def get_market_data(self, code: str, start_time: str, end_time: str, period: str,
                        dividend_type: Any = "none", count: int = -1, fill_data: Any = None,
                        timeout: int = 60000) -> dict:
        if not end_time:
            from datetime import datetime
            end_time = datetime.now().strftime("%Y%m%d%H%M%S")
        # count 模式下只用 end_time，忽略 start_time（与官方 tqcenter.py 一致）
        if count > 0:
            start_str = ''
            end_str = self._convert_time(end_time)
        else:
            start_str = self._convert_time(start_time)
            end_str = self._convert_time(end_time)
        payload = {
            "type": 1,
            "stock_list": [code],
            "start_time": start_str,
            "end_time": end_str,
            "period": period,
            "dividend_type": self._normalize_dividend(dividend_type),
            "count": count,
            "stock_page_index": 0,
            "stock_page_size": 100,
        }
        # fill_data：多只股票一起取K线时是否向后填充空缺（DLL 接受该键）
        if fill_data is not None:
            payload["fill_data"] = bool(fill_data)
        data = self._rpc(payload, timeout)
        # 用 str() 比较：ErrorId 可能是整数（ErrorId=2），按类型/字符串直接比
        # 会把整数 0 当成错误，把成功的调用误报成失败。
        if str(data.get("ErrorId", "0")) != "0":
            return data
        # 单只股票的失败被 DLL 放在 Error 字典里，顶层 ErrorId 仍是 "0"
        # （实测非法代码 → {"ErrorId":"0","Value":null,"Error":{"BADCODE1":"stock_code error:..."}}）。
        # 不挑出来的话，上层会把它当成"成功但没有数据"。
        stock_error = data.get("Error")
        if isinstance(stock_error, dict) and stock_error:
            msgs = "; ".join(f"{k}: {v}" for k, v in stock_error.items())
            return {"ErrorId": "2", "Error": msgs}
        # Value 是按股票代码索引的字典，取出本次请求那只股票的字段表
        value = data.get("Value")
        if isinstance(value, dict):
            inner = value.get(code)
            if isinstance(inner, dict):
                out = dict(inner)
                out.setdefault("ErrorId", "0")
                return out
        return data

    def get_market_snapshot(self, code: str, fieldList: list | None = None, timeout: int = 60000) -> dict:
        return self._rpc({"type": 3, "stock_code": code}, timeout)

    def get_trading_calendar(self, market: str, start_time: str, end_time: str,
                             count: int = -1, timeout: int = 10000) -> dict:
        return self._rpc({
            "type": 12,
            "market": market,
            "start_time": self._convert_time(start_time),
            "end_time": self._convert_time(end_time),
            "count": count,
        }, timeout)

    def get_divid_factors(self, code: str, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        return self._rpc({
            "type": 4,
            "stock_code": code,
            "start_time": self._convert_time(start_time),
            "end_time": self._convert_time(end_time),
        }, timeout)

    # ======== 板块 ========

    def get_sector_list(self, list_type: int = 0) -> dict:
        # 文档（get_sector_list.md）：本接口相当于 get_stock_list('10')，
        # 即"A股全部板块代码列表"，而不是客户端的自建板块列表。
        r = self._rpc({"type": 5, "market": 10, "list_type": list_type}, 5000)
        error_id = r.get("ErrorId")
        if error_id is not None and str(error_id) != "0":
            # DLL 报错（如客户端断开、无 L2 权限）必须原样透出：
            # 之前这里恒定返回 ErrorId:"0" + 空列表，会把故障伪装成"今天没有板块"。
            return {"ErrorId": str(error_id), "Error": r.get("Error", "")}
        sectors = r.get("Value", r.get("Data", []))
        if not isinstance(sectors, list):
            return {"ErrorId": "0", "Data": []}
        if list_type == 0:
            sectors = [self._restore_suffix(s) if isinstance(s, str) else s for s in sectors]
        return {"ErrorId": "0", "Data": sectors}

    def get_stock_list_in_sector(self, block_code: str, block_type: int = 0, list_type: int = 0) -> dict:
        if block_type == 1:
            block_code = "BKCODE." + block_code
        elif block_type == 2:
            block_code = "QH." + block_code
        r = self._rpc({
            "type": 6,
            "block_code": block_code,
            "block_type": block_type,
            "list_type": list_type,
        }, 5000)
        if list_type != 0:
            return r
        # list_type=0: 返回代码列表，需要把 .1/.0/.2 后缀还原为 .SH/.SZ/.BJ
        stocks = r.get("Value", r.get("Data"))
        if not isinstance(stocks, list):
            return r
        return {
            "ErrorId": r.get("ErrorId", "0"),
            "Value": [
                s.replace(".1", ".SH").replace(".0", ".SZ").replace(".2", ".BJ") if isinstance(s, str) else s
                for s in stocks
            ],
        }

    # ======== 个股信息 ========

    def get_stock_info(self, code: str, timeout: int = 10000) -> dict:
        return self._rpc({"type": 2, "stock_code": code}, timeout)

    def get_more_info(self, code: str, timeout: int = 10000) -> dict:
        return self._rpc({"type": 20, "stock_code": code}, timeout)

    def get_relation(self, code: str, timeout: int = 10000) -> dict:
        return self._rpc({"type": 23, "stock_code": code}, timeout)

    def get_cb_info(self, code: str, timeout: int = 60000) -> dict:
        """可转债基础信息（官方对应 get_kzz_info）"""
        return self._rpc({"type": 8, "stock_code": code}, timeout)

    def get_ipo_info(self, ipo_type: int, ipo_date: int, timeout: int = 10000) -> dict:
        return self._rpc({"type": 9, "ipo_type": ipo_type, "ipo_date": ipo_date}, timeout)

    def get_gb_info(self, stock_code: str, date_list: list | None = None, count: int = 1, timeout: int = 10000) -> dict:
        return self._rpc({
            "type": 21,
            "stock_code": stock_code,
            "date_list": date_list or [],
            "count": count,
            "gb_type": 0,
        }, timeout)

    def get_gb_info_by_date(self, stock_code: str, start_date: str, end_date: str,
                            timeout: int = 60000) -> dict:
        """按日期区间取股本变动（官方 get_gb_info_by_date，gb_type=1）。"""
        return self._rpc({
            "type": 21,
            "stock_code": stock_code,
            "start_date": self._convert_time(start_date),
            "end_date": self._convert_time(end_date),
            "gb_type": 1,
        }, timeout)

    # ======== 批量接口（官方 *_batch） ========

    def _batch(self, type_id: int, stock_list: list, timeout: int = 60000,
               use_msg: bool = False) -> dict:
        """批量查询：Value 是按股票代码索引的字典。

        客户端支持"股票池业务分页"（``stock_batch_start_index`` /
        ``has_more_stock_batch``），这里按官方 ``_call_stock_batch_json_all_pages``
        的做法把所有批次合并到一个 Value 里。

        ``ErrorId=19`` 是官方的"数据过大，无法完全返回"：合并已取到的部分后
        **停止翻页并保留 ErrorId=19**（官方 ``_call_stock_batch_json_all_pages``
        里对 19 的专门分支）。不保留的话，最后一页的 ErrorId 会把"数据被截断"
        盖成"成功"，调用方拿到一份不完整的数据却以为拿全了。
        """
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        call = self._rpc_msg if use_msg else self._rpc
        start = 0
        merged: dict = {}
        last: dict = {}
        while True:
            page = call({
                "type": type_id,
                "stock_list": list(stock_list),
                "stock_batch_start_index": start,
            }, timeout)
            last = page
            value = page.get("Value")
            if isinstance(value, dict):
                for code, record in value.items():
                    if isinstance(record, dict) and isinstance(merged.get(code), dict):
                        merged[code].update(record)
                    else:
                        merged[code] = record
            if not page.get("StockBatchPaged") or not page.get("has_more_stock_batch"):
                break
            error_id = str(page.get("ErrorId", "0") or "0")
            if error_id == "19":
                # 数据过大，无法完全返回：到这儿为止，已合并的部分保留
                break
            try:
                next_index = int(page.get("next_stock_batch_index"))
            except (TypeError, ValueError):
                break
            if next_index <= start:
                break
            start = next_index
        out = dict(last)
        out["Value"] = merged
        return out

    def get_market_snapshot_batch(self, stock_list: list, timeout: int = 60000) -> dict:
        return self._batch(27, stock_list, timeout)

    def get_stock_info_batch(self, stock_list: list, timeout: int = 60000) -> dict:
        return self._batch(28, stock_list, timeout)

    def get_more_info_batch(self, stock_list: list, timeout: int = 60000) -> dict:
        return self._batch(29, stock_list, timeout)

    def get_kzz_info_batch(self, stock_list: list, timeout: int = 60000) -> dict:
        """批量取可转债信息（官方 get_kzz_info_batch，type=30）。"""
        return self._batch(30, stock_list, timeout)

    def get_stock_mark(self, stock_list: list, timeout: int = 60000) -> dict:
        """股票标记（官方 get_stock_mark，SetMsgToMain type=18）。"""
        return self._batch(18, stock_list, timeout, use_msg=True)

    # ======== 官方有、之前没暴露的接口 ========

    def get_sector_list_ds(self, list_type: int = 0, timeout: int = 5000) -> dict:
        """扩展市场板块代码列表（官方 get_sector_list_ds，market=110）。"""
        return self._rpc({
            "type": 5,
            "market": 110,
            "list_type": int(list_type),
        }, timeout)

    def get_pricevol(self, stock_list: list, timeout: int = 60000) -> dict:
        """批量取价格与成交量（官方 get_pricevol，type=24）。"""
        return self._rpc({
            "type": 24,
            "stock_list": list(stock_list or []),
        }, timeout)

    def get_zdt_data(self, stock_list: list, timeout: int = 60000) -> dict:
        """批量取涨跌停数据（官方 get_zdt_data，type=26）。"""
        return self._rpc({
            "type": 26,
            "stock_list": list(stock_list or []),
        }, timeout)

    def get_exday_data(self, stock_code: str, count: int = 1, timeout: int = 60000) -> dict:
        """日线统计数据（官方 get_exday_data，type=25 request_type=1）。"""
        return self._rpc({
            "type": 25,
            "request_type": 1,
            "stock_code": stock_code,
            "count": int(count),
        }, timeout)

    def get_exday_data_by_date(self, stock_code: str, start_date: str, end_date: str,
                               timeout: int = 60000) -> dict:
        """按日期区间取日线统计数据（官方 get_exday_data_by_date，type=25 request_type=2）。"""
        return self._rpc({
            "type": 25,
            "stock_code": stock_code,
            "request_type": 2,
            "start_date": self._convert_time(start_date),
            "end_date": self._convert_time(end_date),
        }, timeout)

    def get_mainwnd_info(self, timeout: int = 60000) -> dict:
        """客户端主窗口信息（官方 get_mainwnd_info，type=31）。"""
        return self._rpc({"type": 31}, timeout)

    def set_mainwnd_gp(self, stock_code: str, timeout: int = 10000) -> dict:
        """设置主窗口股票（官方 set_mainwnd_gp，SetMsgToMain type=19）。"""
        return self._rpc_msg({"type": 19, "stock_code": stock_code}, timeout)

    def send_file(self, file_path: str, timeout: int = 5000) -> dict:
        """发送文件到客户端（官方 send_file，SetMsgToMain type=3）。"""
        return self._rpc_msg({"type": 3, "file_path": file_path}, timeout)

    def send_warn(self, stocks: list, time_list: list, price_list: list, close_list: list,
                  volum_list: list, bs_flag_list: list, warn_type_list: list,
                  reason_list: list, count: int = 1, timeout: int = 5000) -> dict:
        """发送预警信息到客户端（官方 send_warn，SetMsgToMain type=4）。"""
        return self._rpc_msg({
            "type": 4,
            "stock_list": list(stocks or []),
            "time_list": [self._convert_time(t) for t in (time_list or [])],
            "price_list": list(price_list or []),
            "close_list": list(close_list or []),
            "volum_list": list(volum_list or []),
            "bs_flag_list": list(bs_flag_list or []),
            "warn_type_list": list(warn_type_list or []),
            "reason_list": list(reason_list or []),
            "count": int(count),
        }, timeout)

    def send_bt_data(self, stock_code: str, time_list: list, data_list: list,
                     count: int = 1, timeout: int = 5000) -> dict:
        """发送回测数据到客户端（官方 send_bt_data，SetMsgToMain type=5）。"""
        return self._rpc_msg({
            "type": 5,
            "stock_code": stock_code,
            "time_list": [self._convert_time(t) for t in (time_list or [])],
            "data_list": [list(row or []) for row in (data_list or [])],
            "count": int(count),
        }, timeout)

    # ======== 专业数据（GetProDataInStr，type 必须是整数） ========

    def _prodata_multi(self, json_template: dict, stock_list: list, timeout: int = 10000):
        """逐只取专业数据，返回 ``(成功结果, 失败明细)``。

        失败**不再静默丢弃**：每只股票单独记下 ErrorId/Error，交给上层判断
        是"部分成功"还是"全部失败"（CLAUDE.md：Errors are never masked）。
        之前失败的那只直接从结果里消失，上层还恒定返回 ``ErrorId:"0"``，
        调用方无法区分"没数据"和"客户端挂了/代码非法"。
        """
        results = {}
        errors = {}
        for code in stock_list:
            payload = dict(json_template)
            payload["code"] = code
            r = self._rpc_pro(payload, timeout)
            error_id = r.get("ErrorId")
            if error_id is not None and str(error_id) != "0":
                errors[code] = r.get("Error") or f"ErrorId={error_id}"
                continue
            val = r.get("Value", r.get("Data"))
            results[code] = val if val is not None else {}
        return results, errors

    def _prodata_envelope(self, json_template: dict, stock_list: list, timeout: int = 10000) -> dict:
        """专业数据族的统一信封。

        - 全部成功：``{"ErrorId":"0","Data":{...}}``
        - 部分失败：``{"ErrorId":"0","Data":{...},"Errors":{代码: 原因}}``
        - 全部失败：``{"ErrorId":"-7","Error":"...","Errors":{...}}``
          （与 ``get_market_data`` 的既有约定一致，见 COMPARISON.md §3.6）
        """
        results, errors = self._prodata_multi(json_template, stock_list, timeout)
        out = {"ErrorId": "0", "Data": results}
        if errors:
            out["Errors"] = errors
            if not results:
                out["ErrorId"] = "-7"
                out["Error"] = "所有股票专业数据获取失败"
        return out

    def get_financial_data(self, stock_list: list, field_list: list, start_time: str, end_time: str,
                           report_type: str = "report_time", timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        if not end_time:
            from datetime import datetime
            end_time = datetime.now().strftime("%Y%m%d%H%M%S")
        tmpl = {"type": 1, "table_list": field_list,
                "start_time": self._convert_time(start_time),
                "end_time": self._convert_time(end_time), "report_type": report_type}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    def get_financial_data_by_date(self, stock_list: list, field_list: list, year: int, mmdd: int, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 2, "table_list": field_list, "year": int(year), "mmdd": int(mmdd)}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    def get_gpjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 3, "table_list": field_list,
                "start_time": self._convert_time(start_time),
                "end_time": self._convert_time(end_time)}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    def get_gpjy_value_by_date(self, stock_list: list, field_list: list, year: int = 0, mmdd: int = 0, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 4, "table_list": field_list, "year": int(year), "mmdd": int(mmdd)}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    def get_bkjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 5, "table_list": field_list,
                "start_time": self._convert_time(start_time),
                "end_time": self._convert_time(end_time)}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    def get_bkjy_value_by_date(self, stock_list: list, field_list: list, year: int = 0, mmdd: int = 0, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 6, "table_list": field_list, "year": int(year), "mmdd": int(mmdd)}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    def get_scjy_value(self, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        return self._rpc_pro({
            "type": 7,
            "code": "999999.SH",
            "table_list": field_list,
            "start_time": self._convert_time(start_time),
            "end_time": self._convert_time(end_time),
        }, timeout)

    def get_scjy_value_by_date(self, field_list: list, year: int, mmdd: int, timeout: int = 10000) -> dict:
        return self._rpc_pro({
            "type": 8,
            "code": "999999.SH",
            "table_list": field_list,
            "year": int(year),
            "mmdd": int(mmdd),
        }, timeout)

    def get_gp_one_data(self, stock_list: list, field_list: list, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 9, "table_list": field_list}
        return self._prodata_envelope(tmpl, stock_list, timeout)

    # ======== 客户端交互 ========

    def refresh_cache(self, market: str = "AG", force: bool = False, timeout: int = 60000) -> dict:
        """刷新行情缓存。

        官方签名 ``refresh_cache(market='AG', force=False)``；客户端按 market
        区分市场（'AG'=A股、'HK'=港股……），force=True 时无视 10 分钟冷却期。
        """
        return self._rpc({"type": 16, "market": market, "force": bool(force)}, timeout)

    def refresh_kline(self, codes: list[str], period: str, timeout: int = 60000) -> dict:
        return self._rpc({"type": 17, "stock_list": codes, "period": period}, timeout)

    def send_message(self, msg: str, timeout: int = 5000) -> dict:
        return self._rpc_msg({"type": 2, "msg_str": msg}, timeout)

    def send_user_block(self, stocks: list, block_code: str, show: bool = False,
                        timeout: int = 30000) -> dict:
        """客户端添加自选股（modify_type=0 添加，=1 删除）"""
        return self._user_block(stocks, block_code, show, modify_type=0, timeout=timeout)

    def del_user_block(self, stocks: list, block_code: str, show: bool = False,
                       timeout: int = 30000) -> dict:
        """客户端删除自选股（modify_type=1）"""
        return self._user_block(stocks, block_code, show, modify_type=1, timeout=timeout)

    def _user_block(self, stocks: list, block_code: str, show: bool, modify_type: int,
                    timeout: int = 30000) -> dict:
        return self._rpc_msg({
            "type": 1,
            "modify_type": modify_type,
            "block_code": block_code,
            "stock_list": list(stocks or []),
            "show": 1 if show else 0,
        }, timeout)

    def get_user_block(self, block_bond: int = 0, timeout: int = 10000) -> dict:
        """用户自选股板块列表（官方对应 get_user_sector）。"""
        payload = {"type": 19}
        if block_bond:
            payload["block_bond"] = int(block_bond)
        return self._rpc(payload, timeout)

    def user_block_control(self, op_type: int, block_code: str, block_name: str = "", timeout: int = 10000) -> dict:
        """自定义板块操作：op_type 1=创建 2=删除 3=重命名 4=清空"""
        type_map = {1: 11, 2: 12, 3: 13, 4: 14}
        payload = {"type": type_map.get(op_type, 11), "block_code": block_code}
        if op_type in (1, 3):
            payload["block_name"] = block_name
        return self._rpc_msg(payload, timeout)

    def create_sector(self, block_code: str, block_name: str, timeout: int = 10000) -> dict:
        return self.user_block_control(1, block_code, block_name, timeout)

    def delete_sector(self, block_code: str, timeout: int = 10000) -> dict:
        return self.user_block_control(2, block_code, "none", timeout)

    def rename_sector(self, block_code: str, new_name: str, timeout: int = 10000) -> dict:
        return self.user_block_control(3, block_code, new_name, timeout)

    def clear_sector(self, block_code: str, timeout: int = 10000) -> dict:
        return self.user_block_control(4, block_code, "CLEAR", timeout)

    # ======== 通达信公式（TdxFuncMain） ========

    def formula_set_data_info(self, stock_code: str = "", stock_period: str = "1d",
                              start_time: str = "", end_time: str = "", count: int = 0,
                              dividend_type: int = 0, timeout: int = 600000) -> dict:
        """设置公式用的K线数据（调用公式前必须先设置）。

        官方 ``formula_set_data_info``：count=0 且没给起止时间时按 -1（全部）处理。
        """
        if count > 24000:
            return {"ErrorId": "-1", "Error": "count 应小于 24000"}
        if count == 0:
            start_time = self._convert_time(start_time) if start_time else ""
            end_time = self._convert_time(end_time) if end_time else ""
            if not start_time and not end_time:
                count = -1
        if count < -2:
            count = -2
        return self._rpc_func({
            "type": 1,
            "stock_code": stock_code,
            "stock_period": stock_period,
            "start_time": start_time,
            "end_time": end_time,
            "count": count,
            "dividend_type": int(dividend_type),
        }, timeout)

    def formula_get_data(self, timeout: int = 600000) -> dict:
        """取回当前公式设置里的K线数据。"""
        return self._rpc_func({"type": 2}, timeout)

    @staticmethod
    def _formula_args(formula_arg) -> list:
        """公式参数：逗号分隔的纯数字字符串，最多 16 个（官方 process_tdx_formula_arg）。"""
        if formula_arg is None:
            return []
        if isinstance(formula_arg, (list, tuple)):
            items = list(formula_arg)
        else:
            items = str(formula_arg).split(",")
        out = []
        for item in items[:16]:
            text = str(item).strip()
            if not text:
                out.append(None)
                continue
            try:
                out.append(float(text))
            except ValueError:
                raise ValueError(f"公式参数 '{item}' 不是有效的数字")
        return out

    def formula_calc(self, formula_type: int, formula_name: str, formula_arg: str = "",
                     xsflag: int = -1, timeout: int = 600000) -> dict:
        """调用公式计算：formula_type 0=技术指标 1=条件选股 2=专家系统。"""
        return self._rpc_func({
            "type": 3,
            "formula_type": int(formula_type),
            "formula_name": formula_name,
            "formula_arg": self._formula_args(formula_arg),
            "xsflag": int(xsflag),
        }, timeout)

    def formula_get_all(self, formula_type: int = 0, timeout: int = 600000) -> dict:
        """公式列表：formula_type 0=技术指标 1=条件选股 2=专家系统。"""
        return self._rpc_func({"type": 5, "formula_type": int(formula_type)}, timeout)

    def formula_run(self, formula_type: int, formula_name: str, formula_arg: str = "",
                    xsflag: int = -1, stock_code: str = "", stock_period: str = "1d",
                    start_time: str = "", end_time: str = "", count: int = 20,
                    dividend_type: int = 1, timeout: int = 600000) -> dict:
        """设置公式数据并调用公式（两步在同一条连接上完成）。

        公式的数据设置保存在客户端的**连接**里：先 ``formula_set_data_info``
        再 ``formula_calc``，两步之间必须用同一个 run_id，否则客户端报
        ``no find formula setting``。本项目是多 worker 的连接池，所以这两步
        必须放在同一个 worker 调用里完成。
        """
        setup = self.formula_set_data_info(stock_code=stock_code,
                                           stock_period=stock_period,
                                           start_time=start_time,
                                           end_time=end_time,
                                           count=count,
                                           dividend_type=dividend_type,
                                           timeout=timeout)
        if str(setup.get("ErrorId", "0")) != "0":
            return setup
        calc = self.formula_calc(formula_type, formula_name, formula_arg, xsflag,
                                 timeout=timeout)
        if str(calc.get("ErrorId", "0")) != "0":
            return calc
        out = dict(calc)
        out.setdefault("ErrorId", "0")
        return out

    def health_check(self) -> bool:
        try:
            result = self.get_trading_calendar("SH", "", "")
            return result.get("ErrorId") == "0"
        except Exception:
            return False
