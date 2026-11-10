# FinAgent Monitor v3 Architecture

## Goal

FinAgent Monitor v3 upgrades the old single-source tweet watcher into a multi-source, full-content, fact-store-driven pipeline for investment monitoring.

Core goals:

- ingest from multiple information sources, not only `bird`
- retain the full evidence chain, not only plain text
- persist facts durably for intraday, end-of-day, and premarket use
- keep scoring objective-first, with portfolio overlay and feedback calibration layered on top
- expose the same processing chain to a read-only dashboard

## System Architecture

```mermaid
flowchart LR
    subgraph Sources["1. Source Adapters"]
        B["x-list / bird\nX List"]
        XS["x-search\nbird/opencli search"]
        XA["x-authors\npriority accounts"]
        XT["x-timeline\nopencli following"]
        J["json-file\nreplay / backfill"]
        N["news-json\ngeneric news dump"]
        R["rss-feed\nRSS / Atom"]
    end

    subgraph Ingest["2. Ingestion + Normalization"]
        SP["SourcePost\nsource_post_id\ncreated_at\nauthor_*\ntext\nraw_payload"]
        RE["raw_events\nimmutable raw payload"]
        NP["normalized_posts\ncanonical_text\nlinks_json\nimage_urls_json\nvideo_urls_json\nnormalized_text_hash"]
    end

    subgraph Enrich["3. Content Enrichment"]
        CE["content_enrichments\nlink_meta_json\nimage_ocr_json\nvideo_meta_json\nstatus / error_text"]
    end

    subgraph Analyze["4. Analysis + Fact Generation"]
        EV["events + event_members\nsame-topic clustering"]
        SG["fact_signals\nsignal_type\nsentiment\nscore\nconfidence\ncategories_json\ntags_json\nevidence_json"]
        AP["author_profiles\nauthor reliability history"]
        FB["feedback\nuseful / useless / neutral"]
    end

    subgraph Outputs["5. Outputs"]
        IR["Intraday report"]
        ER["End-of-day report"]
        PR["Premarket report"]
        DB["Read-only dashboard\nFeed + Trace Detail"]
    end

    SC["source_cursors"]
    RUN["ingestion_runs"]
    PF["portfolio overlay\npositions / themes"]

    B --> SP
    J --> SP
    N --> SP
    R --> SP

    SP --> RE
    RE --> NP
    NP --> CE
    NP --> EV
    NP --> SG
    CE --> SG
    EV --> SG
    AP --> SG
    FB --> SG
    PF --> SG

    SG --> IR
    SG --> ER
    SG --> PR
    RE --> DB
    NP --> DB
    CE --> DB
    SG --> DB
    EV --> DB
    RUN --> DB

    SC -. incremental fetch .-> B
    SC -. incremental fetch .-> R
    RUN -. run metrics .-> IR
```

## Pipeline Stages

### 1. Source adapters

Current adapters:

- `bird` / `x-list`: live X List timeline (`bird` + `opencli` fallback via `x_runtime`)
- `x-search`: keyword/topic live search
- `x-authors`: priority-author timelines plus a rotating pool of locally observed List bloggers; each author rescans an overlapping recovery window instead of using the local high-water ID as X pagination
- `x-timeline`: home following/for-you via opencli
- `json-file`: replay, backfill, testing
- `news-json`: article dump mapped to tweet-like payloads
- `rss-feed`: RSS/Atom ingestion

Content genres after normalize:

- `flash`: short timely posts
- `news`: external article links with body summary
- `essay`: long posts / threads / X Articles — always deep-fetched via `bird thread` or `opencli twitter thread|article` (capped by `FINAGENT_LONGFORM_MAX_PER_RUN`)

All adapters are normalized into a shared `SourcePost` shape before storage. X channels cross-dedupe on `source_post_id`. For `x-authors`, the overlapping per-author recovery window makes this dedup intentional: a post missed during a transient fetch failure remains eligible on a later successful run.

### 2. Ingestion and normalization

The pipeline converts each incoming payload into:

1. `SourcePost`
2. `raw_events` row
3. `NormalizedPost`

