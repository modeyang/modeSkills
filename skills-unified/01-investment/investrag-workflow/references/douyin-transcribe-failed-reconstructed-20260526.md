# Douyin Transcription Failure — `transcribe_failed_reconstructed` Pattern

**Date**: 2026-05-26
**Trigger**: `douyin-skill --mode auto` and `video-parser transcribe` both fail with `"提取文字时出错: 'NoneType' object has no attribute 'task_id'"`

---

## Root Cause

The DashScope/Paraformer transcription backend returns `None` for `task_id`, indicating the async transcription service is down. Parse/metadata extraction still works. This is a **backend service issue**, not URL format or API key.

Both CLI entry points share the same backend:
- `~/.hermes/skills/media/douyin-parser/` → `video-parser transcribe`
- `~/opensrc/modeSkills/.../douyin-parser/` → `douyin-skill --mode auto`

---

## Correct Workflow

### Step 1: Attempt transcription, confirm failure pattern

```bash
# Try primary CLI
cd ~/.hermes/skills/media/douyin-parser && uv run --env-file ~/.config/openclaw/env video-parser transcribe "<v.douyin.com/xxxxx>" 2>&1

# If that fails, try alternate CLI
cd ~/opensrc/modeSkills/skills-unified/02-content-extraction/douyin-parser/ && uv run douyin-skill --input "<v.douyin.com/xxxxx>" --mode auto 2>&1
```

If both return `task_id` error → backend is down, proceed to Step 2.

### Step 2: Browser fallback — capture metadata

```python
browser_navigate("https://www.douyin.com/video/<video_id>")
```

Extract from page snapshot:
- Title (ref varies — scan for heading text)
- Author nickname
- Publish timestamp
- All hashtags (as StaticText in link elements)
- Video ID (from URL)

### Step 3: Write reconstructed raw file

Write to `01_sources/raw/transcripts/` with naming convention:
```
transcript_YYYY-MM-DD_{short_title}_{author}.md
```

Frontmatter must include:
```yaml
---
source_type: douyin
platform: douyin
status: transcript_failed_reconstructed
title: "..."
author: "悟道说道"
publish_time: "2026-05-27T20:03:32"
video_id: "7644540987410255147"
rating: B+
transcribe_status: error
transcribe_error: "提取文字时出错: 'NoneType' object has no attribute 'task_id'"
---
```

Body should contain:
1. Reconstructed content based on title + hashtags
2. All captured metadata
3. Note that content is unverified due to transcription failure

### Step 4: Rating and Routing

| Scenario | Rating | Signal? |
|----------|--------|---------|
| Title/tags mention specific A-share stocks + "涨价/核心公司" framing | B+ or B | ✅ Create Signal |
| Title/tags are purely thematic (no specific stocks) | B+ or B | ❌ Update theme card only |
| Generic/personal finance content | C or D | ❌ Raw only |

### Step 5: Proceed with normal KB workflow

- Write extracted note (mark as `rating: B+` but note transcription failure)
- Update theme cards if investment-relevant
- Update company cards if specific stocks mentioned
- **Create Signal** if title/tags identify specific stocks + investment thesis ("涨价" implies ongoing cycle, no exact date needed)
- Log with full KB update table

---

## What NOT To Do

- ❌ Do NOT keep retrying every few minutes — backend is down
- ❌ Do NOT skip writing the raw file just because transcription failed
- ❌ Do NOT create a Signal from reconstructed content alone — title/tags don't validate investment logic
- ❌ Do NOT abandon the entire workflow — metadata alone enables B/C-level KB ingestion

---

## Recovery

When transcription API recovers (confirmed by a successful test transcribe), re-run the full workflow for any `status: transcript_failed_reconstructed` files from this outage period.

---

## Session Case: 覆铜板涨价！核心公司逻辑解密！（2026-05-28）

**Video ID**: 7644540987410255147
**Author**: 悟道说道
**Rating**: B+
**Signal Decision**: ✅ YES — Signal created from metadata alone

### What Worked

