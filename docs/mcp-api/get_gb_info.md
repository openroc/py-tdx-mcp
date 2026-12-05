# get_gb_info

获取指定股票的股本数据。

## 函数签名

```python
def get_gb_info(stock_code: str, date_list: List[str], count: int) -> List[Dict]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 股票代码，如 `688318.SH` |
| `date_list` | `List[str]` | 是 | 日期数组（从小到大排序），如 `['20250101', '20250601']` |
| `count` | `int` | 是 | 日期有效个数，不能小于 1 |

> `date_list` 有效数据个数须不小于 `count`。

## 返回值

| 名称 | 类型 | 说明 |
|------|------|------|
| `Date` | `double` | 日期 |
| `Zgb` | `double` | 总股本 |
| `Ltgb` | `double` | 流通股本 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

gb_info = tq.get_gb_info(
    stock_code='688318.SH',
    date_list=['20250101', '20250601'],
    count=2
)
print(gb_info)
```

## 返回示例

```python
[
    {'Date': 20250101, 'Zgb': 182942480.0, 'Ltgb': 182942480.0},
    {'Date': 20250601, 'Zgb': 182942480.0, 'Ltgb': 182942480.0}
]
```
