#!/usr/bin/env python3
"""Evaluate single-stock or local DuckDB batch series for right-side bull alignment (v1)."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _duckdb_lock import (
    DUCKDB_CMD_TIMEOUT,
    DUCKDB_LOCK_PATH,
    ENV_DUCKDB_LOCK_PATH,
    QFQ_CHECK_CMD,
    QFQ_SYNC_CMD,
    duckdb_file_lock,
    resolve_duckdb_lock_path,
    run_hithink_cmd,
)
import sector_relative_strength
from sync_concept_constituents import is_noise_concept_name

STRATEGY_ID = "right-side-bull-alignment-v1"
MAX_CONCEPT_CONSTITUENTS = 600
STRATEGY_VERSION = "1.0.0"
MIN_BARS = 40
ABOVE_MA20_WINDOW = 10
ABOVE_MA20_MIN_DAYS = 8
VOLUME_THRUST_WINDOW = 5
VOLUME_BASELINE_WINDOW = 20
VOLUME_THRUST_RATIO = 1.50
STRICT_NON_CHASING_MAX_MA5_BIAS_PCT = 8.0
EARLY_STAGE_MAX_RET_20D_PCT = 35.0
INVALIDATION_DROP_PCT = -5.0
INVALIDATION_VOL_RATIO = 2.0
LOOKBACK_CALENDAR_DAYS = 140
MIN_QUIET_DAYS = 1
MAX_QUIET_DAYS = 60
SECTOR_GATE_MODES = ("tag", "filter")
THS_INDUSTRY_L2_SCOPE = "ths_industry_l2_90"
CONCEPT_SECTOR_CODE_PATTERN = re.compile(r"^88[56]\d{3}\.TI$")
INDUSTRY_L2_SECTOR_CODE_PATTERN = re.compile(r"^881\d{3}\.TI$")
CLUSTER_TOP_N = 15

WEIGHTS: dict[str, int] = {
    "short_mid_bull_alignment": 25,
    "ma20_slope_up": 15,
    "ma10_slope_up": 10,
    "close_above_ma20_10d": 20,
    "higher_10d_low": 15,
    "volume_thrust_5d": 15,
}

SECTOR_CACHE_DIR = Path.home() / "Library" / "Caches" / "INVESTRAG" / "quant-stock-selection" / "sector-universe"
CODE_PATTERN = re.compile(r"^[0-9]{6}\.(SH|SZ|BJ)$")
ST_NAME_PATTERN = re.compile(r"^(?:(?:XD|XR|DR)\s*)?(?:S?\*?\s*ST|退市)|退(?:\s*-[UW]+)?$", re.IGNORECASE)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _as_date(value: Any) -> dt.date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _round_metric(value: float | None, digits: int = 6) -> float | None:
    return round(value, digits) if value is not None else None


def _sma(bars: list[dict[str, Any]], end: int, window: int) -> float:
    return sum(bar["close"] for bar in bars[end - window + 1 : end + 1]) / window


def _base_rules(ma20_t: float | None = None, low_10d_curr: float | None = None) -> list[str]:
    ma20_hint = f" ({ma20_t:.4f})" if ma20_t is not None else ""
    low_hint = f" ({low_10d_curr:.4f})" if low_10d_curr is not None else ""
    return [
        f"信号生成后收盘跌破当日MA20{ma20_hint}，或连续两日收盘低于各自MA20；",
        f"信号生成后收盘跌破近10日结构低点L10_curr{low_hint}；",
        "MA5下穿MA10且MA10拐头向下，或放巨量长阴破坏短期均线结构。",
    ]


def _report(payload: dict[str, Any], status: str, *, data_cutoff: str | None = None, **fields: Any) -> dict[str, Any]:
    metrics = fields.get("metrics", {})
    raw_prov = payload.get("provenance")
    provenance = list(raw_prov) if isinstance(raw_prov, list) else []
    if payload.get("adjust") is not None:
        provenance.insert(0, {"adjust": payload["adjust"]})
    default_conditions: dict[str, bool | None] = {key: None for key in WEIGHTS}
    effective_cutoff = data_cutoff if data_cutoff is not None else payload.get("as_of")
    return {
        "report_type": "StrategyReport",
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "code": payload.get("code"),
        "name": payload.get("name"),
        "as_of": payload.get("as_of"),
        "signal_as_of": payload.get("as_of"),
        "data_cutoff": effective_cutoff,
        "status": status,
        "candidates": [],
        "coverage": {
            "requested_as_of": payload.get("as_of"),
            "latest_bar_date": metrics.get("latest_bar_date"),
            "bars_used": metrics.get("bars_used", 0),
            "required_bars": MIN_BARS,
            "future_bars_excluded": metrics.get("future_bars_excluded", 0),
            "sufficient": status not in {"invalid_input", "insufficient_data"},
        },
        "limitations": [
            "本策略为纯前复权日线K线研究启发式初筛，尚未做样本外正期望回测，不代表收益概率或胜率保证。",
            "不强绑市值、板块与基本面，不生成买卖指令；入选候选须经研究复核层与风险管理核验。",
            "成交额(amount)在单股评估中为可选参考字段；默认仅依赖OHLCV。",
        ],
        "strict_match": False,
        "near_match": False,
        "score": None,
        "technical_score": None,
        "conditions": default_conditions,
        "metrics": {},
        "invalidation": {
            "detected": False,
            "reasons": [],
            "rules": _base_rules(),
        },
        "provenance": provenance,
        "uncertainties": [],
        **fields,
    }


def _prepare(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], int, str | None, tuple[str, str] | None]:
    as_of = _as_date(payload.get("as_of"))
    bars = payload.get("bars")
    if as_of is None or not isinstance(bars, list):
        return [], 0, None, ("invalid_input", "as_of 必须为 YYYY-MM-DD，且 bars 必须为数组")

    effective_cutoff = as_of.isoformat()
    if "data_cutoff" in payload:
        cutoff_date = _as_date(payload.get("data_cutoff"))
        if cutoff_date is None or cutoff_date < as_of:
            return [], 0, None, ("invalid_input", "data_cutoff 必须为 YYYY-MM-DD 且不得早于 as_of")
        effective_cutoff = cutoff_date.isoformat()

    adjust = payload.get("adjust")
    if not isinstance(adjust, str) or not adjust.strip():
        return [], 0, effective_cutoff, ("invalid_input", "adjust 必须声明统一复权口径")
    if adjust.strip().lower() != "forward":
        return [], 0, effective_cutoff, ("invalid_input", "本策略仅接受前复权日线 adjust='forward'")

    eligible: list[dict[str, Any]] = []
    future_count = 0
    previous_date: dt.date | None = None
    for raw in bars:
        if not isinstance(raw, dict):
            return [], future_count, effective_cutoff, ("invalid_input", "每根K线必须是对象")
        day = _as_date(raw.get("date"))
        if day is None:
            return [], future_count, effective_cutoff, ("invalid_input", "K线 date 必须为 YYYY-MM-DD")
        if previous_date is not None and day <= previous_date:
            return [], future_count, effective_cutoff, ("invalid_input", "bars 必须严格按日期递增且不重复")
        previous_date = day
        if day > as_of:
            future_count += 1
            continue
        open_ = _number(raw.get("open"))
        high = _number(raw.get("high"))
        low = _number(raw.get("low"))
        close = _number(raw.get("close"))
        volume = _number(raw.get("volume"))
        if open_ is None or high is None or low is None or close is None or volume is None:
            return [], future_count, effective_cutoff, ("insufficient_data", "信号日期及之前的K线必须包含有效 OHLCV 数值")
        if min(open_, high, low, close) <= 0 or volume < 0:
            return [], future_count, effective_cutoff, ("invalid_input", "价格必须大于0，成交量不得小于0")
        if high < max(open_, close, low) or low > min(open_, close, high):
            return [], future_count, effective_cutoff, ("invalid_input", f"{day.isoformat()} 的OHLC关系无效")
        raw_amount = raw.get("amount")
        amount: float | None = None
        if raw_amount is not None:
            amount = _number(raw_amount)
            if amount is None or amount < 0:
                return [], future_count, effective_cutoff, ("invalid_input", f"{day.isoformat()} 的成交额必须为非负有限数值")
        eligible.append({
            "date": day.isoformat(),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": amount,
        })

    if not eligible or eligible[-1]["date"] != as_of.isoformat():
        return eligible, future_count, effective_cutoff, ("insufficient_data", "as_of 当日没有K线；不能将更早日期冒充T日")
    return eligible, future_count, effective_cutoff, None


def _compute_ma60_info(bars: list[dict[str, Any]], t: int, short_mid_aligned: bool) -> tuple[str, dict[str, Any]]:
    if len(bars) < 60:
        info = {
            "available": False,
            "ma60": None,
            "ma60_5d_ago": None,
            "ma60_slope_5d_pct": None,
            "close_above_ma60": None,
            "ma30_above_ma60": None,
            "ma60_slope_up_5d": None,
            "full_ma60_aligned": None,
            "status": "insufficient_history",
        }
        return "insufficient_history", info

    ma60_t = _sma(bars, t, 60)
    ma30_t = _sma(bars, t, 30)
    close_t = bars[t]["close"]
    close_above_ma60 = close_t > ma60_t
    ma30_above_ma60 = ma30_t > ma60_t
    ma60_5d_ago = _sma(bars, t - 5, 60) if len(bars) >= 65 else None
    ma60_slope_up_5d = (ma60_t > ma60_5d_ago) if ma60_5d_ago is not None else None
    ma60_slope_5d_pct = ((ma60_t / ma60_5d_ago - 1.0) * 100.0) if (ma60_5d_ago is not None and ma60_5d_ago > 0) else None
    full_ma60_aligned = (
        bool(short_mid_aligned and ma30_above_ma60 and ma60_slope_up_5d)
        if ma60_slope_up_5d is not None
        else None
    )

    if not close_above_ma60:
        ma60_status = "below_ma60"
    elif full_ma60_aligned is True:
        ma60_status = "full_bull_rising"
    elif ma30_above_ma60 and ma60_slope_up_5d is True:
        ma60_status = "above_rising_ma60"
    elif ma30_above_ma60 and ma60_slope_up_5d is None:
        ma60_status = "aligned_slope_unknown"
    else:
        ma60_status = "reclaimed_turning"

    info = {
        "available": True,
        "ma60": _round_metric(ma60_t),
        "ma60_5d_ago": _round_metric(ma60_5d_ago),
        "ma60_slope_5d_pct": _round_metric(ma60_slope_5d_pct, 4),
        "close_above_ma60": close_above_ma60,
        "ma30_above_ma60": ma30_above_ma60,
        "ma60_slope_up_5d": ma60_slope_up_5d,
        "full_ma60_aligned": full_ma60_aligned,
        "status": ma60_status,
    }
    return ma60_status, info


def _detect_invalidation(
    bars: list[dict[str, Any]],
    t: int,
    *,
    ma10_t: float,
    ma20_t: float,
    low_10d_prev: float,
    vol_ratio_t: float | None,
) -> list[str]:
    """Detect T-day structural breakdown only when T-1 was in an active short-mid bull structure."""
    prev = t - 1
    if prev < 30 or prev - 5 < 19:
        return []
    prev_bull = (
        bars[prev]["close"]
        > _sma(bars, prev, 5)
        > _sma(bars, prev, 10)
        > _sma(bars, prev, 20)
        > _sma(bars, prev, 30)
        and _sma(bars, prev, 20) > _sma(bars, prev - 5, 20)
    )
    if not prev_bull:
        return []

    last = bars[t]
    prev_close = bars[prev]["close"]
    day_return_pct = (last["close"] / prev_close - 1.0) * 100.0
    reasons: list[str] = []
    if last["close"] < ma20_t:
        reasons.append(f"前一日处于短中期多头排列，信号日收盘({last['close']:.4f})跌破MA20({ma20_t:.4f})")
    if last["close"] < low_10d_prev:
        reasons.append(f"前一日处于短中期多头排列，信号日收盘({last['close']:.4f})跌破前10日低点({low_10d_prev:.4f})")
    if (
        last["close"] < last["open"]
        and day_return_pct <= INVALIDATION_DROP_PCT
        and vol_ratio_t is not None
        and vol_ratio_t >= INVALIDATION_VOL_RATIO
        and last["close"] < ma10_t
    ):
        reasons.append(
            f"前一日处于短中期多头排列，信号日放量长阴(跌幅{day_return_pct:.2f}%、量比{vol_ratio_t:.2f})跌破MA10({ma10_t:.4f})"
        )
    return reasons


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic StrategyReport for one stock; pure stdlib, zero vendor I/O."""
    if not isinstance(payload, dict):
        return _report({}, "invalid_input", uncertainties=["payload 必须为 JSON 对象"])
    if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in ("code", "name")):
        return _report(payload, "invalid_input", uncertainties=["code 和 name 必须为非空字符串"])

    bars, future_count, effective_cutoff, error = _prepare(payload)
    if error:
        status, message = error
        metrics = {"bars_used": len(bars), "future_bars_excluded": future_count}
        if bars:
            metrics["latest_bar_date"] = bars[-1]["date"]
        return _report(payload, status, data_cutoff=effective_cutoff, metrics=metrics, uncertainties=[message])

    if len(bars) < MIN_BARS:
        return _report(
            payload,
            "insufficient_data",
            data_cutoff=effective_cutoff,
            metrics={
                "bars_used": len(bars),
                "latest_bar_date": bars[-1]["date"],
                "future_bars_excluded": future_count,
            },
            uncertainties=[f"至少需要 {MIN_BARS} 根有效前复权日线（当前仅 {len(bars)} 根）"],
        )

    t = len(bars) - 1
    last = bars[t]
    c_t = last["close"]
    ma5_t = _sma(bars, t, 5)
    ma10_t = _sma(bars, t, 10)
    ma20_t = _sma(bars, t, 20)
    ma30_t = _sma(bars, t, 30)
    ma20_5d_ago = _sma(bars, t - 5, 20)
    ma10_3d_ago = _sma(bars, t - 3, 10)

    above_ma20_days = sum(
        1 for idx in range(t - ABOVE_MA20_WINDOW + 1, t + 1) if bars[idx]["close"] >= _sma(bars, idx, 20)
    )
    low_10d_curr = min(bars[idx]["low"] for idx in range(t - 9, t + 1))
    low_10d_prev = min(bars[idx]["low"] for idx in range(t - 19, t - 9))

    # Strict i-20..i-1 volume baseline to avoid self-inclusion bias.
    vol_ratios_5d: list[tuple[str, float]] = []
    vol_ratio_t: float | None = None
    for idx in range(t - VOLUME_THRUST_WINDOW + 1, t + 1):
        prior_20_vol = sum(bars[j]["volume"] for j in range(idx - VOLUME_BASELINE_WINDOW, idx)) / VOLUME_BASELINE_WINDOW
        if prior_20_vol > 0:
            ratio = bars[idx]["volume"] / prior_20_vol
            vol_ratios_5d.append((bars[idx]["date"], ratio))
            if idx == t:
                vol_ratio_t = ratio

    if not vol_ratios_5d:
        return _report(
            payload,
            "insufficient_data",
            data_cutoff=effective_cutoff,
            metrics={
                "bars_used": len(bars),
                "latest_bar_date": last["date"],
                "future_bars_excluded": future_count,
            },
            uncertainties=["近5个交易日对应前20日均量全为0，无法评估放量推升条件"],
        )

    max_vol_ratio_5d = max(ratio for _, ratio in vol_ratios_5d)
    vol_thrust_dates = [day for day, ratio in vol_ratios_5d if ratio >= VOLUME_THRUST_RATIO]

    short_mid_bull = c_t > ma5_t > ma10_t > ma20_t > ma30_t
    ma20_slope_up = ma20_t > ma20_5d_ago
    ma10_slope_up = ma10_t > ma10_3d_ago
    close_above_ma20_10d = above_ma20_days >= ABOVE_MA20_MIN_DAYS
    higher_10d_low = low_10d_curr > low_10d_prev
    volume_thrust_5d = bool(vol_thrust_dates)

    ma5_bias_pct = (c_t / ma5_t - 1.0) * 100.0
    strict_non_chasing = ma5_bias_pct <= STRICT_NON_CHASING_MAX_MA5_BIAS_PCT
    ret_20d_pct = (c_t / bars[t - 20]["close"] - 1.0) * 100.0
    stage_tag = "early_stage" if ret_20d_pct <= EARLY_STAGE_MAX_RET_20D_PCT else "accelerating"

    prior_20d_high = max(bars[idx]["high"] for idx in range(t - 20, t))
    dist_to_prior_20d_high_pct = (c_t / prior_20d_high - 1.0) * 100.0
    high_20d = max(bars[idx]["high"] for idx in range(t - 19, t + 1))
    low_20d = min(bars[idx]["low"] for idx in range(t - 19, t + 1))
    pos20 = (c_t - low_20d) / (high_20d - low_20d) if high_20d > low_20d else None
    up_candles_10d = sum(1 for idx in range(t - 9, t + 1) if bars[idx]["close"] > bars[idx]["open"])
    day_return_pct = (c_t / bars[t - 1]["close"] - 1.0) * 100.0

    ma60_status, ma60_aligned_info = _compute_ma60_info(bars, t, short_mid_bull)

    conditions: dict[str, bool] = {
        "short_mid_bull_alignment": short_mid_bull,
        "ma20_slope_up": ma20_slope_up,
        "ma10_slope_up": ma10_slope_up,
        "close_above_ma20_10d": close_above_ma20_10d,
        "higher_10d_low": higher_10d_low,
        "volume_thrust_5d": volume_thrust_5d,
    }
    matched = all(conditions.values())
    score = sum(weight for name, weight in WEIGHTS.items() if conditions[name])

    invalidation_reasons = (
        []
        if matched
        else _detect_invalidation(
            bars,
            t,
            ma10_t=ma10_t,
            ma20_t=ma20_t,
            low_10d_prev=low_10d_prev,
            vol_ratio_t=vol_ratio_t,
        )
    )
    invalidation = {
        "detected": bool(invalidation_reasons),
        "reasons": invalidation_reasons,
        "rules": _base_rules(ma20_t=ma20_t, low_10d_curr=low_10d_curr),
    }

    if matched:
        status = "eligible"
    elif invalidation["detected"]:
        status = "invalidated"
    else:
        status = "no_match"

    metrics: dict[str, Any] = {
        "bars_used": len(bars),
        "latest_bar_date": last["date"],
        "future_bars_excluded": future_count,
        "close": _round_metric(c_t),
        "day_return_pct": _round_metric(day_return_pct, 4),
        "ma5": _round_metric(ma5_t),
        "ma10": _round_metric(ma10_t),
        "ma20": _round_metric(ma20_t),
        "ma30": _round_metric(ma30_t),
        "ma20_5d_ago": _round_metric(ma20_5d_ago),
        "ma10_3d_ago": _round_metric(ma10_3d_ago),
        "ma20_slope_5d_pct": _round_metric((ma20_t / ma20_5d_ago - 1.0) * 100.0, 4),
        "ma10_slope_3d_pct": _round_metric((ma10_t / ma10_3d_ago - 1.0) * 100.0, 4),
        "above_ma20_days_10d": above_ma20_days,
        "low_10d_curr": _round_metric(low_10d_curr),
        "low_10d_prev": _round_metric(low_10d_prev),
        "max_vol_ratio_5d": _round_metric(max_vol_ratio_5d, 4),
        "vol_ratio_t": _round_metric(vol_ratio_t, 4),
        "vol_thrust_dates_5d": vol_thrust_dates,
        "ma5_bias_pct": _round_metric(ma5_bias_pct, 4),
        "strict_non_chasing": strict_non_chasing,
        "strict_non_chasing_threshold_pct": STRICT_NON_CHASING_MAX_MA5_BIAS_PCT,
        "ret_20d_pct": _round_metric(ret_20d_pct, 4),
        "stage_tag": stage_tag,
        "prior_20d_high": _round_metric(prior_20d_high),
        "dist_to_prior_20d_high_pct": _round_metric(dist_to_prior_20d_high_pct, 4),
        "up_candles_10d": up_candles_10d,
        "pos20": _round_metric(pos20, 4),
        "turnover_yuan_t": _round_metric(last.get("amount"), 2),
        "ma60_status": ma60_status,
        "ma60_aligned_info": ma60_aligned_info,
    }

    uncertainties = [
        "本策略为研究启发式初筛，尚未做样本外正期望回测；参数可能对历史样本存在过拟合或后视偏差。"
    ]
    if ma60_status == "insufficient_history":
        uncertainties.append("历史K线不足60根，MA60参考状态为 insufficient_history。")

    report = _report(
        payload,
        status,
        data_cutoff=effective_cutoff,
        strict_match=matched,
        near_match=False,
        score=score,
        technical_score=score,
        conditions=conditions,
        metrics=metrics,
        invalidation=invalidation,
        uncertainties=uncertainties,
    )
    if matched:
        report["candidates"] = [{
            "code": payload.get("code"),
            "name": payload.get("name"),
            "strategy_id": STRATEGY_ID,
            "strategy_version": STRATEGY_VERSION,
            "status": "eligible",
            "strict_match": True,
            "near_match": False,
            "score": score,
            "technical_score": score,
            "conditions": conditions,
            "metrics": metrics,
            "invalidation": invalidation,
        }]
    return report


