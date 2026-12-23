"""Offline unit tests (including counter-intuitive hard red-light tests) for runtime_public_market.py."""
from __future__ import annotations

import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_public_market as rpm  # noqa: E402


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
        self.assertTrue(snap["flags"]["red_break_hit"])
        self.assertEqual(snap["flags"]["promotion_2plus_status"], "unverified")
        self.assertNotIn("green_light", snap["flags"])
        self.assertEqual(snap["source_chain"]["sectors"], "hithink-finance(index-catalog)")
        self.assertEqual(snap["sectors"]["industry"]["top"][0]["name"], "种植业")


if __name__ == "__main__":
    unittest.main()
