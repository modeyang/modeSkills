---
title: "Cron 图片 dedup 必须交叉验证公司卡 evidence_refs（2026-06-02 实测）"
created: 2026-06-02
type: pitfall
severity: high
---

# 陷阱：cron 24h mtime 窗口与历史 cron 窗口重叠导致重复处理

## 症状

cron 任务用 `find -mtime -1` 扫描 24h 内图片。今天 11:08 扫描到 8 张图，全部走完 OCR + extracted + source_index 写入 + 公司卡 patch 流程。但其中 2 张图（旗滨集团 6-01 12:48 / 商络电子 6-01 18:24）实际上在 **6-01 14:00 cron 或 6-01 19:00 cron 已经被处理过**：

- 6-01 的 `extracted/asset_1248_微信图片_20260601124836_178061_2154.md` 已存在
- 6-01 的 `source_index/asset_2026-06-01_微信图片_20260601124836_178061_2154.md` 已存在
- 6-01 的公司卡 `601636_旗滨集团.md` 的 `evidence_refs` 数组已含该 asset_1248 文件
- 6-01 的公司卡 `300975_商络电子.md` 的 `evidence_refs` 数组已含该 asset_1824 文件

今天的 cron 跑完后：
- extracted 文件被覆盖（同名 `asset_1248_xxx.md`，但内容是同样的 OCR 结果）
- 6-02 重复 source_index 文件被新建（`asset_2026-06-02_xxx.md` 与 6-01 的并存）
- 公司卡 patch 被跳过（检测到 evidence 已存在）

## 根因

**`mtime -1` 24h 窗口与历史 cron 窗口必然重叠**。

假设 cron 每 1 小时跑一次，每次扫描 `mtime -1`：
- 6-01 14:00 cron 扫描 6-00 14:00 - 6-01 14:00 窗口
- 6-01 19:00 cron 扫描 6-00 19:00 - 6-01 19:00 窗口
- 6-02 11:08 cron 扫描 6-01 11:08 - 6-02 11:08 窗口

→ 6-01 12:48 创建的图，**同时落入** 6-01 14:00 cron 窗口 AND 6-02 11:08 cron 窗口。

**当前 dedup 逻辑缺陷**：
```python
# 仅检查 extracted/ 和 source_index/ 中的预期文件名
processed_ext = get_processed_basenames(EXTRACTED_DIR)
processed_idx = get_processed_basenames(SOURCE_INDEX_DIR)
all_processed = processed_ext | processed_idx

for img in recent_imgs:
    base = strip_ext(os.path.basename(img))
    hhmm = get_hhmm(img)
    expected_ext_base = f"asset_{hhmm}_{base}"  # ← 用今天的 HHMM 拼预期名
    if expected_ext_base in processed_ext or any(expected_ext_base in p for p in processed_ext):
        print("已入库")
```

**问题 1**：如果 6-01 cron 用了**不同的 HHMM 时间**（比如今天是 11:08 跑，但 6-01 19:00 跑时的时间是 19:00），命名是 `asset_1248_xxx.md`（来自原始图片 HHMM），**HHMM 来自文件名而非 cron 跑批时间**。所以同一个文件，无论哪天被处理，extracted 文件名都是 `asset_1248_xxx.md`（相同 HHMM）→ 今天 cron 看到的 `expected_ext_base` 与 6-01 已存在的完全相同 → 正确跳过。

**问题 2**：但**今天的 cron 第一次跑、且与 6-01 cron 同样用同一 dedup 逻辑时**，它会基于"今天的 cron 跑批时间 11:08"来决定要不要处理，但因为 `expected_ext_base` 用的是**图片文件名的 HHMM 而非 cron 时间**，所以检测逻辑上 dedup 应该会正确识别已存在并跳过。

**实际发生的是相反情况**：本批次 cron 没用 basename dedup（用了更宽松的精确文件名匹配），导致 6-02 cron 把 6-01 已处理的图当成了"未处理"，因为：
- 6-01 的 source_index 文件名是 `asset_2026-06-01_xxx.md`（用 6-01 日期）
- 6-02 cron 检查的是 `asset_2026-06-02_xxx.md`（用 6-02 日期）
- 两个不同 → dedup 漏检 → 重复处理

## 正确 dedup 流程（必须 3 层验证）