def apply_ma5_bias_filter(report: dict[str, Any], max_ma5_bias: float | None) -> dict[str, Any]:
    """Post-filter layer for optional --max-ma5-bias without altering core evaluate(payload) contract."""
    if max_ma5_bias is None:
        return report
    limit = _number(max_ma5_bias)
    if limit is None or limit < 0:
        raise ValueError("max_ma5_bias must be a non-negative finite number")
    metrics = report.get("metrics")
    if not isinstance(metrics, dict):
        return report
    bias = _number(metrics.get("ma5_bias_pct"))
    metrics["max_ma5_bias_filter_pct"] = limit
    if report.get("status") == "eligible" and bias is not None and bias > limit:
        metrics["excluded_by_max_ma5_bias"] = True
        report["status"] = "no_match"
        report["strict_match"] = False
        report["candidates"] = []
        report["uncertainties"] = [
            *report.get("uncertainties", []),
            f"核心6项条件通过，但 ma5_bias_pct ({bias:.2f}%) 超出显式 --max-ma5-bias ({limit:.2f}%) 上限而被防高潮层过滤。",
        ]
    else:
        metrics["excluded_by_max_ma5_bias"] = False
    return report


def _validate_quiet_days(quiet_days: int | None) -> int | None:
    if quiet_days is None:
        return None
    if isinstance(quiet_days, bool) or not isinstance(quiet_days, int) or not (MIN_QUIET_DAYS <= quiet_days <= MAX_QUIET_DAYS):
        raise ValueError(f"quiet_days must be an integer between {MIN_QUIET_DAYS} and {MAX_QUIET_DAYS}")
    return quiet_days


