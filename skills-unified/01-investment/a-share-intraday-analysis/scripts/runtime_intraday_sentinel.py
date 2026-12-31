#!/usr/bin/env python3
"""Zero-LLM intraday event sentinel & 3-phase race-proof queue (local chat only).

STRICT BOUNDARIES:
  * Zero LLM calls; deterministic rule engine only.
  * Every generated event is hard-locked to `delivery_channel="local_chat_only"`
    and `allow_feishu=False`. Contains zero Feishu/Slack/public webhook senders.
  * Heartbeat counters (`sentinel_stats_YYYY-MM-DD.json` and `heartbeat` output)
    contain strictly integer counters with zero stock codes, names, costs, or PnL.
  * State directory defaults to `~/.local/share/modebot-intraday/sentinel/`
    (overridable via `--state-dir` / `MODEBOT_SENTINEL_DIR`, refused inside Git repos),
    with 0700 directories, 0600 files, `fcntl.flock`, and atomic `os.replace` writes.

Subcommands:
  * refresh-ma-cache  Read-only DuckDB query (`bar_date < trade_date`) for MA10 &
                      T-1 5-day average turnover static track classification.
  * precheck          Zero-network calendar/session gate -> short-timeout bounded
                      evaluation of 4 event classes -> atomic queue enqueue (no early
                      cooldown/quota mutation). Exit 0 if consumable event exists, else 1.
  * claim             Lease oldest pending (or expired-lease retry<1) event for 10m
                      under flock, cleaning TTL-expired (15m) events first.
  * ack               Mark delivered (writes 120m cooldown & daily quota) or failed
                      (releases lease for <=1 retry or dead-letters, never locks cooldown).
  * heartbeat         Print single-line privacy-free integer heartbeat summary.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import email.utils
import fcntl
import hashlib
import json
import math
import os
import re
import sqlite3
import statistics
import sys
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator
from zoneinfo import ZoneInfo

from runtime_calendar import (
    ENV_RUNTIME_DIR,
    _is_inside_git_repo,
    atomic_write_text,
    check_trading_day,
    ensure_private_dir,
    load_cached_calendar,
    normalize_date_str,
    resolve_runtime_dir,
)
from runtime_duckdb_lock import query_hithink_duckdb_json
from runtime_feishu_deliver import scan_privacy
from runtime_private_holdings import (
    ACTIVE_TURNOVER_THRESHOLD_PCT,
    CONCENTRATION_THRESHOLD_PCT,
    DRAWDOWN_ALERT_THRESHOLD_PCT,
    HS300_TENCENT_SYMBOL,
    _load_portfolio_holdings_module,
    _normalize_thscode,
    _parse_positive_float,
    apply_position_overrides,
    code_to_tencent_symbol,
    compute_portfolio_day_performance,
    detect_ex_dividend_gap,
    extract_hs300_pct,
    fetch_tencent_quotes,
    load_active_overrides,
)
from runtime_public_market import (
    _default_hithink_call,
    _fetch_hithink_breadth,
)
from runtime_regime_context import (
    DEFAULT_SECTOR_HEATMAP_URL,
    MIN_VALID_BREADTH_STOCKS,
    fetch_loopback_json,
    parse_finite_float,
    validate_loopback_base_url,
)
from runtime_research_ledger import SOURCE_LEDGER_FILE, _normalize_handle
from runtime_sector_counter_trend import (
    BOARD_LEADERS_MAX_TIMEOUT_SEC,
    COUNTER_TREND_DEFENSIVE_EXACT_NAMES,
    COUNTER_TREND_SYNONYM_MAP,
    OVERBROAD_SHARED_TOKENS,
    RED_LIGHT_GUARD_NOTE,
    clean_stock_name,
    fetch_board_top_leaders,
    is_counter_trend_defensive_name,
    render_sector_surge_card,
    sector_chain_cooldown_key,
)
from runtime_state_chain import _read_jsonl

SHANGHAI = ZoneInfo("Asia/Shanghai")
ENV_SENTINEL_DIR = "MODEBOT_SENTINEL_DIR"
DEFAULT_FINAGENT_DB = Path.home() / ".finagent" / "finagent_monitor_v3.db"
CLI = "hithink-finance"

# Queue & quota constants
EVENT_TTL_SEC = 900          # 15 minutes
EVENT_LEASE_SEC = 600        # 10 minutes
MAX_EVENT_RETRIES = 1
COOLDOWN_SEC = 120 * 60      # 120 minutes
PORTFOLIO_NEG_ALPHA_COOLDOWN_SEC = 180 * 60        # 180 minutes
PORTFOLIO_NEG_ALPHA_UPGRADE_COOLDOWN_SEC = 24 * 3600  # Max 1 severe upgrade per day
HARD_STOP_UPGRADE_COOLDOWN_SEC = 24 * 3600  # Same-tier hard stop at most once per day
DAILY_QUOTA_LIMIT = 8
# Position-domain regular alerts may use at most 6 of the 8 daily slots.
# The remaining 2 stay available for non-position regulars (catalyst_alert,
# quota-consuming market_light_shift, and sector_mainline_surge).
POSITION_QUOTA_EVENT_TYPES = frozenset({"position_defense", "portfolio_negative_alpha"})
NON_POSITION_RESERVED_QUOTA = 2
POSITION_REGULAR_QUOTA_CAP = DAILY_QUOTA_LIMIT - NON_POSITION_RESERVED_QUOTA

# Timeout budgets (total wall-clock <= 10s < Orca --precheck-timeout 15)
TOTAL_PRECHECK_BUDGET_SEC = 10.0
HEATMAP_TIMEOUT_SEC = 2.5
TENCENT_TIMEOUT_SEC = 2.5
HITHINK_SNAPSHOT_TIMEOUT_SEC = 3.0
SQLITE_BUSY_TIMEOUT_SEC = 2.0

# Intraday active windows (CST inclusive).
# Morning extends to 11:30 so emergency alerts (limit_down / P90 / ma_cache_missing)
# can still bypass the 11:25-11:30 avoidance window while regular alerts stop at 11:25.
# Slot 1 (09:26) is naturally excluded by the 09:35 start; the 3 explicit windows below
# cover slots 2-4 (10:30, 11:30, 14:40).
MORNING_WINDOW = (dt.time(9, 35), dt.time(11, 30))
AFTERNOON_WINDOW = (dt.time(13, 5), dt.time(14, 50))

# Explicit intraday avoidance windows for scheduled slots 2-4 (CST inclusive; only emergency events bypass)
AVOIDANCE_WINDOWS: tuple[tuple[dt.time, dt.time], ...] = (
    (dt.time(10, 25), dt.time(10, 35)),
    (dt.time(11, 25), dt.time(11, 30)),
    (dt.time(14, 35), dt.time(14, 45)),
)

MIN_STEP_BUDGET_SEC = 0.3
EVENT_TYPE_PRIORITY: dict[str, int] = {
    "ma_cache_missing": 0,
    "market_light_shift": 1,
    "portfolio_negative_alpha": 2,
    "position_defense": 3,
    "catalyst_alert": 4,
    "sector_mainline_surge": 5,
    "finagent_offline": 6,
}

# Position defense & drawdown-reduction thresholds
BOARD_RAPID_MOVE_THRESHOLDS: dict[str, float] = {
    "main": 4.0,
    "20cm": 6.0,
    "bj": 8.0,
}
INTRADAY_PROMOTION_TURNOVER_PCT = 8.0
PROFIT_PROTECTION_MAX_GAIN_PCT = 2.5
DEEP_LOSS_WARN_PCT = -8.0
DEEP_LOSS_EMERGENCY_PCT = -10.0
PORTFOLIO_NEG_ALPHA_WARN_PP = -2.0
PORTFOLIO_NEG_ALPHA_SEVERE_PP = -3.0

# Exit lifecycle: T+1 lock, two-stage stop, partial take-profit & cross-day trailing highwater
HIGHWATER_FILE = "position_highwater.json"
T_PLUS_1_ACTION_NOTE = "当日 T+1 不可卖，仅列明日开盘/尾盘预案"
HARD_STOP_PCT_BY_BOARD: dict[str, float] = {"main": 6.0, "20cm": 8.0, "bj": 10.0}
TRAILING_ACTIVATION_PCT_BY_BOARD: dict[str, float] = {"main": 5.0, "20cm": 7.0, "bj": 9.0}
TRAILING_DRAWDOWN_PCT_BY_BOARD: dict[str, tuple[float, float]] = {
    "main": (3.5, 5.0),
    "20cm": (4.5, 7.0),
    "bj": (6.0, 8.5),
}
PROFIT_PARTIAL_PCT_YELLOW_RED = 5.0
PROFIT_PARTIAL_PCT_GREEN = 8.0
CLOSE_CONFIRM_START_TIME = dt.time(14, 30)
HIGHWATER_COST_RESET_REL_TOL = 0.03
_TRAILING_TIER_RANK = {None: 0, "warn": 1, "clear": 2}

# Event 2 thresholds (market light shift)
HEATMAP_MIN_COVERAGE_PCT = 95.0
HEATMAP_MAX_STALE_AGE_SEC = 360.0  # Align with :18975 5m cycle + ~1m collection/jitter headroom
RED_DECLINER_SHARE_PCT = 70.0
RED_MEDIAN_RETURN_PCT = -1.0
P90_DECLINER_SHARE_PCT = 83.0
P90_MEDIAN_RETURN_PCT = -2.1
REPAIR_DECLINER_SHARE_PCT = 60.0
REPAIR_MEDIAN_RETURN_PCT = 0.0

# Event 3 catalyst & offline thresholds
FINAGENT_FETCH_LOOKBACK_SEC = 60 * 60     # 60 minutes
FINAGENT_CREATED_LOOKBACK_SEC = 6 * 3600  # 6 hours
FINAGENT_OFFLINE_THRESHOLD_SEC = 45 * 60  # 45 minutes
THEME_MULTI_AUTHOR_WINDOW_SEC = 30 * 60   # 30 minutes
MAX_WATCHLIST_SYMBOLS = 50

# Event 4: 15-minute concept mainline acceleration (non-position reserved quota).
SECTOR_SURGE_START_TIME = dt.time(9, 45)
SECTOR_SURGE_COOLDOWN_SEC = 180 * 60
SECTOR_SURGE_GLOBAL_COOLDOWN_KEY = "sector_surge:__global__"
SECTOR_SURGE_GLOBAL_COOLDOWN_SEC = 45 * 60
SECTOR_SURGE_TIMEOUT_SEC = 3.0
SECTOR_SURGE_DAILY_CAP = 2
SECTOR_SURGE_MATRIX_LIMIT = 400
AMBIGUOUS_CONCEPT_ENGLISH_TERMS: frozenset[str] = frozenset({"etc", "mr"})
SECTOR_SURGE_WAIT_WINDOW_STATUSES: frozenset[str] = frozenset({"provisional", "partial", "warming_up", "pending"})
SECTOR_SURGE_MIN_AMOUNT_EARLY_YUAN = 3_000_000_000.0
SECTOR_SURGE_MIN_AMOUNT_MID_YUAN = 6_000_000_000.0
SECTOR_SURGE_MIN_AMOUNT_AFTERNOON_YUAN = 10_000_000_000.0
SECTOR_SURGE_MIN_ABS_RET_PCT = 1.5
SECTOR_SURGE_MIN_REL_STRENGTH_PCT = 1.0
SECTOR_SURGE_MIN_DAILY_CHANGE_PCT = 2.0
SECTOR_SURGE_TOP_N = 1
SECTOR_SURGE_CATALYST_LOOKBACK_SEC = 24 * 3600
SECTOR_SURGE_FUTURE_SKEW_SEC = 60.0
# Same noise口径 as quant-stock-selection/scripts/sync_concept_constituents.py.
SECTOR_SURGE_NOISE_SUBSTRINGS: tuple[str, ...] = (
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

# Event 4B: Counter-trend alpha sector detection (shares Event 4 quota & cooldown pool).
SECTOR_SURGE_CHANNEL_DAILY_CAP = 1  # 4A and 4B each guarantee 1 slot within SECTOR_SURGE_DAILY_CAP (2)
COUNTER_TREND_START_TIME = dt.time(10, 0)
COUNTER_TREND_LUNCH_START = dt.time(11, 30)
COUNTER_TREND_AFTERNOON_START = dt.time(13, 0)
COUNTER_TREND_WEAK_BENCHMARK_PCT = -0.5
COUNTER_TREND_WEAK_MARKET_DECLINER_PCT = 60.0
COUNTER_TREND_MIN_ALPHA_PCT = 2.0
COUNTER_TREND_MIN_DAILY_CHANGE_PCT = 0.5
COUNTER_TREND_MIN_AMOUNT_EARLY_YUAN = 3_000_000_000.0      # 10:00-10:30 >= 30亿
COUNTER_TREND_MIN_AMOUNT_MID_YUAN = 5_000_000_000.0        # 10:30-13:00 >= 50亿
COUNTER_TREND_MIN_AMOUNT_AFTERNOON_YUAN = 8_000_000_000.0  # >= 13:00 >= 80亿
COUNTER_TREND_MAX_DECLINER_SHARE_PCT = 35.0
COUNTER_TREND_MIN_VALID_QUOTE_COUNT = 5
COUNTER_TREND_EXTREME_FALLBACK_MIN_ALPHA_PCT = 4.5
COUNTER_TREND_EXTREME_FALLBACK_MIN_DAILY_PCT = 2.0
COUNTER_TREND_EXTREME_FALLBACK_MAX_DECLINER_PCT = 30.0
COUNTER_TREND_MAX_FINAGENT_ROWS = 5000

GENERIC_SECTOR_BLOCKLIST: frozenset[str] = frozenset({
    "机器人", "软件", "汽车", "算力", "ai", "芯片", "医药", "化工",
    "半导体", "新能源", "光伏", "军工", "消费", "金融", "地产", "银行",
    "券商", "有色", "煤炭", "电力", "传媒", "通信", "电子", "机械",
    "农业", "环保", "科技", "互联网", "人工智能",
})

HARD_CATALYST_VERBS: tuple[str, ...] = (
    "发布", "签约", "中标", "获批", "涨价", "制裁", "收购", "停产",
    "反制", "关税", "禁令", "断供", "扩产", "减产", "并购", "重整",
    "复牌", "停牌", "暴雷", "立案", "退市", "裁员", "违约",
)
COUNTER_TREND_NEGATIVE_CATALYST_VERBS: frozenset[str] = frozenset({
    "暴雷", "立案", "退市", "裁员", "违约", "停牌",
})
COUNTER_TREND_HARD_CATALYST_VERBS: tuple[str, ...] = tuple(
    v for v in HARD_CATALYST_VERBS if v not in COUNTER_TREND_NEGATIVE_CATALYST_VERBS
)

_CODE6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_HEARTBEAT_CODE_RE = re.compile(r"(?<!\d)\d{6}(?!\d)")
_HEARTBEAT_FORBIDDEN_WORDS: tuple[str, ...] = (
    "持仓", "成本", "浮盈", "浮亏", "盈亏", "仓位", "账户", "positions", "holdings", "t1_cost", "pnl",
)


# ------------------------------------------------------------------ Common helpers

def _parse_float(value: Any) -> float | None:
    return parse_finite_float(value)


def _parse_iso_dt(raw: Any, *, default_tz: dt.tzinfo = SHANGHAI) -> dt.datetime | None:
    if isinstance(raw, dt.datetime):
        return raw.replace(tzinfo=default_tz).astimezone(SHANGHAI) if raw.tzinfo is None else raw.astimezone(SHANGHAI)
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%a %b %d %H:%M:%S %z %Y"):
            try:
                parsed = dt.datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            try:
                parsed = email.utils.parsedate_to_datetime(text)
            except (TypeError, ValueError, IndexError):
                return None
            if parsed is None:
                return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=default_tz).astimezone(SHANGHAI)
    return parsed.astimezone(SHANGHAI)


def _is_truthy_stale(val: Any) -> bool:
    if isinstance(val, str):
        return val.strip().lower() not in ("", "false", "0", "no")
    return bool(val)


def resolve_sentinel_dir(
    state_dir: str | Path | None = None,
    *,
    runtime_dir: str | Path | None = None,
) -> Path:
    """Resolve sentinel state directory (default ~/.local/share/modebot-intraday/sentinel)."""
    if state_dir is not None:
        target = Path(state_dir).expanduser().resolve()
    elif os.environ.get(ENV_SENTINEL_DIR):
        target = Path(os.environ[ENV_SENTINEL_DIR]).expanduser().resolve()
    else:
        target = resolve_runtime_dir(runtime_dir) / "sentinel"
    if _is_inside_git_repo(target):
        raise ValueError(f"sentinel state directory must be outside any git repository: {target}")
    return target


def _resolve_aux_runtime_dir(
    runtime_dir: str | Path | None,
    state_dir: Path,
) -> Path:
    if runtime_dir is not None:
        return resolve_runtime_dir(runtime_dir)
    if os.environ.get(ENV_RUNTIME_DIR):
        return resolve_runtime_dir(None)
    # If caller isolated --state-dir outside default home, prefer sibling/parent only when it looks like runtime_dir.
    default_sentinel = (Path.home() / ".local" / "share" / "modebot-intraday" / "sentinel").resolve()
    if state_dir != default_sentinel:
        return state_dir
    return resolve_runtime_dir(None)


@contextlib.contextmanager
def _sentinel_lock(state_dir: Path) -> Iterator[None]:
    ensure_private_dir(state_dir)
    lock_path = state_dir / ".sentinel.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


@contextlib.contextmanager
def _highwater_lock(aux_dir: Path) -> Iterator[None]:
    """Lock position_highwater.json. Callers must already hold `_sentinel_lock`."""
    ensure_private_dir(aux_dir)
    lock_path = aux_dir / ".highwater.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _read_json_safe(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def sentinel_ma_cache_path(trade_date: str, state_dir: Path) -> Path:
    return state_dir / f"ma_cache_{trade_date}.json"


def sentinel_stats_path(trade_date: str, state_dir: Path) -> Path:
    return state_dir / f"sentinel_stats_{trade_date}.json"


def sentinel_state_path(trade_date: str, state_dir: Path) -> Path:
    return state_dir / f"sentinel_state_{trade_date}.json"


def position_highwater_path(aux_dir: Path) -> Path:
    return aux_dir / HIGHWATER_FILE


def _read_position_highwater(aux_dir: Path) -> tuple[dict[str, dict[str, Any]], str]:
    """Return (records, status) where status is missing, ok, or corrupt."""
    path = position_highwater_path(aux_dir)
    if not path.is_file():
        return {}, "missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}, "corrupt"
    if not isinstance(data, dict):
        return {}, "corrupt"
    raw = data.get("positions")
    if raw is None:
        return {}, "ok"
    if not isinstance(raw, dict):
        return {}, "corrupt"
    records = {str(k): dict(v) for k, v in raw.items() if isinstance(k, str) and isinstance(v, dict)}
    return records, "ok"


def _backup_corrupt_highwater(aux_dir: Path) -> None:
    src = position_highwater_path(aux_dir)
    if not src.is_file():
        return
    dst = src.with_name(src.name + ".corrupt")
    try:
        dst.write_bytes(src.read_bytes())
        os.chmod(dst, 0o600)
    except OSError:
        return


def _load_position_highwater(aux_dir: Path) -> dict[str, dict[str, Any]]:
    records, _status = _read_position_highwater(aux_dir)
    return records


_HIGHWATER_RESET_REASONS = frozenset({"cost_changed_gt_3pct", "decision_id_changed"})


def _merge_highwater_record(disk: dict[str, Any] | None, cand: dict[str, Any]) -> dict[str, Any]:
    """Monotonic peak merge. Alert flags stay on the disk record until ack commits them.

    A cost or decision reset replaces the peak. An ex-dividend rebase keeps the
    session peak and does not max it with the pre-rights disk peak.
    """
    cand_clean = {k: v for k, v in cand.items() if k != "peak_rebase"}
    if not isinstance(disk, dict):
        return cand_clean
    if cand.get("reset_reason") in _HIGHWATER_RESET_REASONS:
        out = dict(cand_clean)
        out["first_profit_alerted"] = False
        out["trailing_alerted_tier"] = None
        out["ex_dividend_shield"] = False
        return out
    if cand.get("peak_rebase") or cand.get("ex_dividend_shield") is True:
        out = dict(disk)
        out.update(cand_clean)
        out["first_profit_alerted"] = bool(disk.get("first_profit_alerted"))
        disk_tier = disk.get("trailing_alerted_tier")
        out["trailing_alerted_tier"] = disk_tier if disk_tier in ("warn", "clear") else None
        out["ever_above_ma10"] = bool(disk.get("ever_above_ma10")) or bool(cand.get("ever_above_ma10"))
        return out
    out = dict(disk)
    for key, value in cand_clean.items():
        if key in ("first_profit_alerted", "trailing_alerted_tier", "peak_price", "peak_pnl_pct", "ever_above_ma10"):
            continue
        out[key] = value
    disk_peak = _parse_positive_float(disk.get("peak_price"))
    cand_peak = _parse_positive_float(cand.get("peak_price"))
    peaks = [v for v in (disk_peak, cand_peak) if v is not None]
    if peaks:
        out["peak_price"] = round(max(peaks), 4)
        if cand_peak is not None and (disk_peak is None or cand_peak >= disk_peak):
            out["peak_date"] = cand.get("peak_date") or disk.get("peak_date")
    disk_pnl = _parse_float(disk.get("peak_pnl_pct"))
    cand_pnl = _parse_float(cand.get("peak_pnl_pct"))
    pnls = [v for v in (disk_pnl, cand_pnl) if v is not None]
    out["peak_pnl_pct"] = round(max(pnls), 4) if pnls else None
    out["ever_above_ma10"] = bool(disk.get("ever_above_ma10")) or bool(cand.get("ever_above_ma10"))
    out["first_profit_alerted"] = bool(disk.get("first_profit_alerted"))
    disk_tier = disk.get("trailing_alerted_tier")
    out["trailing_alerted_tier"] = disk_tier if disk_tier in ("warn", "clear") else None
    if cand.get("ex_dividend_shield") is False:
        out["ex_dividend_shield"] = False
        if cand.get("reset_reason") in (None, ""):
            out["reset_reason"] = None
    return out


def _commit_highwater_flags(aux_dir: Path, thscode: str, commit: dict[str, Any], now: dt.datetime) -> bool:
    """Persist alert flags only after a delivered ack. Returns True when a record changed."""
    with _highwater_lock(aux_dir):
        records, status = _read_position_highwater(aux_dir)
        if status == "corrupt":
            _backup_corrupt_highwater(aux_dir)
            return False
        rec = records.get(thscode)
        if not isinstance(rec, dict):
            return False
        changed = False
        if commit.get("first_profit_alerted") is True and not rec.get("first_profit_alerted"):
            rec["first_profit_alerted"] = True
            changed = True
        tier = commit.get("trailing_alerted_tier")
        old_tier = rec.get("trailing_alerted_tier")
        if (
            isinstance(tier, str)
            and tier in ("warn", "clear")
            and _TRAILING_TIER_RANK.get(tier, 0) > _TRAILING_TIER_RANK.get(old_tier, 0)
        ):
            rec["trailing_alerted_tier"] = tier
            changed = True
        if changed:
            rec["updated_at"] = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
            records[thscode] = rec
            _write_position_highwater(aux_dir, records, now)
        return changed


def _write_position_highwater(aux_dir: Path, records: dict[str, dict[str, Any]], now: dt.datetime) -> Path:
    path = position_highwater_path(aux_dir)
    payload = {
        "schema_version": 1,
        "updated_at": now.astimezone(SHANGHAI).isoformat(timespec="seconds"),
        "positions": records,
    }
    _write_json_atomic(path, payload)
    return path


def _prev_trade_date(aux_dir: Path, trade_date: str) -> str | None:
    year = int(trade_date[:4])
    merged: set[str] = set()
    for y in (year, year - 1):
        dates, _meta = load_cached_calendar(y, runtime_dir=aux_dir)
        if dates:
            merged.update(dates)
    prior = [d for d in sorted(merged) if d < trade_date]
    return prior[-1] if prior else None


def _market_light_from_state_chain(aux_dir: Path, trade_date: str) -> str | None:
    """Last usable T-1 chain record whose flags.market_light is an official color."""
    chain_path = aux_dir / f"{trade_date}.jsonl"
    if not chain_path.is_file():
        return None
    try:
        records = _read_jsonl(chain_path)
    except (OSError, json.JSONDecodeError):
        return None
    for rec in reversed(records):
        if not isinstance(rec, dict):
            continue
        if str(rec.get("trade_date") or "")[:10] != trade_date:
            continue
        if rec.get("usable_as_baseline") is False:
            continue
        flags = rec.get("flags")
        if not isinstance(flags, dict):
            continue
        light = str(flags.get("market_light") or "").strip().lower()
        if light in ("green", "yellow", "red"):
            return light
    return None


def _resolve_regime_light(aux_dir: Path, trade_date: str) -> tuple[str, bool, str]:
    """Resolve T-1 official market_light. Style fit is never a stand-in. Missing or stale -> +5% fallback."""
    prev = _prev_trade_date(aux_dir, trade_date)
    if prev:
        chain_light = _market_light_from_state_chain(aux_dir, prev)
        if chain_light in ("green", "yellow", "red"):
            return chain_light, False, "state_chain_market_light"
    payload: dict[str, Any] | None = None
    status = "missing_cache"
    try:
        from runtime_regime_context import load_regime_context_cache
        loaded, status, _gap = load_regime_context_cache(
            aux_dir,
            strictly_before_date=trade_date,
            expected_date=prev,
            require_close_only=True,
        )
        payload = loaded if isinstance(loaded, dict) else None
    except Exception:
        payload = None
        status = "missing_cache"
    if status == "loaded" and isinstance(payload, dict) and payload.get("is_stale_for_trade_date") is not True:
        explicit = str(payload.get("market_light") or "").strip().lower()
        if explicit in ("green", "yellow", "red"):
            return explicit, False, "regime_context_market_light"
    return "yellow", True, "fallback_no_t1_regime_light"


def _resolve_hard_stop_level(
    *,
    cost: float | None,
    board_tier: str,
    is_ex_div: bool,
    contract_invalidation_price: float | None,
) -> tuple[float | None, float | None, str, float]:
    """Return (static_stop, effective_stop, basis, stop_pct); stricter (higher) valid stop wins."""
    stop_pct = HARD_STOP_PCT_BY_BOARD.get(board_tier, 6.0)
    static_stop: float | None = None
    if not is_ex_div and cost is not None and cost > 0.0:
        static_stop = round(cost * (1.0 - stop_pct / 100.0), 4)
    contract_stop: float | None = None
    if contract_invalidation_price is not None and contract_invalidation_price > 0.0:
        contract_stop = round(contract_invalidation_price, 4)
    if contract_stop is not None and static_stop is not None:
        if contract_stop >= static_stop:
            return static_stop, contract_stop, "contract_invalidation_price_stricter", stop_pct
        return static_stop, static_stop, "static_board_hard_stop_stricter", stop_pct
    if contract_stop is not None:
        return static_stop, contract_stop, "contract_invalidation_price", stop_pct
    if static_stop is not None:
        return static_stop, static_stop, "static_board_hard_stop", stop_pct
    return static_stop, None, "unavailable", stop_pct


def _events_dir(state_dir: Path) -> Path:
    return ensure_private_dir(state_dir / "events")


def _archive_dir(state_dir: Path) -> Path:
    return ensure_private_dir(state_dir / "archive")


# ------------------------------------------------------------------ Time windows & privacy

def is_in_intraday_window(now: dt.datetime) -> bool:
    t = now.astimezone(SHANGHAI).timetz().replace(tzinfo=None)
    return (MORNING_WINDOW[0] <= t <= MORNING_WINDOW[1]) or (AFTERNOON_WINDOW[0] <= t <= AFTERNOON_WINDOW[1])


def is_in_avoidance_window(now: dt.datetime) -> bool:
    t = now.astimezone(SHANGHAI).timetz().replace(tzinfo=None)
    return any(start <= t <= end for start, end in AVOIDANCE_WINDOWS)


def classify_board_tier(thscode: str) -> str:
    """Classify A-share board tier: 'bj' (±8%), '20cm' (±6%), or 'main' (±4%)."""
    clean = str(thscode or "").strip().upper()
    code6 = clean.split(".", 1)[0] if "." in clean else clean
    if clean.endswith(".BJ") or code6.startswith(("43", "83", "87", "92")):
        return "bj"
    if code6.startswith(("300", "301", "302", "688", "689")):
        return "20cm"
    return "main"


def _assert_heartbeat_privacy(stats: dict[str, Any], line: str) -> None:
    if scan_privacy(stats):
        raise ValueError("heartbeat stats failed privacy gate")
    if _HEARTBEAT_CODE_RE.search(line):
        raise ValueError("heartbeat output must never contain 6-digit stock codes")
    lower = line.lower()
    for word in _HEARTBEAT_FORBIDDEN_WORDS:
        if word in lower:
            raise ValueError(f"heartbeat output contains forbidden word: {word}")


def _default_stats(trade_date: str, now: dt.datetime) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "trade_date": trade_date,
        "updated_at": now.astimezone(SHANGHAI).isoformat(timespec="seconds"),
        "runs": 0,
        "triggered": 0,
        "skipped": 0,
        "errors": 0,
        "degraded": 0,
        "expired": 0,
    }


def _update_stats_unlocked(
    state_dir: Path,
    trade_date: str,
    now: dt.datetime,
    *,
    runs: int = 0,
    triggered: int = 0,
    skipped: int = 0,
    errors: int = 0,
    degraded: int = 0,
    expired: int = 0,
) -> dict[str, Any]:
    path = sentinel_stats_path(trade_date, state_dir)
    existing = _read_json_safe(path)
    stats = _default_stats(trade_date, now)
    if isinstance(existing, dict) and existing.get("trade_date") == trade_date:
        for key in ("runs", "triggered", "skipped", "errors", "degraded", "expired"):
            val = existing.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                stats[key] = val
    stats["runs"] += int(runs)
    stats["triggered"] += int(triggered)
    stats["skipped"] += int(skipped)
    stats["errors"] += int(errors)
    stats["degraded"] += int(degraded)
    stats["expired"] += int(expired)
    stats["updated_at"] = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
    line = format_heartbeat_line(stats)
    _assert_heartbeat_privacy(stats, line)
    _write_json_atomic(path, stats)
    return stats


def format_heartbeat_line(stats: dict[str, Any]) -> str:
    return (
        f"哨兵心跳：运行 {int(stats.get('runs', 0))} 轮｜"
        f"触发 {int(stats.get('triggered', 0))}｜"
        f"跳过 {int(stats.get('skipped', 0))}｜"
        f"错误 {int(stats.get('errors', 0))}｜"
        f"降级 {int(stats.get('degraded', 0))}｜"
        f"过期 {int(stats.get('expired', 0))}"
    )


def get_heartbeat(
    *,
    trade_date: str | None = None,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    day_iso = normalize_date_str(trade_date)[0] if trade_date else current.date().isoformat()
    sdir = resolve_sentinel_dir(state_dir, runtime_dir=runtime_dir)
    path = sentinel_stats_path(day_iso, sdir)
    existing = _read_json_safe(path)
    stats = _default_stats(day_iso, current)
    if isinstance(existing, dict) and existing.get("trade_date") == day_iso:
        for key in ("runs", "triggered", "skipped", "errors", "degraded", "expired"):
            val = existing.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                stats[key] = val
        if isinstance(existing.get("updated_at"), str):
            stats["updated_at"] = existing["updated_at"]
    state = _load_state_unlocked(sdir, day_iso)
    stats["daily_quota_used"] = int(state.get("daily_quota_used") or 0)
    stats["position_quota_used"] = int(state.get("position_quota_used") or 0)
    stats["sector_surge_quota_used"] = int(state.get("sector_surge_quota_used") or 0)
    stats["non_position_reserved_quota"] = NON_POSITION_RESERVED_QUOTA
    line = format_heartbeat_line(stats)
    _assert_heartbeat_privacy(stats, line)
    return {"stats": stats, "line": line, "stats_path": str(path)}


# ------------------------------------------------------------------ 2.1 refresh-ma-cache

def _build_ma_cache_sql(thscodes: list[str], trade_date: str) -> str:
    safe_date = dt.date.fromisoformat(trade_date).isoformat()
    validated = []
    for code in thscodes:
        norm = _normalize_thscode(code, code, None)
        if re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", norm):
            validated.append(norm)
    if not validated:
        raise ValueError("no valid thscodes for ma_cache SQL")
    quoted = ", ".join(f"'{c}'" for c in validated)
    return (
        "WITH ranked AS ("
        "  SELECT thscode, CAST(date AS VARCHAR) AS bar_date, close, volume, amount,"
        "         ROW_NUMBER() OVER (PARTITION BY thscode ORDER BY date DESC) AS rn"
        "  FROM v_daily_qfq"
        f" WHERE thscode IN ({quoted})"
        f"   AND date < DATE '{safe_date}'"
        "    AND close IS NOT NULL AND close > 0"
        ") "
        "SELECT thscode, bar_date, close, volume, amount "
        "FROM ranked WHERE rn <= 20 "
        "ORDER BY thscode, bar_date ASC"
    )


def _extract_bar_turnover_pct(
    bar: dict[str, Any],
    *,
    float_shares: float | None,
    float_mkt_cap_yuan: float | None,
) -> float | None:
    """Compute single-day turnover (%) using unit- and split-invariant amount/float_mkt_cap first."""
    amt = _parse_float(bar.get("amount"))
    if amt is not None and amt >= 0.0 and float_mkt_cap_yuan is not None and float_mkt_cap_yuan > 0.0:
        return (amt / float_mkt_cap_yuan) * 100.0
    vol = _parse_float(bar.get("volume"))
    if vol is not None and vol >= 0.0 and float_shares is not None and float_shares > 0.0:
        return (vol / float_shares) * 100.0
    return None


def _resolve_active_holding_positions(
    trade_date: str,
    *,
    db_path: str | Path | None = None,
    account_id: str | None = None,
    overrides_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    holdings_loader: Callable[[], dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], str | None, list[str]]:
    gaps: list[str] = []
    raw_positions: list[dict[str, Any]] = []
    snapshot_date: str | None = None
    if holdings_loader is not None:
        holdings_res = holdings_loader()
    else:
        holdings_mod = _load_portfolio_holdings_module()
        holdings_res = holdings_mod.get_latest_holdings(
            account_id=account_id,
            db_path=db_path,
            include_account_id=False,
            allow_last_complete=True,
        )
    if isinstance(holdings_res, dict) and holdings_res.get("status") == "observed":
        raw_positions = list(holdings_res.get("positions") or [])
        raw_d = str(holdings_res.get("date") or "")[:10]
        snapshot_date = raw_d or None
    else:
        reason = (holdings_res or {}).get("reason") if isinstance(holdings_res, dict) else "unavailable"
        gaps.append(f"holdings_unavailable: {reason}")

    active_overrides, _ = load_active_overrides(
        trade_date,
        overrides_path=overrides_path,
        runtime_dir=runtime_dir,
    )
    merged = apply_position_overrides(raw_positions, active_overrides)
    return merged, snapshot_date, gaps


def refresh_ma_cache(
    *,
    trade_date: str | None = None,
    codes: list[str] | None = None,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    db_path: str | Path | None = None,
    overrides_path: str | Path | None = None,
    lock_path: str | Path | None = None,
    merge_existing: bool = False,
    duckdb_query_fn: Callable[[str], list[dict[str, Any]]] | None = None,
    quote_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
    holdings_loader: Callable[[], dict[str, Any]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Build ma_cache_YYYY-MM-DD.json strictly from bar_date < trade_date DuckDB daily bars."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    if trade_date is not None:
        norm_dt = normalize_date_str(trade_date)
        if not norm_dt:
            raise ValueError(f"invalid trade_date: {trade_date!r}")
        day_iso = norm_dt[0]
    else:
        day_iso = current.date().isoformat()

    sdir = resolve_sentinel_dir(state_dir, runtime_dir=runtime_dir)
    aux_rdir = _resolve_aux_runtime_dir(runtime_dir, sdir)
    gaps: list[str] = []

    target_codes: list[str] = []
    if codes:
        for raw_code in codes:
            for part in str(raw_code).split(","):
                norm = _normalize_thscode(part, part, None)
                if re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", norm):
                    target_codes.append(norm)
    else:
        positions, _, h_gaps = _resolve_active_holding_positions(
            day_iso,
            db_path=db_path,
            overrides_path=overrides_path,
            runtime_dir=aux_rdir,
            holdings_loader=holdings_loader,
        )
        gaps.extend(h_gaps)
        for pos in positions:
            norm = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
            if re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", norm):
                target_codes.append(norm)

    # Resolve expected prev_trade_date from local calendar (zero network) to detect stale DuckDB.
    expected_prev_trade_date: str | None = None
    try:
        cal_rc, cal_info = check_trading_day(day_iso, runtime_dir=aux_rdir, allow_refresh=False, now=current)
        if cal_rc in (0, 1) and isinstance(cal_info.get("prev_trade_date"), str) and cal_info["prev_trade_date"]:
            expected_prev_trade_date = cal_info["prev_trade_date"]
    except Exception:
        expected_prev_trade_date = None

    unique_codes = list(dict.fromkeys(target_codes))
    rows_by_code: dict[str, list[dict[str, Any]]] = {c: [] for c in unique_codes}

    if unique_codes:
        sql = _build_ma_cache_sql(unique_codes, day_iso)
        try:
            if duckdb_query_fn is not None:
                rows = duckdb_query_fn(sql)
            else:
                rows = query_hithink_duckdb_json(sql, lock_path=lock_path)
            for row in rows or []:
                if not isinstance(row, dict):
                    continue
                code = _normalize_thscode(row.get("thscode"), row.get("code"), None)
                raw_bar_date = str(row.get("bar_date") or row.get("date") or "")[:10]
                # Hard anti-contamination guard: strictly bar_date < trade_date.
                if not code or code not in rows_by_code or not raw_bar_date or raw_bar_date >= day_iso:
                    continue
                close_val = _parse_float(row.get("close"))
                if close_val is None or close_val <= 0.0:
                    continue
                rows_by_code[code].append({**row, "bar_date": raw_bar_date, "close": close_val})
        except Exception as exc:
            gaps.append(f"duckdb_ma_query_failed: {str(exc)[:140]}")

    # Fetch Tencent float_mkt_cap_yi for codes that have DuckDB bars (v_daily_qfq has no turnover_rate column).
    codes_with_bars = [c for c in unique_codes if rows_by_code.get(c)]
    quotes: dict[str, dict[str, Any]] = {}
    if codes_with_bars:
        tx_syms = [s for c in codes_with_bars if (s := code_to_tencent_symbol(c))]
        if tx_syms:
            q_fn = quote_fetcher or (lambda syms: fetch_tencent_quotes(syms, timeout=TENCENT_TIMEOUT_SEC))
            try:
                quotes = q_fn(tx_syms)
            except Exception as exc:
                gaps.append(f"tencent_float_cap_fetch_failed: {str(exc)[:120]}")

    positions_out: dict[str, dict[str, Any]] = {}
    for code in unique_codes:
        bars = sorted(rows_by_code.get(code) or [], key=lambda b: b["bar_date"])
        if not bars:
            gaps.append(f"ma_cache_no_bars:{code}")
            continue
        last_bar_date = bars[-1]["bar_date"]
        if expected_prev_trade_date is not None and last_bar_date < expected_prev_trade_date:
            # Refuse stale DuckDB data so Red-Light #1 fires loud & prevents false ex-div avalanche.
            gaps.append(f"ma_cache_stale_duckdb:{code}(last={last_bar_date}<prev={expected_prev_trade_date})")
            continue

        closes = [float(b["close"]) for b in bars]
        ma5 = round(statistics.fmean(closes[-5:]), 4) if len(closes) >= 5 else None
        ma10 = round(statistics.fmean(closes[-10:]), 4) if len(closes) >= 10 else None
        ma20 = round(statistics.fmean(closes[-20:]), 4) if len(closes) >= 20 else None
        ma10_status = "ok" if ma10 is not None else "insufficient_bars"
        if ma10 is None:
            gaps.append(f"ma10_insufficient_bars:{code}({len(closes)}/10)")

        q = quotes.get(code) or {}
        float_mkt_cap_yi = _parse_positive_float(q.get("float_mkt_cap_yi"))
        float_mkt_cap_yuan = (float_mkt_cap_yi * 1e8) if float_mkt_cap_yi is not None else None
        ref_px = _parse_positive_float(q.get("cur")) or _parse_positive_float(q.get("prev")) or closes[-1]
        float_shares = (
            (float_mkt_cap_yuan / ref_px)
            if (float_mkt_cap_yuan is not None and ref_px is not None and ref_px > 0)
            else None
        )

        turn_vals: list[float] = []
        for bar in bars[-5:]:
            t_pct = _extract_bar_turnover_pct(
                bar,
                float_shares=float_shares,
                float_mkt_cap_yuan=float_mkt_cap_yuan,
            )
            if t_pct is not None:
                turn_vals.append(t_pct)

        avg_turn_5d = round(statistics.fmean(turn_vals), 4) if turn_vals else None
        if avg_turn_5d is None:
            track = "unknown"
            gaps.append(f"avg_turn_5d_unavailable:{code}")
        elif avg_turn_5d >= ACTIVE_TURNOVER_THRESHOLD_PCT:
            track = "active"
        else:
            track = "trend"

        positions_out[code] = {
            "ma5": ma5,
            "ma10": ma10,
            "ma10_status": ma10_status,
            "ma20": ma20,
            "bars_count": len(closes),
            "avg_turn_5d": avg_turn_5d,
            "track": track,
            "last_bar_date": last_bar_date,
            "prev_close_for_ex_div": round(closes[-1], 4),
        }

    cache_file = sentinel_ma_cache_path(day_iso, sdir)
    with _sentinel_lock(sdir):
        merged_positions = dict(positions_out)
        if merge_existing:
            existing = _read_json_safe(cache_file)
            if isinstance(existing, dict) and existing.get("trade_date") == day_iso:
                prev_pos = existing.get("positions")
                if isinstance(prev_pos, dict):
                    merged_positions = {**prev_pos, **positions_out}
        payload = {
            "schema_version": 1,
            "trade_date": day_iso,
            "generated_at": current.isoformat(timespec="seconds"),
            "positions": merged_positions,
            "gaps": gaps,
        }
        _write_json_atomic(cache_file, payload)

    return {"cache_path": str(cache_file), **payload}


def load_sentinel_ma_cache(trade_date: str, state_dir: Path) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    path = sentinel_ma_cache_path(trade_date, state_dir)
    if not path.is_file():
        return None, "ma_cache_file_missing"
    data = _read_json_safe(path)
    if not isinstance(data, dict):
        return None, "ma_cache_corrupt"
    if str(data.get("trade_date") or "") != trade_date:
        return None, f"ma_cache_date_mismatch({data.get('trade_date')}!={trade_date})"
    positions = data.get("positions")
    if not isinstance(positions, dict):
        return None, "ma_cache_positions_missing"
    return positions, None


# ------------------------------------------------------------------ State & Queue

def _default_sentinel_state(trade_date: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "trade_date": trade_date,
        "daily_quota_used": 0,
        "position_quota_used": 0,
        "sector_surge_quota_used": 0,
        "sector_surge_4a_quota_used": 0,
        "sector_surge_4b_quota_used": 0,
        "cooldowns": {},
        "upgrade_cooldowns": {},
        "current_market_light": None,
        "market_light_updated_at": None,
        "red_streak": 0,
        "repair_streak": 0,
        "finagent_cursor_id": None,
        "finagent_offline_alerted_today": False,
        "theme_mentions": {},
        # Intraday / in-cache peak unrealized PnL (%) observed on trade_date only (not multi-day history).
        "position_peak_pnl_pct": {},
    }


def _load_state_unlocked(state_dir: Path, trade_date: str) -> dict[str, Any]:
    path = sentinel_state_path(trade_date, state_dir)
    data = _read_json_safe(path)
    state = _default_sentinel_state(trade_date)
    if isinstance(data, dict) and data.get("trade_date") == trade_date:
        had_position_quota = (
            "position_quota_used" in data and data.get("position_quota_used") is not None
        )
        had_surge_split = (
            ("sector_surge_4a_quota_used" in data and data.get("sector_surge_4a_quota_used") is not None)
            or ("sector_surge_4b_quota_used" in data and data.get("sector_surge_4b_quota_used") is not None)
        )
        for key in state:
            if key in data and data[key] is not None:
                state[key] = data[key]
        # Hot upgrade: old files counted every regular alert in daily_quota_used.
        # Treat that whole count as position usage (clamped to the position cap)
        # so previously delivered non-position alerts cannot punch the reserve.
        if not had_position_quota:
            daily = int(state.get("daily_quota_used") or 0)
            if daily > 0:
                state["position_quota_used"] = min(daily, POSITION_REGULAR_QUOTA_CAP)
        if not had_surge_split:
            surge_used = int(state.get("sector_surge_quota_used") or 0)
            if surge_used == 1:
                state["sector_surge_4a_quota_used"] = 1
                state["sector_surge_4b_quota_used"] = 0
            elif surge_used >= 2:
                state["sector_surge_4a_quota_used"] = 1
                state["sector_surge_4b_quota_used"] = min(surge_used - 1, SECTOR_SURGE_CHANNEL_DAILY_CAP)
    return state


def _save_state_unlocked(state_dir: Path, trade_date: str, state: dict[str, Any]) -> None:
    _write_json_atomic(sentinel_state_path(trade_date, state_dir), state)


def _build_event(
    *,
    trade_date: str,
    event_type: str,
    dedupe_key: str,
    cooldown_key: str,
    payload: dict[str, Any],
    now: dt.datetime,
    is_emergency: bool = False,
    upgrade_cooldown_key: str | None = None,
    extra_cooldown_keys: list[str] | None = None,
    extra_upgrade_cooldown_keys: list[str] | None = None,
    consumes_quota: bool = True,
    cooldown_sec: int = COOLDOWN_SEC,
    upgrade_cooldown_sec: int | None = None,
) -> dict[str, Any]:
    event_id = f"{trade_date.replace('-', '')}-{event_type}-{uuid.uuid4().hex[:10]}"
    ts_iso = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
    ev: dict[str, Any] = {
        "schema_version": 1,
        "event_id": event_id,
        "trade_date": trade_date,
        "event_type": event_type,
        "dedupe_key": dedupe_key,
        "cooldown_key": cooldown_key,
        "upgrade_cooldown_key": upgrade_cooldown_key,
        "cooldown_sec": int(cooldown_sec),
        "upgrade_cooldown_sec": int(upgrade_cooldown_sec) if upgrade_cooldown_sec is not None else int(cooldown_sec),
        "is_emergency": bool(is_emergency),
        "consumes_quota": bool(consumes_quota),
        "status": "pending",
        "created_at": ts_iso,
        "claimed_at": None,
        "lease_token": None,
        "lease_expires_at": None,
        "acked_at": None,
        "ttl_sec": EVENT_TTL_SEC,
        "lease_sec": EVENT_LEASE_SEC,
        "retry_count": 0,
        "delivery_channel": "local_chat_only",
        "allow_feishu": False,
        "payload": payload,
    }
    if extra_cooldown_keys:
        ev["extra_cooldown_keys"] = list(dict.fromkeys(str(k) for k in extra_cooldown_keys if k))
    if extra_upgrade_cooldown_keys:
        ev["extra_upgrade_cooldown_keys"] = list(dict.fromkeys(str(k) for k in extra_upgrade_cooldown_keys if k))
    return ev


def _position_severity_rank(event: dict[str, Any]) -> int:
    """Rank position_defense severity (lower = higher priority)."""
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    conditions = payload.get("conditions") if isinstance(payload.get("conditions"), list) else []
    best = 5
    for cond in conditions:
        if not isinstance(cond, dict):
            continue
        ctype = str(cond.get("type") or "")
        if ctype == "limit_down":
            best = min(best, 0)
        elif ctype == "deep_loss_alert" and cond.get("severity") == "emergency":
            best = min(best, 1)
        elif ctype == "hard_stop":
            best = min(best, 2)
        elif ctype == "deep_loss_alert":
            best = min(best, 2)
        elif ctype == "trailing_profit_stop" and cond.get("tier") == "clear":
            best = min(best, 2)
        elif ctype in ("trend_below_ma10", "profit_protection", "active_drawdown_from_high", "trailing_profit_stop"):
            best = min(best, 3)
        elif ctype == "board_rapid_move" and cond.get("direction") == "plunge":
            best = min(best, 3)
        elif ctype in ("limit_up", "board_rapid_move", "profit_take_partial"):
            best = min(best, 4)
    return best


def _event_priority_key(event: dict[str, Any]) -> tuple[Any, ...]:
    """Deterministic priority tuple for precheck quota ranking and same-timestamp claim order."""
    is_em = 0 if event.get("is_emergency") else 1
    ev_type = str(event.get("event_type") or "")
    type_prio = EVENT_TYPE_PRIORITY.get(ev_type, 99)
    if ev_type == "sector_mainline_surge":
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if str(payload.get("trigger_channel") or "") == "counter_trend_alpha":
            primary = _parse_float(payload.get("alpha_pct"))
            if primary is None:
                primary = _parse_float(payload.get("relative_strength_pct")) or 0.0
            secondary = _parse_float(payload.get("daily_change_pct"))
            if secondary is None:
                secondary = _parse_float(payload.get("absolute_return_pct")) or 0.0
        else:
            primary = _parse_float(payload.get("relative_strength_pct"))
            if primary is None:
                primary = _parse_float(payload.get("alpha_pct")) or 0.0
            secondary = _parse_float(payload.get("absolute_return_pct"))
            if secondary is None:
                secondary = _parse_float(payload.get("daily_change_pct")) or 0.0
        amt = _parse_float(payload.get("amount_yuan")) or 0.0
        return (is_em, type_prio, 0, -primary, -secondary, -amt, 0.0, str(payload.get("code") or "").strip().upper())
    if ev_type != "position_defense":
        return (is_em, type_prio, 0, 0.0, 0.0, 0.0, 0.0, "")
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    sev_rank = _position_severity_rank(event)
    day_pnl = _parse_float(payload.get("day_pnl"))
    unreal_pnl = _parse_float(payload.get("unrealized_pnl"))
    weight_pct = _parse_float(payload.get("weight_pct")) or 0.0
    day_loss = abs(min(day_pnl, 0.0)) if day_pnl is not None else 0.0
    unreal_loss = abs(min(unreal_pnl, 0.0)) if unreal_pnl is not None else 0.0
    primary_loss = max(day_loss, unreal_loss)
    return (
        is_em,
        type_prio,
        sev_rank,
        -primary_loss,
        -day_loss,
        -unreal_loss,
        -weight_pct,
        str(payload.get("thscode") or ""),
    )


def _is_position_quota_event(event: dict[str, Any]) -> bool:
    """Position pool: holding defense and portfolio negative-alpha only."""
    return str(event.get("event_type") or "") in POSITION_QUOTA_EVENT_TYPES


def _is_sector_surge_quota_event(event: dict[str, Any]) -> bool:
    return str(event.get("event_type") or "") == "sector_mainline_surge"


def _is_regular_quota_event(event: dict[str, Any]) -> bool:
    return bool(event.get("consumes_quota")) and not event.get("is_emergency")


def _is_sector_surge_4b_event(event: dict[str, Any]) -> bool:
    if not _is_sector_surge_quota_event(event):
        return False
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    return str(payload.get("trigger_channel") or "") == "counter_trend_alpha"


def _regular_quota_blocked(
    event: dict[str, Any],
    *,
    quota_used: int,
    position_used: int,
    in_flight_total: int,
    in_flight_position: int,
    sector_surge_used: int = 0,
    in_flight_sector_surge: int = 0,
    sector_surge_4a_used: int = 0,
    sector_surge_4b_used: int = 0,
    in_flight_sector_surge_4a: int = 0,
    in_flight_sector_surge_4b: int = 0,
) -> bool:
    """True when a regular event must not be enqueued.

    Emergencies are never blocked. Non-position regulars (catalyst_alert,
    quota-consuming market_light_shift, sector_mainline_surge) may use any free
    slot in the total pool of 8, so at least NON_POSITION_RESERVED_QUOTA (2)
    stay available once the position pool is full. Position regulars stop at
    POSITION_REGULAR_QUOTA_CAP (6). sector_mainline_surge has total cap 2 with
    each sub-channel (4A / 4B) guaranteed 1 slot (hard cap 1 each), counting
    delivered acks plus in-flight pending/claimed events.
    """
    if not _is_regular_quota_event(event):
        return False
    if quota_used + max(0, in_flight_total) >= DAILY_QUOTA_LIMIT:
        return True
    if _is_sector_surge_quota_event(event):
        if sector_surge_used + max(0, in_flight_sector_surge) >= SECTOR_SURGE_DAILY_CAP:
            return True
        if _is_sector_surge_4b_event(event):
            return sector_surge_4b_used + max(0, in_flight_sector_surge_4b) >= SECTOR_SURGE_CHANNEL_DAILY_CAP
        return sector_surge_4a_used + max(0, in_flight_sector_surge_4a) >= SECTOR_SURGE_CHANNEL_DAILY_CAP
    if not _is_position_quota_event(event):
        return False
    return position_used + max(0, in_flight_position) >= POSITION_REGULAR_QUOTA_CAP


def _event_exempt_from_avoidance(event: dict[str, Any]) -> bool:
    """Only close-confirm may cross an avoidance window.

    Morning intraday_watch stays inside the window gate. hard_stop_immediate is
    already exempt because the event is marked is_emergency.
    """
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    for cond in payload.get("conditions") or []:
        if isinstance(cond, dict) and cond.get("stop_stage") == "close_confirm":
            return True
    return False


def _compute_defense_levels(
    *,
    cur: float,
    cost: float | None,
    ma10: float | None,
    ma20: float | None,
    prev: float | None,
    day_high: float | None,
    day_low: float | None,
    limit_down: float | None,
    limit_up: float | None = None,
    is_ex_div: bool,
    ma_unadjusted: bool,
    entry_regime: str = "right_trend",
    hard_stop_price: float | None = None,
    hard_stop_basis: str | None = None,
) -> dict[str, Any]:
    """Derive deterministic rule-based objective risk reference levels (reference_only).

    Hard rules:
      * When `is_ex_div` is True, unadjusted cost is STRICTLY excluded from defense/invalidation
        levels; when `ma_unadjusted` is True, unadjusted MA10/MA20 are strictly excluded as well.
      * Global invariants enforced before return:
          - defense_line (if set) <= cur
          - invalidation_line (if set) < cur
          - if both are set: invalidation_line < defense_line <= cur (no duplicate same-price line)
          - rebound_trim_zone (if set): cur < low < high (capped by limit_up when valid; never [cur, cur])
    """
    valid_cost = None if is_ex_div else cost
    valid_ma10 = None if ma_unadjusted else ma10
    valid_ma20 = None if ma_unadjusted else ma20
    cur_r = round(cur, 4)

    # 1) defense_line: objective support / breakeven reference (must satisfy <= cur)
    defense_line: float | None = None
    defense_basis = "unavailable"
    if valid_cost is not None and cur >= valid_cost:
        if valid_ma10 is not None and valid_cost <= valid_ma10 <= cur:
            defense_line = round(valid_ma10, 4)
            defense_basis = "ma10_above_cost"
        else:
            defense_line = round(valid_cost, 4)
            defense_basis = "breakeven_cost"
    elif valid_ma10 is not None and cur >= valid_ma10:
        defense_line = round(valid_ma10, 4)
        defense_basis = "ma10"
    elif valid_ma20 is not None and cur >= valid_ma20:
        defense_line = round(valid_ma20, 4)
        defense_basis = "ma20"
    elif day_low is not None and day_low <= cur:
        defense_line = round(day_low, 4)
        defense_basis = "intraday_low"

    if defense_line is not None and defense_line > cur_r:
        defense_line = None
        defense_basis = "unavailable"

    valid_hard_stop = round(hard_stop_price, 4) if hard_stop_price is not None and hard_stop_price > 0 else None
    if entry_regime == "left_rebound":
        if valid_hard_stop is not None and valid_hard_stop <= cur_r:
            defense_line = valid_hard_stop
            defense_basis = hard_stop_basis or "hard_stop"
        else:
            defense_line = None
            defense_basis = "hard_stop_breached" if valid_hard_stop is not None else "unavailable"

    # 2) rebound_trim_zone: strictly above cur; never zero-width [cur, cur]; capped by limit_up when valid
    above_anchors = sorted({
        round(v, 4)
        for v in (valid_ma10, valid_ma20, valid_cost, prev, day_high)
        if v is not None and v > cur and round(v, 4) > cur_r
    })
    rebound_trim_zone: list[float] | None = None
    rebound_trim_basis = "unavailable"
    if above_anchors:
        low_z = above_anchors[0]
        if len(above_anchors) >= 2 and above_anchors[1] <= low_z * 1.06:
            high_z = above_anchors[1]
        else:
            high_z = round(low_z * 1.015, 4)
        if limit_up is not None and round(limit_up, 4) > low_z:
            high_z = min(high_z, round(limit_up, 4))
        if low_z > cur_r and high_z > low_z:
            rebound_trim_zone = [low_z, high_z]
            rebound_trim_basis = "nearest_overhead_reference"

    # 3) invalidation_line: strictly below cur and strictly below defense_line (no same-price duplication)
    def _valid_inv(val: float | None) -> float | None:
        if val is None:
            return None
        rounded = round(val, 4)
        if rounded >= cur_r:
            return None
        if defense_line is not None and rounded >= defense_line - 1e-6:
            return None
        return rounded

    invalidation_line: float | None = None
    invalidation_basis = "unavailable"
    low_inv = _valid_inv(day_low)
    ld_inv = _valid_inv(limit_down)

    if valid_cost is not None and cur <= valid_cost * (1.0 + DEEP_LOSS_WARN_PCT / 100.0):
        stop10_inv = _valid_inv(valid_cost * (1.0 + DEEP_LOSS_EMERGENCY_PCT / 100.0))
        if stop10_inv is not None:
            invalidation_line = stop10_inv
            invalidation_basis = "cost_minus_10pct_emergency"
        elif low_inv is not None:
            invalidation_line = low_inv
            invalidation_basis = "intraday_low"
        elif ld_inv is not None:
            invalidation_line = ld_inv
            invalidation_basis = "limit_down_price"
    else:
        ma20_inv = _valid_inv(valid_ma20)
        stop8_inv = _valid_inv(valid_cost * (1.0 + DEEP_LOSS_WARN_PCT / 100.0)) if valid_cost is not None else None
        if ma20_inv is not None:
            invalidation_line = ma20_inv
            invalidation_basis = "ma20"
        elif stop8_inv is not None:
            invalidation_line = stop8_inv
            invalidation_basis = "cost_minus_8pct"
        elif low_inv is not None:
            invalidation_line = low_inv
            invalidation_basis = "intraday_low"
        elif ld_inv is not None:
            invalidation_line = ld_inv
            invalidation_basis = "limit_down_price"

    # Global invariant hard guard: invalidation_line < cur and invalidation_line <= defense_line <= cur
    if defense_line is not None and defense_line > cur_r:
        defense_line = None
        defense_basis = "unavailable"
    if invalidation_line is not None and (
        invalidation_line >= cur_r or (defense_line is not None and invalidation_line > defense_line)
    ):
        invalidation_line = None
        invalidation_basis = "unavailable"

    return {
        "reference_only": True,
        "note": "纯规则客观风控参考，非自动委托或买卖指令",
        "defense_line": defense_line,
        "defense_basis": defense_basis,
        "rebound_trim_zone": rebound_trim_zone,
        "rebound_trim_basis": rebound_trim_basis,
        "invalidation_line": invalidation_line,
        "invalidation_basis": invalidation_basis,
        "ex_dividend_cost_excluded": bool(is_ex_div),
        "entry_regime": entry_regime,
        "hard_stop_price": valid_hard_stop,
        "hard_stop_basis": hard_stop_basis if valid_hard_stop is not None else "unavailable",
    }


def _load_position_lifecycle_overlay(
    event: dict[str, Any],
    *,
    state_dir: Path,
    runtime_dir: str | Path | None = None,
    lifecycle_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Read-only, failure-tolerant lifecycle overlay for position_defense cards."""
    p = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    code = str(p.get("thscode") or "").strip()
    if not code:
        return None
    raw_cur = p.get("cur")
    if isinstance(raw_cur, (int, float)) and not isinstance(raw_cur, bool) and math.isfinite(raw_cur) and raw_cur > 0:
        cur_price: float | None = float(raw_cur)
    else:
        cur_price = None
    as_of = str(event.get("trade_date") or dt.datetime.now(SHANGHAI).date().isoformat())
    try:
        try:
            from runtime_trade_lifecycle import load_lifecycle_overlay  # noqa: WPS433
        except ImportError:
            script_dir = str(Path(__file__).resolve().parent)
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            from runtime_trade_lifecycle import load_lifecycle_overlay  # noqa: WPS433

        if lifecycle_path is not None:
            resolved_path: Path | None = Path(lifecycle_path)
        else:
            aux_dir = _resolve_aux_runtime_dir(runtime_dir, state_dir)
            resolved_path = aux_dir / "trade_lifecycle.jsonl"
        return load_lifecycle_overlay(
            code=code,
            cur_price=cur_price,
            as_of=as_of,
            lifecycle_path=resolved_path,
        )
    except Exception as exc:
        return {
            "lifecycle_status": "unavailable",
            "contract_status": "unavailable",
            "t_trading_ban": "全轨道默认禁做日内倒 T",
            "cooldown_hit": False,
            "error_kind": type(exc).__name__,
        }


