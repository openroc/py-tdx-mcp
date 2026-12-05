# query_stock_orders

查询指定账户的今日委托信息。

## 函数签名

```python
def query_stock_orders(
    account_id: int,
    stock_code: str = '',
    cancelable_only: bool = False
) -> List[Dict]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `account_id` | `int` | 是 | 资金账号句柄 |
| `stock_code` | `str` | 否 | 证券代码 |
| `cancelable_only` | `bool` | 否 | 是否仅查询可撤委托（暂未生效） |

> 委托查询只能查询当日委托。

## 返回值

| 数据 | 类型 | 说明 |
|------|------|------|
| `Wtbh` | `str` | 委托编号 |
| `Code` | `str` | 股票代码 |
| `Time` | `str` | 时间（HHMMSS） |
| `BSFlag` | `int` | 买卖标志：`0` 买，`1` 卖，`-1` 撤单 |
| `KPFlag` | `int` | 开平标志：`0` 开仓，`1` 平仓，`2` 平今 |
| `WTFS` | `str` | 市价方式 |
| `Status` | `int` | 委托状态 |
| `WtDate` | `int` | 撤单标志：`1` 已撤，`2` 夜盘单 |
| `CjPrice` | `str` | 成交价 |
| `CjVol` | `str` | 成交数量（撤单时为负值） |
| `WtPrice` | `str` | 委托价 |
| `WtVol` | `str` | 委托数量（撤单时为负值） |

### Status 状态

| 值 | 说明 |
|------|------|
| `0` | WTSTATUS_NULL 无效单 |
| `1` | WTSTATUS_NOCJ 未成交 |
| `2` | WTSTATUS_PARTCJ 部分成交 |
| `3` | WTSTATUS_ALLCJ 全部成交 |
| `4` | WTSTATUS_BCBC 部分成交部分撤单 |
| `5` | WTSTATUS_ALLCD 全部撤单 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

myAccount = tq.stock_account(account="1190008847", account_type="STOCK")
print(myAccount)

stock_orders = tq.query_stock_orders(account_id=myAccount, stock_code="")
print(stock_orders)
```

## 返回示例

```python
[
    {'Wtbh': '48957', 'Code': '688318.SH', 'Time': '93605', 'BSFlag': -1, 'KPFlag': 0,
     'WTFS': 0, 'Status': 0, 'WtPrice': '125.000', 'CjPrice': '0.000', 'CjVol': '0', 'WtVol': '1000'},
    {'Wtbh': '58545', 'Code': '688318.SH', 'Time': '93853', 'BSFlag': -1, 'KPFlag': 0,
     'WTFS': 0, 'Status': 0, 'WtPrice': '125.000', 'CjPrice': '0.000', 'CjVol': '0', 'WtVol': '1000'}
]
```
