# get_exday_data

获取指定股票的日线资金统计数据（逐笔委托/撤单/成交、买卖均价）。

## 函数签名

```python
def get_exday_data(stock_code: str = '', count: int = 1) -> List
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码，如 `600000.SH` |
| `count` | `int` | 否 | 返回最近多少条，默认 1 |

## 返回值

返回记录数组，每条一个交易日：

| 字段 | 类型 | 说明 |
|------|------|------|
| `Date` | `str` | 交易日期（`YYYYMMDD`） |
| `BOrder` | `str` | 委买量 |
| `BCancel` | `str` | 撤买量 |
| `SOrder` | `str` | 委卖量 |
| `SCancel` | `str` | 撤卖量 |
| `BuyAvp` | `str` | 买均价 |
| `SellAvp` | `str` | 卖均价 |
| `TotalBOrder` | `str` | 委买总量 |
| `TotalSOrder` | `str` | 委卖总量 |
| `Vol` | `List[List[str]]` | 分时段成交量 |
| `Amo` | `List[List[str]]` | 分时段成交额 |
| `VolNum` | `List[List[str]]` | 分时段成交笔数 |
| `CJBS` | `str` | 成交笔数 |

> `Vol` / `Amo` / `VolNum` 的每个子元素是 4 个时段的数值（集合竞价、早盘、午盘、尾盘）。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

exday = tq.get_exday_data(stock_code='600000.SH', count=5)
print(exday)
```

## 返回示例

```json
[
  {
    "Date": "20261209", "BOrder": "0.00", "BCancel": "0.00",
    "SOrder": "0.00", "SCancel": "0.00", "BuyAvp": "0.00",
    "SellAvp": "0.00", "TotalBOrder": "0.00", "TotalSOrder": "0.00",
    "Vol": [["0.00", "0.00", "0.00", "0.00"]],
    "Amo": [["0.00", "0.00", "0.00", "0.00"]],
    "VolNum": [["0.00", "0.00"]],
    "CJBS": "0.00"
  }
]
```