def render_position_action_card(
    event: dict[str, Any],
    *,
    lifecycle_overlay: dict[str, Any] | None = None,
) -> str:
    """Render concise local-chat-only action card for position_defense or portfolio_negative_alpha."""
    ev_type = str(event.get("event_type") or "")
    p = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    if ev_type == "portfolio_negative_alpha":
        sev = "紧急升级" if p.get("severity") == "severe" else "预警"
        port_pct = p.get("portfolio_day_pct")
        hs_pct = p.get("hs300_pct")
        alpha = p.get("portfolio_alpha_vs_hs300_pp")
        day_pnl = p.get("portfolio_day_pnl")
        lines = [
            f"【组合负 Alpha 失血{sev}】仅限本地私域查看",
            f"组合当日加权：{port_pct:+.2f}%｜沪深300：{hs_pct:+.2f}%｜超额：{alpha:+.2f}pp"
            if (port_pct is not None and hs_pct is not None and alpha is not None)
            else "组合当日加权/沪深300 数据不完整",
            f"当日持仓盈亏：{day_pnl:+.2f} 元（权重分母=仅持仓市值）" if day_pnl is not None else "当日持仓盈亏：不可用",
        ]
        top_draggers = p.get("top_draggers") if isinstance(p.get("top_draggers"), list) else []
        dragger_parts = []
        for item in top_draggers[:3]:
            if not isinstance(item, dict):
                continue
            d_name = str(item.get("name") or item.get("thscode") or "").strip()
            d_pnl_val = item.get("day_pnl")
            if d_name and isinstance(d_pnl_val, (int, float)):
                dragger_parts.append(f"{d_name}({d_pnl_val:+.0f}元)")
        if dragger_parts:
            lines.append("主要拖累：" + "、".join(dragger_parts))
        lines.append("提示：纯规则客观风控提醒，不构成自动委托或买卖指令。")
        return "\n".join(lines)

    code = str(p.get("thscode") or "")
    name = str(p.get("name") or "")
    cur = p.get("cur")
    pct = p.get("pct")
    alpha = p.get("alpha_vs_hs300_pp")
    mv = p.get("position_market_value")
    wt = p.get("weight_pct")
    overweight = " [超重>50%]" if p.get("overweight_alert") else ""
    u_pnl = p.get("unrealized_pnl")
    u_pct = p.get("unrealized_pnl_pct")
    d_pnl = p.get("day_pnl")
    vs10 = p.get("vs_ma10_pct")
    vs20 = p.get("vs_ma20_pct")
    dl = p.get("defense_levels") if isinstance(p.get("defense_levels"), dict) else {}
    cond_names = [str(c.get("type")) for c in (p.get("conditions") or []) if isinstance(c, dict)]

    mv_part = f"市值 {mv:,.2f} 元" if isinstance(mv, (int, float)) else "市值 --"
    wt_part = f"权重 {wt:.2f}%（仅持仓市值）{overweight}" if isinstance(wt, (int, float)) else "权重 --"
    u_part = (
        f"浮盈亏 {u_pnl:+,.2f} 元（{u_pct:+.2f}%）"
        if (isinstance(u_pnl, (int, float)) and isinstance(u_pct, (int, float)))
        else ("浮盈亏 --（除权未复权已屏蔽）" if p.get("cost_unadjusted_ex_dividend") else "浮盈亏 --")
    )
    d_part = f"当日盈亏 {d_pnl:+,.2f} 元" if isinstance(d_pnl, (int, float)) else "当日盈亏 --"
    alpha_part = f"Alpha vs 沪深300 {alpha:+.2f}pp" if isinstance(alpha, (int, float)) else "Alpha --"
    ma_part = (
        f"vs MA10 {vs10:+.2f}%" if isinstance(vs10, (int, float)) else "vs MA10 --"
    ) + "｜" + (
        f"vs MA20 {vs20:+.2f}%" if isinstance(vs20, (int, float)) else "vs MA20 --"
    )
    trim = dl.get("rebound_trim_zone")
    trim_str = f"[{trim[0]}, {trim[1]}]" if isinstance(trim, list) and len(trim) == 2 else "--"
    def_str = f"{dl['defense_line']}" if dl.get("defense_line") is not None else "--"
    inv_str = f"{dl['invalidation_line']}" if dl.get("invalidation_line") is not None else "--"
    hard_stop_price = p.get("hard_stop_price")
    hard_stop_basis = p.get("hard_stop_basis")
    hard_stop_part = (
        f"｜硬止损参考位 {hard_stop_price}（{hard_stop_basis or '--'}）"
        if isinstance(hard_stop_price, (int, float)) and not isinstance(hard_stop_price, bool)
        else ""
    )
    entry_regime = str(p.get("entry_regime") or "")
    t_plus_1_locked = bool(p.get("t_plus_1_locked"))
    conditions = p.get("conditions") if isinstance(p.get("conditions"), list) else []

    lines = [
        f"【持仓行动卡片】{name} ({code}) {'[紧急]' if event.get('is_emergency') else ''}".strip(),
        f"现价 {cur}（{pct:+.2f}%）｜{alpha_part}" if isinstance(pct, (int, float)) else f"现价 {cur}｜{alpha_part}",
        f"{mv_part}｜{wt_part}",
        f"{u_part}｜{d_part}",
        f"均线位置：{ma_part}",
        f"客观参考（reference_only）：持仓防守位 {def_str}｜反抽减仓区 {trim_str}｜破位失效位 {inv_str}{hard_stop_part}",
        f"命中规则：{', '.join(cond_names) if cond_names else '--'}（非自动委托/非买卖指令）",
    ]
    if entry_regime == "left_rebound":
        lines.append("入场结构：左侧反抽（MA10 归类为上方反抽压力/减仓观察区，非破位信号）")
        if p.get("ma10_resistance_watch"):
            lines.append("MA10 压力区观察：现价反抽触及/接近上方反抽压力/减仓观察区")
    elif entry_regime == "right_trend":
        lines.append("入场结构：右侧趋势（MA10 为趋势防守参考）")
    if t_plus_1_locked:
        reasons = p.get("t_plus_1_locked_reason") if isinstance(p.get("t_plus_1_locked_reason"), list) else []
        reason_text = f"（{', '.join(str(r) for r in reasons)}）" if reasons else ""
        lines.append(f"T+1 约束：{T_PLUS_1_ACTION_NOTE}{reason_text}")
    for cond in conditions:
        if not isinstance(cond, dict):
            continue
        ctype = str(cond.get("type") or "")
        if ctype == "trend_below_ma10":
            stage = str(cond.get("stop_stage") or "")
            if stage == "intraday_watch":
                lines.append("止损分层：stop_stage=intraday_watch（盘中止损观察级：等待 14:30–14:50 尾盘确认是否收回 MA10，防早盘毛刺）")
            elif stage == "close_confirm":
                if t_plus_1_locked:
                    lines.append(f"止损分层：stop_stage=close_confirm（尾盘确认级；{T_PLUS_1_ACTION_NOTE}）")
                else:
                    lines.append("止损分层：stop_stage=close_confirm（尾盘确认级：14:30–15:00 未收回 MA10，执行减仓/离场纪律）")
        elif ctype == "hard_stop":
            hb = str(cond.get("hard_stop_basis") or "")
            hp = cond.get("hard_stop_price")
            locked_note = f"；{T_PLUS_1_ACTION_NOTE}" if t_plus_1_locked else ""
            lines.append(
                f"止损分层：stop_stage=hard_stop_immediate（硬止损即时触发，现价 {cond.get('cur')} ≤ {hp}，{hb}）{locked_note}"
            )
        elif ctype == "profit_take_partial":
            fb = "，回退保守阈值" if cond.get("regime_fallback") else ""
            action = str(cond.get("suggested_action") or "建议减半或锁利")
            if cond.get("t_plus_1_locked") and T_PLUS_1_ACTION_NOTE not in action:
                action = f"{action}；{T_PLUS_1_ACTION_NOTE}"
            lines.append(
                f"分批止盈提示：浮盈 {cond.get('unrealized_pnl_pct')}% ≥ 阈值 {cond.get('threshold_pct')}%"
                f"（{cond.get('regime_light')}{fb}），{action}"
            )
        elif ctype == "trailing_profit_stop":
            action = str(cond.get("suggested_action") or "建议减半/锁利")
            if cond.get("t_plus_1_locked") and T_PLUS_1_ACTION_NOTE not in action:
                action = f"{action}；{T_PLUS_1_ACTION_NOTE}"
            lines.append(
                f"跨日移动止盈（{cond.get('tier')}）：峰值 {cond.get('peak_price')}（{cond.get('peak_pnl_pct')}%）"
                f"回撤 {cond.get('drawdown_from_peak_pct')}% ≥ {cond.get('threshold_pct')}%，"
                f"{action}"
            )
    overlay = lifecycle_overlay if isinstance(lifecycle_overlay, dict) else event.get("lifecycle_overlay")
    if isinstance(overlay, dict):
        c_status = str(overlay.get("contract_status") or "unavailable")
        inv_p = overlay.get("invalidation_price")
        if c_status == "open_below_invalidation":
            c_label = f"已破契约失效位（{inv_p}）" if inv_p is not None else "已破契约失效位"
        elif c_status == "open":
            c_label = f"有开仓契约（失效位 {inv_p}）" if inv_p is not None else "有开仓契约"
        elif c_status == "none":
            c_label = "无开仓契约"
        else:
            c_label = "账本不可用（已降级）"
        if overlay.get("lifecycle_status") == "corrupt_partial":
            c_label = f"{c_label}（账本部分损坏）"
        ban_text = str(overlay.get("t_trading_ban") or "全轨道默认禁做日内倒 T")
        lines.append(f"契约状态：{c_label}｜倒 T 约束：{ban_text}")
        if overlay.get("cooldown_hit") is True:
            ep = overlay.get("cooldown_exit_price")
            until_d = overlay.get("cooldown_until_trade_date") or "--"
            lines.append(f"冷静期提示：现价高于上次退出价 {ep}（冷静期至 {until_d}，只读提示非拦截）")
    return "\n".join(lines)


