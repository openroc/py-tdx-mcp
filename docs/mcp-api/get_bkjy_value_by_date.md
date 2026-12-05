# get_bkjy_value_by_date

获取指定日期的板块交易数据。

> 需要先在客户端中下载股票数据包。

## 函数签名

```python
def get_bkjy_value_by_date(
    stock_list: List[str],
    field_list: List[str],
    year: int,
    mmdd: int
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表 |
| `field_list` | `List[str]` | 是 | 字段筛选，不能为空 |
| `year` | `int` | 是 | 指定年份 |
| `mmdd` | `int` | 是 | 指定月日 |

> `year=0, mmdd=0` 表示最新数据；`mmdd=1,2,3...` 表示倒数第 2,3,4... 个数据。

## 返回值

同 `get_bkjy_value`。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

bk_one = tq.get_bkjy_value_by_date(
    stock_list=['880660.SH'],
    field_list=['BK9', 'BK10', 'BK11', 'BK12', 'BK13'],
    year=0, mmdd=0
)
print(bk_one)
```

## 返回示例

```python
{'880660.SH': {
    'BK10': ['6705.83', '191.60'],
    'BK11': ['6183.65', '176.68'],
    'BK12': ['0.00', '0.00'],
    'BK13': ['0.00', '0.00'],
    'BK9': ['3.00', '31.00']
}}
```
