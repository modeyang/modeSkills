"""Offline unit tests (including counter-intuitive hard red-light tests) for runtime_public_market.py."""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_feishu_deliver as rfd  # noqa: E402
import runtime_public_market as rpm  # noqa: E402
import runtime_state_chain as rsc  # noqa: E402


class RuntimePublicMarketTest(unittest.TestCase):
    def test_counter_intuitive_null_rows_do_not_pollute_flat_or_median(self) -> None:
        """Hard red-light: 13 None/suspended rows must never be counted into flat."""
        valid_pcts = [-6.0, -5.0, -2.0, -1.0, 0.0, 0.0, 1.5, 5.0, 7.5]
        rows: list[tuple[Any, Any]] = [(p, 100.0) for p in valid_pcts]
        # Inject 13 None/invalid/suspended rows.
        rows.extend([(None, 0.0)] * 10)
        rows.extend([("-", None), (float("nan"), 50.0), (None, None)])

        stats = rpm.compute_breadth_stats(rows, raw_count=len(rows))
        self.assertEqual(stats["raw_count"], 22)
        self.assertEqual(stats["valid_count"], 9)
        self.assertEqual(stats["null_count"], 13)
        self.assertEqual(stats["up"], 3)
        self.assertEqual(stats["down"], 4)
        self.assertEqual(stats["flat"], 2, "flat must strictly equal valid zero rows, never raw - up - down")
        self.assertEqual(stats["up"] + stats["down"] + stats["flat"], stats["valid_count"])
        self.assertEqual(stats["median_pct"], 0.0)
        self.assertEqual(stats["ge_plus_5"], 2)
        self.assertEqual(stats["le_minus_5"], 2)
        self.assertAlmostEqual(stats["down_ratio"], round(4 / 9, 6))

    def test_primary_and_fallback_indices_share_identical_schema_including_bj50(self) -> None:
        """Primary hithink (no name) and Tencent fallback (with bj899050) must match exact schema."""
        hithink_items = [
            {
                "thscode": code,
                "last_price": 3000.0 + i,
                "prev_price": 2990.0 + i,
                "open_price": 2995.0 + i,
                "high_price": 3010.0 + i,
                "low_price": 2980.0 + i,
                "price_change_ratio_pct": 0.33,
                "turnover": 100000000.0,
            }
            for i, (code, _, _) in enumerate(rpm.CORE_INDICES)
        ]

        def ht_ok(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
            return {"item": hithink_items}

        res_primary = rpm.collect_indices_leg(
            hithink_call=ht_ok,
            http_get=lambda *a, **k: "",
        )
        self.assertEqual(res_primary["source"], "hithink-finance")
        self.assertEqual(len(res_primary["indices"]), 6)

        def ht_fail(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
            raise RuntimeError("hithink timeout")

        tx_lines = []
        for i, (code, name, tx) in enumerate(rpm.CORE_INDICES):
            mkt_num = {"SH": "1", "SZ": "51", "BJ": "62"}[code.split(".")[1]]
            fields = [""] * 40
            fields[0] = mkt_num
            fields[1] = name
            fields[2] = code.split(".")[0]
            fields[3] = str(3000.0 + i)
            fields[4] = str(2990.0 + i)
            fields[5] = str(2995.0 + i)
            fields[30] = "20261223143000"
            fields[32] = "0.33"
            fields[33] = str(3010.0 + i)
            fields[34] = str(2980.0 + i)
            fields[37] = "10000"
            tx_lines.append(f'v_{tx}="' + "~".join(fields) + '";')
        tx_payload = "\n".join(tx_lines)

        res_fallback = rpm.collect_indices_leg(
            hithink_call=ht_fail,
            http_get=lambda url, **k: tx_payload,
        )
        self.assertEqual(res_fallback["source"], "tencent_qt")
        self.assertEqual(len(res_fallback["indices"]), 6)
        self.assertEqual(
            [r["code"] for r in res_primary["indices"]],
            [r["code"] for r in res_fallback["indices"]],
        )
        self.assertEqual(
            [r["name"] for r in res_primary["indices"]],
            [r["name"] for r in res_fallback["indices"]],
        )
        for p_row, f_row in zip(res_primary["indices"], res_fallback["indices"], strict=True):
            self.assertEqual(set(p_row.keys()), set(f_row.keys()))
            self.assertEqual(p_row["turnover_yuan"], f_row["turnover_yuan"])
        self.assertIn("899050.BJ", [r["code"] for r in res_fallback["indices"]])

    def test_hithink_breadth_paginates_with_offset_and_flags_truncation(self) -> None:
        calls: list[list[str]] = []

        def paged_ht(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
            calls.append(args)
            offset = int(args[args.index("--offset") + 1])
            if offset == 0:
                return {
                    "total": 4,
                    "item": [
                        {"thscode": "000001.SZ", "price_change_ratio_pct": 1.0, "turnover": 10},
                        {"thscode": "000002.SZ", "price_change_ratio_pct": -1.0, "turnover": 20},
                    ],
                }
            if offset == 2:
                return {
                    "total": 4,
                    "item": [
                        {"thscode": "000003.SZ", "price_change_ratio_pct": 0.0, "turnover": 30},
                    ],
                }
            return {"total": 4, "item": []}

        gaps: list[str] = []
        stats, total, truncated = rpm._fetch_hithink_breadth(paged_ht, gaps, page_size=2)
        assert stats is not None
        self.assertEqual(total, 4)
        self.assertTrue(truncated)
        self.assertEqual(stats["returned"], 3)
        self.assertEqual(stats["flat"], 1)
        self.assertTrue(any("截断" in g for g in gaps))
        self.assertGreaterEqual(len(calls), 2)

    def test_tencent_third_leg_deduplicates_codes_across_pages(self) -> None:
        """Hard red-light: duplicate codes across Tencent rank pages must be deduplicated."""
        def fake_http(url: str, **kwargs: Any) -> str:
            if "eastmoney" in url:
                raise RuntimeError("eastmoney blocked")
            if "offset=0" in url:
                return json.dumps({
                    "data": {
                        "total": 4,
                        "rank_list": [
                            {"code": "sz000001", "zdf": "2.0", "turnover": "100"},
                            {"code": "sz000002", "zdf": "-1.5", "turnover": "200"},
                        ],
                    }
                })
            if "offset=2" in url:
                return json.dumps({
                    "data": {
                        "total": 4,
                        "rank_list": [
                            # Duplicate of sz000001 across pages + one suspended '-' + one valid
                            {"code": "sz000001", "zdf": "2.0", "turnover": "100"},
                            {"code": "sz000003", "zdf": "-", "turnover": "0"},
                            {"code": "sz000004", "zdf": "0.0", "turnover": "50"},
                        ],
                    }
                })
            return json.dumps({"data": {"total": 4, "rank_list": []}})

        res = rpm.collect_breadth_leg(
            hithink_call=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ht down")),
            http_get=fake_http,
            sleep_fn=lambda _: None,
        )
        self.assertEqual(res["source"], "tencent_rank")
        breadth = res["breadth"]
        self.assertEqual(breadth["raw_count"], 4, "duplicate sz000001 must be removed")
        self.assertEqual(breadth["valid_count"], 3)
        self.assertEqual(breadth["null_count"], 1)
        self.assertEqual(breadth["up"], 1)
        self.assertEqual(breadth["down"], 1)
        self.assertEqual(breadth["flat"], 1)
        self.assertEqual(breadth["turnover_yuan"], 3500000.0)

    def test_pools_pagination_flags_and_sector_fallback(self) -> None:
        def fake_ht(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
            if args[:2] == ["market", "snapshot"]:
                items = [
                    {"thscode": f"00{i:04d}.SZ", "price_change_ratio_pct": -2.0 if i < 80 else 1.0, "turnover": 100.0}
                    for i in range(100)
                ]
                return {"total": 100, "item": items}
            if args[:2] == ["index", "snapshot"] and "000001.SH" in args[-1]:
                return {"item": [{"thscode": "000001.SH", "last_price": 3500, "prev_price": 3550, "open_price": 3540, "high_price": 3555, "low_price": 3490, "price_change_ratio_pct": -1.4, "turnover": 5e11}]}
            if args[:2] == ["special", "limit-up-pool"]:
                page = int(args[args.index("--page") + 1])
                if page == 1:
                    return {"item": [{"thscode": "000001.SZ", "continue_day_cnt": 1}, {"thscode": "000002.SZ", "continue_day_cnt": 3}], "pagination": {"total": 3, "pages": 2}}
                return {"item": [{"thscode": "000003.SZ", "continue_day_cnt": 1}], "pagination": {"total": 3, "pages": 2}}
            if args[:2] == ["special", "limit-down-pool"]:
                return {"item": [{"thscode": "000010.SZ"}], "pagination": {"total": 1, "pages": 1}}
            if args[:2] == ["special", "limit-break-pool"]:
                return {"item": [{"thscode": "000020.SZ"}, {"thscode": "000021.SZ"}], "pagination": {"total": 2, "pages": 1}}
            if args[:2] == ["index", "catalog"]:
                return {"item": [{"thscode": "881101.TI", "name": "种植业"}, {"thscode": "881102.TI", "name": "养殖业"}]}
            if args[:2] == ["index", "snapshot"]:
                return {"item": [{"thscode": "881101.TI", "price_change_ratio_pct": 2.1, "turnover": 1e9}, {"thscode": "881102.TI", "price_change_ratio_pct": -0.5, "turnover": 5e8}]}
            raise RuntimeError(f"unexpected {args}")

        def heatmap_down(url: str, **k: Any) -> str:
            raise OSError("connection refused")

        snap = rpm.collect_public_market(
            mode="breadth",
            slot="14:40",
            hithink_call=fake_ht,
            http_get=heatmap_down,
            now=dt.datetime(2026, 12, 23, 14, 40, tzinfo=rpm.SHANGHAI),
            sleep_fn=lambda _: None,
        )
        self.assertEqual(snap["pools"]["limit_up_count"], 3)
        self.assertEqual(snap["pools"]["limit_down_count"], 1)
        self.assertEqual(snap["pools"]["limit_break_count"], 2)
        self.assertAlmostEqual(snap["pools"]["break_rate"], 0.4)
        self.assertEqual(snap["pools"]["boards"], {"1": 2, "3": 1})
        self.assertEqual(snap["pools"]["max_board"], 3)
        self.assertTrue(snap["flags"]["red_breadth_hit"])
        self.assertTrue(snap["flags"]["break_rate_gt_35"])
        self.assertFalse(snap["flags"]["red_relay_hit"])
        self.assertTrue(snap["flags"]["any_red_light_hit"])
        self.assertEqual(snap["flags"]["market_light"], "red")
        self.assertEqual(snap["flags"]["promotion_2plus_status"], "unverified")
        self.assertNotIn("green_light", snap["flags"])
        self.assertEqual(snap["source_chain"]["sectors"], "hithink-finance(index-catalog)")
        self.assertEqual(snap["sectors"]["industry"]["top"][0]["name"], "种植业")

    @staticmethod
    def _healthy_hithink_stub(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
        if args[:2] == ["market", "snapshot"]:
            items = [
                {
                    "thscode": f"{i:06d}.SZ",
                    "price_change_ratio_pct": 0.6 if i < 2500 else -0.4,
                    "turnover": 1000000.0,
                }
                for i in range(4200)
            ]
            return {"total": 4200, "item": items}
        if args[:2] == ["index", "snapshot"]:
            return {
                "item": [
                    {
                        "thscode": code,
                        "last_price": 3200.0,
                        "prev_price": 3190.0,
                        "open_price": 3195.0,
                        "high_price": 3210.0,
                        "low_price": 3185.0,
                        "price_change_ratio_pct": 0.31,
                        "turnover": 2e11,
                    }
                    for code, _, _ in rpm.CORE_INDICES
                ]
            }
        if args[:2] == ["special", "limit-up-pool"]:
            return {"item": [{"thscode": "000001.SZ", "name": "平安银行", "is_st": False, "is_new": False, "continue_day_cnt": 2}], "pagination": {"total": 1, "pages": 1}}
        if args[:2] == ["special", "limit-down-pool"]:
            return {"item": [], "pagination": {"total": 0, "pages": 1}}
        if args[:2] == ["special", "limit-break-pool"]:
            return {"item": [], "pagination": {"total": 0, "pages": 1}}
        raise AssertionError(f"unexpected hithink call when sector-heatmap succeeds: {args}")

    @staticmethod
    def _make_heatmap_http(rotation_payload: Any | Exception) -> Any:
        boards_ind = {
            "source": "hithink-finance",
            "observed_at": "2026-12-25T07:00:05Z",
            "rows": [
                {"code": "881101.TI", "name": "半导体", "change_pct": 3.2, "amount": 5e10},
                {"code": "881102.TI", "name": "煤炭", "change_pct": -1.1, "amount": 1e10},
            ],
        }
        boards_con = {
            "source": "hithink-finance",
            "observed_at": "2026-12-25T07:00:05Z",
            "rows": [
                {"code": "885900.TI", "name": "人形机器人", "change_pct": 4.5, "amount": 8e10},
            ],
        }

        def fake_http(url: str, **kwargs: Any) -> str:
            if "/api/boards?kind=industry" in url:
                return json.dumps(boards_ind)
            if "/api/boards?kind=concept" in url:
                return json.dumps(boards_con)
            if "/api/rotation/summary" in url:
                if isinstance(rotation_payload, Exception):
                    raise rotation_payload
                return json.dumps(rotation_payload)
            raise AssertionError(f"unexpected url: {url}")

        return fake_http

    def test_rotation_stale_false_but_lagging_date_is_blocked_and_marks_degraded(self) -> None:
        """Issue #216 hard red-light: stale=False & ready on 2026-12-08 must be rejected on 2026-12-25."""
        lagging_rotation = {
            "snapshot_id": "b820e31cc5ad3017",
            "snapshot_time": "2026-12-08T15:00:00+08:00",
            "provider_observed_at": "2026-12-08T07:00:01Z",
            "freshness": "unknown",
            "stale": False,
            "collection_state": "ready",
            "window": {"minutes": 5, "elapsed_minutes": 5.0, "provisional": False, "status": "confirmed"},
            "benchmark": {
                "code": "883957.TI",
                "status": "available",
                "observed_at": "2026-12-08T07:00:05Z",
            },
            "summary": {
                "strengthening": [{"code": "884126.TI", "name": "其他食品", "relative_strength_pct": 0.26}],
                "weakening": [{"code": "881155.TI", "name": "银行", "relative_strength_pct": -0.18}],
            },
        }
        snap = rpm.collect_public_market(
            mode="close",
            slot="20:00",
            hithink_call=self._healthy_hithink_stub,
            http_get=self._make_heatmap_http(lagging_rotation),
            now=dt.datetime(2026, 12, 25, 20, 0, tzinfo=rpm.SHANGHAI),
            sleep_fn=lambda _: None,
        )
        self.assertEqual(snap["trade_date"], "2026-12-25")
        self.assertEqual(snap["source_chain"]["sectors"], "sector-heatmap")
        self.assertIsNone(snap["sectors"]["rotation"])
        self.assertEqual(snap["sectors"]["industry"]["top"][0]["name"], "半导体")
        self.assertEqual(snap["sectors"]["concept"]["top"][0]["name"], "人形机器人")
        self.assertTrue(snap["degraded"])
        self.assertTrue(snap["usable_as_baseline"])
        self.assertEqual(len(snap["gaps"]), 1)
        gap = snap["gaps"][0]
        self.assertIn("b820e31cc5ad3017", gap)
        self.assertIn("2026-12-08", gap)
        self.assertIn("2026-12-25", gap)
        self.assertIn("snapshot_time=2026-12-08", gap)
        self.assertIn("provider_observed_at=2026-12-08", gap)
        self.assertIn("benchmark.observed_at=2026-12-08", gap)

        # Verify downstream compatibility: state chain & Feishu dry-run privacy/card gate.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            clean = rsc.sanitize_observation(snap)
            self.assertNotIn("rotation", clean["sectors"])
            self.assertTrue(clean["degraded"])
            self.assertEqual(clean["gaps"], snap["gaps"])

            feishu_res = rfd.deliver_public_snapshot(
                snap,
                receipt_dir=tmp_path / "receipts",
                dry_run=True,
            )
            self.assertEqual(feishu_res["status"], "dry_run")

    def test_rotation_single_lagging_field_and_utc_timezone_boundary(self) -> None:
        """Any single timestamp falling on a prior Asia/Shanghai date must reject rotation."""
        # 2026-12-24T15:59:59Z == 2026-12-24 23:59:59+08:00 (still previous day in Shanghai).
        partial_lag = {
            "snapshot_id": " partial01 ",
            "snapshot_time": "2026-12-25T15:00:00+08:00",
            "provider_observed_at": "2026-12-24T15:59:59Z",
            "stale": False,
            "collection_state": "ready",
            "benchmark": {"code": "883957.TI", "observed_at": "2026-12-25T07:00:05Z"},
            "summary": {"strengthening": [{"code": "881101.TI"}], "weakening": []},
        }
        res_lag = rpm.collect_sectors_leg(
            hithink_call=self._healthy_hithink_stub,
            http_get=self._make_heatmap_http(partial_lag),
            trade_date="2026-12-25",
        )
        self.assertTrue(res_lag["degraded"])
        self.assertIsNone(res_lag["sectors"]["rotation"])
        self.assertIn("provider_observed_at=2026-12-24(落后于2026-12-25)", res_lag["gaps"][0])

        # Future date mismatch must also be rejected rather than passed as target trade_date.
        future_rot = {
            "snapshot_id": "future01",
            "snapshot_time": "2026-12-26T10:00:00+08:00",
            "stale": False,
            "collection_state": "ready",
            "benchmark": {"code": "883957.TI", "observed_at": None},
            "summary": {"strengthening": [{"code": "881101.TI"}], "weakening": []},
        }
        res_future = rpm.collect_sectors_leg(
            hithink_call=self._healthy_hithink_stub,
            http_get=self._make_heatmap_http(future_rot),
            trade_date="2026-12-25",
        )
        self.assertTrue(res_future["degraded"])
        self.assertIsNone(res_future["sectors"]["rotation"])
        self.assertIn("snapshot_time=2026-12-26(非目标交易日2026-12-25)", res_future["gaps"][0])

    def test_rotation_stale_flag_not_ready_missing_or_invalid_timestamps_and_http_error(self) -> None:
        cases: list[tuple[str, Any, str]] = [
            (
                "stale_true",
                {
                    "snapshot_id": "st01",
                    "snapshot_time": "2026-12-25T14:30:00+08:00",
                    "provider_observed_at": "2026-12-25T06:30:00Z",
                    "stale": True,
                    "collection_state": "ready",
                    "benchmark": {"code": "883957.TI", "observed_at": "2026-12-25T06:30:02Z"},
                },
                "stale=true",
            ),
            (
                "state_warming",
                {
                    "snapshot_id": "wm01",
                    "snapshot_time": "2026-12-25T09:35:00+08:00",
                    "stale": False,
                    "collection_state": "warming",
                    "benchmark": {"code": "883957.TI", "observed_at": None},
                },
                "collection_state=warming",
            ),
            (
                "missing_all_timestamps",
                {
                    "snapshot_id": "no_ts",
                    "snapshot_time": None,
                    "provider_observed_at": None,
                    "stale": False,
                    "collection_state": "ready",
                    "benchmark": {"code": "883957.TI", "observed_at": None},
                },
                "缺少可核验观测时间",
            ),
            (
                "malformed_timestamp",
                {
                    "snapshot_id": "bad_ts",
                    "snapshot_time": "not-an-iso-timestamp",
                    "stale": False,
                    "collection_state": "ready",
                },
                "snapshot_time格式无效",
            ),
            (
                "rotation_http_error_with_privacy_word_scrubbed",
                RuntimeError("HTTP 503 raw upstream cost unavailable"),
                "sector-heatmap轮动摘要获取失败",
            ),
        ]
        for label, payload, expected_substr in cases:
            with self.subTest(case=label):
                res = rpm.collect_sectors_leg(
                    hithink_call=self._healthy_hithink_stub,
                    http_get=self._make_heatmap_http(payload),
                    trade_date="2026-12-25",
                )
                self.assertEqual(res["source"], "sector-heatmap")
                self.assertTrue(res["degraded"])
                self.assertIsNone(res["sectors"]["rotation"])
                self.assertEqual(res["sectors"]["industry"]["count"], 2)
                self.assertEqual(len(res["gaps"]), 1)
                self.assertIn(expected_substr, res["gaps"][0])
                # Ensure gap text never triggers downstream Feishu privacy word filter.
                self.assertEqual(rfd.scan_privacy(res["gaps"]), [])

    def test_rotation_fresh_same_trade_date_passes_including_utc_cross_midnight(self) -> None:
        """Fresh rotation matching target Asia/Shanghai trade_date passes with degraded=False."""
        # 2026-12-24T16:05:00Z == 2026-12-25 00:05:00+08:00 (same Asia/Shanghai date 2026-12-25).
        fresh_rotation = {
            "snapshot_id": "fresh20261225",
            "snapshot_time": "2026-12-25T15:00:00+08:00",
            "provider_observed_at": "2026-12-24T16:05:00Z",
            "freshness": "unknown",
            "stale": False,
            "collection_state": "ready",
            "window": {"minutes": 5, "elapsed_minutes": 5.0, "provisional": False, "status": "confirmed"},
            "benchmark": {
                "code": "883957.TI",
                "name": "同花顺全A(沪深京)",
                "status": "available",
                "observed_at": "2026-12-25T07:00:05Z",
            },
            "summary": {
                "strengthening": [{"code": f"88110{i}.TI", "name": f"强板块{i}"} for i in range(7)],
                "weakening": [{"code": f"88120{i}.TI", "name": f"弱板块{i}"} for i in range(6)],
            },
        }
        snap = rpm.collect_public_market(
            mode="close",
            slot="20:00",
            hithink_call=self._healthy_hithink_stub,
            http_get=self._make_heatmap_http(fresh_rotation),
            now=dt.datetime(2026, 12, 25, 20, 0, tzinfo=rpm.SHANGHAI),
            sleep_fn=lambda _: None,
        )
        self.assertFalse(snap["degraded"])
        self.assertEqual(snap["gaps"], [])
        rot = snap["sectors"]["rotation"]
        assert rot is not None
        self.assertEqual(rot["snapshot_id"], "fresh20261225")
        self.assertEqual(rot["snapshot_time"], "2026-12-25T15:00:00+08:00")
        self.assertEqual(rot["collection_state"], "ready")
        self.assertFalse(rot["stale"])
        self.assertEqual(len(rot["strengthening"]), 5)
        self.assertEqual(len(rot["weakening"]), 5)

        clean = rsc.sanitize_observation(snap)
        self.assertEqual(clean["sectors"]["rotation"]["snapshot_id"], "fresh20261225")
        self.assertEqual(len(clean["sectors"]["rotation"]["strengthening"]), 5)

    def test_unified_ex_st_new_pools_promotion_rates_and_yesterday_median(self) -> None:
        """T-1 pool backfill via --date-ms, unified ex_st_new filtering across 3 pools, and zero-extra-call median."""
        with tempfile.TemporaryDirectory() as tmpdir:
            rt_dir = Path(tmpdir) / "rt"

            def fake_ht(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
                if args[:2] == ["market", "snapshot"]:
                    return {
                        "total": 4200,
                        "item": [
                            {"thscode": "000001.SZ", "price_change_ratio_pct": 10.0, "turnover": 1e8},
                            {"thscode": "000002.SZ", "price_change_ratio_pct": -2.0, "turnover": 1e8},
                            {"thscode": "000003.SZ", "price_change_ratio_pct": 4.0, "turnover": 1e8},
                            {"thscode": "000004.SZ", "price_change_ratio_pct": None, "turnover": 0.0},
                            *[
                                {"thscode": f"60{i:04d}.SH", "price_change_ratio_pct": 0.2, "turnover": 1e6}
                                for i in range(4196)
                            ],
                        ],
                    }
                if args[:2] == ["index", "snapshot"]:
                    return {
                        "item": [
                            {"thscode": code, "last_price": 3200.0, "prev_price": 3190.0, "open_price": 3195.0,
                             "high_price": 3210.0, "low_price": 3185.0, "price_change_ratio_pct": 0.3, "turnover": 1e11}
                            for code, _, _ in rpm.CORE_INDICES
                        ]
                    }
                if args[:2] == ["special", "limit-up-pool"] and "--date-ms" in args:
                    # T-1 pool: 3 ex_st_new (2 first-board, 1 2+-board) + 1 ST + 1 New
                    return {
                        "item": [
                            {"thscode": "000001.SZ", "name": "平安银行", "is_st": False, "is_new": False, "continue_day_cnt": 1},
                            {"thscode": "000002.SZ", "name": "万科A", "is_st": False, "is_new": False, "continue_day_cnt": 1},
                            {"thscode": "000003.SZ", "name": "国华网安", "is_st": False, "is_new": False, "continue_day_cnt": 2},
                            {"thscode": "000004.SZ", "name": "停牌样本", "is_st": False, "is_new": False, "continue_day_cnt": 3},
                            {"thscode": "600136.SH", "name": "ST明诚", "is_st": True, "is_new": False, "continue_day_cnt": 2},
                            {"thscode": "688815.SH", "name": "N羲禾", "is_st": False, "is_new": True, "continue_day_cnt": 1},
                        ],
                        "pagination": {"total": 6, "pages": 1},
                    }
                if args[:2] == ["special", "limit-up-pool"]:
                    # Today: 000001 promoted 1->2, 000003 promoted 2->3? No, only 000001 + TCL科技 + 1 ST
                    return {
                        "item": [
                            {"thscode": "000001.SZ", "name": "平安银行", "is_st": False, "is_new": False, "continue_day_cnt": 2},
                            {"thscode": "000100.SZ", "name": "TCL科技", "is_st": False, "is_new": False, "continue_day_cnt": 1},
                            {"thscode": "002501.SZ", "name": "*ST利源", "is_st": True, "is_new": False, "continue_day_cnt": 2},
                        ],
                        "pagination": {"total": 3, "pages": 1},
                    }
                if args[:2] == ["special", "limit-down-pool"]:
                    # No is_st/is_new fields on limit-down-pool; ST filtered by name predicate.
                    return {
                        "item": [
                            {"thscode": "002406.SZ", "name": "远东传动"},
                            {"thscode": "600136.SH", "name": "ST明诚"},
                            {"thscode": "002501.SZ", "name": "*ST利源"},
                            {"thscode": "300999.SZ", "name": "某某退"},
                        ],
                        "pagination": {"total": 4, "pages": 1},
                    }
                if args[:2] == ["special", "limit-break-pool"]:
                    return {
                        "item": [
                            {"thscode": "300066.SZ", "name": "三川智慧"},
                            {"thscode": "300067.SZ", "name": "正常股B"},
                            {"thscode": "688815.SH", "name": "N羲禾"},
                        ],
                        "pagination": {"total": 3, "pages": 1},
                    }
                raise AssertionError(f"unexpected call: {args}")

            # 10:30 morning slot: provisional=True -> even with p2=0 < 0.20 & break_rate=0.5 > 0.35, MUST NOT trigger red_relay_hit
            snap_am = rpm.collect_public_market(
                mode="breadth",
                slot="10:30",
                trade_date="2026-12-25",
                prev_trade_date="2026-12-24",
                runtime_dir=rt_dir,
                hithink_call=fake_ht,
                http_get=self._make_heatmap_http({
                    "snapshot_id": "m1",
                    "snapshot_time": "2026-12-25T10:30:00+08:00",
                    "stale": False,
                    "collection_state": "ready",
                    "coverage": {"returned": 5, "total": 5},
                    "breadth_provenance": {"membership_partial": False},
                    "rows": [
                        {"code": f"88110{i}.TI", "name": f"行业{i}", "daily_change_pct": 2.0 - i * 0.2,
                         "breadth": {"advancer_share_pct": 72.0 - i * 5.0, "coverage_pct": 100.0, "membership_partial": False}}
                        for i in range(5)
                    ],
                    "summary": {"strengthening": [{"code": "881100.TI", "name": "行业0"}], "weakening": []},
                }),
                now=dt.datetime(2026, 12, 25, 10, 30, tzinfo=rpm.SHANGHAI),
                sleep_fn=lambda _: None,
            )
            pools = snap_am["pools"]
            self.assertEqual(pools["caliber"], "ex_st_new")
            self.assertEqual(pools["limit_up_count"], 2)  # 000001 + TCL科技 (*ST利源 filtered)
            self.assertEqual(pools["limit_down_count"], 1)  # only 远东传动 (3 ST/退 filtered)
            self.assertEqual(pools["limit_break_count"], 2)  # N羲禾 filtered
            self.assertEqual(pools["raw_counts"]["limit_down_count"], 4)
            self.assertEqual(pools["raw_counts"]["st_or_new_filtered"]["limit_down"], 3)
            self.assertAlmostEqual(pools["break_rate"], 0.5)
            self.assertAlmostEqual(pools["promotion_1to2_rate"], 0.5)  # 1 of 2
            self.assertAlmostEqual(pools["promotion_2plus_rate"], 0.0)  # 0 of 2
            # Yesterday limit-up ex_st_new matched pcts: 000001(10.0), 000002(-2.0), 000003(4.0); 000004 suspended (None)
            self.assertEqual(pools["yesterday_limit_up_matched_count"], 3)
            self.assertEqual(pools["yesterday_limit_up_prev_total"], 4)
            self.assertAlmostEqual(pools["yesterday_limit_up_median_pct"], 4.0)
            # T-1 cache written; today's morning pool NOT written as close cache
            self.assertTrue((rt_dir / "pools_2026-12-24.json").is_file())
            self.assertFalse((rt_dir / "pools_2026-12-25.json").exists())
            # Morning slot: provisional=True -> NO false red light!
            self.assertTrue(snap_am["flags"]["promotion_2plus_provisional"])
            self.assertFalse(snap_am["flags"]["red_relay_hit"])
            self.assertFalse(snap_am["flags"]["any_red_light_hit"])
            # Mainline breadth from view=matrix
            self.assertEqual(snap_am["sectors"]["mainline_breadth_status"], "verified")
            self.assertAlmostEqual(snap_am["sectors"]["mainline_breadth_ratio"], 0.72)
            self.assertEqual(snap_am["sectors"]["mainline_name"], "行业0")

            # 14:40 slot: non-provisional -> promotion_2plus=0.0 < 0.20 AND break_rate=0.5 > 0.35 triggers red_relay_hit!
            snap_pm = rpm.collect_public_market(
                mode="breadth",
                slot="14:40",
                trade_date="2026-12-25",
                prev_trade_date="2026-12-24",
                runtime_dir=rt_dir,
                hithink_call=fake_ht,
                http_get=self._make_heatmap_http({
                    "snapshot_id": "m2",
                    "snapshot_time": "2026-12-25T14:40:00+08:00",
                    "stale": False,
                    "collection_state": "ready",
                    "coverage": {"returned": 5, "total": 5},
                    "breadth_provenance": {"membership_partial": True},
                    "rows": [],
                    "summary": {"strengthening": [], "weakening": []},
                }),
                now=dt.datetime(2026, 12, 25, 14, 40, tzinfo=rpm.SHANGHAI),
                sleep_fn=lambda _: None,
            )
            self.assertEqual(snap_pm["pools"]["prev_pool_source"], "cache")
            self.assertFalse(snap_pm["flags"]["promotion_2plus_provisional"])
            self.assertTrue(snap_pm["flags"]["red_relay_hit"])
            self.assertTrue(snap_pm["flags"]["any_red_light_hit"])
            self.assertEqual(snap_pm["flags"]["market_light"], "red")
            # membership_partial=True -> mainline_breadth_status must be unverified
            self.assertEqual(snap_pm["sectors"]["mainline_breadth_status"], "unverified")
            self.assertIsNone(snap_pm["sectors"]["mainline_breadth_ratio"])

    def test_pre_market_rotation_distinguishes_prev_session_expected_from_stale(self) -> None:
        """At 09:26 pre-market, prev_trade_date rotation is marked prev_session_expected, older date still blocked."""
        prev_day_rot = {
            "snapshot_id": "prev24",
            "snapshot_time": "2026-12-24T15:00:00+08:00",
            "stale": False,
            "collection_state": "ready",
            "benchmark": {"code": "883957.TI", "observed_at": "2026-12-24T07:00:05Z"},
            "summary": {"strengthening": [{"code": "881101.TI", "name": "半导体"}], "weakening": []},
        }
        rot_ok, gap_ok = rpm._validate_rotation_summary(
            prev_day_rot, trade_date="2026-12-25", slot="09:26", mode="breadth", prev_trade_date="2026-12-24"
        )
        self.assertIsNotNone(rot_ok)
        self.assertIsNone(gap_ok)
        assert rot_ok is not None
        self.assertEqual(rot_ok["date_alignment"], "prev_session_expected")

        # Older date (12-23) is still rejected as stale even at 09:26
        older_rot = {**prev_day_rot, "snapshot_time": "2026-12-23T15:00:00+08:00", "benchmark": {"observed_at": "2026-12-23T07:00:05Z"}}
        rot_bad, gap_bad = rpm._validate_rotation_summary(
            older_rot, trade_date="2026-12-25", slot="09:26", mode="breadth", prev_trade_date="2026-12-24"
        )
        self.assertIsNone(rot_bad)
        self.assertIsNotNone(gap_bad)

    def test_hithink_sector_fallback_cap_covers_all_320_industries(self) -> None:
        """Fallback industry cap raised to 400 so all 320 industries are covered without truncation."""
        items = [{"thscode": f"88{i:04d}.TI", "name": f"行业{i}"} for i in range(320)]

        def fake_ht(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
            if args[:2] == ["index", "catalog"]:
                return {"item": items}
            if args[:2] == ["index", "snapshot"]:
                codes = args[args.index("--thscodes") + 1].split(",")
                return {"item": [{"thscode": c, "price_change_ratio_pct": 1.0, "turnover": 1e8} for c in codes]}
            raise AssertionError(args)

        gaps: list[str] = []
        res = rpm._collect_sectors_from_hithink(fake_ht, gaps)
        assert res is not None
        self.assertEqual(res["industry"]["count"], 320)
        self.assertEqual(gaps, [])

    def test_red_light_2_intraday_strictly_isolates_from_close_regime_and_duckdb(self) -> None:
        """Hard red-light #2: 10:30 intraday never queries DuckDB/index-history and never reads today's close regime."""
        with tempfile.TemporaryDirectory() as tmp:
            rt = Path(tmp)
            # Seed both T-1 (12-24, tailwind) and TODAY close (12-25, headwind) in runtime_dir.
            (rt / "regime_context_2026-12-24.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "applicable_session": "close_only",
                    "as_of_trade_date": "2026-12-24",
                    "style_regime": {
                        "personal_style_fit": "tailwind",
                        "size_axis": {"state": "mid_small_cap"},
                        "growth_dividend_axis": {"state": "growth_tech"},
                        "microcap_risk": {"state": "normal"},
                    },
                    "market_tags": {"microcap_stampede_risk": False},
                }),
                encoding="utf-8",
            )
            (rt / "regime_context_2026-12-25.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "applicable_session": "close_only",
                    "as_of_trade_date": "2026-12-25",
                    "style_regime": {
                        "personal_style_fit": "headwind",
                        "size_axis": {"state": "large_cap"},
                        "growth_dividend_axis": {"state": "dividend_defense"},
                        "microcap_risk": {"state": "microcap_stampede_risk"},
                    },
                    "market_tags": {"microcap_stampede_risk": True},
                }),
                encoding="utf-8",
            )

            recorded_calls: list[list[str]] = []

            def tracking_ht(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
                recorded_calls.append(list(args))
                if args[:2] == ["market", "snapshot"]:
                    items = [
                        {
                            "thscode": f"{i:06d}.SZ",
                            "price_change_ratio_pct": -3.0 if i < 3600 else 0.5,
                            "turnover": 1000000.0,
                        }
                        for i in range(4200)
                    ]
                    return {"total": 4200, "item": items}
                if args[:2] == ["index", "snapshot"]:
                    pct_map = {
                        "000001.SH": -0.5,
                        "399001.SZ": -1.0,
                        "399006.SZ": -2.2,
                        "000688.SH": -2.8,
                        "000300.SH": -0.7,
                        "899050.BJ": -3.1,
                    }
                    return {
                        "item": [
                            {
                                "thscode": code,
                                "last_price": 3000.0,
                                "prev_price": 3020.0,
                                "open_price": 3010.0,
                                "high_price": 3025.0,
                                "low_price": 2990.0,
                                "price_change_ratio_pct": pct_map[code],
                                "turnover": 1e11,
                            }
                            for code, _, _ in rpm.CORE_INDICES
                        ]
                    }
                if args[:2] in (
                    ["special", "limit-up-pool"],
                    ["special", "limit-down-pool"],
                    ["special", "limit-break-pool"],
                ):
                    return {"item": [], "pagination": {"total": 0, "pages": 1}}
                raise AssertionError(f"forbidden intraday call: {args}")

            fresh_rot = {
                "snapshot_id": "fresh-1030",
                "snapshot_time": "2026-12-25T10:30:00+08:00",
                "stale": False,
                "collection_state": "ready",
                "benchmark": {"code": "883957.TI", "observed_at": "2026-12-25T02:30:00Z"},
                "summary": {"strengthening": [], "weakening": []},
            }
            snap = rpm.collect_public_market(
                mode="breadth",
                slot="10:30",
                trade_date="2026-12-25",
                prev_trade_date="2026-12-24",
                runtime_dir=rt,
                hithink_call=tracking_ht,
                http_get=self._make_heatmap_http(fresh_rot),
                now=dt.datetime(2026, 12, 25, 10, 30, tzinfo=rpm.SHANGHAI),
                sleep_fn=lambda _: None,
            )

            # Zero DuckDB or index history calls during intraday mode.
            self.assertEqual(
                [c for c in recorded_calls if c and c[0] in ("db", "data")],
                [],
            )
            self.assertEqual(
                [c for c in recorded_calls if c[:2] == ["index", "history"]],
                [],
            )

            rcs = snap["regime_context_summary"]
            self.assertEqual(rcs["regime_context_status"], "loaded")
            self.assertEqual(rcs["style_as_of"], "2026-12-24")
            self.assertEqual(rcs["volume_baseline_session"], "close_only_not_applied_intraday")
            self.assertEqual(rcs["personal_style_fit"], "tailwind")
            self.assertFalse(rcs["market_tags"]["microcap_stampede_risk"])
            # Real-time extreme_panic_tag fires on intraday down_ratio=3600/4200=0.857 > 0.83.
            self.assertTrue(rcs["market_tags"]["extreme_panic_tag"])
            self.assertAlmostEqual(rcs["intraday_index_spreads_pct"]["gem_minus_hs300"], -1.5, places=4)
            self.assertAlmostEqual(rcs["intraday_index_spreads_pct"]["star50_minus_hs300"], -2.1, places=4)
            self.assertAlmostEqual(rcs["intraday_index_spreads_pct"]["bj50_minus_hs300"], -2.4, places=4)
            self.assertEqual(rfd.scan_privacy(snap), [])

            # Missing cache degrades gracefully without blocking SLA or tripping degraded.
            empty_rt = Path(tmp) / "empty_rt"
            empty_rt.mkdir()
            snap_missing = rpm.collect_public_market(
                mode="breadth",
                slot="10:30",
                trade_date="2026-12-25",
                prev_trade_date="2026-12-24",
                runtime_dir=empty_rt,
                hithink_call=tracking_ht,
                http_get=self._make_heatmap_http(fresh_rot),
                now=dt.datetime(2026, 12, 25, 10, 30, tzinfo=rpm.SHANGHAI),
                sleep_fn=lambda _: None,
            )
            self.assertEqual(snap_missing["regime_context_summary"]["regime_context_status"], "missing_cache")
            self.assertIsNone(snap_missing["regime_context_summary"]["style_as_of"])
            self.assertTrue(any("regime_context_cache_missing" in g for g in snap_missing["gaps"]))
            self.assertEqual(rfd.scan_privacy(snap_missing), [])

            # Close mode with only T-1 cache must mark loaded_stale + gap (never silent fresh).
            rt_t1_only = Path(tmp) / "rt_t1_only"
            rt_t1_only.mkdir()
            (rt_t1_only / "regime_context_2026-12-24.json").write_text(
                (rt / "regime_context_2026-12-24.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            snap_close_stale = rpm.collect_public_market(
                mode="close",
                slot="15:00",
                trade_date="2026-12-25",
                prev_trade_date="2026-12-24",
                runtime_dir=rt_t1_only,
                hithink_call=tracking_ht,
                http_get=self._make_heatmap_http(fresh_rot),
                now=dt.datetime(2026, 12, 25, 15, 0, tzinfo=rpm.SHANGHAI),
                sleep_fn=lambda _: None,
            )
            self.assertEqual(snap_close_stale["regime_context_summary"]["regime_context_status"], "loaded_stale")
            self.assertTrue(any("regime_context_cache_stale" in g for g in snap_close_stale["gaps"]))

            # Truncated/unusable breadth must return extreme_panic_tag=None (never false panic on partial sample).
            self.assertIsNone(
                rpm._compute_realtime_extreme_panic_tag(
                    {"down_ratio": 0.95, "median_pct": -5.0, "valid_count": 200, "le_minus_5": 150, "truncated": True},
                    usable_as_baseline=False,
                )
            )
            # runtime_state_chain.sanitize_observation preserves market_tags and regime_context_summary.
            sanitized = rsc.sanitize_observation(snap)
            self.assertEqual(sanitized["market_tags"]["personal_style_fit"], "tailwind")
            self.assertEqual(sanitized["regime_context_summary"]["style_as_of"], "2026-12-24")


if __name__ == "__main__":
    unittest.main()
