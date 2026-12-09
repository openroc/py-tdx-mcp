# get_user_sector

获取自定义板块代码列表。

## 函数签名

```python
def get_user_sector(block_bond: int = 0) -> List[Dict]
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `block_bond` | `int` | 否 | 板块类别：0=股票、1=债券、2=主体，默认 0 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

user_list = tq.get_user_sector()
print(user_list)
print(len(user_list))
```

## 返回示例

```python
[{'Code': 'CSBK', 'Name': '测试板块'}, {'Code': 'CSBK2', 'Name': '测试板块2'}]
```
