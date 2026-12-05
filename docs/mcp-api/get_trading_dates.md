# get_trading_dates

根据指定时间段获取交易日列表。

> 需要现在客户端下载上证指数（999999）的盘后数据。目前仅支持 A股。

## 函数签名

```python
def get_trading_dates(market: str, start_time: str, end_time: str = '', count: int = -1) -> List[str]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `market` | `str` | 是 | 市场代码（暂固定为 `SH`） |
| `start_time` | `str` | 否 | 起始日期 |
| `end_time` | `str` | 否 | 结束日期 |
| `count` | `int` | 否 | 返回最近的 count 个交易日，默认为 `-1` |

> `count > 0` 时，限制返回从结束日期往前最近的 count 个在限定时间段中的交易日。

## 返回值

`List[str]`，交易日列表。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

trade_dates = tq.get_trading_dates(market='SH', start_time='20220101', end_time='', count=10)
print(trade_dates)
```

## 返回示例

```python
['20251211', '20251212', '20251215', '20251216', '20251217', '20251218', '20251219', '20251222', '20251223', '20251224']
```
