# INVESTRAG Frontmatter Conventions

> 2026-05-10: Reverse-engineered from actual knowledge cards during ABF封装产业链入库 session.
> Updated 2026-05-19: Added No-Frontmatter Hazard + corrupted YAML patterns.

## Standard Frontmatter Fields (by Card Type)

### Company Card
```yaml
---
title: 公司简称
created: YYYY-MM-DD
updated: YYYY-MM-DD
type: company        # or company-card
tags: [标签1, 标签2]
sources: ["来源描述"]
knowledge_refs: [theme_xxx.md, "other_ref"]
evidence_refs: ["具体数据点来源"]
confidence: A        # S/A/B/C/D
confidence_reason: 置信理由
---
```
**Note**: `stock_code` field (e.g. `stock_code: "002436.SZ"`) is optional; `title` alone is sufficient if the filename follows `002436_公司名.md` convention.

### Theme Card
```yaml
---
title: 主题名称
created: YYYY-MM-DD
updated: YYYY-MM-DD
type: theme
tags: [ABF载板, IC载板, 先进封装]
sources: ["来源1", "来源2"]
chain_refs: []
theme_refs: [[02_半导体与电子硬件]]
knowledge_refs:
  - company_603186_华正新材
  - company_600183_生益科技
---
```

### Signal Card
```yaml
---
title: Signal标题
created: YYYY-MM-DD
date: YYYY-MM-DD      # 触发日期
expiry: YYYY-MM-DD    # 失效日期（必须有）
status: active        # active/expired/triggered
grade: B+             # 评级
sources: [...]
---
```

## Known Conventions

- `knowledge_refs` uses bare filenames (no path) for theme cards: `theme_电子布涨价分析.md`
- `theme_refs` uses double-bracket wiki-link format: `[[02_半导体与电子硬件]]`
- Filename format: `{股票代码}_{公司简称}.md` for companies; `theme_{主题名}.md` for themes
- `confidence` upgrade triggers: new specific data > generic description
- When adding new source to existing card: append to `sources:` array and `evidence_refs:`, update `updated:` date
- `evidence_refs` should contain specific data points, not just report titles

## The No-Frontmatter Hazard（无Frontmatter陷阱）

**Symptoms**: `yaml.safe_load(parts[1])` returns `None` — card has no YAML frontmatter at all.

**Affected cards**: KB cards created before schema standardization, migrated without frontmatter enforcement, or created via `write_file` without frontmatter template.

**Detection code**:
```python
with open(kb_path) as f:
    parts = f.read().split('---', 2)
fm = yaml.safe_load(parts[1])
if fm is None:
    # Card has NO frontmatter — must add from scratch before patching
```

**Recovery procedure** (add frontmatter without losing body content):
```python
import yaml, os

path = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies/002281_光迅科技.md"
with open(path) as f:
    content = f.read()  # body only, no frontmatter

frontmatter = {
    "title": "公司简称",
    "category": "公司",
    "type": "company",
    "created": "YYYY-MM-DD",
    "updated": "YYYY-MM-DD",
    "tags": ["标签1", "标签2"],
    "confidence": "B+",
    "confidence_reason": "核心逻辑一句话",
    "sources": [],
    "evidence_refs": [],
    "knowledge_refs": [],
    "summary": ""
}

new_content = "---\n" + yaml.dump(frontmatter, allow_unicode=True, default_flow_style=False) + "---\n" + content
with open(path, 'w') as f:
    f.write(new_content)
```

**Prevention**: Always verify `yaml.safe_load` result is a dict, not `None`, before attempting to patch. If `None`, add frontmatter first.

## Corrupted Frontmatter Patterns

Two patterns frequently corrupt KB card frontmatter:

### 1. Bold markdown `**` inside YAML flow sequences
```yaml
# WRONG — ** triggers YAML alias scanner
evidence_refs:
  - **调研报告_20260508：CB膜已打破海外垄断...**

# CORRECT — quote the string
evidence_refs:
  - "调研报告_20260508：CB膜已打破海外垄断..."
```

### 2. Malformed chain_refs (wikilink corruption)
```yaml
# WRONG — multiline flow sequence with wikilinks
chain_refs: [[chain_电子布产业链], [chain_覆铜板产业链]]
  - 电子布涨价周期

# CORRECT — proper YAML block sequence
chain_refs:
  - chain_电子布产业链
  - chain_覆铜板产业链
  - 电子布涨价周期
```

**Fix**: Patch the corrupted line(s) in place. Verify with:
```python
try:
    fm = yaml.safe_load(open(kb_path).read().split('---',2)[1])
    print("YAML OK")
except yaml.ParserError as e:
    print(f"CORRUPTED: {e}")
```

## Partial-Read Hazard

When using `patch` on a knowledge card:
- **Always read the file fully before patching** — no offset/limit
- If you must read partially (large file), re-read fully before patching
- The patch tool tracks read state; partial reads trigger a warning but don't block the patch
- However, warnings indicate risk of frontmatter corruption (duplicate `---` separators, truncated fields)
- Company cards and theme cards are typically < 200 lines — safe to read fully

## Frontmatter Fields Priority

| Field | Required | Notes |
|-------|----------|-------|
| `title` | ✅ | Card identifier |
| `created` | ✅ | Creation date |
| `updated` | ✅ | Last modification date |
| `type` | ✅ | company / theme / signal |
| `tags` | Recommended | Taxonomy tags |
| `sources` | Recommended | Traceability |
| `confidence` | For companies | S/A/B/C/D |
| `knowledge_refs` | For themes | Linked knowledge |
| `evidence_refs` | Recommended | Specific data points |
