# send_bt_data

往客户端发送指定股票的回测数据。

> **有副作用**：会把回测数据写入客户端的回测数据区。

## 函数签名

```python
def send_bt_data(
    stock_code: str,
    time_list: List[str],
    data_list: List[List[str]] = [],
    count: int = 1
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码 |
| `time_list` | `List[str]` | 是 | 时间列表 |
| `data_list` | `List[List[str]]` | 否 | 回测数据列表 |
| `count` | `int` | 否 | 有效数据个数，默认为 `1` |

> `data_list` 为二维 List，每个子元素对应 `time_list` 的一个元素时间点，且每个子元素最多有 16 个有效纯数字字符串。
>
> `count` 限定入参中每个 list 中的有效数据个数，即每个 list 前 count 个数据会传给客户端。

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

bt_data = tq.send_bt_data(
    stock_code='688318.SH',
    time_list=['20251215141115'],
    data_list=[['11']],
    count=1
)
print(bt_data)
```

## 返回示例

```json
{'Error': '发送回测结果成功.', 'ErrorId': '0', 'run_id': '1'}
```
