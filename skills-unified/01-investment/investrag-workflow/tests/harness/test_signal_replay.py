"""正式 Signal 历史回放 backtest 的离线业务测试（零外发、零写入、断点续跑、v1.2 对照）。"""

import importlib
import json
import runpy
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

WORKFLOW = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORKFLOW / "scripts/harness/adapters"))
market = importlib.import_module("market_data")
gate = importlib.import_module("push_gate")
pusher = importlib.import_module("feishu_signal_pusher")

# runpy 返回的是 globals 副本；patch 必须作用于函数真实 __globals__。
replay = runpy.run_path(str(WORKFLOW / "scripts/signal_replay.py"))
replay_globals = replay["collect"].__globals__
NOW = datetime(2026, 12, 3, 16, 0)


def bar(day, close, volume, open_=None, high=None, low=None):
    open_ = close if open_ is None else open_
    high = close if high is None else high
    low = close if low is None else low
    return [day, str(open_), str(close), str(high), str(low), str(volume)]


def series(days, closes, volumes):
    return [bar(d, c, v) for d, c, v in zip(days, closes, volumes, strict=True)]


def with_prev(rows, index, prev_close, *, volume=None):
    """qfq 序列中信号日的昨收=除权参考价，可与前一 bar 收盘不同。"""
    rows = [list(r) for r in rows]
    if volume is not None:
        rows[index][5] = str(volume)
    rows[index] = rows[index][:6] + [str(prev_close)]
    return rows


DAYS = ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02"]
INDEX_ROWS = series(DAYS, [3000] * 7, [1000] * 7)


