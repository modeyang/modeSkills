from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path


def _connect(db_path: Path | str) -> sqlite3.Connection:
    # Dashboard queries must never create tables, indexes, or mutate the database.
    path = str(db_path)
    if path == ":memory:":
        conn = sqlite3.connect(path, timeout=10)
    else:
        resolved = Path(db_path).expanduser().resolve()
        conn = sqlite3.connect(f"file:{resolved.as_posix()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=10000")
    except sqlite3.Error:
        pass
    return conn


def _safe_json(value: str | None, fallback: object) -> object:
    try:
        return json.loads(value) if value else fallback
    except (json.JSONDecodeError, TypeError):
        return fallback


def _safe_json_list(value: str | None) -> list[object]:
    parsed = _safe_json(value, [])
    return parsed if isinstance(parsed, list) else []


def _safe_text(value: object) -> str:
    return str(value) if isinstance(value, str) else ""


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    try:
        return any(str(row["name"]) == column for row in conn.execute(f"PRAGMA table_info({table})"))
    except sqlite3.Error:
        return False


def _content_api():
    v3_dir = Path(__file__).resolve().parents[1] / "scripts" / "v3"
    if str(v3_dir) not in sys.path:
        sys.path.insert(0, str(v3_dir))
    try:
        from finagent_monitor_v3.analysis.content import classify_purpose, fallback_content, get_assessment, safe_source_url
        return classify_purpose, fallback_content, get_assessment, safe_source_url
    except ImportError:
        return None, None, None, None


def _content_assessment(conn: sqlite3.Connection, raw_event_id: int, text: str, source_url: str, published_at: str) -> dict[str, object]:
    classify_purpose, fallback_content, get_assessment, safe_source_url = _content_api()
    if get_assessment:
        try:
            assessment = get_assessment(conn, raw_event_id, text)
            if isinstance(assessment, dict):
                assessment["cached"] = True
                return assessment
        except (sqlite3.Error, ValueError, TypeError):
            pass
    if fallback_content:
        assessment = fallback_content(text, source_url=source_url, published_at=published_at)
        assessment["cached"] = False
        return assessment
    purpose = classify_purpose(text) if classify_purpose else None
    return {"purpose": purpose, "gate": "pending", "summary": text.strip()[:220], "summary_kind": "excerpt", "claims": [], "entities": [], "report_date": None, "reasons": ["assessment_cache_missing"], "source_url": source_url if safe_source_url and safe_source_url(source_url) else "", "published_at": published_at, "cached": False}


def _is_relevant(text: str, assessment: dict[str, object]) -> bool:
    return assessment.get("purpose") != "noise"


def _mode_from_report_name(name: str) -> str | None:
    low = name.lower()
    if "intraday" in low:
        return "intraday"
    if "premarket" in low:
        return "premarket"
    if "eod" in low:
        return "eod"
    return None


