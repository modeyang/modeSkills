# FinAgent Monitor v3

## Content-first 3.1

Content purpose is independent of `flash/news/essay` and score. `analysis/content.py` checks source-grounded research eligibility and caches summaries; `analysis/content_review.py` restores actual source bodies. Original X research may qualify. Ordinary opinions, market commentary and quotes remain in the reading feed. Missing models, partial sources and inadequate evidence remain pending. See [skill README](../../README.md) for review/intake commands and exact completion boundaries.

The local root-pinned runner reuses the installed INVESTRAG harness ledger. It performs research source processing with explicit Knowledge/Signal/Memory decisions; a single source is not automatically promoted to formal knowledge or memory. Collection schedules are unchanged.

Multi-source information-flow pipeline for investment monitoring:

1. Source adapters (`bird`/`x-list`, `x-search`, `x-authors`, `x-timeline`, `json-file`, `news-json`, `rss-feed`)
2. Content genre: `flash` / `news` / `essay` (+ longform thread/article expand)
3. Full-content extraction (text + links + media + longform body)
4. Fact-store persistence (SQLite)
5. Event/signal generation
6. Three outputs with genre sections
- Intraday alerts

High-frequency ingestion should use `--no-report`. Intraday reports are delta-based: a signal appears once as a new event, then only reappears when its event has new evidence or changed impact.
- End-of-day review
- Premarket brief

## Run

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources bird \
  --mode all
```

Full X multi-channel (list + search + authors + following timeline):

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources x-list,x-search,x-authors,x-timeline \
  --x-search-queries "半导体设备,光模块,PCB,覆铜板,英伟达,台积电,AI算力" \
  --x-priority-authors "livermoerR,cnfinancewatch,Deelu179242,tiany221" \
  --x-timeline following \
  --mode all
```

Scheduler defaults (same authors/queries) are baked into
`scripts/finagent-monitor-v3-scheduler.sh` and
`references/com.nexalpha.finagent-monitor.v3.plist`.

`x-authors` is a per-blogger recovery sync rather than a one-shot incremental
feed: every run rescans each configured priority author's recent timeline for
72 hours (up to 100 posts and 3 pages by default). The scheduler also rotates
30 locally observed FinAgent List bloggers per run, prioritizing accounts that
have never synced or waited longest since a successful sync. SQLite X-post ID
dedup discards repeats, recovering tweets missed by a transient network error.
Tune `FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS`, `FINAGENT_X_AUTHOR_LIMIT`,
`FINAGENT_AUTHOR_SYNC_LIMIT`, and `FINAGENT_X_AUTHOR_SYNC_MAX_PAGES` together
for a longer outage window. Per-author success/failure state is stored in
`author_timeline_sync_state`.

The ingest-only launcher (`scripts/ops/finagent-monitor-v3-ingest-only.sh`) keeps
author sync and longform disabled for its main list pass, but can run a bounded
whitelisted off-hours `x-authors` backfill after a successful list ingest when
`FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL=true` and
`FINAGENT_AUTHOR_BACKFILL_LIST` is set. It skips Asia/Shanghai weekday trading
windows `09:00-15:30` (covering `09:15-11:35` / `12:55-15:05`) and report peaks around `07:30` / `20:00`,
rotates at most `FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS` (default 2) authors per
run, enforces a persisted `>=3600s` cooldown, a non-blocking process lock, and a
consecutive-failure circuit breaker; failures never change the main ingest exit
code and `kaze` skips this path. See `README.md` for log fields.

Ad-hoc X fetch (agent):

```bash
python3 scripts/finagent-x-fetch.py --mode search --query "AI 算力" --limit 20
python3 scripts/finagent-x-fetch.py --mode thread --tweet-id 123 --ingest
python3 scripts/finagent-x-fetch.py --mode article --tweet-id 123
```

If Chrome cookie extraction is unstable, pass credentials directly:

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources bird \
  --auth-token "$AUTH_TOKEN" \
  --ct0 "$CT0" \
  --mode intraday