def _purge_position_state_unlocked(
    state_dir: Path,
    trade_date: str,
    state: dict[str, Any],
    thscodes_to_clear: set[str],
    now: dt.datetime,
) -> dict[str, int]:
    """Remove cooldowns, upgrade_cooldowns, cached peak PnL, and pending position_defense events for cleared codes."""
    if not thscodes_to_clear:
        return {"cooldowns_removed": 0, "upgrade_cooldowns_removed": 0, "peaks_removed": 0, "pending_archived": 0}
    cooldowns = state.setdefault("cooldowns", {})
    upgrade_cooldowns = state.setdefault("upgrade_cooldowns", {})
    peaks = state.setdefault("position_peak_pnl_pct", {})

    cd_removed = 0
    up_removed = 0
    pk_removed = 0
    pending_archived = 0
    ts_iso = now.astimezone(SHANGHAI).isoformat(timespec="seconds")

    for code in thscodes_to_clear:
        cd_key = f"pos:{code}"
        if cd_key in cooldowns:
            del cooldowns[cd_key]
            cd_removed += 1
        up_prefix = f"pos:{code}:"
        for uk in [k for k in list(upgrade_cooldowns.keys()) if k == cd_key or k.startswith(up_prefix)]:
            del upgrade_cooldowns[uk]
            up_removed += 1
        if code in peaks:
            del peaks[code]
            pk_removed += 1

    ev_dir = _events_dir(state_dir)
    if ev_dir.is_dir():
        for entry in sorted(ev_dir.glob("*.json")):
            ev = _read_json_safe(entry)
            if not isinstance(ev, dict):
                continue
            if (
                ev.get("status") == "pending"
                and ev.get("event_type") == "position_defense"
                and str(ev.get("trade_date") or "") == trade_date
                and str((ev.get("payload") or {}).get("thscode") or "") in thscodes_to_clear
            ):
                ev["status"] = "cleared"
                ev["acked_at"] = ts_iso
                _archive_event_unlocked(state_dir, entry, ev)
                pending_archived += 1

    return {
        "cooldowns_removed": cd_removed,
        "upgrade_cooldowns_removed": up_removed,
        "peaks_removed": pk_removed,
        "pending_archived": pending_archived,
    }


