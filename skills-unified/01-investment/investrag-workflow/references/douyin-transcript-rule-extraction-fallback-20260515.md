# Douyin Transcript 规则提取失效时的 Fallback 工作流

## 触发条件

`decompose_transcript(use_llm=False)` 执行后：
1. `facts/` 目录中的文件内容破碎（中文转写片段、emoji 残留、无意义字符串）
2. `themes/` 目录中的 theme 卡片 body 全为空（仅有 frontmatter）
3. `companies/` 目录中的公司卡内容错乱

## 根因

抖音音频转写的 `paraformer-v2` 模型输出本身是**高度碎片化的口语片段**，且转写结果被格式化为结构化 md（emoji 头、标题、视频链接等元数据），而非纯文本。规则提取器依赖干净的中文文本，无法处理：
- 口语化、重复、口吃的语音内容
- 音频转写中的时间戳和元数据干扰
- 短视频内容的碎片化观点（vs 微信长文的完整段落）

## Fallback 流程

### 第一步：确认规则提取失败

```bash
ls -la /Users/yanggenxing/INVESTRAG/01_sources/extracted/facts/ | head -10
# 查看最近生成的 fact 文件内容
cat /Users/yanggenxing/INVESTRAG/01_sources/extracted/facts/fact_YYYYMMDD_XXX.md
# 如果内容是破碎的转写片段 → 规则提取失败，手动建卡
```

### 第二步：直接读取 Raw Transcript 评估内容

即使规则提取失败，原始转写文件（`01_sources/raw/transcripts/douyin_*.md`）本身是可读的。手动阅读评估：
- 内容是否有具体公司/数据/逻辑（B+ 级以上）
- 是否有供应链信息、行情数据、产业链逻辑

### 第三步：手动构建高质量 Extracted Note

不使用 `decompose_transcript`，直接在 `01_sources/extracted/` 创建命名规范的文件：

```markdown
---
source_id: douyin_{video_id}
platform: douyin
author: {博主昵称}
title: {视频标题}
date: {YYYY-MM-DD}
published_at: {ISO时间}
url: {分享链接}
grade: {B+|A-|B|C|D}
tags: [{主题标签}]
theme_tags: [{主题标签}]
extracted_at: {YYYY-MM-DD}
type: douyin_extracted
---

## 视频摘要

## 核心投资逻辑

## 来源

- 原始转写：douyin_{video_id}_{博主}_{标题}.md
- 平台：抖音
- 发布时间：{YYYY-MM-DD}
```

### 第四步：评估是否创建 Signal

手动评估 extracted note 的投资价值：
- **B+ 级以上**：在 `03_memory/signals/` 创建 Signal 文件
- **B/C/D 级**：只保留 extracted note，不创建 Signal

### 第五步：清理失败的规则提取产物

```bash
# 删除质量低下的自动提取产物
rm -f /Users/yanggenxing/INVESTRAG/01_sources/extracted/facts/fact_YYYYMMDD_*.md
rm -f /Users/yanggenxing/INVESTRAG/01_sources/extracted/themes/theme_YYYYMMDD_*.md
rm -f /Users/yanggenxing/INVESTRAG/01_sources/extracted/companies/company_YYYYMMDD_*.md
```

## 预防：优先使用 LLM 提取

如果 `decompose_transcript(use_llm=True)` 可用（API key 正常），应优先使用 LLM 模式而非规则模式：

```python
from decompose_knowledge import decompose_transcript
from pathlib import Path

result = decompose_transcript(
    transcript_path=Path("/path/to/raw.md"),
    output_dir=Path("/path/to/extracted"),
    use_llm=True  # LLM 模式，口语化内容理解能力强
)
```

**何时使用 `use_llm=False`**：
- LLM API 不可用（key 缺失、超时）
- 内容是高度结构化文本（研报、新闻）
- 批量处理且 API 成本敏感

**何时必须使用 `use_llm=True`**：
- 抖音/短视频口语化转写
- 微信语音消息转写
- 碎片化观点整理

## 本次实战记录

**日期**：2026-05-15
**视频**：黄小勋 DCI相干光模块缺货盘点（7639933550615797156）
**症状**：规则提取生成 `fact_20260515_李寸红.md`（claim字段是破碎音频片段）、`theme_20260515_光模块.md`（body全空）
**处置**：手动创建 `douyin_7639933550615797156_黄小勋_DCI相干光模块缺货盘点_B+.md` + Signal文件
