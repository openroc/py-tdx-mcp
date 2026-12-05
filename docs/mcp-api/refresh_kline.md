# refresh_kline

刷新历史 K 线缓存。

如果本地没有下载完整的日线等数据，可以调用此函数定向下载某些品种某些周期的历史 K 线数据。

## 函数签名

```python
def refresh_kline(stock_list: List[str], period: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 证券代码列表，格式为 6 位数+市场后缀（`.SH`/`.SZ`/`.BJ` 等） |
| `period` | `str` | 是 | 周期：`'1d'` 日线、`'1m'` 一分钟线、`'5m'` 五分钟线 |

> 仅支持这三种周期，其它周期的数据均由这三种数据生成。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `ErrorId` | `str` | `0` 表示成功 |
| `Error` | `str` | 错误信息 |
| `run_id` | `str` | 运行 ID |

> 使用后会在客户端弹出刷新数据的加载界面，加载完成后才会有返回。

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

refresh_kline = tq.refresh_kline(stock_list=['688318.SH'], period='1d')
print(refresh_kline)
```

## 返回示例

```json
{
  "Error": "refresh kline cache success.",
  "ErrorId": "0",
  "run_id": "1"
}
```

> 注意：如果在盘中交易时间段下载 `1m` 和 `5m` 分钟线，只能下载到截止上个交易日的数据。
