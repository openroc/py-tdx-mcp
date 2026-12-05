# unsubscribe_hq

取消订阅股票实时行情更新。

## 函数签名

```python
def unsubscribe_hq(stock_list: List[str]) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，最多 100 条 |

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

un_sub_ptr = tq.unsubscribe_hq(stock_list=['688318.SH'])
print(un_sub_ptr)
```

## 返回示例

```json
{
  "Error": "取消全部订阅更新失败.",
  "ErrorId": "0",
  "run_id": "1"
}
```
