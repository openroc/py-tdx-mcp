# get_financial_data

获取A股专业财务数据。

> 需要先在客户端中下载专业财务数据。

## 函数签名

```python
def get_financial_data(
    stock_list: List[str],
    field_list: List[str],
    start_time: str,
    end_time: str = '',
    report_type: str = 'announce_time'
) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，如 `["600519.SH"]` |
| `field_list` | `List[str]` | 是 | 字段筛选，不能为空，如 `['FN193', 'FN194']` |
| `start_time` | `str` | 是 | 起始时间，格式 `YYYYMMDD`，如 `'20250101'` |
| `end_time` | `str` | 否 | 结束时间，格式 `YYYYMMDD`，为空表示无限制 |
| `report_type` | `str` | 否 | 筛选方式：`announce_time`(按公告日期) 或 `tag_time`(按报告期) |

## 返回值

返回 `Dict{股票代码: DataFrame}`，DataFrame 包含以下列：

- 用户请求的财务字段（如 `FN193`, `FN194` 等）
- `announce_time`：公告日期，格式 `YYYYMMDD`
- `tag_time`：报告期截止日期，格式 `YYYYMMDD`

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

fd = tq.get_financial_data(
    stock_list=['688318.SH'],
    field_list=['FN193', 'FN194', 'FN195', 'FN196', 'FN197'],
    start_time='20250101',
    report_type='announce_time'
)
print(fd)
```

## 返回示例

```python
{
  '600519.SH': {
    'FN193': [164.82, 193.43, 166.69, 162.47],
    'FN194': [70.03, 73.19, 70.22, 69.67],
    'FN195': [15.76, 14.16, 15.60, 16.07],
    'FN196': [8.07, 8.03, 8.70, 8.71],
    'FN197': [36.99, 10.39, 19.02, 25.14],
    'announce_time': [20250403, 20250430, 20250813, 20251030],
    'tag_time': [20241231, 20250331, 20250630, 20250930]
  }
}
```

## 常用 FN 字段说明

| 字段 | 名称 | 字段 | 名称 |
|------|------|------|------|
| `FN1` | 基本每股收益 | `FN193` | 成本费用利润率 |
| `FN2` | 扣非每股收益 | `FN194` | 营业利润率 |
| `FN3` | 每股未分配利润 | `FN197` | 净资产收益率 |
| `FN4` | 每股净资产 | `FN230` | 营业收入 |
| `FN5` | 每股资本公积金 | `FN232` | 归属于母公司所有者的净利润 |
| `FN6` | 净资产收益率 | `FN234` | 经营活动产生的现金流量净额 |
| `FN40` | 资产总计 | `FN238` | 总股本 |
| `FN63` | 负债合计 | `FN240` | 已上市流通A股 |
| `FN68` | 未分配利润 | `FN263` | 股东人数 |
