#!/usr/bin/env python3
"""Close-only MarketRegimeContract engine for A-share post-close state & style analysis.

Strictly public-only (never touches private portfolio databases, accounts, costs, or PnL).
Computes and persists `regime_context_YYYY-MM-DD.json` under ~/.local/share/modebot-intraday/
(overridable via --runtime-dir / MODEBOT_INTRADAY_DIR, strictly outside any Git repo) with
0700/0600 permissions, atomic writes, and fail-closed `scan_privacy` gating.

Architecture (calibrated on Stage B-0 empirical baselines):
  1. Offline serial index history cache (<runtime_dir>/index_history_cache/<CODE>.json)
     covering 8 style/broad indices, 100% compatible with runtime_research_ledger.py.
  2. Local DuckDB `v_daily_qfq` close breadth & detrended volume/SC-BJ flow metrics via
     `runtime_duckdb_lock.py` (~/.cache/hithink-finance-db.lock), zero absolute count thresholds.
  3. Converged style regime:
       * Primary Axis 1 (Size): 20d `000300.SH - 000852.SH` -> large_cap / balanced / mid_small_cap
       * Primary Axis 2 (Growth vs Dividend): 20d `0.5*(399006.SZ+000688.SH) - 000015.SH`
         -> growth_tech / balanced / dividend_defense (with May-Jul ex-dividend context note)
       * Independent Risk Flag (Micro-cap liquidity): 20d `883417.TI - 883418.TI`
         -> microcap_stampede_risk / normal / microcap_overheat
       * Stateless anti-whipsaw: EMA_3d(spread_20d) vs strict <= t-1 trailing-500d rolling
         P25/P75 (<250d falls back to static_calibrated_baseline with recalibration_due),
         plus zero-lag extreme bypass on (raw_20d beyond P10/P90) OR (same-direction
         dual-horizon resonance: raw_20d beyond P25/P75 AND raw_5d beyond P10/P90).
       * Never uses P50 midline exit.
  4. Orthogonal read-only `market_tags` (never collides with `market_light` or `sector_stage`).
  5. Zero cross-caliber mainline rotation summary from sector-heatmap `/api/rotation/daily`
     and `/api/rotation/quadrant` (explicitly bypassing 60d-dependent `/api/rotation/observations`),
     with optional separate `ths_industry_l2_90` MA20 panel block.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo

from runtime_calendar import (
    DEFAULT_HITHINK_TIMEOUT,
    atomic_write_text,
    check_trading_day,
    ensure_private_dir,
    resolve_runtime_dir,
)
from runtime_duckdb_lock import (
    query_hithink_duckdb_json,
    run_hithink_command,
)
from runtime_feishu_deliver import scan_privacy

SHANGHAI = ZoneInfo("Asia/Shanghai")
CLI = "hithink-finance"
SCHEMA_VERSION = 1
APPLICABLE_SESSION = "close_only"
SURVIVORSHIP_NOTE = (
    "本地 DuckDB v_daily_qfq 仅含当前在市股票，不含历史退市股，"
    "历史下跌占比与极端跌超5%占比尾部略偏保守。"
)
RECALIBRATION_DUE = "2027-03-31"
DIVIDEND_EX_SEASON_MONTHS = frozenset({5, 6, 7})
DIVIDEND_EX_SEASON_NOTE = (
    "5–7月为上证红利(000015.SH)集中除息季，价格指数相对全收益约存在 "
    "0.8–1.2 pp/20d 机械除息拖累（不足 20d 价差标准差 0.1σ），判读成长/红利强弱时请结合该背景。"
)

DEFAULT_SECTOR_HEATMAP_URL = "http://127.0.0.1:18975"
DEFAULT_HTTP_TIMEOUT = 15.0
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
UA_HEADERS = {"User-Agent": "Mozilla/5.0"}

INDEX_HISTORY_CACHE_DIRNAME = "index_history_cache"
ROLLING_WINDOW_DAYS = 500
MIN_DYNAMIC_HISTORY_DAYS = 250
EMA_SPAN = 3
INDEX_LOOKBACK_CALENDAR_DAYS = 820
INCREMENTAL_OVERLAP_DAYS = 7
MIN_VALID_BREADTH_STOCKS = 4000
MIN_PANEL_MEMBER_COVERAGE = 0.80
MIN_YESTERDAY_LU_MATCH_RATIO = 0.80

# 7 core indices driving primary style axes + microcap risk; 899050.BJ is auxiliary (isolated from core failure).
CORE_STYLE_INDICES: tuple[tuple[str, str], ...] = (
    ("883417.TI", "大盘"),
    ("883418.TI", "微盘"),
    ("000300.SH", "沪深300"),
    ("000015.SH", "上证红利"),
    ("000852.SH", "中证1000"),
    ("399006.SZ", "创业板指"),
    ("000688.SH", "科创50"),
)
AUX_STYLE_INDICES: tuple[tuple[str, str], ...] = (
    ("899050.BJ", "北证50"),
)
STYLE_INDICES: tuple[tuple[str, str], ...] = (*CORE_STYLE_INDICES, *AUX_STYLE_INDICES)
STYLE_INDEX_NAME_BY_CODE: dict[str, str] = dict(STYLE_INDICES)

# Stage B-0 empirical 3y close-only thresholds (dimensionless & detrended; zero fixed-count cutoffs).
BREADTH_THRESHOLDS_3Y: dict[str, dict[str, float]] = {
    "turnover_ratio_ma20_prev": {
        "shrink_p10": 0.81,
        "expand_p90": 1.24,
    },
    "down_ratio": {
        "freeze_p90": 0.83,
        "weak_repair_up_ratio_floor": 0.55,
    },
    "median_pct": {
        "freeze_p10": -2.11,
    },
    "le_minus_5_ratio": {
        "panic_spread_p90": 0.10,
        "stampede_p93": 0.14,
        "extreme_stampede_p95": 0.19,
    },
    "sc_bj_delta_pct_prev": {
        "outflow_p10": -2.68,
        "crowded_inflow_p90": 2.80,
    },
}

# Stage B-0 static calibrated 2y_dec baselines (used only when trailing history < 250 trading days).
STATIC_STYLE_BASELINES_20D: dict[str, dict[str, float]] = {
    "hs300_minus_csi1000": {
        "p10": -5.6415,
        "p25": -2.9893,
        "p75": 2.4455,
        "p90": 5.0519,
    },
    "dual_tech_eq_minus_div": {
        "p10": -12.3331,
        "p25": -6.7366,
        "p75": 7.7196,
        "p90": 16.6366,
    },
    "large_minus_micro": {
        "p10": -11.1726,
        "p25": -7.1892,
        "p75": 3.7111,
        "p90": 8.4998,
    },
}

STATIC_STYLE_BASELINES_5D: dict[str, dict[str, float]] = {
    "large_minus_micro": {"p10": -4.3116, "p90": 4.4633},
    "hs300_minus_csi1000": {"p10": -2.4508, "p90": 2.7138},
    "gem_minus_hs300": {"p10": -3.6600, "p90": 3.3621},
    "star50_minus_div": {"p10": -6.6330, "p90": 8.1204},
    "dual_tech_eq_minus_div": {"p10": -6.6481, "p90": 6.9762},
    "bj50_minus_hs300": {"p10": -5.2606, "p90": 4.8745},
}

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REGIME_CONTEXT_FILE_RE = re.compile(r"^regime_context_(\d{4}-\d{2}-\d{2})\.json$")
VALID_QUADRANTS = frozenset({
    "strong_improving",
    "strong_weakening",
    "weak_improving",
    "weak_weakening",
})
_GAP_PRIVACY_WORD_RE = re.compile(
    r"\b(?:account_id|position_id|hold_rate|hold_profit|rzrqFundKey|fund_key|"
    r"t1_cost|t1_cost_est_pnl|t1_cost_est_pnl_pct|available_cash|total_asset|total_assets)\b",
    re.IGNORECASE,
)
_GAP_STATIC_TOKENS: tuple[str, ...] = (
    "#sec-6",
    "b-ledger",
    "portfolio-sync",
    'class="sensitive"',
    "data-privacy",
)


def parse_finite_float(value: Any) -> float | None:
    """Parse finite float; returns None for None, bool, '-', '', NaN, Inf."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or stripped in ("-", "--", "N/A", "null", "None"):
            return None
        value = stripped
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def sanitize_gap_text(text: Any, max_len: int = 120) -> str:
    """Scrub diagnostic text so upstream errors never trip downstream public privacy gates."""
    cleaned = str(text or "").replace("\n", " ").replace("\r", " ").strip()[:max_len]
    for token in _GAP_STATIC_TOKENS:
        cleaned = re.sub(re.escape(token), "[filtered]", cleaned, flags=re.IGNORECASE)
    return _GAP_PRIVACY_WORD_RE.sub("[filtered]", cleaned)


def is_high_beta_board(thscode: str | None) -> bool:
    """Return True iff thscode is ChiNext (300/301/302*.SZ), STAR (688/689*.SH), or BSE (*.BJ)."""
    if not isinstance(thscode, str):
        return False
    clean = thscode.strip().upper()
    if "." not in clean:
        return False
    base, suffix = clean.split(".", 1)
    if len(base) != 6 or not base.isdigit():
        return False
    if suffix == "BJ":
        return True
    if suffix == "SZ" and base.startswith(("300", "301", "302")):
        return True
    if suffix == "SH" and base.startswith(("688", "689")):
        return True
    return False


def r7_quantile(values: Sequence[float], q: float) -> float:
    """Compute exact R-7 linear interpolation quantile (matches DuckDB QUANTILE_CONT)."""
    if not values:
        raise ValueError("cannot compute quantile of empty sequence")
    if not (0.0 <= q <= 1.0):
        raise ValueError(f"quantile q must be within [0, 1], got {q}")
    ordered = sorted(float(v) for v in values)
    n = len(ordered)
    if n == 1:
        return ordered[0]
    h = (n - 1) * q
    lo = int(math.floor(h))
    hi = min(lo + 1, n - 1)
    frac = h - lo
    return ordered[lo] + frac * (ordered[hi] - ordered[lo])


