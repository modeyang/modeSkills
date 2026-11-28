# kimi_vision_image_ocr.py 超时与部分输出处理（2026-06-19 实测）

## 症状

`kimi_vision_image_ocr.py --max-images 10 --lookback-hours 720` 运行超过 300 秒后被 timeout 命令终止，返回 `exit_code: 124`。

## 根因

脚本在处理每张图片时需要调用 `mmx vision describe`，单张图片 OCR 耗时约 10-20 秒。当处理 10 张图片时，总耗时可能超过 300 秒限制。

**关键发现**：脚本在被 timeout 终止前，**已经完成了部分图片的处理**，生成了对应的 extracted 文件（含 `signal_candidate: true` 标记）。

## 正确处理流程

### 第一步：检查部分输出（不视为失败）

```python
import os
from datetime import datetime

extracted_dir = "/Users/yanggenxing/INVESTRAG/01_sources/extracted"
today = datetime.now().strftime("%Y-%m-%d")

# 检查今天是否有新创建的 extracted 文件
recent_files = []
for f in os.listdir(extracted_dir):
    if f.endswith('.md') and f.startswith(f"asset_{today.replace('-','')}"):
        fpath = os.path.join(extracted_dir, f)
        mtime = os.path.getmtime(fpath)
        recent_files.append((f, datetime.fromtimestamp(mtime)))

print(f"今日新创建的 extracted 文件: {len(recent_files)}")
```

### 第二步：识别需要创建 Signal 的文件

```python
candidates = []
for f in os.listdir(extracted_dir):
    if not f.endswith('.md'):
        continue
    fpath = os.path.join(extracted_dir, f)
    with open(fpath) as fh:
        content = fh.read()
    if 'signal_candidate: true' in content:
        candidates.append(f)

print(f"待创建 Signal 的候选文件: {len(candidates)}")
```

### 第三步：去重处理

**问题**：同一图片可能被处理两次（不同时间戳前缀），导致重复 Signal。

**去重逻辑**：

```python
from collections import defaultdict

base_groups = defaultdict(list)
for f in candidates:
    # 提取基础图片名（去掉 asset_YYYYMMDDHHMMSS_ 前缀）
    parts = f.split('_', 3)
    if len(parts) >= 4:
        ts_prefix = '_'.join(f.split('_')[:3])  # e.g. asset_20260619_170455
        base = '_'.join(f.split('_')[3:])  # 微信图片_20260616193610_311_109.md
        base_groups[base].append((ts_prefix, f))

# 每个基础图片只保留最新版本
deduplicated = []
for base, versions in base_groups.items():
    versions.sort(reverse=True)  # 最新的在前
    deduplicated.append(versions[0][1])

print(f"去重后: {len(deduplicated)} 个唯一图片")
```

### 第四步：批量创建 Signal 并更新 extracted

对每个去重后的候选文件：
1. 读取 extracted 内容，提取投资逻辑、标的、催化剂、风险
2. 创建 Signal 文件到 `03_memory/signals/YYYY-MM-DD_主题_Bplus.md`
3. 更新 extracted 文件的 `signal_created: false → true`

### 第五步：记录到 log.md

手动 prepend log 条目，记录处理数量和新建 Signal 列表。

## 关键教训

1. **脚本超时 ≠ 完全失败**：`kimi_vision_image_ocr.py` 是逐张处理的，超时时已完成的图片结果已落盘
2. **必须检查部分输出**：超时后应检查 extracted 目录是否有新文件，而非直接报告失败
3. **去重是必要步骤**：同一图片可能因多次脚本运行而生成多个 extracted 文件（不同时间戳前缀）
4. **手动完成剩余链路**：脚本超时后，Signal 创建和 log 更新需要手动完成

## 与现有规则的关系

本参考文档补充了 `investrag-workflow` 中"第二步：判断是否需要处理（HOLD 规则）"的边界情况：
- **正常情况**：脚本完整运行，自动处理所有图片
- **超时情况**：脚本部分完成，需手动检查并完成剩余步骤

## 2026-06-19 实战数据

- 脚本超时时间：300 秒
- 超时前完成的图片：9 张
- 重复处理的图片：6 张（同一图片在 16:48 和 17:00 被处理两次）
- 最终新建 Signal：9 个（去重后）
