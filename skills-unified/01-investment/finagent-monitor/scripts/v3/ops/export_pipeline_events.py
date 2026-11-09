#!/usr/bin/env python3
"""Export pipeline_events to JSONL for SkillClaw Dashboard consumption.

Usage:
    python3 ops/export_pipeline_events.py [--db PATH] [--hours N] [--output PATH]

Output: One JSON object per line (JSONL), suitable for SkillClaw Dashboard ingest.

Schema per line:
{
    "ts": "2026-05-24T12:00:00",
    "step": "post_process",
    "source": "bird",
    "source_id": "1234567890",
    "rating": "A",
    "duration_ms": 450,
    "status": "success",
    "skill_ids": ["finagent-v3-ingest"],
    "detail": {"score": 82.5, "confidence": 0.72}
}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finagent_monitor_v3.config import (
    DEFAULT_DATA_DIR,
    DEFAULT_EXPORT_DIR,
    PipelineConfig,
    ensure_private_data_dir,
)
from finagent_monitor_v3.storage import Repository
from finagent_monitor_v3.utils.time import cutoff_iso


def export_jsonl(repo: Repository, hours: int, output: Path) -> int:
    """Export pipeline events from last N hours to JSONL file."""
    cutoff = cutoff_iso(hours)
    rows = repo.conn.execute(
        """
        SELECT ts, step, source, source_id, rating, duration_ms, status,
               output_path, skill_ids_json, detail_json
        FROM pipeline_events
        WHERE ts >= ?
        ORDER BY ts ASC
        """,
        (cutoff,),
    ).fetchall()

    count = 0
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w") as f:
        for row in rows:
            record = {
                "ts": row["ts"],
                "step": row["step"],
                "source": row["source"],
                "source_id": row["source_id"],
                "rating": row["rating"],
                "duration_ms": row["duration_ms"],
                "status": row["status"],
                "output_path": row["output_path"],
                "skill_ids": json.loads(row["skill_ids_json"]) if row["skill_ids_json"] else [],
                "detail": json.loads(row["detail_json"]) if row["detail_json"] else {},
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Export pipeline_events to JSONL")
    parser.add_argument("--db", type=Path, default=PipelineConfig.from_env().db_path)
    parser.add_argument("--hours", type=int, default=24, help="Export events from last N hours")
    parser.add_argument("--output", type=Path, default=DEFAULT_EXPORT_DIR / "pipeline_events.jsonl")
    args = parser.parse_args()

    if DEFAULT_DATA_DIR in args.output.resolve().parents:
        ensure_private_data_dir()
    repo = Repository(args.db)
    count = export_jsonl(repo, args.hours, args.output)
    print(f"Exported {count} events to {args.output} (last {args.hours}h)")
    repo.close()


if __name__ == "__main__":
    main()
