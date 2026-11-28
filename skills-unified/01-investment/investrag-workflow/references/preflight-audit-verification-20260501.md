# Pre-flight Audit — 实战验证记录（2026-05-01）

## 数据库结构

`.processed_images.json` 结构：
```json
{
  "processed": {
    "md5_hash_1": {
      "file": "微信图片_20260424102341_155845_2154.png",  // 原始文件名
      "rating": "B+",
      "rating_reason": "...",
      "extracted_at": "2026-05-01T...",
      "output": null  // ⚠️ 可能是null，不等于文件不存在
    }
  }
}
```

**关键发现**：早期会话创建的 `output` 字段可能与实际文件路径不匹配。

实际文件：`asset_20260424_102800_微信图片_20260424102341_155845_2154.md`
DB output：可能是 `extracted/asset_20260424_微信图片_20260424102341_155845_2154.png.md`（格式不一致）

## 审计命令（已验证）

### Phase 1：DB 基础审计
```python
python3 -c "
import json, os

assets_dir = '/Users/yanggenxing/INVESTRAG/01_sources/raw/assets/'
db_path = os.path.join(assets_dir, '.processed_images.json')
extracted_dir = '/Users/yanggenxing/INVESTRAG/01_sources/extracted/'

with open(db_path, 'r') as f:
    db = json.load(f)
processed = db.get('processed', {})

extracted_files = sorted([f for f in os.listdir(extracted_dir) 
                          if f.startswith('asset_') and f.endswith('.md')])

without_rating = {k:v for k,v in processed.items() if not v.get('rating')}
has_file = 0
for v in without_rating.values():
    db_file = v.get('file', '')
    found = any(db_file in ef for ef in extracted_files)
    if found:
        has_file += 1

truly_missing = len(without_rating) - has_file
print(f'Total in DB: {len(processed)}')
print(f'With rating: {len(processed) - len(without_rating)}')
print(f'Without rating: {len(without_rating)}')
print(f'  └─ has extracted file: {has_file}')
print(f'  └─ truly missing OCR: {truly_missing}')
"
```

**输出示例（2026-05-01）**：
```
Total in DB: 137
With rating: 137
Without rating: 0
  └─ has extracted file: 0
  └─ truly missing OCR: 0
```

### Phase 2：B+/A items missing extracted files（关键检查！）
```python
python3 -c "
import json, os

assets_dir = '/Users/yanggenxing/INVESTRAG/01_sources/raw/assets/'
db_path = os.path.join(assets_dir, '.processed_images.json')
extracted_dir = '/Users/yanggenxing/INVESTRAG/01_sources/extracted/'

with open(db_path, 'r') as f:
    db = json.load(f)
processed = db.get('processed', {})

extracted_files = sorted([f for f in os.listdir(extracted_dir) 
                          if f.startswith('asset_') and f.endswith('.md')])

b_plus_missing = []
for k, v in processed.items():
    if v.get('rating') in ['B+', 'A']:
        db_file = v.get('file', '')
        found = any(db_file in ef for ef in extracted_files)
        if not found:
            b_plus_missing.append((k, v))

print(f'B+/A items with rating but missing extracted file: {len(b_plus_missing)}')
for k, v in b_plus_missing:
    print(f'  {v.get(\"file\")} | rating={v.get(\"rating\")}')
"
```

**输出示例（2026-05-01）**：找到18个 B+/A items 缺失 extracted 文件

### Phase 3：确认图片文件存在
```python
python3 -c "
import os, json

assets_dir = '/Users/yanggenxing/INVESTRAG/01_sources/raw/assets/'
db_path = os.path.join(assets_dir, '.processed_images.json')

with open(db_path, 'r') as f:
    db = json.load(f)
processed = db.get('processed', {})

for k, v in list(processed.items())[:5]:
    fname = v.get('file', '')
    path = os.path.join(assets_dir, fname)
    print(f'{fname}: exists={os.path.exists(path)}')
"
```

### Phase 4：决策树
```
DB审计 → truly_missing > 0?
    ├─ Yes → 执行完整OCR工作流
    └─ No → 检查 B+ missing extracted
            ├─ B+ items exist → 立即对这N个文件执行OCR
            └─ B+ items not exist → [SILENT] 返回
```

## 实战结果（2026-05-01）

| 指标 | 数量 |
|------|------|
| Total in DB | 137 |
| With rating | 137 |
| Without rating | 0 |
| B+/A with missing extracted | 18 |
| 真正需要新OCR | 0（但有18个需要补采） |

**结论**：所有137条记录已有rating，但其中18个B+/A记录的extracted文件实际不存在。说明前序会话创建了rating但未完成文件写入，或写入了错误路径。

## 根因分析

`output` 字段问题：
```python
# DB entry for 4b8a6293eaaa1832b7cc7dbef342368e:
{
  "file": "微信图片_20260424102341_155845_2154.png",
  "rating": "B+",
  "output": None  # ← null！但文件实际存在
}

# 实际 extracted 文件：
# asset_20260424_102800_微信图片_20260424102341_155845_2154.md
# 注意 timestamp prefix: 102800（不是从文件名解析出来的）
```

**教训**：不能依赖 `output` 字段判断文件是否存在，必须用 substring match（`db_file in ef`）。

## subprocess 并行限制

```python
# 超过3个并行任务会报错：
# "Too many tasks: N provided, but max_concurrent_children is 3"
# 解法：分批，每批≤3个任务
```
