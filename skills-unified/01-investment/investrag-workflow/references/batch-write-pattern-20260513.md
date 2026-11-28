# 批量写入模式（2026-05-13 实战验证）

## 场景
一次性处理 16 张图片时，逐个 write_file/write 会产生 16×N 次工具调用，效率低下。

## 推荐模式：execute_code 批量写入

将同一批次的所有文件写入合并为**单次 execute_code 调用**，一次生成 extracted + source_index 全部文件。

```python
images = [
    {"filename": "微信图片_XXX.png", "date": "2026-05-12", "ts": "1112", "rating": "B+", "title": "标题"},
    # ... 16 items
]

# 批量写 extracted
extracted_dir = "/Users/yanggenxing/INVESTRAG/01_sources/extracted"
for img in images:
    path = f"{extracted_dir}/asset_{img['ts']}_{img['filename']}.md"
    with open(path, 'w') as f:
        f.write(img['content'])

# 批量写 source_index
source_index_dir = "/Users/yanggenxing/INVESTRAG/01_sources/source_index"
for img in images:
    path = f"{source_index_dir}/asset_{img['date']}_{img['filename']}.md"
    with open(path, 'w') as f:
        f.write(source_index_content)
```

**效果**：32 文件写入 → 1 次工具调用。

## 同样适用于
- Signal 文件批量创建
- 公司卡 patch 前的批量读取
- log.md prepend

## 注意事项
- 所有文件内容必须在 Python 脚本中完整拼装（不适合超大批量如 100+ 文件）

## 关键陷阱：HHMM vs HHMMSS 提取错误（2026-05-13 发现）

**症状**：公司卡 evidence_refs 中出现 `asset_1112_`、`asset_212133_` 等错误前缀，但实际 extracted 文件名是 `asset_2123_`。

**根因**：原始图片文件名 `_20260512212338_` 包含完整 `HHMMSS`，提取 HHMM 时错误地取了前4位（`2121`）或前6位加最后一位（`212133`），而不是正确的小时分钟（`2123`）。

**正确提取规则**：
```python
# 文件名：微信图片_20260512212338_166145_2154.png
# 正确 HHMM：第13-16位（从1开始索引）
ts_part = "20260512212338"  # YYYYMMDD + HHMMSS
hhmm = ts_part[8:12]  # "2123" ✅
```

**验证脚本**：
```python
import re, os
for fname in os.listdir("/Users/yanggenxing/INVESTRAG/01_sources/extracted"):
    m = re.search(r'_(\d{14})_', fname)  # 提取14位时间戳
    if m:
        hhmm = m.group(1)[8:12]
        if not (len(hhmm) == 4 and hhmm.isdigit()):
            print(f"❌ {fname}: HHMM={hhmm!r}")
```

**受影响的已入库文件**：本批次中 603893_瑞芯微.md、300458_全志科技.md、688018_乐鑫科技.md、688099_晶晨股份.md 均需修正 evidence_refs 中的 `asset_1112_` → `asset_2112_`。
- 图片 extracted 内容较长，建议用 multi-line string 避免拼接错误
