"""门禁、评级准入、配置、解析、影子模式和审计的隔离测试。"""

import importlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
sys.path.insert(0, str(ADAPTERS))
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")


def signal(tier: str | None = "B+", source="x.com/a/status/1", status=None, targets="- {code: 300843.SZ, name: 测试}",
           date="2026-12-02", **fields):
    extras = {**fields}
    if status is not None:
        extras["price_status"] = status
    lines = [f"{key}: {value}" for key, value in extras.items()]
    return (f"---\ntitle: 测试\nsignal_id: shared-signal\ndate: {date}\n"
            + (f"signal_tier: {tier}\n" if tier is not None else "")
            + "\n".join(lines) + f"\nsources:\n- {source}\nsignal_targets:\n{targets}\npushed: false\n---\n正文\n")


class ParsingTests(unittest.TestCase):
    def setUp(self):
        self.config = pg.default_config()

    def context(self, text):
        return pg.build_signal_context(Path("shared-signal.md"), text, self.config,
                                      datetime(2026, 12, 2, 15, 5))

    def test_three_target_styles_are_identical(self):
        styles = ["- {code: 300843.SZ, name: 测试}\n- {code: 600519.SH, name: 茅台}",
                  "- code: '300843'\n  name: 测试\n- code: '600519'\n  name: 茅台",
                  "  第一梯队: [300843_测试]\n  第二梯队: [茅台(600519)]"]
        contexts = [self.context(signal(targets=style)) for style in styles]
        self.assertTrue(all(ctx.targets == contexts[0].targets for ctx in contexts))
        self.assertEqual([t.code for t in contexts[0].targets], ["300843", "600519"])

    def test_companies_only_fallback_and_invalid_targets(self):
        text = signal(targets="[]").replace("signal_targets:\n[]", "companies:\n- {code: 300843.SZ, name: 测试}")
        self.assertEqual([t.code for t in self.context(text).targets], ["300843"])
        text = signal(targets="- 00700.HK\n- 贵州茅台").replace("signal_targets:", "companies:")
        ctx = self.context(text)
        self.assertEqual(ctx.targets, [])
        self.assertEqual(len(ctx.ignored_targets), 2)

    def test_body_and_other_fields_do_not_leak_into_targets(self):
        text = signal(targets="[]").replace("正文", "正文 300843 600519\nfact_status: 600519")
        self.assertEqual(self.context(text).targets, [])

    def test_grades_and_priority(self):
        for tier in ("B+", "A-", "A", "A+"):
            for field in ("signal_tier", "rating", "grade"):
                text = signal(tier=None, **{field: f'"{tier}" # note'})
                self.assertTrue(self.context(text).admitted, (tier, field))
        self.assertEqual(self.context(signal(tier="C", grade="A")).tier, "C")
        for tier in ("B", "C", "D", None, "a+", "B-"):
            self.assertFalse(self.context(signal(tier=tier)).admitted)

    def test_valid_dates_and_invalid_frontmatter(self):
        self.assertEqual(self.context(signal(created="2026-12-02T10:00:00+08:00")).signal_date, "2026-12-02")
        self.assertIsNone(self.context(signal(date="2026-12-99")).signal_date)
        self.assertFalse(self.context(signal(rating="B+").replace("signal_tier: B+\n", "signal_tier: B+\nsignal_tier: B+\n")).frontmatter_valid)
        self.assertFalse(self.context(signal(date="bad").replace("---\n正文", "---正文")).frontmatter_valid)

    def test_source_host_not_substring(self):
        self.assertEqual(self.context(signal(source="https://sub.x.com/a/status/1")).source_kind, "tweet")
        self.assertEqual(self.context(signal(source="x.com.evil.test/status/1")).source_kind, "non_tweet")
        self.assertEqual(self.context(signal(source="x.com")).source_kind, "non_tweet")
        self.assertEqual(self.context(signal().replace("sources:\n- x.com/a/status/1\n", "")).source_kind, "unknown")


