# print_to_tdx

将计算数据导出到通达信客户端展示。

## 函数签名

```python
def print_to_tdx(
    df_list: list[pd.DataFrame],
    sp_name: str = "",
    xml_filename: str = "",
    jsn_filenames: list[str] = None,
    vertical: int = None,
    horizontal: int = None,
    height: list[str | float] = None,
    table_names: list[str] = None
) -> None
```

## 参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `df_list` | `list[pd.DataFrame]` | 是 | 多组数据的 DataFrame 列表，每组对应 1 个 DataFrame；每个 DataFrame 非空且第一列为日期，后续列为指标/因子名称 |
| `sp_name` | `str` | 否 | 生成 `.sp` 文件的名称前缀，为空时默认生成 `python.sp` |
| `xml_filename` | `str` | 否 | 生成的 `xml` 文件名（需包含 `.xml` 后缀），为空会影响通达信面板配置关联 |
| `jsn_filenames` | `list[str]` | 是 | 每组数据对应的 `.jsn` 文件名列表，长度需与 `df_list` 一致 |
| `vertical` | `int` | 否 | 纵向排列的 table 组数（≥1），与 `horizontal` 二选一 |
| `horizontal` | `int` | 否 | 横向排列的 table 组数（≥1），优先级高于 `vertical` |
| `height` | `list[str \| float]` | 否 | 自定义每组 gridctrl 高度列表，长度需等于组数；元素为高度占比（0-1 之间） |
| `table_names` | `list[str]` | 否 | 每组展示面板的标题列表，长度需等于组数；元素为空时自动使用对应 `jsn_filenames` 的前缀 |

> `df_list`、`jsn_filenames` 长度必须与 `vertical`/`horizontal` 指定的组数完全一致，否则会抛出 `ValueError` 异常。
>
> 未指定 `vertical`/`horizontal` 时，默认按 1 组纵向排列展示。

## 示例

```python
from tqcenter import tq
import pandas as pd

tq.initialize(__file__)

# 示例 DataFrame
df1 = pd.DataFrame({'日期': ['20251215', '20251216'], '指标A': [100, 110]})
df2 = pd.DataFrame({'日期': ['20251215', '20251216'], '指标B': [200, 210]})

tq.print_to_tdx(
    df_list=[df1, df2],
    sp_name='my_strategy',
    xml_filename='my_strategy.xml',
    jsn_filenames=['data1.jsn', 'data2.jsn'],
    horizontal=2,
    table_names=['面板A', '面板B']
)
```
