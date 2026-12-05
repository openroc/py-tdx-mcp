# get_market_data

获取K线历史行情数据。

## 函数签名

```python
def get_market_data(
    field_list: List[str] = [],
    stock_list: List[str] = [],
    period: str = '',
    start_time: str = '',
    end_time: str = '',
    count: int = -1,
    dividend_type: Optional[str] = None,
    fill_data: bool = True
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `['688318.SH', '000001.SZ']` |
| `period` | `str` | 是 | 周期：`5m`(5分钟)、`15m`、`30m`、`1h`、`1d`(日线)、`1w`(周线)、`1mon`(月线)、`1m`(1分钟)、`10m`、`45d`、`1q`(季线)、`1y`(年线) |
| `start_time` | `str` | 否 | 起始时间，格式 `YYYYMMDD` 或 `YYYYMMDDHHmmss` |
| `end_time` | `str` | 否 | 结束时间，格式 `YYYYMMDD` 或 `YYYYMMDDHHmmss` |
| `count` | `int` | 否 | 返回数据条数（每只股票），默认为 `-1` 表示返回全部 |
| `field_list` | `List[str]` | 否 | 字段筛选，传空返回全部字段 |
| `dividend_type` | `str` | 否 | 复权类型：`none`(不复权)、`front`(前复权)、`back`(后复权) |
| `fill_data` | `bool` | 否 | 是否向后填充空缺数据，默认为 `True` |

> `count <= 0` 时，返回 `start_time` 和 `end_time` 之间的全部数据。
> 一次最多返回 24000 条数据，获取完整分钟线需多次分批获取。

## 返回值

返回 `Dict{field: DataFrame}`，各字段 DataFrame 维度相同、索引相同：

| 字段 | 类型 | 说明 |
|------|------|------|
| `Date` | `str` | 日期 |
| `Time` | `str` | 时间 |
| `Open` | `float` | 开盘价 |
| `High` | `float` | 最高价 |
| `Low` | `float` | 最低价 |
| `Close` | `float` | 收盘价 |
| `Volume` | `float` | 成交量 |
| `Amount` | `float` | 成交额 |
| `ForwardFactor` | `float` | 前复权因子（仅 `dividend_type=none` 时有效） |
| `VolInStock` | `float` | 持仓量（期货数据时为0） |

> 注意：期货数据时 `Amount` 为 0，非期货数据时 `VolInStock` 为 0。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

# 获取日K线
df = tq.get_market_data(
    stock_list=['688318.SH'],
    period='1d',
    start_time='20251220',
    count=1,
    dividend_type='none'
)
print(df)
```

## 返回示例

```json
{
  "Amount": {"688318.SH": [29394.81]},
  "Low": {"688318.SH": [128.0]},
  "Date": {"688318.SH": ["20251224"]},
  "Volume": {"688318.SH": [2257325.0]},
  "Close": {"688318.SH": [131.58]},
  "Open": {"688318.SH": [128.01]},
  "Time": {"688318.SH": [0]},
  "High": {"688318.SH": [131.87]},
  "ForwardFactor": {"688318.SH": [1.0]}
}
```
