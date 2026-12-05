# create_sector

在通达信客户端中创建自定义板块。

## 函数签名

```python
def create_sector(block_code: str, block_name: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `block_code` | `str` | 是 | 自定义板块简称 |
| `block_name` | `str` | 是 | 自定义板块名称 |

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

create_ptr = tq.create_sector(block_code='CSBK2', block_name='测试板块2')
print(create_ptr)
```

## 返回示例

```json
{
  "Error": "创建CSBK2板块成功",
  "ErrorId": "0",
  "run_id": "1"
}
```
