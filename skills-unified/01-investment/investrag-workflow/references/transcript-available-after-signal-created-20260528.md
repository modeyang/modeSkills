# Case: Transcript Available After Signal Created from web_search_fallback

**Date**: 2026-05-28
**Session**: 久韭究财3视频转写入库

## Problem Pattern

1. A抖音视频转写失败（transcribe API down）→ web_search_fallback创建了reconstructed extracted笔记
2. Signal从reconstructed extracted创建，Signal tier = B+（基于不存在的content）
3. 转写API恢复 → 真实transcript写入 `raw/transcripts/douyin_{id}_久韭究财_标题.md`
4. Signal文件存在，但：
   - `content_source: web_search_fallback`（错误）
   - `sources:` 指向reconstructed extracted（错误）
   - Signal tier可能需要重新评估（reconstructed B+ vs real transcript actual tier）

## This Session Case

**深科技砸14亿**:
- web_search_fallback reconstructed → signal_tier: C（只有标题，无实质内容）
- 转写成功后真实内容 → signal_tier: B（股价抢跑+三大风险+长逻辑）
- extracted frontmatter已更新：`content_source: transcript`, `signal_tier: C→B`
- Signal新建：`signal_2026-05-27_久韭究财_深科技砸14亿扩产_Bplus.md`（基于真实transcript内容）

## Required Actions When Real Transcript Becomes Available

```python
# 1. 比较 reconstructed vs real transcript 的 content summary/tier
#    如果 real tier ≠ reconstructed tier → 重新评估 Signal 是否需要重建

# 2. 更新 extracted frontmatter（刚写入的raw transcript对应的extracted）
#    - content_source: web_search_fallback → transcript
#    - transcribe_status: success
#    - signal_tier 根据真实content重新评估

# 3. 更新 Signal file
#    - content_source: web_search_fallback → transcript
#    - sources: 指向真实 extracted 文件（不是 reconstructed）
#    - 如果 tier 变了，考虑重建 Signal
```

## Key Distinction: Signal vs Extracted

| 文件 | 创建时机 | 需要更新 |
|------|---------|---------|
| `raw/transcripts/douyin_{id}_久韭究财_标题.md` | 转写成功后立即写入 | 无（新建即最终） |
| `01_sources/extracted/douyin_{id}_久韭究财_标题_extracted.md` | 早期 fallback 创建 | `content_source` + `signal_tier` 当真实transcript到达 |
| `03_memory/signals/signal_YYYY-MM-DD_...md` | fallback 创建后立即创建 | `content_source` + `sources` 当真实transcript到达 |

**深科技案例**：extracted 已更新，Signal 需要同时更新 `content_source: transcript` 和 `sources:` 引用新的真实 extracted。

## Reference Files

- `douyin-transcribe-success-after-fallback-20260528.md` — 本 case 的完整背景
- `douyin-transcribe-failed-reconstructed-20260526.md` — transcribe API down 的处理流程