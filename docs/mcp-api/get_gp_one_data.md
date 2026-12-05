# get_gp_one_data

获取股票的单个数据。

## 函数签名

```python
def get_gp_one_data(stock_list: List[str], field_list: List[str]) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表 |
| `field_list` | `List[str]` | 是 | 字段筛选，不能为空 |

> 字段以 `GO` 开头（gp one 的首字母），如 `GO47` 表示第 47 号个股数据。

## 常用字段说明

| 字段 | 说明 |
|------|------|
| `GO1` | 发行价(元) |
| `GO2` | 总发行数量(万股) |
| `GO3` | 一致预期目标价(元) |
| `GO4` | 一致预期T年度 |
| `GO5` | 一致预期T年每股收益 |
| `GO6` | 一致预期T+1年每股收益 |
| `GO7` | 一致预期T+2年每股收益 |
| `GO26` | 最新解禁日(YYMMDD) |
| `GO27` | 最新解禁数量（万股） |
| `GO33` | 最新总股本（万股） |
| `GO34` | 最新实际流通A股（万股） |
| `GO35~GO39` | 最新业绩预告（报告期、归母净利润上下限、增减幅上下限） |
| `GO40~GO41` | 最新业绩快报（报告期、归母净利润） |
| `GO42~GO43` | 分红募资（派现总额、募资总额） |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

go = tq.get_gp_one_data(
    stock_list=['688318.SH'],
    field_list=['GO1', 'GO2', 'GO3', 'GO4', 'GO5']
)
print(go)
```

## 返回示例

```python
{'688318.SH': {'GO1': '107.41', 'GO2': '1667.00', 'GO3': '0.00', 'GO4': '2025.00', 'GO5': '1.74'}}
```
