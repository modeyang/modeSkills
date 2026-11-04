#!/usr/bin/env python3
"""Evaluate sector-relative-strength leaders from a standard SectorPanel JSON."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any

STRATEGY_ID = "sector-relative-strength-v1"
STRATEGY_VERSION = "1.0.0"
MIN_BARS = 61
MIN_MEMBERS = 10
MIN_SECTORS_FOR_CROSS_SECTION = 3
MIN_MOMENTUM_SCORE = 70.0
MIN_BREADTH_PCT = 50.0
LOOKBACKS = (5, 20, 60)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        result = float(value)
    except (OverflowError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _date(value: Any) -> dt.date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _series(bars: Any, as_of: dt.date) -> tuple[dict[dt.date, float], dict[str, Any], bool]:
    points: dict[dt.date, float] = {}
    received = len(bars) if isinstance(bars, list) else 0
    invalid = 0
    future_excluded = 0
    errors: list[str] = []
    prior_date: dt.date | None = None
    structurally_valid = isinstance(bars, list)
    if not isinstance(bars, list):
        errors.append("bars must be an array")

    for index, bar in enumerate(bars if isinstance(bars, list) else []):
        if not isinstance(bar, dict):
            invalid += 1
            errors.append(f"bar[{index}] is not an object")
            continue
        day = _date(bar.get("date"))
        close = _number(bar.get("close"))
        if day is None:
            invalid += 1
            errors.append(f"bar[{index}] has an invalid date")
            continue
        if prior_date is not None and day <= prior_date:
            structurally_valid = False
            errors.append("bars are not strictly chronological or contain duplicate dates")
        prior_date = day
        if day > as_of:
            future_excluded += 1
            continue
        if close is None or close <= 0:
            invalid += 1
            errors.append(f"bar[{index}] has a missing or non-positive close")
            continue
        if day in points:
            structurally_valid = False
            errors.append(f"duplicate bar date {day.isoformat()}")
            continue
        points[day] = close

    latest = max(points) if points else None
    summary = {
        "bars_received": received,
        "valid_bars": len(points),
        "invalid_bars": invalid,
        "future_bars_excluded": future_excluded,
        "latest_valid_date": latest.isoformat() if latest else None,
        "has_as_of_bar": latest == as_of,
        "data_quality_errors": list(dict.fromkeys(errors)),
    }
    return points, summary, structurally_valid


def _returns(closes: list[float]) -> dict[str, float]:
    current = closes[-1]
    result: dict[str, float] = {}
    for days in LOOKBACKS:
        prior = closes[-days - 1]
        result[f"return_{days}d_pct"] = (current / prior - 1.0) * 100.0
    return result


def _percentiles(values: dict[str, float]) -> dict[str, float]:
    ordered = sorted(values.values())
    count = len(ordered)
    ranks: dict[str, float] = {}
    for key, value in values.items():
        lower = sum(1 for candidate in ordered if candidate < value)
        equal = sum(1 for candidate in ordered if candidate == value)
        rank = lower + (equal - 1) / 2
        ranks[key] = 100.0 * rank / (count - 1) if count > 1 else 100.0
    return ranks


def _empty_report(as_of: str | None, errors: list[str]) -> dict[str, Any]:
    return {
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "status": "insufficient_data",
        "as_of": as_of,
        "data_cutoff": as_of,
        "summary": {
            "sectors_total": 0,
            "sectors_with_metrics": 0,
            "sectors_with_breadth": 0,
            "selected_leaders": 0,
        },
        "coverage": {},
        "sectors": [],
        "candidates": [],
        "selected_leaders": [],
        "provenance": {
            "source": "caller-provided SectorPanel JSON; no vendor I/O",
            "data_cutoff": as_of,
        },
        "limitations": _limitations(),
        "errors": errors,
    }


def _limitations() -> list[str]:
    return [
        "Membership is taken from the supplied members[] at as_of; membership history and census completeness cannot be independently verified.",
        "Breadth is the fraction of supplied valid members above MA20, not a claim about omitted or unprovided constituents.",
        "This technical selector does not apply market-cap, ST, liquidity, fundamental, valuation, or transaction-cost filters.",
        "Signals are research candidates, not return forecasts or trading instructions.",
    ]


def evaluate(payload: Any) -> dict[str, Any]:
    """Return a deterministic report for one completed daily SectorPanel."""
    if not isinstance(payload, dict):
        return _empty_report(None, ["payload must be a JSON object"])
    as_of_text = payload.get("as_of")
    as_of = _date(as_of_text)
    if as_of is None:
        return _empty_report(None, ["as_of must be an ISO date (YYYY-MM-DD)"])

    benchmark = payload.get("benchmark")
    if not isinstance(benchmark, dict):
        return _empty_report(as_of_text, ["benchmark must be an object"])
    if not isinstance(benchmark.get("code"), str) or not benchmark["code"].strip():
        return _empty_report(as_of_text, ["benchmark.code is required"])
    benchmark_points, benchmark_coverage, benchmark_ordered = _series(benchmark.get("bars"), as_of)
    if (
        not benchmark_ordered
        or not benchmark_coverage["has_as_of_bar"]
        or benchmark_coverage["valid_bars"] < MIN_BARS
    ):
        report = _empty_report(as_of_text, ["benchmark requires 61 valid chronological bars ending on as_of"])
        report["benchmark"] = {"code": benchmark.get("code"), "coverage": benchmark_coverage}
        return report

    raw_sectors = payload.get("sectors")
    if not isinstance(raw_sectors, list):
        report = _empty_report(as_of_text, ["sectors must be an array"])
        report["benchmark"] = {"code": benchmark.get("code"), "coverage": benchmark_coverage}
        return report

    sector_rows: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_sector_codes: set[str] = set()
    for panel_index, panel in enumerate(raw_sectors):
        if not isinstance(panel, dict):
            sector_rows.append({
                "code": None,
                "name": None,
                "status": "insufficient_data",
                "errors": [f"sectors[{panel_index}] is not an object"],
            })
            errors.append(f"sectors[{panel_index}] is not an object")
            continue

        code, name = panel.get("code"), panel.get("name")
        code_key = str(code) if isinstance(code, str) and code.strip() else f"<missing:{panel_index}>"
        panel_errors: list[str] = []
        if not isinstance(code, str) or not code.strip() or not isinstance(name, str) or not name.strip():
            panel_errors.append("sector code and name are required")
        if code_key in seen_sector_codes:
            panel_errors.append(f"duplicate sector code: {code_key}")
        seen_sector_codes.add(code_key)

        sector_points, sector_coverage, sector_ordered = _series(panel.get("bars"), as_of)
        common_dates = sorted(set(sector_points).intersection(benchmark_points))
        if not sector_ordered:
            panel_errors.append("sector bars are not valid chronological daily bars")
        if len(common_dates) < MIN_BARS or not common_dates or common_dates[-1] != as_of:
            panel_errors.append("sector and benchmark require 61 common valid bars ending on as_of")

        row: dict[str, Any] = {
            "code": code,
            "name": panel.get("name"),
            "status": "insufficient_data",
            "coverage": {
                "sector_bars": sector_coverage,
                "benchmark_bars": benchmark_coverage,
                "common_bars": len(common_dates),
            },
            "errors": panel_errors,
            "member_coverage": {},
            "breadth": {
                "status": "insufficient_data",
                "measure": "percentage of supplied valid members above MA20",
                "above_ma20_count": None,
                "valid_member_count": 0,
                "percentage": None,
                "membership_completeness": "not verifiable from input",
            },
            "selected_leaders": [],
        }
        if panel_errors:
            sector_rows.append(row)
            errors.extend(f"{code_key}: {message}" for message in panel_errors)
            continue

        aligned_dates = common_dates[-MIN_BARS:]
        sector_closes = [sector_points[day] for day in aligned_dates]
        benchmark_closes = [benchmark_points[day] for day in aligned_dates]
        sector_returns = _returns(sector_closes)
        benchmark_returns = _returns(benchmark_closes)
        relative = {
            f"relative_strength_{days}d_pct": sector_returns[f"return_{days}d_pct"]
            - benchmark_returns[f"return_{days}d_pct"]
            for days in LOOKBACKS
        }
        sector_ma20 = sum(sector_closes[-20:]) / 20
        prior_ma20 = sum(sector_closes[-25:-5]) / 20
        sector_close = sector_closes[-1]
        ma20_rising = sector_ma20 > prior_ma20
        sector_above_ma20 = sector_close > sector_ma20
        sector_filter = bool(relative["relative_strength_20d_pct"] > 0 and ma20_rising and sector_above_ma20)
        row["metrics"] = {
            **sector_returns,
            **{f"benchmark_{name}": value for name, value in benchmark_returns.items()},
            **relative,
            "close": sector_close,
            "ma20": sector_ma20,
            "ma20_five_sessions_ago": prior_ma20,
            "ma20_rising": ma20_rising,
            "close_above_ma20": sector_above_ma20,
        }
        row["sector_filter_passed"] = sector_filter
        row["status"] = "ok"

        raw_members = panel.get("members")
        members_received = len(raw_members) if isinstance(raw_members, list) else 0
        member_metrics: list[dict[str, Any]] = []
        member_errors: list[dict[str, str]] = []
        seen_member_codes: set[str] = set()
        for member_index, member in enumerate(raw_members if isinstance(raw_members, list) else []):
            if (not isinstance(member, dict) or not isinstance(member.get("code"), str)
                    or not member["code"].strip() or not isinstance(member.get("name"), str)
                    or not member["name"].strip()):
                member_errors.append({"code": f"<member:{member_index}>", "reason": "member code and name are required"})
                continue
            member_code = member["code"]
            if member_code in seen_member_codes:
                member_errors.append({"code": member_code, "reason": "duplicate member code"})
                continue
            seen_member_codes.add(member_code)
            member_points, member_coverage, member_ordered = _series(member.get("bars"), as_of)
            if not member_ordered or not member_coverage["has_as_of_bar"] or any(day not in member_points for day in aligned_dates):
                member_errors.append({"code": member_code, "reason": "member lacks valid, aligned 61-bar history ending on as_of"})
                continue
            closes = [member_points[day] for day in aligned_dates]
            member_ma20 = sum(closes[-20:]) / 20
            member_ma60 = sum(closes[-60:]) / 60
            member_metrics.append({
                "code": member_code,
                "name": member.get("name"),
                "close": closes[-1],
                "return_20d_pct": _returns(closes)["return_20d_pct"],
                "ma20": member_ma20,
                "ma60": member_ma60,
                "above_ma20": closes[-1] > member_ma20,
                "above_ma60": closes[-1] > member_ma60,
            })

        member_metrics.sort(key=lambda item: (-item["return_20d_pct"], item["code"]))
        for rank, member in enumerate(member_metrics, start=1):
            member["rank_20d_within_sector"] = rank
            member["relative_strength_20d_pct"] = member["return_20d_pct"] - sector_returns["return_20d_pct"]
            member["stock_rs_percentile"] = 100.0 * (len(member_metrics) - rank) / (len(member_metrics) - 1) if len(member_metrics) > 1 else 100.0
        valid_count = len(member_metrics)
        breadth_count = sum(1 for member in member_metrics if member["above_ma20"])
        valid_fraction = (valid_count / members_received * 100.0) if members_received else None
        row["member_coverage"] = {
            "members_supplied": members_received,
            "valid_members": valid_count,
            "invalid_or_unaligned_members": len(member_errors),
            "valid_supplied_member_coverage_pct": valid_fraction,
            "required_valid_members": MIN_MEMBERS,
            "point_in_time_basis": "members[] is treated as the caller-supplied membership at as_of",
        }
        row["breadth"] = {
            "status": "measured" if valid_count >= MIN_MEMBERS else "insufficient_data",
            "measure": "percentage of supplied valid members above MA20",
            "above_ma20_count": breadth_count if valid_count >= MIN_MEMBERS else None,
            "valid_member_count": valid_count,
            "percentage": breadth_count / valid_count * 100.0 if valid_count >= MIN_MEMBERS else None,
            "membership_completeness": "not verifiable from input",
            "point_in_time_basis": "members[] is treated as the caller-supplied membership at as_of",
        }
        row["member_data_issues"] = member_errors

        if valid_count < MIN_MEMBERS:
            row["status"] = "insufficient_data"
            row["errors"].append(f"requires at least {MIN_MEMBERS} valid point-in-time members; got {valid_count}")
            errors.append(f"{code_key}: fewer than {MIN_MEMBERS} valid point-in-time members")
            sector_rows.append(row)
            continue

        top_quartile_count = math.ceil(valid_count / 4)
        row["member_coverage"]["top_quartile_member_count"] = top_quartile_count
        leaders: list[dict[str, Any]] = []
        for member in member_metrics:
            conditions = {
                "beats_sector_20d": member["return_20d_pct"] > sector_returns["return_20d_pct"],
                "beats_benchmark_20d": member["return_20d_pct"] > benchmark_returns["return_20d_pct"],
                "above_ma20": member["above_ma20"],
                "above_ma60": member["above_ma60"],
                "top_quartile_within_sector": member["rank_20d_within_sector"] <= top_quartile_count,
            }
            if sector_filter and all(conditions.values()):
                leaders.append({
                    "code": member["code"],
                    "name": member["name"],
                    "rank_20d_within_sector": member["rank_20d_within_sector"],
                    "top_quartile_member_count": top_quartile_count,
                    "return_20d_pct": member["return_20d_pct"],
                    "relative_strength_20d_pct": member["relative_strength_20d_pct"],
                    "stock_rs_percentile": member["stock_rs_percentile"],
                    "sector_return_20d_pct": sector_returns["return_20d_pct"],
                    "benchmark_return_20d_pct": benchmark_returns["return_20d_pct"],
                    "ma20": member["ma20"],
                    "ma60": member["ma60"],
                    "close": member["close"],
                    "conditions": conditions,
                })
        row["selected_leaders"] = leaders
        row["member_rank_summary"] = {
            "ranked_valid_members": valid_count,
            "ranking_metric": "20-day member return, descending; code ascending breaks ties",
            "top_quartile_rule": "top ceil(valid_members / 4) ranks",
        }
        sector_rows.append(row)

    ranked_sectors = [row for row in sector_rows if "metrics" in row]
    metrics_count = len(ranked_sectors)
    if metrics_count < MIN_SECTORS_FOR_CROSS_SECTION:
        for row in ranked_sectors:
            row["status"] = "insufficient_data"
            row["sector_filter_passed"] = False
            row["selected_leaders"] = []
            row["errors"].append(f"cross-sectional sector ranking requires {MIN_SECTORS_FOR_CROSS_SECTION} valid sectors")
    else:
        percentile_by_window = {
            days: _percentiles({str(row["code"]): row["metrics"][f"relative_strength_{days}d_pct"] for row in ranked_sectors})
            for days in LOOKBACKS
        }
        for row in ranked_sectors:
            code_key = str(row["code"])
            metrics = row["metrics"]
            momentum_score = (
                0.20 * percentile_by_window[5][code_key]
                + 0.50 * percentile_by_window[20][code_key]
                + 0.20 * percentile_by_window[60][code_key]
                + 0.10 * (100.0 if metrics["close_above_ma20"] else 0.0)
            )
            breadth_pct = row["breadth"].get("percentage")
            momentum_pass = momentum_score >= MIN_MOMENTUM_SCORE
            breadth_pass = breadth_pct is not None and breadth_pct >= MIN_BREADTH_PCT
            row["metrics"].update({
                f"relative_strength_{days}d_percentile": percentile_by_window[days][code_key]
                for days in LOOKBACKS
            })
            row["metrics"]["momentum_score"] = momentum_score
            row["conditions"] = {
                "relative_strength_20d_positive": metrics["relative_strength_20d_pct"] > 0,
                "sector_ma20_rising": metrics["ma20_rising"],
                "sector_close_above_ma20": metrics["close_above_ma20"],
                "momentum_score_at_least_70": momentum_pass,
                "member_breadth_at_least_50pct": breadth_pass,
            }
            sector_pass = all(row["conditions"].values())
            row["sector_filter_passed"] = sector_pass
            if not sector_pass:
                row["selected_leaders"] = []
            if row.get("status") == "ok":
                row["status"] = "eligible" if sector_pass and row["selected_leaders"] else "no_match"

            for candidate in row.get("selected_leaders", []):
                candidate["strategy_id"] = STRATEGY_ID
                candidate["strategy_version"] = STRATEGY_VERSION
                candidate["as_of"] = as_of_text
                candidate["as_of"] = as_of_text
                candidate["status"] = "eligible"
                candidate["strict_match"] = True
                candidate["near_match"] = False
                candidate["score"] = round(0.60 * momentum_score + 0.40 * candidate["stock_rs_percentile"], 1)
                candidate["conditions"] = {
                    **candidate["conditions"],
                    "sector_relative_strength_20d_positive": metrics["relative_strength_20d_pct"] > 0,
                    "sector_momentum_score_at_least_70": momentum_pass,
                    "sector_breadth_at_least_50pct": breadth_pass,
                }
                candidate["metrics"] = {
                    "stock_return_20d_pct": candidate["return_20d_pct"],
                    "stock_relative_strength_20d_pct": candidate["relative_strength_20d_pct"],
                    "stock_rs_percentile": candidate["stock_rs_percentile"],
                    "sector_momentum_score": round(momentum_score, 1),
                    "sector_rs_5d_pct": metrics["relative_strength_5d_pct"],
                    "sector_rs_20d_pct": metrics["relative_strength_20d_pct"],
                    "sector_rs_60d_pct": metrics["relative_strength_60d_pct"],
                    "sector_breadth_above_ma20_pct": breadth_pct,
                    "close": candidate["close"], "ma20": candidate["ma20"], "ma60": candidate["ma60"],
                }
                candidate["invalidation"] = [
                    "stock close <= MA20", "sector relative_strength_20d_pct <= 0",
                    "point-in-time member breadth below 50%",
                ]

        ranked_sectors.sort(key=lambda row: (-row["metrics"]["momentum_score"], str(row.get("code"))))
        total_ranked = len(ranked_sectors)
        for rank, row in enumerate(ranked_sectors, start=1):
            row["sector_momentum_rank"] = rank
            row["sector_rank_universe_size"] = total_ranked
            row["sector_rs20_percentile"] = percentile_by_window[20][str(row["code"])]

    leaders: list[dict[str, Any]] = []
    for row in sector_rows:
        for leader in row.get("selected_leaders", []):
            leaders.append({
                **leader,
                "sector_code": row.get("code"),
                "sector_name": row.get("name"),
                "sector_momentum_rank": row.get("sector_momentum_rank"),
                "sector_rank_universe_size": row.get("sector_rank_universe_size"),
                "sector_relative_strength_20d_pct": row.get("metrics", {}).get("relative_strength_20d_pct"),
                "sector_momentum_score": row.get("metrics", {}).get("momentum_score"),
                "sector_breadth_above_ma20_pct": row.get("breadth", {}).get("percentage"),
            })
    leaders.sort(key=lambda item: (item["sector_momentum_rank"] or math.inf, item["rank_20d_within_sector"], item["code"]))

    evaluable_count = sum(row.get("status") in {"eligible", "no_match"} for row in sector_rows)
    breadth_count = sum(row.get("breadth", {}).get("status") == "measured" for row in sector_rows)
    insufficient_count = len(sector_rows) - evaluable_count
    if evaluable_count == 0:
        status = "insufficient_data"
    elif insufficient_count:
        status = "partial"
    elif leaders:
        status = "eligible"
    else:
        status = "no_match"

    input_provenance = payload.get("provenance")
    if not isinstance(input_provenance, dict):
        input_provenance = {}
    membership = input_provenance.get("membership")
    snapshot_dates = membership.get("snapshot_dates", []) if isinstance(membership, dict) else []
    stale_membership_dates = [day for day in snapshot_dates if isinstance(day, str) and day != as_of_text]
    limitations = _limitations()
    if stale_membership_dates:
        if status in {"eligible", "no_match"}:
            status = "partial"
        limitations.append(
            f"Membership snapshots {', '.join(sorted(set(stale_membership_dates)))} differ from as_of; leaders are conditional on cached membership."
        )

    return {
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "status": status,
        "as_of": as_of_text,
        "data_cutoff": as_of_text,
        "benchmark": {"code": benchmark.get("code"), "coverage": benchmark_coverage},
        "summary": {
            "sectors_total": len(raw_sectors),
            "sectors_with_metrics": metrics_count,
            "sectors_evaluable": evaluable_count,
            "sectors_with_breadth": breadth_count,
            "sectors_insufficient_data": insufficient_count,
            "selected_leaders": len(leaders),
        },
        "coverage": {
            "minimum_sector_benchmark_common_bars": MIN_BARS,
            "minimum_valid_point_in_time_members_per_sector": MIN_MEMBERS,
            "sector_panels_with_metrics": metrics_count,
            "sector_panels_evaluable": evaluable_count,
            "sector_panels_insufficient_data": insufficient_count,
            "benchmark_valid_bars": benchmark_coverage["valid_bars"],
        },
        "sectors": sector_rows,
        "candidates": leaders,
        "selected_leaders": leaders,
        "provenance": {
            "source": "caller-provided SectorPanel JSON; no vendor I/O",
            "input": input_provenance,
            "benchmark_code": benchmark.get("code"),
            "data_cutoff": as_of_text,
            "bar_alignment": "sector and benchmark returns use common dates; stock returns use the same aligned 61-session window",
            "membership": "members[] is assumed to represent point-in-time members at as_of; this is not independently verified",
            "amount_fields": "not used; turnover is not a substitute for member breadth",
        },
        "limitations": limitations,
        "errors": errors,
    }


def _synthetic_payload(sector_rate: float, benchmark_rate: float, member_rates: list[float], code: str) -> dict[str, Any]:
    start = dt.date(2026, 1, 1)
    dates = [(start + dt.timedelta(days=index)).isoformat() for index in range(70)]

    def bars(rate: float, fields: tuple[str, ...] = ("open", "high", "low", "volume", "amount")) -> list[dict[str, Any]]:
        result = []
        prior = 100.0
        for index, day in enumerate(dates):
            close = 100.0 * (1.0 + rate) ** index
            item: dict[str, Any] = {"date": day, "close": close}
            if "open" in fields:
                item.update({"open": prior, "high": max(prior, close) * 1.001, "low": min(prior, close) * 0.999})
            if "volume" in fields:
                item["volume"] = 1000.0
            if "amount" in fields:
                item["amount"] = close * 1000.0
            result.append(item)
            prior = close
        return result

    sector = {
        "code": code,
        "name": code,
        "bars": bars(sector_rate, ("amount",)),
        "members": [
            {"code": f"{code}{index:02d}", "name": f"Member {index}", "bars": bars(rate)}
            for index, rate in enumerate(member_rates, start=1)
        ],
    }
    return {
        "as_of": dates[-1],
        "benchmark": {"code": "TEST.BM", "bars": bars(benchmark_rate, ("amount",))},
        "sectors": [sector],
    }


def self_test() -> None:
    strong = _synthetic_payload(0.002, 0.001, [0.008, 0.007, 0.006] + [0.0015] * 9, "STRONG")
    middle = _synthetic_payload(0.0015, 0.001, [0.0016] * 12, "MIDDLE")
    weak = _synthetic_payload(0.0005, 0.001, [0.0004] * 12, "WEAK")
    positive = {
        "as_of": strong["as_of"],
        "benchmark": strong["benchmark"],
        "sectors": [strong["sectors"][0], middle["sectors"][0], weak["sectors"][0]],
    }
    report = evaluate(positive)
    assert report["status"] == "eligible", report
    assert len(report["candidates"]) == 3, report["candidates"]
    assert [item["rank_20d_within_sector"] for item in report["candidates"]] == [1, 2, 3]
    strong_result = next(row for row in report["sectors"] if row["code"] == "STRONG")
    weak_result = next(row for row in report["sectors"] if row["code"] == "WEAK")
    assert strong_result["sector_filter_passed"]
    assert strong_result["breadth"]["percentage"] == 100.0
    assert strong_result["metrics"]["momentum_score"] >= MIN_MOMENTUM_SCORE
    assert not weak_result["sector_filter_passed"]
    assert weak_result["metrics"]["relative_strength_20d_pct"] < 0

    future_date = (dt.date.fromisoformat(positive["as_of"]) + dt.timedelta(days=1)).isoformat()
    future_bar = {"date": future_date, "open": 10000, "high": 20000, "low": 9000, "close": 19000, "volume": 10**12, "amount": 10**15}
    future_payload = {
        **positive,
        "benchmark": {**positive["benchmark"], "bars": [*positive["benchmark"]["bars"], {"date": future_date, "close": 19000, "amount": 10**15}]},
        "sectors": [
            {**sector, "bars": [*sector["bars"], {"date": future_date, "close": 19000, "amount": 10**15}],
             "members": [{**member, "bars": [*member["bars"], future_bar]} for member in sector["members"]]}
            for sector in positive["sectors"]
        ],
    }
    future_report = evaluate(future_payload)
    assert future_report["candidates"] == report["candidates"]
    assert future_report["benchmark"]["coverage"]["future_bars_excluded"] == 1

    insufficient = {
        **positive,
        "sectors": [
            {**row, "members": row["members"][:9]} if row["code"] == "STRONG" else row
            for row in positive["sectors"]
        ],
    }
    insufficient_report = evaluate(insufficient)
    assert insufficient_report["status"] == "partial", insufficient_report
    breadth = next(row for row in insufficient_report["sectors"] if row["code"] == "STRONG")["breadth"]
    assert breadth["status"] == "insufficient_data" and breadth["percentage"] is None
    assert not any(row["sector_name"] == "STRONG" for row in insufficient_report["candidates"])

    too_short = {**positive, "benchmark": {**positive["benchmark"], "bars": positive["benchmark"]["bars"][-60:]}}
    short_report = evaluate(too_short)
    assert short_report["status"] == "insufficient_data", short_report
    assert "61 valid chronological bars" in short_report["errors"][0]

    stale_membership = {
        **positive,
        "provenance": {"membership": {"snapshot_dates": [(dt.date.fromisoformat(positive["as_of"]) - dt.timedelta(days=1)).isoformat()]}},
    }
    stale_report = evaluate(stale_membership)
    assert stale_report["status"] == "partial", stale_report
    assert stale_report["provenance"]["input"] == stale_membership["provenance"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="SectorPanel JSON file")
    group.add_argument("--self-test", action="store_true", help="run synthetic assertions")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("sector-relative-strength self-test passed")
        return 0
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(evaluate(payload), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
