# get_market_snapshot_batch

批量获取证券最新行情快照数据（一次请求多只股票，少一次往返）。

## 函数签名

```python
def get_market_snapshot_batch(
    stock_list: List[str] = [],
    field_list: List[str] = [],
    return_df: bool = False
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `['688318.SH', '000001.SZ']` |
| `field_list` | `List[str]` | 否 | 字段筛选，传空返回全部 |

> 返回值按股票代码索引：`{"688318.SH": {字段: 值}, ...}`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `LastClose` | `str` | 前收盘价 |
| `Open` | `str` | 开盘价 |
| `Max` | `str` | 最高价 |
| `Min` | `str` | 最低价 |
| `Now` | `str` | 现价 |
| `Volume` | `str` | 总手 |
| `Amount` | `str` | 总成交金额（万元） |
| `Buyp` | `List[str]` | 五档买价 |
| `Buyv` | `List[str]` | 五档买量 |
| `Sellp` | `List[str]` | 五档卖价 |
| `Sellv` | `List[str]` | 五档卖量 |
| `Average` | `str` | 均价 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

snapshots = tq.get_market_snapshot_batch(stock_list=['688318.SH', '000001.SZ'])
print(snapshots)
```

## 返回示例

```json
{
  "000001.SZ": {"LastClose": "11.20", "Open": "11.25", "Now": "11.31", "Volume": "1234567"},
  "688318.SH": {"LastClose": "60.00", "Open": "61.00", "Now": "61.95", "Volume": "5143940"},
  "ErrorId": "0"
}
```