Key responsibilities:

- preserve immutable raw payload in `raw_events.raw_json`
- normalize timestamp, author fields, and core text
- extract links from text, entities, and nested payload URLs
- extract media URLs and media status placeholders
- compute `normalized_text_hash` for soft dedup and clustering input

### 3. Content enrichment

`ContentEnricher` extends the normalized post with external evidence:

- link metadata and summary
- image OCR snippets
- video transcript metadata through pluggable ASR

The result is written to `content_enrichments`. Enrichment is optional and bounded; the pipeline still works if OCR, fetch, or ASR is disabled.

### 4. Event and signal generation

Each normalized post is analyzed in two parallel directions:

- clustering: assign or create an `event_key` for same-topic grouping
- scoring: generate one `fact_signals` record per inserted raw event

Signal generation combines:

- text categories and tags
- sentiment polarity
- freshness and novelty
- media / link enrichment quality
- author reliability from `author_profiles`
- objective impact inference
- portfolio relevance overlay
- feedback calibration multiplier

### 5. Outputs and observability

The same fact-store powers four downstream consumers:

- `render_intraday()`
- `render_eod()`
- `render_premarket()`
- local read-only dashboard

The dashboard does not mutate ingestion, scoring, or reports. It only queries the existing SQLite store and reconstructs the processing trace.

## End-to-End Field Flow

The diagram below shows how one single input item becomes a report entry.

```mermaid
flowchart TD
    A["Adapter payload\nraw source JSON"] --> B["SourcePost\nsource\nsource_post_id\ncreated_at\nfetched_at\nauthor_id\nauthor_username\nauthor_name\ntext\nraw_payload"]
    B --> C["raw_events\nid\nsource\nsource_post_id\nsource_cursor\nauthor_*\ncreated_at\nfetched_at\nraw_json"]
    B --> D["NormalizedPost\ncanonical_text\nnormalized_text_hash\nlinks[]\nimage_urls[]\nvideo_urls[]\nmedia_meta\nis_reply\nis_repost\nreferenced_post_ids[]"]
    C --> D

    D --> E["normalized_posts\nraw_event_id\ncanonical_text\nnormalized_text_hash\nlinks_json\nimage_urls_json\nvideo_urls_json\nmedia_meta_json\nis_reply\nis_repost\nreferenced_post_ids_json"]

    D --> F["content_enrichments\nlink_meta_json\nimage_ocr_json\nvideo_meta_json\nstatus\nerror_text\nupdated_at"]

    D --> G["event_key\nfrom clusterer / text hash / domain context"]
    G --> H["events\nevent_key\ntitle\nfirst_seen_at\nlast_seen_at\npost_count\nrepresentative_raw_event_id"]
    G --> I["event_members\nevent_key\nraw_event_id\ncreated_at"]

    D --> J["objective analysis\ncategories\ntags\nsentiment\nimpact_regions\nimpact_sectors\nimpact_tickers\nimpact_themes"]
    F --> J
    J --> K["portfolio overlay\nmatched_positions\nmatched_themes\nportfolio_exposure_score"]
    J --> L["author profile\nreliability\nhistory count"]
    J --> M["feedback multiplier"]

    E --> N["fact_signals\nraw_event_id\nevent_key\nsignal_type\nsentiment\nscore\nconfidence\ncategories_json\ntags_json\nevidence_json\ngenerated_at"]
    F --> N
    H --> N
    K --> N
    L --> N
    M --> N

    N --> O["rows_to_signal_items()\nreport-ready item"]
    H --> P["rows_to_event_cards()\nevent-card item"]

    O --> Q["Intraday / Premarket detail sections\n作者\n客观分\n板块\n个股\n主题\n组合映射\n动作建议\n链接摘要 / OCR / 视频转写"]
    O --> R["Aggregate sections\n高影响事件\n板块影响\n重点个股\n我的组合映射"]
    P --> S["EOD event clusters\n今日高分事件簇"]
```

## Storage-to-Meaning Mapping

