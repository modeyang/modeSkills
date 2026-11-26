from __future__ import annotations

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS source_cursors (
    source TEXT PRIMARY KEY,
    cursor_value TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS author_timeline_sync_state (
    author_username TEXT PRIMARY KEY,
    source TEXT NOT NULL DEFAULT 'x-authors',
    recovery_hours INTEGER NOT NULL,
    last_attempt_at TEXT NOT NULL,
    last_success_at TEXT,
    last_fetched_count INTEGER NOT NULL DEFAULT 0,
    last_latest_post_id TEXT,
    last_error TEXT
);

CREATE TABLE IF NOT EXISTS report_watermarks (
    report_mode TEXT PRIMARY KEY,
    watermark TEXT NOT NULL,
    watermark_signal_id INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS report_event_state (
    report_mode TEXT NOT NULL,
    event_key TEXT NOT NULL,
    max_score REAL NOT NULL DEFAULT 0,
    impact_sectors_json TEXT NOT NULL DEFAULT '[]',
    impact_tickers_json TEXT NOT NULL DEFAULT '[]',
    last_signal_id INTEGER,
    last_reported_at TEXT NOT NULL,
    PRIMARY KEY(report_mode, event_key)
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    fetched_count INTEGER NOT NULL DEFAULT 0,
    inserted_raw_count INTEGER NOT NULL DEFAULT 0,
    normalized_count INTEGER NOT NULL DEFAULT 0,
    signal_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    error_text TEXT
);

CREATE TABLE IF NOT EXISTS raw_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_post_id TEXT NOT NULL,
    source_cursor TEXT,
    author_id TEXT,
    author_username TEXT,
    author_name TEXT,
    created_at TEXT,
    fetched_at TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    UNIQUE(source, source_post_id)
);

CREATE INDEX IF NOT EXISTS idx_raw_source_created_at
ON raw_events(source, created_at DESC);

CREATE TABLE IF NOT EXISTS normalized_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_event_id INTEGER NOT NULL UNIQUE,
    canonical_text TEXT,
    normalized_text_hash TEXT,
    links_json TEXT,
    image_urls_json TEXT,
    video_urls_json TEXT,
    media_meta_json TEXT,
    is_reply INTEGER NOT NULL DEFAULT 0,
    is_repost INTEGER NOT NULL DEFAULT 0,
    referenced_post_ids_json TEXT,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_norm_text_hash
ON normalized_posts(normalized_text_hash);

CREATE TABLE IF NOT EXISTS events (
    event_key TEXT PRIMARY KEY,
    title TEXT,
    first_seen_at TEXT,
    last_seen_at TEXT,
    post_count INTEGER NOT NULL DEFAULT 0,
    representative_raw_event_id INTEGER
);

CREATE TABLE IF NOT EXISTS event_members (
    event_key TEXT NOT NULL,
    raw_event_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(event_key, raw_event_id),
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS fact_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_event_id INTEGER NOT NULL,
    event_key TEXT NOT NULL,
    signal_type TEXT NOT NULL,
    sentiment TEXT NOT NULL,
    score REAL NOT NULL,
    confidence REAL NOT NULL,
    categories_json TEXT,
    tags_json TEXT,
    evidence_json TEXT,
    generated_at TEXT NOT NULL,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_signal_generated
ON fact_signals(generated_at DESC);

CREATE INDEX IF NOT EXISTS idx_signal_event
ON fact_signals(event_key, generated_at DESC);

CREATE INDEX IF NOT EXISTS idx_signal_raw_event
ON fact_signals(raw_event_id, generated_at DESC);

CREATE TABLE IF NOT EXISTS content_enrichments (
    raw_event_id INTEGER PRIMARY KEY,
    link_meta_json TEXT,
    image_ocr_json TEXT,
    video_meta_json TEXT,
    content_resolution_json TEXT,
    status TEXT NOT NULL,
    error_text TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS content_remediation_cases (
    raw_event_id INTEGER NOT NULL,
    component TEXT NOT NULL,
    item_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    retryable INTEGER NOT NULL DEFAULT 0,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TEXT NOT NULL,
    resolved_at TEXT,
    PRIMARY KEY(raw_event_id, component, item_url),
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_content_remediation_status
ON content_remediation_cases(status, last_attempt_at DESC);

CREATE TABLE IF NOT EXISTS content_completeness (
    raw_event_id INTEGER PRIMARY KEY,
    completeness_score REAL NOT NULL,
    missing_reasons_json TEXT,
    coverage_json TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS analysis_packets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_event_id INTEGER NOT NULL,
    signal_id INTEGER NOT NULL,
    score REAL NOT NULL,
    confidence REAL NOT NULL,
    completeness_score REAL NOT NULL,
    evidence_refs_json TEXT,
    packet_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    created_at TEXT NOT NULL,
    error_text TEXT,
    UNIQUE(raw_event_id, signal_id),
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE,
    FOREIGN KEY(signal_id) REFERENCES fact_signals(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_analysis_packets_status
ON analysis_packets(status, created_at DESC);

CREATE TABLE IF NOT EXISTS dead_letter_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_event_id INTEGER,
    source TEXT NOT NULL,
    source_post_id TEXT,
    step TEXT NOT NULL,
    error_text TEXT NOT NULL,
    error_type TEXT,
    payload_json TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 3,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_dlq_status
ON dead_letter_queue(status, created_at DESC);

CREATE TABLE IF NOT EXISTS pipeline_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    step TEXT NOT NULL,
    source TEXT,
    source_id TEXT,
    rating TEXT,
    duration_ms INTEGER,
    status TEXT NOT NULL,
    output_path TEXT,
    skill_ids_json TEXT,
    detail_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_pipeline_events_ts
ON pipeline_events(ts DESC);

CREATE TABLE IF NOT EXISTS author_profiles (
    source TEXT NOT NULL,
    author_username TEXT NOT NULL,
    author_name TEXT,
    post_count INTEGER NOT NULL DEFAULT 0,
    avg_score REAL NOT NULL DEFAULT 0,
    avg_confidence REAL NOT NULL DEFAULT 0,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY(source, author_username)
);

CREATE TABLE IF NOT EXISTS signal_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_event_id INTEGER NOT NULL,
    entity_type TEXT NOT NULL,
    entity_value TEXT NOT NULL,
    canonical_key TEXT NOT NULL,
    stance TEXT,
    confidence REAL,
    model TEXT,
    extracted_at TEXT NOT NULL,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_signal_entities_uniq
ON signal_entities(raw_event_id, entity_type, canonical_key);

CREATE INDEX IF NOT EXISTS idx_signal_entities_lookup
ON signal_entities(entity_type, canonical_key, extracted_at DESC);

CREATE INDEX IF NOT EXISTS idx_signal_entities_event
ON signal_entities(raw_event_id);

CREATE TABLE IF NOT EXISTS entity_extraction_state (
    raw_event_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL,
    model TEXT,
    entity_count INTEGER NOT NULL DEFAULT 0,
    error_text TEXT,
    extracted_at TEXT NOT NULL,
    FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_entity_extraction_state_status
ON entity_extraction_state(status, extracted_at DESC);

CREATE TABLE IF NOT EXISTS author_professionalism (
    author_username TEXT PRIMARY KEY,
    score REAL NOT NULL,
    raw_score REAL NOT NULL,
    grade TEXT NOT NULL,
    post_count INTEGER NOT NULL DEFAULT 0,
    essay_rate REAL,
    sample_level TEXT,
    scope TEXT NOT NULL DEFAULT 'all',
    computed_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_author_professionalism_score
ON author_professionalism(score DESC);

CREATE TABLE IF NOT EXISTS signal_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    author_or_org TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    body_excerpt TEXT NOT NULL DEFAULT '',
    entities_json TEXT NOT NULL DEFAULT '[]',
    claims_json TEXT NOT NULL DEFAULT '[]',
    evidence_type TEXT NOT NULL,
    published_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    raw_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(source, source_id)
);

CREATE INDEX IF NOT EXISTS idx_signal_evidence_pub
ON signal_evidence(published_at DESC);
"""
