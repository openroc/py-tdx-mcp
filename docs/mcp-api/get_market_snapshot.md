# get_market_snapshot

获取证券最新行情快照数据。

## 函数签名

```python
def get_market_snapshot(stock_code: str, field_list: List = []) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码，如 `688318.SH` |
| `field_list` | `List[str]` | 否 | 字段筛选，传空返回全部 |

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
| `Inside` | `str` | 内盘（成交量） |
| `Outside` | `str` | 外盘（成交量） |
| `Buyp` | `List[str]` | 五档买价 |
| `Buyv` | `List[str]` | 五档买量 |
| `Sellp` | `List[str]` | 五档卖价 |
| `Sellv` | `List[str]` | 五档卖量 |
| `Average` | `str` | 均价 |
| `Zangsu` | `str` | 涨速（%） |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

snapshot = tq.get_market_snapshot(stock_code='688260.SH', field_list=[])
print(snapshot)
```

## 返回示例

```json
{
  "LastClose": "34.21",
  "Open": "33.78",
  "Max": "36.49",
  "Min": "32.50",
  "Now": "35.06",
  "Volume": "122881",
  "Amount": "43068.48",
  "Buyp": ["35.05", "35.04", "35.02", "35.01", "35.00"],
  "Buyv": ["154", "9", "49", "136", "154"],
  "Sellp": ["35.06", "35.07", "35.08", "35.09", "35.10"],
  "Sellv": ["4", "31", "139", "4", "4"],
  "Average": "35.05",
  "ErrorId": "0"
}
```
