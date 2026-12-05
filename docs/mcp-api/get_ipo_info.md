# get_ipo_info

获取今天及未来的新股或新发债申购信息。

## 函数签名

```python
def get_ipo_info(ipo_type: int = 0, ipo_date: int = 0) -> List[Dict]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `ipo_type` | `int` | 是 | 品种类型 |
| `ipo_date` | `int` | 是 | 日期范围 |

### ipo_type 取值

| 值 | 说明 |
|------|------|
| `0` | 新股申购信息 |
| `1` | 新发债信息 |
| `2` | 新股和新发债信息 |

### ipo_date 取值

| 值 | 说明 |
|------|------|
| `0` | 只获取今天信息 |
| `1` | 获取今天及以后信息 |

## 返回值

| 名称 | 类型 | 说明 |
|------|------|------|
| `SGCode` | `str` | 申购代码 |
| `SGDate` | `str` | 申购日期 |
| `SGPrice` | `str` | 发行价格 |
| `MaxSG` | `str` | 最大申购量 |
| `PE_Issue` | `str` | 发行PE |
| `code` | `str` | 股票代码 |
| `name` | `str` | 名称 |
| `setcode` | `str` | 市场代码 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

ipo_info = tq.get_ipo_info(ipo_type=2, ipo_date=1)
print(ipo_info)
```

## 返回示例

```python
[
    {'MaxSG': '0.00', 'PE_Issue': '0.00', 'SGCode': '371036', 'SGDate': '20251226',
     'SGPrice': '100.00', 'code': '301036', 'name': '双乐转债', 'setcode': '0'},
    {'MaxSG': '0.00', 'PE_Issue': '0.00', 'SGCode': '718676', 'SGDate': '20251225',
     'SGPrice': '100.00', 'code': '688676', 'name': '金05转债', 'setcode': '1'}
]
```
