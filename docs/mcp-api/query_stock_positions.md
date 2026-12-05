# query_stock_positions

查询指定账户的持仓信息。

## 函数签名

```python
def query_stock_positions(account_id: int) -> List[Dict]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `account_id` | `int` | 是 | 资金账号句柄 |

## 返回值

| 数据 | 类型 | 说明 |
|------|------|------|
| `Code` | `str` | 股票代码 |
| `Cbj` | `str` | 成本价 |
| `TotalVol` | `str` | 总持仓 |
| `CanUseVol` | `str` | 可用持仓 |
| `BuyPosition` | `str` | 多头持仓 |
| `BuyAvgPrice` | `str` | 多头持仓均价 |
| `BuyProfitLoss` | `str` | 多头持仓盈亏 |
| `SellPosition` | `str` | 空头持仓 |
| `SellAvgPrice` | `str` | 空头持仓均价 |
| `SellProfitLoss` | `str` | 空头持仓盈亏 |
| `TodayBuyPosition` | `str` | 当日买入持仓 |
| `TodaySellPosition` | `str` | 当日卖出持仓 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

myAccount = tq.stock_account(account="1190008847", account_type="STOCK")
print(myAccount)

stock_positions = tq.query_stock_positions(account_id=myAccount)
print(stock_positions)
```

## 返回示例

```python
[
    {'Code': '000001.SZ', 'Cbj': '10.693', 'TotalVol': '100', 'CanUseVol': '100'},
    {'Code': '000501.SZ', 'Cbj': '8.663', 'TotalVol': '1000', 'CanUseVol': '1000'},
    {'Code': '688318.SH', 'Cbj': '117.425', 'TotalVol': '4000', 'CanUseVol': '4000'}
]
```
