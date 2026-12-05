# get_more_info

获取指定股票更细节的信息。

## 函数签名

```python
def get_more_info(stock_code: str, field_list: List = []) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 股票代码，如 `688318.SH` |
| `field_list` | `List[str]` | 否 | 字段筛选，传空则返回全部 |

## 返回值

| 数据 | 类型 | 说明 |
|------|------|------|
| `MainBusiness` | `str` | 主营构成 |
| `SafeValue` | `str` | 安全分 |
| `ShineValue` | `str` | 亮点数 |
| `ShapeValue` | `str` | 短期形态+中期形态+长期形态 编号 |
| `TPFlag` | `str` | 停牌标识 |
| `ZTPrice` | `str` | 涨停价 |
| `DTPrice` | `str` | 跌停价 |
| `HqDate` | `str` | 行情日期 |
| `fHSL` | `str` | 换手率 |
| `fLianB` | `str` | 量比 |
| `Wtb` | `str` | 委比 |
| `Zsz` | `str` | 总市值（亿） |
| `Ltsz` | `str` | 流通市值（亿） |
| `vzangsu` | `str` | 量涨速 |
| `Fzhsl` | `str` | 分钟换手率 |
| `FzAmo` | `str` | 2分钟金额（万元） |
| `VOpenZAF` | `str` | 抢筹涨幅 |
| `ZAF` | `str` | 涨幅 |
| `ZAFYesterday` | `str` | 昨日涨幅 |
| `ZAFPre2D` | `str` | 前天涨幅 |
| `ZAFPre5` | `str` | 5日涨幅 |
| `ZAFPre10` | `str` | 10日涨幅 |
| `ZAFPre20` | `str` | 20日涨幅 |
| `ZAFPre30` | `str` | 30日涨幅 |
| `ZAFPre60` | `str` | 60日涨幅 |
| `ZAFYear` | `str` | 年初至今涨幅 |
| `ZAFPreMyMonth` | `str` | 涨幅(本月来) |
| `ZAFPreOneYear` | `str` | 涨幅(一年来) |
| `Zjl` | `str` | 主买净额(万元) |
| `Zjl_HB` | `str` | 主力净流入(万元) |
| `TotalBVol` | `str` | 总买量 |
| `TotalSVol` | `str` | 总卖量 |
| `BCancel` | `str` | 总撤买量 |
| `SCancel` | `str` | 总撤卖量 |
| `L2TicNum` | `str` | L2逐笔成交数 |
| `L2OrderNum` | `str` | L2逐笔委托数 |
| `FCAmo` | `str` | 封单额(万元) |
| `FCb` | `str` | 封成比 |
| `OpenAmo` | `str` | 开盘金额(万元) |
| `OpenZTBuy` | `str` | 竞价涨停买入金额(万元) |
| `OpenAmoPre1` | `str` | 昨开盘金额(万元) |
| `OpenVolPre1` | `str` | 昨开盘量 |
| `CJJEPre1` | `str` | 昨成交额(万元) |
| `CJJEPre3` | `str` | 3日成交额(万元) |
| `FDEPre1` | `str` | 昨封单额(万元) |
| `FDEPre2` | `str` | 前封单额(万元) |
| `ZTGPNum` | `str` | 板块指数的涨停家数 |
| `LastStartZT` | `str` | 几天 |
| `LastZTHzNum` | `str` | 几板 |
| `EverZTCount` | `str` | 连板天 |
| `ConZAFDateNum` | `str` | 连涨天数 |
| `YearZTDay` | `str` | 年涨停天数 |
| `MA5Value` | `str` | 5日均价 |
| `HisHigh` | `str` | 52周最高 |
| `HisLow` | `str` | 52周最低 |
| `IPO_Price` | `str` | 发行价 |
| `More_YJL` | `str` | ETF/LOF溢价率 |
| `BetaValue` | `str` | 贝塔系数 |
| `DynaPE` | `str` | 动态市盈率 |
| `MorePE` | `str` | 市盈率 |
| `StaticPE_TTM` | `str` | 市盈率(TTM) |
| `DYRatio` | `str` | 股息率 |
| `PB_MRQ` | `str` | 市净率(MRQ) |
| `IsT0Fund` | `str` | 是否T+0基金 |
| `IsZCZGP` | `str` | 是否注册制A股 |
| `IsKzz` | `str` | 是否可转债 |
| `Kzz_HSCode` | `str` | 可转债对应的正股代码 |
| `FreeLtgb` | `str` | 自由流通股本(万) |
| `Yield` | `str` | 应计利息(债券) |
| `KfEarnMoney` | `str` | 扣非净利润(万元) |
| `RDInputFee` | `str` | 研发费用(万元) |
| `CashZJ` | `str` | 货币资金(万元) |
| `PreReceiveZJ` | `str` | 合同负债(万元) |
| `OtherQYJzc` | `str` | 其它权益工具(万元) |
| `StaffNum` | `str` | 员工人数 |
| `RecentReleaseDate` | `str` | 最近解禁日 |
| `RecentDZDate` | `str` | 最近定增日 |
| `ReportDate` | `str` | 最近财报公告日期 |
| `ZTDate_Recent` | `str` | 近2年最近涨停板日期 |
| `DTDate_Recent` | `str` | 近2年最近跌停板日期 |
| `TopDate_Recent` | `str` | 近2年最近龙虎榜日期 |
| `StopJYDate_Recent` | `str` | 最近停牌日期 |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

more_info = tq.get_more_info(stock_code='688318.SH', field_list=[])
print(more_info)
```

## 返回示例

```json
{
  "MainBusiness": "软件服务收入",
  "SafeValue": "98",
  "ShineValue": "3",
  "ShapeValue": "101308",
  "TPFlag": "0",
  "ZTPrice": "151.62",
  "DTPrice": "101.08",
  "ZAF": "1.02",
  "Zsz": "326.91",
  "Ltsz": "326.91",
  "fHSL": "0.86",
  "DynaPE": "133.10",
  "PB_MRQ": "8.82"
}
```

> 涨停跌停判断：用 `FCAmo` 字段判断。大于 0 是涨停，小于 0 是跌停。
