#!/usr/bin/env python3
"""Evaluate a single stock series for a breakout-retest-resumption setup."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any

STRATEGY_ID = "breakout-retest-v1"
STRATEGY_VERSION = "1.0.0"
MAX_BREAKOUT_AGE = 15
MAX_RETEST_AGE = 10
WEIGHTS = {
    "breakout_found": 15,
    "retest_touch": 10,
    "retest_shallow": 10,
    "retest_holds_support": 15,
    "volume_contracted": 15,
    "bullish_reclaim": 15,
    "not_climax": 10,
    "invalidation_clear": 10,
}


def _report(payload: dict[str, Any], status: str, **fields: Any) -> dict[str, Any]:
    metrics = fields.get("metrics", {})
    provenance = payload.get("provenance")
    provenance = list(provenance) if isinstance(provenance, list) else []
    if payload.get("adjust") is not None:
        provenance.insert(0, {"adjust": payload["adjust"]})
    return {
        "report_type": "StrategyReport",
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "code": payload.get("code"),
        "name": payload.get("name"),
        "as_of": payload.get("as_of"),
        "signal_as_of": payload.get("as_of"),
        "data_cutoff": payload.get("data_cutoff", payload.get("as_of")),
        "status": status,
        "candidates": [],
        "coverage": {
            "requested_as_of": payload.get("as_of"),
            "latest_bar_date": metrics.get("latest_bar_date"),
            "bars_used": metrics.get("bars_used", 0),
            "future_bars_excluded": metrics.get("future_bars_excluded", 0),
            "sufficient": status not in {"invalid_input", "insufficient_data"},
        },
        "limitations": [
            "阈值是研究启发式，不是经校准的预测概率。",
            "仅评估单只股票的技术形态，不构建股票池或替代基本面、板块和消息复核。",
            "成交额(amount)不参与本策略计算；价格与量能判断仅使用OHLCV。",
        ],
        "strict_match": False,
        "near_match": False,
        "technical_score": None,
        "conditions": {},
        "metrics": {},
        "invalidation": {
            "detected": False,
            "reasons": [],
            "rules": [
                "突破后任一收盘价低于突破位3%以上；",
                "连续两日收盘低于各自MA20；",
                "信号日收盘低于突破位或MA20。",
            ],
        },
        "provenance": provenance,
        "uncertainties": [],
        **fields,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _as_date(value: Any) -> dt.date | None:
    if not isinstance(value, str):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _prepare(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], int, tuple[str, str] | None]:
    as_of = _as_date(payload.get("as_of"))
    bars = payload.get("bars")
    if as_of is None or not isinstance(bars, list):
        return [], 0, ("invalid_input", "as_of 必须为 YYYY-MM-DD，且 bars 必须为数组")
    if not isinstance(payload.get("adjust"), str) or not payload["adjust"].strip():
        return [], 0, ("invalid_input", "adjust 必须声明统一复权口径")

    eligible: list[dict[str, Any]] = []
    future_count = 0
    previous_date: dt.date | None = None
    for raw in bars:
        if not isinstance(raw, dict):
            return [], future_count, ("invalid_input", "每根K线必须是对象")
        day = _as_date(raw.get("date"))
        if day is None:
            return [], future_count, ("invalid_input", "K线 date 必须为 YYYY-MM-DD")
        if previous_date is not None and day <= previous_date:
            return [], future_count, ("invalid_input", "bars必须严格按日期递增且不重复")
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
            return [], future_count, ("insufficient_data", "信号日期及之前的K线必须包含有效 OHLCV 数值")
        if min(open_, high, low, close) <= 0 or volume < 0:
            return [], future_count, ("invalid_input", "价格必须大于0，成交量不得小于0")
        if high < max(open_, close, low) or low > min(open_, close, high):
            return [], future_count, ("invalid_input", f"{day.isoformat()} 的OHLC关系无效")
        eligible.append({"date": day.isoformat(), "open": open_, "high": high, "low": low, "close": close, "volume": volume})

    if not eligible or eligible[-1]["date"] != as_of.isoformat():
        return eligible, future_count, ("insufficient_data", "as_of 当日没有K线；不能将更早日期冒充T日")
    return eligible, future_count, None


def _ma(bars: list[dict[str, Any]], index: int, window: int = 20) -> float:
    return sum(bar["close"] for bar in bars[index - window + 1 : index + 1]) / window


def _invalidation_reasons(bars: list[dict[str, Any]], start: int, level: float) -> list[str]:
    reasons: list[str] = []
    for index in range(start + 1, len(bars)):
        if bars[index]["close"] < level * 0.97:
            reasons.append(f"{bars[index]['date']} 收盘低于突破位3%以上")
            break
    for index in range(max(start + 1, 20), len(bars) - 1):
        if bars[index]["close"] < _ma(bars, index) and bars[index + 1]["close"] < _ma(bars, index + 1):
            reasons.append(f"{bars[index]['date']} 至 {bars[index + 1]['date']} 连续两日收盘低于MA20")
            break
    last = bars[-1]
    if last["close"] < level:
        reasons.append("信号日收盘低于突破位")
    if last["close"] < _ma(bars, len(bars) - 1):
        reasons.append("信号日收盘低于MA20")
    return reasons


def evaluate(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a deterministic StrategyReport; all bars after ``as_of`` are ignored."""
    if not isinstance(payload, dict):
        return _report({}, "invalid_input", uncertainties=["payload 必须为JSON对象"])
    if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in ("code", "name")):
        return _report(payload, "invalid_input", uncertainties=["code和name必须为非空字符串"])
    bars, future_count, error = _prepare(payload)
    if error:
        status, message = error
        metrics = {"bars_used": len(bars), "future_bars_excluded": future_count}
        if bars:
            metrics["latest_bar_date"] = bars[-1]["date"]
        return _report(payload, status, metrics=metrics, uncertainties=[message])
    if len(bars) < 23:
        return _report(
            payload,
            "insufficient_data",
            metrics={
                "bars_used": len(bars),
                "latest_bar_date": bars[-1]["date"] if bars else None,
                "future_bars_excluded": future_count,
            },
            uncertainties=["至少需要23根有效K线，覆盖20日突破基准、回踩和T日确认"],
        )

    t_index = len(bars) - 1
    first_event = max(20, t_index - MAX_BREAKOUT_AGE)
    events: list[dict[str, Any]] = []
    for index in range(first_event, t_index - 1):
        prior_volumes = [bar["volume"] for bar in bars[index - 20 : index]]
        volume_ma20 = sum(prior_volumes) / 20
        if volume_ma20 <= 0:
            continue
        for window in (20, 60):
            if index < window:
                continue
            prior = bars[index - window : index]
            level = max(bar["high"] for bar in prior)
            volume_ratio = bars[index]["volume"] / volume_ma20
            if bars[index]["close"] > level and volume_ratio >= 1.30:
                events.append({
                    "index": index,
                    "window": window,
                    "level": level,
                    "volume_ma20": volume_ma20,
                    "volume_ratio": volume_ratio,
                })
    event = max(events, key=lambda item: (item["index"], item["window"])) if events else None

    conditions: dict[str, bool] = {
        "breakout_found": event is not None,
        "retest_touch": False,
        "retest_shallow": False,
        "retest_holds_support": False,
        "volume_contracted": False,
        "bullish_reclaim": False,
        "not_climax": False,
        "invalidation_clear": False,
    }
    metrics: dict[str, Any] = {
        "bars_used": len(bars),
        "latest_bar_date": bars[-1]["date"],
        "future_bars_excluded": future_count,
        "breakout_search_max_age_sessions": MAX_BREAKOUT_AGE,
        "retest_max_age_sessions": MAX_RETEST_AGE,
    }
    invalidation = {
        "detected": False,
        "reasons": [],
        "rules": [
            "突破后任一收盘价低于突破位3%以上；",
            "连续两日收盘低于各自MA20；",
            "信号日收盘低于突破位或MA20。",
        ],
    }

    if event is not None:
        start = event["index"]
        level = event["level"]
        reasons = _invalidation_reasons(bars, start, level)
        invalidation = {"detected": bool(reasons), "reasons": reasons, "rules": invalidation["rules"]}
        conditions["invalidation_clear"] = not reasons
        metrics.update({
            "breakout_date": bars[start]["date"],
            "breakout_window_sessions": event["window"],
            "breakout_level": level,
            "breakout_close": bars[start]["close"],
            "breakout_volume_ratio_vs_prior20": event["volume_ratio"],
            "breakout_age_sessions": t_index - start,
        })

        max_retest_index = min(start + MAX_RETEST_AGE, t_index - 1)
        retests: list[dict[str, Any]] = []
        for index in range(start + 1, max_retest_index + 1):
            bar = bars[index]
            ma20 = _ma(bars, index)
            support = max(level, ma20)
            peak = max(item["high"] for item in bars[start : index + 1])
            depth = (peak - bar["low"]) / peak
            volume_start = max(start + 1, index - 2)
            retest_volume = sum(item["volume"] for item in bars[volume_start : index + 1]) / (index - volume_start + 1)
            touch = bar["low"] <= support * 1.03
            shallow = depth <= 0.12
            holds = bar["low"] >= support * 0.97 and bar["close"] >= support
            contracted = retest_volume <= bars[start]["volume"] * 0.80 and retest_volume <= event["volume_ma20"]
            retests.append({
                "index": index,
                "support": support,
                "depth": depth,
                "volume": retest_volume,
                "touch": touch,
                "shallow": shallow,
                "holds": holds,
                "contracted": contracted,
            })

        last = bars[t_index]
        previous_close = bars[t_index - 1]["close"]
        ma20_t = _ma(bars, t_index)
        day_return = (last["close"] / previous_close - 1) * 100
        high_return = (last["high"] / previous_close - 1) * 100
        ma20_extension = (last["close"] / ma20_t - 1) * 100
        day_range = last["high"] - last["low"]
        clv = (last["close"] - last["low"]) / day_range if day_range > 0 else None
        not_climax = day_return <= 7.0 and high_return <= 9.0 and ma20_extension <= 10.0
        conditions["not_climax"] = not_climax
        metrics.update({
            "signal_close": last["close"],
            "signal_ma20": ma20_t,
            "signal_return_pct": day_return,
            "signal_intraday_high_return_pct": high_return,
            "signal_extension_above_ma20_pct": ma20_extension,
            "signal_clv": clv,
        })

        for retest in retests:
            bar = bars[retest["index"]]
            retest_high = bar["high"]
            reclaim = (
                last["close"] > last["open"]
                and last["close"] > previous_close
                and last["close"] > level
                and last["close"] > retest_high
                and last["close"] >= ma20_t
                and clv is not None
                and clv >= 0.60
            )
            retest["reclaim"] = reclaim
            retest["score"] = sum((retest["touch"], retest["shallow"], retest["holds"], retest["contracted"], reclaim, not_climax))
        chosen = max(retests, key=lambda item: (item["score"], item["index"])) if retests else None
        if chosen:
            conditions.update({
                "retest_touch": chosen["touch"],
                "retest_shallow": chosen["shallow"],
                "retest_holds_support": chosen["holds"],
                "volume_contracted": chosen["contracted"],
                "bullish_reclaim": chosen["reclaim"],
            })
            metrics.update({
                "retest_date": bars[chosen["index"]]["date"],
                "retest_low": bars[chosen["index"]]["low"],
                "retest_close": bars[chosen["index"]]["close"],
                "retest_support": chosen["support"],
                "retest_depth_from_post_breakout_high_pct": chosen["depth"] * 100,
                "retest_volume_avg_3_sessions": chosen["volume"],
                "retest_volume_vs_breakout_pct": chosen["volume"] / bars[start]["volume"] * 100 if bars[start]["volume"] else None,
                "retest_volume_vs_prior20_pct": chosen["volume"] / event["volume_ma20"] * 100 if event["volume_ma20"] else None,
                "retest_high": bars[chosen["index"]]["high"],
            })

    score = sum(weight for name, weight in WEIGHTS.items() if conditions[name])
    matched = all(conditions.values())
    status = "eligible" if matched else ("invalidated" if invalidation["detected"] else "no_match")
    report = _report(
        payload,
        status,
        strict_match=matched,
        near_match=False,
        score=score,
        technical_score=score,
        conditions=conditions,
        metrics=metrics,
        invalidation=invalidation,
        uncertainties=["规则阈值为研究启发式，不代表经校准的预测概率。"],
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


def self_test() -> None:
    start = dt.date(2026, 1, 1)
    bars = [
        {
            "date": (start + dt.timedelta(days=index)).isoformat(),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 1000.0,
            "amount": 100_000.0,
        }
        for index in range(20)
    ]
    bars.extend([
        {"date": "2026-01-21", "open": 100, "high": 106, "low": 100, "close": 105, "volume": 2000, "amount": 210_000},
        {"date": "2026-01-22", "open": 105, "high": 109, "low": 104, "close": 108, "volume": 1200, "amount": 130_000},
        {"date": "2026-01-23", "open": 104, "high": 105, "low": 101.5, "close": 102.5, "volume": 600, "amount": 62_000},
        {"date": "2026-01-24", "open": 102.5, "high": 106, "low": 102, "close": 105.5, "volume": 900, "amount": 95_000},
        {"date": "2026-01-25", "open": 105.5, "high": 130, "low": 105, "close": 129, "volume": 5000, "amount": 600_000},
    ])
    payload = {"code": "TEST", "name": "Synthetic", "as_of": "2026-01-24", "adjust": "forward", "bars": bars}
    matched = evaluate(payload)
    assert matched["status"] == "eligible", matched
    assert matched["strict_match"]
    assert matched["technical_score"] == 100
    assert matched["metrics"]["future_bars_excluded"] == 1
    assert matched["metrics"]["breakout_window_sessions"] == 20
    assert len(matched["candidates"]) == 1
    assert matched["coverage"]["sufficient"]
    assert matched["provenance"][0] == {"adjust": "forward"}

    climax_payload = {**payload, "bars": [*bars[:-2], {**bars[-2], "close": 111.5, "high": 112}]}
    failed = evaluate(climax_payload)
    assert failed["status"] == "no_match", failed
    assert not failed["strict_match"]
    assert not failed["conditions"]["not_climax"]


def main() -> int:
    parser = argparse.ArgumentParser(description="评估突破后缩量回踩再启动形态")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", metavar="JSON", help="单股OHLCV JSON文件；使用-从stdin读取")
    group.add_argument("--self-test", action="store_true", help="运行匹配与不匹配合成样本断言")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("self-test: ok (match + no-match)")
        return 0
    try:
        text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        result = evaluate(json.loads(text))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
