# send_user_block

往指定自定义板块中添加成份股。

## 函数签名

```python
def send_user_block(
    block_code: str,
    stocks: List[str],
    show: bool = False
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `block_code` | `str` | 是 | 自定义板块简称（不存在则无效果，空表示添加到临时条件股） |
| `stocks` | `List[str]` | 是 | 添加的自选股 |
| `show` | `bool` | 否 | 客户端是否切换至对应板块界面 |

> `block_code` 存在时，传入空列表表示清空该板块所有股票，否则为添加新股票。
>
> 自选股的 `block_code` 为 `ZXG`。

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

zxg_result = tq.send_user_block(
    block_code='CSBK',
    stocks=['600000.SH', '600004.SH', '000001.SZ', '000002.SZ']
)
print(zxg_result)
```

## 返回示例

```json
{'Error': 'Add User Block Completed', 'ErrorId': '0', 'run_id': '1'}
```
