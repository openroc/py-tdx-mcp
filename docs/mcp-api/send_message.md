# send_message

发送消息给通达信客户端的 TQ 策略界面。

## 函数签名

```python
def send_message(msg_str: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `msg_str` | `str` | 是 | 消息字符串。使用 `|` 可将字符串分为两条，使用 `\n` 可以分行显示 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

msg_str = "这是第一行. | 这是第二行. "
tq.send_message(msg_str)
```
