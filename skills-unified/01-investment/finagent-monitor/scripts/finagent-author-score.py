#!/usr/bin/env python3
"""Persist author professionalism so ranking can use it in SQL.

Professionalism was previously computed on the fly and only for FinAgent List
authors (~90 of 3287). This backfill scores every observed author and writes
`author_professionalism`, letting the feed boost high-quality authors without
recomputing per request.

Usage:
    python3 scripts/finagent-author-score.py
    python3 scripts/finagent-author-score.py --scope list --dry-run
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "v3"))

from dashboard.blogger_profiles import fetch_blogger_profiles  # noqa: E402
from finagent_monitor_v3.config import PipelineConfig  # noqa: E402
from finagent_monitor_v3.storage.repository import Repository  # noqa: E402

PAGE_SIZE = 300


def collect(db_path: Path, scope: str, max_pages: int = 200) -> list[dict]:
    profiles: list[dict] = []
    for page in range(max_pages):
        chunk = fetch_blogger_profiles(
            db_path,
            limit=PAGE_SIZE,
            offset=page * PAGE_SIZE,
            scope=scope,
        )
        if not chunk:
            break
        profiles.extend(chunk)
    return profiles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FinAgent author professionalism backfill")
    parser.add_argument("--db-path", type=Path, default=None)
    parser.add_argument("--scope", choices=["all", "list"], default="all")
    parser.add_argument("--dry-run", action="store_true", help="score without writing")
    args = parser.parse_args(argv)

    pipeline = PipelineConfig.from_env()
    db_path = args.db_path or pipeline.db_path
    if not Path(db_path).exists():
        print(f"database not found: {db_path}", file=sys.stderr)
        return 2

    profiles = collect(db_path, args.scope)
    if not profiles:
        print("no profiles computed", file=sys.stderr)
        return 1

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for profile in profiles:
        prof = profile["professionalism"]
        username = str(profile.get("username") or "").strip().lstrip("@")
        if not username:
            continue
        rows.append(
            (
                username,
                float(prof["score"]),
                float(prof.get("raw_score") or 0),
                str(prof.get("grade") or ""),
                int(profile.get("post_count") or 0),
                float(profile.get("essay_rate") or 0),
                str(profile["sample_confidence"]["level"]),
                args.scope,
                now,
            )
        )

    if args.dry_run:
        over = [r for r in rows if r[1] > 60]
        print(f"db={db_path} scope={args.scope} dry_run=True")
        print(f"authors={len(rows)} professionalism>60={len(over)}")
        for row in sorted(rows, key=lambda r: -r[1])[:10]:
            print(f"  {row[0][:24]:26} {row[1]:5.1f} grade={row[3]} posts={row[4]}")
        return 0

    repository = Repository(db_path)
    repository.init_schema()
    try:
        repository.conn.executemany(
            """
            INSERT INTO author_professionalism(
                author_username, score, raw_score, grade, post_count,
                essay_rate, sample_level, scope, computed_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(author_username) DO UPDATE SET
                score = excluded.score,
                raw_score = excluded.raw_score,
                grade = excluded.grade,
                post_count = excluded.post_count,
                essay_rate = excluded.essay_rate,
                sample_level = excluded.sample_level,
                scope = excluded.scope,
                computed_at = excluded.computed_at
            """,
            rows,
        )
        repository.conn.commit()
    finally:
        repository.conn.close()

    over = sum(1 for row in rows if row[1] > 60)
    print(f"db={db_path} scope={args.scope}")
    print(f"written={len(rows)} professionalism>60={over} at={now}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
