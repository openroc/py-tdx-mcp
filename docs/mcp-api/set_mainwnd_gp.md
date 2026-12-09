# set_mainwnd_gp

把通达信客户端主窗口切换到指定证券，成功后主窗口直接显示该证券的行情页。

> **有副作用**：会改变用户当前看到的客户端界面。

## 函数签名

```python
def set_mainwnd_gp(stock_code: str = "") -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码，如 `600000.SH` |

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

res = tq.set_mainwnd_gp(stock_code='600000.SH')
print(res)
```

## 返回示例

```json
{"ErrorId": "0", "Error": "打开指定股票页面成功", "run_id": "109"}
```
