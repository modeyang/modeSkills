"""Offline unit tests (including hard red-lights & concurrency) for runtime_state_chain.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_state_chain as rsc  # noqa: E402


def _make_obs(
    *,
    trade_date: str = "2026-12-23",
    slot: str = "10:30",
    mode: str = "breadth",
    breadth_source: str = "hithink-finance",
    valid_count: int = 5000,
    up: int = 2600,
    down: int = 2200,
    flat: int = 200,
    median_pct: float = 0.25,
    turnover_yuan: float = 1.2e12,
    usable: bool = True,
    red_hit: bool = False,
    mainline_breadth_ratio: float | None = None,
    mainline_breadth_status: str | None = None,
) -> dict[str, Any]:
    sectors: dict[str, Any] = {"industry": {"top": [], "bottom": [], "count": 0}, "concept": {"top": [], "bottom": [], "count": 0}}
    if mainline_breadth_ratio is not None:
        sectors["mainline_name"] = "机器人"
        sectors["mainline_breadth_ratio"] = mainline_breadth_ratio
    if mainline_breadth_status is not None:
        sectors["mainline_breadth_status"] = mainline_breadth_status
    return {
        "trade_date": trade_date,
        "captured_at": f"{trade_date}T{slot}:00+08:00",
        "mode": mode,
        "slot": slot,
        "source_chain": {"breadth": breadth_source, "indices": "hithink-finance", "pools": "hithink-finance", "sectors": "sector-heatmap"},
        "scope": "full_a",
        "degraded": not usable,
        "usable_as_baseline": usable,
        "breadth": {
            "raw_count": valid_count + 10,
            "valid_count": valid_count,
            "null_count": 10,
            "up": up,
            "down": down,
            "flat": flat,
            "median_pct": median_pct,
            "ge_plus_5": 120,
            "le_minus_5": 80,
            "down_ratio": round(down / valid_count, 6),
            "up_ratio": round(up / valid_count, 6),
            "turnover_yuan": turnover_yuan,
        },
        "indices": [{"code": "000001.SH", "name": "上证指数", "change_pct": 0.45}],
        "pools": {"limit_up_count": 40, "limit_down_count": 5, "limit_break_count": 10, "break_rate": 0.2},
        "sectors": sectors,
        "flags": {"red_breadth_hit": red_hit, "red_relay_hit": False, "any_red_light_hit": red_hit, "promotion_2plus_status": "unverified"},
        "gaps": [],
    }


class RuntimeStateChainTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime_dir = Path(self._tmp.name) / "state"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_cross_source_hithink_to_tencent_blocks_delta(self) -> None:
        """Hard red-light: switching breadth source must return delta=None with breadth_source_changed."""
        rsc.append_observation(_make_obs(slot="10:30", breadth_source="hithink-finance"), runtime_dir=self.runtime_dir)
        res = rsc.append_observation(_make_obs(slot="11:30", breadth_source="tencent_rank", up=1800), runtime_dir=self.runtime_dir)
        self.assertIsNone(res["delta"])
        self.assertEqual(res["delta_reason"], "breadth_source_changed")

    def test_sample_drift_gt_5pct_blocks_delta(self) -> None:
        """Hard red-light: >5% valid_count drift must block delta."""
        rsc.append_observation(_make_obs(slot="10:30", valid_count=5000), runtime_dir=self.runtime_dir)
        res = rsc.append_observation(_make_obs(slot="11:30", valid_count=4600), runtime_dir=self.runtime_dir)
        self.assertIsNone(res["delta"])
        self.assertEqual(res["delta_reason"], "sample_drift_exceeded")

    def test_cross_lunch_same_source_computes_exact_delta_and_backtracks_past_degraded(self) -> None:
        """10:30 usable -> 11:30 degraded (usable=False) -> 14:40 usable must backtrack to 10:30."""
        rsc.append_observation(
            _make_obs(slot="10:30", up=2000, down=2800, median_pct=-0.20, usable=True),
            runtime_dir=self.runtime_dir,
        )
        mid = rsc.append_observation(
            _make_obs(slot="11:30", breadth_source="tencent_rank", up=1000, down=3000, usable=False),
            runtime_dir=self.runtime_dir,
        )
        self.assertIsNone(mid["delta"])
        self.assertEqual(mid["delta_reason"], "current_not_usable_as_baseline")

        aft = rsc.append_observation(
            _make_obs(slot="14:40", up=2500, down=2300, median_pct=0.30, usable=True),
            runtime_dir=self.runtime_dir,
        )
        self.assertIsNone(aft["delta_reason"])
        self.assertEqual(aft["baseline_slot"], "10:30")
        self.assertEqual(aft["delta"]["breadth"]["up"], 500)
        self.assertEqual(aft["delta"]["breadth"]["down"], -500)
        self.assertAlmostEqual(aft["delta"]["breadth"]["median_pct"], 0.5)

    def test_rejects_private_fields(self) -> None:
        dirty = _make_obs()
        dirty["positions"] = [{"code": "300115", "quantity": 100}]
        with self.assertRaises(ValueError):
            rsc.append_observation(dirty, runtime_dir=self.runtime_dir)

    def test_concurrent_multithreaded_writes_have_zero_corruption(self) -> None:
        def worker(idx: int) -> dict[str, Any]:
            obs = _make_obs(slot=f"10:{idx:02d}", up=2500 + idx)
            return rsc.append_observation(obs, runtime_dir=self.runtime_dir)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(worker, range(16)))
        self.assertEqual(len(results), 16)
        day_file = self.runtime_dir / "2026-12-23.jsonl"
        lines = [ln for ln in day_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(lines), 16)
        for line in lines:
            obj = json.loads(line)
            self.assertEqual(obj["trade_date"], "2026-12-23")

    def test_rolling_green_light_reads_recent_3_jsonl_without_duplicate_file(self) -> None:
        # Day 1 & Day 2 -> insufficient (< 3)
        rsc.append_observation(
            _make_obs(trade_date="2026-12-21", slot="15:05", mode="close", median_pct=0.20, turnover_yuan=1.0e12, mainline_breadth_ratio=0.65),
            runtime_dir=self.runtime_dir,
        )
        res2 = rsc.append_observation(
            _make_obs(trade_date="2026-12-22", slot="15:05", mode="close", median_pct=0.80, turnover_yuan=1.2e12, mainline_breadth_ratio=0.68),
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(res2["rolling_3d"]["green_light_status"], "unverified")
        self.assertFalse((self.runtime_dir / "rolling_close_3d.json").exists())

        # Day 3 without mainline breadth (or status=unverified) -> still unverified
        res3_unv = rsc.append_observation(
            _make_obs(trade_date="2026-12-23", slot="15:05", mode="close", median_pct=0.90, turnover_yuan=1.5e12, mainline_breadth_ratio=None, mainline_breadth_status="unverified"),
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(res3_unv["rolling_3d"]["green_light_status"], "unverified")

        # Day 3 with shrinking volume -> not_hit (even with high median & mainline > 60%)
        res3_shrink = rsc.append_observation(
            _make_obs(trade_date="2026-12-23", slot="15:06", mode="close", median_pct=0.90, turnover_yuan=0.9e12, mainline_breadth_ratio=0.72),
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(res3_shrink["rolling_3d"]["green_light_status"], "not_hit")
        self.assertEqual(res3_shrink["market_light"], "yellow")

        # Day 3 with consecutive 2d median > +0.5% + volume expansion + 3d mainline > 60% -> hit!
        res3_hit = rsc.append_observation(
            _make_obs(trade_date="2026-12-23", slot="15:07", mode="close", median_pct=0.95, turnover_yuan=1.5e12, mainline_breadth_ratio=0.72),
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(res3_hit["rolling_3d"]["green_light_status"], "hit")
        self.assertEqual(res3_hit["market_light"], "green")
        self.assertFalse((self.runtime_dir / "rolling_close_3d.json").exists())


if __name__ == "__main__":
    unittest.main()
