# refresh_cache

刷新行情缓存（最新 snapshot 和 K 线数据）。

> 如果不调用此函数，首次取 snapshot 和 K 线时系统会自动刷新一次行情。

## 函数签名

```python
def refresh_cache(market: str = 'AG', force: bool = False) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `market` | `str` | 是 | 指定刷新的市场 |
| `force` | `bool` | 是 | 是否强制刷新 |

### market 取值

| 值 | 说明 |
|------|------|
| `'AG'` | A股 |
| `'HK'` | 港股 |
| `'US'` | 美股 |
| `'QH'` | 国内期货 |
| `'QQ'` | 股票期权 |
| `'NQ'` | 新三板 |
| `'ZZ'` | 中证和国证等指数 |
| `'OF'` | 基金净值 |
| `'ZS'` | 沪深京指数 |
| `'OJ'` | 期货期权 |

> `force` 为 `false` 时，距离上次刷新不足 10 分钟则不会刷新；为 `true` 时强制刷新。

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

refresh_cache = tq.refresh_cache()
print(refresh_cache)
```

## 返回示例

```json
{
  "Error": "Refresh Cache Success.",
  "ErrorId": "0",
  "run_id": "1"
}
```
