# get_stock_mark

获取指定证券的标记信息，逐只返回标记标志位与标记文字。

## 函数签名

```python
def get_stock_mark(stock_list: List[str]) -> DataFrame
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `['600000.SH', '000001.SZ']` |

> 返回值按证券代码索引：`{"600000.SH": {标记字段: 值}, ...}`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `mark_flag` | `int` | 标记标志位（0 表示未标记） |
| `mark_text` | `str` | 标记文字（未标记时为空串） |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

marks = tq.get_stock_mark(stock_list=['600000.SH', '000001.SZ'])
print(marks)
```

## 返回示例

```json
{
  "600000.SH": {"mark_flag": 0, "mark_text": ""},
  "000001.SZ": {"mark_flag": 0, "mark_text": ""},
  "ErrorId": "0"
}
```
