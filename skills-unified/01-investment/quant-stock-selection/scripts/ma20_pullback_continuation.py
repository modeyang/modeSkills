#!/usr/bin/env python3
"""Evaluate one stock's MA20 pullback-continuation series using stdlib only."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any

STRATEGY_ID = "ma20-pullback-continuation-v1"
STRATEGY_VERSION = "1.0.0"
MIN_BARS = 70
WEIGHTS = {
    "trend_established": 15,
    "prior_advance": 10,
    "pullback_depth": 10,
    "pullback_near_ma20": 15,
    "pullback_volume_contracting": 10,
    "pullback_holds_trend": 10,
    "reclaim_ma5": 10,
    "reclaim_prior_high": 10,
    "strong_close": 5,
    "no_climax": 5,
}


def _date(value: Any) -> dt.date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _base(payload: dict[str, Any], status: str, *, missing: list[str] | None = None) -> dict[str, Any]:
    provenance = payload.get("provenance", [])
    if not isinstance(provenance, list):
        provenance = []
    adjust = payload.get("adjust")
    if adjust is not None:
        provenance = [*provenance, {"adjust": adjust}]
    bars = payload.get("bars", [])
    return {
        "code": payload.get("code"),
        "name": payload.get("name"),
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "as_of": payload.get("as_of"),
        "data_cutoff": payload.get("as_of"),
        "status": status,
        "strict_match": False,
        "near_match": False,
        "technical_score": None,
        "conditions": dict.fromkeys(WEIGHTS, None),
        "metrics": {},
        "missing_fields": missing or [],
        "invalidation": [],
        "provenance": provenance,
        "candidates": [],
        "coverage": {"input_bars": len(bars) if isinstance(bars, list) else 0, "eligible_bars": 0, "bars_used": 0, "required_bars": MIN_BARS, "future_bars_excluded": 0},
        "limitations": [
            "阈值是研究启发式，不代表已验证的收益优势。",
            "仅使用本次输入中不晚于as_of的K线；不评估后续收益或可成交性。",
        ],
    }


def _sma(bars: list[dict[str, Any]], end: int, period: int, field: str = "close") -> float:
    return sum(bar[field] for bar in bars[end - period + 1 : end + 1]) / period


def _atr_values(bars: list[dict[str, Any]], period: int = 14) -> list[float | None]:
    true_ranges: list[float] = []
    for index, bar in enumerate(bars):
        if index == 0:
            true_ranges.append(bar["high"] - bar["low"])
        else:
            previous_close = bars[index - 1]["close"]
            true_ranges.append(max(
                bar["high"] - bar["low"],
                abs(bar["high"] - previous_close),
                abs(bar["low"] - previous_close),
            ))
    return [
        sum(true_ranges[index - period + 1 : index + 1]) / period if index + 1 >= period else None
        for index in range(len(bars))
    ]


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic StrategyReport; only bars dated on/before as_of count."""
    if not isinstance(payload, dict):
        return _base({}, "invalid_input", missing=["payload"])
    report = _base(payload, "invalid_input")
    as_of = _date(payload.get("as_of"))
    raw_bars = payload.get("bars")
    missing_top = [key for key in ("code", "name", "adjust") if not isinstance(payload.get(key), str) or not payload[key].strip()]
    if as_of is None:
        report["missing_fields"] = [*missing_top, "as_of"]
        return report
    if not isinstance(raw_bars, list):
        report["missing_fields"] = [*missing_top, "bars"]
        return report
    if missing_top:
        report["missing_fields"] = missing_top
        return report

    dated: list[tuple[dt.date, dict[str, Any]]] = []
    previous_bar_date: dt.date | None = None
    for index, raw in enumerate(raw_bars):
        if not isinstance(raw, dict):
            report["missing_fields"] = [f"bars[{index}]"]
            return report
        bar_date = _date(raw.get("date"))
        if bar_date is None:
            report["missing_fields"] = [f"bars[{index}].date"]
            return report
        if previous_bar_date is not None and bar_date <= previous_bar_date:
            report["status"] = "invalid_data"
            report["missing_fields"] = ["bars_not_strictly_chronological"]
            return report
        previous_bar_date = bar_date
        if bar_date <= as_of:
            dated.append((bar_date, raw))
    report["coverage"].update({
        "eligible_bars": len(dated),
        "future_bars_excluded": len(raw_bars) - len(dated),
    })
    if len({day for day, _ in dated}) != len(dated):
        report["missing_fields"] = ["duplicate_bar_dates"]
        return report
    if not dated or dated[-1][0] != as_of:
        report["status"] = "insufficient_data"
        report["metrics"] = {"last_eligible_date": dated[-1][0].isoformat() if dated else None}
        report["missing_fields"] = ["bar_on_as_of"]
        return report
    if len(dated) < MIN_BARS:
        report["status"] = "insufficient_data"
        report["metrics"] = {"eligible_bars": len(dated), "required_bars": MIN_BARS}
        report["missing_fields"] = [f"at_least_{MIN_BARS}_bars"]
        return report

    selected = dated[-MIN_BARS:]
    fields = ("open", "high", "low", "close", "volume")
    bars: list[dict[str, Any]] = []
    missing: list[str] = []
    for day, raw in selected:
        bar: dict[str, Any] = {"date": day.isoformat()}
        for field in fields:
            value = _number(raw.get(field))
            if value is None:
                missing.append(f"bars[{day.isoformat()}].{field}")
            else:
                bar[field] = value
        if len(bar) == 6:
            if min(bar["open"], bar["high"], bar["low"], bar["close"]) <= 0 or bar["volume"] < 0:
                report["status"] = "invalid_data"
                report["missing_fields"] = [f"invalid_value:{day.isoformat()}"]
                return report
            if bar["high"] < max(bar["open"], bar["close"]) or bar["low"] > min(bar["open"], bar["close"]) or bar["high"] < bar["low"]:
                report["status"] = "invalid_data"
                report["missing_fields"] = [f"invalid_ohlc:{day.isoformat()}"]
                return report
        bars.append(bar)
    if missing:
        report["status"] = "insufficient_data"
        report["missing_fields"] = missing
        return report

    t = len(bars) - 1
    pullback_indices = list(range(t - 5, t))
    advance_return = bars[t - 6]["close"] / bars[t - 26]["close"] - 1
    ma5 = _sma(bars, t, 5)
    ma20 = _sma(bars, t, 20)
    ma60 = _sma(bars, t, 60)
    ma20_5d_ago = _sma(bars, t - 5, 20)
    ma60_10d_ago = _sma(bars, t - 10, 60)
    atr = _atr_values(bars)
    pullback_low_index = min(pullback_indices, key=lambda i: bars[i]["low"])
    pullback_low = bars[pullback_low_index]["low"]
    pullback_high = max(bars[i]["high"] for i in pullback_indices)
    pullback_depth = (pullback_high - pullback_low) / pullback_high
    low_atr = atr[pullback_low_index]
    if low_atr is None or low_atr <= 0:
        report["status"] = "insufficient_data"
        report["missing_fields"] = ["positive_atr14"]
        return report
    touch_distance_atr = (pullback_low - _sma(bars, pullback_low_index, 20)) / low_atr
    baseline_volume = sum(bars[i]["volume"] for i in range(t - 25, t - 5)) / 20
    pullback_volume = sum(bars[i]["volume"] for i in pullback_indices) / 5
    volume_ma20 = sum(bars[i]["volume"] for i in range(t - 20, t)) / 20
    if baseline_volume <= 0 or volume_ma20 <= 0:
        report["status"] = "insufficient_data"
        report["missing_fields"] = ["positive_volume_baseline"]
        return report
    pullback_volume_ratio = pullback_volume / baseline_volume
    day_volume_ratio = bars[t]["volume"] / volume_ma20
    day_return_pct = (bars[t]["close"] / bars[t - 1]["close"] - 1) * 100
    extension_pct = (bars[t]["close"] / ma20 - 1) * 100
    candle_range = bars[t]["high"] - bars[t]["low"]
    if candle_range <= 0:
        report["status"] = "invalid_data"
        report["missing_fields"] = ["nonzero_signal_day_range"]
        return report
    body_ratio = abs(bars[t]["close"] - bars[t]["open"]) / candle_range
    clv = (bars[t]["close"] - bars[t]["low"]) / candle_range

    trend = ma20 > ma60 and ma20 > ma20_5d_ago and ma60 > ma60_10d_ago
    prior_advance = advance_return >= 0.08
    depth_ok = 0.02 <= pullback_depth <= 0.15
    near_ma20 = -0.75 <= touch_distance_atr <= 1.50
    low_volume = pullback_volume_ratio <= 0.80
    holds_trend = all(bars[i]["close"] > _sma(bars, i, 60) for i in pullback_indices) and pullback_low >= _sma(bars, pullback_low_index, 60) - 0.75 * low_atr
    reclaim_ma5 = bars[t]["close"] > ma5
    reclaim_high = bars[t]["close"] > bars[t - 1]["high"]
    strong_close = body_ratio >= 0.60 and clv >= 0.75
    no_climax = day_return_pct <= 7.0 and day_volume_ratio <= 3.0 and extension_pct <= 12.0
    conditions = {
        "trend_established": trend,
        "prior_advance": prior_advance,
        "pullback_depth": depth_ok,
        "pullback_near_ma20": near_ma20,
        "pullback_volume_contracting": low_volume,
        "pullback_holds_trend": holds_trend,
        "reclaim_ma5": reclaim_ma5,
        "reclaim_prior_high": reclaim_high,
        "strong_close": strong_close,
        "no_climax": no_climax,
    }
    strict = all(conditions.values())
    near = bool(
        not strict
        and trend and prior_advance and 0.01 <= pullback_depth <= 0.20
        and -1.0 <= touch_distance_atr <= 2.0 and pullback_volume_ratio <= 1.0
        and holds_trend and reclaim_ma5 and reclaim_high
        and body_ratio >= 0.50 and clv >= 0.65 and no_climax
    )
    score = sum(WEIGHTS[key] for key, passed in conditions.items() if passed)
    def round_metric(value: float | None) -> float | None:
        return round(value, 6) if value is not None else None

    metrics = {
        "eligible_bars": len(dated),
        "bars_used": MIN_BARS,
        "adjust": payload.get("adjust"),
        "ma5": round_metric(ma5), "ma20": round_metric(ma20), "ma60": round_metric(ma60),
        "ma20_slope_5d_pct": round_metric((ma20 / ma20_5d_ago - 1) * 100),
        "ma60_slope_10d_pct": round_metric((ma60 / ma60_10d_ago - 1) * 100),
        "prior_advance_20d_pct": round_metric(advance_return * 100),
        "pullback_depth_pct": round_metric(pullback_depth * 100),
        "pullback_low": round_metric(pullback_low),
        "pullback_low_ma20_distance_atr": round_metric(touch_distance_atr),
        "pullback_volume_ratio": round_metric(pullback_volume_ratio),
        "atr14": round_metric(atr[t]),
        "signal_day_return_pct": round_metric(day_return_pct),
        "signal_day_volume_ratio": round_metric(day_volume_ratio),
        "close_vs_ma20_pct": round_metric(extension_pct),
        "body_ratio": round_metric(body_ratio),
        "close_location_value": round_metric(clv),
        "prior_day_high": round_metric(bars[t - 1]["high"]),
    }
    atr_t = atr[t]
    assert atr_t is not None
    report.update({
        "as_of": bars[t]["date"],
        "status": "eligible" if strict or near else "no_match",
        "score": score,
        "strict_match": strict,
        "near_match": near,
        "technical_score": score,
        "conditions": conditions,
        "metrics": metrics,
        "missing_fields": [],
        "invalidation": [
            f"close < pullback_low - 0.5*ATR14 ({pullback_low - 0.5 * atr_t:.6f})",
            f"close < MA60 ({ma60:.6f})",
            f"close < MA20 - 1*ATR14 ({ma20 - atr_t:.6f})",
        ],
    })
    report["coverage"]["bars_used"] = MIN_BARS
    if strict or near:
        signal_fields = (
            "code", "name", "strategy_id", "strategy_version", "as_of", "data_cutoff", "status",
            "score", "strict_match", "near_match", "technical_score", "conditions", "metrics",
            "invalidation", "provenance",
        )
        report["candidates"] = [{key: report[key] for key in signal_fields}]
    return report


