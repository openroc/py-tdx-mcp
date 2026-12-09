# get_stock_info_batch

批量获取证券基础信息（一次请求多只股票，少一次往返）。

## 函数签名

```python
def get_stock_info_batch(
    stock_list: List[str] = [],
    field_list: List[str] = [],
    return_df: bool = False
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `['688318.SH', '000001.SZ']` |
| `field_list` | `List[str]` | 否 | 字段筛选，传空返回全部 |

> 返回值按股票代码索引：`{"688318.SH": {字段: 值}, ...}`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `Name` | `str` | 证券名称 |
| `Unit` | `str` | 交易单位 |
| `MinPrice` | `str` | 最小报价单位 |
| `ActiveCapital` | `str` | 流通股本 |
| `BelongHS300` | `str` | 是否属于沪深300 |
| `BelongRZRQ` | `str` | 是否属于融资融券标的 |
| `BelongHSGT` | `str` | 是否属于沪股通标的 |
| `IsSTGP` | `str` | 是否是ST股票 |
| `HSStockKind` | `str` | 沪深市场品种 |
| `rs_hyname` | `str` | 行业名称 |
| `tdx_dyname` | `str` | 板块名称 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

infos = tq.get_stock_info_batch(stock_list=['688318.SH', '000001.SZ'])
print(infos)
```

## 返回示例

```json
{
  "000001.SZ": {"Name": "平安银行", "Unit": "100", "ActiveCapital": "19405918198"},
  "688318.SH": {"Name": "普门科技", "Unit": "1", "ActiveCapital": "271200000"},
  "ErrorId": "0"
}
```
