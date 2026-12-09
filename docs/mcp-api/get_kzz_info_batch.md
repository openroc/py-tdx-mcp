# get_kzz_info_batch

批量获取可转债基础信息（含转股价、评级、赎回与回售条款、溢价率）。

## 函数签名

```python
def get_kzz_info_batch(
    stock_list: List[str] = [],
    field_list: List[str] = [],
    return_df: bool = False
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 可转债代码列表，如 `['113052.SH', '123107.SZ']` |
| `field_list` | `List[str]` | 否 | 字段筛选，传空返回全部 |

> 上游签名里的 `return_df`（返回 DataFrame）在 MCP 层没有对应形态，故未列出。

> 返回值按可转债代码索引：`{"113052.SH": {字段: 值}, ...}`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `SetCode` | `str` | 证券市场 |
| `KZZCode` | `str` | 可转债代码 |
| `KZZName` | `str` | 可转债名称 |
| `HSCode` | `str` | 正股代码 |
| `HSName` | `str` | 正股名称 |
| `AGNow` | `str` | 正股当前价格 |
| `ZGPrice` | `str` | 转股价格 |
| `CurRate` | `str` | 当期利率 |
| `RestScope` | `str` | 剩余规模(万) |
| `PutBack` | `str` | 回售触发价 |
| `ForceRedeem` | `str` | 强赎触发价 |
| `ZGDate` | `str` | 转股日 |
| `EndPrice` | `str` | 到期价 |
| `EndDate` | `str` | 到期日期 |
| `ZGRate` | `str` | 转股比率% |
| `RealValue` | `str` | 纯债价值 |
| `ExpireYield` | `str` | 到期收益率% |
| `KZZScore` | `str` | 可转债评级 |
| `HSScore` | `str` | 主体评级 |
| `RedeemDate` | `str` | 赎回登记日期 |
| `RedeemPrice` | `str` | 赎回价格 |
| `PutDate` | `str` | 回售申报起始日期 |
| `PutPrice` | `str` | 回售价格 |
| `ZGCode` | `str` | 转股代码 |
| `ZGValue` | `str` | 转股价值 |
| `KZZNow` | `str` | 可转债当前价格 |
| `KZZYj` | `str` | 溢价率 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

kzz_list = tq.get_kzz_info_batch(stock_list=['113052.SH', '123107.SZ'])
print(kzz_list)
```

## 返回示例

```json
{
  "113052.SH": {
    "KZZCode": "113052", "KZZName": "兴业转债", "HSCode": "601166",
    "ZGPrice": "20.130", "CurRate": "2.300", "KZZNow": "111.151"
  },
  "123107.SZ": {
    "KZZCode": "123107", "KZZName": "温氏转债", "HSCode": "300498",
    "ZGPrice": "16.090", "CurRate": "2.000", "KZZNow": "110.386"
  },
  "ErrorId": "0"
}
```
