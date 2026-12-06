"""TQ DLL cffi 封装"""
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
    const char* InitConnect(const char* fileName, const char* dllPath, int runMode, int pythonVersion, int reInitialized);
    void CloseConnect(int runId, int runMode);
    const char* GetStockListInStr(int runId, const char* market, int timeout);
    const char* GetHISDATsInStr(int runId, const char* code, const char* startTime, const char* endTime,
                                const char* period, int dividendType, int count, int timeout);
    const char* GetREPORTInStr(int runId, const char* code, int timeout);
    const char* GetSTOCKInStr(int runId, const char* code, int timeout);
    const char* GetBlockListInStr(int runId, int timeout);
    const char* GetBlockStocksInStr(int runId, const char* blockCode, int listType, int timeout);
    const char* GetProDataInStr(int runId, const char* jsonStr, int timeout);
    const char* GetCWDATAInStr(int runId, const char* code, const char* startTime, const char* endTime, int timeout);
    const char* ReFreshCacheAll(int runId, int timeout);
    const char* ReFreshCacheKLine(int runId, const char* codes, const char* period, int timeout);
    const char* UserBlockControl(int runId, int type, const char* code, const char* name, int timeout);
    const char* GetCBINFOInStr(int runId, const char* code, int timeout);
    const char* GetMoreInfoInStr(int runId, const char* code, int timeout);
    const char* GetGbInfoInStr(int runId, const char* code, int timeout);
    const char* GetIPOINFOInStr(int runId, int type, int date, int timeout);
    const char* GetUserBlockInStr(int runId, int timeout);
    const char* GetGPBlockInStr(int runId, const char* code, int timeout);
    const char* GetTradeCalendarInStr(int runId, const char* market, const char* startTime, const char* endTime, int count, int timeout);
    const char* TdxFuncMain(int runId, int type, const char* jsonStr, int timeout);
    const char* ExecToTdx(int runId, const char* cmd, int timeout);
    const char* SetResToMain(int runId, int runMode, const char* data, int timeout);