def compute_ema_series(values: Sequence[float], span: int = EMA_SPAN) -> list[float]:
    """Compute strictly causal exponential moving average series (span=3 => alpha=0.5)."""
    if span < 1:
        raise ValueError(f"EMA span must be >= 1, got {span}")
    if not values:
        return []
    alpha = 2.0 / (span + 1.0)
    out: list[float] = [float(values[0])]
    for raw in values[1:]:
        out.append(alpha * float(raw) + (1.0 - alpha) * out[-1])
    return out


def _date_to_shanghai_ms(day: dt.date, *, end_of_day: bool = False) -> int:
    stamp = dt.datetime.combine(day, dt.time.min, tzinfo=SHANGHAI)
    if end_of_day:
        stamp += dt.timedelta(days=1, milliseconds=-1)
    return int(round(stamp.timestamp() * 1000))


def regime_context_path(trade_date: str, runtime_dir: str | Path | None = None) -> Path:
    return resolve_runtime_dir(runtime_dir) / f"regime_context_{trade_date}.json"


def index_cache_dir_path(runtime_dir: str | Path | None = None) -> Path:
    return resolve_runtime_dir(runtime_dir) / INDEX_HISTORY_CACHE_DIRNAME


DEFAULT_LOOPBACK_MAX_BYTES = 2 * 1024 * 1024


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        raise urllib.error.HTTPError(req.full_url, code, f"redirect refused ({code})", headers, fp)


_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())


def validate_loopback_base_url(base_url: str) -> str:
    if not isinstance(base_url, str) or not base_url.strip():
        raise RuntimeError(f"sector-heatmap base_url must be loopback: {base_url}")
    cleaned = base_url.strip().rstrip("/")
    try:
        parsed = urllib.parse.urlsplit(cleaned)
        _ = parsed.port
    except ValueError as exc:
        raise RuntimeError(f"sector-heatmap base_url has invalid port: {base_url}") from exc
    if parsed.scheme.lower() not in ("http", "https") or parsed.hostname not in LOOPBACK_HOSTS:
        raise RuntimeError(f"sector-heatmap base_url must be loopback: {base_url}")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise RuntimeError("sector-heatmap base_url must not contain credentials")
    return cleaned


def fetch_loopback_json(
    url: str,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    max_bytes: int = DEFAULT_LOOPBACK_MAX_BYTES,
) -> dict[str, Any]:
    """Read-only loopback JSON fetch (no proxy, no redirects, bounded body)."""
    validate_loopback_base_url(url)
    limit = max(1, int(max_bytes))
    req = urllib.request.Request(url, headers=UA_HEADERS, method="GET")
    try:
        with _LOOPBACK_OPENER.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if isinstance(status, int) and 300 <= status < 400:
                raise RuntimeError(f"loopback redirect refused: HTTP {status}")
            raw_bytes = resp.read(limit + 1)
            if len(raw_bytes) > limit:
                raise RuntimeError("loopback response exceeds max_bytes")
            return json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise RuntimeError(f"loopback redirect refused: HTTP {exc.code}") from exc
        body = ""
        try:
            body_bytes = exc.read(min(limit, 65536))
            body = body_bytes.decode("utf-8", errors="replace")
            parsed_err = json.loads(body)
            if isinstance(parsed_err, dict):
                parsed_err.setdefault("http_status", exc.code)
                return parsed_err
        except (OSError, json.JSONDecodeError):
            pass
        raise RuntimeError(f"HTTP {exc.code}: {body[:120]}") from exc


def _default_http_get(url: str, timeout: float = DEFAULT_HTTP_TIMEOUT) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme == "http":
        if parsed.hostname not in LOOPBACK_HOSTS:
            raise RuntimeError(f"plain http allowed only for loopback hosts: {url}")
    elif parsed.scheme != "https":
        raise RuntimeError(f"unsupported URL scheme: {parsed.scheme}")
    req = urllib.request.Request(url, headers=UA_HEADERS, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
            parsed_err = json.loads(body)
            if isinstance(parsed_err, dict):
                parsed_err.setdefault("http_status", exc.code)
                return json.dumps(parsed_err, ensure_ascii=False)
        except (OSError, json.JSONDecodeError):
            pass
        raise RuntimeError(f"HTTP {exc.code}: {body[:120]}") from exc


def _http_json(url: str, http_get: Callable[[str, float], str], timeout: float = DEFAULT_HTTP_TIMEOUT) -> Any:
    raw = http_get(url, timeout)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"non-JSON response from {url[:80]}: {exc}") from exc


def load_regime_context_cache(
    runtime_dir: str | Path | None,
    *,
    max_date: str | None = None,
    strictly_before_date: str | None = None,
    expected_date: str | None = None,
    explicit_path: str | Path | None = None,
    require_close_only: bool = True,
) -> tuple[dict[str, Any] | None, str, str | None]:
    """Unified read-only loader for `regime_context_YYYY-MM-DD.json`.

    Returns `(payload, status, gap)` where `status` is one of:
      * `"loaded"`: valid close_only cache aligned with `expected_date` (or fresh) and not stale
      * `"loaded_stale"`: valid cache loaded, but lagging behind `expected_date` or flagged stale
      * `"missing_cache"`: no qualifying cache file found
    """
    candidates: list[tuple[str, Path]] = []
    if explicit_path is not None:
        path = Path(explicit_path).expanduser()
        if not path.is_file():
            return None, "missing_cache", f"regime_context_not_found({path.name})"
        candidates.append(("", path))
    else:
        if runtime_dir is None:
            return None, "missing_cache", None
        directory = resolve_runtime_dir(runtime_dir)
        if not directory.is_dir():
            return None, "missing_cache", "regime_context_cache_missing(dir_absent)"
        try:
            for child in directory.iterdir():
                if not child.is_file():
                    continue
                match = REGIME_CONTEXT_FILE_RE.fullmatch(child.name)
                if not match:
                    continue
                file_date = match.group(1)
                if strictly_before_date is not None and file_date >= strictly_before_date:
                    continue
                if max_date is not None and file_date > max_date:
                    continue
                candidates.append((file_date, child))
        except OSError as exc:
            return None, "missing_cache", f"regime_context_cache_unreadable: {sanitize_gap_text(exc, max_len=80)}"
        candidates.sort(key=lambda pair: pair[0], reverse=True)

    for file_date, path in candidates:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        if require_close_only and payload.get("applicable_session") != APPLICABLE_SESSION:
            continue
        as_of = str(payload.get("as_of_trade_date") or file_date)[:10]
        if not _ISO_DATE_RE.fullmatch(as_of):
            continue
        if strictly_before_date is not None and as_of >= strictly_before_date:
            continue
        if max_date is not None and as_of > max_date:
            continue

        stale_reasons: list[str] = []
        if payload.get("is_stale_for_trade_date") is True:
            stale_reasons.append("source_marked_stale")
        style_block = payload.get("style_regime")
        if isinstance(style_block, dict) and style_block.get("status") == "stale":
            stale_reasons.append("style_regime_stale")
        if expected_date is not None and as_of < expected_date:
            stale_reasons.append(f"as_of={as_of}<expected={expected_date}")
        if stale_reasons:
            return (
                payload,
                "loaded_stale",
                f"regime_context_cache_stale({'; '.join(stale_reasons)})",
            )
        return payload, "loaded", None

    bound = max_date or (f"<{strictly_before_date}" if strictly_before_date else "any")
    return None, "missing_cache", f"regime_context_cache_missing(bound={bound})"


def _fail_closed_privacy_write(path: Path, payload: dict[str, Any]) -> None:
    """Check `scan_privacy` before writing; refuse fail-closed on any hit."""
    hits = scan_privacy(payload)
    if hits:
        raise RuntimeError(
            f"privacy-refused: refusing to write {path.name} ({','.join(hits[:4])})"
        )
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


# ------------------------------------------------------------------ 1. Index History Cache

def _normalize_index_bars(raw_items: Sequence[dict[str, Any]], *, max_date: str | None = None) -> list[dict[str, Any]]:
    by_date: dict[str, dict[str, Any]] = {}
    for row in raw_items:
        if not isinstance(row, dict):
            continue
        day_iso: str | None = None
        raw_date = row.get("date")
        if isinstance(raw_date, str) and _ISO_DATE_RE.fullmatch(raw_date.strip()[:10]):
            day_iso = raw_date.strip()[:10]
        else:
            raw_ms = row.get("date_ms")
            if isinstance(raw_ms, int) and not isinstance(raw_ms, bool) and 0 < raw_ms < 4.1e12:
                day_iso = dt.datetime.fromtimestamp(raw_ms / 1000.0, SHANGHAI).date().isoformat()
        if not day_iso:
            continue
        if max_date is not None and day_iso > max_date:
            continue

        close_val = parse_finite_float(row.get("close") if "close" in row else row.get("close_price"))
        if close_val is None or close_val <= 0:
            continue
        open_val = parse_finite_float(row.get("open") if "open" in row else row.get("open_price"))
        high_val = parse_finite_float(row.get("high") if "high" in row else row.get("high_price"))
        low_val = parse_finite_float(row.get("low") if "low" in row else row.get("low_price"))
        vol_val = parse_finite_float(row.get("volume"))
        turn_val = parse_finite_float(row.get("turnover"))

        by_date[day_iso] = {
            "date": day_iso,
            "open": open_val if (open_val is not None and open_val > 0) else None,
            "high": high_val if (high_val is not None and high_val > 0) else None,
            "low": low_val if (low_val is not None and low_val > 0) else None,
            "close": close_val,
            "volume": vol_val,
            "turnover": turn_val,
        }
    return [by_date[d] for d in sorted(by_date)]


