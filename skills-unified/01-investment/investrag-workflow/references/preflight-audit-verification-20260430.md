# Pre-flight Audit Phase 1 验证记录

**日期**: 2026-04-30
**问题**: Phase 1 审计脚本 substring matching 逻辑错误，导致 has_file 始终为 0

## 错误方法 vs 正确方法对比

### 错误方法（broken）
```python
# 用 extracted_bases 集合做 exact match（set membership）
extracted_bases = set()
for f in os.listdir(extracted_dir):
    if f.startswith('asset_') and f.endswith('.md'):
        inner = f[11:-3]  # 去掉 asset_YYYYMMDD_ 前缀和 .md 后缀
        extracted_bases.add(inner)

# 结果：fname = '微信图片_20260424102341_155845_2154.png'
#       extracted_bases 包含 '微信图片_20260424102341_155845_2154.png' 但无法匹配
#       因为 extracted 文件名是 'asset_20260424_102800_微信图片_20260424102341_155845_2154.png.md'
#       inner = f[11:-3] = '424_102800_微信图片_20260424102341_155845_2154' ← 不对！
has_file = 0  # 始终为 0
```

### 正确方法（fixed）
```python
# 用完整 extracted 文件名列表做 substring match
extracted_files = sorted([f for f in os.listdir(extracted_dir) if f.startswith('asset_') and f.endswith('.md')])

has_file = 0
for v in without_rating.values():
    db_file = v.get('file', '')  # e.g. '微信图片_20260424102341_155845_2154.png'
    found = any(db_file in ef for ef in extracted_files)  # substring match
    if found:
        has_file += 1
```

## 实战结果对比

| 指标 | 错误方法 | 正确方法 |
|------|---------|---------|
| has_file | 0 | 58 |
| truly_missing | 106 | 48 |
| 误判率 | 100% (把58个已处理当成未处理) | 0% |

## 根因分析

微信图片 extracted 文件名格式：
```
asset_20260424_102800_微信图片_20260424102341_155845_2154.png.md
     ^^^^^^^^^^^^^^
     6+8+1 = 15字符前缀，但中间还有时间戳(102800)不是日期(20260424)
```

原方法 `f[11:-3]` 假设前缀 `asset_YYYYMMDD_` 后直接跟原文件名，但实际是：
```
asset_YYYYMMDD_HHMMSS_原文件名.png.md
```

**不能用固定 offset 解析**，必须用 substring match。

## 验证命令

```bash
# 快速验证 DB 中某条记录的 file 字段是否在 extracted 中
python3 -c "
import json, os
db_path = '/Users/yanggenxing/INVESTRAG/01_sources/raw/assets/.processed_images.json'
extracted_dir = '/Users/yanggenxing/INVESTRAG/01_sources/extracted/'
with open(db_path) as f: db = json.load(f)
processed = db.get('processed', {})
extracted_files = [f for f in os.listdir(extracted_dir) if f.startswith('asset_') and f.endswith('.md')]
without = [(k,v) for k,v in processed.items() if not v.get('rating')]
for k,v in without[:3]:
    fname = v.get('file','')
    found = [ef for ef in extracted_files if fname in ef]
    print(f'{fname} -> found: {len(found)} {found[:1]}')
"
```
