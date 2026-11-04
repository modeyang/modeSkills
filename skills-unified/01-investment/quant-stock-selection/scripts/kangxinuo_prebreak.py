#!/usr/bin/env python3
"""康希诺二次启动前形态研究扫描：只用指定历史收盘日及之前字段。"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

from quant_pattern_scan import number, query_iwencai

STRATEGY = "post-pulse-recovery-v1"
WINDOW = re.compile(r"^最高价最大值\[(\d{8})-(\d{8})\]$")
LOW_WINDOW = re.compile(r"^最低价最小值\[(\d{8})-(\d{8})\]$")
PULSE = re.compile(r"^涨跌幅\[(\d{8})\]$")


def select(row: dict, as_of: str) -> dict | None:
    code, name = row.get("股票代码"), row.get("股票简称")
    if not isinstance(code, str) or not isinstance(name, str) or "ST" in name.upper():
        return None
    def dated(prefix: str) -> float | None:
        return number(row.get(f"{prefix}[{as_of}]"))

    cap, close = dated("总市值"), dated("收盘价_前复权")
    ma5, ma20, ma60 = dated("ma5"), dated("ma20"), dated("ma60")
    highs = sorted(
        (start, number(value)) for key, value in row.items()
        if (match := WINDOW.fullmatch(key)) and (start := match[1]) and match[2] == as_of
    )
    lows = sorted((start, number(value)) for key, value in row.items()
                  if (match := LOW_WINDOW.fullmatch(key)) and (start := match[1]) and match[2] == as_of)
    # A pulse must predate T; T-day gains never qualify the setup.
    pulses = [(match[1], number(value)) for key, value in row.items()
              if (match := PULSE.fullmatch(key)) and match[1] < as_of]
    if (cap is None or close is None or ma5 is None or ma20 is None or ma60 is None
            or min(cap, close, ma5, ma20, ma60) <= 0 or len(highs) < 2 or not lows):
        return None
    h30, h10, l10 = highs[0][1], highs[-1][1], lows[-1][1]
    if (h30 is None or h10 is None or l10 is None or min(h30, h10, l10) <= 0
            or not any(v is not None and v >= 9 for _, v in pulses)):
        return None
    drawdown = 1 - close / h30
    stretch = close / ma20 - 1
    recovery = close / h10
    if not (cap > 8e9 and close > ma5 > ma20 > ma60 and l10 < .95 * ma20
            and .05 <= drawdown <= .25 and .05 <= stretch <= .30
            and .90 <= recovery <= 1.01):
        return None
    # 相似度只衡量相对价格形状，不预测上涨概率；锚点为康希诺9/29的数据。
    similarity = max(0, round(100 - 250 * abs(drawdown - .114)
                              - 120 * abs(stretch - .183)
                              - 80 * abs(recovery - .963), 1))
    return {"code": code, "name": name, "as_of": as_of,
            "market_cap_yuan": cap, "close": close, "ma5": ma5, "ma20": ma20,
            "ma60": ma60, "prior_30d_high": h30, "prior_10d_high": h10,
            "prior_10d_low": l10, "washout_to_ma20_pct": round((l10 / ma20 - 1) * 100, 2),
            "peak_drawdown_pct": round(drawdown * 100, 2),
            "above_ma20_pct": round(stretch * 100, 2),
            "recovery_to_10d_high_pct": round(recovery * 100, 2),
            "pulse_dates": [date for date, value in pulses if value is not None and value >= 9],
            "similarity": similarity}


def run(as_of: str, output: Path) -> dict:
    day = dt.date.fromisoformat(as_of)
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    if day > now.date() or (day == now.date() and now.hour < 15):
        raise ValueError("--as-of 必须是已完成交易日；当前交易日15:00前不可扫描")
    stamp = day.strftime("%Y%m%d")
    query = (f"{as_of} A股非ST 总市值大于80亿元 近30日有单日涨幅超过9% "
             f"{as_of}收盘价大于20日均线 20日均线大于60日均线 "
             f"近30日最高价 近10日最高价 近10日最低价 {as_of}MA5 MA20 MA60")
    meta, rows = query_iwencai(query, limit=100, timeout=90)
    try:
        expected = int(meta.get("code_count", -1))
    except (TypeError, ValueError) as exc:
        raise RuntimeError("问财返回无效 code_count") from exc
    if len(rows) != expected or not rows:
        raise RuntimeError(f"不完整或空股票池: {len(rows)}/{expected}")
    matches = [candidate for row in rows if (candidate := select(row, stamp))
               and candidate["code"] != "688185.SH"]
    matches.sort(key=lambda item: (-item["similarity"], item["code"]))
    report = {"strategy_id": STRATEGY, "strategy_version": "1.0.0",
              "signal_as_of": as_of, "data_cutoff": f"{as_of}T15:00:00+08:00",
              "retrieved_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(),
              "source": "同花顺问财", "caliber": "前复权日线 / 当日历史总市值",
              "query": query, "query_conditions": meta.get("chunks_info"),
              "prefilter_count": expected, "received_count": len(rows),
              "matched_count": len(matches), "calibration_excluded": "688185.SH",
              "results": matches,
              "limitations": ["问财近30日条件和最高价由服务端解析，仍需原始K线复核。",
                              "ST、停牌、上市天数、行业宽度须单独核验。",
                              "相似度是单样本形态距离，不是预期收益或命中率。",
                              "康希诺仅作校准样本，不计入候选。",
                              "任何晚于data_cutoff的价格、涨幅和事件均未参与筛选。"]}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def self_test() -> None:
    row = {"股票代码": "688185.SH", "股票简称": "康希诺",
           "总市值[20260929]": 13.33e9, "收盘价_前复权[20260929]": 85.53,
           "ma5[20260929]": 83.726, "ma20[20260929]": 72.312,
           "ma60[20260929]": 62.121,
           "最高价最大值[20260818-20260929]": 96.52,
           "最高价最大值[20260915-20260929]": 88.8,
           "最低价最小值[20260915-20260929]": 62.35,
           "涨跌幅[20260922]": 10.05, "最新涨跌幅": 20,
           "收盘价_前复权[20260930]": 102.64}
    selected = select(row, "20260929")
    assert selected and selected["close"] == 85.53 and selected["similarity"] > 99
    row["最新涨跌幅"] = -20
    row["收盘价_前复权[20260930]"] = 1
    assert select(row, "20260929") == selected
    row.pop("涨跌幅[20260922]")
    row["涨跌幅[20260929]"] = 20
    assert select(row, "20260929") is None
    row["涨跌幅[20260922]"] = 10.05
    del row["ma20[20260929]"]
    assert select(row, "20260929") is None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=False, help="已完成交易日 YYYY-MM-DD；不使用当前日数据")
    parser.add_argument("--output-dir", default="deliverables/quant-pattern")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("self-test: ok")
        return
    if not args.as_of:
        parser.error("请指定 --as-of 已完成交易日，防止误用盘中行情")
    path = Path(args.output_dir) / f"{STRATEGY}_{args.as_of.replace('-', '')}.json"
    report = run(args.as_of, path)
    print(json.dumps({"path": str(path), "received": report["received_count"],
                      "matched": report["matched_count"],
                      "top": [{"code": r["code"], "name": r["name"],
                               "similarity": r["similarity"]} for r in report["results"][:10]]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
