"""分析①/② 离线复算脚本的测试（合成数据，零网络零 KB，unittest 风格供 CI discover 收集）。"""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "harness" / "adapters"))

coverage = importlib.import_module("analyze_coverage_gap")
sens = importlib.import_module("analyze_threshold_sensitivity")
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")


def _snap(code: str, chg: float, vr: float, v20: float | None = None, board: int = 10) -> dict:
    return {"snapshot": md.MarketSnapshot(code=code, suffix="SZ", bar_date="2026-06-01",
                                          is_intraday=False, price=10.0, prev_close=9.3,
                                          chg_pct=chg, vol_ratio=vr, vol_metric_kind="closed_v20",
                                          v20=v20),
            "board_limit": board, "code": code}


CONFIG = pg.default_config()["gates"]["market_reaction_gate"]


class CoverageGapTests(unittest.TestCase):
    """分析①：parse_failed 三类分类。"""

    def test_load_company_names_missing_dir(self):
        self.assertEqual(coverage.load_company_names(Path("/nonexistent")), {})

    def test_load_company_names_parses_md_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "300502_新易盛").mkdir()
            (root / "603186_华正新材.md").write_text("", encoding="utf-8")
            names = coverage.load_company_names(root)
        self.assertEqual(names, {"300502": "新易盛", "603186": "华正新材"})

    def test_classify_category_a_body_code(self):
        item = coverage.classify_parse_failed(
            "---\ntitle: t\n---\n正文提到 300502 和 600519 但没有字段。",
            {"300502": "新易盛"})
        self.assertEqual(item["category"], "A")
        self.assertEqual(item["body_codes"], ["300502", "600519"])

    def test_classify_category_a_excludes_dates_and_invalid_prefixes(self):
        item = coverage.classify_parse_failed(
            "---\ntitle: t\n---\n日期 20260508 不是代码，场内基金 500001 无板块后缀被剔除。",
            {})
        self.assertNotEqual(item["category"], "A")

    def test_classify_category_b_name_only(self):
        item = coverage.classify_parse_failed(
            "---\ntitle: t\n---\n正文点名了新易盛光模块但没写代码。",
            {"300502": "新易盛"})
        self.assertEqual(item["category"], "B")
        self.assertTrue(item["matched_names"])

    def test_classify_category_b_frontmatter_companies_name(self):
        item = coverage.classify_parse_failed(
            "---\ntitle: t\ncompanies:\n- 胜宏科技\n---\n正文。",
            {"300476": "胜宏科技"})
        self.assertEqual(item["category"], "B")

    def test_classify_category_c_pure_topic(self):
        item = coverage.classify_parse_failed(
            "---\ntitle: t\n---\n纯主题：光模块需求上行。",
            {})
        self.assertEqual(item["category"], "C")


class ThresholdSensitivityTests(unittest.TestCase):
    """分析②：classify_snapshot 复用与扫描。"""

    def test_signal_state_matches_push_gate_strongest(self):
        rows = [_snap("000001", chg=13.0, vr=1.0), _snap("000002", chg=1.0, vr=1.0)]
        self.assertEqual(sens.signal_state(rows, CONFIG), "reacting")
        rows2 = [_snap("000001", chg=1.0, vr=1.0), _snap("000002", chg=6.0, vr=1.0)]
        self.assertEqual(sens.signal_state(rows2, CONFIG), "gray")

    def test_three_state_counts(self):
        self.assertEqual(sens.three_state(["reacting", "gray", "unreacted", "reacting"]),
                         {"reacting": 2, "gray": 1, "unreacted": 1})

    def test_snapshot_fields_roundtrip(self):
        fields = set(sens.snapshot_fields())
        snap = md.MarketSnapshot(code="000001", suffix="SZ", bar_date="d", is_intraday=False,
                                 price=1, prev_close=1, chg_pct=1, vol_ratio=1,
                                 vol_metric_kind="closed_v20")
        rebuilt = md.MarketSnapshot(**{k: getattr(snap, k) for k in fields if hasattr(snap, k)})
        self.assertEqual(rebuilt.chg_pct, snap.chg_pct)

    def test_sweep_moves_thresholds_and_counts_flips(self):
        entries = [("A", [_snap("000001", chg=8.5, vr=1.0)]), ("B", [_snap("000002", chg=6.5, vr=1.0)])]
        table = sens.sweep(entries, CONFIG, ["boards", "10cm", "reacting_chg_gt"], [6.0, 7.0, 8.0])
        by_val = {t["value"]: t for t in table}
        self.assertEqual(by_val[7.0]["counts"], sens.three_state(["reacting", "gray"]))
        self.assertEqual(by_val[8.0]["flips_vs_base"], 0)
        self.assertEqual(by_val[6.0]["flips_vs_base"], 1)
        self.assertEqual(by_val["current"]["counts"], by_val[7.0]["counts"])

    def test_sweep_vr_gray_rule(self):
        entries = [("A", [_snap("000001", chg=4.0, vr=2.2)])]
        table = sens.sweep(entries, CONFIG, ["common_thresholds", "gray_vr_gt"], [1.5, 2.5])
        by_val = {t["value"]: t for t in table}
        self.assertEqual(by_val[1.5]["counts"]["gray"], 1)
        self.assertEqual(by_val[2.5]["counts"]["unreacted"], 1)

    def test_dist_stats_quantile_marks(self):
        stats = sens.dist_stats([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0], [5.0, 11.0])
        self.assertEqual(stats["pct_le_5"], 50.0)
        self.assertEqual(stats["pct_le_11"], 100.0)
        self.assertEqual(stats["p50"], 5.5)

    def test_target_snapshots_drops_missing_rows(self):
        entry = {"targets_metrics": [
            {"code": "000001", "suffix": "SZ", "bar_date": "d", "is_intraday": False, "price": 1,
             "prev_close": 1, "chg_pct": 2, "vol_ratio": 1, "vol_metric_kind": "closed_v20",
             "board_limit": 10, "data_source": "tencent_kline", "adjust": "",
             "ex_dividend_during_window": False, "fallback_used": False, "limit_up_price": None,
             "sealed": False, "sealed_method": "approx_none", "target_verdict": "unreacted",
             "rule": "x", "v12_verdict": None, "v20": None, "volume_caliber": "v/pv"},
            {"code": "000002", "data_source": None, "board_limit": 10},
        ]}
        rows = sens.target_snapshots(entry)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["code"], "000001")

    def test_load_determinate(self):
        lines = [
            json.dumps({"determinate": True, "signal_id": "a", "targets_metrics": []}),
            json.dumps({"determinate": False, "signal_id": "b", "reason_categories": ["parse_failed"]}),
        ]
        self.assertEqual([e["signal_id"] for e in sens.load_determinate(
            [json.loads(line) for line in lines])], ["a"])

    def test_replay_base_counts_match_report(self):
        """与回放报告 §2 对齐的三态口径冒烟：合成两信号一组，检查聚合规则。"""
        entries = [("A", [_snap("000001", chg=13.0, vr=1.0)]),
                   ("B", [_snap("000002", chg=2.0, vr=2.5), _snap("000003", chg=1.0, vr=1.0)])]
        states = [sens.signal_state(rows, CONFIG) for _, rows in entries]
        self.assertEqual(sens.three_state(states), {"reacting": 1, "gray": 1, "unreacted": 0})


if __name__ == "__main__":
    unittest.main()
