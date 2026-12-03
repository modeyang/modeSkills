"""Persistence API for harness runtime metadata."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, Iterable, List, Optional

from .models import utc_now_iso
from .storage.migrations import ensure_schema


class HarnessLedger:
    def __init__(self, db_path: str):
        self.db_path = db_path
        ensure_schema(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_run(self, run_id: str, source_type: str, source_uri: str, rating: str,
                   kb_root: str | None = None) -> None:
        now = utc_now_iso()
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_id, source_type, source_uri, rating, status, started_at, kb_root)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, source_type, source_uri, rating, "queued", now, kb_root),
            )

    def update_run(
        self,
        run_id: str,
        status: str,
        current_step: Optional[str] = None,
        error_category: Optional[str] = None,
        error_message: Optional[str] = None,
        resolution_mode: Optional[str] = None,
        needs_review_reason: Optional[str] = None,
        increment_retry: bool = False,
    ) -> None:
        with self._connection() as conn:
            run = self.get_run(run_id)
            if not run:
                raise KeyError(f"run not found: {run_id}")

            started_at = run["started_at"]
            finished_at = utc_now_iso() if status in ("succeeded", "failed", "partial_failed", "needs_review") else None
            duration_ms = None
            if finished_at:
                duration_ms = _duration_ms(started_at, finished_at)

            retry_expr = "retry_count + 1" if increment_retry else "retry_count"
            conn.execute(
                f"""
                UPDATE runs
                SET status = ?,
                    current_step = COALESCE(?, current_step),
                    finished_at = COALESCE(?, finished_at),
                    duration_ms = COALESCE(?, duration_ms),
                    error_category = COALESCE(?, error_category),
                    error_message = COALESCE(?, error_message),
                    resolution_mode = COALESCE(?, resolution_mode),
                    needs_review_reason = COALESCE(?, needs_review_reason),
                    retry_count = {retry_expr}
                WHERE run_id = ?
                """,
                (
                    status,
                    current_step,
                    finished_at,
                    duration_ms,
                    error_category,
                    error_message,
                    resolution_mode,
                    needs_review_reason,
                    run_id,
                ),
            )

    def set_run_kb_root(self, run_id: str, kb_root: str) -> None:
        """Persist a retry-time kb_root for legacy runs that predate the column."""
        with self._connection() as conn:
            conn.execute("UPDATE runs SET kb_root = ? WHERE run_id = ?", (kb_root, run_id))

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        with self._connection() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            return dict(row) if row else None

    def list_runs(self) -> List[Dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY started_at DESC").fetchall()
            return [dict(row) for row in rows]

    def create_step(self, run_id: str, step_name: str, attempt: int, status: str = "pending") -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO run_steps (run_id, step_name, attempt, status)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, step_name, attempt, status),
            )

    def get_step_attempt(self, run_id: str, step_name: str) -> int:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(attempt), 0) AS max_attempt FROM run_steps WHERE run_id = ? AND step_name = ?",
                (run_id, step_name),
            ).fetchone()
            return int(row["max_attempt"])

    def update_step(
        self,
        run_id: str,
        step_name: str,
        attempt: int,
        status: str,
        input_ref: Optional[str] = None,
        output_ref: Optional[str] = None,
        error_category: Optional[str] = None,
        error_message: Optional[str] = None,
        resolution_mode: Optional[str] = None,
        retryable: Optional[bool] = None,
    ) -> None:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT started_at, status FROM run_steps WHERE run_id = ? AND step_name = ? AND attempt = ?",
                (run_id, step_name, attempt),
            ).fetchone()
            if not row:
                raise KeyError(f"step not found: {run_id}/{step_name}/attempt={attempt}")

            started_at = row["started_at"]
            now = utc_now_iso()
            new_started_at = now if status == "running" and not started_at else started_at
            finished_at = now if status in ("success", "failed", "skipped", "blocked") else None
            duration_ms = _duration_ms(new_started_at, finished_at) if new_started_at and finished_at else None

            conn.execute(
                """
                UPDATE run_steps
                SET status = ?,
                    started_at = COALESCE(?, started_at),
                    finished_at = COALESCE(?, finished_at),
                    duration_ms = COALESCE(?, duration_ms),
                    input_ref = COALESCE(?, input_ref),
                    output_ref = COALESCE(?, output_ref),
                    error_category = COALESCE(?, error_category),
                    error_message = COALESCE(?, error_message),
                    resolution_mode = COALESCE(?, resolution_mode),
                    retryable = COALESCE(?, retryable)
                WHERE run_id = ? AND step_name = ? AND attempt = ?
                """,
                (
                    status,
                    new_started_at,
                    finished_at,
                    duration_ms,
                    input_ref,
                    output_ref,
                    error_category,
                    error_message,
                    resolution_mode,
                    int(retryable) if retryable is not None else None,
                    run_id,
                    step_name,
                    attempt,
                ),
            )

    def list_steps(self, run_id: str, latest_only: bool = True) -> List[Dict[str, Any]]:
        query = """
            SELECT s.* FROM run_steps s
            JOIN (
                SELECT step_name, MAX(attempt) AS max_attempt
                FROM run_steps
                WHERE run_id = ?
                GROUP BY step_name
            ) t ON s.step_name = t.step_name AND s.attempt = t.max_attempt
            WHERE s.run_id = ?
            ORDER BY s.id ASC
        """ if latest_only else "SELECT * FROM run_steps WHERE run_id = ? ORDER BY id ASC"
        params = (run_id, run_id) if latest_only else (run_id,)
        with self._connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(row) for row in rows]

    def add_event(self, run_id: str, event_type: str, message: str, payload: Optional[Dict[str, Any]] = None) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO events (run_id, timestamp, event_type, message, payload)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, utc_now_iso(), event_type, message, json.dumps(payload or {}, ensure_ascii=True)),
            )

    def list_events(self, run_id: str) -> List[Dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute("SELECT * FROM events WHERE run_id = ? ORDER BY id ASC", (run_id,)).fetchall()
            return [dict(row) for row in rows]

    def record_skill_invocation(
        self,
        invocation_id: str,
        run_id: str,
        step_name: str,
        step_attempt: int,
        skill_name: str,
        status: str,
        skill_version: str = "v1",
        call_role: str = "primary",
        started_at: Optional[str] = None,
        finished_at: Optional[str] = None,
        duration_ms: Optional[int] = None,
        input_summary: Optional[str] = None,
        output_summary: Optional[str] = None,
        output_artifact_path: Optional[str] = None,
        error_type: Optional[str] = None,
        error_message: Optional[str] = None,
        retryable: bool = False,
        quality_flag: Optional[str] = None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO step_skill_invocations (
                    invocation_id, run_id, step_name, step_attempt, skill_name,
                    skill_version, call_role, status, started_at, finished_at,
                    duration_ms, input_summary, output_summary, output_artifact_path,
                    error_type, error_message, retryable, quality_flag
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    invocation_id,
                    run_id,
                    step_name,
                    step_attempt,
                    skill_name,
                    skill_version,
                    call_role,
                    status,
                    started_at,
                    finished_at,
                    duration_ms,
                    input_summary,
                    output_summary,
                    output_artifact_path,
                    error_type,
                    error_message,
                    int(retryable),
                    quality_flag,
                ),
            )

    def list_skill_invocations(self, run_id: str) -> List[Dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM step_skill_invocations WHERE run_id = ? ORDER BY id ASC", (run_id,)
            ).fetchall()
            return [dict(row) for row in rows]

    def enqueue_review(self, run_id: str, step_name: str, reason: str) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO review_queue (run_id, step_name, reason, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, step_name, reason, utc_now_iso()),
            )

    def list_reviews(self, status: str = "open") -> List[Dict[str, Any]]:
        with self._connection() as conn:
            rows = conn.execute(
                "SELECT * FROM review_queue WHERE status = ? ORDER BY created_at ASC", (status,)
            ).fetchall()
            return [dict(row) for row in rows]

    def record_artifact(
        self,
        run_id: str,
        artifact_type: str,
        path: str,
        exists_flag: bool = False,
        checksum: Optional[str] = None,
        schema_valid: Optional[bool] = None,
        linked_to: Optional[str] = None,
    ) -> None:
        with self._connection() as conn:
            conn.execute(
                """
                INSERT INTO artifacts (run_id, artifact_type, path, exists_flag, checksum, schema_valid, linked_to, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    artifact_type,
                    path,
                    int(exists_flag),
                    checksum,
                    int(schema_valid) if schema_valid is not None else None,
                    linked_to,
                    utc_now_iso(),
                ),
            )

    def list_artifacts(self, run_id: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM artifacts ORDER BY id ASC"
        params: Iterable[Any] = ()
        if run_id:
            query = "SELECT * FROM artifacts WHERE run_id = ? ORDER BY id ASC"
            params = (run_id,)
        with self._connection() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()
            return [dict(row) for row in rows]


def _duration_ms(started_at: Optional[str], finished_at: Optional[str]) -> Optional[int]:
    if not started_at or not finished_at:
        return None
    # ISO timestamps sort and parse safely for this usage.
    import datetime as _dt

    start = _dt.datetime.fromisoformat(started_at)
    finish = _dt.datetime.fromisoformat(finished_at)
    return int((finish - start).total_seconds() * 1000)
