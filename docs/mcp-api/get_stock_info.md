# get_stock_info

获取证券基本信息。

## 函数签名

```python
def get_stock_info(stock_code: str, field_list: List = []) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码，如 `688318.SH` |
| `field_list` | `List[str]` | 否 | 字段筛选，传空返回全部 |

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `Name` | `str` | 证券名称 |
| `Unit` | `str` | 交易单位 |
| `MinPrice` | `str` | 最小价格变动 |
| `ActiveCapital` | `str` | 流通股本（万股） |
| `BelongHS300` | `str` | 是否属于沪深300：`0` 否，`1` 是 |
| `BelongRZRQ` | `str` | 是否融资融券标的 |
| `BelongHSGT` | `str` | 是否属于沪深股通 |
| `IsSTGP` | `str` | 是否ST股票 |
| `HSStockKind` | `str` | 品种类型：`0` 指数，`1` A股主板，`2` 北证A股，`3` 创业板，`4` 科创板 |
| `rs_hyname` | `str` | 行业名称 |
| `tdx_dyname` | `str` | 地域名称 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

info = tq.get_stock_info(stock_code='688318.SH', field_list=[])
print(info)
```

## 返回示例

```json
{
  "Name": "财富趋势",
  "Unit": "100",
  "MinPrice": "0.01",
  "ActiveCapital": "25611.94",
  "BelongHS300": "0",
  "BelongRZRQ": "1",
  "BelongHSGT": "1",
  "IsSTGP": "0",
  "HSStockKind": "4",
  "rs_hyname": "软件服务",
  "tdx_dyname": "深圳板块",
  "ErrorId": "0"
}
```