```

Replay from an existing JSON dump:

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources json-file \
  --json-input scripts/x-finagent-invest-20260327-1814.json \
  --mode all
```

Use portfolio overlay mapping:

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources json-file \
  --json-input scripts/x-finagent-invest-20260327-1814.json \
  --portfolio-path scripts/v3/data/portfolio.sample.json \
  --mode intraday
```

Force legacy mixed scoring for rollback verification:

```bash
FINAGENT_SCORING_MODE=legacy \
python3 scripts/finagent-monitor-v3.py \
  --sources json-file \
  --json-input scripts/x-finagent-invest-20260327-1814.json \
  --portfolio-path scripts/v3/data/portfolio.sample.json \
  --mode intraday
```

Optional AI-native semantic enrichment (L1 sectors/tickers/stance):

```bash
FINAGENT_ENABLE_ENTITY_EXTRACTION=true \
python3 scripts/finagent-monitor-v3.py --sources x-list --mode intraday
```

The OpenAI-compatible client reads `$HOME/.finagent/.env` keys `LLM_API_KEY`,
`LLM_BASE_URL`, and `LLM_MODEL`; process environment variables override the file.

This stage reuses `signal_entities` / `entity_extraction_state`, is bounded by
`FINAGENT_ENTITY_LIMIT`, `FINAGENT_ENTITY_SINCE_HOURS`,
`FINAGENT_ENTITY_WORKERS`, and optional `FINAGENT_ENTITY_GENRE`, and safely skips or records errors when no LLM key is
configured. It never blocks raw ingestion or deterministic scoring.

Run in lighter mode (disable network enrichment / OCR):

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources json-file \
  --json-input scripts/x-finagent-invest-20260327-1814.json \
  --disable-link-fetch \
  --disable-image-ocr \
  --mode intraday
```

Ingest articles from a generic news JSON dump (fields like `title`, `url`, `content`, `published_at`, `source` are mapped to the tweet-like schema):

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources news-json \
  --news-json-input path/to/your/articles.json \
  --mode all
```

Ingest from RSS/Atom feed:

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources rss-feed \
  --rss-feed-url "https://example.com/feed.xml" \
  --mode all
```

Enable video ASR with an external command template:

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources bird \
  --enable-video-asr \
  --asr-command 'my_asr_tool --input {audio_path} --output {transcript_path}' \
  --mode intraday