def signal_text(targets="- {code: 300001.SZ, name: 测试}", *, day="2026-12-01", tier="B+",
                status=None, source="https://x.com/a/status/1", extra=""):
    lines = [f"date: {day}", f"signal_tier: {tier}", "pushed: false", f"sources:\n- {source}"]
    if status is not None:
        lines.append(f"price_status: {status}")
    return ("---\ntitle: 测试信号\n" + "\n".join(lines) + f"\nsignal_targets:\n{targets}\n{extra}---\n正文\n")


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.signals = self.root / "kb/03_memory/signals"
        self.signals.mkdir(parents=True)
        self.out = self.root / "replay-out"
        self.args = SimpleNamespace(signals_dir=self.signals, out=self.out, limit=0,
                                    sleep=0.0, no_disk_cache=False)
        self.klines = {"sh000001": INDEX_ROWS}
        self.sleeps = []

    def add_signal(self, name, text):
        (self.signals / f"{name}.md").write_text(text, encoding="utf-8")

    def fake_kline(self, code, suffix, signal_date, now):
        return self.klines.get(suffix.lower() + code)

    def run_collect(self, **overrides):
        args = SimpleNamespace(**{**vars(self.args), **overrides})
        self.sleeps.clear()
        fake_now = [0.0]

        def clock():
            return fake_now[0]

        def sleeper(seconds):
            self.sleeps.append(seconds)
            fake_now[0] += seconds

        real_market = replay["ReplayMarket"]

        def market_factory(*a, **k):
            k.setdefault("clock", clock)
            k.setdefault("sleeper", sleeper)
            return real_market(*a, **k)

        def fake_read(provider_self, url):
            ticker = url.split("param=", 1)[-1].split(",", 1)[0]
            rows = self.klines.get(ticker)
            if rows is None:
                raise OSError(f"offline fixture missing {ticker}")
            provider_self.adjust_by_ticker[ticker] = "qfq"
            return json.dumps({"data": {ticker: {"qfqday": rows}}}).encode()

        with (patch.object(market.MarketDataProvider, "_read", autospec=True, side_effect=fake_read),
              patch.object(gate, "update_frontmatter",
                           side_effect=AssertionError("frontmatter write forbidden")) as update,
              patch.object(gate, "persist_status",
                           side_effect=AssertionError("status persist forbidden")) as persist,
              patch.object(pusher, "send_signal",
                           side_effect=AssertionError("send forbidden")) as send,
              patch.object(pusher, "feishu_push_markdown",
                           side_effect=AssertionError("feishu forbidden")) as feishu,
              patch.object(pusher, "push_via_available_channel",
                           side_effect=AssertionError("lark-cli forbidden")) as lark,
              patch.dict(replay_globals, {"ReplayMarket": market_factory})):
            summary = replay["collect"](args, now=NOW)
        self.assertEqual((update.call_count, persist.call_count, send.call_count,
                          feishu.call_count, lark.call_count), (0, 0, 0, 0, 0))
        return summary

    def entries(self):
        return [json.loads(line) for line in
                (self.out / "replay_decisions.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_full_replay_zero_writes_zero_sends_and_hash_evidence(self):
        # 20cm 6% 放量：v1.2 unreacted（非单调空洞）→ v1 gray（获批修复）。
        # vr=168/80=2.1>2；v20=168/mean(100×4+80)=168/96=1.75≤2，只触发 gray_vr_gt。
        self.klines["sz300001"] = with_prev(
            series(DAYS, [10, 10, 10, 10, 10, 10.6, 10.6], [100, 100, 100, 100, 80, 168, 100]),
            5, 10)
        self.add_signal("fix", signal_text(day="2026-12-01", status="unreacted"))
        # 主板 8%：两版都 reacting。
        self.klines["sh600001"] = series(DAYS, [10, 10, 10, 10, 10, 10.8, 10.8], [100] * 7)
        self.add_signal("hot", signal_text(targets="- {code: 600001.SH, name: 主板}", day="2026-12-01"))
        self.add_signal("no_code", signal_text(targets="- 某公司", day="2026-12-01"))
        before = {p.name: p.read_bytes() for p in self.signals.iterdir()}

        summary = self.run_collect()

        self.assertTrue(summary["signals_tree_unchanged"])
        self.assertEqual(summary["feishu_calls"], 0)
        self.assertEqual({p.name: p.read_bytes() for p in self.signals.iterdir()}, before)
        entries = {e["signal_id"]: e for e in self.entries()}
        fix = entries["fix"]
        self.assertTrue(fix["determinate"])
        self.assertEqual((fix["v12_state"], fix["v1_state"]), ("unreacted", "gray"))
        self.assertEqual(fix["existing_price_status_ignored"], "unreacted")
        self.assertEqual(fix["diff_rows"][0]["v12_verdict"], "unreacted")
        self.assertEqual(fix["diff_rows"][0]["v1_verdict"], "gray")
        self.assertTrue(fix["dry_run"])
        self.assertFalse(fix["pushed"])
        self.assertEqual(entries["hot"]["v1_state"], "reacting")
        self.assertEqual(entries["no_code"]["reason_categories"], ["parse_failed"])
        # 决策日志只落独立回放目录，绝无生产 gate_decisions.jsonl。
        self.assertFalse((self.out / "runtime/logs/gate_decisions.jsonl").exists())
        self.assertFalse(any(p.name == "gate_decisions.jsonl" for p in self.root.rglob("*")))
        self.assertTrue((self.out / "signals_sha256_before.json").exists())
        self.assertEqual((self.out / "signals_sha256_before.json").read_bytes(),
                         (self.out / "signals_sha256_after.json").read_bytes())

    def test_report_caliber_diff_table_and_random_sampling(self):
        self.klines["sz300001"] = with_prev(
            series(DAYS, [10, 10, 10, 10, 10, 10.6, 10.6], [100, 100, 100, 100, 80, 168, 100]),
            5, 10)
        for i in range(4):
            self.add_signal(f"s{i}", signal_text(day="2026-12-01"))
        self.run_collect()
        report = replay["build_report"](self.out, seed=7)
        self.assertEqual(report["totals"]["determinate"], 4)
        self.assertEqual(report["three_states_v1"], {"reacting": 0, "gray": 4, "unreacted": 0})
        self.assertEqual(report["three_states_v12"], {"reacting": 0, "gray": 0, "unreacted": 4})
        diff = report["v12_vs_v1"]
        self.assertEqual(diff["signal_level_diff_count"], 4)
        self.assertEqual(diff["monotonic_fix_20cm_5_7_count"], 4)
        for row in diff["target_level_diffs"]:
            self.assertEqual(row["board_limit"], 20)
            self.assertTrue(5 < row["chg_pct"] <= 7)
            self.assertGreater(row["vol_ratio"], 2.0)
            self.assertEqual((row["v12_verdict"], row["v1_verdict"]), ("unreacted", "gray"))
        self.assertEqual(report["by_board"]["20cm"]["v1"]["gray"], 4)
        # 随机抽验可复现且不挑样本：同 seed 两次一致。
        again = replay["build_report"](self.out, seed=7)
        self.assertEqual([s["signal_id"] for s in report["random_recheck_samples"]],
                         [s["signal_id"] for s in again["random_recheck_samples"]])
        self.assertEqual(len(report["random_recheck_samples"]), 4)
        markdown = replay["render_markdown"](report)
        self.assertIn("qfq", markdown)
        self.assertIn("逐条 diff 表", markdown)
        self.assertIn("outside_kline_window", markdown)

    def test_reason_categories_halted_window_and_non_trading_day(self):
        # 停牌：信号日在序列内部断档。
        self.klines["sz300001"] = series(
            ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-02"],
            [10] * 6, [100] * 6)
        self.add_signal("halted", signal_text(day="2026-12-01"))
        # 扩窗后信号日仍早于可得 K 窗口 → outside_kline_window 单列。
        self.klines["sh600002"] = series(["2026-11-30", "2026-12-01", "2026-12-02"], [10] * 3, [100] * 3)
        self.add_signal("old", signal_text(targets="- {code: 600002.SH, name: 新股}", day="2026-11-25"))
        # 非交易日（周日，指数无 bar）：用信号日之前最近已收盘 bar 判定（v1.2 回退口径）。
        self.add_signal("sunday", signal_text(targets="- {code: 600003.SH, name: 周日}", day="2026-11-29"))
        self.klines["sh600003"] = series(DAYS, [10] * 7, [100] * 7)
        # 零量当日 → halted。
        self.klines["sh600004"] = series(DAYS, [10] * 7, [100] * 5 + [0, 100])
        self.add_signal("zero_vol", signal_text(targets="- {code: 600004.SH, name: 零量}", day="2026-12-01"))
        # 日期缺失。
        self.add_signal("no_date", signal_text(day="null"))
        self.run_collect()
        entries = {e["signal_id"]: e for e in self.entries()}
        self.assertEqual(entries["halted"]["reason_categories"], ["halted"])
        self.assertEqual(entries["old"]["reason_categories"], ["outside_kline_window"])
        self.assertTrue(entries["sunday"]["determinate"])
        self.assertEqual(entries["sunday"]["targets_metrics"][0]["bar_date"], "2026-11-27")
        self.assertEqual(entries["sunday"]["v1_state"], "unreacted")
        self.assertEqual(entries["zero_vol"]["reason_categories"], ["halted"])
        self.assertEqual(entries["no_date"]["reason_categories"], ["missing_signal_date"])
        report = replay["build_report"](self.out)
        self.assertEqual(report["totals"]["determinate"], 1)
        # 不可判定绝不入 unreacted 统计：只有周日回退这一条可判定。
        self.assertEqual(sum(report["three_states_v1"].values()), 1)
        self.assertEqual(report["reason_categories"]["outside_kline_window"], 1)
        self.assertNotIn("no_trading_session", report["reason_categories"])

    def test_resume_dedup_and_polite_rate_limit(self):
        self.klines["sz300001"] = series(DAYS, [10] * 7, [100] * 7)
        self.add_signal("a", signal_text(day="2026-12-01"))
        first = self.run_collect()
        self.assertEqual(first["written"], 1)
        second = self.run_collect()
        self.assertEqual((second["written"], second["resumed_skipped"]), (0, 1))
        self.assertEqual(len(self.entries()), 1)
        # 内容变更后重放同 signal_id 追加新记录（断点续跑不重复未变条目）。
        self.add_signal("a", signal_text(day="2026-12-02"))
        third = self.run_collect()
        self.assertEqual(third["written"], 1)
        self.assertEqual(len(self.entries()), 2)
        # 限速：同一次运行内多个新标的取数之间按 sleep 间隔礼貌等待。
        fresh = self.root / "rate-limit-out"
        self.klines["sh600001"] = series(DAYS, [10] * 7, [100] * 7)
        self.add_signal("b", signal_text(targets="- {code: 600001.SH, name: 另一家}", day="2026-12-01"))
        self.run_collect(out=fresh, sleep=0.35, no_disk_cache=True)
        self.assertGreaterEqual(len(self.sleeps), 1)
        self.assertTrue(all(0 < s <= 0.35 for s in self.sleeps))

    def test_extended_parse_covers_ticker_stock_and_tier_styles(self):
        config = gate.default_config()
        prefixes = config["gates"]["market_reaction_gate"]["boards"]["20cm"]["prefixes"]
        styles = [
            "- confidence: high\n  name: 腾景\n  ticker: '688195'\n",
            "  - stock: \"000021\"\n    name: 深科技\n",
            "- stock_code: 600519\n",
            "- reason: 梯队\n  stocks:\n  - 688008_澜起科技\n  - 002371_北方华创\n  tier: 1\n",
            "- '002046'\n- '300308'\n",
            "- 东材科技(601208.SH) — 认证\n",
        ]
        expected = [{"688195"}, {"000021"}, {"600519"}, {"688008", "002371"},
                    {"002046", "300308"}, {"601208"}]
        base_counts = [0, 0, 0, 2, 2, 0]  # stocks: 梯队与裸代码行 push_gate 已覆盖，其余由扩展兜底
        for style, codes, base in zip(styles, expected, base_counts, strict=True):
            text = signal_text(targets=style)
            ctx, extra, _ = replay["parse_signal"](Path("x.md"), text, config, market.market_time(NOW))
            self.assertEqual({t.code for t in ctx.targets}, codes, style)
            self.assertEqual(extra, len(codes) - base, style)
            for target in ctx.targets:
                self.assertEqual(target.board_limit, 20 if target.code.startswith(tuple(prefixes)) else 10)
        # companies 兜底同样扩展。
        text = ("---\ndate: 2026-12-01\nsignal_tier: B+\ncompanies:\n- 688521_芯原股份\n---\n正文\n")
        ctx, _, _ = replay["parse_signal"](Path("y.md"), text, config, market.market_time(NOW))
        self.assertEqual({t.code for t in ctx.targets}, {"688521"})

    def test_signal_state_uses_strongest_target(self):
        self.klines["sz300001"] = series(DAYS, [10] * 7, [100] * 7)
        self.klines["sh600001"] = series(DAYS, [10, 10, 10, 10, 10, 10.8, 10.8], [100] * 7)
        targets = "- {code: 300001.SZ, name: 平静}\n- {code: 600001.SH, name: 大涨}"
        self.add_signal("multi", signal_text(targets=targets, day="2026-12-01"))
        self.run_collect()
        entry = self.entries()[0]
        self.assertEqual(entry["board_class"], "mixed")
        self.assertEqual(entry["v1_state"], "reacting")
        self.assertEqual(len(entry["targets_metrics"]), 2)  # collect_all：reacting 不短路

    def test_ex_dividend_flag_and_qfq_caliber(self):
        # 腾讯 qfq 序列除权日 bar 尾部附 FH dict（cqr=除权日）；信号日在其后 → 标记。
        rows = series(DAYS, [10, 10, 10, 9.0, 9.0, 9.54, 9.54], [100] * 7)
        rows[3] = rows[3] + [{"cqr": "2026-11-27", "FHcontent": "10派1元"}]
        self.klines["sz300001"] = rows
        self.add_signal("ex", signal_text(day="2026-12-01"))
        summary = self.run_collect()
        self.assertTrue(summary["signals_tree_unchanged"])
        entry = self.entries()[0]
        row = entry["targets_metrics"][0]
        self.assertTrue(row["ex_dividend_during_window"])
        self.assertEqual(row["ex_dividend_date"], "2026-11-27")
        self.assertEqual(row["adjust"], "qfq")
        self.assertIn("closed_v_pv", row["volume_caliber"])
        # qfq 口径 chg = 9.54/9.0-1 = 6%（除权后前收 9.0，非除权前 10.0）。
        self.assertAlmostEqual(row["chg_pct"], 6.0, places=6)
        report = replay["build_report"](self.out)
        self.assertIn("300001.SZ", report["ex_dividend_during_window_tickers"])

    def test_extended_parse_nested_company_and_salvaged_frontmatter(self):
        config = gate.default_config()
        now = market.market_time(NOW)
        # company: 代码_名称 键。
        text = signal_text(targets="  - tier: T1\n    company: 301069_凯盛新材\n    logic: 涨价")
        ctx, extra, salvaged = replay["parse_signal"](Path("c.md"), text, config, now)
        self.assertEqual({t.code for t in ctx.targets}, {"301069"})
        self.assertFalse(salvaged)
        # 嵌套 primary/secondary 双层列表与 名称_代码: 键。
        text = signal_text(targets="  primary:\n  - - '002046'\n    - 福晶科技\n  - - '603083'\n    - 剑桥科技")
        ctx, _, _ = replay["parse_signal"](Path("n.md"), text, config, now)
        self.assertEqual({t.code for t in ctx.targets}, {"002046", "603083"})
        text = signal_text(targets="  tier1_持仓:\n    - 铜冠铜箔_301217: \"提价\"\n    - 德福科技_301511: \"放量\"")
        ctx, _, _ = replay["parse_signal"](Path("k.md"), text, config, now)
        self.assertEqual({t.code for t in ctx.targets}, {"301217", "301511"})
        # 重复键损坏 frontmatter：只读重建 date/tier，不改文件。
        broken = ("---\ndate: 2026-12-01\nsignal_tier: A-\npushed: false\n"
                  "signal_targets:\n  - ticker: \"300408\"\n    name: 三环\n"
                  "grade: A-\npushed: false\n---\n正文\n")
        ctx, extra, salvaged = replay["parse_signal"](Path("b.md"), broken, config, now)
        self.assertTrue(salvaged)
        self.assertTrue(ctx.frontmatter_valid)
        self.assertEqual(ctx.signal_date, "2026-12-01")
        self.assertEqual(ctx.tier, "A-")
        self.assertEqual({t.code for t in ctx.targets}, {"300408"})

    def test_coverage_headline_and_day_adjust_edge_listing(self):
        # 覆盖率结论进正文开头；day 回退行边缘统计（0条也要明说）。
        self.klines["sz300001"] = series(DAYS, [10] * 7, [100] * 7)
        self.add_signal("cov", signal_text(day="2026-12-01"))
        self.add_signal("no_code", signal_text(targets="- 某公司", day="2026-12-01"))

        def fake_read(provider_self, url):
            ticker = url.split("param=", 1)[-1].split(",", 1)[0]
            rows = self.klines.get(ticker)
            if rows is None:
                raise OSError(f"offline fixture missing {ticker}")
            key = "day" if ticker == "sz300001" else "qfqday"
            provider_self.adjust_by_ticker[ticker] = "day" if key == "day" else "qfq"
            return json.dumps({"data": {ticker: {key: rows}}}).encode()

        args = SimpleNamespace(**vars(self.args))
        with patch.object(market.MarketDataProvider, "_read", autospec=True, side_effect=fake_read):
            replay["collect"](args, now=NOW)
        report = replay["build_report"](self.out)
        self.assertEqual(report["coverage"]["determinate"], 1)
        self.assertEqual(report["coverage"]["samples"], 2)
        self.assertEqual(report["coverage"]["pct"], 50.0)
        markdown = replay["render_markdown"](report)
        head = markdown.split("## 1.")[0]
        self.assertIn("覆盖率结论", head)
        self.assertIn("50.0%", head)
        self.assertIn("更根本的限制", head)
        # 本 fixture chg=0/vr=1：无边缘 → 明说 0 条。
        self.assertEqual(report["day_adjust"]["rows"], 1)
        self.assertEqual(report["day_adjust"]["edge_count"], 0)
        self.assertIn("0 条边缘", markdown)
        # 边缘 fixture：20cm chg=11.5%（距12%阈值0.5%）→ 单列。
        edge_rows = series(DAYS, [10, 10, 10, 10, 10, 11.15, 11.15], [100] * 7)
        self.klines["sz300001"] = edge_rows
        fresh = self.root / "edge-out"
        with patch.object(market.MarketDataProvider, "_read", autospec=True, side_effect=fake_read):
            replay["collect"](SimpleNamespace(**{**vars(self.args), "out": fresh}), now=NOW)
        edge_report = replay["build_report"](fresh)
        self.assertEqual(edge_report["day_adjust"]["edge_count"], 1)
        row = edge_report["day_adjust"]["edge_rows"][0]
        self.assertEqual(row["code"], "300001")
        self.assertTrue(row["near_chg_threshold"])
        self.assertIn("11.5", replay["render_markdown"](edge_report))

    def test_kline_host_fallback_stays_same_endpoint(self):
        # web 主机限流（OSError）→ 回退 ifzq.gtimg.cn 同接口同参数，仍零外发第三方。
        self.klines["sz300001"] = series(DAYS, [10] * 7, [100] * 7)
        self.add_signal("fb", signal_text(day="2026-12-01"))
        seen = []

        def fake_read(provider_self, url):
            seen.append(url)
            if url.startswith(("https://web.ifzq.gtimg.cn", "https://ifzq.gtimg.cn")):
                raise OSError("HTTP Error 501: Not Implemented")
            ticker = url.split("param=", 1)[-1].split(",", 1)[0]
            rows = self.klines.get(ticker)
            if rows is None:
                raise OSError(f"offline fixture missing {ticker}")
            provider_self.adjust_by_ticker[ticker] = "qfq"
            return json.dumps({"data": {ticker: {"qfqday": rows}}}).encode()

        args = SimpleNamespace(**{**vars(self.args), "no_disk_cache": True})
        with patch.object(market.MarketDataProvider, "_read", autospec=True, side_effect=fake_read):
            summary = replay["collect"](args, now=NOW)
        self.assertTrue(summary["signals_tree_unchanged"])
        self.assertGreaterEqual(summary["kline_host_fallback_fetches"], 1)
        fallbacks = [u for u in seen if u.startswith("https://proxy.finance.qq.com/ifzqgtimg")]
        self.assertTrue(fallbacks)
        for url in seen:
            self.assertTrue(url.startswith(("https://web.ifzq.gtimg.cn", "https://ifzq.gtimg.cn",
                                            "https://proxy.finance.qq.com/ifzqgtimg")))
            self.assertIn("/appstock/app/fqkline/get?param=", url)
        entry = self.entries()[0]
        self.assertTrue(entry["determinate"])

    def test_out_dir_inside_signals_tree_is_rejected(self):
        self.add_signal("a", signal_text())
        args = SimpleNamespace(**{**vars(self.args), "out": self.signals / "out"})
        with self.assertRaises(ValueError):
            replay["collect"](args, now=NOW)


if __name__ == "__main__":
    unittest.main()
