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
    except:
        return {"ErrorId": "-1", "Error": f"Invalid: {text[:200] if text else 'empty'}"}
    # 新版 DLL 的少数成功应答不带 ErrorId（例如交易日历只回 {"Date":[...]}），
    # 补成成功，避免上层把正常应答当成失败。
    if isinstance(data, dict) and "ErrorId" not in data and "Error" not in data:
        data["ErrorId"] = "0"
    return data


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
            except:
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
        try:
            merged = json.loads("".join(chunks))
        except Exception:
            return {"ErrorId": "-1", "Error": "分页数据拼接失败"}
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
        if len(text) == 19:
            return text
        return text

    @staticmethod
    def _convert_suffix(code: str) -> str:
        suffix_map = {'.SZ': '.0', '.SH': '.1', '.BJ': '.2'}
        for old, new in suffix_map.items():
            if code.endswith(old):
                return code[:-len(old)] + new
        return code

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
        if data.get("ErrorId") != "0":
            return data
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

    # ======== 专业数据（GetProDataInStr，type 必须是整数） ========

    def _prodata_multi(self, json_template: dict, stock_list: list, timeout: int = 10000) -> dict:
        results = {}
        for code in stock_list:
            payload = dict(json_template)
            payload["code"] = code
            r = self._rpc_pro(payload, timeout)
            val = r.get("Value", r.get("Data"))
            if val is not None:
                results[code] = val
        return results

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
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_financial_data_by_date(self, stock_list: list, field_list: list, year: int, mmdd: int, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 2, "table_list": field_list, "year": int(year), "mmdd": int(mmdd)}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_gpjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 3, "table_list": field_list,
                "start_time": self._convert_time(start_time),
                "end_time": self._convert_time(end_time)}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_gpjy_value_by_date(self, stock_list: list, field_list: list, year: int = 0, mmdd: int = 0, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 4, "table_list": field_list, "year": int(year), "mmdd": int(mmdd)}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_bkjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 5, "table_list": field_list,
                "start_time": self._convert_time(start_time),
                "end_time": self._convert_time(end_time)}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_bkjy_value_by_date(self, stock_list: list, field_list: list, year: int = 0, mmdd: int = 0, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"type": 6, "table_list": field_list, "year": int(year), "mmdd": int(mmdd)}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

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
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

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
        return self._rpc_msg({
            "type": 1,
            "modify_type": 0,
            "block_code": block_code,
            "stock_list": list(stocks or []),
            "show": 1 if show else 0,
        }, timeout)

    def get_user_block(self, timeout: int = 10000) -> dict:
        """用户自选股板块列表（官方对应 get_user_sector）"""
        return self._rpc({"type": 19}, timeout)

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

    def health_check(self) -> bool:
        try:
            result = self.get_trading_calendar("SH", "", "")
            return result.get("ErrorId") == "0"
        except:
            return False