def _default_index_history_fetcher(
    thscode: str,
    start_ms: int,
    end_ms: int,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> list[dict[str, Any]]:
    """Fetch remote index daily history via hithink-finance (serial, never touches DuckDB lock)."""
    proc = run_hithink_command(
        [
            "index", "history",
            "--thscode", thscode,
            "--start-ms", str(start_ms),
            "--end-ms", str(end_ms),
        ],
        cli=CLI,
        timeout=timeout,
    )
    for stream in (proc.stdout, proc.stderr):
        if not stream:
            continue
        try:
            env = json.loads(stream)
        except json.JSONDecodeError:
            continue
        if isinstance(env, dict):
            if env.get("ok") is True:
                items = (env.get("data") or {}).get("item")
                return items if isinstance(items, list) else []
            raise RuntimeError(str(env.get("error", f"index history error for {thscode}"))[:160])
    raise RuntimeError(f"unreadable index history response for {thscode} (rc={proc.returncode})")


def _load_cached_index_payload(cache_file: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not cache_file.is_file():
        return [], {}
    try:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], {}
    if isinstance(payload, dict):
        rows = payload.get("bars")
        return (_normalize_index_bars(rows) if isinstance(rows, list) else []), payload
    if isinstance(payload, list):
        return _normalize_index_bars(payload), {}
    return [], {}


def sync_index_history_cache(
    as_of_trade_date: str,
    *,
    runtime_dir: str | Path | None = None,
    skip_fetch: bool = False,
    force_refresh: bool = False,
    index_fetcher: Callable[[str, int, int], list[dict[str, Any]]] | None = None,
    now: dt.datetime | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any], list[str]]:
    """Incrementally sync and load all 8 style indices into `<runtime_dir>/index_history_cache/`.

    Output JSON format (`{"bars": [{"date", "open", "close", ...}]}`) is 100% compatible with
    `runtime_research_ledger.py::_load_index_history_bars`.
    """
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    as_of_day = dt.date.fromisoformat(as_of_trade_date)
    lookback_start = as_of_day - dt.timedelta(days=INDEX_LOOKBACK_CALENDAR_DAYS)
    lookback_start_iso = lookback_start.isoformat()
    cache_dir = ensure_private_dir(index_cache_dir_path(runtime_dir))
    fetcher = index_fetcher or _default_index_history_fetcher

    bars_by_code: dict[str, list[dict[str, Any]]] = {}
    status_by_code: dict[str, dict[str, Any]] = {}
    gaps: list[str] = []

    for code, name in STYLE_INDICES:
        safe_name = code.replace(".", "_")
        cache_file = cache_dir / f"{safe_name}.json"
        existing, meta_prev = _load_cached_index_payload(cache_file)

        fetched_now = False
        need_fetch = False
        fetch_start_day = lookback_start

        if not skip_fetch:
            if force_refresh or not existing:
                need_fetch = True
                fetch_start_day = lookback_start
            else:
                prev_req_start = str(meta_prev.get("requested_start_date") or "")[:10]
                first_cached = dt.date.fromisoformat(existing[0]["date"])
                last_cached = dt.date.fromisoformat(existing[-1]["date"])
                head_covered = (
                    (bool(_ISO_DATE_RE.fullmatch(prev_req_start)) and prev_req_start <= lookback_start_iso)
                    or first_cached <= lookback_start + dt.timedelta(days=25)
                )
                if not head_covered:
                    need_fetch = True
                    fetch_start_day = lookback_start
                elif last_cached < as_of_day:
                    need_fetch = True
                    fetch_start_day = max(
                        lookback_start,
                        last_cached - dt.timedelta(days=INCREMENTAL_OVERLAP_DAYS),
                    )

        merged = list(existing)
        if need_fetch:
            try:
                raw_fetched = fetcher(
                    code,
                    _date_to_shanghai_ms(fetch_start_day, end_of_day=False),
                    _date_to_shanghai_ms(as_of_day, end_of_day=True),
                )
                merged = _normalize_index_bars([*existing, *raw_fetched])
                fetched_now = True
                if merged:
                    prev_req = str(meta_prev.get("requested_start_date") or "")[:10]
                    recorded_req_start = (
                        min(prev_req, fetch_start_day.isoformat())
                        if _ISO_DATE_RE.fullmatch(prev_req)
                        else fetch_start_day.isoformat()
                    )
                    payload = {
                        "schema_version": 1,
                        "thscode": code,
                        "name": name,
                        "source": "hithink-finance",
                        "updated_at": current.isoformat(timespec="seconds"),
                        "requested_start_date": recorded_req_start,
                        "bar_count": len(merged),
                        "first_date": merged[0]["date"],
                        "last_date": merged[-1]["date"],
                        "bars": merged,
                    }
                    _fail_closed_privacy_write(cache_file, payload)
            except Exception as exc:
                gaps.append(f"index_history_fetch_failed({code}): {sanitize_gap_text(exc, max_len=120)}")

        sliced = [b for b in merged if b["date"] <= as_of_trade_date]
        bars_by_code[code] = sliced
        status_by_code[code] = {
            "source": "hithink-finance" if fetched_now else ("cache" if sliced else "unavailable"),
            "bar_count": len(sliced),
            "first_date": sliced[0]["date"] if sliced else None,
            "last_date": sliced[-1]["date"] if sliced else None,
            "fetched": fetched_now,
        }
        if not sliced:
            gaps.append(f"index_history_unavailable({code})")

    meta = {
        "cache_dir": str(cache_dir),
        "indices": status_by_code,
    }
    return bars_by_code, meta, gaps


# ------------------------------------------------------------------ 2. DuckDB Close Breadth

def _build_duckdb_breadth_sql(as_of_trade_date: str) -> str:
    safe_date = dt.date.fromisoformat(as_of_trade_date).isoformat()
    return f"""
WITH meta AS (
    SELECT MAX(date) AS qfq_latest_date FROM v_daily_qfq
),
eff AS (
    SELECT LEAST(DATE '{safe_date}', (SELECT qfq_latest_date FROM meta)) AS eff_date
),
base AS (
    SELECT
        thscode,
        date,
        close,
        amount,
        LAG(close) OVER (PARTITION BY thscode ORDER BY date) AS prev_close
    FROM v_daily_qfq
    WHERE date >= (SELECT eff_date - INTERVAL 90 DAY FROM eff)
      AND date <= (SELECT eff_date FROM eff)
      AND close IS NOT NULL AND close > 0
      AND amount IS NOT NULL AND amount >= 0
),
daily AS (
    SELECT
        CAST(date AS VARCHAR) AS trade_date,
        COUNT(*) AS active_count,
        COUNT(CASE WHEN prev_close IS NOT NULL AND prev_close > 0 THEN 1 END) AS valid_count,
        SUM(CASE WHEN prev_close IS NOT NULL AND prev_close > 0 AND close > prev_close THEN 1 ELSE 0 END) AS up_count,
        SUM(CASE WHEN prev_close IS NOT NULL AND prev_close > 0 AND close < prev_close THEN 1 ELSE 0 END) AS down_count,
        SUM(CASE WHEN prev_close IS NOT NULL AND prev_close > 0 AND close = prev_close THEN 1 ELSE 0 END) AS flat_count,
        QUANTILE_CONT((close / prev_close - 1.0) * 100.0, 0.5)
            FILTER (WHERE prev_close IS NOT NULL AND prev_close > 0) AS median_pct,
        SUM(CASE WHEN prev_close IS NOT NULL AND prev_close > 0 AND (close / prev_close - 1.0) * 100.0 <= -5.0 THEN 1 ELSE 0 END) AS le_minus_5_count,
        SUM(amount) AS turnover_yuan,
        SUM(CASE WHEN thscode LIKE '300%.SZ'
                      OR thscode LIKE '301%.SZ'
                      OR thscode LIKE '302%.SZ'
                      OR thscode LIKE '688%.SH'
                      OR thscode LIKE '689%.SH'
                      OR thscode LIKE '%.BJ'
                 THEN amount ELSE 0 END) AS sc_bj_turnover_yuan
    FROM base
    GROUP BY date
),
with_ma AS (
    SELECT
        trade_date,
        active_count,
        valid_count,
        up_count,
        down_count,
        flat_count,
        median_pct,
        le_minus_5_count,
        turnover_yuan,
        CASE WHEN turnover_yuan > 0 THEN sc_bj_turnover_yuan / turnover_yuan * 100.0 ELSE NULL END AS sc_bj_share_pct,
        AVG(CASE WHEN turnover_yuan > 0 THEN turnover_yuan ELSE NULL END)
            OVER (ORDER BY trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS turnover_ma20_prev_yuan,
        COUNT(CASE WHEN turnover_yuan > 0 THEN 1 END)
            OVER (ORDER BY trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS ma20_prev_days,
        AVG(CASE WHEN turnover_yuan > 0 THEN sc_bj_turnover_yuan / turnover_yuan * 100.0 ELSE NULL END)
            OVER (ORDER BY trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS sc_bj_ma20_prev_pct
    FROM daily
)
SELECT
    (SELECT CAST(qfq_latest_date AS VARCHAR) FROM meta) AS qfq_latest_date,
    w.trade_date,
    w.active_count,
    w.valid_count,
    w.up_count,
    w.down_count,
    w.flat_count,
    w.median_pct,
    w.le_minus_5_count,
    w.turnover_yuan,
    w.sc_bj_share_pct,
    w.turnover_ma20_prev_yuan,
    w.ma20_prev_days,
    w.sc_bj_ma20_prev_pct
FROM with_ma w
ORDER BY w.trade_date DESC
LIMIT 1
""".strip()