""")


def _b(s) -> bytes:
    return s.encode("utf-8") if isinstance(s, str) else s or b""

def _s(b) -> str:
    # cffi returns char* as cdata, not bytes
    if isinstance(b, bytes):
        return b.decode("utf-8")
    # Handle cffi CData pointers
    try:
        return _ffi.string(b).decode("utf-8")
    except Exception:
        return str(b) if b else ""

def _parse(raw) -> dict:
    text = _s(raw)
    try:
        return json.loads(text)
    except:
        return {"ErrorId": "-1", "Error": f"Invalid: {text[:200] if text else 'empty'}"}


# 季报分界点（MMDD）
_QUARTER_ENDS = (331, 630, 930, 1231)


def _quarter_date(year: int, mmdd: int) -> str:
    """把 (year, mmdd) 转换为 YYYYMMDD 日期串。

    仅当 year > 0 且 mmdd 是季报分界点（331/630/930/1231）时能唯一确定一个日期；
    其余组合（最新一期、倒数第 N 期、向前推 N 年同期）无法用日期串表达，返回空串，
    由 DLL 按 year/mmdd 自行解释。
    """
    try:
        year = int(year)
        mmdd = int(mmdd)
    except (TypeError, ValueError):
        return ""
    if year > 0 and mmdd in _QUARTER_ENDS:
        return f"{year:04d}{mmdd:04d}"
    return ""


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
        result = self._lib.InitConnect(_b(self._conn_file), _b(self.dll_path), self._run_mode, 311, 0)
        data = _parse(result)
        if data.get("ErrorId") == "0" or data.get("ErrorId") == "12":
            self._run_id = int(data.get("run_id", "-1"))
        else:
            self._run_id = -1
        return data

    def close(self):
        if self._lib and self._run_id is not None:
            self._lib.CloseConnect(self._run_id, self._run_mode)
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

    def _call_no_retry(self, func) -> dict:
        result = func()
        return _parse(result)

    @staticmethod
    def _convert_time(t: str) -> str:
        if not t:
            return ''
        if len(t) == 8:
            return f"{t[:4]}-{t[4:6]}-{t[6:8]} 00:00:00"
        if len(t) >= 14:
            return f"{t[:4]}-{t[4:6]}-{t[6:8]} {t[8:10]}:{t[10:12]}:{t[12:14]}"
        return t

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

    def get_stock_list(self, market: str, list_type: int = 0) -> dict:
        return self._call_no_retry(lambda: self._lib.GetStockListInStr(self._run_id, _b(market), list_type))

    def get_market_data(self, code: str, start_time: str, end_time: str, period: str,
                        dividend_type: int = 0, count: int = -1, timeout: int = 60000) -> dict:
        start_str = self._convert_time(start_time)
        if not end_time:
            from datetime import datetime
            end_time = datetime.now().strftime("%Y%m%d%H%M%S")
        end_str = self._convert_time(end_time)
        return self._call_no_retry(lambda: self._lib.GetHISDATsInStr(
            self._run_id, _b(code), _b(start_str), _b(end_str), _b(period), dividend_type, count, timeout))

    def get_trading_calendar(self, market: str, start_time: str, end_time: str,
                             count: int = -1, timeout: int = 10000) -> dict:
        start_str = self._convert_time(start_time)
        end_str = self._convert_time(end_time)
        return self._call_no_retry(lambda: self._lib.GetTradeCalendarInStr(
            self._run_id, _b(market), _b(start_str), _b(end_str), count, timeout))

    def get_sector_list(self, list_type: int = 0) -> dict:
        # 文档（get_sector_list.md）：本接口相当于 get_stock_list('10')，
        # 即"A股全部板块代码列表"，而不是客户端的自建板块列表。
        r = self._call_no_retry(lambda: self._lib.GetStockListInStr(self._run_id, _b("10"), list_type))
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
        r = self._call_no_retry(lambda: self._lib.GetBlockStocksInStr(self._run_id, _b(block_code), list_type, 5000))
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

    def get_stock_info(self, code: str, timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetSTOCKInStr(self._run_id, _b(code), timeout))

    def get_market_snapshot(self, code: str, fieldList: list | None = None, timeout: int = 60000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetREPORTInStr(self._run_id, _b(code), timeout))

    def get_more_info(self, code: str, timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetMoreInfoInStr(self._run_id, _b(code), timeout))

    def get_relation(self, code: str, timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetGPBlockInStr(self._run_id, _b(code), timeout))

    def get_gb_info(self, stock_code: str, date_list: list | None = None, count: int = 1, timeout: int = 10000) -> dict:
        payload = {"stock_code": stock_code, "date_list": date_list or [], "count": count}
        json_str = json.dumps(payload, ensure_ascii=False)
        return self._call_no_retry(lambda: self._lib.GetGbInfoInStr(self._run_id, _b(json_str), timeout))

    def refresh_cache(self, timeout: int = 60000) -> dict:
        return self._call_no_retry(lambda: self._lib.ReFreshCacheAll(self._run_id, timeout))

    def refresh_kline(self, codes: list[str], period: str, timeout: int = 60000) -> dict:
        return self._call_no_retry(lambda: self._lib.ReFreshCacheKLine(self._run_id, _b(",".join(codes)), _b(period), timeout))

    def _prodata_multi(self, json_template: dict, stock_list: list, timeout: int = 10000) -> dict:
        results = {}
        for code in stock_list:
            payload = json_template.copy()
            payload["code"] = code
            json_str = json.dumps(payload, ensure_ascii=False)
            r = None
            for attempt in range(3):
                r = self._call_no_retry(lambda j=json_str: self._lib.GetProDataInStr(self._run_id, _b(j), timeout))
                if r.get("ErrorId") == "0":
                    break
            if r is not None:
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
        start_str = self._convert_time(start_time)
        end_str = self._convert_time(end_time)
        tmpl = {"id": self._run_id, "type": "1", "code": "",
                "table_list": field_list, "start_time": start_str, "end_time": end_str, "report_type": report_type}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_financial_data_by_date(self, stock_list: list, field_list: list, year: int, mmdd: int, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"id": self._run_id, "type": "2", "code": "",
                "table_list": field_list, "year": year, "mmdd": mmdd}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_gpjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        start_str = self._convert_time(start_time)
        end_str = self._convert_time(end_time)
        tmpl = {"id": self._run_id, "type": "3", "code": "",
                "table_list": field_list, "start_time": start_str, "end_time": end_str}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_gpjy_value_by_date(self, stock_list: list, field_list: list, year: int = 0, mmdd: int = 0, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"id": self._run_id, "type": "3", "code": "",
                "table_list": field_list, "year": year, "mmdd": mmdd}
        date = _quarter_date(year, mmdd)
        if date:
            tmpl["date"] = date
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_bkjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        start_str = self._convert_time(start_time)
        end_str = self._convert_time(end_time)
        tmpl = {"id": self._run_id, "type": "5", "code": "",
                "table_list": field_list, "start_time": start_str, "end_time": end_str}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_bkjy_value_by_date(self, stock_list: list, field_list: list, year: int = 0, mmdd: int = 0, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"id": self._run_id, "type": "5", "code": "",
                "table_list": field_list, "year": year, "mmdd": mmdd}
        date = _quarter_date(year, mmdd)
        if date:
            tmpl["date"] = date
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def get_scjy_value(self, field_list: list, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        start_str = self._convert_time(start_time)
        end_str = self._convert_time(end_time)
        payload = {
            "id": self._run_id, "type": "7", "code": "999999.SH",
            "table_list": field_list, "start_time": start_str, "end_time": end_str
        }
        json_str = json.dumps(payload, ensure_ascii=False)
        return self._call_no_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_scjy_value_by_date(self, field_list: list, year: int, mmdd: int, timeout: int = 10000) -> dict:
        payload = {
            "id": self._run_id, "type": "8", "code": "999999.SH",
            "table_list": field_list, "year": year, "mmdd": mmdd
        }
        json_str = json.dumps(payload, ensure_ascii=False)
        return self._call_no_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_gp_one_data(self, stock_list: list, field_list: list, timeout: int = 10000) -> dict:
        if not stock_list:
            return {"ErrorId": "-1", "Error": "stock_list is empty"}
        tmpl = {"id": self._run_id, "type": "9", "code": "", "table_list": field_list}
        results = self._prodata_multi(tmpl, stock_list, timeout)
        return {"ErrorId": "0", "Data": results}

    def send_user_block(self, stocks: list, block_code: str, block_name: str, op_type: int, timeout: int = 30) -> dict:
        stocks_str = ",".join(stocks) if stocks else ""
        return self._call_no_retry(lambda: self._lib.UserBlockControl(self._run_id, op_type, _b(stocks_str), _b(block_name), timeout))

    def send_message(self, msg: str, timeout: int = 5000) -> dict:
        return self._call_no_retry(lambda: self._lib.SetResToMain(self._run_id, self._run_mode, _b("MSG||" + msg), timeout))

    def get_cb_info(self, code: str, timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetCBINFOInStr(self._run_id, _b(code), timeout))

    def get_ipo_info(self, ipo_type: int, ipo_date: int, timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetIPOINFOInStr(self._run_id, ipo_type, ipo_date, timeout))

    def get_divid_factors(self, code: str, start_time: str, end_time: str, timeout: int = 10000) -> dict:
        start_str = self._convert_time(start_time)
        end_str = self._convert_time(end_time)
        return self._call_no_retry(lambda: self._lib.GetCWDATAInStr(
            self._run_id, _b(code), _b(start_str), _b(end_str), timeout))

    def get_user_block(self, timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.GetUserBlockInStr(self._run_id, timeout))

    def set_res_to_main(self, data: str, timeout: int = 30000) -> dict:
        return self._call_no_retry(lambda: self._lib.SetResToMain(self._run_id, self._run_mode, _b(data), timeout))

    def user_block_control(self, op_type: int, block_code: str, block_name: str = "", timeout: int = 10000) -> dict:
        return self._call_no_retry(lambda: self._lib.UserBlockControl(self._run_id, op_type, _b(block_code), _b(block_name), timeout))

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