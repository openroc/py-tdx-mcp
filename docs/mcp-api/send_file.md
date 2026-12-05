# send_file

往通达信客户端发送文件名，可由 TQ 策略数据浏览中打开。

## 函数签名

```python
def send_file(file: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `file` | `str` | 是 | 文件路径 |

> 文件放于 `.\PYPlugins\file\` 文件夹中时，`file` 可仅传入文件名；
> 文件放于其他位置时，`file` 需要传入绝对路径。
>
> 目前支持的文件类型：`txt`、`pdf`、`html`。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

file = "test.txt"
tq.send_file(file)
```