def _validate_sector_gate_mode(mode: str) -> str:
    if not isinstance(mode, str) or mode not in SECTOR_GATE_MODES:
        raise ValueError("sector_gate_mode must be 'tag' or 'filter'")
    return mode


def check_prior_quiet_window(
    payload: dict[str, Any],
    quiet_days: int,
    *,
    max_ma5_bias: float | None = None,
    min_turnover_yuan: float | None = None,
    market_dates: list[str] | None = None,
    stop_on_first: bool = False,
) -> tuple[bool, list[str]]:
    """Return (is_quiet, prior_eligible_dates) over the prior N trading sessions."""
    if quiet_days is None:
        raise ValueError(f"quiet_days must be an integer between {MIN_QUIET_DAYS} and {MAX_QUIET_DAYS}")
    _validate_quiet_days(quiet_days)
    if max_ma5_bias is not None and (_number(max_ma5_bias) is None or float(max_ma5_bias) < 0):
        raise ValueError("max_ma5_bias must be a non-negative finite number")
    if min_turnover_yuan is not None and (_number(min_turnover_yuan) is None or float(min_turnover_yuan) < 0):
        raise ValueError("min_turnover_yuan must be a non-negative finite number")
    if not isinstance(stop_on_first, bool):
        raise ValueError("stop_on_first must be a bool")
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in ("code", "name")):
        raise ValueError("code and name must be non-empty strings")
    bars, _future_count, _effective_cutoff, error = _prepare(payload)
    if error is not None or not bars:
        detail = error[1] if error is not None else "no eligible bars"
        raise ValueError(f"cannot evaluate quiet window: {detail}")

    as_of_iso = bars[-1]["date"]
    if market_dates is not None:
        if not isinstance(market_dates, list):
            raise ValueError("market_dates must be a list of YYYY-MM-DD strings")
        normalized = sorted({d for d in market_dates if isinstance(d, str) and _as_date(d) is not None})
        prior_market = [d for d in normalized if d < as_of_iso]
        if not prior_market:
            raise ValueError(f"market_dates must contain at least one valid date before {as_of_iso}")
        window_dates = set(prior_market[-quiet_days:])
    else:
        window_dates = {bar["date"] for bar in bars[:-1][-quiet_days:]}

    if not window_dates:
        return True, []

    check_indices = [
        idx
        for idx in range(len(bars) - 1)
        if bars[idx]["date"] in window_dates and idx + 1 >= MIN_BARS
    ]
    ordered_indices = reversed(check_indices) if stop_on_first else iter(check_indices)
    turnover_floor = float(min_turnover_yuan) if min_turnover_yuan is not None else None
    prior_eligible_dates: list[str] = []
    has_data_cutoff = "data_cutoff" in payload
    for idx in ordered_indices:
        bar = bars[idx]
        day = bar["date"]
        if turnover_floor is not None:
            day_amount = _number(bar.get("amount"))
            if day_amount is None or day_amount < turnover_floor:
                continue
        prefix_payload: dict[str, Any] = {
            **payload,
            "as_of": day,
            "bars": bars[: idx + 1],
        }
        if has_data_cutoff:
            prefix_payload["data_cutoff"] = day
        prior_res = evaluate(prefix_payload)
        if max_ma5_bias is not None:
            prior_res = apply_ma5_bias_filter(prior_res, max_ma5_bias)
        if prior_res.get("status") == "eligible":
            if stop_on_first:
                return False, [day]
            prior_eligible_dates.append(day)

    return len(prior_eligible_dates) == 0, prior_eligible_dates


def apply_quiet_window_overlay(
    payload: dict[str, Any],
    report: dict[str, Any],
    quiet_days: int | None,
    *,
    max_ma5_bias: float | None = None,
) -> dict[str, Any]:
    """Annotate single-stock CLI output with quiet-window repeat status without altering evaluate()."""
    if quiet_days is None:
        return report
    _validate_quiet_days(quiet_days)
    if max_ma5_bias is not None and (_number(max_ma5_bias) is None or float(max_ma5_bias) < 0):
        raise ValueError("max_ma5_bias must be a non-negative finite number")

    status = report.get("status")
    if status == "eligible":
        is_quiet, prior_dates = check_prior_quiet_window(payload, quiet_days, max_ma5_bias=max_ma5_bias)
        report["quiet_window_days"] = quiet_days
        report["repeat_trigger"] = not is_quiet
        report["prior_eligible_dates"] = prior_dates
        extra_notes: list[str] = []
        bars_used = (report.get("coverage") or {}).get("bars_used")
        if isinstance(bars_used, int) and bars_used - MIN_BARS < quiet_days:
            evaluable_prior = max(0, bars_used - MIN_BARS)
            extra_notes.append(
                f"前置可评估历史仅 {evaluable_prior} 个交易日（不足 quiet_days={quiet_days}），静默窗口校验不完整。"
            )
        if not is_quiet:
            extra_notes.append(
                f"前 {quiet_days} 个交易日内已触发 eligible（{', '.join(prior_dates)}），当前为重复触发信号。"
            )
        if extra_notes:
            report["uncertainties"] = [*report.get("uncertainties", []), *extra_notes]
    elif status in {"invalid_input", "insufficient_data"}:
        report["quiet_window_days"] = quiet_days
        report["repeat_trigger"] = None
        report["prior_eligible_dates"] = []
    else:
        report["quiet_window_days"] = quiet_days
        report["repeat_trigger"] = False
        report["prior_eligible_dates"] = []
    return report


def _resolve_ma20_scope(sector_panel: dict[str, Any]) -> str | None:
    raw = sector_panel.get("ma20_scope")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    prov = sector_panel.get("provenance")
    if isinstance(prov, dict):
        prov_scope = prov.get("ma20_scope")
        if isinstance(prov_scope, str) and prov_scope.strip():
            return prov_scope.strip()
    return None


def _sector_choice_sort_key(entry: dict[str, Any]) -> tuple[int, int, float, str]:
    passed = entry.get("sector_passed")
    passed_rank = 0 if passed is True else (1 if passed is False else 2)
    score = _number(entry.get("_raw_momentum_score"))
    has_score_rank = 0 if score is not None else 1
    score_desc = -score if score is not None else 0.0
    return (passed_rank, has_score_rank, score_desc, str(entry.get("sector_code") or ""))


def _unmapped_sector_context(ma20_scope: str | None) -> dict[str, Any]:
    return {
        "mapped": False,
        "sector_code": None,
        "sector_name": None,
        "sector_passed": None,
        "sector_momentum_score": None,
        "sector_momentum_rank": None,
        "sector_breadth_above_ma20_pct": None,
        "sector_is_rs_leader": False,
        "ma20_scope": ma20_scope,
    }


