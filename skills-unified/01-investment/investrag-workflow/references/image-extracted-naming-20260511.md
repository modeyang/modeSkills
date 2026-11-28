# 图片 OCR extracted/source_index 命名规范（2026-05-11 实战版）

> 基于 2026-05-11 实战记录更新：35张图片入库全程追踪。

## extracted 笔记命名

**格式**：`asset_{HHMM}_{原图名}.md`

**ts 提取**：从微信图片文件名 `_HHMMSS_NNNN_2154` 取前4位 HHMM（小时+分钟）
```
微信图片_20260510205233_164369_2154.png
  → HHMM = 2052
  → extracted = asset_2052_微信图片_20260510205233_164369_2154.png.md
```

**同一分钟多图**：同一分钟超过1张时，用完整秒级区分（如 `205233`）

## source_index 命名

**格式**：`asset_{date}_{原图名}.md`（date = YYYY-MM-DD 拍摄日期）
```
asset_2026-05-10_微信图片_20260510205233_164369_2154.png.md
```

## 批量创建 Python 脚本

```python
import re, os

def extract_ts_and_date(fname):
    """
    从微信图片文件名提取 HHMM ts 和 date。
    例: 微信图片_20260510205233_164369_2154.png
        → ts='2052', date='2026-05-10'
    """
    m = re.search(r'微信图片_(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})', fname)
    if m:
        year, month, day = m.group(1), m.group(2), m.group(3)
        hour, minute = m.group(4), m.group(5)
        return f"{hour}{minute}", f"{year}-{month}-{day}"
    return None, "2026-05-10"

# 实际使用
for img in images:
    ts, date = extract_ts_and_date(img)
    base = os.path.splitext(img)[0]
    
    extracted_fname = f"asset_{ts}_{base}.md"
    source_index_fname = f"asset_{date}_{base}.md"
```

## 评级说明

| 评级 | 入库要求 |
|------|---------|
| A-/A | extracted + 公司卡 + Signal |
| B+ | extracted + 公司卡 + Signal（如有明确投资逻辑） |
| B | extracted + 公司卡 |
| C | extracted |
| D | raw 不入 extracted |

## 批次 OCR 实战流程（2026-05-17 更新）

### 推荐批量循环
|------|------|
| 图片来源 | assets/ 目录（2026-05-10 晚间，共35张） |
| extracted | 35个（HHMM格式，如 `asset_2052_微信图片_20260510205233_164369_2154.png.md`） |
| source_index | 35个（如 `asset_2026-05-10_微信图片_20260510205233_164369_2154.png.md`） |
| Signal新建 | 14个（A-×10, B+×4） |
| log.md | 已 prepend |
