# get_mainwnd_info

返回通达信客户端主窗口当前显示的证券与视图信息（含当前代码、名称、视图类型、
主窗口与活动视图矩形）。

## 函数签名

```python
def get_mainwnd_info() -> Dict
```

## 参数

无。

## 返回值

| 字段 | 类型 | 说明 |
|------|------|------|
| `ViewStr` | `str` | 视图标识，如 `Com2` |
| `Title` | `str` | 窗口标题，如 `版面-OR` |
| `Code` | `str` | 当前显示的证券/板块代码 |
| `Name` | `str` | 当前显示的证券/板块名称 |
| `GPType` | `int` | 证券类型 |
| `BlockType` | `int` | 板块类型 |
| `MainPad` | `int` | 主窗口页签号 |
| `Url` | `str` | 关联地址 |
| `MainFrameRect` | `List[int]` | 主窗口矩形 `[left, top, right, bottom]` |
| `ActiveViewRect` | `List[int]` | 活动视图矩形 `[left, top, right, bottom]` |
| `PadInfo` | `Dict` | 页签信息（`PadName`/`PadCode`/`PadOrder`/`ClickType`/`IsForeground` 等） |

## 示例

```python
from tqcenter import tq

tq.initialize(__file__)

info = tq.get_mainwnd_info()
print(info)
```

## 返回示例

```json
{
  "ViewStr": "Com2", "Title": "版面-OR", "Code": "881326.SH", "Name": "消费电子",
  "GPType": 18, "BlockType": -1, "MainPad": 0, "Url": "",
  "MainFrameRect": [-3, -4, 2562, 1412],
  "ActiveViewRect": [-3, 22, 2562, 1391],
  "PadInfo": {"PadName": "OR", "PadCode": "OR", "PadOrder": 1, "IsForeground": 1}
}
```