def _prevalidate_sector_panel(sector_panel: Any, as_of_iso: str) -> str | None:
    """Validate SectorPanel structure, date alignment, provenance types, code uniqueness and scope before evaluation."""
    if not isinstance(sector_panel, dict):
        raise ValueError("sector_panel must be a JSON object")
    panel_as_of = sector_panel.get("as_of")
    if panel_as_of != as_of_iso:
        raise ValueError(f"sector_panel as_of ({panel_as_of!r}) does not match scan as_of ({as_of_iso!r})")

    raw_sectors = sector_panel.get("sectors")
    if not isinstance(raw_sectors, list):
        raise ValueError("sector_panel.sectors must be a list")

    if "provenance" in sector_panel and sector_panel["provenance"] is not None:
        prov = sector_panel["provenance"]
        if not isinstance(prov, dict):
            raise ValueError("sector_panel.provenance must be an object")
        if "membership" in prov and prov["membership"] is not None:
            membership = prov["membership"]
            if not isinstance(membership, dict):
                raise ValueError("sector_panel.provenance.membership must be an object")
            if "snapshot_dates" in membership:
                raw_snap = membership["snapshot_dates"]
                if not isinstance(raw_snap, list) or any(not isinstance(item, str) or not item.strip() for item in raw_snap):
                    raise ValueError("sector_panel.provenance.membership.snapshot_dates must be a list of non-empty strings")

    resolved_scope = _resolve_ma20_scope(sector_panel)
    seen_codes: set[str] = set()
    for raw in raw_sectors:
        if not isinstance(raw, dict):
            continue
        if raw.get("members") is not None and not isinstance(raw.get("members"), list):
            raise ValueError(f"sector {raw.get('code')!r} members must be a list")
        raw_code = raw.get("code")
        if isinstance(raw_code, str) and raw_code.strip():
            norm_code = raw_code.strip().upper()
            if norm_code in seen_codes:
                raise ValueError(f"duplicate sector code in sector_panel: {norm_code}")
            seen_codes.add(norm_code)
            if CONCEPT_SECTOR_CODE_PATTERN.fullmatch(norm_code):
                raise ValueError(f"concept panel codes (885*/886*.TI) are not allowed in --sector-panel: {norm_code}")
            if resolved_scope == THS_INDUSTRY_L2_SCOPE and not INDUSTRY_L2_SECTOR_CODE_PATTERN.fullmatch(norm_code):
                raise ValueError(f"sector code {norm_code!r} does not match ma20_scope={THS_INDUSTRY_L2_SCOPE}")

    return resolved_scope


