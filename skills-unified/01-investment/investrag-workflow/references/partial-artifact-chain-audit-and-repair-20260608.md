# Partial artifact chain audit and repair (2026-06-08)

## When this applies

During an INVESTRAG ingestion session, `search_files` or filesystem checks may reveal that some artifacts already exist for the same source ID (for example extracted note + Signal), but other mandatory artifacts are missing (source_index, log entry, report backup, theme/chain/company-card updates), or the existing Signal is in a legacy/non-canonical filename.

This can happen when a prior run/subagent completed only part of the workflow. Treat it as **partial ingestion**, not success.

## Required audit before declaring completion

For each investment source, verify the full chain by source ID / video ID:

- raw transcript exists and is non-empty
- extracted note exists and YAML parses
- source_index exists and points to raw + extracted
- theme card or company card updated
- chain card updated when the source changes an industry/chain thesis
- Signal exists for B+/A content and has `pushed: false` before push, `pushed: true` after push
- `log.md` contains the source ID
- INVESTMENT report backup exists
- all touched YAML frontmatter parses

If any item is missing, finish the missing links immediately instead of re-running the whole intake.

## Repair pattern

1. Use the newest verified raw transcript as canonical raw. Do not keep a duplicate raw path in extracted frontmatter.
2. Rewrite/normalize extracted frontmatter to point to the canonical raw.
3. Create missing `01_sources/source_index/*.md`.
4. If Signal filename uses legacy `signal_YYYY...` prefix, migrate to canonical `YYYY-MM-DD_*_Bplus.md` naming when safe; otherwise ensure future references point to the canonical file.
5. Patch or rewrite theme/chain/company cards using YAML object load/dump rather than brittle text patching when existing frontmatter is malformed.
6. Create the INVESTMENT report backup and prepend `log.md` entry.
7. Push to Feishu only after the chain passes validation, then update Signal `pushed: true`.

## YAML repair note

If company cards already contain malformed YAML caused by prior list indentation or mixed inline/list evidence refs, preserve useful evidence strings, then rebuild frontmatter with `yaml.safe_dump(..., allow_unicode=True, sort_keys=False)`. Do not append a new evidence line into a broken YAML block.

## Example from PPE/高端PCB source

A Douyin PPE/PCB video had raw + extracted + Signal from a previous partial run, but source_index, report, log entry, and some chain updates were missing. The correct recovery was to audit by `video_id`, create missing source_index/report/log, normalize the Signal to canonical filename, repair touched company-card YAML, validate all files, push Feishu, then mark `pushed: true`.