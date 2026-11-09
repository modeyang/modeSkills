#!/usr/bin/env python3
"""L1 semantic backfill: extract sectors/tickers/stance into signal_entities.

Extraction is idempotent — events already present in entity_extraction_state
are skipped, so re-running only pays for new content.

Examples:
    # dry run, no writes
    python3 scripts/finagent-entity-extract.py --limit 5 --dry-run

    # backfill the last 24h of alpha candidates
    python3 scripts/finagent-entity-extract.py --since-hours 24 --min-score 60 --limit 100

    # long-form posts only, isolated database
    FINAGENT_DB_PATH=/tmp/finagent_verify.db python3 scripts/finagent-entity-extract.py --genre essay
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "v3"))

from finagent_monitor_v3.analysis.entity_extraction import (  # noqa: E402
    EntityExtractor,
    default_workers,
    extract_text,
)
from finagent_monitor_v3.analysis.llm_client import LLMConfig  # noqa: E402
from finagent_monitor_v3.config import PipelineConfig  # noqa: E402
from finagent_monitor_v3.storage.repository import Repository  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FinAgent L1 entity extraction")
    parser.add_argument("--db-path", type=Path, default=None, help="defaults to FINAGENT_DB_PATH")
    parser.add_argument("--limit", type=int, default=50, help="max posts per run")
    parser.add_argument(
        "--since-hours", type=int, default=24, help="only posts newer than N hours (0 = all)"
    )
    parser.add_argument("--min-score", type=float, default=None, help="only posts with score >= N")
    parser.add_argument(
        "--genre", choices=["flash", "news", "essay"], default=None, help="content genre filter"
    )
    parser.add_argument("--workers", type=int, default=default_workers(), help="parallel LLM calls")
    parser.add_argument("--text", default=None, help="extract from an ad-hoc string and exit")
    parser.add_argument("--dry-run", action="store_true", help="extract without writing to the DB")
    args = parser.parse_args(argv)

    config = LLMConfig.from_env()
    if not config.enabled:
        print("LLM not configured: set FINAGENT_LLM_API_KEY or DASHSCOPE_API_KEY", file=sys.stderr)
        return 2

    if args.text:
        result = extract_text(args.text, config)
        print(f"status={result.status} stance={result.stance} summary={result.summary}")
        for entity in result.entities:
            print(f"  {entity.entity_type:7} {entity.entity_value} ({entity.canonical_key})")
        return 0 if result.status == "ok" else 1

    pipeline = PipelineConfig.from_env()
    db_path = args.db_path or pipeline.db_path
    if not Path(db_path).exists():
        print(f"database not found: {db_path}", file=sys.stderr)
        return 2

    if args.dry_run:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
    else:
        repository = Repository(db_path)
        repository.init_schema()
        conn = repository.conn

    try:
        extractor = EntityExtractor(conn, config)
        stats = extractor.run(
            limit=args.limit,
            since_hours=args.since_hours or None,
            min_score=args.min_score,
            workers=args.workers,
            genre=args.genre,
        )
    finally:
        conn.close()

    print(
        f"db={db_path}\n"
        f"model={config.model} dry_run={args.dry_run}\n"
        f"processed={stats['processed']} ok={stats['ok']} "
        f"empty={stats['empty']} error={stats['error']} entities={stats['entities']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
