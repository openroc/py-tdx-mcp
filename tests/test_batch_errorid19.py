"""批量分页的 ErrorId=19 语义（官方"数据过大，无法完全返回"）。"""
import pytest

from py_tdx_mcp.main import _shape_batch
from py_tdx_mcp.tq.wrapper import TqWrapper


class FakeWrapper(TqWrapper):
    """只替换 RPC 出口，其余逻辑用真实实现。"""

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def _rpc(self, payload, timeout):  # noqa: D401 - 测试替身
        self.calls.append(payload)
        idx = payload.get("stock_batch_start_index", 0)
        return self.pages[idx]

    def _rpc_msg(self, payload, timeout):
        return self._rpc(payload, timeout)


def test_batch_stops_paging_on_errorid_19():
    """ErrorId=19：合并已取到的部分后停止翻页，并保留 ErrorId=19。"""
    pages = [
        {
            "ErrorId": "19",
            "StockBatchPaged": True,
            "has_more_stock_batch": True,
            "next_stock_batch_index": 1,
            "Value": {"600000.SH": {"Name": "浦发银行"}},
        },
        {
            "ErrorId": "0",
            "StockBatchPaged": True,
            "has_more_stock_batch": True,
            "next_stock_batch_index": 2,
            "Value": {"000001.SZ": {"Name": "平安银行"}},
        },
    ]
    w = FakeWrapper(pages)
    out = w._batch(28, ["600000.SH", "000001.SZ"])
    # 只翻了一页：19 之后不再继续取
    assert len(w.calls) == 1
    assert out["ErrorId"] == "19"
    # 已取到的部分仍然保留
    assert out["Value"]["600000.SH"]["Name"] == "浦发银行"
    assert "000001.SZ" not in out["Value"]


def test_batch_keeps_paging_when_no_error():
    """没有 19 时继续翻页并合并，最后一页的 ErrorId 为准。"""
    pages = [
        {
            "ErrorId": "0",
            "StockBatchPaged": True,
            "has_more_stock_batch": True,
            "next_stock_batch_index": 1,
            "Value": {"600000.SH": {"Name": "浦发银行"}},
        },
        {
            "ErrorId": "0",
            "StockBatchPaged": True,
            "has_more_stock_batch": False,
            "next_stock_batch_index": 2,
            "Value": {"000001.SZ": {"Name": "平安银行"}},
        },
    ]
    w = FakeWrapper(pages)
    out = w._batch(28, ["600000.SH", "000001.SZ"])
    assert len(w.calls) == 2
    assert out["ErrorId"] == "0"
    assert set(out["Value"]) == {"600000.SH", "000001.SZ"}


def test_shape_batch_keeps_partial_data_on_19():
    """ErrorId=19 的部分数据仍按成功形状放在 Data 里，并说明被截断。"""
    out = _shape_batch(
        {"ErrorId": "19", "Value": {"600000.SH": {"Name": "浦发银行"}}}, []
    )
    assert out["ErrorId"] == "19"
    assert out["Data"]["600000.SH"]["Name"] == "浦发银行"
    assert "不完整" in out["Error"]


def test_shape_batch_passes_through_hard_errors():
    """其它非 0 ErrorId 原样返回（不吞错误）。"""
    raw = {"ErrorId": "7", "Error": "server return none"}
    assert _shape_batch(raw, []) == raw


@pytest.mark.parametrize("error_id", ["0", "19"])
def test_shape_batch_applies_field_filter(error_id):
    out = _shape_batch(
        {"ErrorId": error_id,
         "Value": {"600000.SH": {"Name": "浦发银行", "Close": "10.2"}}},
        ["name"],
    )
    assert out["Data"]["600000.SH"] == {"Name": "浦发银行"}
