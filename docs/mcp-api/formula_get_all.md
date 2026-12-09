# formula_get_all

获取通达信公式列表（客户端里已安装的公式）。

## 函数签名

```python
def formula_get_all(formula_type: int = 0) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `formula_type` | `int` | 否 | 公式类型：0=技术指标、1=条件选股、2=专家系统，默认 0 |

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `acCode` | `str` | 公式代码（如 `MACD`） |
| `acName` | `str` | 公式中文名（如 `平滑异同平均`） |
| `isSys` | `int` | 是否系统内置公式 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

formulas = tq.formula_get_all(formula_type=0)
print(formulas)
```

## 返回示例

```json
{"Value": [{"acCode": "MA", "acName": "均线", "isSys": 1}], "ErrorId": "0"}
```
