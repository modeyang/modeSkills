from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from ..models import ContentCompleteness, FactSignal, IngestionStats, NormalizedPost, SourcePost
from ..utils.time import cutoff_iso, utc_now_iso
from .schema import SCHEMA_SQL


class Repository:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")

    def close(self) -> None:
        self.conn.close()

    def init_schema(self) -> None:
        self.conn.executescript(SCHEMA_SQL)
        self._ensure_column("content_enrichments", "content_resolution_json", "TEXT")
        self.conn.commit()

    def _ensure_column(self, table: str, column: str, column_type: str) -> None:
        columns = {str(row["name"]) for row in self.conn.execute(f"PRAGMA table_info({table})")}
        if column not in columns:
            self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")

    def get_cursor(self, source: str) -> str | None:
        row = self.conn.execute(
            "SELECT cursor_value FROM source_cursors WHERE source = ?",
            (source,),
        ).fetchone()
        return str(row["cursor_value"]) if row and row["cursor_value"] else None

    def upsert_cursor(self, source: str, cursor_value: str | None) -> None:
        self.conn.execute(
            """
            INSERT INTO source_cursors(source, cursor_value, updated_at)
            VALUES(?, ?, ?)
            ON CONFLICT(source) DO UPDATE SET
                cursor_value = excluded.cursor_value,
                updated_at = excluded.updated_at
            """,
            (source, cursor_value, utc_now_iso()),
        )
        self.conn.commit()

    def start_author_timeline_sync(self, author_username: str, recovery_hours: int) -> None:
        username = author_username.strip().lstrip("@").lower()
        if not username:
            return
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO author_timeline_sync_state(
                author_username, recovery_hours, last_attempt_at
            ) VALUES (?, ?, ?)
            ON CONFLICT(author_username) DO UPDATE SET
                recovery_hours = excluded.recovery_hours,
                last_attempt_at = excluded.last_attempt_at
            """,
            (username, max(int(recovery_hours), 0), now),
        )
        self.conn.commit()

    def finish_author_timeline_sync(
        self,
        author_username: str,
        *,
        recovery_hours: int,
        fetched_count: int,
        latest_post_id: str | None,
        error_text: str | None = None,
    ) -> None:
        username = author_username.strip().lstrip("@").lower()
        if not username:
            return
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO author_timeline_sync_state(
                author_username, recovery_hours, last_attempt_at, last_success_at,
                last_fetched_count, last_latest_post_id, last_error
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(author_username) DO UPDATE SET
                recovery_hours = excluded.recovery_hours,
                last_attempt_at = excluded.last_attempt_at,
                last_success_at = CASE
                    WHEN excluded.last_error IS NULL THEN excluded.last_success_at
                    ELSE author_timeline_sync_state.last_success_at
                END,
                last_fetched_count = excluded.last_fetched_count,
                last_latest_post_id = CASE
                    WHEN excluded.last_error IS NULL THEN excluded.last_latest_post_id
                    ELSE author_timeline_sync_state.last_latest_post_id
                END,
                last_error = excluded.last_error
            """,
            (
                username,
                max(int(recovery_hours), 0),
                now,
                None if error_text else now,
                max(int(fetched_count), 0),
                latest_post_id,
                error_text[:1000] if error_text else None,
            ),
        )
        self.conn.commit()

    def get_report_watermark(self, report_mode: str) -> tuple[str | None, int]:
        row = self.conn.execute(
            "SELECT watermark, watermark_signal_id FROM report_watermarks WHERE report_mode = ?",
            (report_mode,),
        ).fetchone()
        if not row:
            return None, 0
        return (
            str(row["watermark"]) if row["watermark"] else None,
            int(row["watermark_signal_id"] or 0),
        )

    def get_latest_fact_signal_id(self) -> int:
        row = self.conn.execute("SELECT MAX(id) AS max_id FROM fact_signals").fetchone()
        return int(row["max_id"] or 0) if row else 0

    def get_report_event_states(self, report_mode: str, event_keys: list[str]) -> dict[str, dict[str, Any]]:
        if not event_keys:
            return {}
        placeholders = ", ".join("?" for _ in event_keys)
        rows = self.conn.execute(
            f"""
            SELECT event_key, max_score, impact_sectors_json, impact_tickers_json, last_signal_id
            FROM report_event_state
            WHERE report_mode = ? AND event_key IN ({placeholders})
            """,
            (report_mode, *event_keys),
        ).fetchall()
        states: dict[str, dict[str, Any]] = {}
        for row in rows:
            try:
                sectors = json.loads(row["impact_sectors_json"] or "[]")
            except json.JSONDecodeError:
                sectors = []
            try:
                tickers = json.loads(row["impact_tickers_json"] or "[]")
            except json.JSONDecodeError:
                tickers = []
            states[str(row["event_key"])] = {
                "max_score": float(row["max_score"] or 0.0),
                "impact_sectors": sectors if isinstance(sectors, list) else [],
                "impact_tickers": tickers if isinstance(tickers, list) else [],
                "last_signal_id": row["last_signal_id"],
            }
        return states

    def record_report_delivery(
        self,
        report_mode: str,
        watermark: str,
        watermark_signal_id: int,
        event_items: list[dict[str, Any]],
    ) -> None:
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT INTO report_watermarks(report_mode, watermark, watermark_signal_id, updated_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(report_mode) DO UPDATE SET
                watermark = excluded.watermark,
                watermark_signal_id = excluded.watermark_signal_id,
                updated_at = excluded.updated_at
            """,
            (report_mode, watermark, watermark_signal_id, now),
        )
        for item in event_items:
            event_key = str(item.get("event_key") or "")
            if not event_key:
                continue
            self.conn.execute(
                """
                INSERT INTO report_event_state(
                    report_mode, event_key, max_score, impact_sectors_json,
                    impact_tickers_json, last_signal_id, last_reported_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(report_mode, event_key) DO UPDATE SET
                    max_score = MAX(report_event_state.max_score, excluded.max_score),
                    impact_sectors_json = excluded.impact_sectors_json,
                    impact_tickers_json = excluded.impact_tickers_json,
                    last_signal_id = excluded.last_signal_id,
                    last_reported_at = excluded.last_reported_at
                """,
                (
                    report_mode,
                    event_key,
                    float(item.get("objective_impact_score", item.get("score", 0.0)) or 0.0),
                    json.dumps(item.get("impact_sectors") or [], ensure_ascii=False),
                    json.dumps(item.get("impact_tickers") or [], ensure_ascii=False),
                    item.get("signal_id"),
                    now,
                ),
            )
        self.conn.commit()

    def start_run(self, source: str) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO ingestion_runs(source, started_at, status)
            VALUES(?, ?, ?)
            """,
            (source, utc_now_iso(), "running"),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, stats: IngestionStats) -> None:
        ended_at = stats.ended_at or utc_now_iso()
        self.conn.execute(
            """
            UPDATE ingestion_runs
            SET ended_at = ?, fetched_count = ?, inserted_raw_count = ?,
                normalized_count = ?, signal_count = ?, status = ?, error_text = ?
            WHERE id = ?
            """,
            (
                ended_at,
                stats.fetched_count,
                stats.inserted_raw_count,
                stats.normalized_count,
                stats.signal_count,
                stats.status,
                stats.error_text,
                run_id,
            ),
        )
        self.conn.commit()

    def has_source_post_id(self, source_post_id: str, *, x_family_only: bool = True) -> bool:
        """Cross-channel dedup helper for X posts (bird / x-*)."""
        if not source_post_id:
            return False
        if x_family_only:
            row = self.conn.execute(
                """
                SELECT 1 FROM raw_events
                WHERE source_post_id = ?
                  AND (
                    source = 'bird'
                    OR source LIKE 'bird:%'
                    OR source LIKE 'x-%'
                    OR source LIKE 'x-%:%'
                  )
                LIMIT 1
                """,
                (source_post_id,),
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT 1 FROM raw_events WHERE source_post_id = ? LIMIT 1",
                (source_post_id,),
            ).fetchone()
        return row is not None

    def insert_raw_event(self, post: SourcePost, source_cursor: str | None) -> int | None:
        cur = self.conn.execute(
            """
            INSERT OR IGNORE INTO raw_events(
                source, source_post_id, source_cursor, author_id, author_username,
                author_name, created_at, fetched_at, raw_json
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                post.source,
                post.source_post_id,
                source_cursor,
                post.author_id,
                post.author_username,
                post.author_name,
                post.created_at,
                post.fetched_at,
                json.dumps(post.raw_payload, ensure_ascii=False),
            ),
        )
        self.conn.commit()
        if cur.rowcount == 0:
            return None
        return int(cur.lastrowid)

    def insert_normalized_post(self, post: NormalizedPost) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO normalized_posts(
                raw_event_id, canonical_text, normalized_text_hash,
                links_json, image_urls_json, video_urls_json, media_meta_json,
                is_reply, is_repost, referenced_post_ids_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                post.raw_event_id,
                post.canonical_text,
                post.normalized_text_hash,
                json.dumps(post.links, ensure_ascii=False),
                json.dumps(post.image_urls, ensure_ascii=False),
                json.dumps(post.video_urls, ensure_ascii=False),
                json.dumps(post.media_meta, ensure_ascii=False),
                int(post.is_reply),
                int(post.is_repost),
                json.dumps(post.referenced_post_ids, ensure_ascii=False),
            ),
        )
        self.conn.commit()

    def add_event_membership(
        self,
        event_key: str,
        raw_event_id: int,
        title: str,
        created_at: str | None,
    ) -> None:
        now = utc_now_iso()
        first_seen = created_at or now
        self.conn.execute(
            """
            INSERT INTO events(event_key, title, first_seen_at, last_seen_at, post_count, representative_raw_event_id)
            VALUES(?, ?, ?, ?, 1, ?)
            ON CONFLICT(event_key) DO UPDATE SET
                title = COALESCE(excluded.title, events.title),
                last_seen_at = MAX(events.last_seen_at, excluded.last_seen_at),
                post_count = events.post_count + 1
            """,
            (event_key, title, first_seen, first_seen, raw_event_id),
        )
        self.conn.execute(
            """
            INSERT OR IGNORE INTO event_members(event_key, raw_event_id, created_at)
            VALUES(?, ?, ?)
            """,
            (event_key, raw_event_id, now),
        )
        self.conn.commit()

    def insert_fact_signal(self, signal: FactSignal) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO fact_signals(
                raw_event_id, event_key, signal_type, sentiment,
                score, confidence, categories_json, tags_json,
                evidence_json, generated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                signal.raw_event_id,
                signal.event_key,
                signal.signal_type,
                signal.sentiment,
                signal.score,
                signal.confidence,
                json.dumps(signal.categories, ensure_ascii=False),
                json.dumps(signal.tags, ensure_ascii=False),
                json.dumps(signal.evidence, ensure_ascii=False),
                signal.generated_at,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def upsert_content_enrichment(
        self,
        raw_event_id: int,
        link_meta: list[dict[str, Any]],
        image_ocr: list[dict[str, Any]],
        video_meta: list[dict[str, Any]],
        status: str,
        error_text: str | None,
        content_resolution: dict[str, Any] | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO content_enrichments(
                raw_event_id, link_meta_json, image_ocr_json, video_meta_json,
                content_resolution_json, status, error_text, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(raw_event_id) DO UPDATE SET
                link_meta_json = excluded.link_meta_json,
                image_ocr_json = excluded.image_ocr_json,
                video_meta_json = excluded.video_meta_json,
                content_resolution_json = excluded.content_resolution_json,
                status = excluded.status,
                error_text = excluded.error_text,
                updated_at = excluded.updated_at
            """,
            (
                raw_event_id,
                json.dumps(link_meta, ensure_ascii=False),
                json.dumps(image_ocr, ensure_ascii=False),
                json.dumps(video_meta, ensure_ascii=False),
                json.dumps(content_resolution or {}, ensure_ascii=False),
                status,
                error_text,
                utc_now_iso(),
            ),
        )
        self.conn.commit()

    def upsert_content_remediation_case(
        self,
        *,
        raw_event_id: int,
        component: str,
        item_url: str = "",
        status: str,
        reason: str,
        retryable: bool,
        evidence: dict[str, Any],
    ) -> None:
        now = utc_now_iso()
        resolved_at = now if status == "resolved" else None
        self.conn.execute(
            """
            INSERT INTO content_remediation_cases(
                raw_event_id, component, item_url, status, reason, retryable,
                evidence_json, attempts, last_attempt_at, resolved_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(raw_event_id, component, item_url) DO UPDATE SET
                status = excluded.status,
                reason = excluded.reason,
                retryable = excluded.retryable,
                evidence_json = excluded.evidence_json,
                attempts = content_remediation_cases.attempts + 1,
                last_attempt_at = excluded.last_attempt_at,
                resolved_at = excluded.resolved_at
            """,
            (
                raw_event_id,
                component,
                item_url,
                status,
                reason,
                int(retryable),
                json.dumps(evidence, ensure_ascii=False),
                now,
                resolved_at,
            ),
        )
        self.conn.commit()

    def content_audit_rows(
        self,
        *,
        author: str | None = None,
        since: str | None = None,
        reason: str | None = None,
        incomplete_only: bool = False,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if author:
            clauses.append("LOWER(COALESCE(r.author_username, '')) = LOWER(?)")
            params.append(author.lstrip("@"))
        if since:
            clauses.append("COALESCE(r.created_at, r.fetched_at) >= ?")
            params.append(since)
        if reason:
            clauses.append("COALESCE(cc.missing_reasons_json, '') LIKE ?")
            params.append(f'%"{reason}"%')
        if incomplete_only:
            clauses.append("(cc.raw_event_id IS NULL OR COALESCE(cc.missing_reasons_json, '[]') <> '[]')")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        sql = """
            SELECT r.id AS raw_event_id, r.source, r.source_post_id, r.author_id,
                   r.author_username, r.author_name, r.created_at, r.fetched_at, r.raw_json,
                   cc.missing_reasons_json, cc.completeness_score
            FROM raw_events r
            LEFT JOIN content_completeness cc ON cc.raw_event_id = r.id
        """ + where + " ORDER BY r.id ASC"
        if limit is not None and limit > 0:
            sql += " LIMIT ?"
            params.append(limit)
        return [dict(row) for row in self.conn.execute(sql, tuple(params)).fetchall()]

    def remediation_summary(self) -> dict[str, int]:
        try:
            rows = self.conn.execute(
                "SELECT status, COUNT(*) AS count FROM content_remediation_cases GROUP BY status"
            ).fetchall()
        except sqlite3.Error:
            return {}
        return {str(row["status"]): int(row["count"]) for row in rows}

    def upsert_content_completeness(self, completeness: ContentCompleteness) -> None:
        self.conn.execute(
            """
            INSERT INTO content_completeness(
                raw_event_id, completeness_score, missing_reasons_json,
                coverage_json, updated_at
            ) VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(raw_event_id) DO UPDATE SET
                completeness_score = excluded.completeness_score,
                missing_reasons_json = excluded.missing_reasons_json,
                coverage_json = excluded.coverage_json,
                updated_at = excluded.updated_at
            """,
            (
                completeness.raw_event_id,
                completeness.score,
                json.dumps(completeness.missing_reasons, ensure_ascii=False),
                json.dumps(completeness.coverage, ensure_ascii=False),
                utc_now_iso(),
            ),
        )
        self.conn.commit()

    def upsert_analysis_packet(
        self,
        *,
        raw_event_id: int,
        signal_id: int,
        score: float,
        confidence: float,
        completeness_score: float,
        evidence_refs: list[str],
        packet: dict[str, Any],
        status: str = "queued",
        error_text: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO analysis_packets(
                raw_event_id, signal_id, score, confidence, completeness_score,
                evidence_refs_json, packet_json, status, created_at, error_text
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(raw_event_id, signal_id) DO UPDATE SET
                score = excluded.score,
                confidence = excluded.confidence,
                completeness_score = excluded.completeness_score,
                evidence_refs_json = excluded.evidence_refs_json,
                packet_json = excluded.packet_json,
                status = excluded.status,
                error_text = excluded.error_text
            """,
            (
                raw_event_id,
                signal_id,
                score,
                confidence,
                completeness_score,
                json.dumps(evidence_refs, ensure_ascii=False),
                json.dumps(packet, ensure_ascii=False),
                status,
                utc_now_iso(),
                error_text,
            ),
        )
        self.conn.commit()

    def fetch_recent_authors_for_sync(self, limit: int = 30) -> list[str]:
        """Return observed List authors due for an independent timeline sync.

        The state join rotates through the locally observed List pool: authors
        without a successful sync come first, then the least recently synced.
        This bounds each scheduler run while giving every known blogger a turn.
        """
        rows = self.conn.execute(
            """
            WITH observed_authors AS (
                SELECT
                    LOWER(TRIM(author_username)) AS username,
                    MAX(COALESCE(created_at, fetched_at)) AS last_seen
                FROM raw_events
                WHERE source IN ('bird', 'x-list')
                  AND author_username IS NOT NULL
                  AND TRIM(author_username) != ''
                GROUP BY LOWER(TRIM(author_username))
            )
            SELECT observed_authors.username
            FROM observed_authors
            LEFT JOIN author_timeline_sync_state sync_state
              ON sync_state.author_username = observed_authors.username
            ORDER BY
                CASE WHEN sync_state.last_success_at IS NULL THEN 0 ELSE 1 END,
                sync_state.last_success_at ASC,
                observed_authors.last_seen DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [str(row["username"]) for row in rows if row["username"]]

    def fetch_recent_event_candidates(self, hours: int, limit: int = 120) -> list[dict[str, Any]]:
        cutoff = cutoff_iso(hours)
        rows = self.conn.execute(
            """
            SELECT
                e.event_key,
                e.last_seen_at,
                np.canonical_text,
                np.links_json
            FROM events e
            LEFT JOIN raw_events r ON r.id = e.representative_raw_event_id
            LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
            WHERE e.last_seen_at >= ?
            ORDER BY e.last_seen_at DESC
            LIMIT ?
            """,
            (cutoff, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_author_reliability(self, source: str, author_username: str | None) -> dict[str, Any]:
        if not author_username:
            return {"reliability": 0.45, "post_count": 0, "avg_score": 0.0, "avg_confidence": 0.0}

        row = self.conn.execute(
            """
            SELECT post_count, avg_score, avg_confidence
            FROM author_profiles
            WHERE source = ? AND author_username = ?
            """,
            (source, author_username),
        ).fetchone()
        if not row:
            return {"reliability": 0.45, "post_count": 0, "avg_score": 0.0, "avg_confidence": 0.0}

        post_count = int(row["post_count"] or 0)
        avg_score = float(row["avg_score"] or 0)
        avg_confidence = float(row["avg_confidence"] or 0)
        experience = min(1.0, post_count / 80.0)
        quality = min(1.0, avg_score / 100.0)
        reliability = min(1.0, 0.20 + 0.40 * experience + 0.30 * quality + 0.10 * avg_confidence)
        return {
            "reliability": round(reliability, 3),
            "post_count": post_count,
            "avg_score": round(avg_score, 2),
            "avg_confidence": round(avg_confidence, 3),
        }

    def upsert_author_profile(
        self,
        source: str,
        author_username: str | None,
        author_name: str | None,
        score: float,
        confidence: float,
    ) -> None:
        if not author_username:
            return

        self.conn.execute(
            """
            INSERT INTO author_profiles(
                source, author_username, author_name, post_count, avg_score, avg_confidence, last_seen_at
            ) VALUES(?, ?, ?, 1, ?, ?, ?)
            ON CONFLICT(source, author_username) DO UPDATE SET
                author_name = COALESCE(excluded.author_name, author_profiles.author_name),
                avg_score = (
                    (author_profiles.avg_score * author_profiles.post_count + excluded.avg_score)
                    / (author_profiles.post_count + 1)
                ),
                avg_confidence = (
                    (author_profiles.avg_confidence * author_profiles.post_count + excluded.avg_confidence)
                    / (author_profiles.post_count + 1)
                ),
                post_count = author_profiles.post_count + 1,
                last_seen_at = excluded.last_seen_at
            """,
            (
                source,
                author_username,
                author_name,
                score,
                confidence,
                utc_now_iso(),
            ),
        )
        self.conn.commit()

    def get_hash_seen_count(self, normalized_text_hash: str) -> int:
        row = self.conn.execute(
            """
            SELECT COUNT(*) AS c
            FROM normalized_posts
            WHERE normalized_text_hash = ?
            """,
            (normalized_text_hash,),
        ).fetchone()
        return int(row["c"]) if row else 0

    def fetch_event_cards(self, hours: int, min_score: float, limit: int = 20) -> list[dict[str, Any]]:
        cutoff = cutoff_iso(hours)
        rows = self.conn.execute(
            """
            SELECT
                fs.event_key,
                MAX(fs.score) AS max_score,
                AVG(fs.score) AS avg_score,
                MAX(fs.generated_at) AS last_generated,
                MAX(e.last_seen_at) AS last_seen,
                MAX(e.post_count) AS post_count,
                MAX(e.title) AS title,
                GROUP_CONCAT(DISTINCT fs.sentiment) AS sentiments,
                GROUP_CONCAT(DISTINCT fs.categories_json) AS categories_blob,
                GROUP_CONCAT(DISTINCT fs.tags_json) AS tags_blob,
                GROUP_CONCAT(DISTINCT np.links_json) AS links_blob
            FROM fact_signals fs
            JOIN raw_events r ON r.id = fs.raw_event_id
            LEFT JOIN events e ON e.event_key = fs.event_key
            LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
            WHERE fs.generated_at >= ?
            GROUP BY fs.event_key
            HAVING MAX(fs.score) >= ?
            ORDER BY MAX(fs.score) DESC, MAX(fs.generated_at) DESC
            LIMIT ?
            """,
            (cutoff, min_score, limit),
        ).fetchall()

        return [dict(row) for row in rows]

    def fetch_recent_signals(self, hours: int, min_score: float = 0.0, limit: int = 100) -> list[dict[str, Any]]:
        return self.fetch_signals_since(
            since=None,
            fallback_hours=hours,
            min_score=min_score,
            limit=limit,
        )

    def fetch_signals_since(
        self,
        since: str | None,
        fallback_hours: int,
        after_signal_id: int = 0,
        min_score: float = 0.0,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        cutoff = since or cutoff_iso(fallback_hours)
        where_clause = "fs.id > ? AND fs.score >= ?" if after_signal_id else "fs.generated_at > ? AND fs.score >= ?"
        cursor_value: int | str = after_signal_id or cutoff
        rows = self.conn.execute(
            f"""
            SELECT
                fs.id,
                fs.raw_event_id,
                fs.event_key,
                fs.signal_type,
                fs.sentiment,
                fs.score,
                fs.confidence,
                fs.categories_json,
                fs.tags_json,
                fs.evidence_json,
                fs.generated_at,
                r.source,
                r.source_post_id,
                r.author_username,
                r.author_name,
                r.created_at,
                np.canonical_text,
                np.links_json,
                ce.link_meta_json,
                ce.image_ocr_json,
                ce.video_meta_json,
                ce.status AS enrichment_status,
                ce.error_text AS enrichment_error
            FROM fact_signals fs
            JOIN raw_events r ON r.id = fs.raw_event_id
            LEFT JOIN normalized_posts np ON np.raw_event_id = fs.raw_event_id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = fs.raw_event_id
            WHERE {where_clause}
            ORDER BY fs.score DESC, fs.generated_at DESC
            LIMIT ?
            """,
            (cursor_value, min_score, limit),
        ).fetchall()

        return [dict(row) for row in rows]

    def fetch_last_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT id, source, started_at, ended_at, fetched_count,
                   inserted_raw_count, normalized_count, signal_count,
                   status, error_text
            FROM ingestion_runs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    # ── Dead Letter Queue ──────────────────────────────────────────

    def insert_dlq(
        self,
        *,
        raw_event_id: int,
        source: str,
        source_post_id: str | None,
        step: str,
        error_text: str,
        error_type: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> int:
        now = utc_now_iso()
        cur = self.conn.execute(
            """
            INSERT INTO dead_letter_queue(
                raw_event_id, source, source_post_id, step,
                error_text, error_type, payload_json,
                retry_count, status, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?, ?)
            """,
            (
                raw_event_id,
                source,
                source_post_id,
                step,
                error_text,
                error_type,
                json.dumps(payload, ensure_ascii=False) if payload else None,
                now,
                now,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def fetch_pending_dlq(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT id, raw_event_id, source, source_post_id, step,
                   error_text, error_type, payload_json,
                   retry_count, max_retries, status, created_at
            FROM dead_letter_queue
            WHERE status = 'pending' AND retry_count < max_retries
            ORDER BY created_at ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def update_dlq_status(
        self,
        dlq_id: int,
        *,
        status: str,
        error_text: str | None = None,
    ) -> None:
        now = utc_now_iso()
        if status == "failed":
            self.conn.execute(
                """
                UPDATE dead_letter_queue
                SET status = CASE WHEN retry_count + 1 >= max_retries
                        THEN 'exhausted' ELSE 'pending' END,
                    retry_count = retry_count + 1,
                    error_text = COALESCE(?, error_text),
                    updated_at = ?
                WHERE id = ?
                """,
                (error_text, now, dlq_id),
            )
        else:
            self.conn.execute(
                """
                UPDATE dead_letter_queue
                SET status = ?, error_text = COALESCE(?, error_text), updated_at = ?
                WHERE id = ?
                """,
                (status, error_text, now, dlq_id),
            )
        self.conn.commit()

    def count_dlq(self) -> dict[str, int]:
        rows = self.conn.execute(
            """
            SELECT status, COUNT(*) as cnt
            FROM dead_letter_queue
            GROUP BY status
            """,
        ).fetchall()
        result = {"pending": 0, "resolved": 0, "exhausted": 0}
        for row in rows:
            result[row["status"]] = int(row["cnt"])
        return result

    # ── Pipeline Events (structured observability log) ─────────────

    def insert_pipeline_event(
        self,
        *,
        ts: str,
        step: str,
        source: str | None = None,
        source_id: str | None = None,
        rating: str | None = None,
        duration_ms: int | None = None,
        status: str,
        output_path: str | None = None,
        skill_ids: list[str] | None = None,
        detail: dict[str, Any] | None = None,
    ) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO pipeline_events(
                ts, step, source, source_id, rating,
                duration_ms, status, output_path,
                skill_ids_json, detail_json
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts,
                step,
                source,
                source_id,
                rating,
                duration_ms,
                status,
                output_path,
                json.dumps(skill_ids, ensure_ascii=False) if skill_ids else None,
                json.dumps(detail, ensure_ascii=False) if detail else None,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    # ── Backlog monitoring ─────────────────────────────────────────

    def get_backlog_stats(self) -> dict[str, Any]:
        row = self.conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM raw_events) as raw_count,
                (SELECT COUNT(*) FROM fact_signals) as signal_count
            """,
        ).fetchone()
        raw = int(row["raw_count"])
        signals = int(row["signal_count"])
        return {
            "raw_events": raw,
            "fact_signals": signals,
            "backlog": raw - signals,
            "alert": raw - signals > 100,
        }
