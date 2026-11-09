#!/usr/bin/env python3
"""Archive and purge fact-store rows older than N days.

Exports every affected table to JSONL, packs them into a single .tar.gz,
re-reads the archive to verify line counts, then deletes the archived rows
and VACUUMs the database. Dry-run unless --apply.

"Old" means raw_events.created_at < cutoff. Child rows are matched by
raw_event_id; analysis_packets additionally by created_at when it has no
raw_event_id.

Note: deleting raw_events drops the UNIQUE(source, source_post_id) dedupe
markers for that window, so a later re-scan of the same window would
re-insert those posts. Collection windows are recent, so the overlap is
empty in practice.

Examples:
    python3 scripts/ops/archive_old_posts.py                # dry run, 90 days
    python3 scripts/ops/archive_old_posts.py --days 120 --apply
    python3 scripts/ops/archive_old_posts.py --db /tmp/copy.db --apply
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = REPO_ROOT / "scripts" / "v3" / "data" / "finagent_monitor_v3.db"
ARCHIVE_DIR = REPO_ROOT / "scripts" / "v3" / "data" / "archives"

OLD_IDS = "SELECT id FROM raw_events WHERE created_at < :cutoff"

# table -> WHERE clause; export and delete share the same predicate.
TABLES: dict[str, str] = {
    "analysis_packets": (
        f"raw_event_id IN ({OLD_IDS}) OR (raw_event_id IS NULL AND created_at < :cutoff)"
    ),
    "content_assessments": f"raw_event_id IN ({OLD_IDS})",
    "content_completeness": f"raw_event_id IN ({OLD_IDS})",
    "content_enrichments": f"raw_event_id IN ({OLD_IDS})",
    "entity_extraction_state": f"raw_event_id IN ({OLD_IDS})",
    "event_members": f"raw_event_id IN ({OLD_IDS})",
    "fact_signals": f"raw_event_id IN ({OLD_IDS})",
    "normalized_posts": f"raw_event_id IN ({OLD_IDS})",
    "raw_events": "created_at < :cutoff",
    "raw_feedback": f"raw_event_id IN ({OLD_IDS})",
    "signal_entities": f"raw_event_id IN ({OLD_IDS})",
}

# raw_events goes last; its cascade clears the declared FK children.
DELETE_ORDER = [t for t in TABLES if t != "raw_events"] + ["raw_events"]

# Keyed by event_key, so they need explicit orphan cleanup instead of a cascade.
POST_DELETE = {
    "events": "event_key NOT IN (SELECT event_key FROM event_members)",
    "report_event_state": "event_key NOT IN (SELECT event_key FROM events)",
}

ALLOWED = frozenset(TABLES) | frozenset(POST_DELETE)

CUTOFF = ""


def run(
    conn: sqlite3.Connection, verb: str, table: str, where: str, params: dict | None = None
) -> sqlite3.Cursor:
    """Single SQL sink. Identifiers come only from the ALLOWED allowlist."""
    if table not in ALLOWED:
        raise ValueError(f"table not allowlisted: {table}")
    # pi-lens-ignore: python-sql-injection
    return conn.execute(f"{verb} FROM {table} WHERE {where}", params or {})


def dump_table(conn: sqlite3.Connection, table: str, where: str, out_dir: Path) -> int:
    count = 0
    with (out_dir / f"{table}.jsonl").open("w", encoding="utf-8") as fh:
        rows = run(conn, "SELECT *", table, where, {"cutoff": CUTOFF})
        cols = [d[0] for d in rows.description]
        for row in rows:
            fh.write(json.dumps(dict(zip(cols, row, strict=True)), ensure_ascii=False) + "\n")
            count += 1
    return count


def verify_archive(archive: Path, expected: dict[str, int]) -> None:
    with tarfile.open(archive, "r:gz") as tar:
        for table, want in expected.items():
            member = tar.extractfile(f"{table}.jsonl")
            if member is None:
                sys.exit(f"[FAIL] missing {table}.jsonl in {archive}")
            got = sum(1 for _ in member)
            if got != want:
                sys.exit(f"[FAIL] {table}: archive has {got} lines, expected {want}")


def main(argv: list[str] | None = None) -> int:
    global CUTOFF
    parser = argparse.ArgumentParser(description="Archive and purge old FinAgent rows")
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--days", type=int, default=90, help="retention window (default 90)")
    parser.add_argument("--out", type=Path, default=ARCHIVE_DIR)
    parser.add_argument("--apply", action="store_true", help="mutate; default is dry-run")
    parser.add_argument("--no-vacuum", action="store_true")
    args = parser.parse_args(argv)

    if not args.db.is_file():
        sys.exit(f"[FAIL] db not found: {args.db}")

    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=args.days)
    CUTOFF = cutoff_dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    params = {"cutoff": CUTOFF}

    conn = sqlite3.connect(args.db, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    size_before = args.db.stat().st_size
    counts = {
        t: run(conn, "SELECT count(*)", t, w, params).fetchone()[0] for t, w in TABLES.items()
    }
    print(f"[INFO] db={args.db} size={size_before / 1048576:.0f}MB cutoff={CUTOFF}")
    for table, n in counts.items():
        print(f"[INFO]   {table}: {n}")

    if not counts["raw_events"]:
        print("[OK] nothing older than cutoff")
        conn.close()
        return 0

    if not args.apply:
        print("[DRY-RUN] no archive written, no rows deleted (use --apply)")
        conn.close()
        return 0

    archive = args.out / (
        f"finagent-archive-before-{cutoff_dt.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    )
    args.out.mkdir(parents=True, exist_ok=True)

    tmp_dir = Path(tempfile.mkdtemp(prefix="finagent-archive-"))
    try:
        exported = {t: dump_table(conn, t, w, tmp_dir) for t, w in TABLES.items()}
        (tmp_dir / "manifest.json").write_text(
            json.dumps(
                {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "source_db": str(args.db),
                    "size_before_bytes": size_before,
                    "retention_days": args.days,
                    "cutoff": CUTOFF,
                    "row_counts": exported,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        with tarfile.open(archive, "w:gz") as tar:
            for path in sorted(tmp_dir.iterdir()):
                tar.add(path, arcname=path.name)
        verify_archive(archive, exported)
        print(f"[INFO] archive verified: {archive} ({archive.stat().st_size / 1048576:.1f}MB)")

        conn.execute("BEGIN")
        for table in DELETE_ORDER:
            n = run(conn, "DELETE", table, TABLES[table], params).rowcount
            if n != exported[table]:
                conn.execute("ROLLBACK")
                sys.exit(f"[FAIL] {table}: deleted {n}, archived {exported[table]}")
            print(f"[INFO]   deleted {table}: {n}")
        for table, where in POST_DELETE.items():
            print(f"[INFO]   pruned {table}: {run(conn, 'DELETE', table, where, params).rowcount}")
        # Keep events joinable after their representative post is purged.
        repaired = conn.execute(
            """
UPDATE events SET representative_raw_event_id = (
    SELECT m.raw_event_id FROM event_members m
    JOIN raw_events r ON r.id = m.raw_event_id
    WHERE m.event_key = events.event_key
    ORDER BY r.created_at, r.id LIMIT 1)
WHERE representative_raw_event_id IS NOT NULL
  AND NOT EXISTS (
    SELECT 1 FROM raw_events r WHERE r.id = events.representative_raw_event_id)
"""
        ).rowcount
        print(f"[INFO]   repaired events: {repaired}")
        conn.execute("COMMIT")
        print("[INFO] delete committed")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if not args.no_vacuum:
        conn.execute("VACUUM")
        print("[INFO] vacuum complete")

    size_after = args.db.stat().st_size
    conn.close()
    print(
        f"[OK] {size_before / 1048576:.0f}MB -> {size_after / 1048576:.0f}MB "
        f"(freed {(size_before - size_after) / 1048576:.0f}MB)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
