# Douyin Transcription Succeeds After `transcribe_failed_reconstructed` — Grade Mismatch Risk

**Date**: 2026-05-28
**Trigger**: Three Douyin videos where `transcribe_success` returned content rated **C** (pure discussion/no data), contradicting previously created `extracted` notes rated **B+** based on `web_search_fallback` reconstruction.

---

## The Problem

When `transcribe_failed_reconstructed` was used in a prior session (or prior batch), extracted notes were created with `content_source: web_search_fallback` and rated **B+** based on supplementary news/research. Later, when transcription API recovers and succeeds, the **real transcript** is retrieved — and it may be a completely different grade than the reconstructed content.

**Today's case**:
- Videos 7644647156984397126 and 7644602109023018451 had `extracted` notes rated **B+** with investment logic (SpaceX/Tesla merger valuation data, UBS Micron target price upgrade)
- Real transcripts: both are **C-grade** pure定性 discussion, no specific data
- The B+ rating came from web_search fallback content that was **not actually in the videos**

If you just update the extracted note with the real transcript without re-evaluating the Signal, you create a false Signal based on content that doesn't exist in the video.

---

## The Core Rule

> **When transcription succeeds for a video that was previously handled via `web_search_fallback`/`transcribe_failed_reconstructed`, you MUST re-evaluate the Signal tier against the REAL transcript — not just swap the content.**

| Reconstructed Rating | Real Transcript Rating | Action |
|---------------------|------------------------|--------|
| B+ / A- Signal exists | Real is **C/D** | ❌ **MUST downgrade or remove Signal** — content was never in the video |
| B+ Signal exists | Real is **B** | ⚠️ Regrade to B — keep Signal with corrected content |
| B Signal exists | Real is **B+** | ⚠️ Consider upgrade — real content supports higher grade |

The critical error is: **keeping a B+ Signal based on reconstructed content that doesn't exist in the real video**.

---

## Detection Checklist (Run Before Swapping Content)

Before overwriting an extracted note from a previously-failed transcription:

```
□ Does extracted note have content_source: web_search_fallback or status: transcript_failed_reconstructed?
□ Does it have signal_tier: B+ or A- with an existing Signal file in 03_memory/signals/?
□ Is there a corresponding Signal file referencing this video_id?
□ If YES to all three → MUST re-grade the Signal before swapping content
```

---

## Correct Workflow

### Step 1: After transcription succeeds, read BOTH the old extracted AND the real transcript

```python
# Pseudocode for the re-grade check
old_extracted = read_file(".../extracted/douyin_{video_id}_...md")
real_transcript = read_file(".../raw/transcripts/douyin_{video_id}_...md")

# Check frontmatter of old extracted
if old_extracted.frontmatter.get("content_source") == "web_search_fallback":
    if old_extracted.frontmatter.get("signal_tier") in ["B+", "A-"]:
        # ⚠️ Signal was created from reconstructed content
        # Must re-grade against real transcript
        real_grade = grade_transcript(real_transcript.text)
        if real_grade < old_extracted.frontmatter.get("signal_tier"):
            # DOWNGRADE REQUIRED — Signal no longer valid
            remove_or_update_signal(...)
```

### Step 2: Re-grade the content using real transcript

Apply the standard grading criteria:
- **A**: >3000字 + 深度产业链分析
- **B+**: 有具体公司 + 数据 + 逻辑 + 1-6月时间窗口
- **B**: 有具体公司 + 数据 + 逻辑，无明确时间窗口
- **C**: 盘面复盘/情绪评论/无具体数据
- **D**: 噪音

### Step 3: Update extracted note with real transcript + correct grade

```python
# Correct extracted frontmatter update
new_extracted_content = f"""---
...
content_source: transcribe_success
transcribe_status: success
description: 转写成功，但内容为C级吵嘴内容，无具体投资逻辑。原有extracted基于web_search重建的UBS美光目标价内容在原视频中不存在。
signal_tier: C
rating: C
---
...
"""
```

### Step 4: Handle Signal (if real grade < reconstructed grade)

| Situation | Action |
|-----------|--------|
| B+ Signal exists, real is C | **DO NOT keep Signal** — patch it to remove investment content, or archive |
| B+ Signal exists, real is B | Downgrade Signal to B, update content |
| No Signal exists, real is B+ | Create Signal per normal workflow |

### Step 5: Update Company Cards

If the real transcript mentions different companies than the reconstructed content:
- Remove evidence_refs added from reconstructed content that isn't in the real video
- Add evidence_refs only for what's actually in the real transcript

---

## Why This Matters — The False Signal Problem

A B+ Signal creates real push notifications and investment action. A Signal based on content that doesn't exist in the video is **worse than no Signal** — it creates false investment expectations.

**Today's example**:
- Video 7644602109023018451 "cww美光内存" had extracted note with UBS target price上调 data → Signal rated B+
- Real transcript: pure吵嘴 about "英伟达挣的钱全送给韩国" → C-grade, no investment logic
- UBS analyst was NOT mentioned in the real video at all

---

## Reference: What To Check in Real Transcript

| Element | Why It Matters |
|---------|---------------|
| 是否提及具体股票代码/名称 | 决定是否有具体标的 |
| 是否有具体财务数据（PE/DD/eps等） | 决定是否有数据支撑 |
| 是否有投资建议或明确观点 | 决定是否有投资逻辑 |
| 时间框架是否明确（1-6月） | 决定Signal时间窗口 |
| 是否为情绪化评论/盘面复盘 | 降级为C级 |

If the real transcript contains NONE of the above → C-grade at most.