class GateTests(unittest.TestCase):
    def setUp(self):
        self.config = pg.default_config()
        self.ctx = pg.build_signal_context(Path("shared-signal.md"), signal(), self.config,
                                          datetime(2026, 12, 2, 15, 5))
        self.market = self.config["gates"]["market_reaction_gate"]
        self.provider = md.MarketDataProvider(self.config["market_data"])

    def snapshot(self, chg: float = 6.0, vr: float = 1.0, v20: float = 1.0, kind="closed_v_pv"):
        return md.MarketSnapshot("300843", "SZ", "2026-12-02", kind == "intraday_5d_vr",
                                 10 * (1 + chg / 100), 10, chg, vr, kind, v20=v20 if kind == "closed_v_pv" else None,
                                 data_source="tencent_qt" if kind == "intraday_5d_vr" else "tencent_kline")

    def verdict(self, snapshot=None):
        with patch.object(self.provider, "get_t0_snapshot", return_value=snapshot):
            return pg.evaluate_push_gates(self.ctx, self.config, self.provider)

    def test_v12_boundaries_and_approved_monotonic_fix(self):
        for board, chg in ((10, 7.0001), (20, 12.0001)):
            self.assertEqual(pg.classify_snapshot(self.snapshot(chg=chg), board, self.market)[0], "reacting")
        self.assertEqual(pg.classify_snapshot(self.snapshot(chg=2.73, vr=.98, v20=2.14), 20, self.market)[0], "unreacted")
        self.assertEqual(pg.classify_snapshot(self.snapshot(chg=3.78, vr=1.27, v20=2.34), 20, self.market)[0], "reacting")
        for board in (10, 20):
            previous = "unreacted"
            for index in range(-500, 2501):
                chg = index / 100
                current = pg.classify_snapshot(self.snapshot(chg=chg, vr=2.14, v20=1), board, self.market)[0]
                self.assertGreaterEqual(pg.SEVERITY[pg.STATUS_VERDICT[current]], pg.SEVERITY[pg.STATUS_VERDICT[previous]])
                previous = current
        self.assertEqual(pg.classify_snapshot(self.snapshot(chg=6, vr=2.5), 20, self.market)[0], "gray")

    def test_five_day_threshold_is_not_v_pv_or_v20(self):
        snapshot = self.snapshot(chg=2.73, vr=2.14, kind="intraday_5d_vr")
        self.assertEqual(pg.classify_snapshot(snapshot, 20, self.market)[0], "gray")
        snapshot = self.snapshot(chg=3.1, vr=2.51, kind="intraday_5d_vr")
        self.assertEqual(pg.classify_snapshot(snapshot, 20, self.market)[0], "reacting")
        self.assertEqual(self.verdict(snapshot).targets_metrics[0]["vol_metric_kind"], "intraday_5d_vr")

    def test_existing_status_is_idempotent(self):
        for status, expected in (("unreacted", "allow"), ("unknown", "allow"), ("gray", "defer"),
                                 ("reacting", "veto"), ("overreacted", "veto"), ("digested", "veto"),
                                 ("reactng", "veto"), ("", "veto")):
            ctx = pg.build_signal_context(Path("a.md"), signal(status=status), self.config, self.ctx.eval_time)
            with patch.object(self.provider, "get_t0_snapshot", side_effect=AssertionError("不得重算")):
                result = pg.evaluate_push_gates(ctx, self.config, self.provider)
            self.assertEqual(result.final_verdict, expected)
            self.assertIsNone(result.status_to_persist)

    def test_tier_cannot_be_bypassed(self):
        for enabled, dry in ((True, False), (False, False), (True, True)):
            self.config["global"].update(enabled=enabled, dry_run=dry, rollout_pct=0)
            for tier in ("B", "C", "D", None):
                ctx = pg.build_signal_context(Path("a.md"), signal(tier=tier), self.config, self.ctx.eval_time)
                with patch.object(self.provider, "get_t0_snapshot", side_effect=AssertionError("低评级不得请求行情")):
                    self.assertEqual(pg.evaluate_push_gates(ctx, self.config, self.provider).final_verdict, "veto")

    def test_disable_dry_run_rollout_and_gate_modes(self):
        for override in ({"enabled": False}, {"dry_run": True}, {"rollout_pct": 0}):
            self.config["global"].update(pg.default_config()["global"])
            self.config["global"].update(override)
            result = self.verdict(None)
            self.assertEqual(result.final_verdict, "allow")
            self.assertIsNone(result.status_to_persist)
        self.config["global"].update(pg.default_config()["global"])
        self.market["mode"] = "dry_run"
        result = self.verdict(None)
        self.assertEqual((result.final_verdict, result.shadow_verdict), ("allow", "defer"))
        self.market["mode"] = "off"
        self.assertEqual(self.verdict(None).shadow_verdict, "allow")

    def test_veto_wins_over_defer(self):
        ctx = pg.build_signal_context(Path("a.md"), signal(targets="- {code: 300843.SZ}\n- {code: 600519.SH}"),
                                      self.config, self.ctx.eval_time)
        snapshots = [self.snapshot(chg=8), self.snapshot(chg=10)]
        with patch.object(self.provider, "get_t0_snapshot", side_effect=snapshots) as fetch:
            self.assertEqual(pg.evaluate_push_gates(ctx, self.config, self.provider).final_verdict, "veto")
        self.assertEqual(fetch.call_count, 2)

    def test_non_tweet_does_not_fetch_or_persist(self):
        ctx = pg.build_signal_context(Path("a.md"), signal(source="example.com/announcement"), self.config,
                                      self.ctx.eval_time)
        with patch.object(self.provider, "get_t0_snapshot", side_effect=AssertionError("非推文不得拉行情")):
            result = pg.evaluate_push_gates(ctx, self.config, self.provider)
        self.assertEqual((result.final_verdict, result.status_to_persist), ("allow", None))

    def test_missing_data_fail_closed_or_explicit_fail_open(self):
        self.assertEqual(self.verdict(None).fail_closed_triggered, True)
        self.config["global"]["fail_closed"] = False
        result = self.verdict(None)
        self.assertEqual(result.final_verdict, "allow")
        self.assertEqual(result.targets_metrics[0]["data_source"], None)

    def test_fact_guard_is_evaluated_and_aggregated(self):
        gate = self.config["gates"]["fact_guard_gate"]
        gate["mode"] = "enforce"
        ctx = pg.build_signal_context(Path("a.md"), signal(status="unreacted", fact_status="debunked"),
                                      self.config, self.ctx.eval_time)
        self.assertEqual(pg.evaluate_push_gates(ctx, self.config, self.provider).final_verdict, "veto")

    def test_rollout_bucket_is_stable(self):
        self.assertEqual(pg.rollout_bucket(self.ctx, self.config), pg.rollout_bucket(self.ctx, self.config))
        self.assertIn(pg.rollout_bucket(self.ctx, self.config), range(100))


class ConfigAndPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "signal.md"
        self.path.write_text(signal(), encoding="utf-8")
        self.env = {"INVESTRAG_RUN_DIR": str(self.root / "run"), "INVESTRAG_RUNTIME_ROOT": str(self.root / "runtime"),
                    "INVESTRAG_PUSH_GATE_CONFIG": str(self.root / "config.json"),
                    "INVESTRAG_PUSH_GATE_LOG": str(self.root / "decisions.jsonl")}
        self.patcher = patch.dict(os.environ, self.env)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def test_default_has_at_most_40_json_lines(self):
        self.assertEqual(len(pg.DEFAULT_JSON.splitlines()), 31)
        self.assertIsNone(pg.load_gate_config()["gates"]["market_reaction_gate"]["common_thresholds"]["gray_vr_chg_le"])

    def test_partial_override_and_validation(self):
        self.path.with_name("config.json").write_text('{"config_version":"test-v1","global":{"dry_run":true}}')
        self.assertTrue(pg.load_gate_config()["global"]["dry_run"])
        for raw in ('{', '{"config_version":"x","global":{"enabled":"yes"}}',
                    '{"config_version":"x","unknown":1}', '{"config_version":"x","market_data":{"kline_min_bars":1}}',
                    '{"config_version":"x","global":{"rollout_pct":101}}',
                    '{"config_version":"x","admission":{"allowed_tiers":["A"]}}',
                    '{"config_version":"x","global":{"enabled":true},"global":{"enabled":false}}'):
            self.path.with_name("config.json").write_text(raw)
            with self.assertRaises(ValueError):
                pg.load_gate_config()

    def test_run_dir_isolation_does_not_read_home_config(self):
        with patch.dict(os.environ, {"INVESTRAG_RUN_DIR": str(self.root)}, clear=True):
            self.assertEqual(pg.load_gate_config()["config_version"], "v1.2.0-default")
            logger = pg.DecisionLogger(pg.default_config(), self.root)
            self.assertEqual(logger.path, self.root.resolve() / "logs/gate_decisions.jsonl")

    def test_legacy_hermes_root_is_redirected_without_writes(self):
        home = self.root / "home"
        legacy = home / ".hermes/workspaces/investrag-workflow/data"
        runtime = home / ".local/share/investrag-workflow/data"
        with patch.dict(os.environ, {"HOME": str(home), "INVESTRAG_RUNTIME_ROOT": str(legacy)}, clear=True):
            with patch("builtins.print") as warning:
                self.assertEqual(pg._runtime_root(), runtime)
                logger = pg.DecisionLogger(pg.default_config(), self.root)
                self.assertEqual(logger.path, runtime / "logs/gate_decisions.jsonl")
                config_path = runtime / "config/push_gate.json"
                config_path.parent.mkdir(parents=True)
                config_path.write_text('{"config_version":"redirect-test"}', encoding="utf-8")
                self.assertEqual(pg._config_path(), config_path)
                self.assertEqual(pg.load_gate_config()["config_version"], "redirect-test")
                with pg.signal_lock(self.path):
                    pass
                self.assertIn("read-only legacy data", warning.call_args.args[0])
            self.assertTrue((runtime / "locks").is_dir())
            self.assertFalse(legacy.exists())

    def test_frontmatter_patch_preserves_body_bytes_and_permissions(self):
        self.path.chmod(0o640)
        text = self.path.read_text()
        body = text.split("---", 2)[2].encode()
        pg.update_frontmatter(self.path, {"price_status": "gray", "fact_status": "unverified"}, missing_only=True)
        pg.update_frontmatter(self.path, {"price_status": "reacting"}, missing_only=True)
        self.assertEqual(self.path.read_text().split("---", 2)[2].encode(), body)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.path.read_text().count("price_status:"), 1)
        pg.update_frontmatter(self.path, {"price_status": None})
        self.assertNotIn("price_status:", self.path.read_text())

    def test_audit_has_config_rules_metrics_sources_and_outcome(self):
        config = pg.load_gate_config()
        ctx = pg.build_signal_context(self.path, self.path.read_text(), config, datetime(2026, 12, 2, 15, 5))
        provider = md.MarketDataProvider(config["market_data"])
        result = pg.evaluate_push_gates(ctx, config, provider)
        logger = pg.DecisionLogger(config, self.root)
        self.assertTrue(logger.append(ctx, result, pushed=False, push_result="blocked"))
        row = json.loads(Path(self.env["INVESTRAG_PUSH_GATE_LOG"]).read_text())
        for field in ("decision_id", "config_version", "triggering_gates", "gate_decisions", "targets_metrics",
                      "final_verdict", "shadow_verdict", "pushed", "push_result"):
            self.assertIn(field, row)
        log_path = Path(self.env["INVESTRAG_PUSH_GATE_LOG"])
        with patch.object(Path, "open", side_effect=OSError("read-only volume")):
            self.assertFalse(logger.append(ctx, result, pushed=False))
        self.assertEqual(len(log_path.read_text().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
