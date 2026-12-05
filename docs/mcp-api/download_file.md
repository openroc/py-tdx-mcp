# download_file

下载特定数据文件。

## 函数签名

```python
def download_file(stock_code: str, down_time: str, down_type: int) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_code` | `str` | 是 | 证券代码 |
| `down_time` | `str` | 是 | 指定日期 |
| `down_type` | `int` | 是 | 下载类型 |

### down_type 取值

| 值 | 说明 | `down_time` |
|------|------|-------------|
| `1` | 10大股东数据文件 | 指定日期 |
| `2` | ETF申赎清单文件 | 指定日期 |
| `3` | 最近舆情信息文件 | 无效 |
| `4` | 股票综合信息文件 | 无效 |

> `down_type=1` 时，下载的文件中含指定日期所在年度的所有10大股东数据和流通股东数据。
>
> 下载的文件保存在 `.\PYPlugins\data` 文件夹。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `ErrorId` | `str` | `0` 表示成功 |
| `Msg` | `str` | 消息 |
| `run_id` | `str` | 运行 ID |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

# 下载10大股东数据
down_ptr_10 = tq.download_file(stock_code='688318.SH', down_time='20241231', down_type=1)
print(down_ptr_10)

# 下载ETF申赎数据
dowm_ptr_etf = tq.download_file(stock_code='159109.SH', down_time='20260227', down_type=2)
print(dowm_ptr_etf)
```

## 返回示例

```json
{
  "ErrorId": "0",
  "Msg": "下载十大股东数据[2025]成功。",
  "run_id": "1"
}
```
