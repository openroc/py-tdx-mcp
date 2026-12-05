# get_sector_list

获取A股全部板块代码列表。

> 此接口相当于 `get_stock_list('10')`

## 函数签名

```python
def get_sector_list(list_type: int = 0) -> List
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `list_type` | `int` | 否 | `0` 返回代码列表，`1` 返回代码和名称，默认为 `0` |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

# 获取板块代码列表
block_list = tq.get_sector_list()
print(block_list)

# 获取板块代码和名称
block_list2 = tq.get_sector_list(list_type=1)
print(block_list2)
```

## 返回示例

```python
# list_type=0
['880081.SH', '880082.SH', '880201.SH', '880202.SH', ...]

# list_type=1
[
  {'Code': '880081.SH', 'Name': '轮动趋势'},
  {'Code': '880082.SH', 'Name': '板块趋势'},
  {'Code': '880201.SH', 'Name': '黑龙江'},
  {'Code': '880202.SH', 'Name': '新疆板块'},
  ...
]
```
