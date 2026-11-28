# Pending Signal Candidates 批量处理工作流（2026-06-21 实战）

## 背景

当OCR脚本返回"无新增图片"时，仍需扫描 `extracted/` 目录中的 `signal_created: false` 待处理文件。这些是之前OCR处理过但未创建Signal的B+/A-级内容。

## 本次实战数据

- **OCR脚本返回**: 0 新增图片（7张已处理跳过）
- **pending candidates**: 35个（最近3天 `signal_created: false`）
- **B+/A-级**: 19个
- **最终创建Signal**: 5个（按主题聚合）

## 关键发现

### 1. Pending Candidates 扫描

```bash
# 查找最近3天的 pending candidates
find ~/INVESTRAG/01_sources/extracted -name "*.md" -mtime -3 -exec grep -l "signal_created: false" {} \; 2>/dev/null

# 筛选 B+/A- 级
find ~/INVESTRAG/01_sources/extracted -name "*.md" -mtime -3 -exec grep -l "signal_created: false" {} \; | while read f; do 
  rating=$(grep "rating:" "$f" | head -1 | awk '{print $2}')
  if [ "$rating" = "B+" ] || [ "$rating" = "A-" ] || [ "$rating" = "A" ]; then 
    echo "$f"
  fi
done
```

### 2. 同源多图片的Signal聚合

**大猫(damao_20260617)系列图片特征**：
- 19张图片来自同一博主
- 内容分散在5个独立主题（VC涨价/TGV/精智达/陶瓷材料/电子化学品）
- 同一主题可能有多个版本（如img_01和img_00都是TGV主题）

**聚合决策**：
- 强相关（同主题不同版本）→ 1个聚合Signal
- 弱相关（同产业链不同逻辑）→ 2-4个拆分Signal
- 完全独立（跨产业链）→ 每主题1个Signal

**本次结果**：19张 → 5个聚合Signal（VC涨价/TGV/精智达/陶瓷/电子化学品）

### 3. Signal创建后的signal_created更新（关键遗漏点！）

**问题**：创建Signal后必须批量更新所有相关extracted文件的 `signal_created: false → true`。

**正确流程**：
```python
import os

# 列出所有需要更新的extracted文件（包括同主题重复文件）
extracted_files = [
    "asset_20260619_010030_img_06.md",
    "asset_20260618_230014_img_01.md",
    "asset_20260618_200051_img_00.md",
    # ... 同主题的多个版本都要更新
]

for fpath in extracted_files:
    if os.path.exists(fpath):
        with open(fpath, 'r', encoding='utf-8') as f:
            content = f.read()
        
        if "signal_created: false" in content:
            content = content.replace("signal_created: false", "signal_created: true")
            with open(fpath, 'w', encoding='utf-8') as f:
                f.write(content)
            print(f"✅ Updated: {os.path.basename(fpath)}")
```

**重要**：同主题的重复文件（如img_03/img_04都是调研速递）也要更新，避免下次扫描时重复处理。

## 完整工作流模板

```python
# Step 1: 扫描 pending candidates
candidates = scan_pending_candidates(mtime=-3)

# Step 2: 筛选 B+/A- 级
bplus_candidates = [f for f in candidates if get_rating(f) in ['B+', 'A-', 'A', 'A+']]

# Step 3: 按主题聚合
themes = group_by_theme(bplus_candidates)

# Step 4: 创建聚合Signal
for theme, files in themes.items():
    create_aggregated_signal(theme, files)

# Step 5: 批量更新signal_created（关键！）
update_signal_created(all_processed_files)
```

## 常见陷阱

1. **只更新主文件，漏掉同主题重复文件**
   - 同一图片可能有多个OCR处理版本（如tesseract+mimo-v2.5-pro）
   - 必须更新所有版本的 `signal_created`

2. **忘记更新导致重复处理**
   - 下次cron扫描时会再次发现这些文件
   - 造成Signal重复创建

3. **未按主题聚合导致Signal碎片化**
   - 19张图片如果一对一创建19个Signal，会造成KB膨胀
   - 应聚合成5个主题Signal