def _build_sector_gate_state(sector_panel: dict[str, Any], as_of_iso: str) -> dict[str, Any]:
    """Evaluate caller-provided SectorPanel once (zero external I/O) and build deterministic stock->sector context."""
    ma20_scope = _prevalidate_sector_panel(sector_panel, as_of_iso)
    raw_sector_list = sector_panel["sectors"]

    srs_report = sector_relative_strength.evaluate(sector_panel)
    srs_status = str(srs_report.get("status") or "insufficient_data")
    srs_sectors = srs_report.get("sectors") if isinstance(srs_report.get("sectors"), list) else []

    srs_by_code: dict[str, dict[str, Any]] = {}
    for row in srs_sectors:
        if not isinstance(row, dict):
            continue
        raw_code = row.get("code")
        if not isinstance(raw_code, str) or not raw_code.strip():
            continue
        norm_code = raw_code.strip().upper()
        if norm_code in srs_by_code:
            raise ValueError(f"duplicate sector code in sector evaluation report: {norm_code}")
        srs_by_code[norm_code] = row

    code_to_entries: dict[str, list[dict[str, Any]]] = {}
    for raw in raw_sector_list:
        if not isinstance(raw, dict):
            continue
        raw_code = raw.get("code")
        if not isinstance(raw_code, str) or not raw_code.strip():
            continue
        sector_code = raw_code.strip().upper()

        row = srs_by_code.get(sector_code)
        raw_name = (
            row.get("name")
            if (isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"].strip())
            else raw.get("name")
        )
        sector_name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else sector_code

        row_status = row.get("status") if isinstance(row, dict) else "insufficient_data"
        raw_passed = row.get("sector_filter_passed") if isinstance(row, dict) else None
        if row is None or row_status == "insufficient_data" or raw_passed is None:
            sector_passed: bool | None = None
        else:
            sector_passed = raw_passed is True

        metrics = row.get("metrics") if (isinstance(row, dict) and isinstance(row.get("metrics"), dict)) else {}
        raw_momentum_score = _number(metrics.get("momentum_score"))
        raw_rank = row.get("sector_momentum_rank") if isinstance(row, dict) else None
        momentum_rank = raw_rank if isinstance(raw_rank, int) and not isinstance(raw_rank, bool) else None
        breadth_obj = row.get("breadth") if (isinstance(row, dict) and isinstance(row.get("breadth"), dict)) else {}
        breadth_pct = _number(breadth_obj.get("percentage"))

        leader_codes = {
            item["code"].strip().upper()
            for item in ((row.get("selected_leaders") or []) if isinstance(row, dict) else [])
            if isinstance(item, dict) and isinstance(item.get("code"), str) and item["code"].strip()
        }
        seen_members: set[str] = set()
        for member in (raw.get("members") or []):
            if not isinstance(member, dict):
                continue
            m_code = member.get("code")
            if not isinstance(m_code, str) or not m_code.strip():
                continue
            key = m_code.strip().upper()
            if key in seen_members:
                continue
            seen_members.add(key)
            code_to_entries.setdefault(key, []).append({
                "mapped": True,
                "sector_code": sector_code,
                "sector_name": sector_name,
                "sector_passed": sector_passed,
                "sector_momentum_score": _round_metric(raw_momentum_score, 4),
                "_raw_momentum_score": raw_momentum_score,
                "sector_momentum_rank": momentum_rank,
                "sector_breadth_above_ma20_pct": _round_metric(breadth_pct, 4),
                "sector_is_rs_leader": key in leader_codes,
                "ma20_scope": ma20_scope,
            })

    stock_sector_context: dict[str, dict[str, Any]] = {}
    for code, entries in code_to_entries.items():
        best = dict(min(entries, key=_sector_choice_sort_key))
        best.pop("_raw_momentum_score", None)
        stock_sector_context[code] = best

    qualified_sector_count = sum(
        1 for row in srs_sectors if isinstance(row, dict) and row.get("sector_filter_passed") is True
    )
    summary_obj = srs_report.get("summary") if isinstance(srs_report.get("summary"), dict) else {}
    raw_total = summary_obj.get("sectors_total")
    if isinstance(raw_total, int) and not isinstance(raw_total, bool) and raw_total > 0:
        sectors_total = raw_total
    else:
        sectors_total = len(raw_sector_list)

    prov = sector_panel.get("provenance") if isinstance(sector_panel.get("provenance"), dict) else {}
    membership_prov = prov.get("membership") if isinstance(prov.get("membership"), dict) else {}
    raw_snapshot_dates = membership_prov.get("snapshot_dates")
    snapshot_dates = [
        day.strip()
        for day in (raw_snapshot_dates if isinstance(raw_snapshot_dates, list) else [])
        if isinstance(day, str) and day.strip()
    ]

    return {
        "status": srs_status,
        "as_of": as_of_iso,
        "ma20_scope": ma20_scope,
        "qualified_sector_count": qualified_sector_count,
        "sectors_total": sectors_total,
        "errors": [str(err) for err in (srs_report.get("errors") or [])][:10],
        "snapshot_dates": sorted(set(snapshot_dates)),
        "stock_sector_context": stock_sector_context,
    }


# ------------------------------------------------------------------ Optional DuckDB Batch Scanner


def _run_hithink_db(*args: str, lock_path: Path | None = None) -> dict[str, Any]:
    return run_hithink_cmd(
        *args,
        lock_path=lock_path,
        require_env_file=False,
        duckdb_timeout=DUCKDB_CMD_TIMEOUT,
    )


def _load_symbol_names(
    *,
    lock_path: Path | None = None,
    cache_dir: Path = SECTOR_CACHE_DIR,
    constituent_names: dict[str, str] | None = None,
    constituent_dates: set[str] | None = None,
    constituent_added: int | None = None,
) -> tuple[dict[str, str], list[str], list[str], list[str]]:
    """Load optional stock names from local v_symbol and cached sector constituents."""
    names: dict[str, str] = {}
    sources: list[str] = []
    warnings: list[str] = []
    cache_dates: set[str] = set()
    try:
        res = _run_hithink_db(
            "db", "query", "--sql",
            "SELECT thscode, name FROM v_symbol WHERE name IS NOT NULL AND TRIM(name) != ''",
            lock_path=lock_path,
        )
        rows = res.get("data")
        if isinstance(rows, list):
            db_count = 0
            for row in rows:
                if isinstance(row, dict):
                    code = row.get("thscode")
                    name = row.get("name")
                    if isinstance(code, str) and isinstance(name, str) and code.strip() and name.strip():
                        names[code.strip()] = name.strip()
                        db_count += 1
            if db_count > 0:
                sources.append(f"duckdb:v_symbol({db_count})")
    except (RuntimeError, OSError) as exc:
        warnings.append(f"v_symbol 名称查询失败（已降级）: {exc}")

    if constituent_names is None:
        constituent_names, _meta, cache_dates_found, cache_added = _scan_sector_cache(cache_dir)
    else:
        cache_dates_found = constituent_dates or set()
        cache_added = int(constituent_added or 0)
    cache_dates.update(cache_dates_found)
    for code, name in constituent_names.items():
        if code not in names:
            names[code] = name
    if cache_added > 0:
        sources.append(f"cache:sector-universe({cache_added})")
    return names, sources, sorted(cache_dates), warnings


def _catalog_labels(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError, TypeError):
        return {}
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        return {}
    labels: dict[str, str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        code = item.get("thscode") or item.get("index_code")
        name = item.get("name")
        if isinstance(code, str) and isinstance(name, str) and code.strip() and name.strip():
            labels[code.strip().upper()] = name.strip()
    return labels


def _scan_sector_cache(cache_dir: Path) -> tuple[dict[str, str], dict[str, dict[str, Any]], set[str], int]:
    """One pass over catalog + constituents. Names stay display-cased; meta keys are uppercased."""
    names: dict[str, str] = {}
    meta: dict[str, dict[str, Any]] = {}
    cache_dates: set[str] = set()
    added = 0
    if not cache_dir.is_dir():
        return names, meta, cache_dates, added
    industries = _catalog_labels(cache_dir / "catalog_industry.json")
    concepts = _catalog_labels(cache_dir / "catalog_cn_concept.json")
    for path in sorted(cache_dir.glob("constituents_*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        fetched_at = payload.get("fetched_at")
        if isinstance(fetched_at, str) and len(fetched_at) >= 10:
            cache_dates.add(fetched_at[:10])
        index_code = str(payload.get("index_code") or "").strip().upper()
        industry = industries.get(index_code)
        concept = None if industry else concepts.get(index_code)
        items = payload.get("items")
        if not isinstance(items, list):
            continue
        if concept and (is_noise_concept_name(concept) or len(items) > MAX_CONCEPT_CONSTITUENTS):
            concept = None
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_code = item.get("code")
            raw_name = item.get("name")
            if not isinstance(raw_code, str) or not raw_code.strip():
                continue
            code = raw_code.strip()
            key = code.upper()
            if isinstance(raw_name, str) and raw_name.strip() and code not in names:
                names[code] = raw_name.strip()
                added += 1
            slot = meta.setdefault(key, {"industry": None, "concepts": []})
            if industry and not slot["industry"]:
                slot["industry"] = industry
            if concept and concept not in slot["concepts"]:
                slot["concepts"].append(concept)
    return names, meta, cache_dates, added


def _is_st_name(name: str | None) -> bool:
    if not name:
        return False
    normalized = unicodedata.normalize("NFKC", name.strip())
    return bool(ST_NAME_PATTERN.search(normalized))


def _parse_codes(raw_codes: str | None) -> list[str] | None:
    if raw_codes is None or not raw_codes.strip():
        return None
    parsed: list[str] = []
    seen: set[str] = set()
    for part in raw_codes.split(","):
        code = part.strip().upper()
        if not code:
            continue
        if not CODE_PATTERN.fullmatch(code):
            raise ValueError(f"invalid stock code format: {code!r} (expected e.g. 002268.SZ)")
        if code not in seen:
            seen.add(code)
            parsed.append(code)
    if not parsed:
        raise ValueError("--codes provided but no valid stock codes found")
    return parsed


def _parse_csv_float(raw: Any) -> float | None:
    if raw in (None, ""):
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _candidate_sort_key(cand: dict[str, Any], *, ignore_sector_rank: bool = False) -> tuple[Any, ...]:
    sector_ctx = cand.get("sector_context")
    if not ignore_sector_rank and isinstance(sector_ctx, dict):
        if sector_ctx.get("sector_passed") is True:
            sector_rank = 0
        elif sector_ctx.get("mapped") is True:
            sector_rank = 1
        else:
            sector_rank = 2
    else:
        sector_rank = 0
    metrics = cand.get("metrics") if isinstance(cand.get("metrics"), dict) else {}
    stage_rank = 0 if metrics.get("stage_tag") == "early_stage" else 1
    non_chasing_rank = 0 if metrics.get("strict_non_chasing") is True else 1
    bias = _number(metrics.get("ma5_bias_pct"))
    bias_val = bias if bias is not None else 9999.0
    vr = _number(metrics.get("max_vol_ratio_5d"))
    vr_val = vr if vr is not None else 0.0
    return (sector_rank, non_chasing_rank, stage_rank, bias_val, -vr_val, str(cand.get("code") or ""))


def _theme_labels(meta: dict[str, Any] | None) -> tuple[str | None, list[str]]:
    if not isinstance(meta, dict):
        return None, []
    industry = meta.get("industry")
    industry_name = industry.strip() if isinstance(industry, str) and industry.strip() else None
    concepts: list[str] = []
    single = meta.get("concept")
    if isinstance(single, str) and single.strip():
        concepts.append(single.strip())
    many = meta.get("concepts")
    if isinstance(many, list):
        concepts.extend(item.strip() for item in many if isinstance(item, str) and item.strip())
    return industry_name, list(dict.fromkeys(concepts))


def _merge_sector_slot(base: dict[str, Any] | None, overlay: dict[str, Any]) -> dict[str, Any]:
    """Field-level merge. A non-empty industry replaces; concepts are an ordered union."""
    industry, concepts = _theme_labels(base)
    overlay_industry, overlay_concepts = _theme_labels(overlay)
    return {
        "industry": overlay_industry or industry,
        "concepts": list(dict.fromkeys([*concepts, *overlay_concepts])),
    }


def _unwrap_sector_map(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    if isinstance(raw.get("codes"), dict):
        return raw["codes"]
    return raw


def _load_sector_meta(
    cache_dir: Path,
    explicit: dict[str, Any] | None = None,
    catalog_meta: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Read-only code→industry/concept map. Catalog constituents first, then optional overlays."""
    if catalog_meta is None:
        _names, catalog_meta, _dates, _added = _scan_sector_cache(cache_dir)
    merged: dict[str, dict[str, Any]] = {
        code: {"industry": slot.get("industry"), "concepts": list(slot.get("concepts") or [])}
        for code, slot in catalog_meta.items()
        if isinstance(slot, dict)
    }
    path = cache_dir / "code_sector_map.json"
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeError):
            raw = None
        entries = _unwrap_sector_map(raw)
        if entries is not None:
            for code, meta in entries.items():
                if isinstance(code, str) and isinstance(meta, dict):
                    key = code.strip().upper()
                    merged[key] = _merge_sector_slot(merged.get(key), meta)
    explicit_entries = _unwrap_sector_map(explicit)
    if explicit_entries is not None:
        for code, meta in explicit_entries.items():
            if isinstance(code, str) and isinstance(meta, dict):
                key = code.strip().upper()
                merged[key] = _merge_sector_slot(merged.get(key), meta)
    return merged


def summarize_clusters(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Count eligible hits by industry and concept. No labels → empty summary."""
    empty = {
        "cluster_meta_available": False,
        "cluster_summary": {"industries": [], "concepts": []},
    }
    ignored_status = {
        "excluded_st",
        "excluded_min_turnover",
        "excluded_missing_turnover",
        "insufficient_data",
        "invalid_input",
    }
    usable = []
    for row in rows:
        if row.get("status") in ignored_status:
            continue
        industry, concepts = _theme_labels(row)
        if industry or concepts:
            usable.append((row, industry, concepts))
    if not usable:
        return empty

    def _touch(bucket: dict[str, dict[str, int]], label: str, *, eligible: bool, fresh: bool, early: bool) -> None:
        rec = bucket.setdefault(label, {"sample": 0, "eligible": 0, "fresh": 0, "early": 0})
        rec["sample"] += 1
        if eligible:
            rec["eligible"] += 1
            if fresh:
                rec["fresh"] += 1
            if early:
                rec["early"] += 1

    industries: dict[str, dict[str, int]] = {}
    concepts_bucket: dict[str, dict[str, int]] = {}
    for row, industry, concepts in usable:
        status = row.get("status")
        eligible = status in {"eligible", "excluded_repeat", "excluded_sector_gate", "excluded_sector_unmapped"}
        fresh = status in {"eligible", "excluded_sector_gate", "excluded_sector_unmapped"}
        early = eligible and row.get("stage_tag") == "early_stage"
        if industry:
            _touch(industries, industry, eligible=eligible, fresh=fresh, early=early)
        for concept in concepts:
            _touch(concepts_bucket, concept, eligible=eligible, fresh=fresh, early=early)

    def _pack(bucket: dict[str, dict[str, int]], kind: str) -> list[dict[str, Any]]:
        items = []
        for name, rec in bucket.items():
            sample = rec["sample"]
            items.append({
                "name": name,
                "kind": kind,
                "eligible_count": rec["eligible"],
                "fresh_eligible_count": rec["fresh"],
                "sample_count": sample,
                "eligible_share": round(rec["eligible"] / sample, 4) if sample else 0.0,
                "early_stage_count": rec["early"],
            })
        items = [item for item in items if item["eligible_count"] > 0]
        if kind == "concept":
            items.sort(
                key=lambda item: (
                    0 if item["eligible_count"] >= 3 else 1,
                    -item["eligible_share"],
                    -item["early_stage_count"],
                    -item["eligible_count"],
                    item["name"],
                )
            )
        else:
            items.sort(key=lambda item: (-item["eligible_count"], -item["early_stage_count"], item["name"]))
        return items[:CLUSTER_TOP_N]

    return {
        "cluster_meta_available": True,
        "cluster_summary": {
            "industries": _pack(industries, "industry"),
            "concepts": _pack(concepts_bucket, "concept"),
        },
    }


def scan_duckdb(
    as_of: str,
    *,
    exclude_st: bool = False,
    max_ma5_bias: float | None = None,
    min_turnover_yuan: float | None = None,
    codes: list[str] | None = None,
    quiet_days: int | None = None,
    sector_panel: dict[str, Any] | None = None,
    sector_gate_mode: str = "tag",
    lock_path: Path | None = None,
    cache_dir: Path = SECTOR_CACHE_DIR,
    sector_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only batch scan over local DuckDB v_daily_qfq via ~/.cache/hithink-finance-db.lock."""
    as_of_date = _as_date(as_of)
    if as_of_date is None:
        raise ValueError("as_of must be YYYY-MM-DD")
    if max_ma5_bias is not None and (_number(max_ma5_bias) is None or float(max_ma5_bias) < 0):
        raise ValueError("max_ma5_bias must be a non-negative finite number")
    if min_turnover_yuan is not None and (_number(min_turnover_yuan) is None or float(min_turnover_yuan) < 0):
        raise ValueError("min_turnover_yuan must be a non-negative finite number")
    if codes is not None:
        if len(codes) == 0:
            raise ValueError("codes must not be empty")
        if any(not isinstance(c, str) or not CODE_PATTERN.fullmatch(c) for c in codes):
            raise ValueError("all codes must match NNNNNN.(SH|SZ|BJ)")
    _validate_quiet_days(quiet_days)
    _validate_sector_gate_mode(sector_gate_mode)

    as_of_iso = as_of_date.isoformat()
    if sector_panel is not None:
        _prevalidate_sector_panel(sector_panel, as_of_iso)

    check_sql = (
        "SELECT MAX(date) AS latest_date, "
        f"SUM(CASE WHEN date = DATE '{as_of_iso}' THEN 1 ELSE 0 END) AS as_of_rows "
        f"FROM v_daily_qfq WHERE date <= DATE '{as_of_iso}'"
    )
    check_res = _run_hithink_db("db", "query", "--sql", check_sql, lock_path=lock_path)
    check_rows = check_res.get("data")
    first_row = check_rows[0] if isinstance(check_rows, list) and check_rows and isinstance(check_rows[0], dict) else {}
    raw_latest = first_row.get("latest_date")
    latest_on_or_before = str(raw_latest).strip()[:10] if raw_latest not in (None, "") else ""
    raw_as_of_rows = first_row.get("as_of_rows")
    try:
        as_of_rows = int(raw_as_of_rows) if raw_as_of_rows is not None else None
    except (TypeError, ValueError):
        as_of_rows = None
    if latest_on_or_before != as_of_iso:
        raise RuntimeError(
            f"local v_daily_qfq has no bars on {as_of_iso} (latest on/before {as_of_iso}: {latest_on_or_before or 'none'}). "
            f"If {as_of_iso} is a completed trading session, sync with `{QFQ_SYNC_CMD}` and verify via `{QFQ_CHECK_CMD}`."
        )

    sector_gate_state = _build_sector_gate_state(sector_panel, as_of_iso) if sector_panel is not None else None

    effective_lookback_days = (
        LOOKBACK_CALENDAR_DAYS
        if quiet_days is None
        else max(LOOKBACK_CALENDAR_DAYS, LOOKBACK_CALENDAR_DAYS + quiet_days * 2)
    )
    start_iso = (as_of_date - dt.timedelta(days=effective_lookback_days)).isoformat()
    market_dates: list[str] | None = None
    if quiet_days is not None:
        # Query full-market trading sessions independently so --codes never collapses market_dates onto a suspended subset.
        dates_sql = (
            "SELECT DISTINCT date FROM v_daily_qfq "
            f"WHERE date >= DATE '{start_iso}' AND date <= DATE '{as_of_iso}' ORDER BY date"
        )
        dates_res = _run_hithink_db("db", "query", "--sql", dates_sql, lock_path=lock_path)
        raw_date_rows = dates_res.get("data")
        date_set = {
            str(row.get("date")).strip()[:10]
            for row in (raw_date_rows if isinstance(raw_date_rows, list) else [])
            if isinstance(row, dict) and row.get("date") not in (None, "")
        }
        market_dates = sorted(d for d in date_set if d <= as_of_iso and _as_date(d) is not None)
        if not market_dates:
            raise RuntimeError(f"local v_daily_qfq returned no trading dates in {start_iso}..{as_of_iso}")

    # Do NOT drop null/non-positive OHLCV rows in SQL; keep every dated row so evaluate() fails closed without shifting windows.
    where_parts = [
        f"date >= DATE '{start_iso}'",
        f"date <= DATE '{as_of_iso}'",
    ]
    if codes is not None:
        in_list = ",".join(f"'{c}'" for c in codes)
        where_parts.append(f"thscode IN ({in_list})")

    export_sql = (
        "SELECT thscode, date, open, high, low, close, volume, amount FROM v_daily_qfq "
        f"WHERE {' AND '.join(where_parts)} ORDER BY thscode, date"
    )

    constituent_names, catalog_meta, cache_dates_found, cache_added = _scan_sector_cache(cache_dir)
    names_map, name_sources, cache_dates, name_warnings = _load_symbol_names(
        lock_path=lock_path,
        cache_dir=cache_dir,
        constituent_names=constituent_names,
        constituent_dates=cache_dates_found,
        constituent_added=cache_added,
    )
    resolved_sector_meta = _load_sector_meta(cache_dir, sector_meta, catalog_meta=catalog_meta)

    candidates: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {
        "eligible": 0,
        "no_match": 0,
        "invalidated": 0,
        "insufficient_data": 0,
        "invalid_input": 0,
    }
    total_scanned = 0
    excluded_st_count = 0
    st_unverified_missing_name_count = 0
    excluded_min_turnover_count = 0
    excluded_missing_turnover_count = 0
    excluded_max_ma5_bias_count = 0
    raw_eligible_count = 0
    excluded_repeat_count = 0
    quiet_window_incomplete_count = 0
    excluded_sector_gate_count = 0
    excluded_sector_unmapped_count = 0
    candidates_before_gate = 0
    candidates_in_qualified_sectors = 0
    candidates_outside_qualified_sectors = 0
    unmapped_candidates = 0
    rows_exported = 0
    seen_codes: set[str] = set()
    per_code_results: list[dict[str, Any]] = []
    cluster_rows: list[dict[str, Any]] = []

    def _remember(code: str, status: str, stage_tag: str | None = None) -> None:
        industry, concepts = _theme_labels(resolved_sector_meta.get(code.strip().upper()))
        cluster_rows.append({
            "code": code,
            "status": status,
            "stage_tag": stage_tag,
            "industry": industry,
            "concepts": concepts,
        })

    def _process_stock(code: str, stock_bars: list[dict[str, Any]]) -> None:
        nonlocal total_scanned, excluded_st_count, st_unverified_missing_name_count
        nonlocal excluded_min_turnover_count, excluded_missing_turnover_count, excluded_max_ma5_bias_count
        nonlocal raw_eligible_count, excluded_repeat_count, quiet_window_incomplete_count
        nonlocal excluded_sector_gate_count, excluded_sector_unmapped_count
        nonlocal candidates_before_gate, candidates_in_qualified_sectors
        nonlocal candidates_outside_qualified_sectors, unmapped_candidates

        total_scanned += 1
        seen_codes.add(code)
        known_name = names_map.get(code)
        display_name = known_name or code

        if exclude_st:
            if known_name is None:
                st_unverified_missing_name_count += 1
            elif _is_st_name(known_name):
                excluded_st_count += 1
                if codes is not None:
                    per_code_results.append({
                        "code": code,
                        "name": display_name,
                        "status": "excluded_st",
                        "reason": f"名称命中 ST/退市规则 ({known_name})",
                    })
                return

        # Only evaluate turnover filter when as_of bar exists; suspended/missing-as_of stocks must fall through to insufficient_data.
        has_as_of_bar = bool(stock_bars and stock_bars[-1]["date"] == as_of_iso)
        if min_turnover_yuan is not None and has_as_of_bar:
            t_amount = stock_bars[-1].get("amount")
            if t_amount is None:
                excluded_missing_turnover_count += 1
                if codes is not None:
                    per_code_results.append({
                        "code": code,
                        "name": display_name,
                        "status": "excluded_missing_turnover",
                        "reason": "as_of 当日成交额缺失",
                    })
                return
            if isinstance(t_amount, (int, float)) and not isinstance(t_amount, bool) and t_amount < min_turnover_yuan:
                excluded_min_turnover_count += 1
                if codes is not None:
                    per_code_results.append({
                        "code": code,
                        "name": display_name,
                        "status": "excluded_min_turnover",
                        "reason": f"as_of 当日成交额 {t_amount:.2f} 低于门槛 {min_turnover_yuan:.2f}",
                    })
                return

        payload = {
            "code": code,
            "name": display_name,
            "as_of": as_of_iso,
            "adjust": "forward",
            "bars": stock_bars,
            "provenance": [{"source": "duckdb:v_daily_qfq"}],
        }
        res = evaluate(payload)
        if max_ma5_bias is not None:
            before_eligible = res["status"] == "eligible"
            res = apply_ma5_bias_filter(res, max_ma5_bias)
            if before_eligible and res["status"] != "eligible":
                excluded_max_ma5_bias_count += 1

        st = res["status"]
        metrics = res.get("metrics") if isinstance(res.get("metrics"), dict) else {}
        stage_tag = metrics["stage_tag"] if isinstance(metrics.get("stage_tag"), str) else None

        if st != "eligible":
            status_counts[st] = status_counts.get(st, 0) + 1
            if codes is not None:
                per_code_results.append(res)
            _remember(code, st, stage_tag)
            return

        raw_eligible_count += 1

        if quiet_days is not None:
            is_quiet, prior_dates = check_prior_quiet_window(
                payload,
                quiet_days,
                max_ma5_bias=max_ma5_bias,
                min_turnover_yuan=min_turnover_yuan,
                market_dates=market_dates,
                stop_on_first=(codes is None),
            )
            if not is_quiet:
                excluded_repeat_count += 1
                status_counts["excluded_repeat"] = status_counts.get("excluded_repeat", 0) + 1
                if codes is not None:
                    per_code_results.append({
                        "code": code,
                        "name": display_name,
                        "status": "excluded_repeat",
                        "raw_status": "eligible",
                        "prior_eligible_dates": prior_dates,
                        "reason": f"前 {quiet_days} 个市场交易日内已触发 eligible ({', '.join(prior_dates)})",
                        "metrics": metrics,
                    })
                _remember(code, "excluded_repeat", stage_tag)
                return

        sector_ctx: dict[str, Any] | None = None
        if sector_gate_state is not None:
            raw_ctx = sector_gate_state["stock_sector_context"].get(code.upper())
            sector_ctx = dict(raw_ctx) if raw_ctx is not None else _unmapped_sector_context(sector_gate_state["ma20_scope"])
            candidates_before_gate += 1
            if not sector_ctx["mapped"]:
                unmapped_candidates += 1
            elif sector_ctx["sector_passed"] is True:
                candidates_in_qualified_sectors += 1
            else:
                candidates_outside_qualified_sectors += 1

            if sector_gate_mode == "filter":
                gate_ok = (
                    sector_gate_state["status"] != "insufficient_data"
                    and sector_ctx["mapped"] is True
                    and sector_ctx["sector_passed"] is True
                )
                if not gate_ok:
                    if sector_gate_state["status"] == "insufficient_data":
                        eval_status = "excluded_sector_gate"
                        excluded_sector_gate_count += 1
                        gate_reason = "SectorPanel 评估为 insufficient_data，filter 模式 fail-closed 挡出"
                    elif not sector_ctx["mapped"]:
                        eval_status = "excluded_sector_unmapped"
                        excluded_sector_unmapped_count += 1
                        gate_reason = "未映射至 SectorPanel 任一行业成分，filter 模式挡出"
                    elif sector_ctx["sector_passed"] is None:
                        eval_status = "excluded_sector_gate"
                        excluded_sector_gate_count += 1
                        gate_reason = f"所属主行业 {sector_ctx['sector_name']}({sector_ctx['sector_code']}) 自身覆盖不足（未评估），filter 模式挡出"
                    else:
                        eval_status = "excluded_sector_gate"
                        excluded_sector_gate_count += 1
                        gate_reason = f"所属主行业 {sector_ctx['sector_name']}({sector_ctx['sector_code']}) 未通过板块相对强度门禁"
                    status_counts[eval_status] = status_counts.get(eval_status, 0) + 1
                    if codes is not None:
                        per_code_results.append({
                            "code": code,
                            "name": display_name,
                            "status": eval_status,
                            "raw_status": "eligible",
                            "sector_context": dict(sector_ctx),
                            "reason": gate_reason,
                            "metrics": metrics,
                        })
                    _remember(code, eval_status, stage_tag)
                    return

        if quiet_days is not None:
            bars_used = (res.get("coverage") or {}).get("bars_used")
            if isinstance(bars_used, int) and bars_used - MIN_BARS < quiet_days:
                quiet_window_incomplete_count += 1

        status_counts["eligible"] = status_counts.get("eligible", 0) + 1
        if codes is not None:
            per_code_results.append({**res, "sector_context": dict(sector_ctx)} if sector_ctx is not None else res)
        _remember(code, "eligible", stage_tag)
        if res["candidates"]:
            cand = dict(res["candidates"][0])
            cand["name_known"] = known_name is not None
            if sector_ctx is not None:
                cand["sector_context"] = dict(sector_ctx)
            candidates.append(cand)

    with tempfile.TemporaryDirectory(prefix="rsba-scan-") as tmp_dir:
        csv_path = Path(tmp_dir) / "qfq_bars.csv"
        _run_hithink_db(
            "db", "export",
            "--sql", export_sql,
            "--output", str(csv_path),
            "--file-format", "csv",
            lock_path=lock_path,
        )
        current_code: str | None = None
        current_bars: list[dict[str, Any]] = []
        with csv_path.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                code = (row.get("thscode") or "").strip()
                day = (row.get("date") or "").strip()[:10]
                if not code or not day or day > as_of_iso:
                    continue
                rows_exported += 1
                if current_code is not None and code != current_code:
                    _process_stock(current_code, current_bars)
                    current_bars = []
                current_code = code
                current_bars.append({
                    "date": day,
                    "open": _parse_csv_float(row.get("open")),
                    "high": _parse_csv_float(row.get("high")),
                    "low": _parse_csv_float(row.get("low")),
                    "close": _parse_csv_float(row.get("close")),
                    "volume": _parse_csv_float(row.get("volume")),
                    "amount": _parse_csv_float(row.get("amount")),
                })
        if current_code is not None:
            _process_stock(current_code, current_bars)

    missing_codes: list[str] = []
    if codes is not None:
        missing_codes = [c for c in codes if c not in seen_codes]
        for code in missing_codes:
            per_code_results.append({
                "code": code,
                "name": names_map.get(code) or code,
                "status": "missing_in_duckdb",
                "reason": f"本地 v_daily_qfq 在 {start_iso}..{as_of_iso} 窗口内无该标的数据",
            })

    ignore_sector_rank = sector_gate_state is not None and sector_gate_state["status"] == "insufficient_data"
    candidates.sort(key=lambda c: _candidate_sort_key(c, ignore_sector_rank=ignore_sector_rank))
    early_stage_count = sum(1 for c in candidates if c["metrics"].get("stage_tag") == "early_stage")
    accelerating_count = sum(1 for c in candidates if c["metrics"].get("stage_tag") == "accelerating")
    strict_non_chasing_count = sum(1 for c in candidates if c["metrics"].get("strict_non_chasing") is True)

    uncertainties = [
        "本策略为纯K线研究启发式初筛，尚未做样本外正期望回测，不构成买卖建议。",
        "本地 DuckDB v_daily_qfq 仅含当前在市股票、不含历史退市股；对历史日期扫描存在幸存者偏差。",
    ]
    uncertainties.extend(name_warnings)
    if exclude_st:
        uncertainties.append(
            "已启用 --exclude-st：股票简称来自当前态 v_symbol / 本地缓存，并非 as_of 历史时点 ST 状态；"
            "对历史日期复盘存在 Point-in-Time 前视偏差。"
        )
        if st_unverified_missing_name_count > 0:
            uncertainties.append(
                f"有 {st_unverified_missing_name_count} 只标的缺少股票简称（v_symbol/本地缓存未覆盖），"
                "这些标的未被排除，须在研究复核层人工核验是否为 ST/退市风险股。"
            )
        if not name_sources:
            uncertainties.append("本地 v_symbol 与 sector-universe 缓存均未提供股票简称，--exclude-st 无法核验任何标的。")

    if quiet_days is not None and quiet_window_incomplete_count > 0:
        uncertainties.append(
            f"有 {quiet_window_incomplete_count} 只放行候选的历史有效 K 线不足以覆盖完整 quiet_days={quiet_days} 前置静默窗口。"
        )

    if sector_gate_state is not None:
        uncertainties.append("板块联动基于当期 SectorPanel，仅作盘后前瞻研究过滤，不构成无前视历史回测证明。")
        err_note = f"（错误摘要：{'; '.join(sector_gate_state['errors'][:3])}）" if sector_gate_state["errors"] else ""
        if sector_gate_state["status"] == "insufficient_data":
            uncertainties.append(
                f"SectorPanel 评估结果为 insufficient_data{err_note}；"
                + ("filter 模式已 fail-closed 清空候选池并返回 insufficient_data。" if sector_gate_mode == "filter" else "tag 模式下板块门禁标签均未通过。")
            )
        elif sector_gate_state["status"] == "partial":
            snap_note = f"（membership snapshot_dates: {', '.join(sector_gate_state['snapshot_dates'])}）" if sector_gate_state["snapshot_dates"] else ""
            uncertainties.append(f"SectorPanel 存在部分行业覆盖不足或快照日期滞后（status=partial）{snap_note}{err_note}，板块联动结果仅反映有效子集。")

    if total_scanned == 0:
        report_status = "insufficient_data"
    elif sector_gate_state is not None and sector_gate_mode == "filter" and sector_gate_state["status"] == "insufficient_data":
        report_status = "insufficient_data"
    elif candidates:
        report_status = "eligible"
    else:
        report_status = "no_match"

    if sector_gate_state is not None:
        sector_gate_block: dict[str, Any] = {
            "enabled": True,
            "mode": sector_gate_mode,
            "as_of": sector_gate_state["as_of"],
            "ma20_scope": sector_gate_state["ma20_scope"],
            "status": sector_gate_state["status"],
            "qualified_sector_count": sector_gate_state["qualified_sector_count"],
            "sectors_total": sector_gate_state["sectors_total"],
            "candidates_before_gate": candidates_before_gate,
            "candidates_after_gate": len(candidates),
            "candidates_in_qualified_sectors": candidates_in_qualified_sectors,
            "candidates_outside_qualified_sectors": candidates_outside_qualified_sectors,
            "unmapped_candidates": unmapped_candidates,
            "errors": sector_gate_state["errors"],
        }
    else:
        sector_gate_block = {
            "enabled": False,
            "mode": None,
            "as_of": None,
            "ma20_scope": None,
            "status": "disabled",
            "qualified_sector_count": None,
            "sectors_total": None,
            "candidates_before_gate": None,
            "candidates_after_gate": None,
            "candidates_in_qualified_sectors": None,
            "candidates_outside_qualified_sectors": None,
            "unmapped_candidates": None,
            "errors": [],
        }

    report: dict[str, Any] = {
        "report_type": "BatchScanReport",
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "as_of": as_of_iso,
        "signal_as_of": as_of_iso,
        "data_cutoff": as_of_iso,
        "status": report_status,
        "filters": {
            "exclude_st": exclude_st,
            "max_ma5_bias": max_ma5_bias,
            "min_turnover_yuan": min_turnover_yuan,
            "codes": codes,
            "quiet_days": quiet_days,
            "sector_panel_as_of": sector_gate_state["as_of"] if sector_gate_state is not None else None,
            "sector_gate_mode": sector_gate_mode if sector_gate_state is not None else None,
        },
        "summary": {
            "total_scanned": total_scanned,
            "raw_eligible_count": raw_eligible_count,
            "eligible_count": len(candidates),
            "excluded_repeat_count": excluded_repeat_count,
            "quiet_window_incomplete_count": quiet_window_incomplete_count,
            "excluded_sector_gate_count": excluded_sector_gate_count,
            "excluded_sector_unmapped_count": excluded_sector_unmapped_count,
            "sector_unmapped_count": unmapped_candidates,
            "early_stage_count": early_stage_count,
            "accelerating_count": accelerating_count,
            "strict_non_chasing_count": strict_non_chasing_count,
            "status_counts": status_counts,
            "excluded_st_count": excluded_st_count,
            "st_unverified_missing_name_count": st_unverified_missing_name_count,
            "excluded_min_turnover_count": excluded_min_turnover_count,
            "excluded_missing_turnover_count": excluded_missing_turnover_count,
            "excluded_max_ma5_bias_count": excluded_max_ma5_bias_count,
            "missing_codes_count": len(missing_codes),
        },
        "sector_gate": sector_gate_block,
        "candidates": candidates,
        "coverage": {
            "requested_as_of": as_of_iso,
            "latest_bar_date_on_or_before": latest_on_or_before,
            "as_of_rows_in_duckdb": as_of_rows,
            "lookback_calendar_days": effective_lookback_days,
            "rows_exported": rows_exported,
            "total_symbols_scanned": total_scanned,
            "missing_codes": missing_codes,
            "name_sources": name_sources,
            "name_cache_fetched_dates": cache_dates,
            "sufficient": report_status != "insufficient_data" and total_scanned > 0 and len(missing_codes) == 0,
        },
        "limitations": [
            "本策略为纯前复权日线K线研究启发式初筛，尚未做样本外正期望回测，不生成买卖指令。",
            "批量扫描严格通过 ~/.cache/hithink-finance-db.lock 串行只读读取 v_daily_qfq，不修改数据库。",
            "本地 DuckDB v_daily_qfq 不含历史退市股，历史截面复盘存在幸存者偏差。",
        ],
        "provenance": [
            {"adjust": "forward", "source": "duckdb:v_daily_qfq", "lock_path": str(resolve_duckdb_lock_path(lock_path))}
        ],
        "uncertainties": uncertainties,
    }
    if codes is not None:
        report["evaluations"] = per_code_results
    cluster = summarize_clusters(cluster_rows)
    report["cluster_summary"] = cluster["cluster_summary"]
    report["cluster_meta_available"] = cluster["cluster_meta_available"]
    return report


# ------------------------------------------------------------------ Self-test & CLI


def _make_synthetic_uptrend(count: int = 70, *, step: float = 0.008, thrust_day_offset: int = 0) -> list[dict[str, Any]]:
    start = dt.date(2026, 1, 1)
    bars: list[dict[str, Any]] = []
    close = 10.0
    for idx in range(count):
        close = close * (1.0 + step)
        open_ = close * 0.994
        high = close * 1.008
        low = open_ * 0.992
        vol = 1_000_000.0
        if idx == count - 1 - thrust_day_offset:
            vol = 1_800_000.0
        bars.append({
            "date": (start + dt.timedelta(days=idx)).isoformat(),
            "open": round(open_, 4),
            "high": round(high, 4),
            "low": round(low, 4),
            "close": round(close, 4),
            "volume": vol,
            "amount": round(close * vol, 2),
        })
    return bars


def self_test() -> None:
    bars = _make_synthetic_uptrend(70, step=0.008, thrust_day_offset=1)
    as_of = bars[-1]["date"]
    payload = {
        "code": "TEST01.SZ",
        "name": "合成多头正例",
        "as_of": as_of,
        "adjust": "forward",
        "bars": bars,
    }
    pos = evaluate(payload)
    assert pos["status"] == "eligible", pos
    assert pos["strict_match"] is True
    assert pos["technical_score"] == 100
    assert pos["metrics"]["stage_tag"] == "early_stage"
    assert pos["metrics"]["strict_non_chasing"] is True
    assert pos["metrics"]["ma60_status"] == "full_bull_rising"
    assert len(pos["candidates"]) == 1

    # Anti-lookahead: future bars must be excluded without changing output metrics/conditions.
    future_bar = {
        "date": (dt.date.fromisoformat(as_of) + dt.timedelta(days=1)).isoformat(),
        "open": 500.0, "high": 600.0, "low": 400.0, "close": 550.0, "volume": 9e9,
    }
    pos_with_future = evaluate({**payload, "bars": [*bars, future_bar]})
    assert pos_with_future["status"] == "eligible"
    assert pos_with_future["coverage"]["future_bars_excluded"] == 1
    assert pos_with_future["conditions"] == pos["conditions"]
    assert pos_with_future["metrics"]["close"] == pos["metrics"]["close"]

    # Negative: no volume thrust (quiet grind up).
    quiet_bars = [{**b, "volume": 1_000_000.0} for b in bars]
    quiet = evaluate({**payload, "bars": quiet_bars})
    assert quiet["status"] == "no_match", quiet
    assert quiet["conditions"]["volume_thrust_5d"] is False

    # Invalidated: prior day in bull alignment, signal day breaks below MA20.
    broken_bars = [dict(b) for b in bars]
    t_ma20_approx = _sma(bars, len(bars) - 2, 20)
    broken_bars[-1].update({
        "open": broken_bars[-2]["close"],
        "high": broken_bars[-2]["close"],
        "low": round(t_ma20_approx * 0.90, 4),
        "close": round(t_ma20_approx * 0.92, 4),
        "volume": 2_500_000.0,
    })
    inv = evaluate({**payload, "bars": broken_bars})
    assert inv["status"] == "invalidated", inv
    assert inv["invalidation"]["detected"] is True

    # Insufficient data (< 40 bars).
    short = evaluate({**payload, "bars": bars[-30:]})
    assert short["status"] == "insufficient_data", short


def main() -> int:
    parser = argparse.ArgumentParser(description="评估右侧多头并进（right-side-bull-alignment-v1）形态")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--input", metavar="JSON", help="单股前复权 OHLCV JSON 文件；使用 - 从 stdin 读取")
    mode.add_argument("--as-of", metavar="YYYY-MM-DD", help="批量扫描模式：经文件锁串行只读扫描本地 DuckDB v_daily_qfq")
    mode.add_argument("--self-test", action="store_true", help="运行内置合成样本自检")

    parser.add_argument(
        "--max-ma5-bias",
        type=float,
        default=None,
        help="可选防高潮硬上限（%%）；默认不硬剔除主池，仅以 strict_non_chasing (<=8.0%%) 标记",
    )
    parser.add_argument(
        "--exclude-st",
        action="store_true",
        help="仅批量模式（--as-of）：尝试排除名称含 ST/退 的标的（无简称标的不会静默假装已过滤）",
    )
    parser.add_argument(
        "--min-turnover-yuan",
        type=float,
        default=None,
        help="仅批量模式（--as-of）：T日最低成交额（元）；默认关闭以保持纯K线行为",
    )
    parser.add_argument(
        "--codes",
        default=None,
        help="仅批量模式（--as-of）：逗号分隔的证券代码子集（如 002268.SZ,300017.SZ）",
    )
    parser.add_argument("--output", type=Path, default=None, help="可选：将 JSON 报告写入指定文件")
    parser.add_argument(
        "--sector-map",
        type=Path,
        default=None,
        help="可选只读 JSON：代码到 industry/concepts 的映射，用于 cluster_summary",
    )
    parser.add_argument(
        "--quiet-days",
        type=int,
        default=None,
        help="可选：前置静默窗口交易日数（1..60）；启用后按市场交易日识别并剔除重复触发（--input 模式仅外层标注）",
    )
    parser.add_argument(
        "--sector-panel",
        type=Path,
        default=None,
        help="仅批量模式（--as-of）：同日 SectorPanel JSON，复用 sector_relative_strength 做盘后前瞻联动",
    )
    parser.add_argument(
        "--sector-gate-mode",
        choices=SECTOR_GATE_MODES,
        default=None,
        help="仅与 --sector-panel 联用：tag（默认，保留全部并置顶强板块）或 filter（硬筛强板块）",
    )

    args = parser.parse_args()
    if args.self_test:
        if any((
            args.exclude_st,
            args.min_turnover_yuan is not None,
            args.codes is not None,
            args.max_ma5_bias is not None,
            args.sector_map is not None,
            args.quiet_days is not None,
            args.sector_panel is not None,
            args.sector_gate_mode is not None,
        )):
            parser.error("--self-test cannot be combined with scan/filter options")
        self_test()
        print("self-test: ok (eligible + anti-lookahead + no-match + invalidated + insufficient-data)")
        return 0

    if args.sector_gate_mode is not None and args.sector_panel is None:
        parser.error("--sector-gate-mode requires --sector-panel")

    if args.input is not None and any((
        args.exclude_st,
        args.min_turnover_yuan is not None,
        args.codes is not None,
        args.sector_map is not None,
        args.sector_panel is not None,
        args.sector_gate_mode is not None,
    )):
        parser.error(
            "--exclude-st, --min-turnover-yuan, --codes, --sector-map, --sector-panel, and --sector-gate-mode are only valid with --as-of"
        )

    try:
        if args.input is not None:
            text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
            payload = json.loads(text)
            result = evaluate(payload)
            result = apply_ma5_bias_filter(result, args.max_ma5_bias)
            result = apply_quiet_window_overlay(payload, result, args.quiet_days, max_ma5_bias=args.max_ma5_bias)
        else:
            parsed_codes = _parse_codes(args.codes)
            explicit_meta = None
            if args.sector_map is not None:
                loaded = json.loads(args.sector_map.read_text(encoding="utf-8"))
                if not isinstance(loaded, dict):
                    raise ValueError("--sector-map must be a JSON object")
                explicit_meta = loaded
            sector_panel_data = None
            if args.sector_panel is not None:
                loaded_panel = json.loads(args.sector_panel.read_text(encoding="utf-8"))
                if not isinstance(loaded_panel, dict):
                    raise ValueError("--sector-panel must be a JSON object")
                sector_panel_data = loaded_panel
            result = scan_duckdb(
                args.as_of,
                exclude_st=args.exclude_st,
                max_ma5_bias=args.max_ma5_bias,
                min_turnover_yuan=args.min_turnover_yuan,
                codes=parsed_codes,
                quiet_days=args.quiet_days,
                sector_panel=sector_panel_data,
                sector_gate_mode=args.sector_gate_mode or "tag",
                sector_meta=explicit_meta,
            )
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    serialized = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(serialized + "\n", encoding="utf-8")
    else:
        print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
