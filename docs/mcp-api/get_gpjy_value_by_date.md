# get_gpjy_value_by_date

获取指定日期的股票交易数据。

> 需要先在客户端中下载股票数据包。

## 函数签名

```python
def get_gpjy_value_by_date(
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

同 `get_gpjy_value`。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

gp_one = tq.get_gpjy_value_by_date(
    stock_list=['688318.SH'],
    field_list=['GP1', 'GP2', 'GP3', 'GP4', 'GP5'],
    year=0, mmdd=0
)
print(gp_one)
```

## 返回示例

```python
{'688318.SH': {
    'GP1': ['24154.00', '0.00'],
    'GP2': ['20574.12', '18728.85'],
    'GP3': ['140464.83', '55043.00'],
    'GP4': ['169.80', '5943.00'],
    'GP5': ['103.00', '-7000.00']
}}
```