def _format_duckdb_breadth_row(
    row: dict[str, Any] | None,
    *,
    requested_trade_date: str,
    gaps: list[str],
) -> tuple[dict[str, Any] | None, str | None, bool]:
    if not isinstance(row, dict):
        gaps.append("duckdb_v_daily_qfq_empty")
        return None, None, True

    raw_latest = row.get("qfq_latest_date")
    qfq_latest_date = str(raw_latest).strip()[:10] if raw_latest not in (None, "") else None
    row_date = str(row.get("trade_date") or "").strip()[:10] or None
    is_stale = bool(
        qfq_latest_date is None
        or qfq_latest_date < requested_trade_date
        or row_date is None
        or row_date < requested_trade_date
    )
    if is_stale:
        gaps.append(
            f"qfq_stale_for_trade_date: requested={requested_trade_date}, "
            f"qfq_latest={qfq_latest_date or 'unknown'}, observed_bar={row_date or 'unknown'}"
        )

    valid_count = int(row.get("valid_count") or 0)
    active_count = int(row.get("active_count") or 0)
    up_count = int(row.get("up_count") or 0)
    down_count = int(row.get("down_count") or 0)
    flat_count = int(row.get("flat_count") or 0)
    le_minus_5_count = int(row.get("le_minus_5_count") or 0)
    sample_sufficient = valid_count >= MIN_VALID_BREADTH_STOCKS
    if not sample_sufficient:
        gaps.append(f"duckdb_breadth_insufficient_sample(valid_count={valid_count}<{MIN_VALID_BREADTH_STOCKS})")

    up_ratio = round(up_count / valid_count, 6) if valid_count > 0 else None
    down_ratio = round(down_count / valid_count, 6) if valid_count > 0 else None
    le_minus_5_ratio = round(le_minus_5_count / valid_count, 6) if valid_count > 0 else None
    median_pct = parse_finite_float(row.get("median_pct"))
    if median_pct is not None:
        median_pct = round(median_pct, 4)

    turnover_yuan = parse_finite_float(row.get("turnover_yuan"))
    turnover_yi = round(turnover_yuan / 1e8, 2) if turnover_yuan is not None else None
    ma20_prev_days = int(row.get("ma20_prev_days") or 0)
    turnover_ma20_prev_yuan = parse_finite_float(row.get("turnover_ma20_prev_yuan"))
    sc_bj_share_pct = parse_finite_float(row.get("sc_bj_share_pct"))
    sc_bj_ma20_prev_pct = parse_finite_float(row.get("sc_bj_ma20_prev_pct"))

    turnover_ratio_ma20_prev: float | None = None
    sc_bj_delta_pct_prev: float | None = None
    if ma20_prev_days >= 20:
        if turnover_yuan is not None and turnover_ma20_prev_yuan is not None and turnover_ma20_prev_yuan > 0:
            turnover_ratio_ma20_prev = round(turnover_yuan / turnover_ma20_prev_yuan, 4)
        if sc_bj_share_pct is not None and sc_bj_ma20_prev_pct is not None:
            sc_bj_delta_pct_prev = round(sc_bj_share_pct - sc_bj_ma20_prev_pct, 4)
    else:
        precomputed_tr = parse_finite_float(row.get("turnover_ratio_ma20_prev"))
        precomputed_sc = parse_finite_float(row.get("sc_bj_delta_pct_prev"))
        if precomputed_tr is not None:
            turnover_ratio_ma20_prev = round(precomputed_tr, 4)
        if precomputed_sc is not None:
            sc_bj_delta_pct_prev = round(precomputed_sc, 4)
        if precomputed_tr is None and precomputed_sc is None:
            gaps.append(f"duckdb_ma20_prev_insufficient_history(days={ma20_prev_days}<20)")

    t_thr = BREADTH_THRESHOLDS_3Y["turnover_ratio_ma20_prev"]
    volume_regime = "unverified"
    if sample_sufficient and turnover_ratio_ma20_prev is not None:
        if turnover_ratio_ma20_prev < t_thr["shrink_p10"]:
            volume_regime = "shrink_freeze"
        elif turnover_ratio_ma20_prev > t_thr["expand_p90"]:
            volume_regime = "expand_surge"
        else:
            volume_regime = "normal"

    l5_thr = BREADTH_THRESHOLDS_3Y["le_minus_5_ratio"]
    loss_effect_level = "unverified"
    if sample_sufficient and le_minus_5_ratio is not None:
        if le_minus_5_ratio >= l5_thr["extreme_stampede_p95"]:
            loss_effect_level = "extreme_stampede"
        elif le_minus_5_ratio >= l5_thr["stampede_p93"]:
            loss_effect_level = "stampede"
        elif le_minus_5_ratio >= l5_thr["panic_spread_p90"]:
            loss_effect_level = "panic_spread"
        else:
            loss_effect_level = "normal"

    breadth = {
        "trade_date": row_date,
        "usable": bool(not is_stale and sample_sufficient),
        "active_count": active_count,
        "valid_count": valid_count,
        "up": up_count,
        "down": down_count,
        "flat": flat_count,
        "up_ratio": up_ratio,
        "down_ratio": down_ratio,
        "median_pct": median_pct,
        "le_minus_5_count": le_minus_5_count,
        "le_minus_5_ratio": le_minus_5_ratio,
        "loss_effect_level": loss_effect_level,
        "turnover_yuan": round(turnover_yuan, 2) if turnover_yuan is not None else None,
        "turnover_yi": turnover_yi,
        "turnover_ma20_prev_yuan": round(turnover_ma20_prev_yuan, 2) if turnover_ma20_prev_yuan is not None else None,
        "turnover_ratio_ma20_prev": turnover_ratio_ma20_prev,
        "volume_regime": volume_regime,
        "sc_bj_share_pct": round(sc_bj_share_pct, 4) if sc_bj_share_pct is not None else None,
        "sc_bj_share_note": "仅作结构参考，因科创板/北交所历史断层不设静态绝对占比阈值",
        "sc_bj_ma20_prev_pct": round(sc_bj_ma20_prev_pct, 4) if sc_bj_ma20_prev_pct is not None else None,
        "sc_bj_delta_pct_prev": sc_bj_delta_pct_prev,
        "ma20_prev_days": ma20_prev_days,
    }
    return breadth, qfq_latest_date, is_stale


def query_duckdb_close_breadth(
    as_of_trade_date: str,
    *,
    lock_path: str | Path | None = None,
    query_fn: Callable[..., list[dict[str, Any]]] | None = None,
) -> tuple[dict[str, Any] | None, str | None, bool, list[str]]:
    """Query local DuckDB `v_daily_qfq` close breadth strictly through the serial file lock."""
    gaps: list[str] = []
    qfn = query_fn or query_hithink_duckdb_json
    sql = _build_duckdb_breadth_sql(as_of_trade_date)
    try:
        rows = qfn(sql, lock_path=lock_path)
    except Exception as exc:
        gaps.append(f"duckdb_breadth_query_failed: {sanitize_gap_text(exc, max_len=140)}")
        return None, None, True, gaps

    row = rows[0] if rows else None
    breadth, latest, is_stale = _format_duckdb_breadth_row(
        row,
        requested_trade_date=as_of_trade_date,
        gaps=gaps,
    )
    return breadth, latest, is_stale, gaps


# ------------------------------------------------------------------ 3. Style Regime Engine

def classify_style_axis_point(
    raw_20d_series: Sequence[float],
    raw_5d_series: Sequence[float],
    target_idx: int,
    *,
    static_20d: dict[str, float],
    static_5d: dict[str, float],
    pos_label: str,
    neutral_label: str,
    neg_label: str,
    rolling_window: int = ROLLING_WINDOW_DAYS,
    min_dynamic_history: int = MIN_DYNAMIC_HISTORY_DAYS,
    ema_span: int = EMA_SPAN,
) -> dict[str, Any]:
    """Stateless, strictly anti-lookahead style axis classifier.

    Uses ONLY `raw_*_series[:target_idx]` (<= t-1) for rolling quantiles and
    `raw_20d_series[:target_idx + 1]` (<= t) for EMA_3d. Never accesses indices > target_idx
    and never uses P50 midline exit.
    """
    if target_idx < 0 or target_idx >= len(raw_20d_series) or target_idx >= len(raw_5d_series):
        raise IndexError(f"target_idx out of range: {target_idx}")

    # Strictly <= t-1 history for threshold quantiles.
    prior_start = max(0, target_idx - rolling_window)
    prior_20d = raw_20d_series[prior_start:target_idx]
    prior_5d = raw_5d_series[prior_start:target_idx]
    prior_n = len(prior_20d)

    if prior_n >= min_dynamic_history:
        calibration_mode = "dynamic_rolling_500d"
        recalibration_due: str | None = None
        q20_raw = {
            "p10": r7_quantile(prior_20d, 0.10),
            "p25": r7_quantile(prior_20d, 0.25),
            "p75": r7_quantile(prior_20d, 0.75),
            "p90": r7_quantile(prior_20d, 0.90),
        }
        q5_raw = {
            "p10": r7_quantile(prior_5d, 0.10),
            "p90": r7_quantile(prior_5d, 0.90),
        }
    else:
        calibration_mode = "static_calibrated_baseline"
        recalibration_due = RECALIBRATION_DUE
        q20_raw = {k: float(static_20d[k]) for k in ("p10", "p25", "p75", "p90")}
        q5_raw = {k: float(static_5d[k]) for k in ("p10", "p90")}

    # Strictly <= t causal EMA_3d.
    ema_series = compute_ema_series(raw_20d_series[: target_idx + 1], span=ema_span)
    raw_20 = float(raw_20d_series[target_idx])
    ema_3d = float(ema_series[target_idx])
    raw_5 = float(raw_5d_series[target_idx])

    # Guard against degenerate constant prior windows (p90 <= p10).
    if q20_raw["p90"] <= q20_raw["p10"]:
        if raw_20 > q20_raw["p90"]:
            state = pos_label
            trigger_reason = "raw_20d_extreme_bypass"
        elif raw_20 < q20_raw["p10"]:
            state = neg_label
            trigger_reason = "raw_20d_extreme_bypass"
        else:
            state = neutral_label
            trigger_reason = "ema3_quantile"
    elif raw_20 >= q20_raw["p90"]:
        state = pos_label
        trigger_reason = "raw_20d_extreme_bypass"
    elif raw_20 <= q20_raw["p10"]:
        state = neg_label
        trigger_reason = "raw_20d_extreme_bypass"
    elif q5_raw["p90"] > q5_raw["p10"] and raw_20 > q20_raw["p75"] and raw_5 > q5_raw["p90"]:
        state = pos_label
        trigger_reason = "dual_horizon_resonance_bypass"
    elif q5_raw["p90"] > q5_raw["p10"] and raw_20 < q20_raw["p25"] and raw_5 < q5_raw["p10"]:
        state = neg_label
        trigger_reason = "dual_horizon_resonance_bypass"
    elif ema_3d >= q20_raw["p75"]:
        state = pos_label
        trigger_reason = "ema3_quantile"
    elif ema_3d <= q20_raw["p25"]:
        state = neg_label
        trigger_reason = "ema3_quantile"
    else:
        state = neutral_label
        trigger_reason = "ema3_quantile"

    result: dict[str, Any] = {
        "state": state,
        "trigger_reason": trigger_reason,
        "raw_spread_20d_pp": round(raw_20, 4),
        "ema_3d_spread_20d_pp": round(ema_3d, 4),
        "raw_spread_5d_pp": round(raw_5, 4),
        "calibration_mode": calibration_mode,
        "prior_history_days": prior_n,
        "thresholds_20d": {k: round(v, 4) for k, v in q20_raw.items()},
        "thresholds_5d_resonance": {k: round(v, 4) for k, v in q5_raw.items()},
    }
    if recalibration_due is not None:
        result["recalibration_due"] = recalibration_due
    return result


