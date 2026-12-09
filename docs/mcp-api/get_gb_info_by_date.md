# get_gb_info_by_date

按日期区间获取指定股票的股本变动数据。

## 函数签名

```python
def get_gb_info_by_date(
    stock_code: str = '',
    start_date: str = '',
    end_date: str = ''
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 股票代码，如 `688318.SH` |
| `start_date` | `str` | 是 | 开始日期，格式 `YYYYMMDD` 或 `YYYY-MM-DD` |
| `end_date` | `str` | 是 | 结束日期，格式 `YYYYMMDD` 或 `YYYY-MM-DD` |

> 与 `get_gb_info`（按指定日期列表取股本）的区别：本接口是按**区间**取股本变动记录。
>
> 上游签名里 `start_date` / `end_date` 有默认值，但客户端要求这两个键必须存在
> （缺一个就报 `缺少必要Key: start_date/end_date`），所以这里标为必填。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `Date` | `str` | 变动日期 |
| `Zgb` | `str` | 总股本 |
| `Ltgb` | `str` | 流通股本 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

gb = tq.get_gb_info_by_date(
    stock_code='688318.SH',
    start_date='20240101',
    end_date='20241231'
)
print(gb)
```

## 返回示例

```json
{"Value": [{"Date": "2024-06-19", "Ltgb": "78000000", "Zgb": "80000000"}], "ErrorId": "0"}
```
