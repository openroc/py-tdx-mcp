# get_user_sector

获取自定义板块代码列表。

## 函数签名

```python
def get_user_sector() -> List[Dict]
```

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
