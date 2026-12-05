# get_stock_list_in_sector

根据板块代码获取其成份股列表。

## 函数签名

```python
def get_stock_list_in_sector(
    block_code: str,
    block_type: int = 0,
    list_type: int = 0
) -> List
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `block_code` | `str` | 是 | 板块代码或板块名称 |
| `block_type` | `int` | 否 | 板块类型（默认 `0`） |
| `list_type` | `int` | 是 | 返回数据类型：`0` 只返回代码，`1` 返回代码和名称 |

### block_type 取值

| 值 | 说明 |
|------|------|
| `0` | 传入板块指数代码或板块指数名称（默认） |
| `1` | 传入自定义板块简称（需预先定义，如 `ZXG` 自选股，`TJG` 临时条件股） |

> 获取 A 股成份股时支持板块名称或板块代码两种方式传入。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

# 通过板块代码获取成份股
block_stocks = tq.get_stock_list_in_sector('880081.SH')
print(block_stocks)

# 通过板块名获取成份股
block_stocks = tq.get_stock_list_in_sector('钛金属')
print(block_stocks)

# 获取代码和名称
block_stocks2 = tq.get_stock_list_in_sector('钛金属', list_type=1)
print(block_stocks2)

# 获取自定义板块成份股
block_stocks = tq.get_stock_list_in_sector('CSBK', block_type=1)
print(block_stocks)
```

## 返回示例

```python
# list_type=0
['159922.SZ', '510500.SH', '512500.SH']

# list_type=1
[{'Code': '000545.SZ', 'Name': '金浦钛业'},
 {'Code': '000629.SZ', 'Name': '钒钛股份'},
 {'Code': '000688.SZ', 'Name': '国城矿业'},
 ...]
```

> 注意：`block_code` 只能是自定义板块或者 15 板块指数，不支持系统全部A股、沪深A股等板块。
