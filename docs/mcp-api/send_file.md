# send_file

往通达信客户端发送文件名，可由 TQ 策略数据浏览中打开。

> **有副作用**：会把文件登记到客户端的 TQ 策略数据浏览里。

## 函数签名

```python
def send_file(file_path: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `file_path` | `str` | 是 | 文件路径 |

> 文件放于 `.\PYPlugins\file\` 文件夹中时，`file_path` 可仅传入文件名；
> 文件放于其他位置时，`file_path` 需要传入绝对路径。
>
> 目前支持的文件类型：`txt`、`pdf`、`html`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `ErrorId` | `str` | `0` 表示成功 |
| `Error` | `str` | 错误信息（成功时是提示语） |
| `run_id` | `str` | 运行 ID |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

res = tq.send_file(file_path="test.txt")
print(res)
```

## 返回示例

```json
{"ErrorId": "0", "Error": "发送文件成功", "run_id": "118"}
```
