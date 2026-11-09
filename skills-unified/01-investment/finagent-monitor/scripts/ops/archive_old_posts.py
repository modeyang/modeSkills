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

Dead-letter rows are archived for traceability and retained with a NULL raw_event_id
when their linked fact expires. Content-remediation rows are fact metadata and are
archived and deleted with their source post.

Examples:
    python3 scripts/ops/archive_old_posts.py                # dry run, 60 days
    python3 scripts/ops/archive_old_posts.py --days 60 --apply
    python3 scripts/ops/archive_old_posts.py --db /tmp/copy.db --apply
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

V3_DIR = Path(__file__).resolve().parents[1] / "v3"
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.config import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    DEFAULT_ARCHIVE_DIR,
    DEFAULT_DATA_DIR,
    DEFAULT_DB_PATH,
    ensure_private_data_dir,
)

OLD_IDS = "SELECT id FROM raw_events WHERE created_at < :cutoff"

# table -> WHERE clause; export and delete share the same predicate.
TABLES: dict[str, str] = {
    "analysis_packets": (
        f"raw_event_id IN ({OLD_IDS}) OR (raw_event_id IS NULL AND created_at < :cutoff)"
    ),
    "content_assessments": f"raw_event_id IN ({OLD_IDS})",
    "content_completeness": f"raw_event_id IN ({OLD_IDS})",
    "content_enrichments": f"raw_event_id IN ({OLD_IDS})",
    "content_remediation_cases": f"raw_event_id IN ({OLD_IDS})",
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

# Preserve retry state while retaining the old raw_event reference in the archive.
ARCHIVE_ONLY = {"dead_letter_queue": f"raw_event_id IN ({OLD_IDS})"}

# Keyed by event_key, so orphan events need explicit cleanup instead of a cascade.
# report_event_state is control state: keep it even when its event is pruned.
POST_DELETE = {
    "events": "event_key NOT IN (SELECT event_key FROM event_members)",
}

ALLOWED = frozenset(TABLES) | frozenset(ARCHIVE_ONLY) | frozenset(POST_DELETE)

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


def estimate_table_bytes(
    conn: sqlite3.Connection, table: str, where: str, params: dict
) -> int:
    columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]
    if not columns:
        return 0
    quoted_columns = ['"' + column.replace('"', '""') + '"' for column in columns]
    payload_size = " + ".join(
        f"coalesce(length(cast({column} as blob)), 0)" for column in quoted_columns
    )
    return int(
        run(conn, f"SELECT coalesce(sum({payload_size}), 0)", table, where, params).fetchone()[0]
    )


