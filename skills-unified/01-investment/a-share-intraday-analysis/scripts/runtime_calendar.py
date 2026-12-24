#!/usr/bin/env python3
"""Annual A-share trading calendar cache and zero-network daily precheck.

Stores year-scoped trading calendar JSON under ~/.local/share/modebot-intraday/
(overridable via MODEBOT_INTRADAY_DIR, strictly outside any Git repository) with
0700 directory and 0600 file permissions written atomically via mkstemp + replace.

Exit codes for --check-today:
  0 - confirmed trading day
  1 - confirmed non-trading day
  2 - calendar unavailable (cache missing/corrupt and refresh failed)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

ENV_RUNTIME_DIR = "MODEBOT_INTRADAY_DIR"
DEFAULT_RUNTIME_DIR = Path.home() / ".local" / "share" / "modebot-intraday"
SHANGHAI = ZoneInfo("Asia/Shanghai")
DEFAULT_HITHINK_TIMEOUT = 18
CLI = "hithink-finance"

_COMPACT_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def _is_inside_git_repo(path: Path) -> bool:
    """Return True if path itself or any ancestor is a Git worktree/repo."""
    resolved = path.expanduser().resolve()
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".git").exists():
            return True
        if (candidate / "skills-unified").is_dir() and (candidate / "CHANGELOG.md").is_file():
            return True
    return False


def resolve_runtime_dir(override: str | Path | None = None, *, env_var: str = ENV_RUNTIME_DIR) -> Path:
    """Resolve private runtime directory and refuse any path inside a Git repo."""
    raw = override if override is not None else os.environ.get(env_var)
    target = Path(raw).expanduser().resolve() if raw else DEFAULT_RUNTIME_DIR.expanduser().resolve()
    if _is_inside_git_repo(target):
        raise ValueError(f"runtime directory must be outside any git repository: {target}")
    return target


def ensure_private_dir(path: Path) -> Path:
    """Create directory with 0700 permissions and enforce private mode."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)
    return path


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text with 0600 permissions using mkstemp + os.replace."""
    ensure_private_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def normalize_date_str(value: Any) -> tuple[str, str] | None:
    """Normalize YYYYMMDD or YYYY-MM-DD into (YYYY-MM-DD, YYYYMMDD)."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    match_compact = _COMPACT_DATE_RE.match(text)
    if match_compact:
        y, m, d = match_compact.groups()
    else:
        match_iso = _ISO_DATE_RE.match(text)
        if not match_iso:
            return None
        y, m, d = match_iso.groups()
    iso = f"{y}-{m}-{d}"
    try:
        dt.date.fromisoformat(iso)
    except ValueError:
        return None
    return iso, f"{y}{m}{d}"


def calendar_cache_path(year: int, runtime_dir: str | Path | None = None) -> Path:
    base = resolve_runtime_dir(runtime_dir)
    return base / f"calendar_{year}.json"


