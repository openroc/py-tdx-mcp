# get_subscribe_hq_stock_list

获得当前策略订阅的股票列表。

## 函数签名

```python
def get_subscribe_hq_stock_list() -> List[str]
```

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

sub_list = tq.get_subscribe_hq_stock_list()
print(sub_list)
```

## 返回示例

```python
['600519.SH']
```
