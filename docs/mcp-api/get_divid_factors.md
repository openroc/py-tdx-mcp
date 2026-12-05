# get_divid_factors

获取指定时间段内的分红配送数据。

## 函数签名

```python
def get_divid_factors(stock_code: str, start_time: str = '', end_time: str = '') -> pd.DataFrame
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码，如 `688318.SH` |
| `start_time` | `str` | 否 | 起始时间 |
| `end_time` | `str` | 否 | 结束时间 |

## 返回值

| 数据 | 类型 | 说明 |
|------|------|------|
| `Type` | `str` | 类型：`1` 除权除息，`11` 扩缩股，`15` 重新调整 |
| `Bonus` | `str` | 红利 |
| `AllotPrice` | `str` | 配股价 |
| `ShareBonus` | `str` | 送股/扩缩股比例 |
| `Allotment` | `str` | 配股 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

divid_factors = tq.get_divid_factors(
    stock_code='688318.SH',
    start_time='',
    end_time=''
)
print(divid_factors)
```

## 返回示例

```
           Type  Bonus  AllotPrice  ShareBonus  Allotment
Date
2020-09-29    1    6.0         0.0         0.0        0.0
2021-05-27    1   10.0         0.0         0.0        0.0
2022-06-20    1   14.0         0.0         4.0        0.0
2023-06-13    1    5.0         0.0         4.0        0.0
2024-06-14    1    8.0         0.0         4.0        0.0
```