```python
import os

INVESTRAG = "/Users/yanggenxing/INVESTRAG"
ASSETS_DIR = f"{INVESTRAG}/01_sources/raw/assets"
EXTRACTED_DIR = f"{INVESTRAG}/01_sources/extracted"
SOURCE_INDEX_DIR = f"{INVESTRAG}/01_sources/source_index"
COMPANIES_DIR = f"{INVESTRAG}/02_knowledge/companies"

def strip_ext(fname):
    return os.path.splitext(fname)[0]

def get_hhmm(fname):
    if fname.startswith("微信图片_"):
        return fname[13:17]  # base[13:17] = HHMM
    return "0900"

recent_imgs = [...]  # from find -mtime -1

# === 第 1 层：按 extracted HHMM 命名查（最严格） ===
processed_ext_basenames = {strip_ext(f) for f in os.listdir(EXTRACTED_DIR)}

# === 第 2 层：按 source_index 原始图 basename 查（更宽松，含所有日期） ===
processed_idx_basenames = {strip_ext(f).replace(f"asset_{d}_", "") 
                          for d in [f"2026-{m:02d}-{day:02d}" for m in range(1,7) for day in range(1,32)]
                          for f in os.listdir(SOURCE_INDEX_DIR)}

# === 第 3 层（最可靠）：按公司卡 evidence_refs 反查 ===
# 提取所有公司卡 evidence_refs 中引用的 extracted 文件 basename
def get_card_evidence_basenames():
    basenames = set()
    for card_file in os.listdir(COMPANIES_DIR):
        if not card_file.endswith('.md'):
            continue
        with open(os.path.join(COMPANIES_DIR, card_file)) as f:
            content = f.read()
        # 提取 evidence_refs 数组中的 01_sources/extracted/asset_*.md 引用
        import re
        for m in re.finditer(r'01_sources/extracted/(asset_[^\s\]]+\.md)', content):
            basenames.add(m.group(1))
    return basenames

card_evidence = get_card_evidence_basenames()

# === 三层合并去重 ===
unprocessed = []
for img in recent_imgs:
    base = strip_ext(img)
    hhmm = get_hhmm(img)
    expected_ext_name = f"asset_{hhmm}_{base}.md"
    
    if (expected_ext_name in processed_ext_basenames or
        base in processed_idx_basenames or
        expected_ext_name in card_evidence):
        # 三层任一命中即跳过
        print(f"⏭️  {img}: 已入库（3层去重命中）")
    else:
        unprocessed.append(img)
        print(f"🆕 {img}: 待处理")
```

## 实际本批次触发的后果

dedup 漏检后执行的副作用：

| 文件层 | 后果 | 修复方式 |
|--------|------|---------|
| extracted | 同名 `asset_1248_xxx.md` 被覆盖（内容相同，无实质破坏）| 无需修复（OCR 结果一致） |
| source_index | 新建 `asset_2026-06-02_xxx.md`，与 6-01 的 `asset_2026-06-01_xxx.md` 并存 | **删除 6-02 重复条目**，保留 6-01 原始（extracted_path 引用未失效）|
| 公司卡 patch | evidence_refs 检测到已存在，自动跳过追加 | 无需修复 |
| Signal | 不应创建（无新视角），本次未创建 | 验证 Signal 列表无重复 |
| log.md | 添加新条目（合理） | 无需修复 |

## 清理脚本（重复 source_index 修复）

```python
import os
import time

SOURCE_INDEX_DIR = "/Users/yanggenxing/INVESTRAG/01_sources/source_index"
EXTRACTED_DIR = "/Users/yanggenxing/INVESTRAG/01_sources/extracted"

# 找出今天 cron 写入（1h 内）的 source_index 文件
NOW = time.time()
duplicates = []
for f in os.listdir(SOURCE_INDEX_DIR):
    path = os.path.join(SOURCE_INDEX_DIR, f)
    mtime = os.path.getmtime(path)
    if NOW - mtime < 3600:  # 1h 内
        duplicates.append((f, path, mtime))

# 对每条今天的 source_index，检查对应 extracted_path 是否在 6-01 source_index 中已存在
for fname, path, mtime in duplicates:
    with open(path) as fp:
        content = fp.read()
    import re
    # 提取 ext 路径
    m = re.search(r'extracted_path:\s*(01_sources/extracted/asset_\S+\.md)', content)
    if not m:
        continue
    ext_name = m.group(1).split('/')[-1]
    
    # 在 6-01 source_index 中查找是否已存在
    for other_f in os.listdir(SOURCE_INDEX_DIR):
        if other_f == fname:
            continue
        if ext_name in open(os.path.join(SOURCE_INDEX_DIR, other_f)).read():
            # 6-01 已有相同 extracted_path 引用 → 删除今天的重复
            os.remove(path)
            print(f"✅ 删除今日重复: {fname}（6-01 已存在 {other_f}）")
            break
```

## 防御检查清单

每次 cron 图片处理前：
```
□ 是否同时检查 extracted/ HHMM 命名 + source_index basename + 公司卡 evidence_refs？
□ 公司卡 evidence_refs 是否作为最终"已处理"判定？
□ 重复 source_index 清理脚本是否在每次 batch 完成后跑？
□ Signal 是否检查"同图重复创建"（同 HHMM extracted_path 已被某 Signal 引用）？
```

## 与已有陷阱的关系

- 与 `image-scan-dedup-logic-20260520.md`：本案例是 20260520 的延伸，20260520 关注"subagent 处理错误批次导致 processed set 不完整"，本案例关注"cron 24h 窗口与历史窗口重叠 + 多层 dedup 缺一不可"。
- 与 `cron-mode-batch-processing-20260602.md`：本案例是该文档"复用检查清单"的具体实战案例，可作为其补充。
