# get_more_info_batch

批量获取股票更多信息（一次请求多只股票，少一次往返）。

## 函数签名

```python
def get_more_info_batch(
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
| `MainBusiness` | `str` | 主营业务 |
| `SafeValue` | `str` | 安全边际 |
| `ShineValue` | `str` | 闪光价值 |
| `ShapeValue` | `str` | 形态价值 |
| `TPFlag` | `str` | 停牌标记 |
| `ZTPrice` | `str` | 涨停价 |
| `DTPrice` | `str` | 跌停价 |
| `HqDate` | `str` | 行情日期 |
| `fHSL` | `str` | 换手率 |
| `Wtb` | `str` | 委托笔数 |
| `Zsz` | `str` | 总市值 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

more = tq.get_more_info_batch(stock_list=['688318.SH', '000001.SZ'])
print(more)
```

## 返回示例

```json
{
  "000001.SZ": {"MainBusiness": "银行业", "HqDate": "2026-12-09", "Zsz": "185000000000"},
  "688318.SH": {"MainBusiness": "医疗器械", "HqDate": "2026-12-09", "Zsz": "16000000000"},
  "ErrorId": "0"
}
```