def compute_personal_style_fit(
    size_state: str | None,
    growth_dividend_state: str | None,
    microcap_risk_state: str | None,
) -> str:
    """Deterministic mapping to tailwind / headwind / transition (zero black-box magic weights)."""
    if not size_state or not growth_dividend_state or not microcap_risk_state:
        return "unverified"
    if (
        microcap_risk_state == "microcap_stampede_risk"
        or growth_dividend_state == "dividend_defense"
        or size_state == "large_cap"
    ):
        return "headwind"
    if growth_dividend_state == "growth_tech":
        return "tailwind"
    return "transition"


def evaluate_style_regime(
    index_bars: dict[str, list[dict[str, Any]]],
    as_of_trade_date: str,
) -> tuple[dict[str, Any], list[str]]:
    """Compute converged 2-axis + 1-independent-risk style regime and 5d tactical alerts."""
    gaps: list[str] = []
    close_maps: dict[str, dict[str, float]] = {}
    for code, _ in STYLE_INDICES:
        bars = index_bars.get(code) or []
        close_maps[code] = {
            b["date"]: float(b["close"])
            for b in bars
            if b.get("date") and b["date"] <= as_of_trade_date and parse_finite_float(b.get("close")) is not None
        }

    core_codes = [code for code, _ in CORE_STYLE_INDICES]
    missing_core = [code for code in core_codes if not close_maps[code]]
    if missing_core:
        gaps.append(f"style_core_indices_missing: {','.join(missing_core)}")
        return {
            "status": "unverified",
            "is_stale": True,
            "as_of_date": None,
            "common_trading_days": 0,
            "calibration_mode": "unverified",
            "size_axis": None,
            "growth_dividend_axis": None,
            "microcap_risk": None,
            "personal_style_fit": "unverified",
            "tactical_5d_alerts": [],
            "auxiliary_spreads_20d": {},
            "dividend_ex_season_note": None,
        }, gaps

    common_dates = sorted(set.intersection(*(set(close_maps[c].keys()) for c in core_codes)))
    if len(common_dates) < 21:
        gaps.append(f"style_indices_insufficient_common_days({len(common_dates)}<21)")
        return {
            "status": "unverified",
            "is_stale": True,
            "as_of_date": common_dates[-1] if common_dates else None,
            "common_trading_days": len(common_dates),
            "calibration_mode": "unverified",
            "size_axis": None,
            "growth_dividend_axis": None,
            "microcap_risk": None,
            "personal_style_fit": "unverified",
            "tactical_5d_alerts": [],
            "auxiliary_spreads_20d": {},
            "dividend_ex_season_note": None,
        }, gaps

    latest_common_date = common_dates[-1]
    style_is_stale = latest_common_date < as_of_trade_date
    if style_is_stale:
        gaps.append(
            f"style_indices_stale: requested={as_of_trade_date}, latest_common={latest_common_date}"
        )

    def _ret(code: str, dates_seq: list[str], idx: int, horizon: int) -> float:
        p0 = close_maps[code][dates_seq[idx - horizon]]
        p1 = close_maps[code][dates_seq[idx]]
        return (p1 / p0 - 1.0) * 100.0

    idx_range = range(20, len(common_dates))
    spreads_20d: dict[str, list[float]] = {
        "hs300_minus_csi1000": [_ret("000300.SH", common_dates, i, 20) - _ret("000852.SH", common_dates, i, 20) for i in idx_range],
        "dual_tech_eq_minus_div": [
            0.5 * (_ret("399006.SZ", common_dates, i, 20) + _ret("000688.SH", common_dates, i, 20))
            - _ret("000015.SH", common_dates, i, 20)
            for i in idx_range
        ],
        "large_minus_micro": [_ret("883417.TI", common_dates, i, 20) - _ret("883418.TI", common_dates, i, 20) for i in idx_range],
        "gem_minus_hs300": [_ret("399006.SZ", common_dates, i, 20) - _ret("000300.SH", common_dates, i, 20) for i in idx_range],
        "star50_minus_div": [_ret("000688.SH", common_dates, i, 20) - _ret("000015.SH", common_dates, i, 20) for i in idx_range],
    }
    spreads_5d: dict[str, list[float]] = {
        "hs300_minus_csi1000": [_ret("000300.SH", common_dates, i, 5) - _ret("000852.SH", common_dates, i, 5) for i in idx_range],
        "dual_tech_eq_minus_div": [
            0.5 * (_ret("399006.SZ", common_dates, i, 5) + _ret("000688.SH", common_dates, i, 5))
            - _ret("000015.SH", common_dates, i, 5)
            for i in idx_range
        ],
        "large_minus_micro": [_ret("883417.TI", common_dates, i, 5) - _ret("883418.TI", common_dates, i, 5) for i in idx_range],
        "gem_minus_hs300": [_ret("399006.SZ", common_dates, i, 5) - _ret("000300.SH", common_dates, i, 5) for i in idx_range],
        "star50_minus_div": [_ret("000688.SH", common_dates, i, 5) - _ret("000015.SH", common_dates, i, 5) for i in idx_range],
    }

    # Auxiliary BJ50 spread computed independently so missing/lagging 899050.BJ never breaks core axes.
    bj_dates = sorted(set(close_maps["899050.BJ"].keys()) & set(close_maps["000300.SH"].keys()))
    bj_20d_val: float | None = None
    bj_5d_series: list[float] | None = None
    if len(bj_dates) >= 21 and bj_dates[-1] == latest_common_date:
        bj_range = range(20, len(bj_dates))
        bj_20d_series = [_ret("899050.BJ", bj_dates, i, 20) - _ret("000300.SH", bj_dates, i, 20) for i in bj_range]
        bj_5d_series = [_ret("899050.BJ", bj_dates, i, 5) - _ret("000300.SH", bj_dates, i, 5) for i in bj_range]
        bj_20d_val = round(bj_20d_series[-1], 4)
    elif not close_maps["899050.BJ"]:
        gaps.append("style_aux_index_missing(899050.BJ)")

    last_idx = len(spreads_20d["hs300_minus_csi1000"]) - 1

    size_axis = classify_style_axis_point(
        spreads_20d["hs300_minus_csi1000"],
        spreads_5d["hs300_minus_csi1000"],
        last_idx,
        static_20d=STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
        static_5d=STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
        pos_label="large_cap",
        neutral_label="balanced",
        neg_label="mid_small_cap",
    )
    size_axis["spread_key"] = "hs300_minus_csi1000"
    size_axis["formula"] = "ret_20d(000300.SH) - ret_20d(000852.SH)"

    growth_dividend_axis = classify_style_axis_point(
        spreads_20d["dual_tech_eq_minus_div"],
        spreads_5d["dual_tech_eq_minus_div"],
        last_idx,
        static_20d=STATIC_STYLE_BASELINES_20D["dual_tech_eq_minus_div"],
        static_5d=STATIC_STYLE_BASELINES_5D["dual_tech_eq_minus_div"],
        pos_label="growth_tech",
        neutral_label="balanced",
        neg_label="dividend_defense",
    )
    growth_dividend_axis["spread_key"] = "dual_tech_eq_minus_div"
    growth_dividend_axis["formula"] = "0.5*(ret_20d(399006.SZ)+ret_20d(000688.SH)) - ret_20d(000015.SH)"

    # Use observed latest_common_date month (not requested date) for dividend ex-season annotation.
    observed_month = dt.date.fromisoformat(latest_common_date).month
    dividend_ex_season_note = DIVIDEND_EX_SEASON_NOTE if observed_month in DIVIDEND_EX_SEASON_MONTHS else None
    if dividend_ex_season_note is not None:
        growth_dividend_axis["dividend_ex_season_note"] = dividend_ex_season_note

    microcap_risk = classify_style_axis_point(
        spreads_20d["large_minus_micro"],
        spreads_5d["large_minus_micro"],
        last_idx,
        static_20d=STATIC_STYLE_BASELINES_20D["large_minus_micro"],
        static_5d=STATIC_STYLE_BASELINES_5D["large_minus_micro"],
        pos_label="microcap_stampede_risk",
        neutral_label="normal",
        neg_label="microcap_overheat",
    )
    microcap_risk["spread_key"] = "large_minus_micro"
    microcap_risk["formula"] = "ret_20d(883417.TI) - ret_20d(883418.TI)"

    # 5d tactical alerts layer (P10/P90 alerts only; uses strictly <= t-1 history).
    tactical_5d_alerts: list[dict[str, Any]] = []
    all_5d_series: dict[str, list[float]] = dict(spreads_5d)
    if bj_5d_series is not None:
        all_5d_series["bj50_minus_hs300"] = bj_5d_series

    for key, series in all_5d_series.items():
        end_i = len(series) - 1
        prior = series[max(0, end_i - ROLLING_WINDOW_DAYS) : end_i]
        if len(prior) >= MIN_DYNAMIC_HISTORY_DAYS:
            p10 = r7_quantile(prior, 0.10)
            p90 = r7_quantile(prior, 0.90)
            cal_mode = "dynamic_rolling_500d"
        else:
            p10 = STATIC_STYLE_BASELINES_5D[key]["p10"]
            p90 = STATIC_STYLE_BASELINES_5D[key]["p90"]
            cal_mode = "static_calibrated_baseline"
        if p90 <= p10:
            continue
        val = float(series[end_i])
        if val > p90:
            tactical_5d_alerts.append({
                "spread_key": key,
                "value_5d_pp": round(val, 4),
                "threshold_pp": round(p90, 4),
                "direction": "above_p90",
                "calibration_mode": cal_mode,
            })
        elif val < p10:
            tactical_5d_alerts.append({
                "spread_key": key,
                "value_5d_pp": round(val, 4),
                "threshold_pp": round(p10, 4),
                "direction": "below_p10",
                "calibration_mode": cal_mode,
            })

    personal_style_fit = compute_personal_style_fit(
        size_axis["state"],
        growth_dividend_axis["state"],
        microcap_risk["state"],
    )

    overall_cal_mode = size_axis["calibration_mode"]
    out: dict[str, Any] = {
        "status": "stale" if style_is_stale else "verified",
        "is_stale": style_is_stale,
        "as_of_date": latest_common_date,
        "common_trading_days": len(common_dates),
        "calibration_mode": overall_cal_mode,
        "size_axis": size_axis,
        "growth_dividend_axis": growth_dividend_axis,
        "microcap_risk": microcap_risk,
        "personal_style_fit": personal_style_fit,
        "tactical_5d_alerts": tactical_5d_alerts,
        "auxiliary_spreads_20d": {
            "gem_minus_hs300_pp": round(spreads_20d["gem_minus_hs300"][last_idx], 4),
            "star50_minus_div_pp": round(spreads_20d["star50_minus_div"][last_idx], 4),
            "bj50_minus_hs300_pp": bj_20d_val,
        },
        "dividend_ex_season_note": dividend_ex_season_note,
    }
    if overall_cal_mode == "static_calibrated_baseline":
        out["recalibration_due"] = RECALIBRATION_DUE
    return out, gaps


