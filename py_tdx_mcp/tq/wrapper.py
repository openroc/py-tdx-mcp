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
    const char* GetBlockStocksInStr(int runId, const char* blockCode, int timeout);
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


class TqWrapper:
    def __init__(self, dll_path: str, connection_path: str = ""):
        self.dll_path = dll_path
        # connection_path is the TdxW directory where connection files are created
        self.connection_dir = connection_path or str(Path(dll_path).parent.parent)
        self._conn_file = None
        self._lib = None
        self._run_id = None

    def _create_conn_file(self) -> str:
        """创建连接文件"""
        ts = int(time.time() * 1000)
        rand = random.randint(100000, 999999)
        pid = os.getpid()
        filename = f"tms_py_{ts}_{pid}_{rand}.py"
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
        conn_file = self._create_conn_file()
        # Keep connection file - don't delete it, TdxW.exe may access it during session
        result = self._lib.InitConnect(_b(conn_file), _b(self.dll_path), 1, 311, 0)
        data = _parse(result)
        if data.get("ErrorId") == "0" or data.get("ErrorId") == "12":
            self._run_id = int(data.get("run_id", "-1"))
        else:
            self._run_id = -1
        return data

    def close(self):
        if self._lib and self._run_id is not None:
            self._lib.CloseConnect(self._run_id, 1)
            self._run_id = None

    def _reinitialize(self) -> dict:
        """重新初始化连接"""
        if self._lib and self._run_id is not None:
            try:
                self._lib.CloseConnect(self._run_id, 1)
            except:
                pass
        self._run_id = None
        conn_file = self._create_conn_file()
        result = self._lib.InitConnect(_b(conn_file), _b(self.dll_path), 1, 311, 1)  # 1 = reInitialized
        data = _parse(result)
        if data.get("ErrorId") == "0" or data.get("ErrorId") == "12":
            self._run_id = int(data.get("run_id", "-1"))
        else:
            self._run_id = -1
        return data

    def _call_with_retry(self, func, *args) -> dict:
        """调用DLL函数，如果返回ErrorId 6/7则重试一次"""
        result = func(*args)
        data = _parse(result)
        if data.get("ErrorId") in ("6", "7"):
            self._reinitialize()
            if self._run_id and self._run_id > 0:
                result = func(*args)
                data = _parse(result)
        return data

    def get_stock_list(self, market: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetStockListInStr(self._run_id, _b(market), timeout))

    def get_market_data(self, code: str, start_time: str, end_time: str, period: str,
                        dividend_type: int = 0, count: int = -1, timeout: int = 30) -> dict:
        def convert_time(t):
            if not t:
                return ''
            if len(t) == 8:
                return f"{t[:4]}-{t[4:6]}-{t[6:8]} 00:00:00"
            return t
        start_str = convert_time(start_time)
        end_str = convert_time(end_time)
        return self._call_with_retry(lambda: self._lib.GetHISDATsInStr(
            self._run_id, _b(code), _b(start_str), _b(end_str), _b(period), dividend_type, count, timeout))

    def get_trading_calendar(self, market: str, start_time: str, end_time: str,
                             count: int = -1, timeout: int = 30) -> dict:
        def convert_time(t):
            if not t:
                return ''
            if len(t) == 8:
                return f"{t[:4]}-{t[4:6]}-{t[6:8]} 00:00:00"
            return t
        start_str = convert_time(start_time)
        end_str = convert_time(end_time)
        return self._call_with_retry(lambda: self._lib.GetTradeCalendarInStr(
            self._run_id, _b(market), _b(start_str), _b(end_str), count, timeout))

    def get_sector_list(self, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetBlockListInStr(self._run_id, timeout))

    def get_stock_list_in_sector(self, block_code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetBlockStocksInStr(self._run_id, _b(block_code), timeout))

    def get_stock_info(self, code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetSTOCKInStr(self._run_id, _b(code), timeout))

    def get_market_snapshot(self, code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetREPORTInStr(self._run_id, _b(code), timeout))

    def get_more_info(self, code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetMoreInfoInStr(self._run_id, _b(code), timeout))

    def get_relation(self, code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetGPBlockInStr(self._run_id, _b(code), timeout))

    def get_gb_info(self, code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetGbInfoInStr(self._run_id, _b(code), timeout))

    def refresh_cache(self, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.ReFreshCacheAll(self._run_id, timeout))

    def refresh_kline(self, codes: list[str], period: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.ReFreshCacheKLine(self._run_id, _b(",".join(codes)), _b(period), timeout))

    def get_financial_data(self, stock_list: list, field_list: list, start_time: str, end_time: str, report_type: str = "report_time", timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "1", "code": stock_list[0] if stock_list else "",
            "table_list": field_list, "start_time": start_time, "end_time": end_time, "report_type": report_type
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_financial_data_by_date(self, stock_list: list, field_list: list, year: int, mmdd: int, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "2", "code": stock_list[0] if stock_list else "",
            "table_list": field_list, "year": year, "mmdd": mmdd
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_gpjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "3", "code": stock_list[0] if stock_list else "",
            "table_list": field_list, "start_time": start_time, "end_time": end_time
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_gpjy_value_by_date(self, stock_list: list, field_list: list, year: int, mmdd: int, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "4", "code": stock_list[0] if stock_list else "",
            "table_list": field_list, "year": year, "mmdd": mmdd
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_bkjy_value(self, stock_list: list, field_list: list, start_time: str, end_time: str, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "5", "code": stock_list[0] if stock_list else "",
            "table_list": field_list, "start_time": start_time, "end_time": end_time
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_bkjy_value_by_date(self, stock_list: list, field_list: list, year: int, mmdd: int, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "6", "code": stock_list[0] if stock_list else "",
            "table_list": field_list, "year": year, "mmdd": mmdd
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_scjy_value(self, field_list: list, start_time: str, end_time: str, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "7", "table_list": field_list,
            "start_time": start_time, "end_time": end_time
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_scjy_value_by_date(self, field_list: list, year: int, mmdd: int, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "8", "table_list": field_list, "year": year, "mmdd": mmdd
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def get_gp_one_data(self, stock_list: list, field_list: list, timeout: int = 30) -> dict:
        json_str = json.dumps({
            "id": self._run_id, "type": "9", "code": stock_list[0] if stock_list else "", "table_list": field_list
        }, ensure_ascii=False)
        return self._call_with_retry(lambda: self._lib.GetProDataInStr(self._run_id, _b(json_str), timeout))

    def send_user_block(self, stocks: list, block_code: str, block_name: str, op_type: int, timeout: int = 30) -> dict:
        stocks_str = ",".join(stocks) if stocks else ""
        return self._call_with_retry(lambda: self._lib.UserBlockControl(self._run_id, op_type, _b(stocks_str), _b(block_name), timeout))

    def send_message(self, msg: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.TdxFuncMain(self._run_id, 1, _b(msg), timeout))

    def get_cb_info(self, code: str, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetCBINFOInStr(self._run_id, _b(code), timeout))

    def get_ipo_info(self, ipo_type: int, ipo_date: int, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetIPOINFOInStr(self._run_id, ipo_type, ipo_date, timeout))

    def get_user_block(self, timeout: int = 30) -> dict:
        return self._call_with_retry(lambda: self._lib.GetUserBlockInStr(self._run_id, timeout))

    def set_res_to_main(self, data: str, timeout: int = 30000) -> dict:
        """发送数据到主程序（用于send_user_block等）"""
        return self._call_with_retry(lambda: self._lib.SetResToMain(self._run_id, 1, _b(data), timeout))

    def user_block_control(self, op_type: int, block_code: str, block_name: str = "", timeout: int = 30) -> dict:
        """自定义板块操作 - UserBlockControl
        op_type: 1=创建, 2=删除, 3=重命名, 4=清空
        """
        return self._call_with_retry(lambda: self._lib.UserBlockControl(self._run_id, op_type, _b(block_code), _b(block_name), timeout))

    def create_sector(self, block_code: str, block_name: str, timeout: int = 30) -> dict:
        return self.user_block_control(1, block_code, block_name, timeout)

    def delete_sector(self, block_code: str, timeout: int = 30) -> dict:
        return self.user_block_control(2, block_code, "", timeout)

    def rename_sector(self, block_code: str, new_name: str, timeout: int = 30) -> dict:
        return self.user_block_control(3, block_code, new_name, timeout)

    def clear_sector(self, block_code: str, timeout: int = 30) -> dict:
        return self.user_block_control(4, block_code, "", timeout)

    def health_check(self) -> bool:
        try:
            result = self.get_trading_calendar("SH", "", "")
            return result.get("ErrorId") == "0"
        except:
            return False