def _build_report_index(report_dir: Path, *, max_files: int = 400) -> dict[str, list[str]]:
    """One-pass reverse index: source_post_id -> report modes.

    Critical performance fix: the previous implementation scanned every report
    file for every feed row (O(files × rows)), which hangs the dashboard when
    reports/ has thousands of markdown files.
    """
    if not report_dir.exists():
        return {}

    paths = sorted(
        report_dir.glob("FinAgent-v3-*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if max_files > 0:
        paths = paths[:max_files]

    index: dict[str, list[str]] = {}
    for path in paths:
        mode = _mode_from_report_name(path.name)
        if not mode:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in content.splitlines():
            line = line.strip()
            if not line.startswith("source_post_id="):
                # Also accept plain status URLs / bare ids in newer report formats
                continue
            spid = line.split("=", 1)[1].strip()
            if not spid:
                continue
            modes = index.setdefault(spid, [])
            if mode not in modes:
                modes.append(mode)
    return index


def _collect_report_modes(
    report_dir: Path,
    source_post_id: str | None,
    report_index: dict[str, list[str]] | None = None,
) -> list[str]:
    if not source_post_id:
        return []
    if report_index is not None:
        return list(report_index.get(source_post_id, []))
    # Fallback for single-id callers (trace detail): scan a limited newest set once
    return list(_build_report_index(report_dir).get(source_post_id, []))


def _derive_status(
    has_normalized: bool, has_enrichment: bool, has_signal: bool, report_modes: list[str]
) -> str:
    if report_modes:
        return "reported"
    if has_signal:
        return "scored"
    if has_enrichment:
        return "enriched"
    if has_normalized:
        return "normalized"
    return "ingested"


def _author_label(author_username: object, author_name: object) -> str:
    username = str(author_username or "").strip()
    if username:
        return username
    name = str(author_name or "").strip()
    return name if name else "unknown"


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    try:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
            (table,),
        ).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def _observability_payload(status: str, items: list[dict[str, object]] | None = None) -> dict[str, object]:
    payload: dict[str, object] = {"status": status}
    if items is not None:
        payload["items"] = items
        payload["count"] = len(items)
    return payload


def fetch_health(db_path: Path | str, report_count: int = 0) -> dict[str, object]:
    conn = _connect(db_path)
    try:
        required = {"raw_events", "fact_signals", "events"}
        if not all(_has_table(conn, table) for table in required):
            return _observability_payload("unavailable")
        latest = conn.execute(
            """
            SELECT
                (SELECT MAX(COALESCE(created_at, fetched_at)) FROM raw_events) AS latest_item_at,
                (SELECT MAX(generated_at) FROM fact_signals) AS latest_signal_at,
                (SELECT COUNT(*) FROM raw_events) AS item_count,
                (SELECT COUNT(*) FROM fact_signals) AS signal_count,
                (SELECT COUNT(*) FROM events) AS event_count
            """
        ).fetchone()
        latest_run = None
        if _has_table(conn, "ingestion_runs"):
            latest_run = conn.execute(
                """
                SELECT id, source, started_at, ended_at, status, fetched_count,
                       inserted_raw_count, normalized_count, signal_count, error_text
                FROM ingestion_runs
                ORDER BY COALESCE(ended_at, started_at) DESC, id DESC
                LIMIT 1
                """
            ).fetchone()
        dlq_pending = None
        if _has_table(conn, "dead_letter_queue"):
            dlq_pending = conn.execute(
                "SELECT COUNT(*) FROM dead_letter_queue WHERE status = 'pending'"
            ).fetchone()[0]
        if latest is None or int(latest["item_count"] or 0) == 0:
            status = "empty"
        elif latest_run is not None and str(latest_run["status"] or "") not in {"success", "completed", "ok"}:
            status = "degraded"
        elif dlq_pending and int(dlq_pending) > 0:
            status = "degraded"
        else:
            status = "ok"
        return {
            "status": status,
            "latest_item_at": latest["latest_item_at"],
            "latest_signal_at": latest["latest_signal_at"],
            "counts": {
                "items": int(latest["item_count"] or 0),
                "signals": int(latest["signal_count"] or 0),
                "events": int(latest["event_count"] or 0),
                "reports": report_count,
                "dead_letter_pending": int(dlq_pending) if dlq_pending is not None else None,
            },
            "latest_run": dict(latest_run) if latest_run is not None else None,
        }
    finally:
        conn.close()


def fetch_ingestion_runs(db_path: Path | str, limit: int = 10) -> dict[str, object]:
    conn = _connect(db_path)
    try:
        if not _has_table(conn, "ingestion_runs"):
            return _observability_payload("unavailable", [])
        rows = conn.execute(
            """
            SELECT id, source, started_at, ended_at, status, fetched_count,
                   inserted_raw_count, normalized_count, signal_count, error_text
            FROM ingestion_runs
            ORDER BY COALESCE(ended_at, started_at) DESC, id DESC
            LIMIT ?
            """,
            (max(1, min(limit, 100)),),
        ).fetchall()
        return _observability_payload("ok" if rows else "empty", [dict(row) for row in rows])
    finally:
        conn.close()


def fetch_source_status(db_path: Path | str, limit: int = 100) -> dict[str, object]:
    conn = _connect(db_path)
    try:
        if not _has_table(conn, "raw_events"):
            return _observability_payload("unavailable", [])
        cursor_join = ""
        cursor_fields = "NULL AS cursor_updated_at"
        if _has_table(conn, "source_cursors"):
            cursor_join = "LEFT JOIN source_cursors sc ON sc.source = r.source"
            cursor_fields = "sc.updated_at AS cursor_updated_at"
        rows = conn.execute(
            f"""
            SELECT r.source,
                   COUNT(*) AS item_count,
                   MAX(COALESCE(r.created_at, r.fetched_at)) AS latest_item_at,
                   MAX(r.fetched_at) AS latest_fetched_at,
                   {cursor_fields}
            FROM raw_events r
            {cursor_join}
            GROUP BY r.source
            ORDER BY latest_fetched_at DESC
            LIMIT ?
            """,
            (max(1, min(limit, 300)),),
        ).fetchall()
        return _observability_payload("ok" if rows else "empty", [dict(row) for row in rows])
    finally:
        conn.close()


def fetch_event_clusters(db_path: Path | str, limit: int = 20, time_window_hours: int | None = None) -> dict[str, object]:
    conn = _connect(db_path)
    try:
        required = {"events", "event_members", "raw_events", "fact_signals"}
        if not all(_has_table(conn, table) for table in required):
            return _observability_payload("unavailable", [])
        params: list[object] = []
        where = ""
        if time_window_hours and time_window_hours > 0:
            where = "WHERE COALESCE(e.last_seen_at, e.first_seen_at) >= datetime('now', ?)"
            params.append(f"-{time_window_hours} hours")
        params.append(max(1, min(limit, 100)))
        rows = conn.execute(
            f"""
            SELECT e.event_key, e.title, e.first_seen_at, e.last_seen_at,
                   e.post_count, e.representative_raw_event_id,
                   COUNT(DISTINCT em.raw_event_id) AS item_count,
                   COUNT(DISTINCT r.source) AS source_count,
                   COUNT(DISTINCT fs.id) AS signal_count,
                   MAX(fs.score) AS max_score
            FROM events e
            LEFT JOIN event_members em ON em.event_key = e.event_key
            LEFT JOIN raw_events r ON r.id = em.raw_event_id
            LEFT JOIN fact_signals fs ON fs.event_key = e.event_key
            {where}
            GROUP BY e.event_key
            ORDER BY COALESCE(MAX(fs.score), 0) DESC, e.last_seen_at DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return _observability_payload("ok" if rows else "empty", [dict(row) for row in rows])
    finally:
        conn.close()


def fetch_sector_rollup(
    db_path: Path | str,
    limit: int = 20,
    time_window_hours: int | None = 24,
    min_score: float | None = None,
) -> dict[str, object]:
    """Aggregate L1 sector entities into a ranked board.

    Returns one row per sector with post volume, author spread, sentiment split
    and the single highest-scoring post as the representative entry.
    """
    conn = _connect(db_path)
    try:
        if not all(_has_table(conn, table) for table in {"signal_entities", "raw_events", "fact_signals"}):
            return _observability_payload("unavailable", [])
        if not _has_table(conn, "normalized_posts"):
            return _observability_payload("unavailable", [])

        params: list[object] = []
        window_clause = ""
        if time_window_hours and time_window_hours > 0:
            window_clause = "AND r.created_at >= datetime('now', ?)"
            params.append(f"-{time_window_hours} hours")
        score_clause = ""
        if min_score is not None:
            score_clause = "AND fs.score >= ?"
            params.append(float(min_score))
        params.append(max(1, min(limit, 100)))

        rows = conn.execute(
            f"""
            SELECT se.canonical_key AS sector,
                   COUNT(DISTINCT se.raw_event_id) AS post_count,
                   COUNT(DISTINCT r.author_username) AS author_count,
                   ROUND(AVG(fs.score), 1) AS avg_score,
                   MAX(fs.score) AS max_score,
                   SUM(CASE WHEN fs.sentiment = 'bullish' THEN 1 ELSE 0 END) AS bullish_count,
                   SUM(CASE WHEN fs.sentiment = 'bearish' THEN 1 ELSE 0 END) AS bearish_count,
                   SUM(CASE WHEN json_extract(fs.evidence_json, '$.content_genre') = 'essay'
                            THEN 1 ELSE 0 END) AS essay_count,
                   MAX(r.created_at) AS latest_at
            FROM signal_entities se
            JOIN raw_events r ON r.id = se.raw_event_id
            LEFT JOIN fact_signals fs ON fs.raw_event_id = se.raw_event_id
            WHERE se.entity_type = 'sector' {window_clause} {score_clause}
            GROUP BY se.canonical_key
            ORDER BY post_count DESC, COALESCE(MAX(fs.score), 0) DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        if not rows:
            fallback = _fetch_impact_sector_rollup(
                conn,
                limit=limit,
                time_window_hours=time_window_hours,
                min_score=min_score,
            )
            if fallback:
                payload = _observability_payload("ok", fallback)
                payload["source"] = "fact_signal_impact_fallback"
                return payload
            return _observability_payload("empty", [])

        items = [dict(row) for row in rows]
        _attach_top_posts(conn, items, time_window_hours, min_score)
        payload = _observability_payload("ok", items)
        payload["source"] = "signal_entities"
        return payload
    finally:
        conn.close()


def _fetch_impact_sector_rollup(
    conn: sqlite3.Connection,
    *,
    limit: int,
    time_window_hours: int | None,
    min_score: float | None,
) -> list[dict[str, object]]:
    """Fallback to deterministic impact sectors when L1 AI entities lag."""
    params: list[object] = []
    clauses = ["json_valid(fs.evidence_json)"]
    if time_window_hours and time_window_hours > 0:
        clauses.append("r.created_at >= datetime('now', ?)")
        params.append(f"-{time_window_hours} hours")
    if min_score is not None:
        clauses.append("fs.score >= ?")
        params.append(float(min_score))
    rows = conn.execute(
        f"""
        SELECT r.id AS raw_event_id, r.author_username, r.author_name,
               r.created_at, np.canonical_text, fs.score, fs.sentiment,
               fs.evidence_json
        FROM raw_events r
        JOIN fact_signals fs ON fs.raw_event_id = r.id
        LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
        WHERE {' AND '.join(clauses)}
        ORDER BY r.created_at DESC
        LIMIT 5000
        """,
        tuple(params),
    ).fetchall()

    buckets: dict[str, dict[str, object]] = {}
    for row in rows:
        try:
            evidence = json.loads(row["evidence_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            continue
        objective = evidence.get("objective_impact") if isinstance(evidence, dict) else None
        sectors = objective.get("impact_sectors") if isinstance(objective, dict) else None
        if not isinstance(sectors, list):
            continue
        for raw_sector in sectors:
            sector = str(raw_sector or "").strip()
            if not sector:
                continue
            item = buckets.setdefault(
                sector,
                {
                    "sector": sector,
                    "post_count": 0,
                    "authors": set(),
                    "scores": [],
                    "bullish_count": 0,
                    "bearish_count": 0,
                    "essay_count": 0,
                    "latest_at": "",
                    "top_post": None,
                },
            )
            item["post_count"] = int(item["post_count"]) + 1
            if row["author_username"]:
                item["authors"].add(str(row["author_username"]))
            score = float(row["score"] or 0)
            item["scores"].append(score)
            if row["sentiment"] == "bullish":
                item["bullish_count"] = int(item["bullish_count"]) + 1
            elif row["sentiment"] == "bearish":
                item["bearish_count"] = int(item["bearish_count"]) + 1
            genre = evidence.get("content_genre") if isinstance(evidence, dict) else None
            if genre == "essay":
                item["essay_count"] = int(item["essay_count"]) + 1
            created_at = str(row["created_at"] or "")
            if created_at > str(item["latest_at"]):
                item["latest_at"] = created_at
            top = item["top_post"]
            if top is None or score > float(top.get("score") or 0):
                item["top_post"] = {
                    "raw_event_id": row["raw_event_id"],
                    "author_username": row["author_username"],
                    "author_name": row["author_name"],
                    "created_at": created_at,
                    "score": score,
                    "sentiment": row["sentiment"],
                    "content_genre": genre or "flash",
                    "excerpt": str(row["canonical_text"] or "")[:180],
                }

    result: list[dict[str, object]] = []
    for item in buckets.values():
        scores = item.pop("scores")
        authors = item.pop("authors")
        item["author_count"] = len(authors)
        item["avg_score"] = round(sum(scores) / len(scores), 1) if scores else 0.0
        item["max_score"] = max(scores) if scores else 0.0
        result.append(item)
    result.sort(key=lambda item: (int(item["post_count"]), float(item["max_score"])), reverse=True)
    return result[: max(1, min(limit, 100))]


def _attach_top_posts(
    conn: sqlite3.Connection,
    items: list[dict[str, object]],
    time_window_hours: int | None,
    min_score: float | None,
) -> None:
    """Attach the best post per sector using one query instead of N."""
    keys = [str(item.get("sector") or "") for item in items if item.get("sector")]
    if not keys:
        return
    params: list[object] = []
    window_clause = ""
    if time_window_hours and time_window_hours > 0:
        window_clause = "AND r.created_at >= datetime('now', ?)"
        params.append(f"-{time_window_hours} hours")
    score_clause = ""
    if min_score is not None:
        score_clause = "AND fs.score >= ?"
        params.append(float(min_score))
    placeholders = ",".join("?" for _ in keys)
    params.extend(keys)
    rows = conn.execute(
        f"""
        SELECT se.canonical_key AS sector,
               r.id AS raw_event_id,
               r.author_username,
               r.author_name,
               r.created_at,
               np.canonical_text,
               fs.score,
               fs.sentiment,
               json_extract(fs.evidence_json, '$.content_genre') AS content_genre
        FROM signal_entities se
        JOIN raw_events r ON r.id = se.raw_event_id
        LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
        LEFT JOIN fact_signals fs ON fs.raw_event_id = r.id
        WHERE se.entity_type = 'sector' {window_clause} {score_clause}
              AND se.canonical_key IN ({placeholders})
        ORDER BY se.canonical_key, COALESCE(fs.score, 0) DESC, r.created_at DESC
        """,
        tuple(params),
    ).fetchall()

    # Rows arrive sorted by sector then score, so the first row per sector is
    # that sector's best post. A single post often mentions several sectors and
    # would otherwise become the representative everywhere, so prefer a post
    # that has not been claimed yet and only fall back to a repeat if needed.
    grouped: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["sector"]), []).append(row)

    claimed: set[object] = set()
    best: dict[str, dict[str, object]] = {}
    for sector, candidates in grouped.items():
        chosen = next(
            (row for row in candidates if row["raw_event_id"] not in claimed),
            candidates[0],
        )
        claimed.add(chosen["raw_event_id"])
        best[sector] = {
            "raw_event_id": chosen["raw_event_id"],
            "author_username": chosen["author_username"],
            "author_name": chosen["author_name"],
            "created_at": chosen["created_at"],
            "score": chosen["score"],
            "sentiment": chosen["sentiment"],
            "content_genre": chosen["content_genre"],
            "excerpt": str(chosen["canonical_text"] or "").strip()[:180],
        }
    for item in items:
        top = best.get(str(item.get("sector") or ""))
        if top:
            item["top_post"] = top


GENRE_LABELS = {
    "flash": "消息",
    "news": "新闻",
    "essay": "小作文",
}


def _extract_longform(evidence: object, video_meta_json: str | None) -> dict[str, object]:
    if isinstance(evidence, dict):
        enr = evidence.get("enrichment")
        if isinstance(enr, dict) and isinstance(enr.get("longform"), dict):
            return enr["longform"]
        if isinstance(evidence.get("longform"), dict):
            return evidence["longform"]  # type: ignore[return-value]
    video_meta = _safe_json_list(video_meta_json)
    for item in video_meta:
        if isinstance(item, dict) and isinstance(item.get("_longform"), dict):
            return item["_longform"]  # type: ignore[return-value]
    return {}


def _extract_content_genre(evidence: object, longform: dict[str, object] | None = None) -> str:
    if isinstance(evidence, dict):
        g = str(evidence.get("content_genre") or "").strip().lower()
        if g in {"flash", "news", "essay"}:
            return g
        enr = evidence.get("enrichment")
        if isinstance(enr, dict):
            g2 = str(enr.get("content_genre") or "").strip().lower()
            if g2 in {"flash", "news", "essay"}:
                return g2
    if longform and (longform.get("body") or longform.get("status") == "ok"):
        return "essay"
    return "flash"


def _tweet_url(source: str, source_post_id: str, author_username: str) -> str:
    src = (source or "").lower()
    is_x = src == "bird" or src.startswith("bird:") or src.startswith("x-")
    if not is_x or not source_post_id:
        return ""
    handle = (author_username or "").strip().lstrip("@")
    if handle and handle != "unknown":
        return f"https://x.com/{handle}/status/{source_post_id}"
    return f"https://x.com/i/web/status/{source_post_id}"


def fetch_authors(db_path: Path | str, limit: int = 100) -> list[dict[str, str]]:
    """Return distinct authors seen in recent raw_events for filter dropdown."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            WITH author_rows AS (
                SELECT
                    COALESCE(NULLIF(TRIM(r.author_username), ''), NULLIF(TRIM(r.author_name), ''), 'unknown') AS author_key,
                    COALESCE(NULLIF(TRIM(r.author_name), ''), NULLIF(TRIM(r.author_username), ''), 'unknown') AS display_name,
                    MAX(r.fetched_at) AS latest_fetched_at
                FROM raw_events r
                WHERE r.author_username IS NOT NULL OR r.author_name IS NOT NULL
                GROUP BY author_key
            )
            SELECT
                author_key,
                display_name,
                latest_fetched_at,
                COUNT(*) OVER (PARTITION BY display_name) AS display_name_count
            FROM author_rows
            ORDER BY latest_fetched_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        authors: list[dict[str, str]] = []
        for row in rows:
            key = str(row["author_key"])
            display_name = str(row["display_name"] or key)
            label = display_name
            if int(row["display_name_count"] or 0) > 1 and display_name != key:
                label = f"{display_name} (@{key})"
            authors.append({"key": key, "label": label})
        return authors
    finally:
        conn.close()


def _shape_feed_rows(
    rows: list[sqlite3.Row],
    report_dir: Path,
    report_index: dict[str, list[str]] | None = None,
    assessment_conn: sqlite3.Connection | None = None,
) -> list[dict[str, object]]:
    if report_index is None:
        report_index = _build_report_index(report_dir)
    result: list[dict[str, object]] = []
    for row in rows:
        raw_payload = _safe_json(row["raw_json"], {})
        if not isinstance(raw_payload, dict):
            raw_payload = {}
        source_post_id = str(row["source_post_id"] or "")
        report_modes = _collect_report_modes(report_dir, source_post_id, report_index)
        has_signal = bool(row["has_signal"])
        has_normalized = bool(row["has_normalized"])
        has_enrichment = bool(row["has_enrichment"])
        evidence = _safe_json(row["evidence_json"] if "evidence_json" in row.keys() else None, {})
        if not isinstance(evidence, dict):
            evidence = {}
        video_meta_json = row["video_meta_json"] if "video_meta_json" in row.keys() else None
        longform = _extract_longform(evidence, video_meta_json)
        content_genre = _extract_content_genre(evidence, longform)
        objective = evidence.get("objective_impact") if isinstance(evidence.get("objective_impact"), dict) else {}
        impact_sectors = objective.get("impact_sectors") if isinstance(objective.get("impact_sectors"), list) else []
        impact_tickers = objective.get("impact_tickers") if isinstance(objective.get("impact_tickers"), list) else []
        author_username = _author_label(row["author_username"], row["author_name"])
        source = str(row["source"] or "")
        raw_text = str(raw_payload.get("text") or "")
        # Prefer longform body excerpt for essay cards
        display_excerpt = raw_text
        if content_genre == "essay" and longform.get("body"):
            title = str(longform.get("title") or "").strip()
            body = str(longform.get("body") or "").strip()
            display_excerpt = f"{title}\n{body}".strip() if title else body
        canonical_text = str(row["canonical_text"] or raw_text)
        source_url = _tweet_url(source, source_post_id, author_username)
        assessment = _content_assessment(assessment_conn, int(row["raw_event_id"]), canonical_text, source_url, str(row["created_at"] or "")) if assessment_conn else {}
        summary = str(assessment.get("summary") or "")
        result.append(
            {
                "raw_event_id": row["raw_event_id"],
                "source": source,
                "source_post_id": source_post_id,
                "author": row["author_name"] or row["author_username"] or "unknown",
                "author_username": author_username,
                "created_at": row["created_at"] or "",
                "fetched_at": row["fetched_at"] or "",
                "raw_excerpt": display_excerpt[:220],
                "status": _derive_status(has_normalized, has_enrichment, has_signal, report_modes),
                "report_modes": report_modes,
                "has_signal": has_signal,
                "has_report": bool(report_modes),
                "has_enrichment": has_enrichment,
                "has_normalized": has_normalized,
                "latest_signal_type": row["latest_signal_type"],
                "latest_signal_score": row["latest_signal_score"],
                "latest_signal_confidence": row["latest_signal_confidence"],
                "completeness_score": row["completeness_score"],
                "packet_status": row["packet_status"] or "not_queued",
                "content_genre": content_genre,
                "content_genre_label": GENRE_LABELS.get(content_genre, content_genre),
                "longform_status": longform.get("status") or "",
                "essay_kind": longform.get("essay_kind") or "",
                "longform_body_len": len(str(longform.get("body") or "")),
                "thread_count": longform.get("thread_count") or 0,
                "impact_sectors": impact_sectors[:4],
                "impact_tickers": impact_tickers[:4],
                "author_professionalism": (
                    round(float(row["author_professionalism"]), 1)
                    if "author_professionalism" in row.keys()
                    and row["author_professionalism"] is not None
                    else None
                ),
                "tweet_url": assessment.get("source_url") or source_url,
                "market_topic": " / ".join(str(value) for value in impact_sectors[:2]) or "整体市场",
                "assessment": assessment,
                "purpose": assessment.get("purpose"),
                "summary": summary,
                "summary_kind": assessment.get("summary_kind") or "excerpt",
                "claims": assessment.get("claims", []),
                "entities": assessment.get("entities", []),
                "report_date": assessment.get("report_date"),
                "evidence_state": ("作者提供数值·时点与口径待核验" if assessment.get("purpose") == "market_data" else "未核验观点")
                if assessment.get("verification_status") != "verified" else "有核验来源",
            }
        )
    return result


def _source_where(clean_source: str) -> tuple[str, list[object]]:
    """Return (sql_fragment, params) for source filter on alias r."""
    if clean_source in {"x", "twitter", "x-family"}:
        return "(r.source = 'bird' OR r.source LIKE 'bird:%' OR r.source LIKE 'x-%')", []
    if clean_source in {"x-list", "bird"}:
        return "(r.source = 'bird' OR r.source = 'x-list')", []
    if clean_source == "x-search":
        return "(r.source = 'x-search' OR r.source LIKE 'x-search:%')", []
    if clean_source == "x-authors":
        return (
            "(r.source = 'x-authors' OR r.source LIKE 'x-authors:%' OR r.source LIKE 'bird:user:%')",
            [],
        )
    if clean_source == "x-timeline":
        return "r.source = 'x-timeline'", []
    return "r.source = ?", [clean_source]


def _task_feed_rows(conn: sqlite3.Connection, sql: str, params: list[object], *, task: str,
                    limit: int, offset: int, has_prof: bool, has_signal: bool | None,
                    has_outer_where: bool, report_dir: Path, time_window_hours: int | None) -> list[dict[str, object]]:
    # Filter lightweight candidates first; fetch raw payload/enrichment only for this page.
    from_clause = sql[sql.index("FROM raw_events r"):]
    light_params = list(params)
    if time_window_hours and conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_raw_source_created_at'").fetchone():
        order_at = from_clause.rfind("ORDER BY")
        head, order = from_clause[:order_at], from_clause[order_at:]
        head += (" AND " if has_outer_where else " WHERE ") + """r.id IN (
            SELECT id FROM raw_events INDEXED BY idx_raw_source_created_at
            WHERE created_at >= datetime('now',?) OR created_at IS NULL) """
        from_clause = head + order
        light_params.append(f"-{time_window_hours} hours")
    prof = "apf.score" if has_prof else "NULL"
    signal = "fs.id IS NOT NULL" if has_signal is not None else "NULL"
    light_sql = f"""SELECT r.id,r.source,r.author_username,r.author_name,r.created_at,
        COALESCE(NULLIF(np.canonical_text,''),json_extract(r.raw_json,'$.text'),'') AS body,
        {prof} AS professionalism,{signal} AS has_signal """ + from_clause + " LIMIT 5000"
    candidates = []
    for row in conn.execute(light_sql, light_params).fetchall():
        if has_signal is not None and bool(row["has_signal"]) != has_signal:
            continue
        text = str(row["body"] or "")
        assessment = _content_assessment(conn, int(row["id"]), text, "", str(row["created_at"] or ""))
        purpose = assessment.get("purpose")
        if purpose == "noise" or (task == "research" and purpose != "research") or (task == "market" and purpose != "market_view"):
            continue
        if task == "bloggers" and (float(row["professionalism"] or 0) < 60 or not str(row["source"]).startswith(("bird", "x-"))):
            continue
        candidates.append({"id": int(row["id"]), "author": _author_label(row["author_username"], row["author_name"]),
                           "created_at": str(row["created_at"] or ""), "report_date": str(assessment.get("report_date") or ""),
                           "professionalism": float(row["professionalism"] or 0)})
    if task == "research":
        candidates.sort(key=lambda item: (item["report_date"], item["created_at"]), reverse=True)
    elif task == "bloggers":
        seen = set()
        latest = []
        for item in candidates:
            if item["author"] not in seen:
                seen.add(item["author"])
                latest.append(item)
        candidates = sorted(latest, key=lambda item: item["professionalism"], reverse=True)
    ids = [item["id"] for item in candidates[offset:offset + limit]]
    if not ids:
        return []
    head = sql[:sql.rfind("ORDER BY")]
    head += (" AND " if has_outer_where else " WHERE ") + "r.id IN (" + ",".join("?" for _ in ids) + ")"
    rows = conn.execute(head, (*params, *ids)).fetchall()
    shaped = _shape_feed_rows(rows, report_dir, report_index={}, assessment_conn=conn)
    by_id = {item["raw_event_id"]: item for item in shaped}
    return [by_id[key] for key in ids if key in by_id]


def fetch_feed_rows(
    db_path: Path | str,
    report_dir: Path,
    limit: int = 50,
    offset: int = 0,
    source: str | None = None,
    time_window_hours: int | None = None,
    has_signal: bool | None = None,
    has_report: bool | None = None,
    author_username: str | None = None,
    latest_only: bool = False,
    latest_per_author: bool = False,
    min_score: float | None = None,
    max_score: float | None = None,
    content_genre: str | None = None,
    invest_only: bool = False,
    sector: str | None = None,
    high_quality_only: bool = False,
    priority_first: bool = True,
    task: str | None = None,
) -> list[dict[str, object]]:
    """priority_first boosts authors with professionalism >= 60 and essay posts.

    Unscored authors are never penalised: they simply get no boost, so new or
    low-sample accounts still surface instead of being silently filtered out.
    """
    if task in {"latest", "bloggers", "research", "market"}:
        priority_first = False
    conn = _connect(db_path)
    try:
        has_prof = _has_table(conn, "author_professionalism")
        # Prefer signal-first query when ranking/filtering by score (investment view).
        # Scanning 30k+ raw_events with a correlated fact_signals subquery is too slow.
        signal_first = invest_only or min_score is not None or max_score is not None or (
            has_signal is True
        )
        if invest_only and min_score is None:
            min_score = 60.0

        if signal_first:
            sql = """
                SELECT
                    r.id AS raw_event_id,
                    r.source,
                    r.source_post_id,
                    r.author_username,
                    r.author_name,
                    r.created_at,
                    r.fetched_at,
                    r.raw_json,
                    np.canonical_text AS canonical_text,
                    np.raw_event_id IS NOT NULL AS has_normalized,
                    ce.raw_event_id IS NOT NULL AS has_enrichment,
                    ce.video_meta_json AS video_meta_json,
                    fs.raw_event_id IS NOT NULL AS has_signal,
                    fs.signal_type AS latest_signal_type,
                    fs.score AS latest_signal_score,
                    fs.confidence AS latest_signal_confidence,
                    fs.evidence_json AS evidence_json,
                    cc.completeness_score,
                    ap.status AS packet_status,
                    {prof_select}
                FROM fact_signals fs
                JOIN raw_events r ON r.id = fs.raw_event_id
                LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
                LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
                LEFT JOIN content_completeness cc ON cc.raw_event_id = r.id
                LEFT JOIN analysis_packets ap ON ap.id = (
                    SELECT id FROM analysis_packets
                    WHERE raw_event_id = r.id
                    ORDER BY created_at DESC, id DESC
                    LIMIT 1
                )
                {prof_join}
            """.format(
                prof_select="apf.score AS author_professionalism" if has_prof else "NULL AS author_professionalism",
                prof_join="LEFT JOIN author_professionalism apf ON apf.author_username = r.author_username"
                if has_prof
                else "",
            )
        else:
            sql = """
                SELECT
                    r.id AS raw_event_id,
                    r.source,
                    r.source_post_id,
                    r.author_username,
                    r.author_name,
                    r.created_at,
                    r.fetched_at,
                    r.raw_json,
                    np.canonical_text AS canonical_text,
                    np.raw_event_id IS NOT NULL AS has_normalized,
                    ce.raw_event_id IS NOT NULL AS has_enrichment,
                    ce.video_meta_json AS video_meta_json,
                    fs.raw_event_id IS NOT NULL AS has_signal,
                    fs.signal_type AS latest_signal_type,
                    fs.score AS latest_signal_score,
                    fs.confidence AS latest_signal_confidence,
                    fs.evidence_json AS evidence_json,
                    cc.completeness_score,
                    ap.status AS packet_status,
                    {prof_select}
                FROM raw_events r
                LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
                LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
                LEFT JOIN content_completeness cc ON cc.raw_event_id = r.id
                LEFT JOIN fact_signals fs ON fs.id = (
                    SELECT id FROM fact_signals
                    WHERE raw_event_id = r.id
                    ORDER BY generated_at DESC, id DESC
                    LIMIT 1
                )
                LEFT JOIN analysis_packets ap ON ap.id = (
                    SELECT id FROM analysis_packets
                    WHERE raw_event_id = r.id
                    ORDER BY created_at DESC, id DESC
                    LIMIT 1
                )
                {prof_join}
            """.format(
                prof_select="apf.score AS author_professionalism" if has_prof else "NULL AS author_professionalism",
                prof_join="LEFT JOIN author_professionalism apf ON apf.author_username = r.author_username"
                if has_prof
                else "",
            )

        params: list[object] = []
        where_clauses: list[str] = []

        clean_source = (source or "").strip()
        if clean_source:
            frag, frag_params = _source_where(clean_source)
            where_clauses.append(frag)
            params.extend(frag_params)

        clean_author = (author_username or "").strip()
        if clean_author:
            where_clauses.append(
                "COALESCE(NULLIF(TRIM(r.author_username), ''), NULLIF(TRIM(r.author_name), ''), 'unknown') = ?"
            )
            params.append(clean_author)

        if time_window_hours and time_window_hours > 0:
            where_clauses.append(
                "COALESCE(r.created_at, r.fetched_at) >= datetime('now', ?)"
            )
            params.append(f"-{time_window_hours} hours")

        if invest_only:
            where_clauses.append("fs.score > 0")

        if min_score is not None:
            where_clauses.append("fs.score >= ?")
            params.append(min_score)
        if max_score is not None:
            where_clauses.append("fs.score <= ?")
            params.append(max_score)

        clean_genre = (content_genre or "").strip().lower()
        if clean_genre in {"flash", "news", "essay"}:
            if clean_genre == "essay":
                where_clauses.append(
                    "("
                    "json_extract(fs.evidence_json, '$.content_genre') = 'essay' "
                    "OR json_extract(fs.evidence_json, '$.enrichment.content_genre') = 'essay' "
                    "OR (fs.evidence_json IS NOT NULL AND fs.evidence_json LIKE '%\"essay_kind\"%')"
                    ")"
                )
            else:
                # Include rows with missing genre as flash for backward compat
                if clean_genre == "flash":
                    where_clauses.append(
                        "("
                        "json_extract(fs.evidence_json, '$.content_genre') = 'flash' "
                        "OR json_extract(fs.evidence_json, '$.enrichment.content_genre') = 'flash' "
                        "OR json_extract(fs.evidence_json, '$.content_genre') IS NULL "
                        "OR json_extract(fs.evidence_json, '$.content_genre') = '' "
                        "OR fs.evidence_json IS NULL"
                        ")"
                    )
                else:
                    where_clauses.append(
                        "("
                        "json_extract(fs.evidence_json, '$.content_genre') = ? "
                        "OR json_extract(fs.evidence_json, '$.enrichment.content_genre') = ?"
                        ")"
                    )
                    params.extend([clean_genre, clean_genre])

        clean_sector = (sector or "").strip()
        if clean_sector:
            where_clauses.append(
                "EXISTS("
                "SELECT 1 FROM signal_entities se "
                "WHERE se.raw_event_id = r.id AND se.entity_type = 'sector' "
                "AND se.canonical_key = ?"
                ")"
            )
            params.append(clean_sector)

        if high_quality_only and has_prof:
            where_clauses.append("COALESCE(apf.score, 0) >= 60")

        if where_clauses:
            sql += " WHERE " + " AND ".join(where_clauses)

        if priority_first and has_prof:
            # Boost, never penalise: unscored authors keep their raw score.
            sql += """
                ORDER BY (COALESCE(fs.score, 0)
                    + CASE WHEN COALESCE(apf.score, 0) >= 60 THEN 15 ELSE 0 END
                    + CASE WHEN json_extract(fs.evidence_json, '$.content_genre') = 'essay'
                           THEN 8 ELSE 0 END
                ) DESC, COALESCE(r.created_at, r.fetched_at) DESC, r.id DESC
            """
        elif invest_only or min_score is not None:
            sql += """
                ORDER BY fs.score DESC, COALESCE(r.created_at, r.fetched_at) DESC, r.id DESC
            """
        else:
            sql += """
                ORDER BY COALESCE(r.created_at, r.fetched_at) DESC, r.id DESC
            """

        if task in {"latest", "bloggers", "research", "market"} and not signal_first and has_report is None and not latest_only and not latest_per_author:
            return _task_feed_rows(conn, sql, params, task=task, limit=limit, offset=offset,
                                   has_prof=has_prof, has_signal=has_signal,
                                   has_outer_where=bool(where_clauses), report_dir=report_dir,
                                   time_window_hours=time_window_hours)

        # Over-fetch a bit when post-filters may drop rows
        fetch_limit = limit
        fetch_offset = offset
        if (has_signal is not None or has_report is not None or latest_per_author) and not latest_only:
            fetch_limit = min(max(limit * 3, limit), 500)
            fetch_offset = 0 if latest_per_author else offset

        if task in {"latest", "bloggers", "research", "market"}:
            # Classify before pagination so noisy rows cannot consume the page.
            fetch_limit = 5000
            fetch_offset = 0
        if not latest_only and not latest_per_author:
            sql += " LIMIT ? OFFSET ?"
            params.extend([fetch_limit, fetch_offset])
        elif latest_per_author:
            sql += " LIMIT ?"
            params.append(max(limit * 10, 200))

        rows = conn.execute(sql, tuple(params)).fetchall()

        # Report index is expensive with thousands of md files — only when needed.
        if has_report is not None:
            report_index = _build_report_index(report_dir, max_files=300)
        else:
            report_index = {}
        shaped = _shape_feed_rows(rows, report_dir, report_index=report_index, assessment_conn=conn)
        if task:
            if task == "latest":
                shaped = [item for item in shaped if _is_relevant(str(item.get("raw_excerpt") or ""), item["assessment"])]
            elif task == "bloggers":
                shaped = [item for item in shaped if str(item.get("source") or "").startswith(("x-", "bird"))
                          and float(item.get("author_professionalism") or 0) >= 60
                          and _is_relevant(str(item.get("raw_excerpt") or ""), item["assessment"])]
                seen_authors: set[str] = set()
                newest = []
                for item in shaped:
                    author = str(item.get("author_username") or "")
                    if author not in seen_authors:
                        seen_authors.add(author)
                        newest.append(item)
                shaped = sorted(newest, key=lambda item: float(item.get("author_professionalism") or 0), reverse=True)
            elif task == "research":
                shaped = [item for item in shaped if item.get("purpose") == "research"]
                shaped.sort(key=lambda item: (str(item.get("report_date") or ""), str(item.get("created_at") or "")), reverse=True)
            elif task == "market":
                shaped = [item for item in shaped if item.get("purpose") == "market_view"]

        if has_signal is not None:
            shaped = [r for r in shaped if r["has_signal"] == has_signal]
        if has_report is not None:
            shaped = [r for r in shaped if r["has_report"] == has_report]

        if clean_genre in {"flash", "news", "essay"}:
            shaped = [r for r in shaped if r.get("content_genre") == clean_genre]

        if task:
            return shaped[offset : offset + limit]
        if latest_per_author:
            seen: set[str] = set()
            unique: list[dict[str, object]] = []
            for item in shaped:
                key = str(item["author_username"])
                if key in seen:
                    continue
                seen.add(key)
                unique.append(item)
            return unique[offset : offset + limit]

        if latest_only:
            return shaped[:1]

        return shaped[:limit] if fetch_limit != limit else shaped
    finally:
        conn.close()


def fetch_trace_detail(
    db_path: Path | str, raw_event_id: int, report_dir: Path
) -> dict[str, object] | None:
    conn = _connect(db_path)
    try:
        resolution_column = (
            "ce.content_resolution_json"
            if _has_column(conn, "content_enrichments", "content_resolution_json")
            else "NULL"
        )
        row = conn.execute(
            f"""
            SELECT
                r.id AS raw_event_id,
                r.source,
                r.source_post_id,
                r.author_username,
                r.author_name,
                r.created_at,
                r.fetched_at,
                r.raw_json,
                np.raw_event_id IS NOT NULL AS has_normalized,
                np.canonical_text,
                np.normalized_text_hash,
                np.links_json,
                np.image_urls_json,
                np.video_urls_json,
                np.referenced_post_ids_json,
                np.is_reply,
                np.is_repost,
                ce.raw_event_id IS NOT NULL AS has_enrichment,
                ce.link_meta_json,
                ce.image_ocr_json,
                ce.video_meta_json,
                {resolution_column} AS content_resolution_json,
                ce.status AS enrichment_status,
                ce.error_text AS enrichment_error,
                cc.completeness_score,
                cc.missing_reasons_json,
                cc.coverage_json,
                fs.signal_type,
                fs.score,
                fs.sentiment,
                fs.confidence,
                fs.categories_json,
                fs.tags_json,
                fs.evidence_json,
                fs.event_key,
                fs.raw_event_id IS NOT NULL AS has_signal,
                ev.event_key AS clustered_event_key,
                ev.title AS event_title,
                ev.post_count AS event_post_count,
                ap.status AS packet_status,
                ap.evidence_refs_json AS packet_evidence_refs_json,
                ap.error_text AS packet_error_text
            FROM raw_events r
            LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
            LEFT JOIN content_completeness cc ON cc.raw_event_id = r.id
            LEFT JOIN fact_signals fs ON fs.id = (
                SELECT id FROM fact_signals
                WHERE raw_event_id = r.id
                ORDER BY generated_at DESC, id DESC
                LIMIT 1
            )
            LEFT JOIN events ev ON ev.event_key = fs.event_key
            LEFT JOIN analysis_packets ap ON ap.id = (
                SELECT id FROM analysis_packets
                WHERE raw_event_id = r.id
                ORDER BY created_at DESC, id DESC
                LIMIT 1
            )
            WHERE r.id = ?
            """,
            (raw_event_id,),
        ).fetchone()

        if row is None:
            return None

        raw_payload = _safe_json(row["raw_json"], {})
        if not isinstance(raw_payload, dict):
            raw_payload = {}

        source_post_id = str(row["source_post_id"] or "")
        report_modes = _collect_report_modes(report_dir, source_post_id)
        has_normalized = bool(row["has_normalized"])
        has_enrichment = bool(row["has_enrichment"])
        has_signal = bool(row["has_signal"])
        has_completeness = row["completeness_score"] is not None

        # Link count from raw payload
        raw_links = _safe_json(raw_payload.get("entities", {}).get("urls"), [])
        if not isinstance(raw_links, list):
            raw_links = []
        raw_images = _safe_json(raw_payload.get("entities", {}).get("media"), [])
        if not isinstance(raw_images, list):
            raw_images = []
        raw_videos = [m for m in raw_images if isinstance(m, dict) and m.get("type") == "video"]

        # Build 4 stages with explicit completeness
        stages = {
            "input": {
                "complete": True,
                "source": str(row["source"] or ""),
                "source_post_id": source_post_id,
                "author": row["author_name"] or row["author_username"] or "unknown",
                "author_username": _author_label(row["author_username"], row["author_name"]),
                "created_at": row["created_at"],
                "fetched_at": row["fetched_at"],
                "raw_text": _safe_text(raw_payload.get("text")),
                "raw_payload_keys": list(raw_payload.keys()) if isinstance(raw_payload, dict) else [],
                "raw_link_count": len(raw_links),
                "raw_image_count": len(raw_images),
                "raw_video_count": len(raw_videos),
                "raw_payload_summary": json.dumps(raw_payload, ensure_ascii=False)[:500]
                if raw_payload
                else "",
            },
            "normalized": {
                "complete": has_normalized,
                "canonical_text": row["canonical_text"] or "",
                "normalized_text_hash": row["normalized_text_hash"] or "",
                "links": _safe_json_list(row["links_json"]),
                "image_urls": _safe_json_list(row["image_urls_json"]),
                "video_urls": _safe_json_list(row["video_urls_json"]),
                "referenced_post_ids": _safe_json_list(row["referenced_post_ids_json"]),
                "is_reply": bool(row["is_reply"]),
                "is_repost": bool(row["is_repost"]),
            },
            "enrichment": {
                "complete": has_enrichment,
                "link_meta": _safe_json_list(row["link_meta_json"]),
                "image_ocr": _safe_json_list(row["image_ocr_json"]),
                "video_meta": _safe_json_list(row["video_meta_json"]),
                "content_resolution": _safe_json(row["content_resolution_json"], {}),
                "status": row["enrichment_status"] or ("missing" if not has_enrichment else "unknown"),
                "error_text": row["enrichment_error"] or "",
            },
            "completeness": {
                "complete": has_completeness,
                "score": row["completeness_score"],
                "missing_reasons": _safe_json_list(row["missing_reasons_json"]),
                "coverage": _safe_json(row["coverage_json"], {}),
            },
            "result": {
                "complete": has_signal or bool(report_modes),
                "has_signal": has_signal,
                "signal_type": row["signal_type"],
                "score": row["score"],
                "sentiment": row["sentiment"],
                "confidence": row["confidence"],
                "categories": _safe_json_list(row["categories_json"]),
                "tags": _safe_json_list(row["tags_json"]),
                "evidence": _safe_json(row["evidence_json"], {}),
                "event_key": row["event_key"] or row["clustered_event_key"],
                "event_title": row["event_title"],
                "event_post_count": row["event_post_count"],
                "report_modes": report_modes,
                "packet_status": row["packet_status"] or "not_queued",
                "evidence_refs": _safe_json_list(row["packet_evidence_refs_json"]),
                "packet_error_text": row["packet_error_text"] or "",
                "stopped_at": _derive_status(
                    has_normalized, has_enrichment, has_signal, report_modes
                ),
            },
        }

        evidence_obj = _safe_json(row["evidence_json"], {})
        if not isinstance(evidence_obj, dict):
            evidence_obj = {}
        longform = _extract_longform(evidence_obj, row["video_meta_json"])
        content_genre = _extract_content_genre(evidence_obj, longform)
        objective = (
            evidence_obj.get("objective_impact")
            if isinstance(evidence_obj.get("objective_impact"), dict)
            else {}
        )
        stages["result"]["content_genre"] = content_genre
        stages["result"]["content_genre_label"] = GENRE_LABELS.get(content_genre, content_genre)
        stages["result"]["longform"] = {
            "status": longform.get("status") or "",
            "essay_kind": longform.get("essay_kind") or "",
            "backend": longform.get("backend") or "",
            "thread_count": longform.get("thread_count") or 0,
            "title": longform.get("title") or "",
            "body_excerpt": str(longform.get("body") or "")[:1200],
            "body_len": len(str(longform.get("body") or "")),
        }
        stages["result"]["impact_sectors"] = (
            objective.get("impact_sectors") if isinstance(objective.get("impact_sectors"), list) else []
        )
        stages["result"]["impact_tickers"] = (
            objective.get("impact_tickers") if isinstance(objective.get("impact_tickers"), list) else []
        )
        stages["result"]["tweet_url"] = _tweet_url(
            str(row["source"] or ""),
            source_post_id,
            _author_label(row["author_username"], row["author_name"]),
        )

        return {
            "raw_event_id": row["raw_event_id"],
            "content_genre": content_genre,
            "stages": stages,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Analysis report browser (premarket / intraday / eod)
# ---------------------------------------------------------------------------

REPORT_MODE_LABELS = {
    "premarket": "盘前",
    "intraday": "盘中",
    "eod": "盘后复盘",
}


def _parse_report_filename(name: str) -> dict[str, object] | None:
    """Parse FinAgent-v3-{mode}-{date}[ -time].md"""
    mode = _mode_from_report_name(name)
    if not mode:
        return None
    # FinAgent-v3-premarket-20260725.md
    # FinAgent-v3-intraday-20260725-1620.md
    # FinAgent-v3-eod-20260725.md
    stem = name[:-3] if name.endswith(".md") else name
    parts = stem.split("-")
    # ["FinAgent", "v3", mode, YYYYMMDD, optional HHMM]
    date_str = ""
    time_str = ""
    for p in parts:
        if len(p) == 8 and p.isdigit():
            date_str = p
        elif len(p) == 4 and p.isdigit() and date_str:
            time_str = p
    return {
        "mode": mode,
        "mode_label": REPORT_MODE_LABELS.get(mode, mode),
        "date": date_str,
        "time": time_str,
    }


def _report_sort_key(path: Path) -> tuple:
    meta = _parse_report_filename(path.name) or {}
    date = str(meta.get("date") or "")
    time = str(meta.get("time") or "0000")
    mode = str(meta.get("mode") or "")
    mode_rank = {"eod": 0, "intraday": 1, "premarket": 2}.get(mode, 9)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0
    return (date, time, -mode_rank, mtime)


def fetch_reports(
    report_dir: Path | str,
    *,
    mode: str | None = None,
    time_window_hours: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, object]]:
    """List analysis report files (盘前/盘中/盘后) for dashboard review tab."""
    root = Path(report_dir)
    if not root.exists():
        return []

    clean_mode = (mode or "").strip().lower()
    if clean_mode not in {"", "premarket", "intraday", "eod"}:
        clean_mode = ""

    import time as _time

    cutoff = None
    if time_window_hours and time_window_hours > 0:
        cutoff = _time.time() - time_window_hours * 3600

    candidates: list[Path] = []
    for path in root.glob("FinAgent-v3-*.md"):
        meta = _parse_report_filename(path.name)
        if not meta:
            continue
        if clean_mode and meta.get("mode") != clean_mode:
            continue
        if cutoff is not None:
            try:
                if path.stat().st_mtime < cutoff:
                    # also allow date-based keep if filename date is recent enough
                    date_str = str(meta.get("date") or "")
                    if len(date_str) == 8 and date_str.isdigit():
                        # YYYYMMDD -> rough epoch via string compare on today window
                        from datetime import datetime, timezone, timedelta

                        try:
                            d = datetime.strptime(date_str, "%Y%m%d").replace(tzinfo=timezone.utc)
                            if d < datetime.now(timezone.utc) - timedelta(hours=time_window_hours + 24):
                                continue
                        except ValueError:
                            continue
                    else:
                        continue
            except OSError:
                continue
        candidates.append(path)

    candidates.sort(key=_report_sort_key, reverse=True)
    page = candidates[offset : offset + max(1, limit)]

    items: list[dict[str, object]] = []
    for path in page:
        meta = _parse_report_filename(path.name) or {}
        try:
            st = path.stat()
            size = st.st_size
            mtime = st.st_mtime
        except OSError:
            size = 0
            mtime = 0
        # light excerpt: first non-empty lines
        excerpt = ""
        try:
            with path.open("r", encoding="utf-8", errors="ignore") as fh:
                lines: list[str] = []
                for _ in range(40):
                    line = fh.readline()
                    if not line:
                        break
                    s = line.strip()
                    if not s or s.startswith("#"):
                        if s.startswith("#") and len(lines) < 2:
                            lines.append(s.lstrip("# ").strip())
                        continue
                    lines.append(s)
                    if len(lines) >= 4:
                        break
                excerpt = " · ".join(lines)[:220]
        except OSError:
            excerpt = ""

        date_str = str(meta.get("date") or "")
        time_str = str(meta.get("time") or "")
        display_when = date_str
        if len(date_str) == 8:
            display_when = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
        if time_str and len(time_str) == 4:
            display_when = f"{display_when} {time_str[:2]}:{time_str[2:]}"

        items.append(
            {
                "filename": path.name,
                "mode": meta.get("mode") or "",
                "mode_label": meta.get("mode_label") or "",
                "date": date_str,
                "time": time_str,
                "display_when": display_when,
                "size_bytes": size,
                "mtime": mtime,
                "excerpt": excerpt,
                "title": f"{meta.get('mode_label') or meta.get('mode')} · {display_when}",
            }
        )
    return items


def fetch_report_content(report_dir: Path | str, filename: str) -> dict[str, object] | None:
    """Read one report markdown file. Filename must be basename under report_dir."""
    root = Path(report_dir)
    name = Path(filename).name  # prevent path traversal
    if not name.startswith("FinAgent-v3-") or not name.endswith(".md"):
        return None
    path = (root / name).resolve()
    try:
        path.relative_to(root.resolve())
    except (ValueError, OSError):
        return None
    if not path.is_file():
        return None
    meta = _parse_report_filename(name) or {}
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
        st = path.stat()
    except OSError:
        return None
    return {
        "filename": name,
        "mode": meta.get("mode") or "",
        "mode_label": meta.get("mode_label") or "",
        "date": meta.get("date") or "",
        "time": meta.get("time") or "",
        "title": f"{meta.get('mode_label') or meta.get('mode')} · {name}",
        "content": content,
        "size_bytes": st.st_size,
        "mtime": st.st_mtime,
    }