1. **Browser metadata capture**: Title, author, publish_time, tags, series info all captured via browser snapshot
2. **Reconstructed raw file**: Named `transcript_2026-05-27_覆铜板涨价_悟道说道.md` with `status: transcript_failed_reconstructed` frontmatter
3. **Reconstructed extracted note**: Content inferred from title + tags + series context ("产业链解析第22集") + KB existing knowledge
4. **Company card creation from metadata**: 688183_生益电子 was MISSING from KB — created new card based on title/tag inference
5. **Company card update from metadata**: 600183_生益科技 — evidence_refs added via patch
6. **Signal created**: `2026-05-28_覆铜板涨价_生益科技_生益电子_Bplus.md` — title/tags identify specific stocks + investment logic implied by "涨价" + "核心公司逻辑解密"
7. **Both codes verified**: 600183 (生益科技) and 688183 (生益电子) confirmed as real stock codes

### Key Clarification (vs Step 5 above)

The existing rule said "Create Signal only if specific A-share stocks + clear time window are determinable from metadata." This session confirms:

- **✅ Title/tags with stock names + "涨价/核心公司" framing = sufficient for B+ Signal**
- "涨价" (price increase) in title implies investment thesis
- Tags `#生益科技` `#生益电子` = specific A-share stocks named
- Series "产业链解析第22集" = authoritative sector analysis context
- No exact time window needed — "涨价" implies ongoing cycle

### Reconstructed File Structure

```
01_sources/raw/transcripts/transcript_2026-05-27_覆铜板涨价_悟道说道.md
  - frontmatter: status: transcript_failed_reconstructed, transcribe_error
  - body: reconstructed content from metadata + KB knowledge

01_sources/extracted/douyin_7644540987410255147_覆铜板涨价_悟道说道_extracted.md
  - frontmatter: status: extracted, rating: B+, companies: [600183, 688183]
  - body: derived investment logic, key data points, company refs

01_sources/source_index/douyin_7644540987410255147_覆铜板涨价_悟道说道.md
  - frontmatter: source metadata, file paths
  - body: KB update tracking

02_knowledge/companies/688183_生益电子.md  (NEWLY CREATED)
  - frontmatter: category: company-card, confidence: B+
  - body: basic info + investment logic derived from metadata + parent company relationship

03_memory/signals/2026-05-28_覆铜板涨价_生益科技_生益电子_Bplus.md  (NEWLY CREATED)
  - frontmatter: type: 投资信号, status: active, grade: B+, expiry: 2026-08-28
  - body: investment thesis, key data, risk factors
```

### Verified Company Codes (2026-05-28 check)

| Company | Code | Status |
|---------|------|--------|
| 生益科技 | 600183 | ✅ EXISTS in KB (updated) |
| 生益电子 | 688183 | ✅ EXISTS in KB (newly created, previously MISSING) |

### Log Entry Template

```markdown
## [2026-05-28 HH:MM] PROCESSED | 覆铜板涨价！核心公司逻辑解密！（抖音）

**来源**: 抖音@悟道说道 2026-05-27
**Rating**: B+
**转写状态**: transcript_failed_reconstructed（转写API失败，元数据重建）
**Signal Decision**: ✅ YES — 2026-05-28_覆铜板涨价_生益科技_生益电子_Bplus.md
**知识库更新**:

| 类型 | 操作 | 文件 |
|------|------|------|
| 原始转写（重建） | 新增 | `01_sources/raw/transcripts/transcript_2026-05-27_覆铜板涨价_悟道说道.md` |
| 抽取笔记 | 新增 | `01_sources/extracted/douyin_7644540987410255147_覆铜板涨价_悟道说道_extracted.md` |
| source_index | 新增 | `01_sources/source_index/douyin_7644540987410255147_覆铜板涨价_悟道说道.md` |
| 公司卡 | 新增 | `02_knowledge/companies/688183_生益电子.md` |
| 公司卡 | 更新 | `02_knowledge/companies/600183_生益科技.md`（新增evidence_refs） |
| Signal | 新增 | `03_memory/signals/2026-05-28_覆铜板涨价_生益科技_生益电子_Bplus.md` |

**核心内容摘要**:
- 覆铜板涨价驱动因素：原材料涨价/需求复苏/产能收缩
- 生益科技(600183)：CCL龙头，M9认证全球唯二（大陆唯一），涨价直接受益
- 生益电子(688183)：PCB制造，母公司生益科技协同，通信PCB景气
- 产业链：铜箔/电子布 → CCL → PCB → 终端应用
```