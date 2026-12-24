#!/usr/bin/env python3
"""Read-only, privacy-isolated overnight signal exporter for FinAgent v3 SQLite.

Pure Python standard library CLI that exports sanitized overnight public signals
from ~/.finagent/finagent_monitor_v3.db for downstream pre-market briefings.

Hard privacy boundaries:
- Never opens the database in writable mode (strict SQLite URI ?mode=ro).
- Never selects, reads, parses, or emits fact_signals.evidence_json (which may
  contain private portfolio / matched_positions / portfolio_exposure_score).
- Recursively strips any key containing forbidden privacy substrings before
  emitting JSON.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sqlite3
import sys
import urllib.parse
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
UTC = dt.timezone.utc
DEFAULT_DB_PATH = Path.home() / ".finagent" / "finagent_monitor_v3.db"
DEFAULT_LIMIT = 15
DEFAULT_START_HOUR = 15
DEFAULT_START_MINUTE = 0
DEFAULT_END_HOUR = 7
DEFAULT_END_MINUTE = 30
MAX_SUMMARY_CHARS = 240

FORBIDDEN_KEY_SUBSTRINGS = (
    "portfolio",
    "matched_positions",
    "exposure_score",
    "account_id",
    "rzrq",
)

_X_SOURCES = frozenset({"bird", "x", "twitter", "x-authors", "x-list", "x-search", "x-timeline"})


def parse_cst_datetime(value: str) -> dt.datetime:
    """Parse an ISO8601 datetime string into Asia/Shanghai timezone."""
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=SHANGHAI)
    return parsed.astimezone(SHANGHAI)


def parse_utc_timestamp(value: Any) -> dt.datetime | None:
    """Parse an ISO8601 timestamp from SQLite into UTC datetime.

    Supports +00:00, Z, space separator, fractional seconds, and naive UTC strings.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def resolve_window(
    *,
    trade_date: str | None = None,
    prev_trade_date: str | None = None,
    start_cst: str | None = None,
    end_cst: str | None = None,
    now: dt.datetime | None = None,
) -> tuple[dt.datetime, dt.datetime, dict[str, str]]:
    """Resolve overnight CST/UTC window."""
    current_cst = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    trade_day = dt.date.fromisoformat(trade_date.strip()) if trade_date else current_cst.date()

    if end_cst:
        end_dt_cst = parse_cst_datetime(end_cst)
    else:
        end_dt_cst = dt.datetime(
            trade_day.year,
            trade_day.month,
            trade_day.day,
            DEFAULT_END_HOUR,
            DEFAULT_END_MINUTE,
            0,
            tzinfo=SHANGHAI,
        )

    if start_cst:
        start_dt_cst = parse_cst_datetime(start_cst)
    else:
        if prev_trade_date:
            start_day = dt.date.fromisoformat(prev_trade_date.strip())
        else:
            start_day = trade_day - dt.timedelta(days=1)
        start_dt_cst = dt.datetime(
            start_day.year,
            start_day.month,
            start_day.day,
            DEFAULT_START_HOUR,
            DEFAULT_START_MINUTE,
            0,
            tzinfo=SHANGHAI,
        )

    start_dt_utc = start_dt_cst.astimezone(UTC)
    end_dt_utc = end_dt_cst.astimezone(UTC)
    window = {
        "start_cst": start_dt_cst.isoformat(timespec="seconds"),
        "end_cst": end_dt_cst.isoformat(timespec="seconds"),
        "start_utc": start_dt_utc.isoformat(timespec="seconds"),
        "end_utc": end_dt_utc.isoformat(timespec="seconds"),
    }
    return start_dt_utc, end_dt_utc, window


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()


def _truncate(text: str, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1].rstrip() + "…"


