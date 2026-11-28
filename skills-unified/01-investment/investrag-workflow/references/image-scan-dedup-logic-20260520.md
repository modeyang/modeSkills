# 图片资产扫描去重逻辑详解（2026-05-20 实测）

## 问题描述

第一次扫描报告 204 张未处理图片，但执行 OCR 后验证发现**全部 204 张都已在 KB 中**（extracted + source_index 均存在）。去重逻辑产生了假阳性。

## 去重原理

processed basenames 由 extracted/ + source_index/ 并集构成：
```python
processed_ext = {strip_ext(f) for f in os.listdir(extracted_dir)}   # e.g. asset_1258_微信图片_20260520125815_170496_2154.png
processed_idx = {strip_ext(f) for f in os.listdir(source_index_dir)} # e.g. asset_2026-05-20_微信图片_20260520125815_170496_2154
all_processed = processed_ext | processed_idx
```

raw 图片 basename：`微信图片_20260520125815_170496_2154.png` → strip → `微信图片_20260520125815_170496_2154`

匹配检查：
```python
any(base in p or p in base for p in all_processed)
```

## 为什么 substring matching 有边界风险

理论上 `base in p` 或 `p in base` 在这套命名规范下不应产生假阳性，但第一次扫描确实产生了 204 个假阳性。

**根因**：subagent 处理了错误批次（April 16 批次而非 May 20 批次），导致当天 KB 中 May 20 图片对应的 extracted 条目是前一天残留的，导致 dedup 在第二天产生假阳性。

## 正确去重方案：精确 timestamp 匹配

用原始图片时间戳（YYYYMMDDHHMMSS）作为精确匹配键：

```python
import os, re

def extract_ts_from_processed(basename):
    """从 processed basename 提取原始图片时间戳特征。
    extracted: asset_{HHMM}_微信图片_YYYYMMDDHHMMSS_NNNN_2154.png
    source_index: asset_{YYYY-MM-DD}_微信图片_YYYYMMDDHHMMSS_NNNN_2154
    """
    m = re.search(r'微信图片_(\d{14})', basename)
    return m.group(1) if m else None

def get_processed_timestamps(dir_path):
    """返回 set of 原始图片时间戳"""
    if not os.path.exists(dir_path):
        return set()
    results = set()
    for f in os.listdir(dir_path):
        if f.endswith('.md'):
            ts = extract_ts_from_processed(f)
            if ts:
                results.add(ts)
    return results

processed_ts = get_processed_timestamps(extracted_dir) | get_processed_timestamps(source_index_dir)

unprocessed = []
for img in raw_imgs:
    ts_m = re.search(r'微信图片_(\d{14})', os.path.basename(img))
    if ts_m:
        ts = ts_m.group(1)
        if ts not in processed_ts:
            unprocessed.append(img)
```

## 实用调试命令

```python
# 诊断：打印每个 raw 图片的 timestamp 和匹配状态
for img in raw_imgs[:5]:
    ts_m = re.search(r'微信图片_(\d{14})', os.path.basename(img))
    ts = ts_m.group(1) if ts_m else None
    matched = ts in processed_ts if ts else False
    print(f"{'✅' if matched else '❌'} {os.path.basename(img)[:40]} ts={ts}")
```

## 关键教训

1. **subagent 处理错误批次会导致 dedup 假阳性**：当 subagent 派到错误批次时，当天 processed set 不完整，导致误报
2. **substring matching 依赖命名规范**：当 processed 条目命名规范与 raw 图片命名之间存在前缀差异（如 asset_ 前缀）时，`p in base` 和 `base in p` 可能给出意外结果
3. **精确 timestamp 匹配更可靠**：用 YYYYMMDDHHMMSS 作为唯一键，避免字符串匹配歧义
