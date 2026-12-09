# get_pricevol

批量获取指定股票集的前收盘价、现价、涨幅和总量。

## 函数签名

```python
def get_pricevol(stock_list: List[str] = []) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `['600000.SH', '000001.SZ']` |

> 返回值按证券代码索引：`{"600000.SH": {字段: 值}, ...}`。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `LastClose` | `str` | 前收盘价 |
| `Now` | `str` | 现价 |
| `Zaf` | `str` | 涨幅（%） |
| `Volume` | `str` | 总量 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

pricevol = tq.get_pricevol(stock_list=['600000.SH', '000001.SZ'])
print(pricevol)
```

## 返回示例

```json
{
  "600000.SH": {"LastClose": "10.27", "Now": "10.30", "Zaf": "0.29", "Volume": "270707"},
  "000001.SZ": {"LastClose": "12.19", "Now": "12.12", "Zaf": "-0.57", "Volume": "970724"},
  "ErrorId": "0"
}
```