# ------------------------------------------------------------------ 4. Orthogonal Market Tags

def _load_close_yesterday_limit_up_median(trade_date: str, runtime_dir: str | Path | None) -> float | None:
    """Optionally read yesterday_limit_up_median_pct from today's usable close state-chain JSONL record."""
    if runtime_dir is None:
        return None
    jsonl_path = resolve_runtime_dir(runtime_dir) / f"{trade_date}.jsonl"
    if not jsonl_path.is_file():
        return None
    try:
        lines = jsonl_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            rec = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict):
            continue
        if rec.get("mode") != "close" and str(rec.get("slot") or "") not in ("15:00", "close"):
            continue
        if rec.get("usable_as_baseline") is not True:
            continue
        pools = rec.get("pools")
        if isinstance(pools, dict):
            prev_total = pools.get("yesterday_limit_up_prev_total")
            matched = pools.get("yesterday_limit_up_matched_count")
            if (
                isinstance(prev_total, int)
                and prev_total > 0
                and isinstance(matched, int)
                and matched / prev_total >= MIN_YESTERDAY_LU_MATCH_RATIO
            ):
                val = parse_finite_float(pools.get("yesterday_limit_up_median_pct"))
                if val is not None:
                    return val
    return None


def evaluate_market_tags(
    breadth: dict[str, Any] | None,
    style_regime: dict[str, Any] | None,
    *,
    yesterday_limit_up_median_pct: float | None = None,
) -> dict[str, Any]:
    """Compute orthogonal read-only `market_tags` (refuses cross-date mixing when breadth is stale/unusable)."""
    b = breadth if (isinstance(breadth, dict) and breadth.get("usable", True) is True) else {}
    down_ratio = parse_finite_float(b.get("down_ratio"))
    up_ratio = parse_finite_float(b.get("up_ratio"))
    median_pct = parse_finite_float(b.get("median_pct"))
    le_minus_5_ratio = parse_finite_float(b.get("le_minus_5_ratio"))
    turnover_ratio = parse_finite_float(b.get("turnover_ratio_ma20_prev"))
    sc_bj_delta = parse_finite_float(b.get("sc_bj_delta_pct_prev"))

    d_thr = BREADTH_THRESHOLDS_3Y["down_ratio"]
    m_thr = BREADTH_THRESHOLDS_3Y["median_pct"]
    l5_thr = BREADTH_THRESHOLDS_3Y["le_minus_5_ratio"]
    t_thr = BREADTH_THRESHOLDS_3Y["turnover_ratio_ma20_prev"]
    s_thr = BREADTH_THRESHOLDS_3Y["sc_bj_delta_pct_prev"]

    if down_ratio is None and median_pct is None and le_minus_5_ratio is None:
        extreme_panic_tag: bool | None = None
    else:
        extreme_panic_tag = bool(
            (down_ratio is not None and down_ratio > d_thr["freeze_p90"])
            or (median_pct is not None and median_pct <= m_thr["freeze_p10"])
            or (le_minus_5_ratio is not None and le_minus_5_ratio >= l5_thr["stampede_p93"])
        )

    yday_lu_med = parse_finite_float(yesterday_limit_up_median_pct)
    if up_ratio is None or turnover_ratio is None or yday_lu_med is None:
        weak_repair_tag: bool | None = None
        weak_repair_status = "unverified"
    else:
        weak_repair_tag = bool(
            up_ratio > d_thr["weak_repair_up_ratio_floor"]
            and turnover_ratio < t_thr["shrink_p10"]
            and yday_lu_med <= 0.0
        )
        weak_repair_status = "verified"

    microcap_info = (style_regime or {}).get("microcap_risk") if isinstance(style_regime, dict) else None
    if isinstance(microcap_info, dict) and isinstance(microcap_info.get("state"), str):
        microcap_stampede_risk: bool | None = microcap_info["state"] == "microcap_stampede_risk"
    else:
        microcap_stampede_risk = None

    if sc_bj_delta is None:
        sc_bj_flow_tag = "unverified"
    elif sc_bj_delta <= s_thr["outflow_p10"]:
        sc_bj_flow_tag = "outflow"
    elif sc_bj_delta >= s_thr["crowded_inflow_p90"]:
        sc_bj_flow_tag = "crowded_inflow"
    else:
        sc_bj_flow_tag = "normal"

    return {
        "extreme_panic_tag": extreme_panic_tag,
        "weak_repair_tag": weak_repair_tag,
        "weak_repair_status": weak_repair_status,
        "yesterday_limit_up_median_pct": round(yday_lu_med, 4) if yday_lu_med is not None else None,
        "microcap_stampede_risk": microcap_stampede_risk,
        "sc_bj_flow_tag": sc_bj_flow_tag,
    }


# ------------------------------------------------------------------ 5. Sector Rotation & Optional Panel

def _check_sector_heatmap_envelope(
    payload: Any,
    *,
    endpoint_label: str,
    as_of_trade_date: str,
    gaps: list[str],
) -> bool:
    """Validate sector-heatmap rotation payload freshness, HTTP status, and trade-date alignment."""
    if not isinstance(payload, dict):
        gaps.append(f"{endpoint_label}_invalid_payload")
        return False
    http_status = payload.get("http_status")
    if isinstance(http_status, int) and http_status >= 400:
        err_cat = sanitize_gap_text(payload.get("error_category") or f"http_{http_status}", max_len=48)
        gaps.append(f"{endpoint_label}_http_error({http_status}:{err_cat})")
        return False
    err_cat_raw = str(payload.get("error_category") or "").strip().lower()
    if err_cat_raw:
        gaps.append(f"{endpoint_label}_error({sanitize_gap_text(err_cat_raw, max_len=48)})")
        return False
    if payload.get("stale") is True:
        gaps.append(f"{endpoint_label}_stale(stale=true)")
        return False
    coll_state = str(payload.get("collection_state") or "").strip().lower()
    if coll_state in ("warming", "stale", "error", "failed"):
        gaps.append(f"{endpoint_label}_collection_state({coll_state})")
        return False
    obs_as_of = str(payload.get("as_of") or "")[:10]
    if _ISO_DATE_RE.fullmatch(obs_as_of) and obs_as_of != as_of_trade_date:
        gaps.append(f"{endpoint_label}_date_mismatch(as_of={obs_as_of}, expected={as_of_trade_date})")
        return False
    return True


def _summarize_rotation_daily(payload: Any, *, top_n: int = 10) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return None
    parsed_rows: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip()
        name = str(row.get("name") or "").strip()
        if not code:
            continue
        abs_perf = row.get("absolute_performance_pct") if isinstance(row.get("absolute_performance_pct"), dict) else {}
        rel_perf = row.get("relative_performance_pct") if isinstance(row.get("relative_performance_pct"), dict) else {}
        lf = row.get("leader_frequency") if isinstance(row.get("leader_frequency"), dict) else {}
        stage_obj = row.get("stage") if isinstance(row.get("stage"), dict) else {}
        parsed_rows.append({
            "code": code,
            "name": name or code,
            "return_1d_pct": parse_finite_float(abs_perf.get("1d")),
            "return_5d_pct": parse_finite_float(abs_perf.get("5d")),
            "return_20d_pct": parse_finite_float(abs_perf.get("20d")),
            "rel_20d_pct": parse_finite_float(rel_perf.get("20d")),
            "leader_frequency_pct": parse_finite_float(lf.get("frequency_pct")),
            "sector_stage": stage_obj.get("stage") if isinstance(stage_obj.get("stage"), str) else None,
        })

    by_rel20 = sorted(
        [r for r in parsed_rows if r["rel_20d_pct"] is not None],
        key=lambda r: float(r["rel_20d_pct"]),
        reverse=True,
    )
    by_leader = sorted(
        [r for r in parsed_rows if r["leader_frequency_pct"] is not None],
        key=lambda r: (
            float(r["leader_frequency_pct"]),
            float(r["rel_20d_pct"]) if r["rel_20d_pct"] is not None else -1e9,
        ),
        reverse=True,
    )
    return {
        "as_of": payload.get("as_of"),
        "snapshot_id": payload.get("snapshot_id"),
        "universe": payload.get("universe") or "ths_industry",
        "universe_scope": "ths_industry_320",
        "row_count": len(parsed_rows),
        "top_relative_20d": by_rel20[:top_n],
        "top_leader_frequency": by_leader[:top_n],
        "bottom_relative_20d": list(reversed(by_rel20[-5:])) if len(by_rel20) >= 5 else [],
    }


