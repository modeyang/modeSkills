from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ..utils.time import utc_now_iso

VALID_LABELS = {"useful", "useless", "neutral"}
LABEL_SIGNAL = {"useful": 1.0, "neutral": 0.0, "useless": -1.0}


def _ensure_connection(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_feedback_table(conn_or_repo: sqlite3.Connection | Path | str) -> None:
    if isinstance(conn_or_repo, sqlite3.Connection):
        conn = conn_or_repo
        owns_conn = False
    else:
        conn = _ensure_connection(conn_or_repo)
        owns_conn = True

    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS feedback(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_id INTEGER NOT NULL,
            raw_event_id INTEGER,
            label TEXT NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    if not any(str(row["name"] if isinstance(row, sqlite3.Row) else row[1]) == "raw_event_id" for row in conn.execute("PRAGMA table_info(feedback)")):
        conn.execute("ALTER TABLE feedback ADD COLUMN raw_event_id INTEGER")
    conn.execute("""CREATE TABLE IF NOT EXISTS raw_feedback(
        id INTEGER PRIMARY KEY AUTOINCREMENT, raw_event_id INTEGER NOT NULL,
        label TEXT NOT NULL, note TEXT, created_at TEXT NOT NULL)""")
    if owns_conn:
        conn.commit()
        conn.close()


def add_feedback(
    db_path: Path | str,
    signal_id: int | None,
    label: str,
    note: str | None = None,
    *,
    raw_event_id: int | None = None,
) -> None:
    label = label.lower()
    if label not in VALID_LABELS:
        raise ValueError(f"label must be one of {', '.join(sorted(VALID_LABELS))}")
    if signal_id is None and raw_event_id is None:
        raise ValueError("signal_id or raw_event_id is required")

    conn = _ensure_connection(db_path)
    try:
        init_feedback_table(conn)
        if signal_id is None:
            conn.execute("INSERT INTO raw_feedback(raw_event_id,label,note,created_at) VALUES(?,?,?,?)",
                         (raw_event_id, label, note, utc_now_iso()))
        else:
            conn.execute(
                "INSERT INTO feedback(signal_id, raw_event_id, label, note, created_at) VALUES (?, ?, ?, ?, ?)",
                (signal_id, raw_event_id, label, note, utc_now_iso()),
            )
        conn.commit()
    finally:
        conn.close()


def summarize_feedback(db_path: Path | str, days: int = 30) -> list[dict[str, int | float]]:
    rows = _fetch_feedback_rows(db_path=db_path, days=days, with_context=False)

    total = sum(int(row["total"]) for row in rows)
    result: list[dict[str, int | float]] = []
    for row in rows:
        count = int(row["total"])
        percent = (count / total * 100) if total else 0.0
        result.append({"label": str(row["label"]), "count": count, "percent": round(percent, 1)})
    return result


def build_feedback_weights(db_path: Path | str, days: int = 30) -> dict[str, Any]:
    rows = _fetch_feedback_rows(db_path=db_path, days=days, with_context=True)

    counts = {label: 0 for label in VALID_LABELS}
    for row in rows:
        label = str(row.get("label") or "").lower()
        if label in counts:
            counts[label] += 1

    total = sum(counts.values())
    if total == 0:
        return {
            "version": 1,
            "generated_at": utc_now_iso(),
            "window_days": days,
            "total_feedback": 0,
            "global_multiplier": 1.0,
            "label_bias": {label: 1.0 for label in VALID_LABELS},
            "author_adjustments": {},
            "theme_adjustments": {},
            "tag_adjustments": {},
            "counts": counts,
        }

    shares = {label: counts[label] / total for label in VALID_LABELS}
    global_multiplier = _clamp(1 + (shares.get("useful", 0) - shares.get("useless", 0)) * 0.4, 0.6, 1.4)
    baseline = 1 / len(VALID_LABELS)
    label_bias = {
        label: _clamp(1 + (shares[label] - baseline) * 0.8, 0.6, 1.4)
        for label in VALID_LABELS
    }
    author_adjustments = _build_author_adjustments(rows)
    theme_adjustments = _build_theme_adjustments(rows)
    tag_adjustments = _build_tag_adjustments(rows)

    return {
        "version": 1,
        "generated_at": utc_now_iso(),
        "window_days": days,
        "total_feedback": total,
        "global_multiplier": round(global_multiplier, 3),
        "label_bias": {label: round(weight, 3) for label, weight in label_bias.items()},
        "author_adjustments": author_adjustments,
        "theme_adjustments": theme_adjustments,
        "tag_adjustments": tag_adjustments,
        "counts": counts,
    }


def save_feedback_weights(weights: dict[str, Any], path: Path | str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        json.dump(weights, fh, ensure_ascii=False, indent=2)
    return target


def load_feedback_weights(path: Path | str) -> dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return _default_weights()
    try:
        with target.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return _default_weights()
    if not isinstance(data, dict):
        return _default_weights()

    merged = _default_weights()
    merged.update(data)
    if not isinstance(merged.get("author_adjustments"), dict):
        merged["author_adjustments"] = {}
    if not isinstance(merged.get("theme_adjustments"), dict):
        merged["theme_adjustments"] = {}
    if not isinstance(merged.get("tag_adjustments"), dict):
        merged["tag_adjustments"] = {}
    if not isinstance(merged.get("label_bias"), dict):
        merged["label_bias"] = {label: 1.0 for label in VALID_LABELS}
    if not isinstance(merged.get("counts"), dict):
        merged["counts"] = {label: 0 for label in VALID_LABELS}
    return merged


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _default_weights() -> dict[str, Any]:
    return {
        "version": 1,
        "generated_at": utc_now_iso(),
        "window_days": 30,
        "total_feedback": 0,
        "global_multiplier": 1.0,
        "label_bias": {label: 1.0 for label in VALID_LABELS},
        "author_adjustments": {},
        "theme_adjustments": {},
        "tag_adjustments": {},
        "counts": {label: 0 for label in VALID_LABELS},
    }


def _fetch_feedback_rows(db_path: Path | str, days: int, with_context: bool) -> list[dict[str, Any]]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    conn = _ensure_connection(db_path)
    try:
        init_feedback_table(conn)
        if with_context:
            cur = conn.execute(
                """
                SELECT
                    fb.label AS label,
                    r.author_username AS author_username,
                    fs.categories_json AS categories_json,
                    fs.tags_json AS tags_json,
                    fs.evidence_json AS evidence_json
                FROM (SELECT label,signal_id,raw_event_id,created_at FROM feedback
                      UNION ALL SELECT label,NULL,raw_event_id,created_at FROM raw_feedback) fb
                LEFT JOIN fact_signals fs ON fs.id = fb.signal_id
                LEFT JOIN raw_events r ON r.id = COALESCE(fs.raw_event_id, fb.raw_event_id)
                WHERE fb.created_at >= ?
                """,
                (cutoff.isoformat(timespec="seconds"),),
            )
            return [dict(row) for row in cur.fetchall()]

        cur = conn.execute(
            """
            SELECT label, COUNT(*) AS total
            FROM (SELECT label,created_at FROM feedback UNION ALL SELECT label,created_at FROM raw_feedback)
            WHERE created_at >= ?
            GROUP BY label
            """,
            (cutoff.isoformat(timespec="seconds"),),
        )
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def _build_author_adjustments(rows: list[dict[str, Any]]) -> dict[str, float]:
    scores: dict[str, dict[str, float]] = {}
    for row in rows:
        label = str(row.get("label") or "").lower()
        signal = LABEL_SIGNAL.get(label, 0.0)
        author = str(row.get("author_username") or "").strip().lower()
        if not author:
            continue
        item = scores.setdefault(author, {"sum": 0.0, "count": 0.0})
        item["sum"] += signal
        item["count"] += 1.0

    result: dict[str, float] = {}
    for author, item in scores.items():
        count = float(item["count"])
        if count < 2:
            continue
        avg = float(item["sum"]) / count
        result[author] = round(_clamp(1.0 + avg * 0.20, 0.75, 1.25), 3)
    return result


def _build_theme_adjustments(rows: list[dict[str, Any]]) -> dict[str, float]:
    scores: dict[str, dict[str, float]] = {}
    for row in rows:
        label = str(row.get("label") or "").lower()
        signal = LABEL_SIGNAL.get(label, 0.0)
        keys = _load_keys(row.get("categories_json")) + _load_matched_themes_from_evidence(row.get("evidence_json"))
        for key in keys:
            item = scores.setdefault(key, {"sum": 0.0, "count": 0.0})
            item["sum"] += signal
            item["count"] += 1.0

    result: dict[str, float] = {}
    for key, item in scores.items():
        count = float(item["count"])
        if count < 2:
            continue
        avg = float(item["sum"]) / count
        result[key] = round(_clamp(1.0 + avg * 0.15, 0.80, 1.20), 3)
    return result


def _build_tag_adjustments(rows: list[dict[str, Any]]) -> dict[str, float]:
    scores: dict[str, dict[str, float]] = {}
    for row in rows:
        label = str(row.get("label") or "").lower()
        signal = LABEL_SIGNAL.get(label, 0.0)
        for key in _load_keys(row.get("tags_json")):
            item = scores.setdefault(key, {"sum": 0.0, "count": 0.0})
            item["sum"] += signal
            item["count"] += 1.0

    result: dict[str, float] = {}
    for key, item in scores.items():
        count = float(item["count"])
        if count < 2:
            continue
        avg = float(item["sum"]) / count
        result[key] = round(_clamp(1.0 + avg * 0.20, 0.80, 1.25), 3)
    return result


def _load_keys(raw_json: Any) -> list[str]:
    if not raw_json:
        return []
    try:
        value = json.loads(str(raw_json))
    except (TypeError, ValueError):
        return []
    if not isinstance(value, list):
        return []

    keys: list[str] = []
    for item in value:
        key = str(item or "").strip().lower()
        if key:
            keys.append(key)
    return list(dict.fromkeys(keys))


def _load_matched_themes_from_evidence(raw_json: Any) -> list[str]:
    if not raw_json:
        return []
    try:
        value = json.loads(str(raw_json))
    except (TypeError, ValueError):
        return []
    if not isinstance(value, dict):
        return []
    portfolio = value.get("portfolio")
    if not isinstance(portfolio, dict):
        return []
    themes = portfolio.get("matched_themes")
    if not isinstance(themes, list):
        return []
    keys: list[str] = []
    for item in themes:
        key = str(item or "").strip().lower()
        if key:
            keys.append(key)
    return list(dict.fromkeys(keys))
