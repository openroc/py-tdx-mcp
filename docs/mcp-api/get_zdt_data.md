# get_zdt_data

获取指定股票集的涨跌停数据（开板次数、首次/最近封板时间、封单量等）。

## 函数签名

```python
def get_zdt_data(stock_list: List[str] = []) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `['600000.SH', '000001.SZ']` |

> 返回值按证券代码索引：`{"600000.SH": {字段: 值}, ...}`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `TimeNow` | `str` | 当前时间 |
| `ZDTStatusNow` | `str` | 当前涨跌停状态 |
| `ZDTStatusOri` | `str` | 原始涨跌停状态 |
| `FirstTimeZT` | `str` | 首次涨停时间 |
| `FirstTimeDT` | `str` | 首次跌停时间 |
| `LastOpenTimeZT` | `str` | 最近一次涨停打开时间 |
| `LastOpenTimeDT` | `str` | 最近一次跌停打开时间 |
| `LastTimeZT` | `str` | 最近一次涨停时间 |
| `LastTimeDT` | `str` | 最近一次跌停时间 |
| `OpenTimesZT` | `str` | 涨停打开次数 |
| `OpenTimesDT` | `str` | 跌停打开次数 |
| `FDVolMaxZT` | `str` | 涨停最大封单量 |
| `FDVolMaxDT` | `str` | 跌停最大封单量 |
| `VolZT` | `str` | 涨停成交量 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

zdt = tq.get_zdt_data(stock_list=['600000.SH', '000001.SZ'])
print(zdt)
```

## 返回示例

```json
{
  "600000.SH": {
    "TimeNow": "0", "ZDTStatusNow": "0", "ZDTStatusOri": "0",
    "FirstTimeZT": "0", "FirstTimeDT": "0", "OpenTimesZT": "0",
    "FDVolMaxZT": "0.00", "VolZT": "0.00"
  },
  "ErrorId": "0"
}
```
