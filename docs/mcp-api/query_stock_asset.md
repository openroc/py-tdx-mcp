# query_stock_asset

查询指定账户的资产信息。

## 函数签名

```python
def query_stock_asset(account_id: int) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `account_id` | `int` | 是 | 资金账号句柄 |

## 返回值

| 数据 | 类型 | 说明 |
|------|------|------|
| `Currency` | `str` | 币种 |
| `Balance` | `str` | 余额 |
| `Cash` | `str` | 可用余额 |
| `Asset` | `str` | 资产 |
| `MarketValue` | `str` | 总市值 |
| `TotalFreeze` | `str` | 期货冻结资金 |
| `CloseProfit` | `str` | 期货平仓盈亏 |
| `CurrentEquity` | `str` | 期货动态权益 |
| `PreviousEquity` | `str` | 期货静态权益 |
| `ProfitLoss` | `str` | 期货持仓盈亏 |
| `TotalMargin` | `str` | 期货持仓保证金 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

myAccount = tq.stock_account(account="1190008847", account_type="STOCK")
print(myAccount)

zc_res = tq.query_stock_asset(account_id=myAccount)
print(zc_res)
```

## 返回示例

```json
{
  "Currency": "人民币",
  "Balance": "30234.070",
  "Cash": "30234.070",
  "Asset": "1233041.070",
  "MarketValue": "1201690.000",
  "ErrorId": "0"
}
```
