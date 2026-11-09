#!/usr/bin/env python3
"""Retry failed events from the Dead Letter Queue.

Usage:
    python3 ops/retry_dlq.py [--db PATH] [--limit N] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# Allow running from ops/ or v3/ root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finagent_monitor_v3.analysis.extractors import to_normalized_post, to_source_post
from finagent_monitor_v3.analysis.scoring import make_fact_signal
from finagent_monitor_v3.analysis.completeness import compute_content_completeness
from finagent_monitor_v3.analysis.enrichers import ContentEnricher
from finagent_monitor_v3.analysis.clustering import EventClusterer
from finagent_monitor_v3.analysis.packets import build_analysis_packet, should_queue_packet
from finagent_monitor_v3.analysis.portfolio import load_portfolio
from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.feedback.service import build_feedback_weights, load_feedback_weights
from finagent_monitor_v3.storage import Repository
from finagent_monitor_v3.utils.text import short_text
from finagent_monitor_v3.utils.time import utc_now_iso


def _best_link_summary(link_meta: list[dict]) -> str:
    for item in link_meta:
        if not isinstance(item, dict):
            continue
        domain = str(item.get("domain") or "").lower()
        summary = str(item.get("summary") or "").strip()
        if summary and not any(domain.endswith(d) for d in ("twitter.com", "x.com", "t.co")):
            return summary
    return ""


def retry_one(repo: Repository, row: dict, *, dry_run: bool = False) -> str:
    """Retry a single DLQ entry. Returns status string."""
    raw_event_id = row["raw_event_id"]

    if dry_run:
        return "DRY_RUN"

    # Fetch original raw event
    raw = repo.conn.execute(
        "SELECT * FROM raw_events WHERE id = ?", (raw_event_id,)
    ).fetchone()
    if not raw:
        repo.update_dlq_status(row["id"], status="exhausted", error_text="raw_event missing")
        return "SKIP_NO_RAW"

    raw_payload = json.loads(raw["raw_json"])
    source_post = to_source_post(raw["source"], {
        "source_post_id": raw["source_post_id"],
        "created_at": raw["created_at"],
        "author_id": raw["author_id"],
        "author_username": raw["author_username"],
        "author_name": raw["author_name"],
        "text": raw_payload.get("text", ""),
        "raw_payload": raw_payload,
    })

    normalized_post = to_normalized_post(raw_event_id, source_post)
    seen_count = repo.get_hash_seen_count(normalized_post.normalized_text_hash)
    repo.insert_normalized_post(normalized_post)

    # Minimal enrichment (no external fetches for retry)
    enrichment_payload = {
        "link_meta": [], "image_ocr": [], "video_meta": [],
        "status": "skipped", "error_text": None,
    }
    completeness = compute_content_completeness(normalized_post, enrichment=enrichment_payload)
    repo.upsert_content_completeness(completeness)

    # Scoring
    config = PipelineConfig.from_env()
    portfolio = load_portfolio(config.portfolio_path)
    feedback_weights = {"global_multiplier": 1.0, "author_adjustments": {}, "theme_adjustments": {}, "tag_adjustments": {}, "label_bias": {}}
    clusterer = EventClusterer(repo=repo)

    author_stats = repo.get_author_reliability(source=source_post.source, author_username=source_post.author_username)
    event_key = clusterer.assign_event_key(normalized_post)
    signal = make_fact_signal(
        normalized_post,
        seen_count_before_insert=seen_count,
        enrichment=enrichment_payload,
        event_key_override=event_key,
        author_reliability=float(author_stats["reliability"]),
        author_history_count=int(author_stats["post_count"]),
        portfolio=portfolio,
        link_summary="",
        feedback_weights=feedback_weights,
        author_username=source_post.author_username,
        scoring_mode=config.scoring_mode,
    )
    repo.add_event_membership(
        event_key=signal.event_key,
        raw_event_id=raw_event_id,
        title=short_text(source_post.text, 90) or "Untitled event",
        created_at=source_post.created_at,
    )
    signal_id = repo.insert_fact_signal(signal)
    repo.upsert_author_profile(
        source=source_post.source,
        author_username=source_post.author_username,
        author_name=source_post.author_name,
        score=signal.score,
        confidence=signal.confidence,
    )

    # Mark resolved
    repo.update_dlq_status(row["id"], status="resolved")
    repo.insert_pipeline_event(
        ts=utc_now_iso(),
        step="dlq_retry",
        source=raw["source"],
        source_id=raw["source_post_id"],
        status="success",
        detail={"dlq_id": row["id"], "raw_event_id": raw_event_id, "signal_id": signal_id},
    )
    return "RESOLVED"


def main() -> None:
    parser = argparse.ArgumentParser(description="Retry DLQ entries")
    parser.add_argument("--db", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "finagent_monitor_v3.db")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    repo = Repository(args.db)
    repo.init_schema()

    pending = repo.fetch_pending_dlq(limit=args.limit)
    print(f"DLQ pending: {len(pending)} entries (limit={args.limit})")

    if not pending:
        print("Nothing to retry.")
        repo.close()
        return

    counts: dict[str, int] = {}
    for row in pending:
        status = retry_one(repo, row, dry_run=args.dry_run)
        counts[status] = counts.get(status, 0) + 1
        print(f"  DLQ#{row['id']} raw#{row['raw_event_id']} step={row['step']} → {status}")

    print(f"\nSummary: {counts}")
    dlq_stats = repo.count_dlq()
    print(f"DLQ state: {dlq_stats}")
    repo.close()


if __name__ == "__main__":
    main()
