# get_trackzs_etf_info

根据指数代码获取跟踪它的 ETF 的信息。

## 函数签名

```python
def get_trackzs_etf_info(zs_code: str) -> List[Dict]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `zs_code` | `str` | 是 | 指数代码 |

## 返回值

| 名称 | 类型 | 说明 |
|------|------|------|
| `Code` | `str` | 证券代码 |
| `Name` | `str` | 证券名称 |
| `NowPrice` | `str` | 现价 |
| `PreClose` | `str` | 昨收 |
| `IOPV` | `str` | 净值 |
| `Zgb` | `str` | 净额（万份） |
| `Sz` | `str` | 规模（亿元） |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

trackzs_etf_info = tq.get_trackzs_etf_info(zs_code='950162.CSI')
print(trackzs_etf_info)
```

## 返回示例

```python
[
    {'Code': '589210.SH', 'Name': '科创芯片设计ETF', 'NowPrice': '1.208',
     'PreClose': '1.192', 'IOPV': '1.2071', 'Zgb': '7646.90', 'Sz': '0.92'},
    {'Code': '589070.SH', 'Name': '科创芯片设计ETF', 'NowPrice': '0.954',
     'PreClose': '0.942', 'IOPV': '0.9547', 'Zgb': '65129.30', 'Sz': '6.21'}
]
```
