# KB公司卡命名：name-first vs code-first 并存问题（2026-05-21）

## 问题现象

验证 KB 公司卡时，同一目录下存在两种命名模式混用：

| 模式 | 示例 |
|------|------|
| code-first | `300757_罗博特科.md` |
| name-first | `凯格精机_301338.md`、`仕佳光子.md` |

导致验证脚本用 `ls | grep "688808"` 找不到文件，但 `ls | grep "联讯仪器"` 能找到。

## 根因

不同来源入库时习惯不同：
- hithink 核实返回 code-first → 习惯用代码前缀
- KB 内自然创建 → 习惯用名称前缀
- subagent patch → 继承原文件已有的命名模式

## 验证正确做法

验证公司卡存在性时，**必须同时用两种模式搜索**：

```python
import os
companies_dir = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies"

def find_company_cards(name):
    """返回匹配的公司卡文件列表（两种命名模式均覆盖）"""
    return [f for f in os.listdir(companies_dir) if name in f]
```

**禁止只搜索 code-first**：
```bash
# ❌ 错误：只搜代码会漏掉 name-first 文件
ls | grep "688808"    # 找不到 "凯格精机_301338.md"
```

## subagent 命名规范

- 原卡已存在 → 继承原卡命名模式
- 新创卡 → 默认 **code-first**（`688808_联讯仪器.md`）避免混用
