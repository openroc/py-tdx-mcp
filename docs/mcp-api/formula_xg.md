# formula_xg

调用通达信**条件选股公式**并返回计算结果。

## 函数签名

```python
def formula_xg(
    formula_name: str = '',
    formula_arg: str = ''
) -> Dict
```

> 公式必须在客户端里已经安装（可用 `formula_get_all` 查看清单）。
>
> 公式计算需要先给客户端喂一批K线数据。本 MCP 把"设置公式数据"和"计算公式"
> 合并成一次调用（数据设置状态保存在客户端连接里，不能跨调用传递），
> 所以比上游 tqcenter 多出 `stock_code` / `stock_period` / `count` 等参数。

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `formula_name` | `str` | 是 | 公式名称，如 `UPN` |
| `formula_arg` | `str` | 否 | 公式参数，逗号分隔的纯数字，如 `3`（最多 16 个） |
| `xsflag` | `int` | 否 | 数据精度，小于 0 表示默认精度 |
| `stock_code` | `str` | 是 | 参与计算的股票代码，如 `688318.SH` |
| `stock_period` | `str` | 否 | 参与计算的K线周期，默认 `1d` |
| `start_time` | `str` | 否 | 开始时间，`YYYYMMDD` |
| `end_time` | `str` | 否 | 结束时间，`YYYYMMDD` |
| `count` | `int` | 否 | 参与计算的K线数量，默认 20，0 表示全部 |
| `dividend_type` | `int` | 否 | 复权类型：0=不复权、1=前复权、2=后复权 |

## 返回值

返回 `{"ErrorId": "0", "Value": {选股结果名: [值, ...]}}`，结果名由公式决定，
例如 UPN 公式输出 `UP3`：

| 字段 | 类型 | 说明 |
|------|------|------|
| `UP3` | `List[str]` | UPN 公式的选股结果（公式不同，字段名不同） |

> 条件选股公式在某些客户端上不返回数据，此时 `Value` 为空对象。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

res = tq.formula_xg(formula_name='UPN', formula_arg='3')
print(res)
```

## 返回示例

```json
{"Value": {"UP3": [null, null, 0.0, 0.0]}, "ErrorId": "0"}
```