def _summarize_rotation_quadrant(
    payload: Any,
    *,
    as_of_trade_date: str,
    gaps: list[str],
    max_per_bucket: int = 12,
) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    rows = payload.get("rows")
    if not isinstance(rows, list):
        return None

    coverage = payload.get("coverage") if isinstance(payload.get("coverage"), dict) else {}
    covered_sessions = coverage.get("covered_sessions")
    if isinstance(covered_sessions, int) and covered_sessions < 20:
        gaps.append(f"sector_quadrant_insufficient_sessions({covered_sessions}<20)")

    buckets: dict[str, list[dict[str, Any]]] = {
        "strong_improving": [],
        "strong_weakening": [],
        "weak_improving": [],
        "weak_weakening": [],
    }
    deteriorating: list[dict[str, Any]] = []
    strengthening: list[dict[str, Any]] = []
    unverified_count = 0
    latest_dates: set[str] = set()
    prev_dates: set[str] = set()

    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip()
        name = str(row.get("name") or "").strip() or code
        points = row.get("points")
        if not code or not isinstance(points, list) or not points:
            unverified_count += 1
            continue
        # Strictly filter points <= as_of_trade_date to prevent lookahead during historical replay.
        sorted_pts = sorted(
            [
                p for p in points
                if isinstance(p, dict)
                and isinstance(p.get("date"), str)
                and p["date"][:10] <= as_of_trade_date
            ],
            key=lambda p: p["date"],
        )
        if not sorted_pts:
            unverified_count += 1
            continue
        curr = sorted_pts[-1]
        curr_q = curr.get("quadrant")
        if curr_q not in VALID_QUADRANTS:
            unverified_count += 1
            continue
        curr_date = curr["date"][:10]
        latest_dates.add(curr_date)
        entry = {
            "code": code,
            "name": name,
            "date": curr_date,
            "x": parse_finite_float(curr.get("x")),
            "y": parse_finite_float(curr.get("y")),
        }
        buckets[curr_q].append(entry)

        if len(sorted_pts) >= 2:
            prev = sorted_pts[-2]
            prev_q = prev.get("quadrant")
            if prev_q in VALID_QUADRANTS:
                prev_date = prev["date"][:10]
                prev_dates.add(prev_date)
                if prev_q == "strong_improving" and curr_q == "strong_weakening":
                    deteriorating.append({
                        "code": code,
                        "name": name,
                        "prev_date": prev_date,
                        "curr_date": curr_date,
                        "from": prev_q,
                        "to": curr_q,
                        "x": entry["x"],
                        "y": entry["y"],
                    })
                elif prev_q == "weak_improving" and curr_q == "strong_improving":
                    strengthening.append({
                        "code": code,
                        "name": name,
                        "prev_date": prev_date,
                        "curr_date": curr_date,
                        "from": prev_q,
                        "to": curr_q,
                        "x": entry["x"],
                        "y": entry["y"],
                    })

    for q_name in buckets:
        buckets[q_name].sort(key=lambda r: float(r["x"]) if r["x"] is not None else -1e9, reverse=True)
    deteriorating.sort(key=lambda r: float(r["y"]) if r["y"] is not None else 1e9)
    strengthening.sort(key=lambda r: float(r["y"]) if r["y"] is not None else -1e9, reverse=True)

    return {
        "as_of": payload.get("as_of"),
        "snapshot_id": payload.get("snapshot_id"),
        "universe_scope": "ths_industry_320",
        "covered_sessions": covered_sessions,
        "latest_point_date": max(latest_dates) if latest_dates else None,
        "prev_point_date": max(prev_dates) if prev_dates else None,
        "counts": {k: len(v) for k, v in buckets.items()},
        "unverified_count": unverified_count,
        "buckets": {k: v[:max_per_bucket] for k, v in buckets.items()},
        "transitions": {
            "strong_improving_to_strong_weakening": deteriorating[:20],
            "strong_improving_to_strong_weakening_count": len(deteriorating),
            "weak_improving_to_strong_improving": strengthening[:20],
            "weak_improving_to_strong_improving_count": len(strengthening),
        },
    }


def _summarize_sector_panel_ma20(
    panel_path: str | Path,
    *,
    as_of_trade_date: str,
) -> tuple[dict[str, Any] | None, list[str]]:
    gaps: list[str] = []
    path = Path(panel_path).expanduser()
    if not path.is_file():
        gaps.append(f"sector_panel_not_found: {path.name}")
        return None, gaps
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        gaps.append(f"sector_panel_unreadable: {sanitize_gap_text(exc, max_len=100)}")
        return None, gaps
    if not isinstance(payload, dict) or not isinstance(payload.get("sectors"), list):
        gaps.append("sector_panel_invalid_schema")
        return None, gaps

    panel_as_of = str(payload.get("as_of") or "")[:10] or None
    panel_is_stale = bool(panel_as_of is not None and panel_as_of != as_of_trade_date)
    if panel_is_stale:
        gaps.append(f"sector_panel_date_mismatch(panel_as_of={panel_as_of}, expected={as_of_trade_date})")

    sector_rows: list[dict[str, Any]] = []
    for sec in payload["sectors"]:
        if not isinstance(sec, dict):
            continue
        code = str(sec.get("code") or "").strip()
        if not code.startswith("881") or not code.endswith(".TI"):
            continue
        name = str(sec.get("name") or code).strip()
        members = sec.get("members")
        ma20_pct: float | None = None
        valid_members = 0
        above_members = 0
        total_members = len(members) if isinstance(members, list) else 0
        coverage_status = "unverified"

        if isinstance(members, list) and members:
            for member in members:
                if not isinstance(member, dict):
                    continue
                bars = member.get("bars")
                if not isinstance(bars, list):
                    continue
                # Strictly truncate member bars <= as_of_trade_date (anti-lookahead).
                closes = [
                    c
                    for bar in sorted(
                        [
                            b for b in bars
                            if isinstance(b, dict)
                            and isinstance(b.get("date"), str)
                            and b["date"][:10] <= as_of_trade_date
                        ],
                        key=lambda b: b["date"],
                    )
                    if (c := parse_finite_float(bar.get("close"))) is not None and c > 0
                ]
                if len(closes) >= 20:
                    valid_members += 1
                    ma20 = statistics.fmean(closes[-20:])
                    if closes[-1] >= ma20:
                        above_members += 1
            if total_members > 0 and valid_members / total_members >= MIN_PANEL_MEMBER_COVERAGE:
                ma20_pct = round(above_members / valid_members * 100.0, 2)
                coverage_status = "verified"
        elif sec.get("ma20_breadth_pct") is not None:
            val = parse_finite_float(sec.get("ma20_breadth_pct"))
            if val is not None:
                ma20_pct = round(val, 2)
                coverage_status = "verified"

        sector_rows.append({
            "code": code,
            "name": name,
            "ma20_breadth_pct": ma20_pct,
            "coverage_status": coverage_status,
            "valid_members": valid_members,
            "total_members": total_members,
        })

    valid_rows = [r for r in sector_rows if r["ma20_breadth_pct"] is not None]
    valid_rows.sort(key=lambda r: float(r["ma20_breadth_pct"]), reverse=True)
    return {
        "as_of": panel_as_of,
        "is_stale": panel_is_stale,
        "ma20_scope": "ths_industry_l2_90",
        "scope_isolation_note": "90个同花顺二级行业(881*.TI) MA20宽度，独立呈现，绝不与320行业轮动榜单跨口径混拼",
        "sector_count": len(sector_rows),
        "valid_ma20_count": len(valid_rows),
        "top_ma20_breadth": valid_rows[:10],
        "bottom_ma20_breadth": list(reversed(valid_rows[-5:])) if len(valid_rows) >= 5 else [],
    }, gaps


