#!/usr/bin/env python3
"""Incrementally cache THS concept constituents for the sector-universe directory.

Reads ``catalog_cn_concept.json`` (14-day TTL) and writes
``constituents_<code>.json`` (7-day TTL) using ``_duckdb_lock.run_hithink_cmd``.
Selection is an explicit ``--codes`` list, or the amount-ranked Top N from a
local boards file / loopback boards URL, unioned with an exact-name core list.
Offline tests inject ``cmd_runner``, ``boards_fetcher``, ``sleep_fn`` and ``now_fn``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _duckdb_lock import run_hithink_cmd

SHANGHAI = ZoneInfo("Asia/Shanghai")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CODE_PATTERN = re.compile(r"^[0-9]{6}\.(TI|SH|SZ|BJ)$")
DEFAULT_CACHE_DIR = (
    Path.home() / "Library" / "Caches" / "INVESTRAG" / "quant-stock-selection" / "sector-universe"
)
DEFAULT_BOARDS_URL = "http://127.0.0.1:18975/api/boards?kind=concept"
BOARDS_TIMEOUT_SEC = 5.0
CATALOG_NAME = "catalog_cn_concept.json"
MAX_CONCEPT_CONSTITUENTS = 600

# Exact catalog names verified against real catalog_cn_concept.json (<=600 members). Missing names emit warnings.
CORE_CONCEPT_NAMES: tuple[str, ...] = (
    "网络安全",
    "数据安全",
    "信创",
    "量子科技",
    "商业航天",
    "卫星导航",
    "人形机器人",
    "创新药",
    "算力租赁",
    "东数西算(算力)",
    "共封装光学(CPO)",
    "第三代半导体",
    "存储芯片",
    "先进封装",
    "光刻机",
    "光刻胶",
    "低空经济",
    "固态电池",
    "AI智能体",
)

# Keep in sync with SECTOR_SURGE_NOISE_SUBSTRINGS in runtime_intraday_sentinel.py.
NOISE_NAME_SUBSTRINGS: tuple[str, ...] = (
    "同花顺",
    "融资融券",
    "沪股通",
    "深股通",
    "转融券",
    "富时罗素",
    "标普道琼斯",
    "MSCI",
    "央视",
    "证金",
    "百元股",
    "微盘股",
    "高价股",
    "低价股",
    "破净",
    "亏损股",
    "绩优",
    "ST",
    "新股",
    "次新股",
    "昨日涨停",
    "昨日连板",
    "股权转让",
    "高送转",
    "沪深300",
    "中证500",
    "中证1000",
    "中证2000",
    "上证50",
    "创业板指",
    "科创50",
    "北证50",
    "国企改革",
    "央企",
    "专精特新",
    "中字头",
    "一带一路",
    "西部大开发",
    "粤港澳",
    "大湾区",
    "长三角",
    "京津冀",
    "雄安",
    "自贸区",
    "人民币贬值",
    "预增",
    "预亏",
    "季报",
    "中报",
    "年报",
    "高股息",
    "摘帽",
    "举牌",
    "壳资源",
    "创投",
    "参股",
    "超跌",
    "破发",
    "回购",
    "股权激励",
    "员工持股",
    "机构重仓",
    "基金重仓",
    "社保重仓",
    "QFII",
    "中国AI50",
    "海峡两岸",
    "横琴新区",
    "新疆振兴",
    "共同富裕",
    "自由贸易港",
)


def _default_now() -> dt.datetime:
    return dt.datetime.now(SHANGHAI)


def _default_cmd_runner(*args: str) -> dict[str, Any]:
    return run_hithink_cmd(*args, require_env_file=True)


def _default_boards_fetcher(url: str, timeout: float) -> Any:
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme.lower() not in ("http", "https") or parsed.hostname not in LOOPBACK_HOSTS:
        raise ValueError(f"boards url must use loopback http(s): {url!r}")
    request = urllib.request.Request(url.strip(), headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw.decode("utf-8"))


def _aware_now(now_fn: Callable[[], dt.datetime]) -> dt.datetime:
    current = now_fn()
    if current.tzinfo is None:
        return current.replace(tzinfo=SHANGHAI)
    return current.astimezone(SHANGHAI)


def _write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _read_json_any(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError, TypeError):
        return None


def _read_json(path: Path) -> dict[str, Any] | None:
    value = _read_json_any(path)
    return value if isinstance(value, dict) else None


def _fresh_payload(path: Path, ttl_days: int, today: dt.date) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    value = _read_json(path)
    items = value.get("items") if value is not None else None
    if value is None or value.get("schema_version") != 1 or not isinstance(items, list) or len(items) == 0:
        return None
    fetched_raw = value.get("fetched_at")
    if not isinstance(fetched_raw, str):
        return None
    try:
        fetched = dt.datetime.fromisoformat(fetched_raw)
    except ValueError:
        return None
    fetched_date = fetched.astimezone(SHANGHAI).date() if fetched.tzinfo is not None else fetched.date()
    age = (today - fetched_date).days
    if 0 <= age <= ttl_days:
        return value
    return None


def is_noise_concept_name(name: str) -> bool:
    """Return True if concept name matches shared broad-basket/style/regional noise rules."""
    folded = name.casefold()
    for needle in NOISE_NAME_SUBSTRINGS:
        if needle.isascii() and needle.isalpha():
            if re.search(rf"(?<![A-Za-z]){re.escape(needle)}(?![A-Za-z])", name, re.IGNORECASE):
                return True
        elif needle.casefold() in folded:
            return True
    return False


_is_noise_name = is_noise_concept_name


def _finite_amount(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def _items_of(result: Any) -> list[Any] | None:
    if not isinstance(result, dict):
        return None
    data = result.get("data")
    if isinstance(data, dict) and isinstance(data.get("item"), list):
        return data["item"]
    if isinstance(result.get("items"), list):
        return result["items"]
    return None


def _catalog_name_index(payload: dict[str, Any] | None) -> dict[str, str]:
    """Map exact concept name → thscode. First valid code wins."""
    found: dict[str, str] = {}
    if not isinstance(payload, dict):
        return found
    items = payload.get("items")
    if not isinstance(items, list):
        return found
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        code = item.get("thscode") or item.get("code") or item.get("index_code")
        if not isinstance(name, str) or not isinstance(code, str):
            continue
        cleaned_name = name.strip()
        cleaned_code = code.strip().upper()
        if not cleaned_name or cleaned_name in found:
            continue
        if CODE_PATTERN.fullmatch(cleaned_code):
            found[cleaned_name] = cleaned_code
    return found


def _core_codes(catalog: dict[str, Any] | None, warnings: list[str] | None = None) -> list[str]:
    index = _catalog_name_index(catalog)
    codes: list[str] = []
    seen: set[str] = set()
    for name in CORE_CONCEPT_NAMES:
        code = index.get(name)
        if not code:
            if warnings is not None:
                warnings.append(f"core_concept_not_in_catalog:{name}")
            continue
        if code not in seen and not _is_noise_name(name):
            seen.add(code)
            codes.append(code)
    return codes


def _parse_codes(raw: str) -> list[str]:
    seen: set[str] = set()
    parsed: list[str] = []
    for part in raw.split(","):
        code = part.strip().upper()
        if not code:
            continue
        if not CODE_PATTERN.fullmatch(code):
            raise ValueError(f"invalid concept code: {part.strip()!r}")
        if code not in seen:
            seen.add(code)
            parsed.append(code)
    if not parsed:
        raise ValueError("--codes provided but no concept codes found")
    return parsed


def _boards_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        rows = payload.get("rows")
    elif isinstance(payload, list):
        rows = payload
    else:
        return []
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _top_board_codes(payload: Any, top_n: int) -> list[str]:
    ranked: list[tuple[float, str]] = []
    seen: set[str] = set()
    for row in _boards_rows(payload):
        name = str(row.get("name") or "").strip()
        code_raw = row.get("code") or row.get("thscode")
        if not isinstance(code_raw, str):
            continue
        code = code_raw.strip().upper()
        amount = _finite_amount(row.get("amount"))
        if not name or not CODE_PATTERN.fullmatch(code) or amount is None or _is_noise_name(name):
            continue
        if code in seen:
            continue
        seen.add(code)
        ranked.append((amount, code))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    if top_n <= 0:
        return []
    return [code for _amount, code in ranked[:top_n]]


def _normalize_constituents(items: list[Any]) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in items:
        if not isinstance(row, dict):
            continue
        raw_code = row.get("thscode") or row.get("code")
        raw_name = row.get("name")
        if not isinstance(raw_code, str) or not isinstance(raw_name, str):
            continue
        stock = raw_code.strip().upper()
        name = raw_name.strip()
        if not stock or not name or stock in seen:
            continue
        seen.add(stock)
        normalized.append({"code": stock, "name": name})
    return normalized


def sync_concept_constituents(
    *,
    cache_dir: Path,
    codes: list[str] | None = None,
    boards_json: Path | None = None,
    boards_url: str = DEFAULT_BOARDS_URL,
    top_n: int = 60,
    ttl_days: int = 7,
    catalog_ttl_days: int = 14,
    refresh: bool = False,
    refresh_catalog: bool = False,
    sleep_sec: float = 0.2,
    dry_run: bool = False,
    cmd_runner: Callable[..., dict[str, Any]] | None = None,
    boards_fetcher: Callable[[str, float], Any] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    now_fn: Callable[[], dt.datetime] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Sync selected concept constituent files. Returns (exit_code, summary)."""
    runner = cmd_runner or _default_cmd_runner
    fetch_boards = boards_fetcher or _default_boards_fetcher
    sleeper = sleep_fn or time.sleep
    now = _aware_now(now_fn or _default_now)
    today = now.date()
    warnings: list[str] = []
    cache_dir = cache_dir.expanduser()
    catalog_path = cache_dir / CATALOG_NAME
    catalog_refreshed = False

    catalog = _fresh_payload(catalog_path, catalog_ttl_days, today)
    need_catalog = refresh_catalog or catalog is None
    if need_catalog and not dry_run:
        try:
            result = runner("index", "catalog", "--tag", "cn_concept")
            items = _items_of(result)
            if not items:
                raise RuntimeError("index catalog cn_concept returned no items")
            catalog = {
                "schema_version": 1,
                "kind": "catalog",
                "category": "cn_concept",
                "source": "hithink-finance index.catalog",
                "fetched_at": now.isoformat(timespec="seconds"),
                "items": items,
            }
            _write_json_atomic(catalog_path, catalog)
            catalog_refreshed = True
        except Exception as exc:
            warnings.append(f"catalog_refresh_failed:{type(exc).__name__}")
            catalog = _read_json(catalog_path)
    elif need_catalog and dry_run:
        warnings.append("dry_run_skip_catalog_refresh")
        catalog = _read_json(catalog_path) or catalog

    if codes is not None:
        selected = list(codes)
    else:
        board_codes: list[str] = []
        boards_payload: Any = None
        if boards_json is not None:
            boards_payload = _read_json_any(boards_json)
            if boards_payload is None:
                warnings.append(f"boards_json_unreadable:{boards_json.name}")
            else:
                board_codes = _top_board_codes(boards_payload, top_n)
        else:
            try:
                boards_payload = fetch_boards(boards_url, BOARDS_TIMEOUT_SEC)
                board_codes = _top_board_codes(boards_payload, top_n)
            except json.JSONDecodeError:
                warnings.append("boards_unavailable")
                board_codes = []
            except ValueError:
                raise
            except Exception:
                warnings.append("boards_unavailable")
                board_codes = []
        selected = list(board_codes)
        seen = set(selected)
        for code in _core_codes(catalog, warnings):
            if code not in seen:
                selected.append(code)
                seen.add(code)
        if selected and not board_codes and boards_json is None and codes is None and any(
            item == "boards_unavailable" for item in warnings
        ):
            warnings.append("degraded_to_core_whitelist")

    if not selected:
        warnings.append("no_concepts_selected")

    fetched_count = 0
    skipped_fresh_count = 0
    failed: list[str] = []
    oversized_codes: list[str] = []
    to_fetch: list[str] = []
    for code in selected:
        path = cache_dir / f"constituents_{code.replace('.', '_')}.json"
        cached = None if refresh else _fresh_payload(path, ttl_days, today)
        if cached is not None and str(cached.get("index_code") or "").strip().upper() == code:
            skipped_fresh_count += 1
            continue
        to_fetch.append(code)

    planned_codes = list(to_fetch) if dry_run else []
    if not dry_run:
        for idx, code in enumerate(to_fetch):
            path = cache_dir / f"constituents_{code.replace('.', '_')}.json"
            try:
                result = runner("index", "constituents", "--thscode", code)
                items = _items_of(result)
                if items is None:
                    raise RuntimeError(f"index constituents {code} returned invalid items")
                normalized = _normalize_constituents(items)
                if not normalized:
                    failed.append(code)
                    warnings.append(f"empty_constituents:{code}")
                else:
                    payload = {
                        "schema_version": 1,
                        "kind": "constituents",
                        "index_code": code,
                        "source": "hithink-finance index.constituents",
                        "fetched_at": now.isoformat(timespec="seconds"),
                        "items": normalized,
                    }
                    _write_json_atomic(path, payload)
                    fetched_count += 1
                    if len(normalized) > MAX_CONCEPT_CONSTITUENTS:
                        oversized_codes.append(code)
            except Exception as exc:
                failed.append(code)
                warnings.append(f"constituents_failed:{code}:{type(exc).__name__}")
            if sleep_sec > 0 and idx + 1 < len(to_fetch):
                sleeper(sleep_sec)

    summary = {
        "selected_count": len(selected),
        "fetched_count": fetched_count,
        "skipped_fresh_count": skipped_fresh_count,
        "failed_count": len(failed),
        "failed": failed,
        "oversized_count": len(oversized_codes),
        "oversized_codes": oversized_codes,
        "planned_codes": planned_codes,
        "warnings": warnings,
        "catalog_refreshed": catalog_refreshed,
        "cache_dir": str(cache_dir),
        "dry_run": dry_run,
    }
    exit_code = 0
    fatal_empty = not selected and any(
        w == "boards_unavailable" or w.startswith(("catalog_refresh_failed:", "boards_json_unreadable:"))
        for w in warnings
    )
    if not dry_run and ((selected and fetched_count == 0 and skipped_fresh_count == 0) or fatal_empty):
        exit_code = 1
    return exit_code, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Incrementally cache THS concept constituents")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--codes", default=None, help="Comma-separated thscodes; skips boards ranking")
    parser.add_argument("--boards-json", type=Path, default=None)
    parser.add_argument("--boards-url", default=DEFAULT_BOARDS_URL)
    parser.add_argument("--top-n", type=int, default=60)
    parser.add_argument("--ttl-days", type=int, default=7)
    parser.add_argument("--catalog-ttl-days", type=int, default=14)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--refresh-catalog", action="store_true")
    parser.add_argument("--sleep-sec", type=float, default=0.2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if (
        args.top_n < 0
        or args.ttl_days < 0
        or args.catalog_ttl_days < 0
        or not math.isfinite(args.sleep_sec)
        or args.sleep_sec < 0
    ):
        print("ttl, top-n and sleep-sec must be non-negative finite numbers", file=sys.stderr)
        return 2
    try:
        codes = _parse_codes(args.codes) if args.codes is not None else None
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        code, summary = sync_concept_constituents(
            cache_dir=args.cache_dir,
            codes=codes,
            boards_json=args.boards_json,
            boards_url=args.boards_url,
            top_n=args.top_n,
            ttl_days=args.ttl_days,
            catalog_ttl_days=args.catalog_ttl_days,
            refresh=args.refresh,
            refresh_catalog=args.refresh_catalog,
            sleep_sec=args.sleep_sec,
            dry_run=args.dry_run,
            now_fn=_default_now,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"concept constituent sync failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
