#!/usr/bin/env python3
"""Read-only counter-trend theme radar for the 20:00 review and 09:26 auction read.

Pure stdlib. Never writes a database, sentinel state, or portfolio file.
Missing inputs become unverified_gaps instead of a crash.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
import unicodedata
import urllib.parse
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
ENV_INTRADAY_DIR = "MODEBOT_INTRADAY_DIR"
DEFAULT_INTRADAY_DIR = Path.home() / ".local" / "share" / "modebot-intraday"
DEFAULT_FINAGENT_DB = Path.home() / ".finagent" / "finagent_monitor_v3.db"

DECLINER_WEAK_PCT = 55.0
OUTPERFORM_MEDIAN_PP = 1.5
CONCEPT_TOP_N = 10
LIMIT_UP_RANK_TOP = 2
SPACE_DRAGON_BOARDS = 3
TODAY_LIMIT_UP_MIN = 3
MIN_INDEPENDENT_SOURCES = 2
CATALYST_WINDOW_HOURS = 48
MAX_FINAGENT_ROWS = 5000

FILTER_NOTE = (
    "跳过 90 行业 MA20 滞后门禁。筛选落地须剔除封死一字板与低流动性标的，再选可买入中军与 20cm 弹性票。"
)

DEFAULT_THEME_KEYWORDS: dict[str, list[str]] = {
    "商业航天": ["商业航天", "卫星互联网", "火箭"],
    "机器人": ["机器人", "人形机器人", "减速器"],
    "创新药": ["创新药", "CXO"],
    "半导体": ["半导体", "芯片", "光刻"],
    "算力": ["算力", "CPO", "光模块"],
    "低空经济": ["低空经济", "eVTOL", "低空"],
}


def _load_json(path: Path | None) -> Any:
    if path is None or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def _norm_text(value: Any) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).strip()


def _is_st_name(name: str, explicit: Any) -> bool:
    if explicit is True:
        return True
    folded = _norm_text(name).upper().replace(" ", "")
    return "ST" in folded


def _parse_dt(value: Any) -> dt.datetime | None:
    raw = _norm_text(value)
    if not raw:
        return None
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(raw)
    except ValueError:
        try:
            parsed = dt.datetime.combine(dt.date.fromisoformat(raw[:10]), dt.time(15, 0))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI)
    return parsed.astimezone(SHANGHAI)


def _walk_lists(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(payload, list):
        found.extend(item for item in payload if isinstance(item, dict))
        return found
    if not isinstance(payload, dict):
        return found
    for key in keys:
        value = payload.get(key)
        if isinstance(value, list):
            found.extend(item for item in value if isinstance(item, dict))
        elif isinstance(value, dict):
            found.extend(_walk_lists(value, keys))
    for nested_key in ("data", "pools", "concept", "boards"):
        nested = payload.get(nested_key)
        if isinstance(nested, (dict, list)) and nested_key not in keys:
            found.extend(_walk_lists(nested, keys))
    return found


def _board_rows(payload: Any) -> list[dict[str, Any]]:
    rows = _walk_lists(payload, ("rows", "boards", "top", "items"))
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        name = _norm_text(row.get("name") or row.get("board") or row.get("concept"))
        if not name or name in seen:
            continue
        pct = _as_float(row.get("change_pct") if "change_pct" in row else row.get("pct"))
        if pct is None:
            pct = _as_float(row.get("price_change_ratio_pct"))
        seen.add(name)
        cleaned.append({"name": name, "pct": pct})
    return cleaned


def _pool_members(payload: Any) -> list[dict[str, Any]]:
    rows = _walk_lists(payload, ("ex_st_new_limit_up", "limit_up", "members", "items"))
    members: list[dict[str, Any]] = []
    for row in rows:
        code = _norm_text(row.get("thscode") or row.get("code"))
        if not code:
            continue
        boards = _as_float(row.get("continue_day_cnt") if "continue_day_cnt" in row else row.get("board_count"))
        if boards is None:
            boards = _as_float(row.get("consecutive"))
        members.append({
            "code": code,
            "name": _norm_text(row.get("name")),
            "is_st": _is_st_name(str(row.get("name") or ""), row.get("is_st")),
            "is_new": row.get("is_new") is True,
            "boards": int(boards) if boards is not None else 1,
            "one_word": row.get("one_word_limit") is True or row.get("sealed_one_word") is True,
            "themes": _member_themes(row),
        })
    return members


def _member_themes(row: dict[str, Any]) -> list[str]:
    themes: list[str] = []
    for key in ("theme", "concept", "board", "reason", "industry"):
        text = _norm_text(row.get(key))
        if text:
            themes.append(text)
    tags = row.get("tags") or row.get("concepts")
    if isinstance(tags, list):
        themes.extend(_norm_text(item) for item in tags if _norm_text(item))
    elif isinstance(tags, str) and _norm_text(tags):
        themes.extend(part for part in (_norm_text(p) for p in tags.split(",")) if part)
    return list(dict.fromkeys(themes))


def _announcements(*payloads: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for payload in payloads:
        found.extend(_walk_lists(payload, ("announcements", "clarifications")))
        if isinstance(payload, dict) and payload.get("clarification_no_revenue") is True:
            found.append(payload)
    return found


def _keyword_map(override: Any) -> dict[str, list[str]]:
    merged = {name: list(words) for name, words in DEFAULT_THEME_KEYWORDS.items()}
    raw = override
    if isinstance(raw, dict) and isinstance(raw.get("themes"), dict):
        raw = raw["themes"]
    if isinstance(raw, dict):
        for name, words in raw.items():
            label = _norm_text(name)
            if not label:
                continue
            if isinstance(words, list):
                merged[label] = [w for w in (_norm_text(item) for item in words) if w]
            elif isinstance(words, str) and _norm_text(words):
                merged[label] = [_norm_text(words)]
    return merged


def _match_themes(text: str, keywords: dict[str, list[str]]) -> list[str]:
    folded = _norm_text(text)
    if not folded:
        return []
    hits = [name for name, words in keywords.items() if any(word and word in folded for word in words)]
    return hits


def _market_context(payload: Any) -> dict[str, Any]:
    source = payload if isinstance(payload, dict) else {}
    if isinstance(source.get("market"), dict):
        source = {**source, **source["market"]}
    breadth = source.get("market_breadth") if isinstance(source.get("market_breadth"), dict) else {}
    decliner = _as_float(source.get("decliner_share_pct"))
    if decliner is None:
        decliner = _as_float(breadth.get("decliner_share_pct"))
    median = _as_float(source.get("median_pct"))
    if median is None:
        median = _as_float(source.get("median_daily_return_pct"))
    if median is None:
        median = _as_float(breadth.get("median_daily_return_pct"))
    light = _norm_text(source.get("market_light") or breadth.get("market_light")).lower() or None
    weak = bool(
        (decliner is not None and decliner >= DECLINER_WEAK_PCT)
        or (median is not None and median < 0)
        or light in ("red", "yellow", "yellow_intraday_repair")
    )
    return {
        "weak": weak,
        "decliner_share_pct": decliner,
        "median_pct": median,
        "market_light": light,
        "present": any(value is not None for value in (decliner, median, light)),
    }


def _event_text(row: dict[str, Any]) -> str:
    parts = [row.get("text"), row.get("canonical_text")]
    raw = row.get("raw_json")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            parts.extend(parsed.get(key) for key in ("text", "full_text", "body", "title"))
        else:
            parts.append(raw)
    elif isinstance(raw, dict):
        parts.extend(raw.get(key) for key in ("text", "full_text", "body", "title"))
    return "\n".join(_norm_text(part) for part in parts if _norm_text(part))


def _independent_count(events: list[dict[str, str]]) -> int:
    seen_authors: set[str] = set()
    seen_hashes: set[str] = set()
    count = 0
    for event in events:
        author = event.get("author") or ""
        digest = hashlib.sha256(_norm_text(event.get("text")).encode("utf-8")).hexdigest()
        if author in seen_authors or digest in seen_hashes:
            seen_authors.add(author)
            seen_hashes.add(digest)
            continue
        seen_authors.add(author)
        seen_hashes.add(digest)
        count += 1
    return count


def _open_readonly(path: Path) -> sqlite3.Connection:
    encoded = urllib.parse.quote(str(path.resolve()), safe="/:")
    uri = f"file:{encoded}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=2.0)


def _load_finagent_events(path: Path | None, *, start: dt.datetime, end: dt.datetime) -> tuple[list[dict[str, str]], str | None]:
    if path is None:
        return [], None
    if not path.is_file():
        return [], "finagent_unavailable"
    try:
        conn = _open_readonly(path)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return [], "finagent_unavailable"
    try:
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "raw_events" not in tables:
            return [], "finagent_unavailable"
        columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(raw_events)")}
        wanted = ["source", "source_post_id", "author_username", "author_name", "created_at", "fetched_at", "raw_json"]
        select = [name for name in wanted if name in columns]
        if "raw_json" not in select:
            return [], "finagent_unavailable"
        rows = conn.execute(
            f"SELECT {', '.join(select)} FROM raw_events ORDER BY id DESC LIMIT {int(MAX_FINAGENT_ROWS)}"
        ).fetchall()
    except sqlite3.Error:
        return [], "finagent_unavailable"
    finally:
        conn.close()
    events: list[dict[str, str]] = []
    for row in rows:
        rec = {key: row[key] for key in row.keys()}
        when = _parse_dt(rec.get("created_at")) or _parse_dt(rec.get("fetched_at"))
        if when is None or when < start or when > end:
            continue
        author = _norm_text(rec.get("author_username") or rec.get("author_name"))
        if not author:
            author = "anon:" + _norm_text(rec.get("source")) + ":" + _norm_text(rec.get("source_post_id"))
        events.append({"author": author, "text": _event_text(rec)})
    return events, None


def _external_events(payload: Any, *, start: dt.datetime, end: dt.datetime) -> list[dict[str, str]]:
    rows = payload if isinstance(payload, list) else []
    if isinstance(payload, dict):
        rows = payload.get("events") if isinstance(payload.get("events"), list) else []
    events: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        when = _parse_dt(row.get("created_at") or row.get("ts"))
        if when is not None and (when < start or when > end):
            continue
        author = _norm_text(row.get("author") or row.get("author_username") or row.get("source"))
        text = _event_text(row)
        if not text:
            continue
        if not author:
            author = "anon:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        events.append({"author": author, "text": text})
    return events


def _theme_bucket() -> dict[str, Any]:
    return {
        "pct": None,
        "rank": None,
        "limit_ups": [],
        "prev_limit_ups": [],
    }


def _assign_members(bucket: dict[str, Any], members: list[dict[str, Any]], *, today: bool, keywords: dict[str, list[str]]) -> None:
    key = "limit_ups" if today else "prev_limit_ups"
    for member in members:
        if member["is_st"] or member["is_new"]:
            continue
        labels = list(member["themes"])
        blob = " ".join([member["name"], *labels])
        labels.extend(name for name in _match_themes(blob, keywords) if name not in labels)
        for label in dict.fromkeys(labels):
            bucket.setdefault(label, _theme_bucket())
            bucket[label][key].append(member)


def _resilience(theme: str, notes: list[dict[str, Any]]) -> tuple[bool, bool]:
    """Return (flag, next_day_missing)."""
    flagged = False
    missing = False
    for note in notes:
        labels = {_norm_text(note.get("theme")), _norm_text(note.get("concept")), _norm_text(note.get("board"))}
        labels.discard("")
        if theme not in labels and _norm_text(note.get("name")) != theme:
            continue
        if note.get("clarification_no_revenue") is not True:
            continue
        next_limit_up = note.get("next_limit_up")
        if next_limit_up is None:
            next_limit_up = note.get("next_day_limit_up")
        next_pct = _as_float(note.get("next_pct") if "next_pct" in note else note.get("next_day_pct"))
        opened_down = note.get("next_open_limit_down")
        if opened_down is None:
            opened_down = note.get("next_day_limit_down_open")
        if next_limit_up is None and next_pct is None and opened_down is None:
            missing = True
            continue
        held = opened_down is not True and (next_limit_up is True or (next_pct is not None and next_pct > 0))
        flagged = flagged or held
    return flagged, missing


def evaluate(
    *,
    as_of: str,
    pools: Any = None,
    prev_pools: Any = None,
    boards: Any = None,
    market: Any = None,
    events: list[dict[str, str]] | None = None,
    theme_keywords: Any = None,
    finagent_gap: str | None = None,
) -> dict[str, Any]:
    keywords = _keyword_map(theme_keywords)
    context = _market_context(market)
    gaps: list[str] = []
    if not context["present"]:
        gaps.append("market_context_missing")
    if finagent_gap:
        gaps.append(finagent_gap)
    if pools is None:
        gaps.append("pools_unavailable")
    if boards is None:
        gaps.append("boards_unavailable")

    board_rows = _board_rows(boards)
    ranked = sorted(
        [row for row in board_rows if row["pct"] is not None],
        key=lambda row: (-float(row["pct"]), row["name"]),
    )
    rank_of = {row["name"]: idx + 1 for idx, row in enumerate(ranked)}
    buckets: dict[str, dict[str, Any]] = {}
    for row in board_rows:
        buckets.setdefault(row["name"], _theme_bucket())
        buckets[row["name"]]["pct"] = row["pct"]
        buckets[row["name"]]["rank"] = rank_of.get(row["name"])
    _assign_members(buckets, _pool_members(pools), today=True, keywords=keywords)
    _assign_members(buckets, _pool_members(prev_pools), today=False, keywords=keywords)

    today_counts = {
        name: sum(1 for item in bucket["limit_ups"])
        for name, bucket in buckets.items()
    }
    positive_counts = {name: count for name, count in today_counts.items() if count > 0}
    ordered_counts = sorted(positive_counts.items(), key=lambda item: (-item[1], item[0]))
    limit_rank = {name: idx + 1 for idx, (name, _) in enumerate(ordered_counts)}
    notes = _announcements(pools, prev_pools, boards, market)
    event_rows = events or []
    leaders: list[dict[str, Any]] = []
    watch: list[dict[str, Any]] = []
    resilience_missing = False

    for name in sorted(buckets):
        bucket = buckets[name]
        median = context["median_pct"]
        pct = bucket["pct"]
        strength = bool(context["weak"]) and (
            (bucket["rank"] is not None and bucket["rank"] <= CONCEPT_TOP_N)
            or (
                pct is not None
                and median is not None
                and pct > 0
                and pct - median >= OUTPERFORM_MEDIAN_PP
            )
            or (limit_rank.get(name) is not None and limit_rank[name] <= LIMIT_UP_RANK_TOP)
        )
        prev_sizes = {
            theme: len(info["prev_limit_ups"])
            for theme, info in buckets.items()
            if info["prev_limit_ups"]
        }
        prev_order = sorted(prev_sizes.items(), key=lambda item: (-item[1], item[0]))
        prev_top = {theme for theme, _ in prev_order[:LIMIT_UP_RANK_TOP]}
        if context["weak"] and name in prev_top:
            strength = True
        max_boards = 0
        for item in [*bucket["limit_ups"], *bucket["prev_limit_ups"]]:
            max_boards = max(max_boards, int(item["boards"]))
        ladder = max_boards >= SPACE_DRAGON_BOARDS or len(bucket["limit_ups"]) >= TODAY_LIMIT_UP_MIN
        words = keywords.get(name) or [name]
        matched = [
            row for row in event_rows
            if any(word and word in _norm_text(row["text"]) for word in words)
        ]
        unique_sources = _independent_count(matched)
        catalyst = unique_sources >= MIN_INDEPENDENT_SOURCES
        if finagent_gap and not event_rows:
            catalyst = False
        resilient, missing_next = _resilience(name, notes)
        resilience_missing = resilience_missing or missing_next
        facts = {
            "weak_market_relative_strength": {
                "pass": strength,
                "board_rank": bucket["rank"],
                "pct": pct,
                "median_pct": median,
                "limit_up_rank": limit_rank.get(name),
                "market_weak": context["weak"],
            },
            "ladder_or_space_dragon": {
                "pass": ladder,
                "non_st_limit_up_today": len(bucket["limit_ups"]),
                "max_consecutive_boards": max_boards,
            },
            "independent_catalyst_density": {
                "pass": catalyst,
                "unique_sources": unique_sources,
                "window_hours": CATALYST_WINDOW_HOURS,
            },
        }
        hits = sum(1 for item in facts.values() if item["pass"])
        record = {
            "theme": name,
            "hits": hits,
            "conditions": facts,
            "announcement_resilience_flag": resilient,
            "non_st_limit_up_codes": [item["code"] for item in bucket["limit_ups"]],
        }
        if hits == 3:
            leaders.append(record)
        elif hits == 2:
            watch.append(record)

    if resilience_missing:
        gaps.append("announcement_next_day_unverified")
    leaders.sort(key=lambda item: item["theme"])
    watch.sort(key=lambda item: item["theme"])
    return {
        "as_of": as_of,
        "market_weak_context": {
            "weak": context["weak"],
            "decliner_share_pct": context["decliner_share_pct"],
            "median_pct": context["median_pct"],
            "market_light": context["market_light"],
        },
        "counter_trend_leaders": leaders,
        "watchlist_2of3": watch,
        "unverified_gaps": list(dict.fromkeys(gaps)),
        "candidates_filter_note": FILTER_NOTE,
        "announcement_resilience_flag": any(item["announcement_resilience_flag"] for item in [*leaders, *watch]),
    }


def _previous_pools_path(intraday_dir: Path, as_of: dt.date) -> Path | None:
    if not intraday_dir.is_dir():
        return None
    best: tuple[str, Path] | None = None
    for path in intraday_dir.glob("pools_*.json"):
        stamp = path.stem.removeprefix("pools_")
        try:
            day = dt.date.fromisoformat(stamp)
        except ValueError:
            continue
        if day < as_of and (best is None or stamp > best[0]):
            best = (stamp, path)
    return None if best is None else best[1]


def run_radar(
    *,
    as_of: str,
    intraday_dir: Path | None = None,
    pools_path: Path | None = None,
    prev_pools_path: Path | None = None,
    boards_path: Path | None = None,
    market_path: Path | None = None,
    finagent_db: Path | None = None,
    events_path: Path | None = None,
    theme_keywords_path: Path | None = None,
) -> dict[str, Any]:
    day = dt.date.fromisoformat(as_of)
    root = intraday_dir
    if pools_path is None and root is not None:
        candidate = root / f"pools_{as_of}.json"
        pools_path = candidate if candidate.is_file() else None
    if prev_pools_path is None and root is not None:
        prev_pools_path = _previous_pools_path(root, day)
    end = dt.datetime.combine(day, dt.time(15, 0), tzinfo=SHANGHAI)
    start = end - dt.timedelta(hours=CATALYST_WINDOW_HOURS)
    db_events, gap = _load_finagent_events(finagent_db, start=start, end=end)
    file_events = _external_events(_load_json(events_path), start=start, end=end)
    return evaluate(
        as_of=as_of,
        pools=_load_json(pools_path),
        prev_pools=_load_json(prev_pools_path),
        boards=_load_json(boards_path),
        market=_load_json(market_path),
        events=[*db_events, *file_events],
        theme_keywords=_load_json(theme_keywords_path),
        finagent_gap=gap,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only weak-market counter-trend theme radar")
    parser.add_argument("--as-of", default=None, help="YYYY-MM-DD; default is today in Asia/Shanghai")
    parser.add_argument("--intraday-dir", type=Path, default=None)
    parser.add_argument("--pools-json", type=Path, default=None)
    parser.add_argument("--prev-pools-json", type=Path, default=None)
    parser.add_argument("--boards-json", type=Path, default=None)
    parser.add_argument("--market-json", type=Path, default=None)
    parser.add_argument("--finagent-db", type=Path, default=None)
    parser.add_argument("--events-json", type=Path, default=None)
    parser.add_argument("--theme-keywords-json", type=Path, default=None)
    parser.add_argument("--skip-default-finagent", action="store_true")
    args = parser.parse_args(argv)
    as_of = args.as_of or dt.datetime.now(SHANGHAI).date().isoformat()
    try:
        dt.date.fromisoformat(as_of)
    except ValueError:
        print("as_of must be YYYY-MM-DD", file=sys.stderr)
        return 2
    intraday = args.intraday_dir
    if intraday is None and not args.pools_json:
        env_dir = os.environ.get(ENV_INTRADAY_DIR)
        intraday = Path(env_dir).expanduser() if env_dir else DEFAULT_INTRADAY_DIR
    finagent = args.finagent_db
    if finagent is None and args.events_json is None and not args.skip_default_finagent:
        finagent = DEFAULT_FINAGENT_DB
    try:
        report = run_radar(
            as_of=as_of,
            intraday_dir=intraday,
            pools_path=args.pools_json,
            prev_pools_path=args.prev_pools_json,
            boards_path=args.boards_json,
            market_path=args.market_json,
            finagent_db=finagent,
            events_path=args.events_json,
            theme_keywords_path=args.theme_keywords_json,
        )
    except OSError as exc:
        print(f"counter-trend radar failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
