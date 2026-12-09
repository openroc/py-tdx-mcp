# send_warn

往客户端发送指定股票的预警信号。

> **有副作用**：会在客户端里真正建立这些预警（客户端会弹提示）。

## 函数签名

```python
def send_warn(
    stock_list: List[str],
    time_list: List[str],
    price_list: List[str] = [],
    close_list: List[str] = [],
    volum_list: List[str] = [],
    bs_flag_list: List[str] = [],
    warn_type_list: List[str] = [],
    reason_list: List[str] = [],
    count: int = 1
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表 |
| `time_list` | `List[str]` | 是 | 时间列表 |
| `price_list` | `List[str]` | 否 | 现价列表 |
| `close_list` | `List[str]` | 否 | 收盘价列表 |
| `volum_list` | `List[str]` | 否 | 成交额列表 |
| `bs_flag_list` | `List[str]` | 否 | 买卖标志：`0` 买，`1` 卖，`2` 未知 |
| `warn_type_list` | `List[str]` | 否 | 预警类型：`0` 常规预警 |
| `reason_list` | `List[str]` | 否 | 预警原因（每个元素有效长度 25 个汉字/50 个英文） |
| `count` | `int` | 否 | 有效数据个数，默认为 `1` |

> `stock_list` 与其他 list 的元素数据是一一对应的。
>
> `bs_flag_list` 长度小于 `count` 时会自动补为 `2`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `ErrorId` | `str` | `0` 表示成功 |
| `Error` | `str` | 错误信息 |
| `run_id` | `str` | 运行 ID |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

warn_res = tq.send_warn(
    stock_list=['688318.SH', '688318.SH', '600519.SH'],
    time_list=['20251215141115', '20251215142100', '20251215143101'],
    price_list=['123.45', '133.45', '1823.45'],
    close_list=['122.50', '132.50', '1822.50'],
    volum_list=['1000', '2000', '15000'],
    bs_flag_list=['0'],
    warn_type_list=['0'],
    reason_list=['价格突破预警线', '收盘价突破预警线', '成交量突破预警线'],
    count=3
)
print(warn_res)
```

## 返回示例

```json
{'Error': '发送预警信号成功.', 'ErrorId': '0', 'run_id': '1'}
```
