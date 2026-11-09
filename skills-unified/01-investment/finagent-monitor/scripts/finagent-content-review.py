#!/usr/bin/env python3
"""Review existing FinAgent content; --apply persists summaries, never writes INVESTRAG."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "v3"))
from finagent_monitor_v3.analysis.content_review import review_content
from finagent_monitor_v3.config import PipelineConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--since-hours", type=int, default=24)
    parser.add_argument("--apply", action="store_true", help="persist content cache in fact-store only")
    args = parser.parse_args(argv)
    db = (args.db_path or PipelineConfig.from_env().db_path).resolve()
    if not db.is_file():
        parser.error("database does not exist")
    if not 1 <= args.limit <= 200 or not 1 <= args.since_hours <= 8760:
        parser.error("limit must be 1..200 and since-hours 1..8760")
    with closing(sqlite3.connect(db.as_uri() + ("?mode=rw" if args.apply else "?mode=ro"), uri=True)) as conn, conn:
        if not args.apply:
            conn.execute("PRAGMA query_only=ON")
        result = review_content(conn, limit=args.limit, since_hours=args.since_hours, apply=args.apply)
    print(json.dumps({"applied": args.apply, **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
