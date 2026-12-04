"""SQLite schema migrations for INVESTRAG harness."""

from __future__ import annotations

import os
import sqlite3


def ensure_schema(db_path: str) -> None:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL,
                source_uri TEXT NOT NULL,
                rating TEXT,
                status TEXT NOT NULL,
                current_step TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                duration_ms INTEGER,
                retry_count INTEGER NOT NULL DEFAULT 0,
                error_category TEXT,
                error_message TEXT,
                resolution_mode TEXT,
                needs_review_reason TEXT,
                kb_root TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS run_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                step_name TEXT NOT NULL,
                attempt INTEGER NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                duration_ms INTEGER,
                input_ref TEXT,
                output_ref TEXT,
                error_category TEXT,
                error_message TEXT,
                resolution_mode TEXT,
                retryable INTEGER NOT NULL DEFAULT 0,
                UNIQUE(run_id, step_name, attempt)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                message TEXT NOT NULL,
                payload TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS step_skill_invocations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                invocation_id TEXT UNIQUE NOT NULL,
                run_id TEXT NOT NULL,
                step_name TEXT NOT NULL,
                step_attempt INTEGER NOT NULL,
                skill_name TEXT NOT NULL,
                skill_version TEXT,
                call_role TEXT,
                status TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                duration_ms INTEGER,
                input_summary TEXT,
                output_summary TEXT,
                output_artifact_path TEXT,
                error_type TEXT,
                error_message TEXT,
                retryable INTEGER NOT NULL DEFAULT 0,
                quality_flag TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS review_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                step_name TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                notes TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS artifacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                artifact_type TEXT NOT NULL,
                path TEXT NOT NULL,
                exists_flag INTEGER NOT NULL DEFAULT 0,
                checksum TEXT,
                schema_valid INTEGER,
                linked_to TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        # Legacy databases created before kb_root persistence lack the column;
        # ALTER keeps their runs readable (kb_root stays NULL = "no record").
        existing = {row[1] for row in conn.execute("PRAGMA table_info(runs)")}
        if "kb_root" not in existing:
            conn.execute("ALTER TABLE runs ADD COLUMN kb_root TEXT")
        conn.commit()
    finally:
        conn.close()