def clear_position_state(
    thscode: str,
    *,
    trade_date: str | None = None,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    only_peak: bool = False,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Clear sentinel cooldowns, cached intraday peak PnL, and pending defense events for a holding."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    day_iso = normalize_date_str(trade_date)[0] if trade_date else current.date().isoformat()
    norm = _normalize_thscode(thscode, thscode, None)
    if not norm:
        return {"status": "noop", "thscode": thscode, "trade_date": day_iso}
    sdir = resolve_sentinel_dir(state_dir, runtime_dir=runtime_dir)
    aux_dir = _resolve_aux_runtime_dir(runtime_dir, sdir)
    # Check filesystem existence directly without calling _events_dir() (which creates directories).
    state_exists = sentinel_state_path(day_iso, sdir).is_file()
    events_exists = (sdir / "events").is_dir()
    highwater_exists = position_highwater_path(aux_dir).is_file()
    if only_peak and not (state_exists or highwater_exists):
        return {"status": "noop", "thscode": norm, "trade_date": day_iso}
    if not state_exists and not events_exists and not highwater_exists:
        return {"status": "noop", "thscode": norm, "trade_date": day_iso}
    with _sentinel_lock(sdir):
        with _highwater_lock(aux_dir):
            state = _load_state_unlocked(sdir, day_iso)
            hw_records, hw_status = _read_position_highwater(aux_dir)
            if hw_status == "corrupt":
                _backup_corrupt_highwater(aux_dir)
                hw_records = {}
            hw_removed = 1 if hw_records.pop(norm, None) is not None else 0
            if hw_removed or hw_status == "corrupt":
                _write_position_highwater(aux_dir, hw_records, current)
        if only_peak:
            peaks = state.setdefault("position_peak_pnl_pct", {})
            removed = 1 if peaks.pop(norm, None) is not None else 0
            if removed:
                _save_state_unlocked(sdir, day_iso, state)
            return {
                "status": "ok",
                "thscode": norm,
                "trade_date": day_iso,
                "cooldowns_removed": 0,
                "upgrade_cooldowns_removed": 0,
                "peaks_removed": removed,
                "pending_archived": 0,
                "highwater_removed": hw_removed,
            }
        counts = _purge_position_state_unlocked(sdir, day_iso, state, {norm}, current)
        if counts["cooldowns_removed"] or counts["upgrade_cooldowns_removed"] or counts["peaks_removed"]:
            _save_state_unlocked(sdir, day_iso, state)
    return {"status": "ok", "thscode": norm, "trade_date": day_iso, **counts, "highwater_removed": hw_removed}


def _is_cooldown_active(cooldowns: dict[str, Any], key: str, now: dt.datetime) -> bool:
    exp_raw = cooldowns.get(key)
    if not exp_raw:
        return False
    exp_dt = _parse_iso_dt(exp_raw)
    return exp_dt is not None and now < exp_dt


def _archive_event_unlocked(state_dir: Path, src_path: Path, event: dict[str, Any]) -> None:
    archive_path = _archive_dir(state_dir) / src_path.name
    _write_json_atomic(archive_path, event)
    try:
        src_path.unlink()
    except OSError:
        pass


def _cleanup_and_list_events_unlocked(
    state_dir: Path,
    now: dt.datetime,
    *,
    fallback_trade_date: str,
) -> tuple[list[tuple[Path, dict[str, Any]]], dict[str, int], dict[str, int]]:
    """Clean TTL-expired and lease-exhausted events; bucket counts by each event's trade_date."""
    ev_dir = _events_dir(state_dir)
    active: list[tuple[Path, dict[str, Any]]] = []
    expired_by_date: dict[str, int] = {}
    dead_by_date: dict[str, int] = {}
    for entry in sorted(ev_dir.glob("*.json")):
        ev = _read_json_safe(entry)
        if not isinstance(ev, dict):
            continue
        ev_date = str(ev.get("trade_date") or fallback_trade_date)
        created_dt = _parse_iso_dt(ev.get("created_at"))
        ttl_sec = int(ev.get("ttl_sec") or EVENT_TTL_SEC)
        if created_dt is not None and (now - created_dt).total_seconds() >= ttl_sec:
            ev["status"] = "expired"
            ev["acked_at"] = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
            _archive_event_unlocked(state_dir, entry, ev)
            expired_by_date[ev_date] = expired_by_date.get(ev_date, 0) + 1
            continue
        if ev.get("status") == "in_flight":
            lease_exp = _parse_iso_dt(ev.get("lease_expires_at"))
            retries = int(ev.get("retry_count") or 0)
            if lease_exp is not None and now >= lease_exp and retries >= MAX_EVENT_RETRIES:
                ev["status"] = "dead_letter"
                ev["acked_at"] = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
                _archive_event_unlocked(state_dir, entry, ev)
                dead_by_date[ev_date] = dead_by_date.get(ev_date, 0) + 1
                continue
        active.append((entry, ev))

    active.sort(
        key=lambda pair: (
            0 if pair[1].get("is_emergency") else 1,
            str(pair[1].get("created_at") or ""),
            _event_priority_key(pair[1]),
            pair[0].name,
        )
    )
    return active, expired_by_date, dead_by_date


def _has_consumable_event(active_events: list[tuple[Path, dict[str, Any]]], now: dt.datetime) -> bool:
    for _, ev in active_events:
        status = ev.get("status")
        if status == "pending":
            return True
        if status == "in_flight":
            lease_exp = _parse_iso_dt(ev.get("lease_expires_at"))
            retries = int(ev.get("retry_count") or 0)
            if lease_exp is not None and now >= lease_exp and retries < MAX_EVENT_RETRIES:
                return True
    return False


# ------------------------------------------------------------------ Event 1: Position defense

def _evaluate_position_events(
    *,
    trade_date: str,
    now: dt.datetime,
    state_dir: Path,
    aux_rdir: Path,
    db_path: str | Path | None,
    overrides_path: str | Path | None,
    deadline: float,
    holdings_loader: Callable[[], dict[str, Any]] | None,
    quote_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] | None,
    state: dict[str, Any] | None = None,
    held_names_sink: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], set[str], int, int, dict[str, float], set[str], bool, dict[str, dict[str, Any]]]:
    """Evaluate Event 1 (position_defense, portfolio_negative_alpha & fail-loud ma_cache_missing).

    Returns (events, held_codes6, error_delta, degraded_delta, peak_pnl_updates,
             active_thscodes, holdings_resolved_ok, highwater_updates).
    """
    events: list[dict[str, Any]] = []
    peak_pnl_updates: dict[str, float] = {}
    highwater_updates: dict[str, dict[str, Any]] = {}
    positions, snapshot_date, h_gaps = _resolve_active_holding_positions(
        trade_date,
        db_path=db_path,
        overrides_path=overrides_path,
        runtime_dir=aux_rdir,
        holdings_loader=holdings_loader,
    )
    holdings_resolved_ok = not any(str(g).startswith("holdings_unavailable") for g in h_gaps)
    active_thscodes: set[str] = {
        tc
        for pos in positions
        if (tc := _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange")))
    }
    if not positions:
        return [], set(), 0, (1 if h_gaps else 0), peak_pnl_updates, active_thscodes, holdings_resolved_ok, highwater_updates

    snapshot_is_prev_session = True
    try:
        cal_rc, cal_info = check_trading_day(trade_date, runtime_dir=aux_rdir, allow_refresh=False, now=now)
        prev_td = cal_info.get("prev_trade_date") if cal_rc in (0, 1) else None
        if isinstance(prev_td, str) and prev_td and snapshot_date and snapshot_date < prev_td:
            snapshot_is_prev_session = False
    except Exception:
        pass

    held_codes6: set[str] = set()
    for pos in positions:
        tc = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        c6 = tc.split(".", 1)[0] if "." in tc else str(pos.get("code") or "")
        if len(c6) == 6 and c6.isdigit():
            held_codes6.add(c6)
            if held_names_sink is not None:
                cleaned_name = clean_stock_name(pos.get("name"), tc or c6)
                if cleaned_name:
                    held_names_sink[c6] = cleaned_name

    ma_map, ma_err = load_sentinel_ma_cache(trade_date, state_dir)
    missing_ma_codes: list[str] = []
    for pos in positions:
        thscode = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        if not thscode:
            continue
        if ma_map is None:
            missing_ma_codes.append(thscode)
        else:
            entry = ma_map.get(thscode)
            if not isinstance(entry, dict):
                missing_ma_codes.append(thscode)
            elif entry.get("ma10") is None and entry.get("ma10_status") != "insufficient_bars":
                # Genuine missing/uncalculated MA10 (newly listed stocks with ma10_status='insufficient_bars' don't loop).
                missing_ma_codes.append(thscode)

    # Hard Red-Light #1: fail-loud when ma_cache file or any held symbol is missing.
    if ma_map is None or missing_ma_codes:
        sorted_missing = sorted(set(missing_ma_codes))
        missing_sig = hashlib.sha1(",".join(sorted_missing).encode("utf-8")).hexdigest()[:8] if sorted_missing else "all"
        ma_key = f"ma_cache_missing:{trade_date}:{missing_sig}"
        events.append(
            _build_event(
                trade_date=trade_date,
                event_type="ma_cache_missing",
                dedupe_key=ma_key,
                cooldown_key=ma_key,
                upgrade_cooldown_key=ma_key,
                is_emergency=True,
                consumes_quota=False,
                now=now,
                payload={
                    "reason": ma_err or "held_symbols_missing_from_ma_cache",
                    "missing_codes": sorted_missing,
                    "cache_path": str(sentinel_ma_cache_path(trade_date, state_dir)),
                    "action_hint": f"请先执行 refresh-ma-cache --trade-date {trade_date}",
                },
            )
        )

    remaining = deadline - time.monotonic()
    if remaining <= MIN_STEP_BUDGET_SEC:
        return events, held_codes6, 0, 1, peak_pnl_updates, active_thscodes, holdings_resolved_ok, highwater_updates

    tx_symbols = list(dict.fromkeys(
        s for pos in positions
        if (s := code_to_tencent_symbol(pos.get("code", "") or pos.get("thscode", ""), pos.get("exchange")))
    ))
    if tx_symbols and HS300_TENCENT_SYMBOL not in tx_symbols:
        tx_symbols.append(HS300_TENCENT_SYMBOL)

    quotes: dict[str, dict[str, Any]] = {}
    degraded = 0
    if tx_symbols:
        timeout = min(TENCENT_TIMEOUT_SEC, remaining)
        q_fn = quote_fetcher or (lambda syms: fetch_tencent_quotes(syms, timeout=timeout))
        try:
            quotes = q_fn(tx_symbols)
        except Exception:
            return events, held_codes6, 1, 1, peak_pnl_updates, active_thscodes, holdings_resolved_ok, highwater_updates

    hs300_pct = extract_hs300_pct(quotes)
    portfolio_perf = compute_portfolio_day_performance(positions, quotes)
    total_holdings_mv = float(portfolio_perf["total_holdings_mv"])
    prior_peaks = (state.get("position_peak_pnl_pct") or {}) if isinstance(state, dict) else {}
    dragger_candidates: list[dict[str, Any]] = []
    highwater_store = _load_position_highwater(aux_rdir)
    regime_light, regime_fallback, regime_basis = _resolve_regime_light(aux_rdir, trade_date)
    now_time = now.astimezone(SHANGHAI).time()

    for pos in positions:
        thscode = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        if not thscode:
            continue
        q = quotes.get(thscode)
        if not isinstance(q, dict):
            degraded += 1
            continue

        # Suspended / unopened securities with cur<=0 MUST NOT trigger limit_down / below_MA10 / below_cost / alpha.
        cur = _parse_positive_float(q.get("cur"))
        prev = _parse_positive_float(q.get("prev"))
        pct = _parse_float(q.get("pct"))
        if pct is None and cur is not None and prev is not None:
            pct = round((cur / prev - 1.0) * 100.0, 4)
        high = _parse_positive_float(q.get("high"))
        low = _parse_positive_float(q.get("low"))
        turn = _parse_float(q.get("turn"))
        limit_up = _parse_positive_float(q.get("limit_up_price"))
        limit_down = _parse_positive_float(q.get("limit_down_price"))

        if cur is None:
            # Suspended or unopened stock: skip defense checks safely.
            continue

        ma_info = ma_map.get(thscode) if isinstance(ma_map, dict) else None
        is_ex_div, ex_div_reason = detect_ex_dividend_gap(
            pos,
            q,
            ma_info,
            snapshot_is_prev_session=snapshot_is_prev_session,
        )

        # Action-card money, weight (holdings-MV-only), PnL, and Alpha vs HS300
        qty = _parse_positive_float(pos.get("quantity"))
        position_market_value = round(cur * qty, 2) if qty is not None else None
        weight_pct = (
            round(position_market_value / total_holdings_mv * 100.0, 2)
            if (position_market_value is not None and total_holdings_mv > 0.0)
            else None
        )
        overweight_alert = bool(weight_pct is not None and weight_pct > CONCENTRATION_THRESHOLD_PCT)
        day_pnl = round((cur - prev) * qty, 2) if (prev is not None and qty is not None) else None
        alpha_vs_hs300_pp = round(pct - hs300_pct, 4) if (pct is not None and hs300_pct is not None) else None

        cost = _parse_positive_float(pos.get("cost"))
        if not is_ex_div and cost is not None:
            unrealized_pnl_pct: float | None = round((cur / cost - 1.0) * 100.0, 4)
            unrealized_pnl: float | None = round((cur - cost) * qty, 2) if qty is not None else None
        else:
            unrealized_pnl_pct = None
            unrealized_pnl = None

        if day_pnl is not None and day_pnl < 0.0:
            dragger_candidates.append({
                "thscode": thscode,
                "name": pos.get("name") or q.get("name") or "",
                "pct": pct,
                "day_pnl": day_pnl,
                "weight_pct": weight_pct,
            })

        board_tier = classify_board_tier(thscode)
        rapid_threshold = BOARD_RAPID_MOVE_THRESHOLDS[board_tier]

        conditions: list[dict[str, Any]] = []
        is_limit_down = False
        is_deep_loss_emergency = False

        # 1) Board-tiered rapid move
        if pct is not None and abs(pct) >= rapid_threshold:
            conditions.append({
                "type": "board_rapid_move",
                "direction": "surge" if pct > 0 else "plunge",
                "pct": round(pct, 4),
                "threshold_pct": rapid_threshold,
                "board_tier": board_tier,
            })

        # 2) True limit-up / limit-down strictly from Tencent real positive limit prices
        if limit_down is not None and cur <= limit_down + 1e-6:
            is_limit_down = True
            conditions.append({
                "type": "limit_down",
                "cur": cur,
                "limit_down_price": limit_down,
            })
        elif limit_up is not None and cur >= limit_up - 1e-6:
            conditions.append({
                "type": "limit_up",
                "cur": cur,
                "limit_up_price": limit_up,
            })

        # 3) Dual-track defense (NO linear time-scaled turnover extrapolation!)
        static_track = str((ma_info or {}).get("track") or "unknown")
        avg_turn_5d = _parse_float((ma_info or {}).get("avg_turn_5d"))
        ma10 = _parse_positive_float((ma_info or {}).get("ma10"))
        ma20 = _parse_positive_float((ma_info or {}).get("ma20"))
        intraday_promoted = False
        if static_track == "trend":
            if turn is not None and turn >= INTRADAY_PROMOTION_TURNOVER_PCT:
                effective_track = "active"
                intraday_promoted = True
            else:
                effective_track = "trend"
        elif static_track == "active":
            effective_track = "active"
        else:
            effective_track = "active" if (turn is not None and turn >= INTRADAY_PROMOTION_TURNOVER_PCT) else "unknown"

        drawdown_from_high_pct: float | None = None
        if high is not None and high > 0.0:
            drawdown_from_high_pct = round(max((high - cur) / high * 100.0, 0.0), 4)

        # Guard against unadjusted MA10/MA20 on ex-dividend day (independent of cost_overridden!):
        # even if the user manually fixed cost via `override --cost`, ma_cache from pre-market DuckDB may
        # still be unadjusted; detect ex-div gap on ma_ref_prev vs exchange prev directly.
        ma_ref_prev = (
            _parse_positive_float((ma_info or {}).get("prev_close_for_ex_div"))
            if isinstance(ma_info, dict)
            else None
        )
        quote_name_upper = str((q.get("name") if isinstance(q, dict) else "") or "").strip().upper()
        pos_name_upper = str(pos.get("name") or "").strip().upper()
        has_ex_div_marker = bool(
            is_ex_div
            or (isinstance(q, dict) and q.get("ex_dividend") is True)
            or quote_name_upper.startswith(("XD", "XR", "DR"))
            or pos_name_upper.startswith(("XD", "XR", "DR"))
        )
        ma10_unadjusted = False
        if ma_ref_prev is not None and prev is not None:
            rel_gap = abs(ma_ref_prev - prev) / ma_ref_prev
            if rel_gap >= 0.01 or (has_ex_div_marker and rel_gap >= 0.002):
                ma10_unadjusted = True
        elif has_ex_div_marker:
            ma10_unadjusted = True

        vs_ma10_pct = (
            round((cur / ma10 - 1.0) * 100.0, 4)
            if (ma10 is not None and not ma10_unadjusted)
            else None
        )
        vs_ma20_pct = (
            round((cur / ma20 - 1.0) * 100.0, 4)
            if (ma20 is not None and not ma10_unadjusted)
            else None
        )

        overlay = _load_position_lifecycle_overlay(
            {"trade_date": trade_date, "payload": {"thscode": thscode, "cur": cur}},
            state_dir=state_dir,
            runtime_dir=aux_rdir,
        )
        contract_open = isinstance(overlay, dict) and overlay.get("contract_status") in ("open", "open_below_invalidation")
        available_raw = pos.get("available_qty")
        if available_raw is None:
            available_raw = pos.get("sellable_qty")
        available_qty = _parse_float(available_raw)
        snapshot_t1_locked = bool(
            qty is not None and qty > 0.0 and available_raw is not None
            and available_qty is not None and available_qty <= 0.0
        )
        contract_effective_date = str((overlay or {}).get("effective_date") or "")[:10]
        contract_t1_locked = bool(contract_open and contract_effective_date == trade_date)
        explicit_positive_qty = bool(
            available_raw is not None and available_qty is not None and available_qty > 0.0
        )
        override_t1_locked = bool(
            pos.get("intraday_added") is True
            and pos.get("price") is None
            and not explicit_positive_qty
        )
        t_plus_1_locked = snapshot_t1_locked or contract_t1_locked or override_t1_locked
        t_plus_1_reasons: list[str] = []
        if snapshot_t1_locked:
            t_plus_1_reasons.append("available_qty_zero")
        if contract_t1_locked:
            t_plus_1_reasons.append("open_contract_effective_today")
        if override_t1_locked:
            t_plus_1_reasons.append("intraday_override_added")

        valid_ma10 = ma10 if (ma10 is not None and ma10 > 0.0 and not ma10_unadjusted) else None
        shield_levels = bool(is_ex_div or has_ex_div_marker)
        old_hw = highwater_store.get(thscode) if isinstance(highwater_store.get(thscode), dict) else None
        stored_ever_above = bool(isinstance(old_hw, dict) and old_hw.get("ever_above_ma10") is True)
        old_peak_for_regime = _parse_positive_float((old_hw or {}).get("peak_price")) if isinstance(old_hw, dict) else None
        ever_above_ma10 = stored_ever_above
        if valid_ma10 is not None and not shield_levels:
            if (prev is not None and prev >= valid_ma10) or cur >= valid_ma10 or (
                old_peak_for_regime is not None and old_peak_for_regime >= valid_ma10
            ):
                ever_above_ma10 = True
        entry_under_ma10 = False
        if valid_ma10 is not None and not shield_levels:
            if cost is not None and cost > 0.0:
                entry_under_ma10 = cost < valid_ma10
            else:
                ez = (overlay or {}).get("entry_zone")
                if isinstance(ez, list) and len(ez) == 2:
                    ez_vals = [_parse_float(v) for v in ez]
                    if all(v is not None and v > 0.0 for v in ez_vals):
                        entry_under_ma10 = max(v for v in ez_vals if v is not None) < valid_ma10
        never_above_ma10 = bool(
            valid_ma10 is not None
            and not ever_above_ma10
            and (prev is None or prev < valid_ma10)
            and (old_peak_for_regime is None or old_peak_for_regime < valid_ma10)
            and cur < valid_ma10
        )
        entry_below_ma10 = bool(entry_under_ma10 and never_above_ma10)
        entry_regime = "left_rebound" if entry_below_ma10 else "right_trend"
        ma10_role = "overhead_resistance_trim_zone" if entry_regime == "left_rebound" else "trend_defense_reference"
        ma10_resistance_watch = bool(
            entry_regime == "left_rebound" and valid_ma10 is not None
            and cur < valid_ma10
            and ((high is not None and high >= valid_ma10) or cur >= valid_ma10 * 0.98)
        )

        contract_inv = _parse_positive_float((overlay or {}).get("invalidation_price")) if contract_open else None
        if shield_levels:
            contract_inv = None
        static_hard_stop, effective_hard_stop, hard_stop_basis, hard_stop_pct = _resolve_hard_stop_level(
            cost=cost,
            board_tier=board_tier,
            is_ex_div=shield_levels,
            contract_invalidation_price=contract_inv,
        )
        hard_stop_hit = bool(
            not shield_levels
            and (
                (static_hard_stop is not None and cur <= static_hard_stop + 1e-9)
                or (contract_inv is not None and cur <= contract_inv + 1e-9)
            )
        )

        broke_ma10 = bool(valid_ma10 is not None and cur < valid_ma10)
        drawdown_hit = bool(drawdown_from_high_pct is not None and drawdown_from_high_pct >= DRAWDOWN_ALERT_THRESHOLD_PCT)

        # Trend track (and promoted trend->active stocks) keep MA10 defense so gap-down high-volume breaks never slip.
        if effective_track == "trend" or intraday_promoted:
            if broke_ma10 and entry_regime != "left_rebound" and not t_plus_1_locked:
                stop_stage = "intraday_watch" if now_time < CLOSE_CONFIRM_START_TIME else "close_confirm"
                conditions.append({
                    "type": "trend_below_ma10",
                    "cur": cur,
                    "ma10": ma10,
                    "stop_stage": stop_stage,
                    "stop_stage_window": "09:30-14:29" if stop_stage == "intraday_watch" else "14:30-15:00",
                })
        if effective_track == "active":
            if drawdown_hit:
                conditions.append({
                    "type": "active_drawdown_from_high",
                    "cur": cur,
                    "high": high,
                    "drawdown_from_high_pct": drawdown_from_high_pct,
                    "threshold_pct": DRAWDOWN_ALERT_THRESHOLD_PCT,
                })

        # 4) Drawdown-reduction Rule A: profit_protection (strictly disabled on ex-dividend or invalid cost)
        # Note: position_peak_pnl_pct only records intraday / in-cache observed peaks on trade_date
        # (never multi-day historical holding highs). Require prior_profit_recorded is True so newly
        # opened or barely-green (+0.3%) positions never false-trigger profit protection on intraday pullback,
        # and respect dual-track semantics so low-turnover trend holdings do not burn 120m cooldown on noise.
        if not is_ex_div and cost is not None and unrealized_pnl_pct is not None:
            prev_peak = _parse_float(prior_peaks.get(thscode))
            if unrealized_pnl_pct > 0.0:
                peak_pnl_updates[thscode] = round(max(prev_peak or 0.0, unrealized_pnl_pct), 4)
            is_intraday_added = bool(
                pos.get("intraday_added") or (pos.get("override_applied") and pos.get("price") is None)
            )
            prior_profit_recorded = bool(
                (prev_peak is not None and prev_peak >= PROFIT_PROTECTION_MAX_GAIN_PCT)
                or (
                    not is_intraday_added
                    and prev is not None
                    and prev >= cost * (1.0 + PROFIT_PROTECTION_MAX_GAIN_PCT / 100.0)
                )
            )
            trigger_signals: list[str] = []
            if effective_track in ("trend", "unknown") or intraday_promoted:
                # Left-rebound treats MA10 as overhead resistance, not a profit-protection trigger.
                if broke_ma10 and entry_regime != "left_rebound":
                    trigger_signals.append("below_ma10")
            if effective_track in ("active", "unknown"):
                if drawdown_hit:
                    trigger_signals.append("drawdown_ge_2.5pct")
            if (
                prior_profit_recorded
                and 0.0 <= unrealized_pnl_pct <= PROFIT_PROTECTION_MAX_GAIN_PCT
                and trigger_signals
            ):
                conditions.append({
                    "type": "profit_protection",
                    "unrealized_pnl_pct": unrealized_pnl_pct,
                    "unrealized_pnl": unrealized_pnl,
                    "prior_profit_recorded": True,
                    "intraday_cache_peak_pnl_pct": prev_peak,
                    "peak_pnl_scope": "intraday_cache_only",
                    "trigger_signals": trigger_signals,
                    "buffer_max_pct": PROFIT_PROTECTION_MAX_GAIN_PCT,
                })

        # 5) Drawdown-reduction Rule B: deep_loss_alert (-8% warning / -10% emergency upgrade)
        if not is_ex_div and cost is not None and unrealized_pnl_pct is not None:
            if unrealized_pnl_pct <= DEEP_LOSS_EMERGENCY_PCT:
                is_deep_loss_emergency = True
                conditions.append({
                    "type": "deep_loss_alert",
                    "severity": "emergency",
                    "unrealized_pnl_pct": unrealized_pnl_pct,
                    "unrealized_pnl": unrealized_pnl,
                    "threshold_pct": DEEP_LOSS_EMERGENCY_PCT,
                })
            elif unrealized_pnl_pct <= DEEP_LOSS_WARN_PCT:
                conditions.append({
                    "type": "deep_loss_alert",
                    "severity": "warning",
                    "unrealized_pnl_pct": unrealized_pnl_pct,
                    "unrealized_pnl": unrealized_pnl,
                    "threshold_pct": DEEP_LOSS_WARN_PCT,
                })

        # 5b) Hard stop immediate (contract invalidation or board-tier static stop, never delayed to 14:30)
        if hard_stop_hit:
            conditions.append({
                "type": "hard_stop",
                "stop_stage": "hard_stop_immediate",
                "cur": cur,
                "hard_stop_price": effective_hard_stop,
                "hard_stop_basis": hard_stop_basis,
                "static_hard_stop_price": static_hard_stop,
                "contract_invalidation_price": contract_inv,
                "board_tier": board_tier,
                "hard_stop_pct": hard_stop_pct,
                "unrealized_pnl_pct": unrealized_pnl_pct,
                "t_plus_1_locked": t_plus_1_locked,
            })

        # 5c) Cross-day highwater tracking, one-time partial take-profit & trailing profit stop.
        # Ex-dividend sessions rebase the peak onto the ex-rights price and never emit
        # take-profit / trailing alerts (unadjusted pre-rights peaks must not look like a crash).
        ex_div_record_guard = bool(is_ex_div or has_ex_div_marker)
        if ex_div_record_guard:
            now_iso = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
            old_rec = highwater_store.get(thscode) if isinstance(highwater_store.get(thscode), dict) else {}
            session_extreme = cur if high is None else max(cur, high)
            already_shielded_today = bool(
                old_rec.get("ex_dividend_shield") is True and str(old_rec.get("peak_date") or "")[:10] == trade_date
            )
            if already_shielded_today:
                prior_peak = _parse_positive_float(old_rec.get("peak_price")) or cur
                ex_peak = max(prior_peak, session_extreme)
            else:
                ex_peak = session_extreme
            highwater_updates[thscode] = {
                "code": thscode,
                "cost_price": old_rec.get("cost_price"),
                "entry_date": old_rec.get("entry_date") or trade_date,
                "peak_price": round(ex_peak, 4),
                "peak_pnl_pct": None,
                "peak_date": trade_date,
                "first_profit_alerted": bool(old_rec.get("first_profit_alerted")),
                "trailing_alerted_tier": old_rec.get("trailing_alerted_tier") if old_rec.get("trailing_alerted_tier") in ("warn", "clear") else None,
                "decision_id": old_rec.get("decision_id"),
                "ever_above_ma10": bool(old_rec.get("ever_above_ma10")),
                "ex_dividend_shield": True,
                "reset_reason": "ex_dividend_day",
                "peak_rebase": True,
                "updated_at": now_iso,
            }
        else:
            now_iso = now.astimezone(SHANGHAI).isoformat(timespec="seconds")
            contract_decision_id = (overlay or {}).get("decision_id") if contract_open else None
            old_rec = highwater_store.get(thscode)
            reset_reason: str | None = None
            if old_rec is not None:
                old_cost = _parse_positive_float(old_rec.get("cost_price"))
                if cost is not None and cost > 0.0 and old_cost is not None and old_cost > 0.0:
                    if abs(cost - old_cost) / old_cost > HIGHWATER_COST_RESET_REL_TOL:
                        reset_reason = "cost_changed_gt_3pct"
                old_decision = old_rec.get("decision_id")
                if (
                    reset_reason is None
                    and contract_decision_id is not None
                    and isinstance(old_decision, str) and old_decision.strip()
                    and contract_decision_id != old_decision
                ):
                    reset_reason = "decision_id_changed"

            fresh_entry_date = (overlay or {}).get("effective_date") or trade_date

            def _same_day_position(entry_date_raw: Any) -> bool:
                if t_plus_1_locked or pos.get("intraday_added") is True:
                    return True
                return str(entry_date_raw or "")[:10] == trade_date

            if reset_reason is not None:
                record: dict[str, Any] = {
                    "code": thscode,
                    "cost_price": cost,
                    "entry_date": fresh_entry_date,
                    "peak_price": round(cur, 4),
                    "peak_pnl_pct": unrealized_pnl_pct,
                    "peak_date": trade_date,
                    "first_profit_alerted": False,
                    "trailing_alerted_tier": None,
                    "decision_id": contract_decision_id,
                    "ever_above_ma10": ever_above_ma10,
                    "ex_dividend_shield": False,
                    "reset_reason": reset_reason,
                    "updated_at": now_iso,
                }
            elif old_rec is None:
                entry_date_new = fresh_entry_date
                peak_price = cur if _same_day_position(entry_date_new) or high is None else max(cur, high)
                peak_pnl = round((peak_price / cost - 1.0) * 100.0, 4) if (cost is not None and cost > 0.0) else None
                record = {
                    "code": thscode,
                    "cost_price": cost,
                    "entry_date": entry_date_new,
                    "peak_price": round(peak_price, 4),
                    "peak_pnl_pct": peak_pnl,
                    "peak_date": trade_date,
                    "first_profit_alerted": False,
                    "trailing_alerted_tier": None,
                    "decision_id": contract_decision_id,
                    "ever_above_ma10": ever_above_ma10,
                    "ex_dividend_shield": False,
                    "reset_reason": None,
                    "updated_at": now_iso,
                }
            else:
                record = dict(old_rec)
                record["code"] = thscode
                if cost is not None and cost > 0.0:
                    record["cost_price"] = cost
                if contract_decision_id is not None:
                    record["decision_id"] = contract_decision_id
                if not record.get("entry_date"):
                    record["entry_date"] = fresh_entry_date
                record["ever_above_ma10"] = ever_above_ma10
                record["ex_dividend_shield"] = False
                record["reset_reason"] = None
                old_peak_price = _parse_positive_float(record.get("peak_price")) or cur
                if _same_day_position(record.get("entry_date")):
                    candidate_peak = cur
                else:
                    candidate_peak = cur if high is None else max(cur, high)
                if candidate_peak > old_peak_price:
                    record["peak_price"] = round(candidate_peak, 4)
                    record["peak_date"] = trade_date
                else:
                    record["peak_price"] = round(old_peak_price, 4)
                rec_cost = _parse_positive_float(record.get("cost_price"))
                computed_peak_pnl = (
                    round((record["peak_price"] / rec_cost - 1.0) * 100.0, 4)
                    if (rec_cost is not None and rec_cost > 0.0 and isinstance(record.get("peak_price"), (int, float)))
                    else None
                )
                prev_peak_pnl = _parse_float(record.get("peak_pnl_pct"))
                peak_candidates = [v for v in (prev_peak_pnl, computed_peak_pnl, unrealized_pnl_pct) if v is not None]
                record["peak_pnl_pct"] = round(max(peak_candidates), 4) if peak_candidates else None
                record["first_profit_alerted"] = bool(record.get("first_profit_alerted"))
                if record.get("trailing_alerted_tier") not in ("warn", "clear"):
                    record["trailing_alerted_tier"] = None
                record["updated_at"] = now_iso

            highwater_updates[thscode] = record

            rec_cost = _parse_positive_float(record.get("cost_price"))
            if rec_cost is not None and rec_cost > 0.0 and unrealized_pnl_pct is not None:
                partial_threshold = (
                    PROFIT_PARTIAL_PCT_GREEN
                    if (regime_light == "green" and not regime_fallback)
                    else PROFIT_PARTIAL_PCT_YELLOW_RED
                )
                if unrealized_pnl_pct >= partial_threshold and not record.get("first_profit_alerted"):
                    suggested = T_PLUS_1_ACTION_NOTE if t_plus_1_locked else "建议减半或锁利"
                    conditions.append({
                        "type": "profit_take_partial",
                        "unrealized_pnl_pct": unrealized_pnl_pct,
                        "threshold_pct": partial_threshold,
                        "regime_light": regime_light,
                        "regime_fallback": bool(regime_fallback),
                        "regime_basis": regime_basis,
                        "t_plus_1_locked": t_plus_1_locked,
                        "suggested_action": suggested,
                    })

                rec_peak_pnl = _parse_float(record.get("peak_pnl_pct"))
                activation_pct = TRAILING_ACTIVATION_PCT_BY_BOARD.get(board_tier, 5.0)
                rec_peak_price = _parse_positive_float(record.get("peak_price"))
                if (
                    rec_peak_pnl is not None and rec_peak_pnl >= activation_pct
                    and rec_peak_price is not None and rec_peak_price > 0.0 and cur < rec_peak_price
                ):
                    drawdown_pct = round((rec_peak_price - cur) / rec_peak_price * 100.0, 4)
                    warn_thr, clear_thr = TRAILING_DRAWDOWN_PCT_BY_BOARD.get(board_tier, (3.5, 5.0))
                    new_tier = "clear" if drawdown_pct >= clear_thr else ("warn" if drawdown_pct >= warn_thr else None)
                    old_tier_raw = record.get("trailing_alerted_tier")
                    old_tier = old_tier_raw if old_tier_raw in ("warn", "clear") else None
                    if new_tier is not None and _TRAILING_TIER_RANK[new_tier] > _TRAILING_TIER_RANK[old_tier]:
                        tier_threshold = clear_thr if new_tier == "clear" else warn_thr
                        if t_plus_1_locked:
                            suggested = T_PLUS_1_ACTION_NOTE
                        else:
                            suggested = "建议清仓锁利" if new_tier == "clear" else "建议减半/锁利"
                        conditions.append({
                            "type": "trailing_profit_stop",
                            "tier": new_tier,
                            "peak_price": round(rec_peak_price, 4),
                            "peak_pnl_pct": rec_peak_pnl,
                            "peak_date": record.get("peak_date"),
                            "drawdown_from_peak_pct": drawdown_pct,
                            "threshold_pct": tier_threshold,
                            "warn_threshold_pct": warn_thr,
                            "clear_threshold_pct": clear_thr,
                            "activation_threshold_pct": activation_pct,
                            "board_tier": board_tier,
                            "t_plus_1_locked": t_plus_1_locked,
                            "suggested_action": suggested,
                        })

        # Note: Red-Light #2 — ex-dividend gap MUST NEVER fire below-cost alerts.
        below_cost_suppressed = bool(is_ex_div and cost is not None and cur < cost)

        if not conditions:
            continue

        defense_levels = _compute_defense_levels(
            cur=cur,
            cost=cost,
            ma10=ma10,
            ma20=ma20,
            prev=prev,
            day_high=high,
            day_low=low,
            limit_down=limit_down,
            limit_up=limit_up,
            is_ex_div=is_ex_div,
            ma_unadjusted=ma10_unadjusted,
            entry_regime=entry_regime,
            hard_stop_price=effective_hard_stop,
            hard_stop_basis=hard_stop_basis,
        )

        # Merge all conditions for the same stock in the same round into ONE event (1 quota unit).
        # If both limit_down and deep_loss_10 fire together, lock BOTH upgrade keys on ack so a 1-cent
        # bounce off limit-down does not immediately re-fire a duplicate deep_loss_10 emergency alert.
        stop_stages = {
            str(c.get("stop_stage"))
            for c in conditions
            if isinstance(c, dict) and c.get("stop_stage")
        }
        # Hard stop is immediate: it must not wait out a morning MA10-watch cooldown or the daily quota.
        is_emergency_event = bool(is_limit_down or is_deep_loss_emergency or ("hard_stop_immediate" in stop_stages))
        has_trailing_clear = any(
            isinstance(c, dict) and c.get("type") == "trailing_profit_stop" and c.get("tier") == "clear"
            for c in conditions
        )
        has_trailing_warn = any(
            isinstance(c, dict) and c.get("type") == "trailing_profit_stop" and c.get("tier") == "warn"
            for c in conditions
        )
        extra_upgrade_keys: list[str] = []
        upgrade_key: str | None = None
        dedupe_suffix = ""

        def _take_upgrade(key: str, suffix: str) -> None:
            nonlocal upgrade_key, dedupe_suffix
            if upgrade_key is None:
                upgrade_key = key
                dedupe_suffix = suffix
            elif upgrade_key != key and key not in extra_upgrade_keys:
                extra_upgrade_keys.append(key)

        if is_limit_down:
            _take_upgrade(f"pos:{thscode}:limit_down", ":limit_down")
        if is_deep_loss_emergency:
            _take_upgrade(f"pos:{thscode}:deep_loss_10", ":deep_loss_10")
        if "hard_stop_immediate" in stop_stages:
            _take_upgrade(f"pos:{thscode}:hard_stop", ":hard_stop")
        if not is_emergency_event and has_trailing_clear:
            _take_upgrade(f"pos:{thscode}:trailing_clear", ":trailing_clear")
        if not is_emergency_event and "close_confirm" in stop_stages:
            _take_upgrade(f"pos:{thscode}:close_confirm", ":close_confirm")
        if not is_emergency_event and has_trailing_warn:
            _take_upgrade(f"pos:{thscode}:trailing_warn", ":trailing_warn")

        highwater_commit: dict[str, Any] = {}
        if any(isinstance(c, dict) and c.get("type") == "profit_take_partial" for c in conditions):
            highwater_commit["first_profit_alerted"] = True
        trailing_tier = next(
            (
                c.get("tier")
                for c in conditions
                if isinstance(c, dict) and c.get("type") == "trailing_profit_stop" and c.get("tier") in ("warn", "clear")
            ),
            None,
        )
        if trailing_tier is not None:
            highwater_commit["trailing_alerted_tier"] = trailing_tier
        upgrade_cooldown_sec = (
            HARD_STOP_UPGRADE_COOLDOWN_SEC if "hard_stop_immediate" in stop_stages else None
        )

        event_payload: dict[str, Any] = {
                    "thscode": thscode,
                    "name": pos.get("name") or q.get("name") or "",
                    "board_tier": board_tier,
                    "static_track": static_track,
                    "effective_track": effective_track,
                    "intraday_promoted_to_active": intraday_promoted,
                    "avg_turn_5d": avg_turn_5d,
                    "actual_cum_turn_pct": turn,
                    "cur": cur,
                    "prev": prev,
                    "pct": pct,
                    "high": high,
                    "low": low,
                    "ma10": ma10,
                    "ma20": ma20,
                    "vs_ma10_pct": vs_ma10_pct,
                    "vs_ma20_pct": vs_ma20_pct,
                    "drawdown_from_high_pct": drawdown_from_high_pct,
                    "limit_up_price": limit_up,
                    "limit_down_price": limit_down,
                    "position_market_value": position_market_value,
                    "weight_pct": weight_pct,
                    "weight_basis": "holdings_mv_only",
                    "overweight_alert": overweight_alert,
                    "unrealized_pnl": unrealized_pnl,
                    "unrealized_pnl_pct": unrealized_pnl_pct,
                    "day_pnl": day_pnl,
                    "hs300_pct": hs300_pct,
                    "alpha_vs_hs300_pp": alpha_vs_hs300_pp,
                    "defense_levels": defense_levels,
                    "override_applied": bool(pos.get("override_applied", False)),
                    "cost_unadjusted_ex_dividend": is_ex_div,
                    "ex_dividend_reason": ex_div_reason,
                    "below_cost_alert": False if is_ex_div else bool(cost is not None and cur < cost),
                    "below_cost_suppressed_ex_dividend": below_cost_suppressed,
                    "ma10_unadjusted_ex_dividend": ma10_unadjusted,
                    "entry_regime": entry_regime,
                    "entry_below_ma10": entry_below_ma10,
                    "ma10_role": ma10_role,
                    "ma10_resistance_watch": ma10_resistance_watch,
                    "t_plus_1_locked": t_plus_1_locked,
                    "t_plus_1_locked_reason": t_plus_1_reasons,
                    "static_hard_stop_price": static_hard_stop,
                    "hard_stop_price": effective_hard_stop,
                    "hard_stop_basis": hard_stop_basis,
                    "regime_light": regime_light,
                    "regime_fallback": bool(regime_fallback),
                    "regime_basis": regime_basis,
                    "conditions": conditions,
                }
        if highwater_commit:
            event_payload["highwater_commit"] = highwater_commit
        events.append(
            _build_event(
                trade_date=trade_date,
                event_type="position_defense",
                dedupe_key=f"pos:{thscode}{dedupe_suffix}",
                cooldown_key=f"pos:{thscode}",
                upgrade_cooldown_key=upgrade_key,
                extra_upgrade_cooldown_keys=extra_upgrade_keys or None,
                is_emergency=is_emergency_event,
                consumes_quota=not is_emergency_event,
                upgrade_cooldown_sec=upgrade_cooldown_sec,
                now=now,
                payload=event_payload,
            )
        )

    # 6) Drawdown-reduction Rule C: portfolio_negative_alpha (requires >=1 valid position AND live HS300)
    port_day_pct = portfolio_perf["portfolio_day_pct"]
    if (
        portfolio_perf["valid_position_count"] >= 1
        and port_day_pct is not None
        and hs300_pct is not None
    ):
        port_alpha = round(port_day_pct - hs300_pct, 4)
        if port_alpha <= PORTFOLIO_NEG_ALPHA_WARN_PP:
            is_severe = port_alpha <= PORTFOLIO_NEG_ALPHA_SEVERE_PP
            dragger_candidates.sort(key=lambda d: float(d["day_pnl"]))
            events.append(
                _build_event(
                    trade_date=trade_date,
                    event_type="portfolio_negative_alpha",
                    dedupe_key="portfolio:negative_alpha:severe" if is_severe else "portfolio:negative_alpha",
                    cooldown_key="portfolio:negative_alpha",
                    upgrade_cooldown_key="portfolio:negative_alpha:severe" if is_severe else None,
                    # Once severe (-3pp) is delivered, align base cooldown to 24h too so a later bounce to
                    # -2.1pp does not paradoxically re-fire a lower-tier warning while deeper losses stay silent.
                    cooldown_sec=(
                        PORTFOLIO_NEG_ALPHA_UPGRADE_COOLDOWN_SEC
                        if is_severe
                        else PORTFOLIO_NEG_ALPHA_COOLDOWN_SEC
                    ),
                    upgrade_cooldown_sec=(
                        PORTFOLIO_NEG_ALPHA_UPGRADE_COOLDOWN_SEC
                        if is_severe
                        else PORTFOLIO_NEG_ALPHA_COOLDOWN_SEC
                    ),
                    is_emergency=False,
                    consumes_quota=True,
                    now=now,
                    payload={
                        "severity": "severe" if is_severe else "warning",
                        "threshold_pp": PORTFOLIO_NEG_ALPHA_SEVERE_PP if is_severe else PORTFOLIO_NEG_ALPHA_WARN_PP,
                        "weight_basis": "holdings_mv_only",
                        "total_holdings_mv": total_holdings_mv,
                        "valid_position_count": portfolio_perf["valid_position_count"],
                        "portfolio_day_pct": port_day_pct,
                        "portfolio_day_pnl": portfolio_perf["portfolio_day_pnl"],
                        "hs300_pct": hs300_pct,
                        "portfolio_alpha_vs_hs300_pp": port_alpha,
                        "top_draggers": dragger_candidates[:3],
                        "reference_only": True,
                    },
                )
            )

    events.sort(key=_event_priority_key)
    return events, held_codes6, 0, degraded, peak_pnl_updates, active_thscodes, holdings_resolved_ok, highwater_updates


# ------------------------------------------------------------------ Event 2: Market light shift

def _default_hithink_snapshot_breadth(timeout: float = HITHINK_SNAPSHOT_TIMEOUT_SEC) -> dict[str, Any]:
    """Reuse runtime_public_market paginated hithink breadth with truncation & min-sample gates."""
    gaps: list[str] = []
    stats, _total, truncated = _fetch_hithink_breadth(
        _default_hithink_call,
        gaps,
        timeout=timeout,
    )
    if not isinstance(stats, dict) or truncated:
        raise RuntimeError(f"hithink market snapshot truncated or unavailable ({';'.join(gaps[:2])})")
    valid = int(stats.get("valid_count") or 0)
    down = int(stats.get("down") or 0)
    median_pct = _parse_float(stats.get("median_pct"))
    if valid < MIN_VALID_BREADTH_STOCKS or median_pct is None:
        raise RuntimeError(f"hithink market snapshot insufficient valid sample: {valid} < {MIN_VALID_BREADTH_STOCKS}")
    return {
        "decliner_share_pct": round(down / valid * 100.0, 4),
        "median_daily_return_pct": round(median_pct, 4),
        "valid_count": valid,
        "source": "hithink_market_snapshot",
    }


def _fetch_intraday_market_breadth(
    *,
    trade_date: str,
    now: dt.datetime,
    deadline: float,
    sector_heatmap_url: str | None,
    heatmap_fetcher: Callable[[str, float], dict[str, Any]] | None,
    hithink_breadth_fetcher: Callable[[float], dict[str, Any]] | None,
) -> tuple[dict[str, Any] | None, bool, str | None]:
    """Fetch breadth preferring :18975/api/rotation/summary; degrade ONLY on strict health gates.

    Explicitly does NOT degrade on `membership_partial == True`.
    Returns (breadth_dict, degraded_bool, fallback_reason).
    """
    remaining = deadline - time.monotonic()
    if remaining <= MIN_STEP_BUDGET_SEC:
        return None, True, "budget_exhausted"

    fallback_reason: str | None = None
    try:
        base_url = validate_loopback_base_url(
            sector_heatmap_url or os.environ.get("SECTOR_HEATMAP_BASE_URL") or DEFAULT_SECTOR_HEATMAP_URL
        )
        url = f"{base_url}/api/rotation/summary"
        hm_timeout = min(HEATMAP_TIMEOUT_SEC, remaining)
        payload = (
            heatmap_fetcher(url, hm_timeout)
            if heatmap_fetcher is not None
            else fetch_loopback_json(url, timeout=hm_timeout)
        )
        if not isinstance(payload, dict):
            fallback_reason = "heatmap_non_dict"
        elif isinstance(payload.get("http_status"), int) and payload["http_status"] >= 400:
            fallback_reason = f"heatmap_http_{payload['http_status']}"
        elif str(payload.get("error_category") or "").strip():
            fallback_reason = f"heatmap_error:{payload['error_category']}"
        elif payload.get("collection_state") is not None and str(payload.get("collection_state")).strip().lower() != "ready":
            fallback_reason = f"heatmap_state:{payload.get('collection_state')}"
        elif _is_truthy_stale(payload.get("stale")):
            fallback_reason = "heatmap_stale"
        else:
            mb = payload.get("market_breadth")
            if not isinstance(mb, dict):
                fallback_reason = "market_breadth_missing"
            elif _is_truthy_stale(mb.get("stale")):
                fallback_reason = "market_breadth_stale"
            else:
                decliner = _parse_float(mb.get("decliner_share_pct"))
                median_ret = _parse_float(mb.get("median_daily_return_pct"))
                coverage = _parse_float(mb.get("coverage_pct"))
                sampled_raw = mb.get("sampled_at") or payload.get("snapshot_time")
                sampled_dt = _parse_iso_dt(sampled_raw)
                age_sec = (now - sampled_dt).total_seconds() if sampled_dt is not None else None
                if decliner is None or median_ret is None:
                    fallback_reason = "missing_decliner_or_median"
                elif coverage is None or coverage < HEATMAP_MIN_COVERAGE_PCT:
                    fallback_reason = f"coverage_lt_95({coverage})"
                elif sampled_dt is None:
                    fallback_reason = "sampled_at_missing_or_invalid"
                elif sampled_dt.date().isoformat() != trade_date:
                    fallback_reason = f"sampled_at_date_mismatch({sampled_dt.date().isoformat()}!={trade_date})"
                elif age_sec is not None and age_sec < -5.0:
                    fallback_reason = f"sampled_at_future({round(age_sec, 1)}s)"
                elif age_sec is not None and age_sec > HEATMAP_MAX_STALE_AGE_SEC:
                    fallback_reason = f"sampled_at_lag_gt_{int(HEATMAP_MAX_STALE_AGE_SEC)}s({round(age_sec, 1)})"
                else:
                    return (
                        {
                            "decliner_share_pct": round(decliner, 4),
                            "median_daily_return_pct": round(median_ret, 4),
                            "coverage_pct": round(coverage, 4),
                            "sampled_at": sampled_dt.isoformat(timespec="seconds"),
                            "membership_partial": mb.get("membership_partial"),
                            "source": "sector_heatmap_summary",
                        },
                        False,
                        None,
                    )
    except Exception as exc:
        fallback_reason = f"heatmap_request_failed:{str(exc)[:80]}"

    # Fallback to hithink-finance market snapshot
    rem_fb = deadline - time.monotonic()
    if rem_fb <= MIN_STEP_BUDGET_SEC:
        return None, True, f"{fallback_reason}|fallback_budget_exhausted"
    fb_timeout = min(HITHINK_SNAPSHOT_TIMEOUT_SEC, rem_fb)
    fb_fn = hithink_breadth_fetcher or _default_hithink_snapshot_breadth
    try:
        fb_data = fb_fn(fb_timeout)
        decliner = _parse_float(fb_data.get("decliner_share_pct"))
        median_ret = _parse_float(fb_data.get("median_daily_return_pct"))
        if decliner is None or median_ret is None:
            return None, True, f"{fallback_reason}|hithink_invalid"
        return (
            {
                "decliner_share_pct": round(decliner, 4),
                "median_daily_return_pct": round(median_ret, 4),
                "source": str(fb_data.get("source") or "hithink_market_snapshot"),
                "fallback_reason": fallback_reason,
            },
            True,
            fallback_reason,
        )
    except Exception as exc:
        return None, True, f"{fallback_reason}|hithink_failed:{str(exc)[:80]}"


def _read_effective_market_light(
    trade_date: str,
    aux_rdir: Path | None,
    state: dict[str, Any] | None,
    *,
    round_light_events: list[dict[str, Any]] | None = None,
    in_flight_light: str | None = None,
    fallback_t1_regime: bool = False,
) -> str:
    """Read current market_light across same-round shifts, in-flight shifts, chain, state, and optional T-1 regime."""
    for ev in reversed(round_light_events or []):
        if ev.get("event_type") == "market_light_shift":
            pl = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
            to_light = str(pl.get("to_light") or "").strip().lower()
            if to_light in ("red", "yellow_intraday_repair", "yellow"):
                return to_light
    if isinstance(in_flight_light, str):
        infl = in_flight_light.strip().lower()
        if infl in ("red", "yellow_intraday_repair", "yellow"):
            return infl

    chain_light: str | None = None
    chain_ts: dt.datetime | None = None
    if aux_rdir is not None:
        chain_path = aux_rdir / f"{trade_date}.jsonl"
        if chain_path.is_file():
            try:
                records = _read_jsonl(chain_path)
            except (OSError, json.JSONDecodeError):
                records = []
            for rec in reversed(records):
                if rec.get("usable_as_baseline") is False:
                    continue
                flags = rec.get("flags")
                if isinstance(flags, dict) and isinstance(flags.get("market_light"), str) and flags["market_light"].strip():
                    chain_light = flags["market_light"].strip().lower()
                    chain_ts = _parse_iso_dt(rec.get("captured_at"))
                    break

    sentinel_light = (state or {}).get("current_market_light")
    sentinel_ts = _parse_iso_dt((state or {}).get("market_light_updated_at"))
    if isinstance(sentinel_light, str) and sentinel_light.strip():
        if chain_light is None:
            return sentinel_light.strip().lower()
        if sentinel_ts is not None and (chain_ts is None or sentinel_ts >= chain_ts):
            return sentinel_light.strip().lower()
    if chain_light is not None:
        return chain_light
    if fallback_t1_regime and aux_rdir is not None:
        regime_light, regime_fallback, _basis = _resolve_regime_light(aux_rdir, trade_date)
        if not regime_fallback:
            return regime_light
    return "yellow"


def _evaluate_market_light_event(
    *,
    trade_date: str,
    now: dt.datetime,
    aux_rdir: Path,
    state: dict[str, Any],
    deadline: float,
    sector_heatmap_url: str | None,
    heatmap_fetcher: Callable[[str, float], dict[str, Any]] | None,
    hithink_breadth_fetcher: Callable[[float], dict[str, Any]] | None,
    breadth_sink: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """Evaluate Event 2 (market_light_shift). Never emits official green light intraday."""
    breadth, degraded, fb_reason = _fetch_intraday_market_breadth(
        trade_date=trade_date,
        now=now,
        deadline=deadline,
        sector_heatmap_url=sector_heatmap_url,
        heatmap_fetcher=heatmap_fetcher,
        hithink_breadth_fetcher=hithink_breadth_fetcher,
    )
    if breadth is None:
        return [], 1, 1

    decliner = float(breadth["decliner_share_pct"])
    if breadth_sink is not None:
        breadth_sink["decliner_share_pct"] = decliner
        breadth_sink["source"] = breadth.get("source")
    median_ret = float(breadth["median_daily_return_pct"])
    current_light = _read_effective_market_light(trade_date, aux_rdir, state)
    events: list[dict[str, Any]] = []

    if current_light in ("yellow", "yellow_intraday_repair", "green"):
        state["repair_streak"] = 0
        # Stage B-0 P90 single-round emergency fast-path (exempt from avoidance window)
        if decliner > P90_DECLINER_SHARE_PCT and median_ret <= P90_MEDIAN_RETURN_PCT:
            state["red_streak"] = int(state.get("red_streak") or 0) + 1
            events.append(
                _build_event(
                    trade_date=trade_date,
                    event_type="market_light_shift",
                    dedupe_key=f"light:yellow_to_red:p90",
                    cooldown_key="light:yellow_to_red",
                    upgrade_cooldown_key="light:yellow_to_red:p90",
                    is_emergency=True,
                    consumes_quota=False,
                    now=now,
                    payload={
                        "from_light": current_light,
                        "to_light": "red",
                        "trigger_reason": "p90_ice_point",
                        "not_official_green_light": True,
                        "decliner_share_pct": decliner,
                        "median_daily_return_pct": median_ret,
                        "breadth_source": breadth["source"],
                        "fallback_reason": fb_reason,
                    },
                )
            )
        elif decliner > RED_DECLINER_SHARE_PCT and median_ret <= RED_MEDIAN_RETURN_PCT:
            state["red_streak"] = int(state.get("red_streak") or 0) + 1
            if state["red_streak"] >= 2:
                events.append(
                    _build_event(
                        trade_date=trade_date,
                        event_type="market_light_shift",
                        dedupe_key="light:yellow_to_red",
                        cooldown_key="light:yellow_to_red",
                        is_emergency=False,
                        consumes_quota=True,
                        now=now,
                        payload={
                            "from_light": current_light,
                            "to_light": "red",
                            "trigger_reason": "consecutive_2_rounds_red",
                            "consecutive_rounds": state["red_streak"],
                            "not_official_green_light": True,
                            "decliner_share_pct": decliner,
                            "median_daily_return_pct": median_ret,
                            "breadth_source": breadth["source"],
                            "fallback_reason": fb_reason,
                        },
                    )
                )
        else:
            state["red_streak"] = 0
    elif current_light == "red":
        state["red_streak"] = 0
        if decliner < REPAIR_DECLINER_SHARE_PCT and median_ret > REPAIR_MEDIAN_RETURN_PCT:
            state["repair_streak"] = int(state.get("repair_streak") or 0) + 1
            if state["repair_streak"] >= 2:
                events.append(
                    _build_event(
                        trade_date=trade_date,
                        event_type="market_light_shift",
                        dedupe_key="light:red_to_yellow_intraday_repair",
                        cooldown_key="light:red_to_yellow_intraday_repair",
                        is_emergency=False,
                        consumes_quota=True,
                        now=now,
                        payload={
                            "from_light": "red",
                            "to_light": "yellow_intraday_repair",
                            "trigger_reason": "consecutive_2_rounds_repair",
                            "consecutive_rounds": state["repair_streak"],
                            "not_official_green_light": True,
                            "decliner_share_pct": decliner,
                            "median_daily_return_pct": median_ret,
                            "breadth_source": breadth["source"],
                            "fallback_reason": fb_reason,
                        },
                    )
                )
        else:
            state["repair_streak"] = 0

    return events, 0, (1 if degraded else 0)


# ------------------------------------------------------------------ Event 3: Catalyst & FinAgent offline

def _load_source_red_flags(source_ledger_path: Path | None) -> dict[str, list[str]]:
    """Index red-flag error_tags per normalized author handle from source_ledger.jsonl."""
    if source_ledger_path is None or not source_ledger_path.is_file():
        return {}
    flags_by_author: dict[str, set[str]] = {}
    try:
        records = _read_jsonl(source_ledger_path)
    except (OSError, json.JSONDecodeError):
        return {}
    for rec in records:
        key = _normalize_handle(str(rec.get("author_key") or rec.get("author_handle") or ""))
        if not key:
            continue
        for tag in rec.get("error_tags") or []:
            if isinstance(tag, str) and tag.strip():
                flags_by_author.setdefault(key, set()).add(tag.strip())
        if str(rec.get("verdict") or "").strip().lower() == "falsified":
            flags_by_author.setdefault(key, set()).add("FALSIFIED_HISTORY")
    return {k: sorted(v) for k, v in flags_by_author.items()}


def _is_generic_sector_term(term: str) -> bool:
    cleaned = str(term or "").strip().lower()
    return not cleaned or cleaned in GENERIC_SECTOR_BLOCKLIST


def _load_watchlist(watchlist_path: Path | None) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Load audited watchlist (<=50 symbols) & themes, stripping generic sector words from aliases."""
    symbols: dict[str, dict[str, Any]] = {}
    themes: list[str] = []
    if watchlist_path is None or not watchlist_path.is_file():
        return symbols, themes
    data = _read_json_safe(watchlist_path)
    if not isinstance(data, dict):
        return symbols, themes

    raw_items = data.get("symbols") or data.get("watchlist") or []
    if isinstance(raw_items, list):
        for item in raw_items[:MAX_WATCHLIST_SYMBOLS]:
            if not isinstance(item, dict):
                continue
            thscode = _normalize_thscode(item.get("thscode"), item.get("code"), item.get("exchange"))
            code6 = thscode.split(".", 1)[0] if "." in thscode else str(item.get("code") or "").strip()
            if len(code6) != 6 or not code6.isdigit():
                continue
            clean_aliases: list[str] = []
            for alias in item.get("aliases") or []:
                text = str(alias or "").strip()
                if len(text) >= 2 and not _is_generic_sector_term(text):
                    clean_aliases.append(text)
            clean_name = clean_stock_name(item.get("name") or item.get("stock_name"), thscode or code6)
            symbols[code6] = {
                "code6": code6,
                "thscode": thscode if "." in thscode else code6,
                "name": clean_name,
                "aliases": list(dict.fromkeys(clean_aliases)),
            }

    raw_themes = data.get("themes") or []
    if isinstance(raw_themes, list):
        for t in raw_themes:
            text = str(t or "").strip()
            if len(text) >= 2:
                themes.append(text)
    return symbols, list(dict.fromkeys(themes))


def _extract_event_text(row: dict[str, Any]) -> str:
    parts: list[str] = []
    canonical_text = row.get("canonical_text")
    if isinstance(canonical_text, str) and canonical_text.strip():
        parts.append(canonical_text.strip())
    raw_json_str = row.get("raw_json")
    if isinstance(raw_json_str, str) and raw_json_str.strip():
        try:
            raw_obj = json.loads(raw_json_str)
            if isinstance(raw_obj, dict):
                for key in ("text", "full_text", "title", "content", "summary", "body"):
                    val = raw_obj.get(key)
                    if isinstance(val, str) and val.strip():
                        parts.append(val.strip())
        except json.JSONDecodeError:
            parts.append(raw_json_str.strip())
    for json_col in ("tags_json", "evidence_json"):
        col_val = row.get(json_col)
        if isinstance(col_val, str) and col_val.strip():
            parts.append(col_val.strip())
    return "\n".join(parts)


def _open_readonly_sqlite(db_path: Path, *, timeout: float = SQLITE_BUSY_TIMEOUT_SEC) -> sqlite3.Connection:
    """Open SQLite in strict read-only URI mode WITHOUT immutable=1 (WAL live visibility)."""
    encoded = urllib.parse.quote(str(db_path.resolve()), safe="/:")
    uri = f"file:{encoded}?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=max(0.1, timeout))


def _evaluate_finagent_events(
    *,
    trade_date: str,
    now: dt.datetime,
    state: dict[str, Any],
    finagent_db: Path | None,
    watchlist_path: Path | None,
    source_ledger_path: Path | None,
    held_codes6: set[str],
    deadline: float,
    known_names: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], int, int]:
    """Evaluate Event 3 (catalyst_alert & finagent_offline) via WAL-safe read-only SQLite."""
    if finagent_db is None or not finagent_db.is_file():
        return [], 0, 0
    remaining = deadline - time.monotonic()
    if remaining <= MIN_STEP_BUDGET_SEC:
        return [], 0, 1

    events: list[dict[str, Any]] = []
    watchlist_symbols, watchlist_themes = _load_watchlist(watchlist_path)
    red_flags_by_author = _load_source_red_flags(source_ledger_path)

    # Merge in-memory held 6-digit codes with audited watchlist (<=50 watchlist symbols preserved independently).
    target_codes6: dict[str, list[str]] = {}
    for c6 in sorted(held_codes6):
        if len(c6) == 6 and c6.isdigit():
            target_codes6[c6] = []
    for c6, meta in watchlist_symbols.items():
        target_codes6[c6] = list(meta.get("aliases") or [])

    try:
        conn = _open_readonly_sqlite(finagent_db, timeout=min(SQLITE_BUSY_TIMEOUT_SEC, remaining))
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return [], 1, 1

    try:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }

        # 3.1 Offline self-check on ingestion_runs (>45m without success/completed/ok, <=1/day)
        if "ingestion_runs" in tables and not state.get("finagent_offline_alerted_today"):
            run_rows = conn.execute(
                "SELECT ended_at FROM ingestion_runs "
                "WHERE lower(status) IN ('success', 'completed', 'ok') AND ended_at IS NOT NULL "
                "ORDER BY id DESC LIMIT 50"
            ).fetchall()
            parsed_ends = [
                ts for r in run_rows
                if (ts := _parse_iso_dt(r["ended_at"], default_tz=dt.timezone.utc)) is not None
            ]
            last_ok_dt = max(parsed_ends) if parsed_ends else None
            offline = (
                last_ok_dt is None
                or (now - last_ok_dt).total_seconds() > FINAGENT_OFFLINE_THRESHOLD_SEC
            )
            if offline:
                age_min = (
                    round((now - last_ok_dt).total_seconds() / 60.0, 1)
                    if last_ok_dt is not None
                    else None
                )
                events.append(
                    _build_event(
                        trade_date=trade_date,
                        event_type="finagent_offline",
                        dedupe_key=f"finagent_offline:{trade_date}",
                        cooldown_key=f"finagent_offline:{trade_date}",
                        is_emergency=False,
                        consumes_quota=False,
                        now=now,
                        payload={
                            "last_success_ended_at": last_ok_dt.isoformat(timespec="seconds") if last_ok_dt else None,
                            "minutes_since_last_success": age_min,
                            "threshold_minutes": 45,
                        },
                    )
                )

        # 3.2 Cursor-based incremental query: LIMIT 200 on raw_events BEFORE LEFT JOIN fact_signals
        if "raw_events" not in tables:
            return events, 0, 0

        cursor_id = state.get("finagent_cursor_id")
        if cursor_id is None:
            max_row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM raw_events").fetchone()
            state["finagent_cursor_id"] = int(max_row["max_id"]) if max_row else 0
            return events, 0, 0

        has_signals = "fact_signals" in tables
        has_norm = "normalized_posts" in tables
        base_sub = (
            "(SELECT id, source, source_post_id, author_username, author_name, "
            "        created_at, fetched_at, raw_json "
            " FROM raw_events WHERE id > ? ORDER BY id ASC LIMIT 200) r"
        )
        select_cols = [
            "r.id, r.source, r.source_post_id, r.author_username, r.author_name",
            "r.created_at, r.fetched_at, r.raw_json",
        ]
        joins: list[str] = []
        if has_signals:
            select_cols.append(
                "s.id AS signal_id, s.event_key, s.signal_type, s.sentiment, "
                "s.score, s.confidence, s.tags_json, s.evidence_json"
            )
            joins.append("LEFT JOIN fact_signals s ON s.raw_event_id = r.id")
        if has_norm:
            select_cols.append("np.canonical_text")
            joins.append("LEFT JOIN normalized_posts np ON np.raw_event_id = r.id")
        sql = f"SELECT {', '.join(select_cols)} FROM {base_sub} {' '.join(joins)} ORDER BY r.id ASC"
        raw_rows = conn.execute(sql, (int(cursor_id),)).fetchall()
    except sqlite3.Error:
        return events, 1, 1
    finally:
        conn.close()

    if not raw_rows:
        return events, 0, 0

    # Collapse 1:N fact_signals by raw_events.id (keeping highest-scoring signal metadata)
    grouped: dict[int, dict[str, Any]] = {}
    max_seen_id = int(cursor_id)
    for r in raw_rows:
        rec = dict(r)
        rid = int(rec["id"])
        if rid > max_seen_id:
            max_seen_id = rid
        existing = grouped.get(rid)
        if existing is None:
            grouped[rid] = rec
        else:
            prev_score = _parse_float(existing.get("score")) or -1.0
            curr_score = _parse_float(rec.get("score")) or -1.0
            if curr_score > prev_score:
                grouped[rid] = rec

    state["finagent_cursor_id"] = max_seen_id

    # Prune theme_mentions outside 30m window (based on post created_at)
    theme_mentions = state.get("theme_mentions")
    if not isinstance(theme_mentions, dict):
        theme_mentions = {}
    pruned_mentions: dict[str, list[dict[str, str]]] = {}
    for theme_key, entries in theme_mentions.items():
        if not isinstance(entries, list):
            continue
        kept = []
        for ent in entries:
            if not isinstance(ent, dict):
                continue
            ts = _parse_iso_dt(ent.get("ts"), default_tz=dt.timezone.utc)
            if ts is not None and (now - ts).total_seconds() <= THEME_MULTI_AUTHOR_WINDOW_SEC:
                kept.append({"author": str(ent.get("author") or ""), "ts": ts.isoformat(timespec="seconds")})
        if kept:
            pruned_mentions[theme_key] = kept

    for rid in sorted(grouped):
        row = grouped[rid]
        # FinAgent stores naive timestamps in UTC (finagent_monitor_v3/utils/time.py).
        fetched_dt = _parse_iso_dt(row.get("fetched_at"), default_tz=dt.timezone.utc)
        created_dt = _parse_iso_dt(row.get("created_at"), default_tz=dt.timezone.utc)
        # Anti-backfill spam dual window: fetched <= 60m AND created <= 6h
        if fetched_dt is None or (now - fetched_dt).total_seconds() > FINAGENT_FETCH_LOOKBACK_SEC:
            continue
        if created_dt is None or (now - created_dt).total_seconds() > FINAGENT_CREATED_LOOKBACK_SEC:
            continue

        text = _extract_event_text(row)
        if not text:
            continue
        lower_text = text.lower()

        author_raw = str(row.get("author_username") or row.get("author_name") or "").strip()
        author_key = _normalize_handle(author_raw) or f"anon_{rid}"
        author_red_flags = red_flags_by_author.get(author_key, [])
        source_flag = "red_flag" if author_red_flags else ("clean" if source_ledger_path and source_ledger_path.is_file() else "unknown")

        # Match 1: 6-digit code or audited unambiguous alias (with generic sector words hard-blocked)
        found_codes6 = set(_CODE6_RE.findall(text))
        matched_symbols: list[dict[str, Any]] = []
        for code6, aliases in target_codes6.items():
            matched_by: list[str] = []
            if code6 in found_codes6:
                matched_by.append(f"code:{code6}")
            for alias in aliases:
                if _is_generic_sector_term(alias):
                    continue
                if alias.lower() in lower_text:
                    matched_by.append(f"alias:{alias}")
            if matched_by:
                item_name = clean_stock_name((known_names or {}).get(code6), code6) or clean_stock_name(
                    (watchlist_symbols.get(code6) or {}).get("name"), code6,
                )
                sym_entry: dict[str, Any] = {
                    "code6": code6,
                    "is_held": code6 in held_codes6,
                    "matched_by": matched_by,
                }
                if item_name:
                    sym_entry["name"] = item_name
                matched_symbols.append(sym_entry)

        if matched_symbols:
            primary_code = matched_symbols[0]["code6"]
            sym_key = f"catalyst:sym:{primary_code}"
            events.append(
                _build_event(
                    trade_date=trade_date,
                    event_type="catalyst_alert",
                    dedupe_key=sym_key,
                    cooldown_key=sym_key,
                    is_emergency=False,
                    consumes_quota=True,
                    now=now,
                    payload={
                        "match_kind": "symbol_or_alias",
                        "raw_event_id": rid,
                        "source": row.get("source"),
                        "author_handle": author_raw,
                        "author_key": author_key,
                        "source_flag": source_flag,
                        "author_red_flags": author_red_flags,
                        "matched_symbols": matched_symbols,
                        "signal_type": row.get("signal_type"),
                        "sentiment": row.get("sentiment"),
                        "score": _parse_float(row.get("score")),
                        "created_at": created_dt.isoformat(timespec="seconds"),
                        "fetched_at": fetched_dt.isoformat(timespec="seconds"),
                        "excerpt": text[:200],
                    },
                )
            )
            continue

        # Match 2: Theme keywords (NEVER fire on single generic post without >=2 authors in 30m OR hard catalyst verb)
        hit_verbs = [v for v in HARD_CATALYST_VERBS if v in text]
        for theme in watchlist_themes:
            if theme.lower() not in lower_text:
                continue
            bucket = pruned_mentions.setdefault(theme, [])
            # Record post created_at (only count mentions within 30m of now for multi-author resonance).
            if (now - created_dt).total_seconds() <= THEME_MULTI_AUTHOR_WINDOW_SEC:
                bucket.append({"author": author_key, "ts": created_dt.isoformat(timespec="seconds")})
            distinct_authors = {
                ent["author"] for ent in bucket
                if ent.get("author")
                and (ent_ts := _parse_iso_dt(ent.get("ts"), default_tz=dt.timezone.utc)) is not None
                and abs((created_dt - ent_ts).total_seconds()) <= THEME_MULTI_AUTHOR_WINDOW_SEC
            }
            if len(distinct_authors) >= 2 or hit_verbs:
                trigger_mode = "multi_author_30m" if len(distinct_authors) >= 2 else "hard_catalyst_verb"
                theme_key = f"catalyst:theme:{theme}"
                events.append(
                    _build_event(
                        trade_date=trade_date,
                        event_type="catalyst_alert",
                        dedupe_key=theme_key,
                        cooldown_key=theme_key,
                        is_emergency=False,
                        consumes_quota=True,
                        now=now,
                        payload={
                            "match_kind": "theme",
                            "theme": theme,
                            "trigger_mode": trigger_mode,
                            "distinct_authors_30m": len(distinct_authors),
                            "hard_catalyst_verbs": hit_verbs,
                            "raw_event_id": rid,
                            "source": row.get("source"),
                            "author_handle": author_raw,
                            "author_key": author_key,
                            "source_flag": source_flag,
                            "author_red_flags": author_red_flags,
                            "created_at": created_dt.isoformat(timespec="seconds"),
                            "fetched_at": fetched_dt.isoformat(timespec="seconds"),
                            "excerpt": text[:200],
                        },
                    )
                )
                break

    state["theme_mentions"] = pruned_mentions
    return events, 0, 0


# ------------------------------------------------------------------ Event 4: 15m concept mainline surge

def _sector_surge_origin(raw_url: str) -> str:
    cleaned = str(raw_url or "").strip()
    validated = validate_loopback_base_url(cleaned)
    parsed = urllib.parse.urlsplit(validated)
    return f"{parsed.scheme.lower()}://{parsed.netloc}"


def _sector_surge_base_url(sector_heatmap_url: str | None) -> str:
    raw = sector_heatmap_url or os.environ.get("SECTOR_HEATMAP_BASE_URL") or DEFAULT_SECTOR_HEATMAP_URL
    return _sector_surge_origin(raw)


def _fetch_concept_rotation_summary(base_url: str, timeout: float) -> dict[str, Any]:
    """GET /api/rotation/summary?window=15&universe=concept&view=matrix&limit=400 on loopback heatmap."""
    origin = _sector_surge_origin(base_url)
    url = f"{origin}/api/rotation/summary?window=15&universe=concept&view=matrix&limit={SECTOR_SURGE_MATRIX_LIMIT}"
    payload = fetch_loopback_json(url, timeout=min(float(timeout), SECTOR_SURGE_TIMEOUT_SEC))
    if not isinstance(payload, dict):
        raise RuntimeError("concept rotation summary is not an object")
    return payload


def _fetch_industry_rotation_summary(base_url: str, timeout: float) -> dict[str, Any]:
    """GET /api/rotation/summary?window=15&universe=industry&view=matrix&limit=400 on loopback heatmap."""
    origin = _sector_surge_origin(base_url)
    url = f"{origin}/api/rotation/summary?window=15&universe=industry&view=matrix&limit={SECTOR_SURGE_MATRIX_LIMIT}"
    payload = fetch_loopback_json(url, timeout=min(float(timeout), SECTOR_SURGE_TIMEOUT_SEC))
    if not isinstance(payload, dict):
        raise RuntimeError("industry rotation summary is not an object")
    return payload


def _sector_surge_min_amount_yuan(clock: dt.time) -> float:
    if clock < dt.time(10, 15):
        return SECTOR_SURGE_MIN_AMOUNT_EARLY_YUAN
    if clock < dt.time(13, 5):
        return SECTOR_SURGE_MIN_AMOUNT_MID_YUAN
    return SECTOR_SURGE_MIN_AMOUNT_AFTERNOON_YUAN


def _counter_trend_min_amount_yuan(clock: dt.time) -> float:
    if clock < dt.time(10, 30):
        return COUNTER_TREND_MIN_AMOUNT_EARLY_YUAN
    if clock < COUNTER_TREND_AFTERNOON_START:
        return COUNTER_TREND_MIN_AMOUNT_MID_YUAN
    return COUNTER_TREND_MIN_AMOUNT_AFTERNOON_YUAN


def _counter_trend_search_terms(name: str) -> list[str]:
    """Collect non-overbroad base sector terms plus curated synonym catalyst terms (deduped)."""
    base_terms = _concept_search_terms(name)
    raw_name = str(name or "").strip()
    extra_terms: list[str] = []
    if raw_name in COUNTER_TREND_SYNONYM_MAP:
        extra_terms.extend(COUNTER_TREND_SYNONYM_MAP[raw_name])
    for term in base_terms:
        if term in COUNTER_TREND_SYNONYM_MAP:
            extra_terms.extend(COUNTER_TREND_SYNONYM_MAP[term])
    overbroad_folded = {w.casefold() for w in GENERIC_SECTOR_BLOCKLIST} | {
        w.casefold() for w in OVERBROAD_SHARED_TOKENS
    }
    filtered_base = [
        term for term in base_terms if term.casefold() not in overbroad_folded
    ]
    terms: list[str] = []
    seen: set[str] = set()
    for term in [*filtered_base, *extra_terms]:
        cleaned = str(term or "").strip()
        if len(cleaned) < 2:
            continue
        key = cleaned.casefold()
        if key in AMBIGUOUS_CONCEPT_ENGLISH_TERMS or key in seen:
            continue
        seen.add(key)
        terms.append(cleaned)
    return terms


def is_noise_concept_name(name: str) -> bool:
    """Return True if concept name matches shared broad-basket/style/regional noise rules."""
    text = str(name or "").strip()
    if not text:
        return True
    folded = text.casefold()
    for needle in SECTOR_SURGE_NOISE_SUBSTRINGS:
        if needle.isascii() and needle.isalpha():
            if re.search(rf"(?<![A-Za-z]){re.escape(needle)}(?![A-Za-z])", text, re.IGNORECASE):
                return True
        elif needle.casefold() in folded:
            return True
    return False


def _is_sector_surge_noise(name: str) -> bool:
    text = str(name or "").strip()
    if not text or text == "概念":
        return True
    return is_noise_concept_name(text)


def _blank_reason(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def _concept_search_terms(concept: str) -> list[str]:
    """Split parentheses, strip trailing generic suffixes, and drop ambiguous English words."""
    text = str(concept or "").strip()
    if not text:
        return []
    raw_parts = [part.strip() for part in re.split(r"[()（）]+", text) if part.strip()]
    candidates: list[str] = []
    for part in raw_parts:
        stripped = re.sub(r"(?:概念|板块|股票)+$", "", part).strip()
        if stripped:
            candidates.append(stripped)
        elif part:
            candidates.append(part)
    terms: list[str] = []
    seen: set[str] = set()
    for term in candidates:
        if len(term) < 2:
            continue
        key = term.casefold()
        if key in AMBIGUOUS_CONCEPT_ENGLISH_TERMS:
            continue
        if key not in seen:
            seen.add(key)
            terms.append(term)
    return terms


def _concept_term_matches(term: str, cleaned_blob: str) -> bool:
    if not term:
        return False
    prefix = r"(?<![A-Za-z0-9])" if (term[0].isascii() and term[0].isalnum()) else ""
    suffix = r"(?![A-Za-z0-9])" if (term[-1].isascii() and term[-1].isalnum()) else ""
    if prefix or suffix:
        return bool(re.search(rf"{prefix}{re.escape(term)}{suffix}", cleaned_blob, re.IGNORECASE))
    return term.casefold() in cleaned_blob.casefold()


def _is_reply_or_repost(row: dict[str, Any], raw_text: str) -> bool:
    for col in ("is_reply", "is_repost"):
        val = row.get(col)
        if isinstance(val, bool) and val:
            return True
        if isinstance(val, int) and val != 0:
            return True
    raw_json = row.get("raw_json")
    if isinstance(raw_json, str) and raw_json.strip().startswith("{"):
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            if parsed.get("is_reply") or parsed.get("is_repost") or parsed.get("is_retweet"):
                return True
            if parsed.get("inReplyToStatusId") or parsed.get("in_reply_to_status_id"):
                return True
            if parsed.get("retweeted_status") or parsed.get("retweetedStatus"):
                return True
    stripped = raw_text.lstrip()
    if stripped.upper().startswith("RT @") or stripped.startswith("转发微博") or "//@" in stripped:
        return True
    return False


def _load_finagent_24h_posts(
    finagent_db: Path,
    now: dt.datetime,
    timeout: float,
) -> list[tuple[str, str, str]] | None:
    """Read last-24h non-reply/non-repost posts with SQL UTC pushdown (?mode=ro, no immutable=1)."""
    try:
        conn = _open_readonly_sqlite(finagent_db, timeout=min(SQLITE_BUSY_TIMEOUT_SEC, max(0.1, timeout)))
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return None
    start = now - dt.timedelta(seconds=SECTOR_SURGE_CATALYST_LOOKBACK_SEC)
    end = now + dt.timedelta(seconds=SECTOR_SURGE_FUTURE_SKEW_SEC)
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "raw_events" not in tables:
            return None
        columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(raw_events)").fetchall()}
        ev_id = "r.id" if "id" in columns else "NULL"
        source_col = "r.source" if "source" in columns else "NULL"
        post_id_col = "r.source_post_id" if "source_post_id" in columns else "NULL"
        author_user = "r.author_username" if "author_username" in columns else "NULL"
        author_name = "r.author_name" if "author_name" in columns else "NULL"
        created = "r.created_at" if "created_at" in columns else "NULL"
        fetched = "r.fetched_at" if "fetched_at" in columns else "NULL"
        raw_json = "r.raw_json" if "raw_json" in columns else "NULL"
        join = ""
        canonical = "NULL"
        text_hash_col = "NULL"
        is_reply_col = "0"
        is_repost_col = "0"
        where_clauses: list[str] = []
        params: list[str] = []
        if "normalized_posts" in tables:
            norm_cols = {str(row[1]) for row in conn.execute("PRAGMA table_info(normalized_posts)").fetchall()}
            join = "LEFT JOIN normalized_posts np ON np.raw_event_id = r.id"
            if "canonical_text" in norm_cols:
                canonical = "np.canonical_text"
            if "normalized_text_hash" in norm_cols:
                text_hash_col = "np.normalized_text_hash"
            if "is_reply" in norm_cols:
                is_reply_col = "COALESCE(np.is_reply, 0)"
                where_clauses.append("COALESCE(np.is_reply, 0) = 0")
            if "is_repost" in norm_cols:
                is_repost_col = "COALESCE(np.is_repost, 0)"
                where_clauses.append("COALESCE(np.is_repost, 0) = 0")
        if "created_at" in columns or "fetched_at" in columns:
            lower = start.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            upper = end.astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            # Same UTC naive pushdown as runtime_counter_trend_radar.py; offset ISO (incl. space-separated +/-/Z) & RFC2822 pass through.
            passthrough = (
                "instr({col}, ',') > 0 OR instr({col}, 'T') > 0 OR {col} GLOB '[A-Za-z]*' "
                "OR instr({col}, '+') > 0 OR instr({col}, 'Z') > 0 OR instr({col}, 'z') > 0 "
                "OR substr({col}, 20) LIKE '%-%'"
            )
            time_parts: list[str] = []
            if "created_at" in columns:
                time_parts.append(f"(({passthrough.format(col='r.created_at')}) OR (r.created_at >= ? AND r.created_at <= ?))")
                params.extend((lower, upper))
            if "fetched_at" in columns:
                time_parts.append(f"(({passthrough.format(col='r.fetched_at')}) OR (r.fetched_at >= ? AND r.fetched_at <= ?))")
                params.extend((lower, upper))
            where_clauses.append("(" + " OR ".join(time_parts) + ")")
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        order_col = "ORDER BY r.id DESC" if "id" in columns else ""
        sql = (
            f"SELECT {ev_id} AS id, {source_col} AS source, {post_id_col} AS source_post_id, "
            f"{author_user} AS author_username, {author_name} AS author_name, "
            f"{created} AS created_at, {fetched} AS fetched_at, "
            f"{raw_json} AS raw_json, {canonical} AS canonical_text, "
            f"{text_hash_col} AS normalized_text_hash, {is_reply_col} AS is_reply, {is_repost_col} AS is_repost "
            f"FROM raw_events r {join} {where_sql} {order_col} LIMIT {int(COUNTER_TREND_MAX_FINAGENT_ROWS)}"
        )
        rows = conn.execute(sql, tuple(params)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()

    posts: list[tuple[str, str, str]] = []
    for row in rows:
        event_dt = _parse_iso_dt(row["created_at"], default_tz=dt.timezone.utc)
        if event_dt is None:
            event_dt = _parse_iso_dt(row["fetched_at"], default_tz=dt.timezone.utc)
        if event_dt is None or event_dt < start or event_dt > end:
            continue
        row_dict = dict(row)
        raw_text = _extract_event_text(row_dict)
        if _is_reply_or_repost(row_dict, raw_text):
            continue
        cleaned_blob = re.sub(r"https?://\S+", " ", raw_text)
        author = _normalize_handle(str(row["author_username"] or row["author_name"] or ""))
        if not author:
            src = str(row["source"] or "unknown").strip() or "unknown"
            pid = str(row["source_post_id"] or row["id"] or "").strip()
            if pid:
                author = f"anon:{src}:{pid}"
        norm_hash = str(row["normalized_text_hash"] or "").strip()
        if not norm_hash:
            norm_hash = hashlib.sha256(cleaned_blob.strip().casefold().encode("utf-8")).hexdigest()
        posts.append((cleaned_blob, author, norm_hash))
    return posts


def _match_finagent_24h_posts(
    posts: list[tuple[str, str, str]] | None,
    terms: list[str],
    *,
    hard_verbs: tuple[str, ...] | None = None,
) -> tuple[int | None, list[str], list[str]]:
    """Return (independent_author_count, top_matched_keywords, matched_hard_verbs)."""
    if posts is None or not terms:
        return None, [], []
    seen_authors: set[str] = set()
    seen_hashes: set[str] = set()
    kw_hits: dict[str, int] = {}
    hit_verbs: list[str] = []
    seen_verbs: set[str] = set()
    term_order = {term: idx for idx, term in enumerate(terms)}
    for entry in posts:
        cleaned_blob, author, text_hash = entry
        matched_in_post = [term for term in terms if _concept_term_matches(term, cleaned_blob)]
        if not matched_in_post:
            continue
        for term in matched_in_post:
            kw_hits[term] = kw_hits.get(term, 0) + 1
        if hard_verbs:
            for verb in hard_verbs:
                if verb in cleaned_blob and verb not in seen_verbs:
                    seen_verbs.add(verb)
                    hit_verbs.append(verb)
        if author and author not in seen_authors and text_hash not in seen_hashes:
            seen_authors.add(author)
            seen_hashes.add(text_hash)
    ordered_kws = sorted(kw_hits.keys(), key=lambda t: (-kw_hits[t], term_order[t]))[:8]
    return len(seen_authors), ordered_kws, hit_verbs


def _finagent_concept_author_count(
    finagent_db: Path,
    concept: str,
    now: dt.datetime,
    timeout: float,
) -> int | None:
    """Distinct independent authors mentioning ``concept`` in the last 24h (?mode=ro)."""
    terms = _concept_search_terms(concept)
    if not terms:
        return None
    posts = _load_finagent_24h_posts(finagent_db, now, timeout)
    count, _kws, _verbs = _match_finagent_24h_posts(posts, terms)
    return count


def _classify_rotation_snapshot(
    payload: dict[str, Any],
    *,
    trade_date: str,
    now: dt.datetime,
    expected_universe: str = "ths_concept",
) -> tuple[str, dt.datetime | None]:
    """Return ('ok'|'wait'|'degraded', snapshot_dt)."""
    if "http_status" in payload and payload.get("http_status") is not None:
        http_status = payload.get("http_status")
        if isinstance(http_status, bool) or not isinstance(http_status, int) or http_status >= 400:
            return "degraded", None
    if not _blank_reason(payload.get("error_category")):
        return "degraded", None
    if not _blank_reason(payload.get("collection_error")):
        return "degraded", None
    freshness = str(payload.get("freshness") or "").strip().lower()
    if freshness in ("stale", "expired"):
        return "degraded", None
    if payload.get("stale") is not False:
        return "degraded", None
    if str(payload.get("collection_state") or "").strip() != "ready":
        return "degraded", None
    if str(payload.get("universe") or "").strip() != expected_universe:
        return "degraded", None
    window = payload.get("window")
    if not isinstance(window, dict):
        return "degraded", None
    minutes = window.get("minutes")
    provisional = window.get("provisional")
    if isinstance(minutes, bool) or minutes != 15 or not isinstance(provisional, bool):
        return "degraded", None
    snapshot_dt = _parse_iso_dt(payload.get("snapshot_time"))
    if snapshot_dt is None or snapshot_dt.astimezone(SHANGHAI).date().isoformat() != trade_date:
        return "degraded", None
    age = (now.astimezone(SHANGHAI) - snapshot_dt.astimezone(SHANGHAI)).total_seconds()
    if age < -SECTOR_SURGE_FUTURE_SKEW_SEC or age > HEATMAP_MAX_STALE_AGE_SEC:
        return "degraded", None
    win_status = str(window.get("status") or "").strip().lower()
    if provisional is False and win_status == "confirmed":
        return "ok", snapshot_dt
    if win_status in SECTOR_SURGE_WAIT_WINDOW_STATUSES or (
        provisional is True and win_status in ("", "confirmed")
    ):
        return "wait", snapshot_dt
    return "degraded", None


def _extract_rotation_benchmark_change(payload: dict[str, Any]) -> float | None:
    bm = payload.get("benchmark")
    if not isinstance(bm, dict):
        return None
    if not _blank_reason(bm.get("missing_reason")):
        return None
    bm_status = str(bm.get("status") or "").strip().lower()
    if bm_status and bm_status not in ("available", "ok", "ready"):
        return None
    return _parse_float(bm.get("change_pct"))


def _extract_rotation_market_decliner(payload: dict[str, Any]) -> float | None:
    mb = payload.get("market_breadth")
    if not isinstance(mb, dict):
        return None
    if _is_truthy_stale(mb.get("stale")):
        return None
    if not _blank_reason(mb.get("missing_reason")):
        return None
    mb_status = str(mb.get("status") or "").strip().lower()
    if mb_status and mb_status not in ("supported", "ok", "ready"):
        return None
    if "coverage_pct" in mb and mb.get("coverage_pct") is not None:
        cov = _parse_float(mb.get("coverage_pct"))
        if cov is None or cov < HEATMAP_MIN_COVERAGE_PCT:
            return None
    decliner = _parse_float(mb.get("decliner_share_pct"))
    if decliner is None or decliner < 0.0 or decliner > 100.0:
        return None
    return decliner


def _parse_valid_quote_count(breadth: dict[str, Any]) -> int | None:
    raw = breadth.get("valid_quote_count")
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float) and math.isfinite(raw) and raw >= 0.0 and raw.is_integer():
        return int(raw)
    return None


def _extract_row_breadth_check(row: dict[str, Any]) -> tuple[bool, bool, float | None]:
    """Require valid non-stale breadth (decliner<=35%, valid_quote_count>=5) for both universes.

    Returns (passes_breadth_gate, breadth_unavailable, decliner_share_pct).
    """
    br = row.get("breadth")
    if not isinstance(br, dict) or _is_truthy_stale(br.get("stale")) or not _blank_reason(br.get("missing_reason")):
        return False, True, None
    br_status = str(br.get("status") or "").strip().lower()
    if br_status and br_status not in ("supported", "ok", "ready"):
        return False, True, None
    dec = _parse_float(br.get("decliner_share_pct"))
    if dec is None or dec < 0.0 or dec > 100.0:
        return False, True, None
    vq = _parse_valid_quote_count(br)
    if vq is None:
        return False, True, dec
    if vq < COUNTER_TREND_MIN_VALID_QUOTE_COUNT:
        return False, False, dec
    return dec <= COUNTER_TREND_MAX_DECLINER_SHARE_PCT, False, dec


def _extract_all_rotation_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list) and rows:
        raw_rows = rows
    else:
        summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
        strengthening = summary.get("strengthening")
        weakening = summary.get("weakening")
        raw_rows = [
            *(strengthening if isinstance(strengthening, list) else []),
            *(weakening if isinstance(weakening, list) else []),
        ]
    deduped: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        raw_code = row.get("code")
        if not isinstance(raw_code, str):
            continue
        code = raw_code.strip().upper()
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        deduped.append(row)
    return deduped


def _collect_active_cooldown_keys(events_list: list[tuple[Path, dict[str, Any]]]) -> set[str]:
    keys: set[str] = set()
    for _, ev_item in events_list:
        ck = str(ev_item.get("cooldown_key") or "")
        if ck:
            keys.add(ck)
        for ek in ev_item.get("extra_cooldown_keys") or []:
            if isinstance(ek, str) and ek:
                keys.add(ek)
    return keys


def _snapshot_active_surge_state_unlocked(state_dir: Path, now: dt.datetime) -> tuple[set[str], bool, str | None]:
    """Read-only scan of live pending/in_flight queue files for surge cooldowns & in-flight market light."""
    ev_dir = _events_dir(state_dir)
    active_cooldown_keys: set[str] = set()
    has_in_flight_surge = False
    in_flight_light: str | None = None
    in_flight_light_ts: dt.datetime | None = None
    if not ev_dir.is_dir():
        return active_cooldown_keys, has_in_flight_surge, None
    for entry in ev_dir.glob("*.json"):
        ev = _read_json_safe(entry)
        if not isinstance(ev, dict):
            continue
        status = ev.get("status")
        if status not in ("pending", "in_flight"):
            continue
        created_dt = _parse_iso_dt(ev.get("created_at"))
        ttl_sec = int(ev.get("ttl_sec") or EVENT_TTL_SEC)
        if created_dt is not None and (now - created_dt).total_seconds() >= ttl_sec:
            continue
        if status == "in_flight":
            lease_exp = _parse_iso_dt(ev.get("lease_expires_at"))
            retries = int(ev.get("retry_count") or 0)
            if lease_exp is not None and now >= lease_exp and retries >= MAX_EVENT_RETRIES:
                continue
        ck = str(ev.get("cooldown_key") or "")
        if ck:
            active_cooldown_keys.add(ck)
        for ek in ev.get("extra_cooldown_keys") or []:
            if isinstance(ek, str) and ek:
                active_cooldown_keys.add(ek)
        if _is_sector_surge_quota_event(ev):
            has_in_flight_surge = True
        if ev.get("event_type") == "market_light_shift":
            pl = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
            to_light = str(pl.get("to_light") or "").strip().lower()
            if to_light in ("red", "yellow_intraday_repair", "yellow"):
                if in_flight_light_ts is None or (created_dt is not None and created_dt >= in_flight_light_ts):
                    in_flight_light = to_light
                    in_flight_light_ts = created_dt
    return active_cooldown_keys, has_in_flight_surge, in_flight_light


def _evaluate_sector_surge_events(
    *,
    trade_date: str,
    now: dt.datetime,
    deadline: float,
    in_avoidance: bool,
    sector_heatmap_url: str | None,
    concept_rotation_fetcher: Callable[[str, float], dict[str, Any]] | None,
    finagent_db: Path | None,
    cooldowns: dict[str, Any] | None = None,
    active_cooldown_keys: set[str] | None = None,
    has_in_flight_sector_surge: bool = False,
    industry_rotation_fetcher: Callable[[str, float], dict[str, Any]] | None = None,
    board_leaders_fetcher: Callable[[str, str | None, float], list[dict[str, Any]]] | None = None,
    market_light: str = "yellow",
    intraday_market_decliner_pct: float | None = None,
    daily_quota_used: int = 0,
    sector_surge_quota_used: int = 0,
    sector_surge_4a_used: int = 0,
    sector_surge_4b_used: int = 0,
) -> tuple[list[dict[str, Any]], int, int]:
    """Evaluate Event 4A (15m concept surge) and Event 4B (counter-trend alpha).

    Both channels share event_type='sector_mainline_surge', total daily cap 2
    (each sub-channel guaranteed 1 slot), global 45m cooldown, per-sector 180m
    cooldown, and same-chain 881/884 180m cooldown. Emits at most 1 event/cycle.
    """
    clock = now.astimezone(SHANGHAI).timetz().replace(tzinfo=None)
    if clock < SECTOR_SURGE_START_TIME or in_avoidance:
        return [], 0, 0
    cd_map = cooldowns or {}
    in_flight_keys = active_cooldown_keys or set()
    if (
        has_in_flight_sector_surge
        or _is_cooldown_active(cd_map, SECTOR_SURGE_GLOBAL_COOLDOWN_KEY, now)
        or sector_surge_quota_used >= SECTOR_SURGE_DAILY_CAP
        or daily_quota_used >= DAILY_QUOTA_LIMIT
    ):
        return [], 0, 0

    in_4b_window = (
        clock >= COUNTER_TREND_START_TIME
        and not (COUNTER_TREND_LUNCH_START <= clock < COUNTER_TREND_AFTERNOON_START)
        and not in_avoidance
    )
    can_run_4a = sector_surge_4a_used < SECTOR_SURGE_CHANNEL_DAILY_CAP
    can_run_4b = in_4b_window and (sector_surge_4b_used < SECTOR_SURGE_CHANNEL_DAILY_CAP)
    if not can_run_4a and not can_run_4b:
        return [], 0, 0

    remaining = deadline - time.monotonic()
    if remaining < MIN_STEP_BUDGET_SEC:
        return [], 0, 1

    try:
        base_url = _sector_surge_base_url(sector_heatmap_url)
    except Exception:
        return [], 0, 1

    # Fetch concept snapshot once (shared by 4A and 4B).
    concept_payload: dict[str, Any] | None = None
    concept_state = "wait"
    concept_snap_dt: dt.datetime | None = None
    concept_degraded = False
    try:
        c_fetcher = concept_rotation_fetcher or _fetch_concept_rotation_summary
        raw_concept = c_fetcher(base_url, min(deadline - time.monotonic(), SECTOR_SURGE_TIMEOUT_SEC))
        if isinstance(raw_concept, dict):
            concept_payload = raw_concept
            concept_state, concept_snap_dt = _classify_rotation_snapshot(
                concept_payload, trade_date=trade_date, now=now, expected_universe="ths_concept",
            )
            concept_degraded = (concept_state == "degraded")
        else:
            concept_degraded = True
    except Exception:
        concept_degraded = True

    # Fetch industry snapshot once only when 4B can actually fire.
    industry_payload: dict[str, Any] | None = None
    industry_state = "wait"
    industry_snap_dt: dt.datetime | None = None
    industry_degraded = False
    if can_run_4b:
        rem_ind = deadline - time.monotonic()
        if rem_ind < MIN_STEP_BUDGET_SEC:
            industry_degraded = True
        else:
            try:
                i_fetcher = industry_rotation_fetcher or _fetch_industry_rotation_summary
                raw_industry = i_fetcher(base_url, min(rem_ind, SECTOR_SURGE_TIMEOUT_SEC))
                if isinstance(raw_industry, dict):
                    industry_payload = raw_industry
                    industry_state, industry_snap_dt = _classify_rotation_snapshot(
                        industry_payload, trade_date=trade_date, now=now, expected_universe="ths_industry",
                    )
                    industry_degraded = (industry_state == "degraded")
                else:
                    industry_degraded = True
            except Exception:
                industry_degraded = True

    degraded_flag = 1 if (concept_degraded or industry_degraded) else 0

    def _is_sector_or_chain_cooled(name: str, code: str) -> tuple[bool, list[str]]:
        ck = f"sector_surge:{code}"
        chain_ck = sector_chain_cooldown_key(name, code)
        extra = [chain_ck] if chain_ck else []
        for key in (ck, *extra):
            if key in in_flight_keys or _is_cooldown_active(cd_map, key, now):
                return True, extra
        return False, extra

    # Channel 4A: 15m concept surge candidates.
    candidates_4a: list[dict[str, Any]] = []
    con_bench: float | None = None
    if can_run_4a and concept_state == "ok" and concept_payload is not None and concept_snap_dt is not None:
        con_bench = _extract_rotation_benchmark_change(concept_payload)
        rows = concept_payload.get("rows")
        if isinstance(rows, list) and rows:
            raw_4a = [
                r for r in rows if isinstance(r, dict) and str(r.get("status") or "").strip() == "strengthening"
            ]
        else:
            summary = concept_payload.get("summary") if isinstance(concept_payload.get("summary"), dict) else {}
            strengthening = summary.get("strengthening")
            raw_4a = strengthening if isinstance(strengthening, list) else []
        min_amt_4a = _sector_surge_min_amount_yuan(clock)
        min_amt_4a_yi = round(min_amt_4a / 1e8, 2)
        c_window = concept_payload.get("window") if isinstance(concept_payload.get("window"), dict) else {}
        c_snap_id = str(concept_payload.get("snapshot_id") or "").strip() or concept_snap_dt.isoformat(timespec="seconds")
        qualified_4a: list[tuple[tuple[float, float, float, str], dict[str, Any]]] = []
        for row in raw_4a:
            if not isinstance(row, dict):
                continue
            raw_code = row.get("code")
            raw_name = row.get("name")
            if not isinstance(raw_code, str) or not isinstance(raw_name, str):
                continue
            code = raw_code.strip().upper()
            name = raw_name.strip()
            if not code or not name or str(row.get("status") or "").strip() != "strengthening":
                continue
            if _is_sector_surge_noise(name):
                continue
            if not _blank_reason(row.get("missing_reason")) or not _blank_reason(row.get("relative_strength_missing_reason")):
                continue
            amount = _parse_float(row.get("amount"))
            abs_ret = _parse_float(row.get("absolute_return_pct"))
            rel = _parse_float(row.get("relative_strength_pct"))
            daily = _parse_float(row.get("daily_change_pct"))
            if amount is None or amount < min_amt_4a:
                continue
            if abs_ret is None or abs_ret < SECTOR_SURGE_MIN_ABS_RET_PCT:
                continue
            if rel is None or rel < SECTOR_SURGE_MIN_REL_STRENGTH_PCT:
                continue
            if daily is None or daily < SECTOR_SURGE_MIN_DAILY_CHANGE_PCT:
                continue
            cooled, extra_cks = _is_sector_or_chain_cooled(name, code)
            if cooled:
                continue
            elapsed = _parse_float(row.get("elapsed_minutes"))
            if elapsed is None:
                elapsed = _parse_float(c_window.get("elapsed_minutes"))
            alpha_4a = round(daily - con_bench, 6) if con_bench is not None else None
            passes_b4a, b_unavail_4a, row_dec_4a = _extract_row_breadth_check(row)
            cand = {
                "trigger_channel": "15m_concept_surge",
                "universe": "concept",
                "code": code,
                "name": name,
                "snapshot_dt": concept_snap_dt,
                "snapshot_id": str(concept_payload.get("snapshot_id") or "") or None,
                "dedupe_snap_id": c_snap_id,
                "elapsed_minutes": elapsed,
                "benchmark_change_pct": con_bench,
                "alpha_pct": alpha_4a,
                "absolute_return_pct": abs_ret,
                "relative_strength_pct": rel,
                "daily_change_pct": daily,
                "amount_yuan": amount,
                "min_amount_threshold_yi": min_amt_4a_yi,
                "breadth": row.get("breadth"),
                "breadth_unavailable": b_unavail_4a,
                "breadth_passed": passes_b4a,
                "row_decliner_pct": row_dec_4a,
                "catalyst_gate": "not_required",
                "catalyst_count": None,
                "matched_keywords": [],
                "matched_hard_verbs": [],
                "extra_cooldown_keys": extra_cks,
            }
            qualified_4a.append(((-rel, -abs_ret, -amount, code), cand))
        qualified_4a.sort(key=lambda item: item[0])
        candidates_4a = [item[1] for item in qualified_4a[:SECTOR_SURGE_TOP_N]]

    # Market decliner & red-light guard (covers first-round plunge >= 70% before 2-round shift).
    ind_decliner = (
        _extract_rotation_market_decliner(industry_payload)
        if (industry_state == "ok" and industry_payload is not None)
        else None
    )
    con_decliner = (
        _extract_rotation_market_decliner(concept_payload)
        if (concept_state == "ok" and concept_payload is not None)
        else None
    )
    market_decliner = ind_decliner if ind_decliner is not None else (
        con_decliner if con_decliner is not None else _parse_float(intraday_market_decliner_pct)
    )
    if market_decliner is not None and (market_decliner < 0.0 or market_decliner > 100.0):
        market_decliner = None

    norm_light = str(market_light or "yellow").strip().lower() or "yellow"
    red_light_guard = (norm_light == "red") or (
        market_decliner is not None and market_decliner >= RED_DECLINER_SHARE_PCT
    )
    guard_note = RED_LIGHT_GUARD_NOTE if red_light_guard else None

    # Channel 4B: counter-trend alpha candidates (weak market + mandatory verified breadth).
    pre_4b: list[dict[str, Any]] = []
    if can_run_4b:
        min_amt_4b = _counter_trend_min_amount_yuan(clock)
        min_amt_4b_yi = round(min_amt_4b / 1e8, 2)
        sources_4b: list[tuple[str, dict[str, Any], dt.datetime]] = []
        if industry_state == "ok" and industry_payload is not None and industry_snap_dt is not None:
            sources_4b.append(("industry", industry_payload, industry_snap_dt))
        if concept_state == "ok" and concept_payload is not None and concept_snap_dt is not None:
            sources_4b.append(("concept", concept_payload, concept_snap_dt))
        for universe, src_payload, snap_dt in sources_4b:
            snap_bench = _extract_rotation_benchmark_change(src_payload)
            if snap_bench is None:
                continue
            is_weak = (
                snap_bench <= COUNTER_TREND_WEAK_BENCHMARK_PCT
                or (market_decliner is not None and market_decliner >= COUNTER_TREND_WEAK_MARKET_DECLINER_PCT)
            )
            if not is_weak:
                continue
            src_window = src_payload.get("window") if isinstance(src_payload.get("window"), dict) else {}
            src_snap_id = str(src_payload.get("snapshot_id") or "").strip() or snap_dt.isoformat(timespec="seconds")
            for row in _extract_all_rotation_rows(src_payload):
                raw_code = row.get("code")
                raw_name = row.get("name")
                if not isinstance(raw_code, str) or not isinstance(raw_name, str):
                    continue
                code = raw_code.strip().upper()
                name = raw_name.strip()
                if not code or not name:
                    continue
                if not _blank_reason(row.get("missing_reason")):
                    continue
                cooled, extra_cks = _is_sector_or_chain_cooled(name, code)
                if cooled:
                    continue
                if _is_sector_surge_noise(name) or is_counter_trend_defensive_name(name):
                    continue
                amount = _parse_float(row.get("amount"))
                daily = _parse_float(row.get("daily_change_pct"))
                if amount is None or amount < min_amt_4b:
                    continue
                if daily is None or daily < COUNTER_TREND_MIN_DAILY_CHANGE_PCT:
                    continue
                alpha = round(daily - snap_bench, 6)
                if alpha < COUNTER_TREND_MIN_ALPHA_PCT:
                    continue
                # P0-2: Mandatory valid non-stale breadth (decliner<=35%, valid_quote_count>=5) for BOTH universes.
                passes_breadth, breadth_unavailable, row_dec = _extract_row_breadth_check(row)
                if not passes_breadth:
                    continue
                elapsed = _parse_float(row.get("elapsed_minutes"))
                if elapsed is None:
                    elapsed = _parse_float(src_window.get("elapsed_minutes"))
                pre_4b.append({
                    "trigger_channel": "counter_trend_alpha",
                    "universe": universe,
                    "code": code,
                    "name": name,
                    "snapshot_dt": snap_dt,
                    "snapshot_id": str(src_payload.get("snapshot_id") or "") or None,
                    "dedupe_snap_id": src_snap_id,
                    "elapsed_minutes": elapsed,
                    "benchmark_change_pct": snap_bench,
                    "alpha_pct": alpha,
                    "absolute_return_pct": _parse_float(row.get("absolute_return_pct")),
                    "relative_strength_pct": _parse_float(row.get("relative_strength_pct")),
                    "daily_change_pct": daily,
                    "amount_yuan": amount,
                    "min_amount_threshold_yi": min_amt_4b_yi,
                    "breadth": row.get("breadth"),
                    "breadth_unavailable": breadth_unavailable,
                    "breadth_passed": True,
                    "row_decliner_pct": row_dec,
                    "catalyst_gate": "pending",
                    "catalyst_count": None,
                    "matched_keywords": [],
                    "matched_hard_verbs": [],
                    "extra_cooldown_keys": extra_cks,
                })

    if not candidates_4a and not pre_4b:
        return [], 0, degraded_flag

    # Load last-24h FinAgent posts at most once per precheck cycle.
    posts_24h: list[tuple[str, str, str]] | None = None
    if finagent_db is not None and finagent_db.is_file() and (deadline - time.monotonic()) >= MIN_STEP_BUDGET_SEC:
        posts_24h = _load_finagent_24h_posts(finagent_db, now, deadline - time.monotonic())

    # Apply strict 24h catalyst gate to 4B candidates:
    # >= 2 independent authors OR (>= 1 author AND non-negative HARD_CATALYST_VERBS hit).
    candidates_4b: list[dict[str, Any]] = []
    for cand in pre_4b:
        terms = _counter_trend_search_terms(cand["name"])
        cat_count, matched_kws, matched_verbs = _match_finagent_24h_posts(
            posts_24h, terms, hard_verbs=COUNTER_TREND_HARD_CATALYST_VERBS,
        )
        cand["catalyst_count"] = cat_count
        cand["matched_keywords"] = matched_kws
        cand["matched_hard_verbs"] = matched_verbs
        catalyst_ok = (cat_count is not None and cat_count >= 2) or (
            cat_count is not None and cat_count >= 1 and bool(matched_verbs)
        )
        if catalyst_ok:
            cand["catalyst_gate"] = "finagent_24h_matched"
            candidates_4b.append(cand)
        elif (
            cand["universe"] == "industry"
            and cand["breadth_passed"]
            and cand["row_decliner_pct"] is not None
            and cand["row_decliner_pct"] <= COUNTER_TREND_EXTREME_FALLBACK_MAX_DECLINER_PCT
            and cand["alpha_pct"] >= COUNTER_TREND_EXTREME_FALLBACK_MIN_ALPHA_PCT
            and cand["daily_change_pct"] >= COUNTER_TREND_EXTREME_FALLBACK_MIN_DAILY_PCT
        ):
            cand["catalyst_gate"] = "extreme_alpha_fallback_requires_live_x"
            candidates_4b.append(cand)

    # Enrich 4A candidate(s) using original _concept_search_terms (preserves 4A strict term semantics).
    for cand in candidates_4a:
        terms = _concept_search_terms(cand["name"])
        cat_count, matched_kws, _verbs = _match_finagent_24h_posts(posts_24h, terms)
        cand["catalyst_count"] = cat_count
        cand["matched_keywords"] = matched_kws

    if not candidates_4a and not candidates_4b:
        return [], 0, degraded_flag

    def _merged_rank_key(cand: dict[str, Any]) -> tuple[Any, ...]:
        has_cat = (cand["catalyst_count"] or 0) > 0
        is_ind = cand["universe"] == "industry"
        b_unavail = bool(cand["breadth_unavailable"])
        b_passed = bool(cand["breadth_passed"])
        ch = cand["trigger_channel"]
        if ch == "counter_trend_alpha":
            if is_ind and not b_unavail and b_passed and has_cat and cand["catalyst_gate"] == "finagent_24h_matched":
                tier = 0
            elif not is_ind and not b_unavail and b_passed and has_cat and cand["catalyst_gate"] == "finagent_24h_matched":
                tier = 1
            else:
                tier = 2
        else:
            # P0-2: Only true-breadth 4A concepts with catalyst earn tier 1; poor-breadth 4A stays tier 5.
            if not b_unavail and b_passed and has_cat:
                tier = 1
            elif b_unavail and has_cat:
                tier = 3
            elif not b_unavail and b_passed:
                tier = 4
            else:
                tier = 5
        eff_alpha = cand["alpha_pct"] if (ch == "counter_trend_alpha" and cand["alpha_pct"] is not None) else (
            cand["relative_strength_pct"] if cand["relative_strength_pct"] is not None else (cand["alpha_pct"] or 0.0)
        )
        ch_rank = 0 if ch == "counter_trend_alpha" else 1
        return (
            tier,
            -eff_alpha,
            -cand["amount_yuan"],
            -cand["daily_change_pct"],
            ch_rank,
            cand["code"],
        )

    merged_best_by_code: dict[str, tuple[tuple[Any, ...], dict[str, Any]]] = {}
    for cand in [*candidates_4b, *candidates_4a]:
        rk = _merged_rank_key(cand)
        prev = merged_best_by_code.get(cand["code"])
        if prev is None or rk < prev[0]:
            merged_best_by_code[cand["code"]] = (rk, cand)

    chosen = min(merged_best_by_code.values(), key=lambda pair: pair[0])[1]
    top_leaders: list[dict[str, Any]] = []
    rem_leaders = deadline - time.monotonic()
    if rem_leaders > 0.05:
        leader_timeout = min(rem_leaders, BOARD_LEADERS_MAX_TIMEOUT_SEC)
        try:
            if board_leaders_fetcher is not None:
                raw_leaders = board_leaders_fetcher(chosen["code"], chosen["universe"], leader_timeout)
            else:
                raw_leaders = fetch_board_top_leaders(
                    chosen["code"],
                    universe=chosen["universe"],
                    base_url=base_url,
                    timeout=leader_timeout,
                )
            if isinstance(raw_leaders, list):
                top_leaders = [row for row in raw_leaders if isinstance(row, dict)][:3]
        except Exception:
            top_leaders = []

    dedupe_prefix = "sector_surge" if chosen["trigger_channel"] == "15m_concept_surge" else "counter_trend"
    snap_dt = chosen["snapshot_dt"]
    ev = _build_event(
        trade_date=trade_date,
        event_type="sector_mainline_surge",
        dedupe_key=f"{dedupe_prefix}:{trade_date}:{chosen['code']}:{chosen['dedupe_snap_id']}",
        cooldown_key=f"sector_surge:{chosen['code']}",
        extra_cooldown_keys=chosen["extra_cooldown_keys"],
        cooldown_sec=SECTOR_SURGE_COOLDOWN_SEC,
        is_emergency=False,
        consumes_quota=True,
        now=now,
        payload={
            "trigger_channel": chosen["trigger_channel"],
            "universe": chosen["universe"],
            "code": chosen["code"],
            "name": chosen["name"],
            "snapshot_time": snap_dt.isoformat(timespec="seconds"),
            "snapshot_id": chosen["snapshot_id"],
            "window_minutes": 15,
            "elapsed_minutes": chosen["elapsed_minutes"],
            "benchmark_change_pct": round(chosen["benchmark_change_pct"], 4) if chosen["benchmark_change_pct"] is not None else None,
            "alpha_pct": round(chosen["alpha_pct"], 4) if chosen["alpha_pct"] is not None else None,
            "market_decliner_share_pct": round(market_decliner, 4) if market_decliner is not None else None,
            "absolute_return_pct": chosen["absolute_return_pct"],
            "relative_strength_pct": chosen["relative_strength_pct"],
            "daily_change_pct": chosen["daily_change_pct"],
            "amount_yuan": chosen["amount_yuan"],
            "amount_yi": round(chosen["amount_yuan"] / 1e8, 2),
            "min_amount_threshold_yi": chosen["min_amount_threshold_yi"],
            "breadth": chosen["breadth"],
            "breadth_unavailable": chosen["breadth_unavailable"],
            "breadth_passed": chosen["breadth_passed"],
            "catalyst_gate": chosen["catalyst_gate"],
            "finagent_catalyst_count": chosen["catalyst_count"],
            "matched_keywords": chosen["matched_keywords"],
            "matched_hard_verbs": chosen["matched_hard_verbs"],
            "top_leaders": top_leaders,
            "market_light": norm_light,
            "red_light_guard": red_light_guard,
            "guard_note": guard_note,
        },
    )
    return [ev], 0, degraded_flag


# ------------------------------------------------------------------ 2.2 precheck / claim / ack

def run_precheck(
    *,
    now: dt.datetime | None = None,
    trade_date: str | None = None,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    db_path: str | Path | None = None,
    overrides_path: str | Path | None = None,
    finagent_db: str | Path | None = DEFAULT_FINAGENT_DB,
    watchlist_path: str | Path | None = None,
    source_ledger_path: str | Path | None = None,
    sector_heatmap_url: str | None = None,
    skip_positions: bool = False,
    skip_market_light: bool = False,
    skip_finagent: bool = False,
    skip_sector_surge: bool = False,
    holdings_loader: Callable[[], dict[str, Any]] | None = None,
    quote_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
    heatmap_fetcher: Callable[[str, float], dict[str, Any]] | None = None,
    hithink_breadth_fetcher: Callable[[float], dict[str, Any]] | None = None,
    concept_rotation_fetcher: Callable[[str, float], dict[str, Any]] | None = None,
    industry_rotation_fetcher: Callable[[str, float], dict[str, Any]] | None = None,
    board_leaders_fetcher: Callable[[str, str | None, float], list[dict[str, Any]]] | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run one zero-LLM sentinel precheck cycle.

    Returns (exit_code, summary_dict):
      0 -> consumable event(s) in queue
      1 -> no consumable event (or non-trading / outside session)
    """
    started = time.monotonic()
    deadline = started + TOTAL_PRECHECK_BUDGET_SEC
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    day_iso = normalize_date_str(trade_date)[0] if trade_date else current.date().isoformat()
    sdir = resolve_sentinel_dir(state_dir, runtime_dir=runtime_dir)
    aux_rdir = _resolve_aux_runtime_dir(runtime_dir, sdir)

    # Gate 1: Zero-network calendar check (allow_refresh=False strictly!)
    cal_code, cal_info = check_trading_day(
        day_iso,
        runtime_dir=aux_rdir,
        allow_refresh=False,
        now=current,
    )
    if cal_code != 0 or not is_in_intraday_window(current):
        reason = (
            "calendar_unavailable"
            if cal_code == 2
            else ("non_trading_day" if cal_code == 1 else "outside_intraday_window")
        )
        with _sentinel_lock(sdir):
            stats = _update_stats_unlocked(
                sdir,
                day_iso,
                current,
                runs=1,
                skipped=1,
                errors=(1 if cal_code == 2 else 0),
            )
        return 1, {
            "status": "skipped",
            "reason": reason,
            "trade_date": day_iso,
            "checked_at": current.isoformat(timespec="seconds"),
            "calendar_status": cal_info.get("status"),
            "enqueued_count": 0,
            "consumable_events": 0,
            "stats": stats,
        }

    in_avoidance = is_in_avoidance_window(current)
    candidate_events: list[dict[str, Any]] = []
    err_delta = 0
    deg_delta = 0
    held_codes6: set[str] = set()
    held_names: dict[str, str] = {}

    # Load state snapshot (without holding lock during short network I/O)
    with _sentinel_lock(sdir):
        state = _load_state_unlocked(sdir, day_iso)
        initial_active_cooldown_keys, initial_has_in_flight_surge, initial_in_flight_light = (
            _snapshot_active_surge_state_unlocked(sdir, current)
        )

    # Event 1: Position defense, portfolio negative alpha & ma_cache_missing
    peak_pnl_updates: dict[str, float] = {}
    active_thscodes: set[str] = set()
    holdings_resolved_ok = False
    highwater_updates: dict[str, dict[str, Any]] = {}
    if not skip_positions:
        (
            pos_events,
            held_codes6,
            e1,
            d1,
            peak_pnl_updates,
            active_thscodes,
            holdings_resolved_ok,
            highwater_updates,
        ) = _evaluate_position_events(
            trade_date=day_iso,
            now=current,
            state_dir=sdir,
            aux_rdir=aux_rdir,
            db_path=db_path,
            overrides_path=overrides_path,
            deadline=deadline,
            holdings_loader=holdings_loader,
            quote_fetcher=quote_fetcher,
            state=state,
            held_names_sink=held_names,
        )
        candidate_events.extend(pos_events)
        err_delta += e1
        deg_delta += d1

    # Event 2: Market light shift
    light_events: list[dict[str, Any]] = []
    event2_breadth: dict[str, Any] = {}
    if not skip_market_light:
        light_events, e2, d2 = _evaluate_market_light_event(
            trade_date=day_iso,
            now=current,
            aux_rdir=aux_rdir,
            state=state,
            deadline=deadline,
            sector_heatmap_url=sector_heatmap_url,
            heatmap_fetcher=heatmap_fetcher,
            hithink_breadth_fetcher=hithink_breadth_fetcher,
            breadth_sink=event2_breadth,
        )
        candidate_events.extend(light_events)
        err_delta += e2
        deg_delta += d2

    # Event 3: FinAgent catalyst & offline self-check
    # Skip Event 3 during avoidance windows so non-emergency catalyst cursors are NOT swallowed.
    finagent_scanned = False
    if not skip_finagent and finagent_db and not in_avoidance:
        fa_path = Path(finagent_db).expanduser()
        wl_path = Path(watchlist_path).expanduser() if watchlist_path else (sdir / "sentinel_watchlist.json")
        sl_path = Path(source_ledger_path).expanduser() if source_ledger_path else (aux_rdir / SOURCE_LEDGER_FILE)
        cat_events, e3, d3 = _evaluate_finagent_events(
            trade_date=day_iso,
            now=current,
            state=state,
            finagent_db=fa_path,
            watchlist_path=wl_path,
            source_ledger_path=sl_path,
            held_codes6=held_codes6,
            deadline=deadline,
            known_names=held_names,
        )
        finagent_scanned = True
        candidate_events.extend(cat_events)
        err_delta += e3
        deg_delta += d3

    # Event 4: 15m concept mainline surge (4A) & counter-trend alpha (4B). Cooldown and quota stay in ack(delivered).
    if not skip_sector_surge:
        fa_for_surge = Path(finagent_db).expanduser() if (not skip_finagent and finagent_db) else None
        effective_market_light = _read_effective_market_light(
            day_iso,
            aux_rdir,
            state,
            round_light_events=light_events if not skip_market_light else None,
            in_flight_light=initial_in_flight_light,
            fallback_t1_regime=True,
        )
        round_decliner = _parse_float(event2_breadth.get("decliner_share_pct"))
        if round_decliner is None:
            for lev in light_events:
                lpl = lev.get("payload") if isinstance(lev.get("payload"), dict) else {}
                d_val = _parse_float(lpl.get("decliner_share_pct"))
                if d_val is not None:
                    round_decliner = d_val
                    break
        surge_events, e4, d4 = _evaluate_sector_surge_events(
            trade_date=day_iso,
            now=current,
            deadline=deadline,
            in_avoidance=in_avoidance,
            sector_heatmap_url=sector_heatmap_url,
            concept_rotation_fetcher=concept_rotation_fetcher,
            finagent_db=fa_for_surge,
            cooldowns=state.get("cooldowns"),
            active_cooldown_keys=initial_active_cooldown_keys,
            has_in_flight_sector_surge=initial_has_in_flight_surge,
            industry_rotation_fetcher=industry_rotation_fetcher,
            board_leaders_fetcher=board_leaders_fetcher,
            market_light=effective_market_light,
            intraday_market_decliner_pct=round_decliner,
            daily_quota_used=int(state.get("daily_quota_used") or 0),
            sector_surge_quota_used=int(state.get("sector_surge_quota_used") or 0),
            sector_surge_4a_used=int(state.get("sector_surge_4a_quota_used") or 0),
            sector_surge_4b_used=int(state.get("sector_surge_4b_quota_used") or 0),
        )
        candidate_events.extend(surge_events)
        err_delta += e4
        deg_delta += d4

    # Order candidates by deterministic priority: emergency first, event type, then position severity + loss impact
    candidate_events.sort(key=_event_priority_key)

    # Persist state & enqueue under flock (NEVER mutating cooldowns or daily_quota in precheck!)
    enqueued_ids: list[str] = []
    enqueued_events: list[dict[str, Any]] = []
    with _sentinel_lock(sdir):
        latest_state = _load_state_unlocked(sdir, day_iso)
        if peak_pnl_updates:
            peaks = dict(latest_state.get("position_peak_pnl_pct") or {})
            for pk_code, pk_val in peak_pnl_updates.items():
                prev_v = _parse_float(peaks.get(pk_code))
                peaks[pk_code] = round(max(prev_v or 0.0, pk_val), 4)
            latest_state["position_peak_pnl_pct"] = peaks

        # Purge stale pos:<code> cooldowns, upgrade_cooldowns, intraday peaks & pending alerts for cleared positions.
        if not skip_positions and holdings_resolved_ok:
            cleared_codes: set[str] = set()
            for ck in list((latest_state.get("cooldowns") or {}).keys()):
                if isinstance(ck, str) and ck.startswith("pos:"):
                    code_part = ck[4:].split(":", 1)[0]
                    if code_part and code_part not in active_thscodes:
                        cleared_codes.add(code_part)
            for uk in list((latest_state.get("upgrade_cooldowns") or {}).keys()):
                if isinstance(uk, str) and uk.startswith("pos:"):
                    code_part = uk[4:].split(":", 1)[0]
                    if code_part and code_part not in active_thscodes:
                        cleared_codes.add(code_part)
            for pk in list((latest_state.get("position_peak_pnl_pct") or {}).keys()):
                if isinstance(pk, str) and pk not in active_thscodes:
                    cleared_codes.add(pk)
            ev_dir_check = sdir / "events"
            if ev_dir_check.is_dir():
                for ev_file in ev_dir_check.glob("*.json"):
                    ev_obj = _read_json_safe(ev_file)
                    if (
                        isinstance(ev_obj, dict)
                        and ev_obj.get("status") == "pending"
                        and ev_obj.get("event_type") == "position_defense"
                        and str(ev_obj.get("trade_date") or "") == day_iso
                    ):
                        ev_code = str((ev_obj.get("payload") or {}).get("thscode") or "")
                        if ev_code and ev_code not in active_thscodes:
                            cleared_codes.add(ev_code)
            if cleared_codes:
                _purge_position_state_unlocked(sdir, day_iso, latest_state, cleared_codes, current)
        # Monotonic merge under lock so concurrent ack/precheck never loses updates.
        if latest_state.get("market_light_updated_at") == state.get("market_light_updated_at"):
            latest_state["red_streak"] = state["red_streak"]
            latest_state["repair_streak"] = state["repair_streak"]
        if finagent_scanned and state.get("finagent_cursor_id") is not None:
            prev_cur = latest_state.get("finagent_cursor_id")
            new_cur = int(state["finagent_cursor_id"])
            latest_state["finagent_cursor_id"] = max(int(prev_cur), new_cur) if prev_cur is not None else new_cur
            # Merge theme_mentions union
            merged_tm: dict[str, list[dict[str, str]]] = dict(latest_state.get("theme_mentions") or {})
            for tk, entries in (state.get("theme_mentions") or {}).items():
                seen_pairs = {(e.get("author"), e.get("ts")) for e in merged_tm.get(tk, []) if isinstance(e, dict)}
                bucket = list(merged_tm.get(tk, []))
                for e in entries:
                    pair = (e.get("author"), e.get("ts"))
                    if pair not in seen_pairs:
                        bucket.append(e)
                        seen_pairs.add(pair)
                merged_tm[tk] = bucket
            latest_state["theme_mentions"] = merged_tm

        active_events, expired_by_date, dead_by_date = _cleanup_and_list_events_unlocked(
            sdir, current, fallback_trade_date=day_iso,
        )
        # Account expired/dead events from prior dates to their own trade_date stats
        for d_key, cnt in expired_by_date.items():
            if d_key != day_iso:
                _update_stats_unlocked(sdir, d_key, current, expired=cnt)
        for d_key, cnt in dead_by_date.items():
            if d_key != day_iso:
                _update_stats_unlocked(sdir, d_key, current, errors=cnt)
        expired_today = expired_by_date.get(day_iso, 0)
        dead_today = dead_by_date.get(day_iso, 0)

        active_dedupe_keys = {str(ev.get("dedupe_key") or "") for _, ev in active_events}
        active_cooldown_keys = _collect_active_cooldown_keys(active_events)
        cooldowns = latest_state.get("cooldowns") or {}
        upgrade_cooldowns = latest_state.get("upgrade_cooldowns") or {}
        quota_used = int(latest_state.get("daily_quota_used") or 0)
        position_used = int(latest_state.get("position_quota_used") or 0)
        sector_surge_used = int(latest_state.get("sector_surge_quota_used") or 0)
        sector_surge_4a_used = int(latest_state.get("sector_surge_4a_quota_used") or 0)
        sector_surge_4b_used = int(latest_state.get("sector_surge_4b_quota_used") or 0)
        pending_regular_count = sum(
            1 for _, ev in active_events
            if _is_regular_quota_event(ev)
        )
        in_flight_position = sum(
            1 for _, ev in active_events
            if _is_regular_quota_event(ev) and _is_position_quota_event(ev)
        )
        in_flight_sector_surge = sum(
            1 for _, ev in active_events
            if _is_regular_quota_event(ev) and _is_sector_surge_quota_event(ev)
        )
        in_flight_sector_surge_4a = sum(
            1 for _, ev in active_events
            if _is_regular_quota_event(ev) and _is_sector_surge_quota_event(ev) and not _is_sector_surge_4b_event(ev)
        )
        in_flight_sector_surge_4b = sum(
            1 for _, ev in active_events
            if _is_regular_quota_event(ev) and _is_sector_surge_4b_event(ev)
        )

        for ev in candidate_events:
            # Physical privacy hard-lock enforcement
            ev["delivery_channel"] = "local_chat_only"
            ev["allow_feishu"] = False

            is_emergency = bool(ev.get("is_emergency"))
            dedupe_key = str(ev.get("dedupe_key") or "")
            cooldown_key = str(ev.get("cooldown_key") or "")
            upgrade_key = ev.get("upgrade_cooldown_key")

            # Avoidance window suppresses non-emergency events except close-confirm/hard-stop stages
            if in_avoidance and not is_emergency and not _event_exempt_from_avoidance(ev):
                continue
            if dedupe_key in active_dedupe_keys:
                continue

            if ev.get("event_type") == "finagent_offline":
                if latest_state.get("finagent_offline_alerted_today"):
                    continue
            elif is_emergency:
                # Emergency upgrades (e.g., limit_down / deep_loss_10 / P90) bypass normal cooldown & daily quota,
                # but respect their own upgrade-level cooldown once delivered.
                if upgrade_key and _is_cooldown_active(upgrade_cooldowns, str(upgrade_key), current):
                    continue
                # Supersede any pending lower/prior event sharing the same cooldown_key to avoid duplicate alerts.
                remaining_active: list[tuple[Path, dict[str, Any]]] = []
                for p_old, ev_old in active_events:
                    if (
                        ev_old.get("status") == "pending"
                        and str(ev_old.get("cooldown_key") or "") == cooldown_key
                        and str(ev_old.get("dedupe_key") or "") != dedupe_key
                    ):
                        ev_old["status"] = "superseded"
                        ev_old["acked_at"] = current.isoformat(timespec="seconds")
                        _archive_event_unlocked(sdir, p_old, ev_old)
                        if _is_regular_quota_event(ev_old):
                            pending_regular_count = max(0, pending_regular_count - 1)
                            if _is_position_quota_event(ev_old):
                                in_flight_position = max(0, in_flight_position - 1)
                            if _is_sector_surge_quota_event(ev_old):
                                in_flight_sector_surge = max(0, in_flight_sector_surge - 1)
                    else:
                        remaining_active.append((p_old, ev_old))
                active_events = remaining_active
                active_dedupe_keys = {str(e.get("dedupe_key") or "") for _, e in active_events}
                active_cooldown_keys = _collect_active_cooldown_keys(active_events)
            elif upgrade_key:
                # Non-emergency severity upgrade (e.g. portfolio_negative_alpha <= -3.0):
                # allows ONE upgrade during normal cooldown, while still obeying avoidance windows & daily quota.
                if _is_cooldown_active(upgrade_cooldowns, str(upgrade_key), current):
                    continue
                # Check quota BEFORE archiving superseded pending events so a quota block never drops both.
                supersede_targets = [
                    (p_old, ev_old)
                    for p_old, ev_old in active_events
                    if (
                        ev_old.get("status") == "pending"
                        and not ev_old.get("is_emergency")
                        and not ev_old.get("upgrade_cooldown_key")
                        and str(ev_old.get("cooldown_key") or "") == cooldown_key
                    )
                ]
                reclaimed_quota = sum(1 for _, ev_old in supersede_targets if _is_regular_quota_event(ev_old))
                reclaimed_position = sum(
                    1 for _, ev_old in supersede_targets
                    if _is_regular_quota_event(ev_old) and _is_position_quota_event(ev_old)
                )
                reclaimed_sector_surge = sum(
                    1 for _, ev_old in supersede_targets
                    if _is_regular_quota_event(ev_old) and _is_sector_surge_quota_event(ev_old)
                )
                if _regular_quota_blocked(
                    ev,
                    quota_used=quota_used,
                    position_used=position_used,
                    in_flight_total=pending_regular_count - reclaimed_quota,
                    in_flight_position=in_flight_position - reclaimed_position,
                    sector_surge_used=sector_surge_used,
                    in_flight_sector_surge=in_flight_sector_surge - reclaimed_sector_surge,
                ):
                    continue
                if supersede_targets:
                    superseded_paths = {p_old for p_old, _ in supersede_targets}
                    remaining_active = []
                    for p_old, ev_old in active_events:
                        if p_old in superseded_paths:
                            ev_old["status"] = "superseded"
                            ev_old["acked_at"] = current.isoformat(timespec="seconds")
                            _archive_event_unlocked(sdir, p_old, ev_old)
                            if _is_regular_quota_event(ev_old):
                                pending_regular_count = max(0, pending_regular_count - 1)
                                if _is_position_quota_event(ev_old):
                                    in_flight_position = max(0, in_flight_position - 1)
                                if _is_sector_surge_quota_event(ev_old):
                                    in_flight_sector_surge = max(0, in_flight_sector_surge - 1)
                        else:
                            remaining_active.append((p_old, ev_old))
                    active_events = remaining_active
                    active_dedupe_keys = {str(e.get("dedupe_key") or "") for _, e in active_events}
                    active_cooldown_keys = _collect_active_cooldown_keys(active_events)
            else:
                if _is_sector_surge_quota_event(ev) and (
                    in_flight_sector_surge > 0
                    or _is_cooldown_active(cooldowns, SECTOR_SURGE_GLOBAL_COOLDOWN_KEY, current)
                ):
                    continue
                extra_cks = [str(k) for k in (ev.get("extra_cooldown_keys") or []) if isinstance(k, str) and k]
                if cooldown_key in active_cooldown_keys or any(k in active_cooldown_keys for k in extra_cks):
                    continue
                if _is_cooldown_active(cooldowns, cooldown_key, current) or any(
                    _is_cooldown_active(cooldowns, k, current) for k in extra_cks
                ):
                    continue
                if _regular_quota_blocked(
                    ev,
                    quota_used=quota_used,
                    position_used=position_used,
                    in_flight_total=pending_regular_count,
                    in_flight_position=in_flight_position,
                    sector_surge_used=sector_surge_used,
                    in_flight_sector_surge=in_flight_sector_surge,
                    sector_surge_4a_used=sector_surge_4a_used,
                    sector_surge_4b_used=sector_surge_4b_used,
                    in_flight_sector_surge_4a=in_flight_sector_surge_4a,
                    in_flight_sector_surge_4b=in_flight_sector_surge_4b,
                ):
                    continue

            ev_path = _events_dir(sdir) / f"{ev['event_id']}.json"
            _write_json_atomic(ev_path, ev)
            active_events.append((ev_path, ev))
            active_dedupe_keys.add(dedupe_key)
            if cooldown_key:
                active_cooldown_keys.add(cooldown_key)
            for ek in ev.get("extra_cooldown_keys") or []:
                if isinstance(ek, str) and ek:
                    active_cooldown_keys.add(ek)
            enqueued_ids.append(ev["event_id"])
            enqueued_events.append(ev)
            if _is_regular_quota_event(ev):
                pending_regular_count += 1
                if _is_position_quota_event(ev):
                    in_flight_position += 1
                if _is_sector_surge_quota_event(ev):
                    in_flight_sector_surge += 1
                    if _is_sector_surge_4b_event(ev):
                        in_flight_sector_surge_4b += 1
                    else:
                        in_flight_sector_surge_4a += 1

        if not skip_positions and (highwater_updates or holdings_resolved_ok):
            with _highwater_lock(aux_rdir):
                hw_existing, hw_status = _read_position_highwater(aux_rdir)
                if hw_status == "corrupt":
                    _backup_corrupt_highwater(aux_rdir)
                    hw_existing = {}
                    deg_delta += 1
                hw_merged = dict(hw_existing)
                for hw_code, hw_rec in highwater_updates.items():
                    hw_merged[hw_code] = _merge_highwater_record(hw_existing.get(hw_code), hw_rec)
                if holdings_resolved_ok:
                    hw_merged = {c: r for c, r in hw_merged.items() if c in active_thscodes}
                if hw_merged != hw_existing or hw_status == "corrupt":
                    _write_position_highwater(aux_rdir, hw_merged, current)

        _save_state_unlocked(sdir, day_iso, latest_state)
        consumable = _has_consumable_event(active_events, current)
        stats = _update_stats_unlocked(
            sdir,
            day_iso,
            current,
            runs=1,
            triggered=(1 if enqueued_ids else 0),
            skipped=(0 if consumable else 1),
            errors=err_delta + dead_today,
            degraded=deg_delta,
            expired=expired_today,
        )

    return (0 if consumable else 1), {
        "status": "triggered" if consumable else "idle",
        "trade_date": day_iso,
        "checked_at": current.isoformat(timespec="seconds"),
        "in_avoidance_window": in_avoidance,
        "enqueued_ids": enqueued_ids,
        "enqueued_count": len(enqueued_ids),
        "consumable": consumable,
        "elapsed_ms": round((time.monotonic() - started) * 1000.0, 2),
        "stats": stats,
    }


def claim_event(
    *,
    now: dt.datetime | None = None,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    lifecycle_path: str | Path | None = None,
) -> tuple[int, dict[str, Any] | None]:
    """Claim oldest pending or lease-expired (retry_count < 1) event under flock."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    day_iso = current.date().isoformat()
    sdir = resolve_sentinel_dir(state_dir, runtime_dir=runtime_dir)

    with _sentinel_lock(sdir):
        active_events, expired_by_date, dead_by_date = _cleanup_and_list_events_unlocked(
            sdir, current, fallback_trade_date=day_iso,
        )
        for d_key, cnt in expired_by_date.items():
            _update_stats_unlocked(sdir, d_key, current, expired=cnt)
        for d_key, cnt in dead_by_date.items():
            _update_stats_unlocked(sdir, d_key, current, errors=cnt)

        chosen_path: Path | None = None
        chosen_ev: dict[str, Any] | None = None
        for path, ev in active_events:
            status = ev.get("status")
            if status == "pending":
                chosen_path, chosen_ev = path, ev
                break
            if status == "in_flight":
                lease_exp = _parse_iso_dt(ev.get("lease_expires_at"))
                retries = int(ev.get("retry_count") or 0)
                if lease_exp is not None and current >= lease_exp and retries < MAX_EVENT_RETRIES:
                    ev["retry_count"] = retries + 1
                    chosen_path, chosen_ev = path, ev
                    break

        if chosen_path is None or chosen_ev is None:
            return 1, None

        lease_sec = int(chosen_ev.get("lease_sec") or EVENT_LEASE_SEC)
        chosen_ev["status"] = "in_flight"
        chosen_ev["claimed_at"] = current.isoformat(timespec="seconds")
        chosen_ev["lease_token"] = uuid.uuid4().hex[:12]
        chosen_ev["lease_expires_at"] = (current + dt.timedelta(seconds=lease_sec)).isoformat(timespec="seconds")
        chosen_ev["delivery_channel"] = "local_chat_only"
        chosen_ev["allow_feishu"] = False
        _write_json_atomic(chosen_path, chosen_ev)
        result_ev = dict(chosen_ev)
        ev_type = chosen_ev.get("event_type")
        if ev_type == "position_defense":
            overlay = _load_position_lifecycle_overlay(
                chosen_ev,
                state_dir=sdir,
                runtime_dir=runtime_dir,
                lifecycle_path=lifecycle_path,
            )
            if overlay is not None:
                result_ev["lifecycle_overlay"] = overlay
            result_ev["rendered_card"] = render_position_action_card(chosen_ev, lifecycle_overlay=overlay)
        elif ev_type == "portfolio_negative_alpha":
            result_ev["rendered_card"] = render_position_action_card(chosen_ev)
        elif ev_type == "sector_mainline_surge":
            result_ev["rendered_card"] = render_sector_surge_card(chosen_ev)
        return 0, result_ev


def ack_event(
    *,
    event_id: str,
    status: str,
    lease_token: str | None = None,
    now: dt.datetime | None = None,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    sector_heatmap_url: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Acknowledge claimed in_flight event as 'delivered' or 'failed'."""
    norm_status = str(status or "").strip().lower()
    if norm_status not in ("delivered", "failed"):
        raise ValueError(f"unsupported ack status: {status!r} (expected 'delivered' or 'failed')")
    if not event_id or "/" in event_id or ".." in event_id:
        raise ValueError(f"invalid event_id: {event_id!r}")

    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    sdir = resolve_sentinel_dir(state_dir, runtime_dir=runtime_dir)
    delivered_result: dict[str, Any] | None = None
    delivered_event_snapshot: dict[str, Any] | None = None
    aux_dir_for_timeline: Path | None = None

    with _sentinel_lock(sdir):
        ev_path = _events_dir(sdir) / f"{event_id}.json"
        ev = _read_json_safe(ev_path)
        if not isinstance(ev, dict):
            return 1, {"status": "not_found", "event_id": event_id}
        if ev.get("status") != "in_flight":
            return 1, {
                "status": "conflict_not_in_flight",
                "event_id": event_id,
                "current_status": ev.get("status"),
            }
        if lease_token is not None and ev.get("lease_token") != lease_token:
            return 1, {
                "status": "conflict_lease_token_mismatch",
                "event_id": event_id,
            }

        day_iso = str(ev.get("trade_date") or current.date().isoformat())
        state = _load_state_unlocked(sdir, day_iso)
        ts_iso = current.isoformat(timespec="seconds")

        if norm_status == "delivered":
            cd_sec = int(ev.get("cooldown_sec") or COOLDOWN_SEC)
            up_sec = int(ev.get("upgrade_cooldown_sec") or cd_sec)
            cooldown_until = (current + dt.timedelta(seconds=cd_sec)).isoformat(timespec="seconds")
            upgrade_until = (current + dt.timedelta(seconds=up_sec)).isoformat(timespec="seconds")
            cd_key = str(ev.get("cooldown_key") or "")
            up_key = ev.get("upgrade_cooldown_key")
            if cd_key:
                state.setdefault("cooldowns", {})[cd_key] = cooldown_until
            for extra_ck in ev.get("extra_cooldown_keys") or []:
                if isinstance(extra_ck, str) and extra_ck:
                    state.setdefault("cooldowns", {})[extra_ck] = cooldown_until
            if up_key:
                state.setdefault("upgrade_cooldowns", {})[str(up_key)] = upgrade_until
            for extra_uk in ev.get("extra_upgrade_cooldown_keys") or []:
                if isinstance(extra_uk, str) and extra_uk:
                    state.setdefault("upgrade_cooldowns", {})[extra_uk] = upgrade_until
            if _is_regular_quota_event(ev):
                state["daily_quota_used"] = int(state.get("daily_quota_used") or 0) + 1
                if _is_position_quota_event(ev):
                    state["position_quota_used"] = int(state.get("position_quota_used") or 0) + 1
                if _is_sector_surge_quota_event(ev):
                    state["sector_surge_quota_used"] = int(state.get("sector_surge_quota_used") or 0) + 1
                    if _is_sector_surge_4b_event(ev):
                        state["sector_surge_4b_quota_used"] = int(state.get("sector_surge_4b_quota_used") or 0) + 1
                    else:
                        state["sector_surge_4a_quota_used"] = int(state.get("sector_surge_4a_quota_used") or 0) + 1
            if _is_sector_surge_quota_event(ev):
                global_until = (current + dt.timedelta(seconds=SECTOR_SURGE_GLOBAL_COOLDOWN_SEC)).isoformat(timespec="seconds")
                state.setdefault("cooldowns", {})[SECTOR_SURGE_GLOBAL_COOLDOWN_KEY] = global_until
            if ev.get("event_type") == "finagent_offline":
                state["finagent_offline_alerted_today"] = True
            if ev.get("event_type") == "market_light_shift":
                to_light = (ev.get("payload") or {}).get("to_light")
                if isinstance(to_light, str) and to_light in ("red", "yellow_intraday_repair"):
                    state["current_market_light"] = to_light
                    state["market_light_updated_at"] = ts_iso
                    state["red_streak"] = 0
                    state["repair_streak"] = 0
            payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
            commit = payload.get("highwater_commit") if isinstance(payload.get("highwater_commit"), dict) else None
            if ev.get("event_type") == "position_defense" and commit:
                aux_dir = _resolve_aux_runtime_dir(runtime_dir, sdir)
                code = str(payload.get("thscode") or "")
                if code:
                    _commit_highwater_flags(aux_dir, code, commit, current)

            ev["status"] = "delivered"
            ev["acked_at"] = ts_iso
            _save_state_unlocked(sdir, day_iso, state)
            _archive_event_unlocked(sdir, ev_path, ev)
            delivered_event_snapshot = json.loads(json.dumps(ev, ensure_ascii=False))
            aux_dir_for_timeline = _resolve_aux_runtime_dir(runtime_dir, sdir)
            delivered_result = {
                "status": "delivered",
                "event_id": event_id,
                "trade_date": day_iso,
                "daily_quota_used": state["daily_quota_used"],
                "position_quota_used": int(state.get("position_quota_used") or 0),
                "sector_surge_quota_used": int(state.get("sector_surge_quota_used") or 0),
                "sector_surge_4a_quota_used": int(state.get("sector_surge_4a_quota_used") or 0),
                "sector_surge_4b_quota_used": int(state.get("sector_surge_4b_quota_used") or 0),
                "cooldown_key": cd_key,
                "cooldown_until": cooldown_until,
            }
        else:
            # Failed delivery: NEVER lock 120m cooldown or consume daily quota.
            retries = int(ev.get("retry_count") or 0)
            if retries < MAX_EVENT_RETRIES:
                ev["retry_count"] = retries + 1
                ev["status"] = "pending"
                ev["claimed_at"] = None
                ev["lease_token"] = None
                ev["lease_expires_at"] = None
                _write_json_atomic(ev_path, ev)
                return 0, {
                    "status": "requeued",
                    "event_id": event_id,
                    "retry_count": ev["retry_count"],
                    "cooldown_locked": False,
                }

            ev["status"] = "dead_letter"
            ev["acked_at"] = ts_iso
            _archive_event_unlocked(sdir, ev_path, ev)
            _update_stats_unlocked(sdir, day_iso, current, errors=1)
            return 0, {
                "status": "dead_letter",
                "event_id": event_id,
                "retry_count": retries,
                "cooldown_locked": False,
            }

    if delivered_result is not None:
        if delivered_event_snapshot is not None:
            try:
                from runtime_timeline_feed import mirror_sentinel_delivered_event

                mirror_sentinel_delivered_event(
                    delivered_event_snapshot,
                    runtime_dir=aux_dir_for_timeline,
                    sector_heatmap_url=sector_heatmap_url,
                )
            except Exception:
                pass
        return 0, delivered_result
    raise RuntimeError("unreachable ack_event state")


# ------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Zero-LLM intraday event sentinel & race-proof queue")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ma = sub.add_parser("refresh-ma-cache", help="Refresh ma_cache_YYYY-MM-DD.json from DuckDB (bar_date < trade_date)")
    p_ma.add_argument("--trade-date", required=True, help="Target trade date YYYY-MM-DD")
    p_ma.add_argument("--code", action="append", default=None, help="Optional thscode(s) to refresh (repeatable/comma-separated)")
    p_ma.add_argument("--state-dir", default=None)
    p_ma.add_argument("--runtime-dir", default=None)
    p_ma.add_argument("--db", default=None, help="Optional portfolio.sqlite path")
    p_ma.add_argument("--overrides-path", default=None)
    p_ma.add_argument("--merge", action="store_true", help="Merge refreshed codes into existing same-day ma_cache")

    p_pre = sub.add_parser("precheck", help="Run bounded zero-LLM event check and enqueue hits")
    p_pre.add_argument("--now", default=None, help="Override current ISO timestamp (CST)")
    p_pre.add_argument("--trade-date", default=None, help="Override trade date YYYY-MM-DD")
    p_pre.add_argument("--state-dir", default=None)
    p_pre.add_argument("--runtime-dir", default=None)
    p_pre.add_argument("--db", default=None, help="Optional portfolio.sqlite path")
    p_pre.add_argument("--overrides-path", default=None)
    p_pre.add_argument("--finagent-db", default=str(DEFAULT_FINAGENT_DB))
    p_pre.add_argument("--watchlist-path", default=None)
    p_pre.add_argument("--source-ledger-path", default=None)
    p_pre.add_argument("--sector-heatmap-url", default=None)
    p_pre.add_argument("--skip-positions", action="store_true")
    p_pre.add_argument("--skip-market-light", action="store_true")
    p_pre.add_argument("--skip-finagent", action="store_true")
    p_pre.add_argument("--skip-sector-surge", action="store_true")

    p_claim = sub.add_parser("claim", help="Lease oldest consumable event for 10m under flock")
    p_claim.add_argument("--now", default=None)
    p_claim.add_argument("--state-dir", default=None)
    p_claim.add_argument("--runtime-dir", default=None)
    p_claim.add_argument("--lifecycle-path", default=None, help="Optional read-only trade_lifecycle.jsonl path")

    p_ack = sub.add_parser("ack", help="Acknowledge claimed event (delivered or failed)")
    p_ack.add_argument("--event-id", required=True)
    p_ack.add_argument("--status", choices=("delivered", "failed"), required=True)
    p_ack.add_argument("--lease-token", default=None, help="Optional lease token returned by claim")
    p_ack.add_argument("--now", default=None)
    p_ack.add_argument("--state-dir", default=None)
    p_ack.add_argument("--runtime-dir", default=None)
    p_ack.add_argument("--sector-heatmap-url", default=None)

    p_hb = sub.add_parser("heartbeat", help="Print privacy-free integer heartbeat counters")
    p_hb.add_argument("--trade-date", default=None)
    p_hb.add_argument("--state-dir", default=None)
    p_hb.add_argument("--runtime-dir", default=None)
    p_hb.add_argument("--json", action="store_true", help="Output JSON instead of single-line text")

    args = parser.parse_args(argv)
    try:
        if args.command == "refresh-ma-cache":
            res = refresh_ma_cache(
                trade_date=args.trade_date,
                codes=args.code,
                state_dir=args.state_dir,
                runtime_dir=args.runtime_dir,
                db_path=args.db,
                overrides_path=args.overrides_path,
                merge_existing=bool(args.merge or args.code),
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if args.command == "precheck":
            now_dt = _parse_iso_dt(args.now) if args.now else None
            if args.now and now_dt is None:
                raise ValueError(f"invalid --now ISO timestamp: {args.now!r}")
            code, res = run_precheck(
                now=now_dt,
                trade_date=args.trade_date,
                state_dir=args.state_dir,
                runtime_dir=args.runtime_dir,
                db_path=args.db,
                overrides_path=args.overrides_path,
                finagent_db=args.finagent_db,
                watchlist_path=args.watchlist_path,
                source_ledger_path=args.source_ledger_path,
                sector_heatmap_url=args.sector_heatmap_url,
                skip_positions=args.skip_positions,
                skip_market_light=args.skip_market_light,
                skip_finagent=args.skip_finagent,
                skip_sector_surge=args.skip_sector_surge,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return code

        if args.command == "claim":
            now_dt = _parse_iso_dt(args.now) if args.now else None
            if args.now and now_dt is None:
                raise ValueError(f"invalid --now ISO timestamp: {args.now!r}")
            code, ev = claim_event(
                now=now_dt,
                state_dir=args.state_dir,
                runtime_dir=args.runtime_dir,
                lifecycle_path=args.lifecycle_path,
            )
            if ev is not None:
                print(json.dumps(ev, ensure_ascii=False, indent=2))
            return code

        if args.command == "ack":
            now_dt = _parse_iso_dt(args.now) if args.now else None
            if args.now and now_dt is None:
                raise ValueError(f"invalid --now ISO timestamp: {args.now!r}")
            code, res = ack_event(
                event_id=args.event_id,
                status=args.status,
                lease_token=args.lease_token,
                now=now_dt,
                state_dir=args.state_dir,
                runtime_dir=args.runtime_dir,
                sector_heatmap_url=args.sector_heatmap_url,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return code

        hb = get_heartbeat(
            trade_date=args.trade_date,
            state_dir=args.state_dir,
            runtime_dir=args.runtime_dir,
        )
        if args.json:
            print(json.dumps(hb, ensure_ascii=False, indent=2))
        else:
            print(hb["line"])
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
