# 图片资产 source_index 缺口审计（2026-05-10）

## 问题背景

OCR 图片入库时，`investrag-source-ingest` 的图片 intake 流程只写 `extracted/*.md`，**不写 `source_index/*.md`**。长期累积导致 46 张原始图片中有 30 张缺失 source_index 条目。

## 快速审计脚本

```python
import os

os.chdir('/Users/yanggenxing/INVESTRAG')

raw_images = {}
for root, dirs, files in os.walk('01_sources/raw/images'):
    for f in files:
        if f.endswith(('.jpg', '.png', '.jpeg', '.webp')):
            raw_images[f] = os.path.join(root, f)

idx_dir = '01_sources/source_index'
unprocessed = []
for img, path in sorted(raw_images.items()):
    found = any(img in f for f in os.listdir(idx_dir) if f.endswith('.md'))
    if not found:
        unprocessed.append((img, path))

print(f"Total: {len(raw_images)} | Indexed: {len(raw_images)-len(unprocessed)} | UNPROCESSED: {len(unprocessed)}")
for img, path in unprocessed:
    print(f"  {path}")
```

## 批量补建 source_index

对于已有 extracted 但缺 source_index 的图片：

```python
import os

os.chdir('/Users/yanggenxing/INVESTRAG')
idx_dir = '01_sources/source_index'
ext_dir = '01_sources/extracted'

# 从文件名推断日期（格式：微信图片_YYYYMMDDHHMMSS_*）
def guess_date(img_name):
    import re
    m = re.search(r'(\d{8})', img_name)
    if m:
        d = m.group(1)
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    return "2026-04-30"

unprocessed_imgs = [...]  # 来自审计脚本

for img in unprocessed_imgs:
    # 找 extracted
    ext_file = next((f for f in os.listdir(ext_dir) if img in f and f.endswith('.md')), None)
    if not ext_file:
        continue

    # 读评级
    with open(os.path.join(ext_dir, ext_file)) as f:
        content = f.read()
    rating = 'C'
    for line in content.split('\n'):
        if line.startswith('rating:'):
            rating = line.split('rating:')[1].strip().strip('"')

    date_str = guess_date(img).replace('-', '')
    source_id = f"img_{img.replace('.', '_')}"
    idx_path = os.path.join(idx_dir, f"asset_{date_str}_{img}.md")

    with open(idx_path, 'w') as f:
        f.write(f"""---
source_id: {source_id}
source_type: wechat
title: "{img}"
author: 微信图片
publish_time: "{guess_date(img)}"
origin_path: 01_sources/raw/images/{guess_date(img)[:7].replace('-','-')}/{img}
extracted_path: 01_sources/extracted/{ext_file}
status: extracted
knowledge_refs: []
created: {guess_date(img)}
rating: {rating}
---

# Source Index: {img}

- source_id: {source_id}
- source_type: wechat
- 原始路径: 01_sources/raw/images/{guess_date(img)[:7].replace('-','-')}/{img}
- 抽取路径: 01_sources/extracted/{ext_file}
- 状态: extracted
- 评级: {rating}
""")
    print(f"Created: {idx_path}")
```

## source_index 条目字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `source_id` | ✅ | 格式 `img_{原图名去掉.}`，全局唯一 |
| `source_type` | ✅ | 固定 `wechat`（微信图片） |
| `title` | ✅ | 原图文件名 |
| `publish_time` | ✅ | 从文件名 `YYYYMMDD` 推断 |
| `origin_path` | ✅ | 原始图片路径 |
| `extracted_path` | ✅ | OCR 抽取笔记路径 |
| `status` | ✅ | 固定 `extracted` |
| `rating` | ✅ | 从 extracted 的 frontmatter 读取 |
| `rating_company` | ❌ | 核心标的（可选，便于快速识别） |

## 三层溯源链路检查清单

每次图片 OCR 入库后，必须确认：

```
✅ 01_sources/raw/images/YYYY-MM-DD/{图片文件}
✅ 01_sources/extracted/asset_{ts}_{原图名}.md
✅ 01_sources/source_index/asset_{date}_{原图名}.md
```

## 根因分析

`investrag-source-ingest/scripts/ingest.py` 的图片 provider（`--source-hint image` 模式）调用 OCR 工具后，直接写 extracted，**没有调用 source_index 创建逻辑**。这是 intake pipeline 的系统性缺口，需要在 provider 适配层修复。

当前 workaround：手动补建 source_index（见上方脚本）。
