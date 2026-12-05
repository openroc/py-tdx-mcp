# get_gpjy_value

获取股票交易数据。根据股票获取指定时间段内的股票交易数据。

> 需要先在客户端中下载股票数据包。

## 函数签名

```python
def get_gpjy_value(
    stock_list: List[str],
    field_list: List[str],
    start_time: str = '',
    end_time: str = ''
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表 |
| `field_list` | `List[str]` | 是 | 字段筛选，不能为空 |
| `start_time` | `str` | 否 | 起始时间 |
| `end_time` | `str` | 否 | 结束时间 |

## 返回值

返回 `Dict{股票代码: {字段名: [{Date, Value}]}}`。

## 常用字段说明

| 字段 | 说明 |
|------|------|
| `GP1` | 股东人数/户数 |
| `GP2` | 龙虎榜买入/卖出总计（万元） |
| `GP3` | 融资融券1 融资余额(万元) 融券余量(股) |
| `GP4` | 大宗交易 成交均价(元) 成交额(万元) |
| `GP5` | 增减持1 成交均价(元) 变动股数(股) |
| `GP6` | 陆股通持股量 |
| `GP10` | 近3月机构调研情况 |
| `GP14` | 涨停数据 涨停金额(万元) 开板次数 |
| `GP15` | 涨跌停状态 封单金额(万元) |
| `GP16` | 总市值(万元) |
| `GP21` | 股息率(%) |
| `GP27` | 人气排名 市场/行业人气排名 |
| `GP28` | 股票回购 回购均价(元) 回购数量(万股) |
| `GP44` | 股票评分 综合评分 |
| `GP45` | 评级系数 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

gp_val = tq.get_gpjy_value(
    stock_list=['688318.SH'],
    field_list=['GP1', 'GP2', 'GP3', 'GP4', 'GP5'],
    start_time='20250101',
    end_time='20250102'
)
print(gp_val)
```

## 返回示例

```python
{'688318.SH': {'GP3': [{'Date': '20250102', 'Value': ['141405.89', '11113.00']}]}}
```
