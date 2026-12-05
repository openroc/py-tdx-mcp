# get_scjy_value_by_date

获取指定日期的市场交易数据。

> 需要先在客户端中下载股票数据包。

## 函数签名

```python
def get_scjy_value_by_date(
    field_list: List[str],
    year: int,
    mmdd: int
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `field_list` | `List[str]` | 是 | 字段筛选，不能为空 |
| `year` | `int` | 是 | 指定年份 |
| `mmdd` | `int` | 是 | 指定月日 |

> `year=0, mmdd=0` 表示最新数据；`mmdd=1,2,3...` 表示倒数第 2,3,4... 个数据。

## 返回值

同 `get_scjy_value`。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

sc_one = tq.get_scjy_value_by_date(
    field_list=['SC6', 'SC7', 'SC8', 'SC9', 'SC10'],
    year=0, mmdd=0
)
print(sc_one)
```

## 返回示例

```python
{'SC10': ['0.00', '181415.13'], 'SC6': ['-30479.00', '0.00'],
 'SC7': ['-26449.00', '0.00'], 'SC8': ['31752.86', '84.22'],
 'SC9': ['993000.00', '2900.00']}
```
