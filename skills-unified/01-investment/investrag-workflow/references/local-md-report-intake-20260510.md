# Local .md Report Intake Pattern

> 2026-05-10 session: 光模块封装设备产业链深度调研报告.md

## When This Pattern Applies

用户直接提供一个 `.md` 文件，要求入库。特征：
- 文件在 `~/agent_knb/` 或其他本地路径
- 内容已经是结构化 markdown（章节、表格、数据齐全）
- 不是需要 OCR 的截图，不是需要转写的视频文字

## Intake Steps

### 1. Copy to transcripts
```bash
cp "/path/to/光模块封装设备产业链深度调研报告.md" \
   "/Users/yanggenxing/INVESTRAG/01_sources/raw/transcripts/微信_光模块封装设备产业链深度调研报告_20260510.md"
```
命名规范：`来源_标题_YYYYMMDD.md`，来源如"微信"、"研报"、"本地"

### 2. Verify companies & themes
用 `hithink` 或已有知识库确认文件中提及的公司代码和主营业务。

### 3. Extract to extracted/
直接读取 md 内容，提取核心观点，写入 `01_sources/extracted/微信_光模块封装设备产业链深度调研报告_抽取笔记_20260510.md`
- rating 直接根据内容质量判断（A/B/C/D）
- 不需要调用 LLM 转写脚本

### 4. Update Knowledge Cards
- 公司卡：检查是否存在，存在则追加新数据段，更新 confidence
- 主题卡：在"重大更新"区域追加本次内容摘要
- **Frontmatter规范**：参见 `references/investrag-frontmatter-conventions-20260510.md`

### 5. Signal 判断
- 如果公司已在监控 → 数据更新，不生成新Signal
- 如果是新公司/新逻辑 → 按正常流程判断

### 6. Log
追加到 `INVESTRAG/log.md`

## ⚠️ 强制验证清单

完成入库后，必须逐项确认以下文件存在：

```
✅ 01_sources/raw/transcripts/<文件>
✅ 01_sources/extracted/<抽取笔记>
✅ 02_knowledge/companies/ 或 02_knowledge/themes/ 之一被更新
✅ log.md 有新增记录
```

如果有任何一项缺失，说明 harness 只完成了 intake，知识库未真实写入，必须手动完成剩余链路（步骤3-7全部跳过的情况）。

## ⚠️ 陷阱：Harness 假性完成 vs 真实入库

`python3 -m harness.cli run --source-type manual ...` 状态返回 `succeeded`，但所有后续 steps（verify/extract/knowledge/signal/memory/log）全部 `skipped`。

这是**设计行为**，不是错误。`source_type=manual` 时 harness 视为 intake-only，后续链路必须手动完成。

详见 SKILL.md 主文件「⚠️ 关键陷阱：Subagent 假性完成」章节。

## Key Insight

本地 .md 报告 vs URL 抓取的效率差异：

| 步骤 | URL类 | 本地.md类 |
|------|-------|----------|
| Intake | 调用provider脚本转写 | 直接复制 |
| Extract | 依赖转写质量 | 直接读取md |
| 效率 | 慢，有信息损失 | 快，保真度高 |

对于已经结构化的报告（如研报、调研文件），本地 .md 路径是最高效的。