def collect_sector_rotation(
    *,
    as_of_trade_date: str,
    sector_heatmap_url: str | None = None,
    sector_panel_json: str | Path | None = None,
    http_get: Callable[[str, float], str] | None = None,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> tuple[dict[str, Any], list[str]]:
    """Collect zero-cross-caliber sector rotation summary (daily + snapshot-pinned quadrant; skips 60d observations)."""
    gaps: list[str] = []
    net_fn = http_get or _default_http_get
    base = validate_loopback_base_url(
        sector_heatmap_url or os.environ.get("SECTOR_HEATMAP_BASE_URL") or DEFAULT_SECTOR_HEATMAP_URL
    )

    daily_payload: Any = None
    quadrant_payload: Any = None
    pinned_snapshot_id: str | None = None

    try:
        raw_daily = _http_json(f"{base}/api/rotation/daily?universe=industry&limit=400", net_fn, timeout)
        if _check_sector_heatmap_envelope(
            raw_daily,
            endpoint_label="sector_heatmap_rotation_daily",
            as_of_trade_date=as_of_trade_date,
            gaps=gaps,
        ):
            daily_payload = raw_daily
            sid = raw_daily.get("snapshot_id")
            if isinstance(sid, str) and sid.strip():
                pinned_snapshot_id = sid.strip()
    except Exception as exc:
        gaps.append(f"sector_heatmap_rotation_daily_unavailable: {sanitize_gap_text(exc, max_len=100)}")

    quad_url = f"{base}/api/rotation/quadrant?universe=industry&limit=400"
    if pinned_snapshot_id:
        quad_url += f"&snapshot_id={urllib.parse.quote(pinned_snapshot_id, safe='')}"
    try:
        raw_quad = _http_json(quad_url, net_fn, timeout)
        if _check_sector_heatmap_envelope(
            raw_quad,
            endpoint_label="sector_heatmap_rotation_quadrant",
            as_of_trade_date=as_of_trade_date,
            gaps=gaps,
        ):
            quadrant_payload = raw_quad
    except Exception as exc:
        gaps.append(f"sector_heatmap_rotation_quadrant_unavailable: {sanitize_gap_text(exc, max_len=100)}")

    daily_summary = _summarize_rotation_daily(daily_payload) if daily_payload is not None else None
    quadrant_summary = (
        _summarize_rotation_quadrant(quadrant_payload, as_of_trade_date=as_of_trade_date, gaps=gaps)
        if quadrant_payload is not None
        else None
    )

    panel_ma20: dict[str, Any] | None = None
    if sector_panel_json is not None:
        panel_ma20, panel_gaps = _summarize_sector_panel_ma20(
            sector_panel_json,
            as_of_trade_date=as_of_trade_date,
        )
        gaps.extend(panel_gaps)

    return {
        "universe_scope": "ths_industry_320",
        "observations_bypassed": True,
        "observations_bypass_reason": "sector-heatmap /api/rotation/observations 当前缺少60日历史返空，显式绕开",
        "daily": daily_summary,
        "quadrant": quadrant_summary,
        "sector_panel_ma20": panel_ma20,
    }, gaps


# ------------------------------------------------------------------ 6. Top-level Builder & CLI

def _resolve_default_trade_date(current: dt.datetime, runtime_dir: Path) -> str:
    today_iso = current.date().isoformat()
    try:
        code, info = check_trading_day(today_iso, runtime_dir=runtime_dir, allow_refresh=False)
        if code == 1 and isinstance(info.get("prev_trade_date"), str) and info["prev_trade_date"]:
            return info["prev_trade_date"]
    except Exception:
        pass
    return today_iso


def build_regime_context(
    *,
    trade_date: str | None = None,
    runtime_dir: str | Path | None = None,
    sector_heatmap_url: str | None = None,
    sector_panel_json: str | Path | None = None,
    skip_index_fetch: bool = False,
    force_refresh_index: bool = False,
    offline_fixture: str | Path | None = None,
    yesterday_limit_up_median_pct: float | None = None,
    lock_path: str | Path | None = None,
    query_fn: Callable[..., list[dict[str, Any]]] | None = None,
    index_fetcher: Callable[[str, int, int], list[dict[str, Any]]] | None = None,
    http_get: Callable[[str, float], str] | None = None,
    write_output: bool = True,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Build and atomically persist close-only MarketRegimeContract JSON."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    resolved_dir = resolve_runtime_dir(runtime_dir)
    as_of_trade_date = (
        dt.date.fromisoformat(trade_date.strip()).isoformat()
        if trade_date is not None
        else _resolve_default_trade_date(current, resolved_dir)
    )

    eff_query_fn = query_fn
    eff_index_fetcher = index_fetcher
    eff_http_get = http_get
    eff_force_refresh = force_refresh_index

    # Unpack offline_fixture into clean in-memory callbacks at the boundary (zero fixture branching downstream).
    if offline_fixture is not None:
        fixture_data = json.loads(Path(offline_fixture).expanduser().read_text(encoding="utf-8"))
        if not isinstance(fixture_data, dict):
            raise ValueError("offline fixture must be a JSON object")

        if "index_bars" in fixture_data and isinstance(fixture_data["index_bars"], dict) and eff_index_fetcher is None:
            fx_bars = fixture_data["index_bars"]
            eff_force_refresh = True

            def _fixture_index_fetcher(code: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
                safe = code.replace(".", "_")
                rows = fx_bars.get(code) or fx_bars.get(safe) or []
                return list(rows) if isinstance(rows, list) else []

            eff_index_fetcher = _fixture_index_fetcher

        if "duckdb_row" in fixture_data and eff_query_fn is None:
            fx_row = fixture_data["duckdb_row"]
            eff_query_fn = lambda sql, **kw: ([fx_row] if isinstance(fx_row, dict) else [])

        if eff_http_get is None:
            fx_daily = fixture_data.get("rotation_daily")
            fx_quad = fixture_data.get("rotation_quadrant")

            def _fixture_http_get(url: str, timeout: float = DEFAULT_HTTP_TIMEOUT) -> str:
                if "/api/rotation/daily" in url and fx_daily is not None:
                    return json.dumps(fx_daily, ensure_ascii=False)
                if "/api/rotation/quadrant" in url and fx_quad is not None:
                    return json.dumps(fx_quad, ensure_ascii=False)
                raise RuntimeError("offline_fixture mode disables live HTTP")

            eff_http_get = _fixture_http_get

        if yesterday_limit_up_median_pct is None and "yesterday_limit_up_median_pct" in fixture_data:
            yesterday_limit_up_median_pct = parse_finite_float(fixture_data.get("yesterday_limit_up_median_pct"))

    if yesterday_limit_up_median_pct is None:
        yesterday_limit_up_median_pct = _load_close_yesterday_limit_up_median(as_of_trade_date, resolved_dir)

    # 1. Serial index history cache sync.
    index_bars, index_cache_meta, idx_gaps = sync_index_history_cache(
        as_of_trade_date,
        runtime_dir=resolved_dir,
        skip_fetch=skip_index_fetch,
        force_refresh=eff_force_refresh,
        index_fetcher=eff_index_fetcher,
        now=current,
    )

    # 2. Local DuckDB close breadth (under serial file lock).
    breadth, qfq_latest_date, qfq_is_stale, db_gaps = query_duckdb_close_breadth(
        as_of_trade_date,
        lock_path=lock_path,
        query_fn=eff_query_fn,
    )

    # 3. Converged 2-axis + 1-risk-flag style regime.
    style_regime, style_gaps = evaluate_style_regime(index_bars, as_of_trade_date)

    # 4. Orthogonal read-only market_tags (refuses cross-date mixing when breadth is stale).
    market_tags = evaluate_market_tags(
        breadth,
        style_regime,
        yesterday_limit_up_median_pct=yesterday_limit_up_median_pct,
    )

    # 5. Mainline sector rotation (strictly date-aligned and snapshot-pinned).
    sector_rotation, rot_gaps = collect_sector_rotation(
        as_of_trade_date=as_of_trade_date,
        sector_heatmap_url=sector_heatmap_url,
        sector_panel_json=sector_panel_json,
        http_get=eff_http_get,
    )

    is_stale_for_trade_date = bool(qfq_is_stale or style_regime.get("is_stale"))
    gaps = [*idx_gaps, *db_gaps, *style_gaps, *rot_gaps]
    out_path = regime_context_path(as_of_trade_date, runtime_dir=resolved_dir)

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "privacy_scope": "public_market_only",
        "applicable_session": APPLICABLE_SESSION,
        "as_of_trade_date": as_of_trade_date,
        "qfq_latest_date": qfq_latest_date,
        "is_stale_for_trade_date": is_stale_for_trade_date,
        "generated_at": current.isoformat(timespec="seconds"),
        "survivorship_note": SURVIVORSHIP_NOTE,
        "close_breadth": breadth,
        "style_regime": style_regime,
        "market_tags": market_tags,
        "sector_rotation": sector_rotation,
        "index_history_cache": index_cache_meta,
        "gaps": gaps,
        "disclaimer": "仅供理论学习和理论练习使用，不构成投资建议",
    }

    if write_output:
        _fail_closed_privacy_write(out_path, payload)
        payload["output_path"] = str(out_path)

    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build close-only MarketRegimeContract JSON & sync 8-index history cache"
    )
    parser.add_argument(
        "--trade-date",
        default=None,
        help="Target close trade date YYYY-MM-DD in Asia/Shanghai (default: latest trading day)",
    )
    parser.add_argument(
        "--runtime-dir",
        default=None,
        help="Override runtime dir (default ~/.local/share/modebot-intraday, must be outside git)",
    )
    parser.add_argument(
        "--sector-heatmap-url",
        default=None,
        help="Override loopback sector-heatmap base URL (default http://127.0.0.1:18975)",
    )
    parser.add_argument(
        "--sector-panel-json",
        default=None,
        help="Optional build_sector_panel.py JSON for separate ths_industry_l2_90 MA20 breadth",
    )
    parser.add_argument(
        "--skip-index-fetch",
        action="store_true",
        help="Use existing local index_history_cache only without calling hithink-finance index history",
    )
    parser.add_argument(
        "--force-refresh-index",
        action="store_true",
        help="Force refresh local index_history_cache (e.g. post-close overwrite)",
    )
    parser.add_argument(
        "--offline-fixture",
        default=None,
        help="Path to offline JSON fixture for deterministic unit testing",
    )
    parser.add_argument(
        "--yesterday-limit-up-median-pct",
        type=float,
        default=None,
        help="Optional yesterday ex-ST limit-up median pct for weak_repair_tag verification",
    )
    parser.add_argument(
        "--lock-path",
        default=None,
        help="Optional DuckDB file lock path override",
    )
    args = parser.parse_args(argv)

    try:
        result = build_regime_context(
            trade_date=args.trade_date,
            runtime_dir=args.runtime_dir,
            sector_heatmap_url=args.sector_heatmap_url,
            sector_panel_json=args.sector_panel_json,
            skip_index_fetch=args.skip_index_fetch,
            force_refresh_index=args.force_refresh_index,
            offline_fixture=args.offline_fixture,
            yesterday_limit_up_median_pct=args.yesterday_limit_up_median_pct,
            lock_path=args.lock_path,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
