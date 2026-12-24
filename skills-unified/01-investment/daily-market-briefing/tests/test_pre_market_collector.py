#!/usr/bin/env python3
"""Fully offline unit tests for pre_market_collector.py (zero network/DB).

Covers:
  1. Full trading day collection (indices, breadth+median_pct, industry/concept
     Top10, 2-day matched pools, strict intersection 2+ promotion rate ST/non-ST,
     reason_tags, Tencent+Yahoo+Eastmoney overseas, FinAgent clues, serial hithink
     guarantee, schema validation, and public-safe HTML rendering).
  2. Non-trading holiday skeleton (`is_trading_day=False`, `market_status="A股休市"`).
  3. Limit-up / limit-break pool overlap red-line (refuses break_rate, logs anomaly & gap).
  4. >= 09:15 CST point-in-time gate (blocks by default, allows with explicit
     `--allow-intraday-rehearsal` notice/gap).
  5. Yahoo HTTP 429 graceful degradation.
  6. Tencent US stale (>7d) and lagging-date row filtering.
  7. `^TNX` yield delta formatted strictly in basis points (`+X.Xbp`), never `%`.
  8. Monday 07:30 continuous futures electronic-session guard.
  9. Missing / `ok: false` FinAgent graceful degradation & legacy calendar fallback.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from zoneinfo import ZoneInfo

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pre_market_collector as collector  # noqa: E402
from pre_market_renderer import audit_rendered_html, render_from_json  # noqa: E402
from schema import validate_pre_market_data  # noqa: E402

SHANGHAI = ZoneInfo("Asia/Shanghai")


def _build_mock_hithink(
    *,
    prev_date: str = "2026-12-23",
    prev2_date: str = "2026-12-22",
    overlap_broken: bool = False,
    concurrency_tracker: dict[str, int] | None = None,
):
    prev_ms = str(collector.date_to_shanghai_midnight_ms(prev_date))
    prev2_ms = str(collector.date_to_shanghai_midnight_ms(prev2_date))
    lock = threading.Lock()

    industry_items = [
        {"thscode": f"881{i:03d}.TI", "name": f"样本行业{i:02d}"}
        for i in range(1, 16)
    ]
    concept_items = [
        {"thscode": f"885{i:03d}.TI", "name": f"样本概念{i:02d}"}
        for i in range(1, 16)
    ]

    def _call(args: list[str], timeout: float = 20.0) -> dict:
        if concurrency_tracker is not None:
            with lock:
                concurrency_tracker["active"] += 1
                concurrency_tracker["max_active"] = max(
                    concurrency_tracker["max_active"], concurrency_tracker["active"]
                )
        try:
            if args[:2] == ["index", "snapshot"]:
                codes = args[args.index("--thscodes") + 1].split(",")
                items = []
                for idx, code in enumerate(codes):
                    if code in collector.CORE_INDEX_NAMES:
                        items.append(
                            {
                                "thscode": code,
                                "last_price": 3500.0 + idx * 100.0,
                                "price_change_ratio_pct": round(-0.68 - idx * 0.3, 4),
                                "turnover": 1.2e11 + idx * 1e10,
                            }
                        )
                    else:
                        num = int(code[3:6])
                        items.append(
                            {
                                "thscode": code,
                                "price_change_ratio_pct": round((num - 8) * 0.75, 4),
                            }
                        )
                return {"item": items, "total": len(items)}

            if args[:2] == ["market", "snapshot"]:
                offset = int(args[args.index("--offset") + 1])
                if offset > 0:
                    return {"item": [], "total": 6}
                return {
                    "total": 6,
                    "item": [
                        {"thscode": "000001.SZ", "price_change_ratio_pct": 2.0, "turnover": 1e9},
                        {"thscode": "000002.SZ", "price_change_ratio_pct": 0.0, "turnover": 1e9},
                        {"thscode": "000003.SZ", "price_change_ratio_pct": -1.0, "turnover": 2e9},
                        {"thscode": "000004.SZ", "price_change_ratio_pct": -2.0, "turnover": 2e9},
                        {"thscode": "000005.SZ", "price_change_ratio_pct": -3.0, "turnover": 3e9},
                        {"thscode": "000006.SZ", "price_change_ratio_pct": None, "turnover": 0},
                    ],
                }

            if args[:2] == ["index", "catalog"]:
                tag = args[args.index("--tag") + 1]
                return {"item": industry_items if tag == "industry" else concept_items}

            if args[:2] == ["special", "limit-up-pool"]:
                dms = args[args.index("--date-ms") + 1]
                if dms == prev_ms:
                    return {
                        "pagination": {"total": 4, "pages": 1, "size": 200, "page": 1},
                        "item": [
                            {
                                "thscode": "000573.SZ",
                                "name": "粤宏远A",
                                "is_st": False,
                                "continue_day_cnt": 5,
                                "limit_up_reason": "机器人+精密传动",
                                "seal_money": 2e8,
                            },
                            {
                                "thscode": "000795.SZ",
                                "name": "英洛华",
                                "is_st": False,
                                "continue_day_cnt": 2,
                                "limit_up_reason": "机器人+稀土",
                                "seal_money": 1.5e8,
                            },
                            {
                                "thscode": "003043.SZ",
                                "name": "华亚智能",
                                "is_st": False,
                                "continue_day_cnt": 1,
                                "limit_up_reason": "半导体设备+增资扩产",
                                "seal_money": 9e7,
                            },
                            {
                                "thscode": "002514.SZ",
                                "name": "*ST样本",
                                "is_st": True,
                                "continue_day_cnt": 1,
                                "limit_up_reason": "机器人",
                                "seal_money": 1e7,
                            },
                        ],
                    }
                if dms == prev2_ms:
                    return {
                        "pagination": {"total": 4, "pages": 1, "size": 200, "page": 1},
                        "item": [
                            {
                                "thscode": "000573.SZ",
                                "name": "粤宏远A",
                                "is_st": False,
                                "continue_day_cnt": 4,
                                "limit_up_reason": "机器人",
                            },
                            {
                                "thscode": "600111.SH",
                                "name": "未晋级A",
                                "is_st": False,
                                "continue_day_cnt": 2,
                                "limit_up_reason": "算力",
                            },
                            {
                                "thscode": "002999.SZ",
                                "name": "*ST未晋级",
                                "is_st": True,
                                "continue_day_cnt": 2,
                                "limit_up_reason": "壳资源",
                            },
                            {
                                "thscode": "000795.SZ",
                                "name": "英洛华",
                                "is_st": False,
                                "continue_day_cnt": 1,
                                "limit_up_reason": "机器人",
                            },
                        ],
                    }

            if args[:2] == ["special", "limit-down-pool"]:
                return {
                    "pagination": {"total": 2, "pages": 1, "size": 200, "page": 1},
                    "item": [
                        {"thscode": "000078.SZ", "name": "ST海王", "is_st": True},
                        {"thscode": "300001.SZ", "name": "样本跌停", "is_st": False},
                    ],
                }

            if args[:2] == ["special", "limit-break-pool"]:
                dms = args[args.index("--date-ms") + 1]
                items = [{"thscode": "002338.SZ", "name": "奥普光电"}]
                if overlap_broken and dms == prev_ms:
                    items.append({"thscode": "000573.SZ", "name": "粤宏远A"})
                return {
                    "pagination": {"total": len(items), "pages": 1, "size": 200, "page": 1},
                    "item": items,
                }

            raise RuntimeError(f"unexpected hithink call: {args}")
        finally:
            if concurrency_tracker is not None:
                with lock:
                    concurrency_tracker["active"] -= 1

    return _call


def _tx_us_line(sym: str, name: str, last: float, pct: float, us_date: str) -> str:
    fields = [""] * 35
    fields[1] = name
    fields[3] = f"{last:.2f}"
    fields[4] = f"{last / (1 + pct / 100):.2f}"
    fields[30] = f"{us_date} 16:00:01"
    fields[32] = f"{pct:.2f}"
    return f'v_{sym}="{"~".join(fields)}";'


def _yahoo_json(
    sym: str,
    tz: str,
    bars: list[tuple[dt.datetime, float]],
) -> str:
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {
                            "symbol": sym,
                            "exchangeTimezoneName": tz,
                            "chartPreviousClose": bars[0][1],
                        },
                        "timestamp": [int(d.timestamp()) for d, _ in bars],
                        "indicators": {"quote": [{"close": [p for _, p in bars]}]},
                    }
                ]
            }
        }
    )


def _build_mock_http(
    *,
    us_date: str = "2026-12-23",
    override_us_dates: dict[str, str] | None = None,
    yahoo_429_symbols: set[str] | None = None,
    monday_futures: bool = False,
):
    ov_dates = override_us_dates or {}
    y429 = yahoo_429_symbols or set()
    ny = ZoneInfo("America/New_York")
    chi = ZoneInfo("America/Chicago")

    def _get(
        url: str,
        *,
        timeout: float = 8.0,
        encoding: str = "utf-8",
        headers: dict[str, str] | None = None,
    ) -> str:
        if "qt.gtimg.cn" in url:
            lines = []
            for sym, _, name, is_idx in collector.TENCENT_US_SPECS:
                dt_str = ov_dates.get(sym, us_date)
                lines.append(
                    _tx_us_line(
                        sym,
                        name,
                        25028.96 if is_idx else 140.81,
                        1.14 if is_idx else 2.35,
                        dt_str,
                    )
                )
            return "\n".join(lines)

        if "query1.finance.yahoo.com" in url:
            for sym, _, _, kind in collector.YAHOO_SPECS:
                enc = urllib.parse.quote(sym, safe="")
                if f"/{enc}?" not in url:
                    continue
                if sym in y429:
                    raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
                if sym == "^TNX":
                    return _yahoo_json(
                        sym,
                        "America/Chicago",
                        [
                            (dt.datetime(2026, 12, 22, 15, 0, tzinfo=chi), 5.011),
                            (dt.datetime(2026, 12, 23, 15, 0, tzinfo=chi), 5.028),
                        ],
                    )
                if monday_futures and kind == "future":
                    # Fri Dec 18 + Thu Dec 17 + Sun Dec 20 evening electronic bar
                    return _yahoo_json(
                        sym,
                        "America/New_York",
                        [
                            (dt.datetime(2026, 12, 17, 16, 0, tzinfo=ny), 3734.60),
                            (dt.datetime(2026, 12, 18, 16, 0, tzinfo=ny), 3677.90),
                            (dt.datetime(2026, 12, 20, 18, 30, tzinfo=ny), 3705.00),
                        ],
                    )
                if monday_futures:
                    return _yahoo_json(
                        sym,
                        "America/New_York",
                        [
                            (dt.datetime(2026, 12, 17, 16, 0, tzinfo=ny), 9800.0),
                            (dt.datetime(2026, 12, 18, 16, 0, tzinfo=ny), 9900.0),
                        ],
                    )
                return _yahoo_json(
                    sym,
                    "America/New_York",
                    [
                        (dt.datetime(2026, 12, 22, 16, 0, tzinfo=ny), 9662.64),
                        (dt.datetime(2026, 12, 23, 16, 0, tzinfo=ny), 9831.26),
                    ],
                )
            raise RuntimeError(f"unexpected yahoo url: {url}")

        if "push2.eastmoney.com" in url:
            ts = int(dt.datetime(2026, 12, 24, 7, 30, tzinfo=SHANGHAI).timestamp())
            return json.dumps(
                {
                    "data": {
                        "diff": [
                            {"f12": "HSI", "f2": 22593.49, "f3": 1.63, "f124": ts},
                            {"f12": "HSTECH", "f2": 3592.58, "f3": 2.10, "f124": ts},
                            {"f12": "N225", "f2": 60196.63, "f3": -1.34, "f124": ts},
                            {"f12": "FTSE", "f2": 10907.42, "f3": 0.97, "f124": ts},
                            {"f12": "GDAXI", "f2": 26305.62, "f3": 1.41, "f124": ts},
                            {"f12": "CN00Y", "f2": 12697.0, "f3": -0.27, "f124": ts},
                            {"f12": "USDCNH", "f2": 6.6979, "f3": -0.17, "f124": ts},
                        ]
                    }
                }
            )

        raise RuntimeError(f"unexpected url: {url}")

    return _get


class PreMarketCollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tdir = Path(self.tmpdir.name)
        self.cal_script = self.tdir / "runtime_calendar.py"
        self.cal_script.write_text("# mock calendar script\n", encoding="utf-8")
        self.fin_script = self.tdir / "finagent_overnight_export.py"
        self.fin_script.write_text("# mock finagent script\n", encoding="utf-8")
        self.cal_cache = self.tdir / "calendar_2026.json"
        self.cal_cache.write_text(
            json.dumps(
                {
                    "year": 2026,
                    "dates_iso": [
                        "2026-12-17",
                        "2026-12-18",
                        "2026-12-21",
                        "2026-12-22",
                        "2026-12-23",
                        "2026-12-24",
                        "2026-12-25",
                    ],
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _mock_subprocess(
        self,
        *,
        is_trading_day: bool = True,
        include_prev_dates: bool = True,
        finagent_ok: bool = True,
    ):
        def _run(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            script_name = Path(argv[1]).name
            if script_name == "runtime_calendar.py":
                payload = {
                    "date": argv[argv.index("--date") + 1],
                    "is_trading_day": is_trading_day,
                    "cache_path": str(self.cal_cache),
                }
                if include_prev_dates:
                    payload["prev_trade_date"] = "2026-12-23"
                    payload["prev2_trade_date"] = "2026-12-22"
                return subprocess.CompletedProcess(
                    argv, 0 if is_trading_day else 1, json.dumps(payload), ""
                )
            if script_name == "finagent_overnight_export.py":
                self.assertIn("--trade-date", argv)
                if not finagent_ok:
                    return subprocess.CompletedProcess(
                        argv, 0, json.dumps({"ok": False, "gaps": ["db locked"]}), ""
                    )
                return subprocess.CompletedProcess(
                    argv,
                    0,
                    json.dumps(
                        {
                            "ok": True,
                            "count": 2,
                            "items": [
                                {
                                    "created_at_cst": "2026-12-24T06:15:00+08:00",
                                    "source": "x-authors",
                                    "author": "AI芯片出口讨论 (@macro_desk)",
                                    "title_or_summary": "海外博主转述出口管制议案进展。",
                                    "score": 8.5,
                                    "sentiment": "neutral",
                                    "categories": ["半导体"],
                                    "tags": ["AI"],
                                    "url": "https://x.com/example/status/1",
                                    "source_tier": "unverified",
                                },
                                {
                                    "author": "应过滤的私有项",
                                    "title_or_summary": "不应泄露",
                                    "nested": {"matched_positions": ["000001"]},
                                },
                            ],
                            "gaps": [],
                        },
                        ensure_ascii=False,
                    ),
                    "",
                )
            raise RuntimeError(f"unexpected subprocess: {argv}")

        return _run

    def test_full_trading_day_collection_serial_hithink_and_public_render(self) -> None:
        tracker = {"active": 0, "max_active": 0}
        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            finagent_script=self.fin_script,
            now=dt.datetime(2026, 12, 24, 7, 31, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(concurrency_tracker=tracker),
            http_get=_build_mock_http(),
            subprocess_runner=self._mock_subprocess(),
            sleep_fn=lambda _: None,
        )

        # Strictly serial hithink calls
        self.assertEqual(tracker["max_active"], 1)

        # Schema & structural guarantees
        ok, errs = validate_pre_market_data(skeleton)
        self.assertTrue(ok, f"Skeleton failed schema validation: {errs}")
        self.assertNotIn("kpis", skeleton["executive_summary"])
        self.assertNotIn("portfolio", skeleton)
        self.assertNotIn("chatgpt_consistency", skeleton["meta"])

        # Core 6 indices, breadth + median_pct (excludes None row), Top10 industry/concept
        self.assertEqual(len(skeleton["ashare_structure"]["indices"]), 6)
        b = skeleton["ashare_structure"]["breadth"]
        self.assertEqual(b["total"], 6)
        self.assertEqual(b["up"], 1)
        self.assertEqual(b["down"], 3)
        self.assertEqual(b["flat"], 1)
        self.assertEqual(b["missing_pct"], 1)
        self.assertEqual(b["median_pct"], -1.0)
        self.assertEqual(len(skeleton["ashare_structure"]["industries_top_up"]), 10)
        self.assertEqual(len(skeleton["ashare_structure"]["industries_top_down"]), 10)
        self.assertEqual(len(skeleton["ashare_structure"]["concepts_top_up"]), 10)
        self.assertEqual(len(skeleton["ashare_structure"]["concepts_top_down"]), 10)

        # 2-day matched pools + strict intersection 2+ promotion rate (ST & non-ST)
        sc = skeleton["hotspots"]["sentiment_compare"]
        self.assertEqual(sc["curr"]["lu"], 4)
        self.assertEqual(sc["curr"]["ld"], 2)
        self.assertEqual(sc["curr"]["broken"], 1)
        self.assertEqual(sc["curr"]["max_board"], 5)
        self.assertEqual(sc["prev"]["lu"], 4)
        self.assertIn("20.00%", sc["pool_note"])  # 1 / (4 + 1) = 20.00%
        promo = skeleton["hotspots"]["ladder"]["promotion_note"]
        # prev2 2+: all={000573, 600111, 002999} -> 1/3=33.33%; non-ST={000573, 600111} -> 1/2=50.00%
        self.assertIn("含ST 1/3 = 33.33%", promo)
        self.assertIn("非ST 1/2 = 50.00%", promo)
        self.assertEqual(skeleton["hotspots"]["reason_tags"][0], {"tag": "机器人", "count": 3})

        # Overseas: ^TNX in bp (no % in change_text, no pct key)
        tnx = next(
            x for x in skeleton["overseas"]["commodities_fx"] if x["name"] == "美债10Y收益率"
        )
        self.assertEqual(tnx["change_text"], "+1.7bp")
        self.assertNotIn("pct", tnx)
        self.assertNotIn("%", tnx["change_text"])

        # FinAgent clues filtered and marked unverified
        self.assertEqual(len(skeleton["overseas"]["unverified_items"]), 1)
        self.assertEqual(skeleton["overseas"]["unverified_items"][0]["source_tier"], "unverified")
        self.assertIn("AI芯片出口讨论", skeleton["hotspots"]["x_clues"])

        # End-to-end public-safe HTML render passes --self-check with 0 issues
        html_out = render_from_json(skeleton, public_safe=True)
        self.assertEqual(audit_rendered_html(html_out, public_safe=True), [])
        self.assertIn("中位数 <span class=\"down\">-1.00%</span>", html_out)
        self.assertNotIn("ChatGPT 简报与本地底稿一致性检查", html_out)

    def test_non_trading_day_outputs_valid_holiday_skeleton(self) -> None:
        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-26",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            finagent_script=self.tdir / "missing_finagent.py",
            skip_overseas=True,
            now=dt.datetime(2026, 12, 26, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(),
            http_get=_build_mock_http(),
            subprocess_runner=self._mock_subprocess(is_trading_day=False, include_prev_dates=False),
            sleep_fn=lambda _: None,
        )
        ok, errs = validate_pre_market_data(skeleton)
        self.assertTrue(ok, f"Holiday skeleton invalid: {errs}")
        self.assertFalse(skeleton["meta"]["is_trading_day"])
        self.assertEqual(skeleton["meta"]["market_status"], "A股休市")
        self.assertEqual(skeleton["meta"]["prev_trade_date"], "2026-12-25")
        self.assertEqual(skeleton["meta"]["prev2_trade_date"], "2026-12-24")
        html_out = render_from_json(skeleton, public_safe=True)
        self.assertEqual(audit_rendered_html(html_out, public_safe=True), [])

    def test_pool_overlap_redline_refuses_break_rate_and_logs_anomaly(self) -> None:
        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            finagent_script=self.fin_script,
            skip_overseas=True,
            skip_finagent=True,
            now=dt.datetime(2026, 12, 24, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(overlap_broken=True),
            http_get=_build_mock_http(),
            subprocess_runner=self._mock_subprocess(),
            sleep_fn=lambda _: None,
        )
        ok, errs = validate_pre_market_data(skeleton)
        self.assertTrue(ok, errs)
        self.assertTrue(any("重叠" in g and "拒算炸板率" in g for g in skeleton["audit_gaps"]))
        self.assertEqual(len(skeleton["hotspots"]["anomalies"]), 1)
        self.assertEqual(skeleton["hotspots"]["anomalies"][0]["stock"], "池重叠红灯")
        self.assertIn("已拒算炸板率", skeleton["hotspots"]["sentiment_compare"]["pool_note"])

    def test_intraday_0915_gate_blocks_without_flag_and_marks_rehearsal_with_flag(self) -> None:
        intraday_now = dt.datetime(2026, 12, 24, 9, 35, 0, tzinfo=SHANGHAI)
        with self.assertRaises(RuntimeError) as ctx:
            collector.collect_pre_market_skeleton(
                target_date="2026-12-24",
                allow_intraday_rehearsal=False,
                calendar_script=self.cal_script,
                calendar_cache_dir=self.tdir,
                skip_overseas=True,
                skip_finagent=True,
                now=intraday_now,
                hithink_call=_build_mock_hithink(),
                http_get=_build_mock_http(),
                subprocess_runner=self._mock_subprocess(),
            )
        self.assertIn("09:15", str(ctx.exception))

        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            allow_intraday_rehearsal=True,
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            skip_overseas=True,
            skip_finagent=True,
            now=intraday_now,
            hithink_call=_build_mock_hithink(),
            http_get=_build_mock_http(),
            subprocess_runner=self._mock_subprocess(),
        )
        self.assertIn("盘中演练快照，非 07:30 盘前收盘口径", skeleton["meta"]["notice"])
        self.assertTrue(any("盘中演练快照" in g for g in skeleton["audit_gaps"]))

    def test_yahoo_429_degrades_gracefully(self) -> None:
        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            skip_finagent=True,
            now=dt.datetime(2026, 12, 24, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(),
            http_get=_build_mock_http(yahoo_429_symbols={"^SOX", "GC=F"}),
            subprocess_runner=self._mock_subprocess(),
            sleep_fn=lambda _: None,
        )
        ok, errs = validate_pre_market_data(skeleton)
        self.assertTrue(ok, errs)
        self.assertTrue(any("429" in g and "^SOX" in g for g in skeleton["audit_gaps"]))
        self.assertTrue(any("429" in g and "GC=F" in g for g in skeleton["audit_gaps"]))
        # Non-429 items still present
        names = {x["name"] for x in skeleton["overseas"]["commodities_fx"]}
        self.assertIn("美债10Y收益率", names)
        self.assertIn("WTI原油", names)
        self.assertNotIn("COMEX黄金", names)

    def test_tencent_us_filters_stale_and_lagging_dates(self) -> None:
        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            skip_finagent=True,
            now=dt.datetime(2026, 12, 24, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(),
            http_get=_build_mock_http(
                us_date="2026-12-23",
                override_us_dates={
                    "usAMD": "2026-12-10",  # >7d stale
                    "usMU": "2026-12-22",   # lagging by 1 day
                },
            ),
            subprocess_runner=self._mock_subprocess(),
            sleep_fn=lambda _: None,
        )
        tech_names = {x["name"] for x in skeleton["overseas"]["tech_semi"]}
        self.assertIn("英伟达", tech_names)
        self.assertNotIn("AMD", tech_names)
        self.assertNotIn("美光", tech_names)
        self.assertTrue(any("AMD" in g and "陈旧" in g for g in skeleton["audit_gaps"]))
        self.assertTrue(any("美光" in g and "滞后" in g for g in skeleton["audit_gaps"]))

    def test_monday_premarket_drops_sunday_electronic_futures_bar(self) -> None:
        # 2026-12-21 is Monday
        skeleton = collector.collect_pre_market_skeleton(
            target_date="2026-12-21",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            skip_finagent=True,
            now=dt.datetime(2026, 12, 21, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(prev_date="2026-12-18", prev2_date="2026-12-17"),
            http_get=_build_mock_http(us_date="2026-12-18", monday_futures=True),
            subprocess_runner=self._mock_subprocess(include_prev_dates=False),
            sleep_fn=lambda _: None,
        )
        gold = next(x for x in skeleton["overseas"]["commodities_fx"] if x["name"] == "COMEX黄金")
        # Must use Fri Dec 18 close ($3,677.90 vs Thu $3,734.60 = -1.52%), NOT Sun Dec 20 ($3,705.00)
        self.assertEqual(gold["value"], "$3,677.90/oz")
        self.assertEqual(gold["pct"], -1.52)
        self.assertIn("12-18", gold["note"])
        self.assertNotIn("电子盘", gold["note"])

    def test_finagent_missing_or_error_and_legacy_calendar_fallback(self) -> None:
        # Case A: script missing
        sk1 = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            finagent_script=self.tdir / "nonexistent_finagent.py",
            skip_overseas=True,
            now=dt.datetime(2026, 12, 24, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(),
            http_get=_build_mock_http(),
            subprocess_runner=self._mock_subprocess(include_prev_dates=False),
        )
        self.assertEqual(sk1["meta"]["prev_trade_date"], "2026-12-23")
        self.assertEqual(sk1["meta"]["prev2_trade_date"], "2026-12-22")
        self.assertTrue(any("FinAgent" in g for g in sk1["audit_gaps"]))

        # Case B: script returns ok=false
        sk2 = collector.collect_pre_market_skeleton(
            target_date="2026-12-24",
            calendar_script=self.cal_script,
            calendar_cache_dir=self.tdir,
            finagent_script=self.fin_script,
            skip_overseas=True,
            now=dt.datetime(2026, 12, 24, 7, 30, 0, tzinfo=SHANGHAI),
            hithink_call=_build_mock_hithink(),
            http_get=_build_mock_http(),
            subprocess_runner=self._mock_subprocess(finagent_ok=False),
        )
        self.assertEqual(sk2["overseas"]["unverified_items"], [])
        self.assertTrue(any("db locked" in g for g in sk2["audit_gaps"]))


if __name__ == "__main__":
    unittest.main()
