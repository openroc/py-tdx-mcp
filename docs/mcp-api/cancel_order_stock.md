# cancel_order_stock

根据委托编号撤单。

## 函数签名

```python
def cancel_order_stock(
    account_id: int,
    stock_code: str,
    order_id: str
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `account_id` | `int` | 是 | 资金账号句柄 |
| `stock_code` | `str` | 是 | 证券代码 |
| `order_id` | `str` | 是 | 委托编号 |

## 返回值

| 数据 | 类型 | 说明 |
|------|------|------|
| `Value` | `int` | 成功标志：`0` 失败，`1` 成功 |
| `ErrorId` | `str` | 错误码 |
| `Msg` | `str` | 返回提示信息 |

> 撤单成功后 Status 状态会变成：
> - `WTSTATUS_NULL` 无效单（`0`）
> - `WTSTATUS_BCBC` 部分成交部分撤单（`4`）
> - `WTSTATUS_ALLCD` 全部撤单（`5`）

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

myAccount = tq.stock_account(account="1190008847", account_type="STOCK")
print(myAccount)

stock_orders = tq.query_stock_orders(account_id=myAccount, stock_code="")
print(stock_orders)

cancel_res = tq.cancel_order_stock(
    account_id=myAccount,
    stock_code=stock_orders[0]['Code'],
    order_id=stock_orders[0]['Wtbh']
)
print(cancel_res)
```

## 返回示例

```json
{'Value': 1, 'ErrorId': '0', 'Msg': '提交撤单成功！'}
```