def _clean_url(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if text.startswith(("http://", "https://")):
        return text
    return ""


def _parse_str_list(raw: Any) -> list[str]:
    if not raw:
        return []
    parsed: Any = raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return []
    if not isinstance(parsed, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for entry in parsed:
        if isinstance(entry, str):
            cleaned = entry.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
    return result


def _first_link_url(links_json: Any) -> str:
    for entry in _parse_str_list(links_json):
        url = _clean_url(entry)
        if url:
            return url
    return ""


def _format_author(author_name: Any, author_username: Any) -> str:
    name = _clean_text(author_name)
    username = _clean_text(author_username).lstrip("@")
    if name and username:
        if name.lower() == username.lower():
            return f"@{username}"
        return f"{name} (@{username})"
    if name:
        return name
    if username:
        return f"@{username}"
    return "unknown"


def _build_url(
    *,
    source: str,
    author_username: Any,
    source_post_id: Any,
    assessment_source_url: Any,
    raw_url: Any,
    raw_link: Any,
    raw_tweet_url: Any,
    links_json: Any,
) -> str:
    for candidate in (assessment_source_url, raw_url, raw_link, raw_tweet_url):
        url = _clean_url(candidate)
        if url:
            return url

    src_lower = source.lower()
    username = _clean_text(author_username).lstrip("@")
    post_id = _clean_text(source_post_id)
    if (src_lower in _X_SOURCES or src_lower.startswith("x-")) and username and post_id:
        return f"https://x.com/{username}/status/{post_id}"

    return _first_link_url(links_json)


def _safe_score(value: Any) -> float:
    if value is None or isinstance(value, bool):
        return 0.0
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(num):
        return 0.0
    return round(num, 4)


def _is_forbidden_key(key: Any) -> bool:
    key_lower = str(key).lower()
    return any(token in key_lower for token in FORBIDDEN_KEY_SUBSTRINGS)


def strip_forbidden_keys(obj: Any, *, _path: str = "$") -> tuple[Any, list[str]]:
    """Recursively strip any dict key matching forbidden privacy substrings."""
    stripped: list[str] = []
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_path = f"{_path}.{k}"
            if _is_forbidden_key(k):
                stripped.append(key_path)
                continue
            clean_val, child_stripped = strip_forbidden_keys(v, _path=key_path)
            cleaned[k] = clean_val
            stripped.extend(child_stripped)
        return cleaned, stripped
    if isinstance(obj, list):
        cleaned_list: list[Any] = []
        for idx, elem in enumerate(obj):
            clean_elem, child_stripped = strip_forbidden_keys(elem, _path=f"{_path}[{idx}]")
            cleaned_list.append(clean_elem)
            stripped.extend(child_stripped)
        return cleaned_list, stripped
    return obj, stripped


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    resolved = db_path.expanduser().resolve()
    uri = f"file:{urllib.parse.quote(str(resolved), safe='/')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn


def _list_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {str(row["name"]) for row in rows}


def export_overnight(
    *,
    db_path: str | Path = DEFAULT_DB_PATH,
    trade_date: str | None = None,
    prev_trade_date: str | None = None,
    start_cst: str | None = None,
    end_cst: str | None = None,
    limit: int = DEFAULT_LIMIT,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Read and export sanitized overnight public signals from FinAgent SQLite."""
    gaps: list[str] = []
    try:
        start_utc, end_utc, window = resolve_window(
            trade_date=trade_date,
            prev_trade_date=prev_trade_date,
            start_cst=start_cst,
            end_cst=end_cst,
            now=now,
        )
    except ValueError as exc:
        return {
            "ok": False,
            "window": None,
            "count": 0,
            "items": [],
            "gaps": [f"invalid_window_argument: {exc}"],
        }

    if start_utc > end_utc:
        return {
            "ok": False,
            "window": window,
            "count": 0,
            "items": [],
            "gaps": ["invalid_window: start_cst is after end_cst"],
        }

    effective_limit = max(0, int(limit))
    target_db = Path(db_path).expanduser()
    if not target_db.is_file():
        return {
            "ok": False,
            "window": window,
            "count": 0,
            "items": [],
            "gaps": [f"db_not_found: {target_db.name}"],
        }

    conn: sqlite3.Connection | None = None
    try:
        conn = _connect_readonly(target_db)
        tables = _list_tables(conn)
        if "raw_events" not in tables:
            return {
                "ok": False,
                "window": window,
                "count": 0,
                "items": [],
                "gaps": ["missing_table: raw_events"],
            }

        has_normalized = "normalized_posts" in tables
        has_fact_signals = "fact_signals" in tables
        has_assessments = "content_assessments" in tables

        select_cols = [
            "r.id AS raw_event_id",
            "r.source AS source",
            "r.source_post_id AS source_post_id",
            "r.author_username AS author_username",
            "r.author_name AS author_name",
            "r.created_at AS created_at",
            "r.fetched_at AS fetched_at",
            "CASE WHEN json_valid(r.raw_json) THEN json_extract(r.raw_json, '$.url') END AS raw_url",
            "CASE WHEN json_valid(r.raw_json) THEN json_extract(r.raw_json, '$.link') END AS raw_link",
            "CASE WHEN json_valid(r.raw_json) THEN json_extract(r.raw_json, '$.tweet_url') END AS raw_tweet_url",
            "CASE WHEN json_valid(r.raw_json) THEN json_extract(r.raw_json, '$.title') END AS raw_title",
        ]
        joins: list[str] = []

        if has_normalized:
            select_cols.extend([
                "np.canonical_text AS canonical_text",
                "np.links_json AS links_json",
            ])
            joins.append("LEFT JOIN normalized_posts np ON np.raw_event_id = r.id")
        else:
            select_cols.extend([
                "NULL AS canonical_text",
                "NULL AS links_json",
            ])

        if has_fact_signals:
            # Privacy hard line: NEVER select fs.evidence_json.
            select_cols.extend([
                "fs.id AS signal_id",
                "fs.signal_type AS signal_type",
                "fs.sentiment AS sentiment",
                "fs.score AS score",
                "fs.categories_json AS categories_json",
                "fs.tags_json AS tags_json",
            ])
            joins.append(
                "LEFT JOIN ("
                "  SELECT raw_event_id, MAX(id) AS latest_signal_id "
                "  FROM fact_signals "
                "  GROUP BY raw_event_id"
                ") fs_latest ON fs_latest.raw_event_id = r.id"
            )
            joins.append("LEFT JOIN fact_signals fs ON fs.id = fs_latest.latest_signal_id")
        else:
            select_cols.extend([
                "NULL AS signal_id",
                "NULL AS signal_type",
                "NULL AS sentiment",
                "NULL AS score",
                "NULL AS categories_json",
                "NULL AS tags_json",
            ])

        if has_assessments:
            select_cols.extend([
                "CASE WHEN json_valid(ca.assessment_json) "
                "THEN json_extract(ca.assessment_json, '$.summary') END AS assessment_summary",
                "CASE WHEN json_valid(ca.assessment_json) "
                "THEN json_extract(ca.assessment_json, '$.source_url') END AS assessment_source_url",
            ])
            joins.append("LEFT JOIN content_assessments ca ON ca.raw_event_id = r.id")
        else:
            select_cols.extend([
                "NULL AS assessment_summary",
                "NULL AS assessment_source_url",
            ])

        # Broad SQL date-prefix prefilter (+/- 1 day) to avoid full-table scan
        # across arbitrary timezone offsets, followed by exact UTC filtering in Python.
        lo_day = (start_utc - dt.timedelta(days=1)).date().isoformat()
        hi_day = (end_utc + dt.timedelta(days=1)).date().isoformat()

        sql = (
            f"SELECT {', '.join(select_cols)} "
            f"FROM raw_events r {' '.join(joins)} "
            "WHERE substr(COALESCE(r.created_at, r.fetched_at), 1, 10) >= ? "
            "  AND substr(COALESCE(r.created_at, r.fetched_at), 1, 10) <= ?"
        )
        rows = conn.execute(sql, (lo_day, hi_day)).fetchall()
    except sqlite3.Error as exc:
        return {
            "ok": False,
            "window": window,
            "count": 0,
            "items": [],
            "gaps": [f"db_error: {type(exc).__name__}: {exc}"],
        }
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    ranked_candidates: list[tuple[tuple[float, int, float, int], dict[str, Any]]] = []
    for row in rows:
        raw_ts = row["created_at"] if row["created_at"] else row["fetched_at"]
        event_utc = parse_utc_timestamp(raw_ts)
        if event_utc is None:
            continue
        if not (start_utc <= event_utc <= end_utc):
            continue

        source = _clean_text(row["source"]) or "unknown"
        assessment_summary = _clean_text(row["assessment_summary"])
        has_summary = 1 if assessment_summary else 0
        raw_title = _clean_text(row["raw_title"])
        canonical_text = _clean_text(row["canonical_text"])
        title_or_summary = assessment_summary or raw_title or _truncate(canonical_text)

        score = _safe_score(row["score"])
        sentiment = _clean_text(row["sentiment"]) or "neutral"
        categories = _parse_str_list(row["categories_json"])
        tags = _parse_str_list(row["tags_json"])
        url = _build_url(
            source=source,
            author_username=row["author_username"],
            source_post_id=row["source_post_id"],
            assessment_source_url=row["assessment_source_url"],
            raw_url=row["raw_url"],
            raw_link=row["raw_link"],
            raw_tweet_url=row["raw_tweet_url"],
            links_json=row["links_json"],
        )

        item = {
            "created_at_cst": event_utc.astimezone(SHANGHAI).isoformat(timespec="seconds"),
            "source": source,
            "author": _format_author(row["author_name"], row["author_username"]),
            "title_or_summary": title_or_summary,
            "score": score,
            "sentiment": sentiment,
            "categories": categories,
            "tags": tags,
            "url": url,
            "source_tier": "unverified",
        }
        sort_key = (score, has_summary, event_utc.timestamp(), int(row["raw_event_id"]))
        ranked_candidates.append((sort_key, item))

    ranked_candidates.sort(key=lambda pair: pair[0], reverse=True)
    items = [item for _, item in ranked_candidates[:effective_limit]]

    payload: dict[str, Any] = {
        "ok": True,
        "window": window,
        "count": len(items),
        "items": items,
        "gaps": gaps,
    }
    sanitized, stripped_paths = strip_forbidden_keys(payload)
    if stripped_paths:
        sanitized.setdefault("gaps", []).append(
            f"privacy_leak_keys_stripped: {len(stripped_paths)}"
        )
    return sanitized


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only privacy-isolated overnight signal exporter for FinAgent v3"
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help="Path to FinAgent v3 SQLite DB (default ~/.finagent/finagent_monitor_v3.db)",
    )
    parser.add_argument(
        "--trade-date",
        default=None,
        help="Target trade date YYYY-MM-DD (default Asia/Shanghai today)",
    )
    parser.add_argument(
        "--prev-trade-date",
        default=None,
        help="Previous trade date YYYY-MM-DD (default trade-date minus 1 day)",
    )
    parser.add_argument(
        "--start-cst",
        default=None,
        help="Override window start ISO8601 timestamp (CST if naive)",
    )
    parser.add_argument(
        "--end-cst",
        default=None,
        help="Override window end ISO8601 timestamp (CST if naive)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Maximum items to return (default {DEFAULT_LIMIT})",
    )
    args = parser.parse_args(argv)

    result = export_overnight(
        db_path=args.db,
        trade_date=args.trade_date,
        prev_trade_date=args.prev_trade_date,
        start_cst=args.start_cst,
        end_cst=args.end_cst,
        limit=args.limit,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
