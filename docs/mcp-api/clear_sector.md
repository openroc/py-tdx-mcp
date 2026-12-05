# clear_sector

清空指定通达信客户端自定义板块的成份股。

## 函数签名

```python
def clear_sector(block_code: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `block_code` | `str` | 是 | 自定义板块简称 |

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

clear_ptr = tq.clear_sector(block_code='CSBK')
print(clear_ptr)
```

## 返回示例

```json
{
  "Error": "清空CSBK板块成功",
  "ErrorId": "0",
  "run_id": "1"
}
```