```

`{audio_path}`, `{video_path}`, `{transcript_path}` placeholders are supported.

Feedback CLI:

```bash
python3 scripts/finagent-feedback-v3.py add --signal-id 123 --label useful --note "manual confirmation"
python3 scripts/finagent-feedback-v3.py summary --days 14
python3 scripts/finagent-feedback-v3.py weights --days 30
python3 scripts/finagent-feedback-v3.py show-weights --path "$HOME/.finagent/feedback_weights.json"
```

## Ops

### Content audit and repair

The project-local harness replays stored raw payloads, rather than re-fetching X. Start with the runtime check, then use an isolated SQLite copy before any explicit production apply:

```bash
python3 scripts/v3/ops/content_audit.py preflight
python3 scripts/v3/ops/content_audit.py audit --reason image_ocr_failed
python3 scripts/v3/ops/content_audit.py dry-run --target-db /tmp/finagent-content-audit.db
python3 scripts/v3/ops/content_audit.py apply --apply --limit 200 --resume /tmp/content-audit-resume.json
```

See `docs/CONTENT_AUDIT_HARNESS.md` for status semantics and acceptance checks.

Scheduler with fixed sessions (premarket/intraday/eod) and retry:

```bash
bash scripts/finagent-monitor-v3-scheduler.sh auto
# also supported:
bash scripts/finagent-monitor-v3-scheduler.sh --mode=auto
```

Health check:

```bash
bash scripts/finagent-monitor-v3-healthcheck.sh
```

Acceptance report (phase-4A/4B/4C/5/6 metrics):

```bash
python3 scripts/v3/ops/acceptance_report.py --window-hours 72
```

Outputs:
- `$HOME/.finagent/reports/acceptance/acceptance-YYYYMMDD-HHMMSS.md`
- `$HOME/.finagent/reports/acceptance/acceptance-YYYYMMDD-HHMMSS.json`

LaunchAgent template:

`references/com.nexalpha.finagent-monitor.v3.plist`

Switch launchd to v3 (disable v2, enable v3):

```bash
bash scripts/ops/switch_to_v3_launchd.sh
```

Legacy v1/v2 launchd files and rollback helpers remain in the source repo's archive and were not copied into this source-only package. New data-retention archives go to `$HOME/.finagent/archives/`.

Fact-store retention keeps the last 60 days by source-post `created_at`. The default is dry-run; `--apply` exports and verifies affected rows before the transactional delete and `VACUUM`:

```bash
python3 scripts/ops/archive_old_posts.py
python3 scripts/ops/archive_old_posts.py --apply
```

Old raw-event IDs are removed from the dedupe key; rescanning the same expired window can reinsert those posts. Dead-letter rows are archived and retained with their raw-event reference cleared. The archive is stored under `$HOME/.finagent/archives/`.

Retention cleanup (logs/reports + DB vacuum):

```bash
bash scripts/ops/retention_cleanup.sh --dry-run
bash scripts/ops/retention_cleanup.sh
```

Pre-release check (tests + acceptance report + healthcheck):

```bash
bash scripts/ops/pre_release_check.sh
```

72h observation loop and summary:

```bash
bash scripts/ops/observe_72h.sh --duration-hours 72 --interval-minutes 60
python3 scripts/ops/observe_72h_summary.py
```

## Tests

Run minimal regression tests:

```bash
python3 -m unittest discover -s scripts/v3/tests -p "test_*.py"
```

## Dashboard

Run the local content dashboard (queries are read-only; feedback and blogger sync are explicit actions):

```bash
# from the modeSkills repository root
python3 dashboard/app.py
```

Open `http://127.0.0.1:8765` for a manual default run; the existing managed service uses 8766. Choose a separate port such as 8767 and an isolated DB for verification.

Dashboard queries never create schema or call an LLM. Four reading tasks expose source-grounded summaries or explicitly labelled excerpts, source links and evidence state; Trace is collapsed. Explicit same-origin feedback POSTs write user labels, and blogger sync uses the existing ingestion pipeline. Author profiles describe observed history, not complete X coverage.

## Data model

- `source_cursors`: per-source incremental cursor/high-water (author timelines do not use it as an X pagination cursor)
- `author_timeline_sync_state`: per-author recovery-window sync success/failure audit state
- `raw_events`: immutable raw payload
- `normalized_posts`: canonical text, links, media metadata
- `events` + `event_members`: first-pass clustering
- `fact_signals`: scored investment candidates
- `content_enrichments`: link metadata + image OCR + video transcript placeholders
- `author_profiles`: lightweight pipeline-side author reliability memory; the richer dashboard blogger profile is a read-time aggregate across observed List history
- `feedback`: existing signal labels; `raw_feedback`: labels for raw posts without inventing a signal ID
- `content_assessments`: cached purpose, summary, source paragraph quotes, eligibility and body hash
- `finagent_research_queue`: durable pending/retry/rejected/complete source intake state, independent of the old global cursor
- `ingestion_runs`: run-level observability

## Notes

- Video ASR is pluggable via `--asr-command`; without it, videos are marked pending.
- Objective scoring is default; the provided `portfolio.json` is used for personalization overlay only.
- Signal denoising: ticker extraction filters common uppercase noise and requires stricter context for short US tickers; link enrichment marks `low_quality_summary` and prioritizes non-twitter正文链接摘要。
- Feedback loop: pipeline can auto-build/load `feedback_weights.json` and apply global + author + theme + tag multipliers to score calibration.
- Portfolio linkage: reports include `我的组合映射` overlay section; `高影响事件/板块影响/重点个股` are ranked by objective impact.
- Rollback switch: `FINAGENT_SCORING_MODE=legacy` restores the old mixed scoring path for validation only.
- Designed for extension: add new source adapters under `finagent_monitor_v3/adapters/`.