def ensure_dead_letter_queue_retains_state(conn: sqlite3.Connection) -> None:
    expected_columns = {
        "id", "raw_event_id", "source", "source_post_id", "step", "error_text",
        "error_type", "payload_json", "retry_count", "max_retries", "status",
        "created_at", "updated_at",
    }
    columns = {row[1] for row in conn.execute("PRAGMA table_info(dead_letter_queue)")}
    if columns != expected_columns:
        raise RuntimeError(
            "dead_letter_queue schema changed; update the retention migration before applying"
        )
    foreign_keys = conn.execute("PRAGMA foreign_key_list(dead_letter_queue)").fetchall()
    raw_event_fk = next((row for row in foreign_keys if row[2] == "raw_events" and row[3] == "raw_event_id"), None)
    if raw_event_fk is not None and str(raw_event_fk[6]).upper() == "SET NULL":
        return

    conn.execute(
        """
CREATE TABLE dead_letter_queue_new (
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
)
"""
    )
    conn.execute(
        """
INSERT INTO dead_letter_queue_new
(id, raw_event_id, source, source_post_id, step, error_text, error_type, payload_json,
 retry_count, max_retries, status, created_at, updated_at)
SELECT id, raw_event_id, source, source_post_id, step, error_text, error_type, payload_json,
       retry_count, max_retries, status, created_at, updated_at
FROM dead_letter_queue
"""
    )
    conn.execute("DROP TABLE dead_letter_queue")
    conn.execute("ALTER TABLE dead_letter_queue_new RENAME TO dead_letter_queue")
    conn.execute("CREATE INDEX idx_dlq_status ON dead_letter_queue(status, created_at DESC)")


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
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(os.getenv("FINAGENT_DB_PATH", str(DEFAULT_DB_PATH))).expanduser(),
    )
    parser.add_argument("--days", type=int, default=60, help="retention window in days (default 60)")
    parser.add_argument("--out", type=Path, default=DEFAULT_ARCHIVE_DIR)
    parser.add_argument("--apply", action="store_true", help="mutate; default is dry-run")
    parser.add_argument("--no-vacuum", action="store_true")
    args = parser.parse_args(argv)
    if args.days <= 0:
        parser.error("--days must be positive")
    if not args.db.is_file():
        sys.exit(f"[FAIL] db not found: {args.db}")

    cutoff_dt = datetime.now(UTC) - timedelta(days=args.days)
    CUTOFF = cutoff_dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    params = {"cutoff": CUTOFF}
    db_uri = args.db.resolve().as_uri() + ("" if args.apply else "?mode=ro")
    conn = sqlite3.connect(db_uri, uri=True, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if not args.apply:
            conn.execute("PRAGMA query_only = ON")

        size_before = args.db.stat().st_size
        pages_before = conn.execute("PRAGMA page_count").fetchone()[0]
        free_pages_before = conn.execute("PRAGMA freelist_count").fetchone()[0]
        all_tables = {**TABLES, **ARCHIVE_ONLY}
        counts = {
            table: run(conn, "SELECT count(*)", table, where, params).fetchone()[0]
            for table, where in all_tables.items()
        }
        estimated_bytes = sum(
            estimate_table_bytes(conn, table, where, params)
            for table, where in all_tables.items()
        )
        print(f"[INFO] db={args.db} size={size_before / 1048576:.0f}MB cutoff={CUTOFF}")
        for table, count in counts.items():
            note = " (retained as retry state)" if table in ARCHIVE_ONLY else ""
            print(f"[INFO]   {table}: {count}{note}")
        print(f"[INFO] estimated row payload bytes to archive: {estimated_bytes}")
        if not counts["raw_events"]:
            print("[OK] nothing older than cutoff")
            return 0

        if not args.apply:
            print("[DRY-RUN] no archive written, no rows deleted (use --apply)")
            return 0

        out_dir = args.out.expanduser()
        if DEFAULT_DATA_DIR in out_dir.resolve().parents:
            ensure_private_data_dir()
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if DEFAULT_DATA_DIR in out_dir.resolve().parents:
            out_dir.chmod(0o700)
        archive = out_dir / (
            f"finagent-archive-before-{cutoff_dt.strftime('%Y%m%d-%H%M%S-%f')}.tar.gz"
        )

        tmp_dir = Path(tempfile.mkdtemp(prefix="finagent-archive-"))
        try:
            exported = {
                table: dump_table(conn, table, where, tmp_dir)
                for table, where in all_tables.items()
            }
            if exported != counts:
                raise RuntimeError(f"database changed during archive export: expected {counts}, exported {exported}")
            (tmp_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "created_at": datetime.now(UTC).isoformat(),
                        "source_db": str(args.db),
                        "size_before_bytes": size_before,
                        "page_count_before": pages_before,
                        "freelist_count_before": free_pages_before,
                        "retention_days": args.days,
                        "cutoff": CUTOFF,
                        "archived_row_counts": exported,
                        "deleted_row_counts": {table: exported[table] for table in TABLES},
                        "retry_rows_retained": exported.get("dead_letter_queue", 0),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            with tarfile.open(archive, "x:gz") as tar:
                for path in sorted(tmp_dir.iterdir()):
                    tar.add(path, arcname=path.name)
            archive.chmod(0o600)
            verify_archive(archive, exported)
            print(f"[INFO] archive verified: {archive} ({archive.stat().st_size / 1048576:.1f}MB)")

            conn.execute("BEGIN")
            try:
                ensure_dead_letter_queue_retains_state(conn)
                for table in DELETE_ORDER:
                    deleted = run(conn, "DELETE", table, TABLES[table], params).rowcount
                    if deleted != exported[table]:
                        raise RuntimeError(f"{table}: deleted {deleted}, archived {exported[table]}")
                    print(f"[INFO]   deleted {table}: {deleted}")
                for table, where in POST_DELETE.items():
                    pruned = run(conn, "DELETE", table, where, params).rowcount
                    print(f"[INFO]   pruned {table}: {pruned}")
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
            except Exception as exc:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                print(f"[FAIL] delete transaction rolled back: {exc}", file=sys.stderr)
                return 1
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

        if not args.no_vacuum:
            conn.execute("VACUUM")
            print("[INFO] vacuum complete")

        size_after = args.db.stat().st_size
        pages_after = conn.execute("PRAGMA page_count").fetchone()[0]
        free_pages_after = conn.execute("PRAGMA freelist_count").fetchone()[0]
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
        remaining = {
            table: run(conn, "SELECT count(*)", table, "1=1").fetchone()[0]
            for table in TABLES
        }
        for table, count in remaining.items():
            print(f"[INFO]   remaining {table}: {count}")
        print(f"[INFO] pages={pages_before}->{pages_after} freelist={free_pages_before}->{free_pages_after}")
        print(f"[INFO] integrity_check={integrity}")
        print(f"[INFO] foreign_key_check={'ok' if not foreign_key_errors else 'failed'}")
        if integrity != "ok" or foreign_key_errors:
            print("[FAIL] database integrity validation failed", file=sys.stderr)
            return 1
        print(
            f"[OK] {size_before / 1048576:.0f}MB -> {size_after / 1048576:.0f}MB "
            f"(freed {(size_before - size_after) / 1048576:.0f}MB)"
        )
        return 0
    except (OSError, sqlite3.Error, tarfile.TarError, ValueError, RuntimeError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
