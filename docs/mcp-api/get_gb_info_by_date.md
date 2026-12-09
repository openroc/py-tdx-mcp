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
| `start_date` | `str` | 否 | 开始日期，格式 `YYYYMMDD` 或 `YYYY-MM-DD` |
| `end_date` | `str` | 否 | 结束日期，格式 `YYYYMMDD` 或 `YYYY-MM-DD` |

> 与 `get_gb_info`（按指定日期列表取股本）的区别：本接口是按**区间**取股本变动记录。
>
> 两个日期都可以省略：省略时客户端返回该股票的**全部**股本变动历史（实测）。
> （注意：`127.0.0.1:17709` 的 HTTP 桥要求这两个键必须存在，缺一个会报
> `缺少必要Key: start_date/end_date`；走 TQ DLL 时传空串即可。）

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
