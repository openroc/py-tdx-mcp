# exec_to_tdx

客户端根据入参执行指定功能。

## 函数签名

```python
def exec_to_tdx(url: str) -> Dict
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `url` | `str` | 是 | 功能调用串或网址，须以 `http://www.treeid` 开头 |

## 主要功能串

| 功能串 | 说明 | 示例 |
|--------|------|------|
| `inhttp` | 内部打开 | `http://www.treeid/inhttp://...` |
| `dlghttp` | 内部对话框打开 | `http://www.treeid/dlghttp://...&tdxmyietitle=标题&tdxmyiewidth=500&tdxmyieheight=300&noborder=0` |
| `localurl` | 内部打开（非对话框） | `http://www.treeid/localurl c:\pa\tips.html...` |
| `dlglocalurl` | 内部打开（对话框） | `http://www.treeid/dlglocalurl c:\pa\tips.mht...` |
| `code_` | 进入某只股票 | `http://www.treeid/code_688318.SH` |
| `breed_` | 到某个品种 | `http://www.treeid/breed_1#688318`（市场：0# 沪市，1# 深市，2# 京市） |
| `zb_` | 指标公式 | `http://www.treeid/zb_MACD` |
| `exp_` | 专家系统公式 | `http://www.treeid/exp_...` |
| `padcode_` | 进入用户定制版面 | `http://www.treeid/padcode_版面简称` |
| `ZXG` | 自选股列表 | `http://www.treeid/ZXG` |
| `ETF` | ETF基金 | `http://www.treeid/ETF` |
| `HK` | 显示港股 | `http://www.treeid/HK` |
| `QH` | 显示期货 | `http://www.treeid/QH` |
| `MAINQH` | 显示主力期货合约 | `http://www.treeid/MAINQH` |
| `SORT67` | 排行（67） | `http://www.treeid/SORT67` |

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

exec_res1 = tq.exec_to_tdx(url='http://www.treeid/MAINQH')
exec_res2 = tq.exec_to_tdx(url='http://www.treeid/dlghttp://www.tdx.com.cn')
print(exec_res2)
```

## 返回示例

```json
{'ErrorId': '0', 'Msg': 'http://www.treeid/dlghttp://www.tdx.com.cn', 'run_id': '1'}
```