def _synthetic_series() -> dict[str, Any]:
    start = dt.date(2026, 1, 1)
    bars: list[dict[str, Any]] = []
    close = 10.0
    for index in range(70):
        day = start + dt.timedelta(days=index)
        if index <= 63:
            close *= 1.006
            open_ = close * 0.997
            high = close * 1.004
            low = open_ * 0.996
            volume = 1_000_000
        elif index <= 68:
            close *= 0.994
            open_ = close * 1.004
            high = open_ * 1.002
            low = close * 0.988
            volume = 600_000
        else:
            previous = close
            close *= 1.035
            open_ = previous * 1.002
            high = close * 1.002
            low = open_ * 0.985
            volume = 1_300_000
        bars.append({
            "date": day.isoformat(), "open": open_, "high": high,
            "low": low, "close": close, "volume": volume, "amount": close * volume,
        })
    return {"code": "TEST.SH", "name": "synthetic", "as_of": bars[-1]["date"], "adjust": "forward", "bars": bars}


def self_test() -> None:
    payload = _synthetic_series()
    positive = evaluate(payload)
    assert positive["status"] == "eligible", positive
    assert positive["strict_match"], positive
    assert positive["technical_score"] == 100
    assert len(positive["candidates"]) == 1
    assert positive["coverage"]["bars_used"] == MIN_BARS

    future = {**payload, "bars": [dict(bar) for bar in payload["bars"]]}
    future_bar = dict(future["bars"][-1])
    future_bar["date"] = (dt.date.fromisoformat(future["as_of"]) + dt.timedelta(days=1)).isoformat()
    future_bar.update({"open": 10000, "high": 20000, "low": 9000, "close": 19000, "volume": 10**12})
    future["bars"].append(future_bar)
    future_result = evaluate(future)
    assert future_result["candidates"] == positive["candidates"]
    assert future_result["conditions"] == positive["conditions"]
    assert future_result["metrics"] == positive["metrics"]
    assert future_result["coverage"]["future_bars_excluded"] == 1

    failed_reclaim = {**payload, "bars": [dict(bar) for bar in payload["bars"]]}
    last = failed_reclaim["bars"][-1]
    prior_close = failed_reclaim["bars"][-2]["close"]
    last.update({"open": prior_close * 0.995, "high": prior_close * 1.002, "low": prior_close * 0.98, "close": prior_close * 0.99})
    negative = evaluate(failed_reclaim)
    assert negative["status"] == "no_match" and not negative["strict_match"]
    assert not negative["conditions"]["reclaim_prior_high"]
    assert negative["candidates"] == []

    climax = {**payload, "bars": [dict(bar) for bar in payload["bars"]]}
    last = climax["bars"][-1]
    prior_close = climax["bars"][-2]["close"]
    last.update({"open": prior_close, "low": prior_close * 0.995, "close": prior_close * 1.09, "high": prior_close * 1.092})
    assert not evaluate(climax)["conditions"]["no_climax"]

    insufficient = evaluate({**payload, "bars": payload["bars"][-20:]})
    assert insufficient["status"] == "insufficient_data"


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate an MA20 pullback-continuation stock series")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="single-stock OHLCV JSON file")
    group.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("self-test: ok")
        return 0
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(evaluate(payload), ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
