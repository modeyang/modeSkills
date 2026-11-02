#!/usr/bin/env python3
"""同花顺问财：扫描大市值突破+动量形态。

只使用标准库。API Key 从 IWENCAI_API_KEY 或 ~/.config/openclaw/env 读取，
不会写入输出或日志。
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import http.client
import json
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any

API_URL = "https://openapi.iwencai.com/v1/query2data"
SKILL_ID = "hithink-astock-selector"
SKILL_VERSION = "1.0.0"
QUERY = (
    "A股非ST 总市值大于80亿元 收盘价创60日新高 "
    "收盘价大于5日均线 5日均线大于10日均线 "
    "收盘价大于30日均线 收盘价大于60日均线 "
    "今日涨幅大于2% 成交量大于20日均量的1.3倍 MACD红柱放大"
)

NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[Ee][-+]?\d+)?")
DATE_RE = re.compile(r"\[(20\d{6})\]")


def load_api_key() -> str:
    key = os.environ.get("IWENCAI_API_KEY", "").strip()
    if key:
        return key

    env_file = Path.home() / ".config" / "openclaw" / "env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            if line.startswith("IWENCAI_API_KEY="):
                return line.split("=", 1)[1].strip().strip("'\"")
    raise RuntimeError("IWENCAI_API_KEY 未设置；请在环境变量或 ~/.config/openclaw/env 中配置")


def number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            return float(value)
        match = NUM_RE.search(str(value).replace(",", ""))
        return float(match.group()) if match else None
    except (ValueError, OverflowError):
        return None


def dated_value(row: dict[str, Any], *prefixes: str) -> tuple[float | None, str | None]:
    candidates: list[tuple[str, Any, str]] = []
    for key, value in row.items():
        key_text = str(key)
        date_match = DATE_RE.search(key_text)
        if not date_match:
            continue
        bare = key_text[: date_match.start()].lower()
        if any(bare.startswith(prefix.lower()) for prefix in prefixes):
            candidates.append((key_text, value, date_match.group(1)))
    if not candidates:
        return None, None
    key, value, date_text = sorted(candidates, key=lambda item: item[2])[-1]
    return number(value), date_text


def value_by_prefix(row: dict[str, Any], *prefixes: str) -> float | None:
    for key, value in row.items():
        key_text = str(key).lower()
        if any(key_text.startswith(prefix.lower()) for prefix in prefixes):
            parsed = number(value)
            if parsed is not None:
                return parsed
    return None


def bool_by_prefix(row: dict[str, Any], *prefixes: str) -> bool:
    for key, value in row.items():
        if any(str(key).lower().startswith(prefix.lower()) for prefix in prefixes):
            if isinstance(value, bool):
                return value
            return str(value).strip().lower() in {"true", "1", "是", "yes"}
    return False


def normalise(row: dict[str, Any]) -> dict[str, Any]:
    close, date_text = dated_value(row, "收盘价_前复权", "收盘价[")
    open_, _ = dated_value(row, "开盘价_前复权", "开盘价[")
    high, _ = dated_value(row, "最高价_前复权", "最高价[")
    low, _ = dated_value(row, "最低价_前复权", "最低价[")
    ma5, _ = dated_value(row, "ma5")
    ma10, _ = dated_value(row, "ma10")
    ma30, _ = dated_value(row, "ma30")
    ma60, _ = dated_value(row, "ma60")
    volume, _ = dated_value(row, "成交量")
    vol20, _ = dated_value(row, "vol20")
    change, _ = dated_value(row, "涨跌幅")

    # API 的前缀匹配无法区分“收盘价[日期]”，所以回退到普通字段。
    close = close if close is not None else value_by_prefix(row, "最新价")
    change = change if change is not None else value_by_prefix(row, "最新涨跌幅")
    rng = (high - low) if high is not None and low is not None else None
    body_ratio = abs(close - open_) / rng if close is not None and open_ is not None and rng else None
    clv = (close - low) / rng if close is not None and low is not None and rng else None
    upper_shadow_ratio = (
        (high - max(open_, close)) / rng
        if high is not None and open_ is not None and close is not None and rng
        else None
    )
    volume_ratio = volume / vol20 if volume is not None and vol20 else None

    flags = {
        "breakout_60d": True,  # 已由问财条件“收盘价创60日新高”过滤
        "trend_stack": bool(close is not None and ma5 is not None and ma10 is not None and close > ma5 > ma10),
        "above_ma30": bool(close is not None and ma30 is not None and close > ma30),
        "above_ma60": bool(close is not None and ma60 is not None and close > ma60),
        "daily_gain": bool(change is not None and change > 2),
        "volume_confirmed": bool(volume_ratio is not None and volume_ratio >= 1.3),
        "macd_expanding": bool_by_prefix(row, "macd红柱放大"),
        "strong_body": bool(body_ratio is not None and body_ratio >= 0.60),
        "strong_close": bool(clv is not None and clv >= 0.75),
    }
    weights = {
        "breakout_60d": 20,
        "trend_stack": 15,
        "above_ma30": 10,
        "above_ma60": 10,
        "daily_gain": 10,
        "volume_confirmed": 15,
        "macd_expanding": 10,
        "strong_body": 5,
        "strong_close": 5,
    }

    def first(*keys: str) -> Any:
        for key in keys:
            if key in row:
                return row[key]
        return None

    score = sum(weights[name] for name, passed in flags.items() if passed)
    near_match = bool(
        flags["breakout_60d"]
        and flags["trend_stack"]
        and flags["above_ma30"]
        and flags["above_ma60"]
        and flags["daily_gain"]
        and flags["volume_confirmed"]
        and flags["macd_expanding"]
        and body_ratio is not None
        and body_ratio >= 0.60
        and clv is not None
        and clv >= 0.65
        and upper_shadow_ratio is not None
        and upper_shadow_ratio <= 0.35
    )
    return {
        "code": first("股票代码"),
        "name": first("股票简称"),
        "as_of": date_text,
        "market_cap_yuan": number(next((v for k, v in row.items() if str(k).startswith("总市值[")), None)),
        "close": close,
        "change_pct": change,
        "open": open_,
        "high": high,
        "low": low,
        "ma5": ma5,
        "ma10": ma10,
        "ma30": ma30,
        "ma60": ma60,
        "volume": volume,
        "vol20": vol20,
        "volume_ratio": volume_ratio,
        "body_ratio": body_ratio,
        "close_location_value": clv,
        "upper_shadow_ratio": upper_shadow_ratio,
        "macd_expanding": flags["macd_expanding"],
        "score": score,
        "strong_match": all(flags[name] for name in ("breakout_60d", "trend_stack", "above_ma30", "above_ma60", "daily_gain", "volume_confirmed", "macd_expanding", "strong_body", "strong_close")),
        "near_match": near_match,
        "flags": flags,
    }


def query_iwencai(query: str, limit: int = 100, timeout: int = 90) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    key = load_api_key()
    rows: list[dict[str, Any]] = []
    page = 1
    first_response: dict[str, Any] | None = None
    while True:
        payload = {
            "query": query,
            "page": str(page),
            "limit": str(limit),
            "is_cache": "1",
            "expand_index": "true",
        }
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "X-Claw-Call-Type": "normal" if page == 1 else "retry",
            "X-Claw-Skill-Id": SKILL_ID,
            "X-Claw-Skill-Version": SKILL_VERSION,
            "X-Claw-Plugin-Id": "none",
            "X-Claw-Plugin-Version": "none",
            "X-Claw-Trace-Id": secrets.token_hex(32),
        }
        connection = http.client.HTTPSConnection("openapi.iwencai.com", timeout=timeout)
        try:
            connection.request("POST", "/v1/query2data", json.dumps(payload).encode(), headers)
            response = connection.getresponse()
            body = response.read().decode("utf-8")
            if response.status >= 400:
                raise RuntimeError(f"HTTP {response.status}: {body[:300]}")
            result = json.loads(body)
        finally:
            connection.close()
        if first_response is None:
            first_response = result
        page_rows = result.get("datas", []) or []
        rows.extend(page_rows)
        try:
            count = int(result.get("code_count", len(rows)) or 0)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("问财返回无效 code_count") from exc
        if len(rows) >= count or not page_rows:
            if len(rows) < count:
                raise RuntimeError(f"问财分页不完整: {len(rows)}/{count}")
            return first_response or result, rows
        page += 1


def write_outputs(report: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = report["as_of"] or dt.date.today().strftime("%Y%m%d")
    json_path = output_dir / f"quant_pattern_scan_{stamp}.json"
    csv_path = output_dir / f"quant_pattern_scan_{stamp}.csv"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = [
        "code", "name", "as_of", "market_cap_yuan", "close", "change_pct",
        "ma5", "ma10", "ma30", "ma60", "volume_ratio", "body_ratio",
        "close_location_value", "upper_shadow_ratio", "score", "strong_match", "near_match",
    ]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in report["results"]:
            writer.writerow({field: row.get(field) for field in fields})
    return json_path, csv_path


def self_test() -> None:
    row = {
        "股票代码": "000001.SZ", "股票简称": "测试",
        "总市值[20260928]": 10000000000,
        "收盘价_前复权[20260928]": "15.27", "开盘价_前复权[20260928]": "14.84",
        "最高价_前复权[20260928]": "15.38", "最低价_前复权[20260928]": "14.81",
        "ma5[20260928]": "14.65", "ma10[20260928]": "14.549",
        "ma30[20260928]": "14.208", "ma60[20260928]": "14.155",
        "成交量[20260928]": 35_000_000, "vol20[20260928]": 24_000_000,
        "涨跌幅[20260928]": 2.7, "macd红柱放大[20260928]": True,
    }
    result = normalise(row)
    assert result["as_of"] == "20260928"
    assert round(result["body_ratio"], 3) == 0.754
    assert round(result["close_location_value"], 3) == 0.807
    assert result["strong_match"]
    assert result["near_match"]


def main() -> int:
    parser = argparse.ArgumentParser(description="用同花顺问财扫描大市值突破动量形态")
    parser.add_argument("--output-dir", default="deliverables/quant-pattern")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("self-test: ok")
        return 0

    try:
        first_response, raw_rows = query_iwencai(QUERY, args.limit, args.timeout)
    except Exception as exc:
        print(f"scan failed: {exc}", file=sys.stderr)
        return 1

    results = sorted((normalise(row) for row in raw_rows), key=lambda row: (-row["score"], -(row["market_cap_yuan"] or 0)))
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    report = {
        "source": "同花顺问财",
        "retrieved_at": now.isoformat(),
        "intraday_provisional": now.hour < 15,
        "source_url": "https://www.iwencai.com/unifiedwap/chat",
        "query": QUERY,
        "as_of": (results[0]["as_of"] if results else None),
        "market_cap_floor_yuan": 8_000_000_000,
        "core_count": len(results),
        "strong_match_count": sum(bool(row["strong_match"]) for row in results),
        "near_match_count": sum(bool(row["near_match"]) for row in results),
        "query_meta": {key: first_response.get(key) for key in ("code_count", "chunks_info", "trace_id") if key in first_response},
        "results": results,
        "note": "核心条件由同花顺问财过滤；body_ratio、close_location_value、score为本脚本基于问财返回的前复权OHLCV二次计算。交易时段内的当日收盘字段是最新价/临时值，收盘后应重跑确认。",
    }
    json_path, csv_path = write_outputs(report, Path(args.output_dir))
    print(json.dumps({"json": str(json_path), "csv": str(csv_path), "core_count": len(results), "strong_match_count": report["strong_match_count"], "near_match_count": report["near_match_count"]}, ensure_ascii=False))
    for row in results:
        print(f"{row['code']} {row['name']} score={row['score']} strong={row['strong_match']} near={row['near_match']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
