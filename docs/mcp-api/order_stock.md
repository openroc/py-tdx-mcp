# order_stock

对指定品种执行买卖下单操作。

## 函数签名

```python
def order_stock(
    account_id: int = -1,
    stock_code: str = '',
    order_type: int = 0,
    order_volume: int = 0,
    price_type: int = 0,
    price: float = 0.0
)
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `account_id` | `int` | 是 | 资金账号句柄（由 `stock_account` 返回） |
| `stock_code` | `str` | 是 | 证券代码，如 `688318.SH` |
| `order_type` | `int` | 是 | 委托类型，详见下表 |
| `order_volume` | `int` | 是 | 委托数量 |
| `price_type` | `int` | 是 | 报价类型，详见下表 |
| `price` | `float` | 是 | 委托价格 |

### order_type 委托类型

| 值 | 常量 | 说明 |
|----|------|------|
| `0` | `STOCK_BUY` | 买入 |
| `1` | `STOCK_SELL` | 卖出 |
| `69` | `CREDIT_FIN_BUY` | 融资买入 |
| `70` | `CREDIT_SLO_SELL` | 融券卖出 |

### price_type 报价类型

| 值 | 常量 | 说明 |
|----|------|------|
| `0` | `PRICE_MY` | 自填价格 |
| `1` | `PRICE_SJ` | 市价 |
| `2` | `PRICE_ZTJ` | 涨停价 |
| `3` | `PRICE_DTJ` | 跌停价 |

> 如果 `price_type` 为市价类型，具体是哪种市价，请在客户端 → 系统设置 → 参数中设置。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `Value` | `int` | 成功标志：`0` 失败，`1` 待用户确认，`2` 成功 |
| `Wtbh` | `str` | 委托编号（仅成功时返回） |
| `Msg` | `str` | 返回提示信息 |

> 注：实盘交易账户是提示下单让用户确认。自动下单需联系券商开通对应版本。

## 示例

```python
from tqcenter import tq
from tqcenter import tqconst

tq.initialize(__file__)

# 获取账号
myAccount = tq.stock_account(account="1190008847", account_type="STOCK")

# 下单买入
order_res = tq.order_stock(
    account_id=myAccount,
    stock_code="688318.SH",
    order_type=tqconst.STOCK_BUY,
    order_volume=200,
    price_type=tqconst.PRICE_MY,
    price=160.0
)
print(order_res)
```

## 返回示例

```json
{
  "ErrorId": "0",
  "Msg": "已发送信号至客户端，待用户确认！",
  "Value": 1
}
```