def _default_hithink_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def fetch_calendar_from_hithink(
    *,
    runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> list[str]:
    """Fetch trading calendar dates from hithink-finance CLI."""
    argv = [CLI, "market", "calendar", "--format", "json"]
    run_fn = runner or _default_hithink_runner
    try:
        completed = run_fn(argv, timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"hithink-finance market calendar failed: {exc}") from exc

    envelope: dict[str, Any] | None = None
    for stream in (completed.stdout, completed.stderr):
        if not stream:
            continue
        try:
            parsed = json.loads(stream)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            envelope = parsed
            break

    if envelope is None:
        raise RuntimeError(
            f"hithink-finance market calendar unreadable response (rc={completed.returncode})"
        )
    if envelope.get("ok") is not True:
        err = envelope.get("error")
        raise RuntimeError(f"hithink-finance market calendar error: {str(err)[:160]}")

    items = (envelope.get("data") or {}).get("item")
    if not isinstance(items, list):
        raise RuntimeError("hithink-finance market calendar missing data.item list")

    iso_dates: set[str] = set()
    for row in items:
        raw = row.get("date") if isinstance(row, dict) else row
        normalized = normalize_date_str(raw)
        if normalized:
            iso_dates.add(normalized[0])

    if not iso_dates:
        raise RuntimeError("hithink-finance market calendar returned no valid dates")
    return sorted(iso_dates)


def refresh_calendar(
    year: int | None = None,
    *,
    runtime_dir: str | Path | None = None,
    runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Fetch calendar via hithink-finance and atomically persist calendar_YYYY.json."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    target_year = year if year is not None else current.year
    all_iso = fetch_calendar_from_hithink(runner=runner, timeout=timeout)
    year_prefix = f"{target_year:04d}-"
    year_iso = sorted(d for d in all_iso if d.startswith(year_prefix))

    payload = {
        "schema_version": 2,
        "year": target_year,
        "fetched_at": current.isoformat(timespec="seconds"),
        "source": "hithink-finance",
        "rolling_dates_iso": all_iso,
        "rolling_dates_compact": [d.replace("-", "") for d in all_iso],
        "rolling_count": len(all_iso),
        "dates_iso": year_iso,
        "dates_compact": [d.replace("-", "") for d in year_iso],
        "count": len(year_iso),
    }
    path = calendar_cache_path(target_year, runtime_dir=runtime_dir)
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return {
        "status": "refreshed",
        "year": target_year,
        "count": len(year_iso),
        "rolling_count": len(all_iso),
        "fetched_at": payload["fetched_at"],
        "cache_path": str(path),
    }


def _extract_valid_iso_dates(values: Any) -> set[str]:
    if not isinstance(values, list):
        return set()
    valid: set[str] = set()
    for entry in values:
        normalized = normalize_date_str(entry)
        if normalized:
            valid.add(normalized[0])
    return valid


def _has_rolling_dates(meta: dict[str, Any] | None) -> bool:
    if not isinstance(meta, dict):
        return False
    return bool(_extract_valid_iso_dates(meta.get("rolling_dates_iso")))


def load_cached_calendar(year: int, *, runtime_dir: str | Path | None = None) -> tuple[set[str] | None, dict[str, Any] | None]:
    """Load local calendar_YYYY.json, returning the full rolling date set when available."""
    path = calendar_cache_path(year, runtime_dir=runtime_dir)
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    if not isinstance(data, dict):
        return None, None

    valid_iso: set[str] = set()
    for field in ("rolling_dates_iso", "rolling_dates_compact", "dates_iso", "dates_compact", "dates"):
        valid_iso.update(_extract_valid_iso_dates(data.get(field)))

    if not valid_iso:
        return None, None
    return valid_iso, data


def _needs_cache_refresh(
    day_iso: str,
    dates_set: set[str] | None,
    meta: dict[str, Any] | None,
) -> bool:
    if not dates_set:
        return True
    if not _has_rolling_dates(meta):
        return True
    max_date = max(dates_set)
    fetched_day = str((meta or {}).get("fetched_at") or "")[:10]
    if day_iso > max_date and fetched_day < day_iso:
        return True
    return False


def check_trading_day(
    target_date: dt.date | str | None = None,
    *,
    runtime_dir: str | Path | None = None,
    runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
    allow_refresh: bool = True,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
    now: dt.datetime | None = None,
) -> tuple[int, dict[str, Any]]:
    """Check if target_date (default Asia/Shanghai today) is an A-share trading day.

    Returns (exit_code, report_dict):
      0 -> trading day
      1 -> non-trading day
      2 -> calendar unavailable
    """
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    if target_date is None:
        day = current.date()
    elif isinstance(target_date, dt.date):
        day = target_date
    else:
        normalized = normalize_date_str(target_date)
        if not normalized:
            raise ValueError(f"invalid date: {target_date!r}")
        day = dt.date.fromisoformat(normalized[0])

    year = day.year
    day_iso = day.isoformat()
    cache_path = calendar_cache_path(year, runtime_dir=runtime_dir)
    dates_set, meta = load_cached_calendar(year, runtime_dir=runtime_dir)
    refreshed = False

    if _needs_cache_refresh(day_iso, dates_set, meta):
        if not allow_refresh:
            if dates_set is None:
                return 2, {
                    "date": day_iso,
                    "is_trading_day": None,
                    "status": "calendar_unavailable",
                    "reason": "cache_missing_or_invalid_and_refresh_disabled",
                    "cache_path": str(cache_path),
                    "refreshed": False,
                }
        else:
            try:
                refresh_calendar(year, runtime_dir=runtime_dir, runner=runner, timeout=timeout, now=current)
                refreshed = True
                dates_set, meta = load_cached_calendar(year, runtime_dir=runtime_dir)
            except Exception as exc:
                return 2, {
                    "date": day_iso,
                    "is_trading_day": None,
                    "status": "calendar_unavailable",
                    "reason": str(exc)[:200],
                    "cache_path": str(cache_path),
                    "refreshed": False,
                }

    if dates_set is None:
        return 2, {
            "date": day_iso,
            "is_trading_day": None,
            "status": "calendar_unavailable",
            "reason": f"cache does not contain valid dates for {year}",
            "cache_path": str(cache_path),
            "refreshed": refreshed,
        }

    ordered_dates = sorted(dates_set)
    prior_dates = [d for d in ordered_dates if d < day_iso]
    prev_trade_date = prior_dates[-1] if len(prior_dates) >= 1 else None
    prev2_trade_date = prior_dates[-2] if len(prior_dates) >= 2 else None

    is_trading = day_iso in dates_set
    return (0 if is_trading else 1), {
        "date": day_iso,
        "is_trading_day": is_trading,
        "status": "trading_day" if is_trading else "non_trading_day",
        "prev_trade_date": prev_trade_date,
        "prev2_trade_date": prev2_trade_date,
        "cache_path": str(cache_path),
        "fetched_at": (meta or {}).get("fetched_at"),
        "refreshed": refreshed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A-share annual trading calendar cache & precheck")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--refresh", action="store_true", help="Refresh annual calendar cache via hithink-finance")
    group.add_argument("--check-today", action="store_true", help="Check whether Asia/Shanghai today is a trading day")
    parser.add_argument("--year", type=int, default=None, help="Target year for --refresh")
    parser.add_argument("--date", default=None, help="Override date (YYYY-MM-DD or YYYYMMDD) for --check-today")
    parser.add_argument("--runtime-dir", default=None, help=f"Override runtime dir (default ${ENV_RUNTIME_DIR} or ~/.local/share/modebot-intraday)")
    parser.add_argument("--no-refresh", action="store_true", help="Disable network fallback refresh on --check-today")
    args = parser.parse_args(argv)

    try:
        if args.refresh:
            result = refresh_calendar(year=args.year, runtime_dir=args.runtime_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        code, result = check_trading_day(
            target_date=args.date,
            runtime_dir=args.runtime_dir,
            allow_refresh=not args.no_refresh,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
