#!/usr/bin/env python3
"""扫描康希诺式短期单波加速形态；仅使用指定已完成交易日及以前的数据。"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo

from quant_pattern_scan import number, query_iwencai

STRATEGY = "single-wave-acceleration-v1"
DATE_RETURN = re.compile(r"^涨跌幅(?:[:：]前复权)?\[(\d{8})\]$")
RANGE_RETURN = re.compile(r"^涨跌幅(?:[:：]前复权)?\[(\d{8})-(\d{8})\]$")


def dated(row: dict, prefix: str, date: str) -> float | None:
    return number(row.get(f"{prefix}[{date}]"))


def feature(row: dict, as_of: str, start: str) -> dict | None:
    code, name = row.get("股票代码"), row.get("股票简称")
    if not isinstance(code, str) or not isinstance(name, str) or "ST" in name.upper():
        return None
    cap = dated(row, "总市值", as_of)
    close = dated(row, "收盘价_前复权", as_of)
    close = close if close is not None else dated(row, "收盘价", as_of)
    ma5, ma20, ma60 = (dated(row, f"ma{n}", as_of) for n in (5, 20, 60))
    high = number(row.get(f"最高价最大值[{start}-{as_of}]"))
    low = number(row.get(f"最低价最小值[{start}-{as_of}]"))
    volume, volume20 = dated(row, "成交量", as_of), dated(row, "vol20", as_of)
    day_return = dated(row, "涨跌幅", as_of)
    range_return = next((number(value) for key, value in row.items()
                         if (match := RANGE_RETURN.fullmatch(key))
                         and match[1] == start and match[2] == as_of), None)
    pulses: list[tuple[str, float]] = []
    for key, value in row.items():
        match = DATE_RETURN.fullmatch(key)
        pulse = number(value)
        if match and start <= match[1] < as_of and pulse is not None and pulse >= 9:
            pulses.append((match[1], pulse))
    pulses.sort()
    if (cap is None or close is None or ma5 is None or ma20 is None or ma60 is None
            or high is None or low is None or volume is None or volume20 is None
            or day_return is None or range_return is None or not pulses):
        return None
    if min(cap, close, ma5, ma20, ma60, high, low, volume, volume20) <= 0:
        return None

    ma20_gap = (close / ma20 - 1) * 100
    near_high = close / high * 100
    volume_ratio = volume / volume20
    # Single-wave stage: an earlier impulse, continued gain, trend alignment,
    # and price near the short-term high without using a limit-up climax bar.
    matched = (
        cap > 8e9 and 20 <= range_return <= 60
        and close > ma5 > ma20 > ma60
        and 5 <= ma20_gap <= 35
        and 90 <= near_high <= 102
        and -5 <= day_return < 9.5
        and volume_ratio >= 0.75
    )
    if not matched:
        return None

    return_pct = (close / low - 1) * 100
    # Analog distance is descriptive, calibrated to CanSino's 2026-09-29 setup;
    # it is not a probability, expected return, or buy signal.
    analog_score = max(0, round(
        100 - abs(range_return - 35.23)
        - 1.5 * abs(ma20_gap - 18.28)
        - abs(near_high - 96.32), 1
    ))
    return {
        "code": code, "name": name, "as_of": as_of,
        "market_cap_yuan": cap, "close": close, "daily_return_pct": day_return,
        "runup_pct": round(range_return, 2), "ma5": ma5, "ma20": ma20, "ma60": ma60,
        "ma20_gap_pct": round(ma20_gap, 2), "range_high": high, "range_low": low,
        "close_to_range_high_pct": round(near_high, 2),
        "rise_from_range_low_pct": round(return_pct, 2),
        "volume_ratio_20d": round(volume_ratio, 2),
        "prior_impulse_dates": [date for date, _ in pulses],
        "analog_score": analog_score,
    }


def run(as_of: str, output: Path) -> dict:
    day = dt.date.fromisoformat(as_of)
    now = dt.datetime.now(ZoneInfo("Asia/Shanghai"))
    if day > now.date() or (day == now.date() and now.hour < 15):
        raise ValueError("--as-of must be a completed trading day; intraday dates are rejected")
    start_day = day - dt.timedelta(days=13)
    prev_day = day - dt.timedelta(days=1)
    start, t = start_day.strftime("%Y%m%d"), day.strftime("%Y%m%d")
    def zh_date(value: dt.date) -> str:
        return f"{value.year}年{value.month}月{value.day}日"
    query = (
        f"{zh_date(day)} A股非ST 总市值大于80亿元 "
        f"{zh_date(start_day)}至{zh_date(day)}涨幅大于20% "
        f"{zh_date(start_day)}至{zh_date(prev_day)}单日涨幅超过9% "
        f"{zh_date(day)}收盘价大于20日均线 "
        f"5日均线大于20日均线 20日均线大于60日均线 "
        f"{zh_date(day)}涨跌幅 {zh_date(day)}成交量 {zh_date(day)}20日均量 "
        f"{zh_date(start_day)}至{zh_date(day)}最高价 最低价"
    )
    meta, rows = query_iwencai(query, limit=100, timeout=90)
    try:
        expected = int(meta.get("code_count", -1))
    except (TypeError, ValueError) as exc:
        raise RuntimeError("iwencai returned an invalid code_count") from exc
    if len(rows) != expected or not rows:
        raise RuntimeError(f"incomplete or empty candidate input: {len(rows)}/{expected}")
    results = [item for row in rows if (item := feature(row, t, start))
               and item["code"] != "688185.SH"]
    results.sort(key=lambda item: (-item["analog_score"], -item["runup_pct"], item["code"]))
    report = {
        "strategy_id": STRATEGY, "strategy_version": "1.0.0",
        "signal_as_of": as_of, "data_cutoff": f"{as_of}T15:00:00+08:00",
        "retrieved_at": now.isoformat(), "source": "同花顺问财",
        "source_url": "https://www.iwencai.com/unifiedwap/chat",
        "caliber": "前复权OHLC、均线；总市值与日线均按signal_as_of",
        "calibration_excluded": "688185.SH",
        "calendar_window_start": f"{day - dt.timedelta(days=13):%Y-%m-%d}",
        "query": query,
        "query_conditions": meta.get("chunks_info"),
        "prefilter_count": expected, "received_count": len(rows),
        "matched_count": len(results), "results": results,
        "limitations": [
            "The reference is one realized CanSino episode; shape similarity is not a forecast or validated hit rate.",
            "Exclude all data after data_cutoff. Vendor date-range semantics are recorded and need spot-checking against raw K-lines.",
            "This screen is technical only; confirm sector breadth, financial quality, catalysts, valuation, and liquidity separately.",
            "A single-day limit-up or rumor is not evidence of a sustainable second leg.",
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def self_test() -> None:
    row = {
        "股票代码": "688185.SH", "股票简称": "康希诺",
        "总市值[20260929]": 13.33e9,
        "涨跌幅[20260916-20260929]": 35.225,
        "收盘价_前复权[20260929]": 85.53,
        "ma5[20260929]": 83.726, "ma20[20260929]": 72.312, "ma60[20260929]": 62.121,
        "最高价最大值[20260916-20260929]": 88.8,
        "最低价最小值[20260916-20260929]": 62.35,
        "涨跌幅[20260922]": 10.0469, "涨跌幅[20260929]": -1.121,
        "成交量[20260929]": 9_459_004, "vol20[20260929]": 9_485_535,
        "最新涨跌幅": 20, "收盘价_前复权[20260930]": 102.64,
    }
    result = feature(row, "20260929", "20260916")
    assert result and result["daily_return_pct"] < 9.5
    row["涨跌幅[20260922]"] = 8
    assert feature(row, "20260929", "20260916") is None
    row["涨跌幅[20260922]"] = 10.0469
    row["涨跌幅[20260929]"] = 20
    assert feature(row, "20260929", "20260916") is None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", help="Completed trading day, YYYY-MM-DD; never uses today's intraday move")
    parser.add_argument("--output-dir", default="deliverables/quant-pattern")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("self-test: ok")
        return
    if not args.as_of:
        parser.error("--as-of is required")
    output = Path(args.output_dir) / f"{STRATEGY}_{args.as_of.replace('-', '')}.json"
    report = run(args.as_of, output)
    print(json.dumps({"path": str(output), "prefilter_count": report["prefilter_count"],
                      "matched_count": report["matched_count"],
                      "top": [{"code": x["code"], "name": x["name"],
                               "analog_score": x["analog_score"]}
                              for x in report["results"][:10]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