| Layer | Main table / object | What it stores | Why it exists |
|---|---|---|---|
| Source input | `SourcePost` | common in-memory shape from all adapters | unify all sources before persistence |
| Raw persistence | `raw_events` | immutable source payload and source identity | preserve original evidence and replayability |
| Normalized content | `normalized_posts` | canonical text, links, media URLs, hash, reply/repost flags | provide stable downstream analysis input |
| Enrichment | `content_enrichments` | link summary, OCR, video transcript metadata, status | attach richer evidence without mutating raw payload |
| Topic grouping | `events`, `event_members` | clustered event identity and post membership | support EOD grouping and multi-post traceability |
| Scored facts | `fact_signals` | investment-oriented signal record with score/confidence/evidence | drive reports and ranking |
| Author memory | `author_profiles` | running author quality profile | affect reliability-aware scoring |
| Blogger read model | `dashboard/blogger_profiles.py` | List-history topic mix, explainable professionalism, pipeline/content gaps | power the read-only blogger management view without widening the fact-store schema |
| User feedback | `feedback` | manual labels such as `useful` / `useless` / `neutral` | calibrate future scoring |
| Run observability | `ingestion_runs`, `source_cursors`, `author_timeline_sync_state` | batch metrics, incremental cursors, and per-author recovery-sync state | support scheduler safety and incomplete-timeline audits |

## Key Fields by Stage

| Stage | Produced fields | Consumed by |
|---|---|---|
| Adapter payload -> `SourcePost` | `source`, `source_post_id`, `created_at`, `author_*`, `text`, `raw_payload` | raw insert, normalization |
| `to_normalized_post()` | `canonical_text`, `normalized_text_hash`, `links`, `image_urls`, `video_urls`, `media_meta`, `is_reply`, `is_repost`, `referenced_post_ids` | normalization table, clustering, scoring, enrichment |
| `ContentEnricher` | `link_meta`, `image_ocr`, `video_meta`, `status`, `error_text` | scoring evidence, dashboard trace, report snippets |
| `EventClusterer` | `event_key` | `events`, `event_members`, `fact_signals` |
| `make_fact_signal()` | `signal_type`, `sentiment`, `score`, `confidence`, `categories`, `tags`, `evidence` | report ranking and action suggestion |
| `rows_to_signal_items()` | `objective_impact_score`, `impact_sectors`, `impact_tickers`, `portfolio_exposure_score`, `matched_positions`, `feedback_multiplier`, `action_recommendation` | all report sections and dashboard detail panel |
| `rows_to_event_cards()` | `title`, `max_score`, `avg_score`, `post_count`, `sentiments`, `categories`, `tags`, `links` | EOD event-cluster section |

## How One Item Becomes a Report Entry

For a single post or article, the practical transformation is:

1. fetch source payload from adapter
2. map to `SourcePost`
3. insert immutable record into `raw_events`
4. derive `NormalizedPost` and insert into `normalized_posts`
5. enrich links / images / videos into `content_enrichments`
6. cluster into an `event_key`
7. score into one `fact_signals` row with `evidence_json`
8. join `fact_signals + raw_events + normalized_posts + content_enrichments + events`
9. convert joined rows into report-ready `signal_items` / `event_cards`
10. render markdown reports and expose the same chain in the dashboard

## Current Output Surfaces

### Reports

- `FinAgent-v3-intraday-*.md`
- `FinAgent-v3-eod-*.md`
- `FinAgent-v3-premarket-*.md`

Core report sections:

- `高影响事件`
- `板块影响`
- `重点个股`
- `我的组合映射`
- per-signal detail blocks
- EOD-only `今日高分事件簇`

### Dashboard

The dashboard is a read-only observer on top of the same SQLite store. It is intended to answer:

- what just entered the pipeline
- how that item was normalized
- whether it was enriched
- which event cluster it joined
- what score and confidence it received
- how it finally appeared in downstream output

## Dashboard Panel Mapping

The dashboard is split into left-side navigation and right-side trace detail. Each panel is backed by explicit JSON routes in `dashboard/app.py` and SQL/file queries in `dashboard/queries.py`.

### Left panel: Live Feed

