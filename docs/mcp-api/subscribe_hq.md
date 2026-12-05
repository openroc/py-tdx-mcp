# subscribe_hq

订阅股票实时行情更新。

## 函数签名

```python
def subscribe_hq(stock_list: List[str], callback: Callable) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `stock_list` | `List[str]` | 是 | 订阅的证券代码，最多 100 条 |
| `callback` | `Callable` | 是 | 回调函数，收到更新时调用 |

回调函数格式：`on_data(data: Dict)`，data 格式为：

```python
{"Code": "XXXXXX.XX", "ErrorId": "0", ...}
```

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `ErrorId` | `str` | `0` 表示订阅成功 |
| `Error` | `str` | 错误信息 |
| `run_id` | `str` | 运行 ID |

## 示例

```python
from tqcenter import tq
import json

tq.initialize(__file__)

def my_callback_func(data_str):
    print("收到更新:", data_str)
    code_json = json.loads(data_str)
    code = code_json.get('Code')
    print(f"股票代码: {code}")

    # 获取最新行情
    report_ptr = tq.get_report_data(code)
    print(report_ptr)
    return None

# 订阅实时更新
sub_hq = tq.subscribe_hq(stock_list=['688318.SH'], callback=my_callback_func)
print(sub_hq)
```

## 返回示例

```json
{
  "Error": "订阅688318.SH更新成功.",
  "ErrorId": "0",
  "run_id": "1"
}
```

> 注意：收到更新时策略需要正在运行。
