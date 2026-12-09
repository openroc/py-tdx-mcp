# get_sector_list_ds

获取扩展市场（港股等）的全部板块代码列表。

## 函数签名

```python
def get_sector_list_ds(list_type: int = 0) -> List
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `list_type` | `int` | 否 | 列表类型：0=只返回板块代码，1=返回代码与名称，默认 0 |

## 返回值

`list_type=0` 时返回板块代码字符串列表：

```json
["HK0201.UZ", "HK0202.UZ", "HK0203.UZ"]
```

`list_type=1` 时返回 `{Code, Name}` 记录列表：

| 字段 | 类型 | 说明 |
|------|------|------|
| `Code` | `str` | 板块代码 |
| `Name` | `str` | 板块名称 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

sector_list = tq.get_sector_list_ds(list_type=1)
print(sector_list[:5])
```

## 返回示例

```json
[
  {"Code": "HK0201.UZ", "Name": "港股-内地房地产"},
  {"Code": "HK0202.UZ", "Name": "港股-台资"},
  {"Code": "HK0203.UZ", "Name": "港股-太阳"}
]
```