- UI location: `Live Feed`
- API: `/api/feed`
- Query function: `fetch_feed_rows()`
- Primary sources:
  - `raw_events`: source, author, `created_at`, `fetched_at`, raw text excerpt
  - `normalized_posts`: whether standardization completed
  - `content_enrichments`: whether enrichment completed
  - `fact_signals`: latest `signal_type` and `score`
  - reports directory scan: whether this item has already appeared in `intraday` / `premarket` / `eod`

Feed status is derived as:

- `ingested` -> only `raw_events`
- `normalized` -> joined `normalized_posts`
- `enriched` -> joined `content_enrichments`
- `scored` -> joined `fact_signals`
- `reported` -> matched report file content

Current feed filters map to:

- source filter -> `raw_events.source`
- author filter -> `raw_events.author_username` / `author_name`
- time window -> `COALESCE(raw_events.created_at, raw_events.fetched_at)`
- signal filter -> presence of `fact_signals`
- report filter -> report file scan result

### Left panel: 分析报告

- UI location: `分析报告`
- API: `/api/reports`, `/api/report/<filename>`
- Query functions: `fetch_reports()`, `fetch_report_content()`
- Primary sources:
  - report files under `$HOME/.finagent/reports/`
  - filename parsing for `mode`, `date`, `time`
  - file content read for full report body

This panel does not read SQLite directly. It is a filesystem view over generated markdown outputs.

### Right panel: Trace Detail

- UI location: `Trace Detail`
- API: `/api/trace/<raw_event_id>`
- Query function: `fetch_trace_detail()`
- Primary sources:
  - `raw_events`
  - `normalized_posts`
  - `content_enrichments`
  - latest `fact_signals` row for this `raw_event_id`
  - `events`
  - report file scan by `source_post_id`

The right panel is intentionally rendered as 4 stages:

1. `输入`
   - from `raw_events` and `raw_json`
   - shows source, author, raw text, raw payload summary, and raw media counts
2. `标准化`
   - from `normalized_posts`
   - shows `canonical_text`, `normalized_text_hash`, extracted links/media, reply/repost flags
3. `内容富化`
   - from `content_enrichments`
   - shows link metadata, OCR output, video transcript metadata, enrichment status and errors
4. `结果映射`
   - from `fact_signals`, `events`, and report scan result
   - shows `signal_type`, `score`, `confidence`, `sentiment`, `event_key`, categories, tags, and which reports included the item

### Dashboard-to-Pipeline Correspondence

| Dashboard surface | API | Query function | Main backing data |
|---|---|---|---|
| Feed list | `/api/feed` | `fetch_feed_rows()` | `raw_events` + left joins to `normalized_posts`, `content_enrichments`, `fact_signals` + report directory scan |
| Author dropdown | `/api/authors` | `fetch_authors()` | distinct recent authors from `raw_events` |
| Report list | `/api/reports` | `fetch_reports()` | generated markdown files in `$HOME/.finagent/reports/` |
| Report content | `/api/report/<filename>` | `fetch_report_content()` | selected markdown report file |
| Trace detail | `/api/trace/<raw_event_id>` | `fetch_trace_detail()` | `raw_events` + `normalized_posts` + `content_enrichments` + latest `fact_signals` + `events` + report directory scan |

## Files

- CLI entry: `scripts/finagent-monitor-v3.py`
- Package root: `scripts/v3/finagent_monitor_v3/`
- Dashboard: `dashboard/app.py`
- SQLite DB default: `$HOME/.finagent/finagent_monitor_v3.db`
- Reports default: `$HOME/.finagent/reports/`
- Feedback weights default: `$HOME/.finagent/feedback_weights.json`

## Current Status

Implemented:

- [x] multi-source adapter interface
- [x] normalization and soft dedup input
- [x] SQLite fact-store schema and persistence
- [x] link / OCR / video enrichment hooks
- [x] event clustering and signal generation
- [x] author reliability profiling
- [x] portfolio-aware overlay
- [x] feedback-based calibration hook
- [x] intraday / EOD / premarket reports
- [x] read-only dashboard for trace observation

Deferred:

- [ ] fully automated closed-loop weight learning from feedback
