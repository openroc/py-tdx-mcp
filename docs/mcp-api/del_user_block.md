# del_user_block

从指定自定义板块中删除成份股。

## 函数签名

```python
def del_user_block(
    block_code: str,
    stocks: List[str],
    show: bool = False
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `block_code` | `str` | 是 | 自定义板块简称，如 `ZXG`（自选股）、`ZXZ`（自选债） |
| `stocks` | `List[str]` | 是 | 要删除的自选股 |
| `show` | `bool` | 否 | 客户端是否切换至对应板块界面 |

> 与 `send_user_block` 相反：这里是**删除**指定板块里的成份股。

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

res = tq.del_user_block(block_code='ZXG', stocks=['600000.SH'])
print(res)
```

## 返回示例

```json
{"Error": "Del User Block Completed", "ErrorId": "0", "run_id": "1"}
```
