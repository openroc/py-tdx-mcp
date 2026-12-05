# stock_account

获取指定资金账户的句柄。

> 涉及交易函数调用前，必须先使用此函数获取 account 句柄。

## 函数签名

```python
def stock_account(account: str = '', account_type: str = 'STOCK') -> int
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `account` | `str` | 否 | 资金账号，为空则使用当前登录账号 |
| `account_type` | `str` | 否 | 账号类型，详见下表 |

### account_type 账号类型

| 值 | 说明 |
|------|------|
| `'STOCK'` | 股票交易（默认） |
| `'CREDIT'` | 信用交易 |
| `'FUTURE'` | 期货交易 |
| `'OPTION'` | 期权交易 |

## 返回值

- `> 0`：有效句柄
- `< 0`：无效句柄

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

# 获取指定账号句柄
myAccount = tq.stock_account(account="1190008847", account_type="STOCK")
print(myAccount)

# 使用当前登录账号
defaultAccount = tq.stock_account()
print(defaultAccount)
```

## 返回示例

```
0
```
