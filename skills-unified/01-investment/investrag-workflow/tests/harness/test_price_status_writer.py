"""price_status T+0 写入器：v1.2 三态阈值 / 推文来源限定 / 幂等 / 缺数据保守。"""
import importlib.util
import json
import unittest.mock
import tempfile
import unittest
from pathlib import Path

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
import sys
sys.path.insert(0, str(ADAPTERS))
spec = importlib.util.spec_from_file_location("psw_under_test", ADAPTERS / "price_status_writer.py")
psw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(psw)

# 与阈值实证同构的K线：prev close 10 vol 1000（20日均量近似1000）
def k(day_close, day_vol, date="2026-12-02"):
    prior = [[f"2026-11-{d:02d}", "10", "10", "10", "10", "1000"] for d in range(10, 30)]
    return prior + [["2026-12-01", "10", "10", "10", "10", "1000"],
                    [date, "10", str(day_close), str(day_close), "10", str(day_vol)]]

SIG = """---
date: 2026-12-02
rating: B+
sources:
- x.com/a/status/1
signal_targets:
- {{code: {code}.SZ, name: 测试, thesis: t}}
---
body"""


class ClassifyTests(unittest.TestCase):
    def test_v12_thresholds(self):
        # 20cm：+20%→reacting；+8.35%→gray（盲区）；+3.78%×2.34倍量→reacting；+2.73%×2.14→unreacted
        self.assertEqual(psw.classify_t0(20.0, 1.8, 1.9, True, 20), "reacting")
        self.assertEqual(psw.classify_t0(8.35, 1.06, 1.22, False, 20), "gray")
        self.assertEqual(psw.classify_t0(3.78, 1.27, 2.34, False, 20), "reacting")
        self.assertEqual(psw.classify_t0(2.73, 0.98, 2.14, False, 20), "unreacted")
        # 主板：+4.18%×量比2.14→gray（温和放量存疑）；+6%→gray；-2.76%→unreacted
        self.assertEqual(psw.classify_t0(4.18, 2.14, 1.97, False, 10), "gray")
        self.assertEqual(psw.classify_t0(6.0, 1.0, 1.0, False, 10), "gray")
        self.assertEqual(psw.classify_t0(-2.76, 0.7, 1.02, False, 10), "unreacted")

    def test_board_limit(self):
        self.assertEqual(psw.board_limit("300843"), 20)
        self.assertEqual(psw.board_limit("688629"), 20)
        self.assertEqual(psw.board_limit("600186"), 10)
        self.assertEqual(psw.board_limit("002371"), 10)


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.sig = Path(self.temp.name) / "s.md"

    def tearDown(self):
        self.temp.cleanup()

    def test_tweet_source_missing_field_written_reacting(self):
        self.sig.write_text(SIG.format(code="300843"))
        v = psw.ensure_price_status(self.sig, fetch=lambda c: k(12.0, 1800))
        self.assertEqual(v, "reacting")
        t = self.sig.read_text()
        self.assertIn("price_status: reacting", t)
        self.assertIn("fact_status: unverified", t)

    def test_non_tweet_source_untouched(self):
        self.sig.write_text(SIG.format(code="300843").replace("x.com/a/status/1", "cninfo.com.cn/ann/1"))
        v = psw.ensure_price_status(self.sig, fetch=lambda c: k(12.0, 1800))
        self.assertIsNone(v)
        self.assertNotIn("price_status", self.sig.read_text())

    def test_idempotent_existing_field_not_overwritten(self):
        self.sig.write_text(SIG.format(code="300843").replace("rating: B+", "rating: B+\nprice_status: gray"))
        v = psw.ensure_price_status(self.sig, fetch=lambda c: k(12.0, 1800))
        self.assertEqual(v, "gray")  # 不覆盖裁决器改写的字段
        self.assertEqual(self.sig.read_text().count("price_status"), 1)

    def test_missing_kline_conservative_gray(self):
        self.sig.write_text(SIG.format(code="300843"))
        v = psw.ensure_price_status(self.sig, fetch=lambda c: None)
        self.assertEqual(v, "gray")

    def test_multi_target_any_reacting_wins(self):
        text = SIG.format(code="300843") + "\n- {code: 600186.SH, name: b, thesis: t}"
        # 第二个 target 在 body 里没关系——targets 正则扫全文；构造两个都在 frontmatter
        text = SIG.format(code="300843").replace(
            "- {code: 300843.SZ, name: 测试, thesis: t}",
            "- {code: 300843.SZ, name: 测试, thesis: t}\n- {code: 600186.SH, name: b, thesis: t}")
        self.sig.write_text(text)
        def fetch(c):
            return k(12.0, 1800) if c.startswith("sz") else k(10.0, 900)
        self.assertEqual(psw.ensure_price_status(self.sig, fetch=fetch), "reacting")


if __name__ == "__main__":
    unittest.main()


class FailClosedAndCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.sig = Path(self.temp.name) / "s.md"

    def tearDown(self):
        self.temp.cleanup()

    def test_fetch_raises_conservative_gray(self):
        self.sig.write_text(SIG.format(code="300843"))
        def boom(c):
            raise OSError("network down")
        self.assertEqual(psw.ensure_price_status(self.sig, fetch=boom), "gray")

    def test_cache_same_code_fetched_once(self):
        psw._KLINE_CACHE.clear()
        calls = []
        def counting(tcode):
            calls.append(tcode)
            return k(10.5, 900)
        with unittest.mock.patch.object(psw, "fetch_kline", counting):
            psw._cached_fetch("sz300843")
            psw._cached_fetch("sz300843")
        self.assertEqual(len(calls), 1)
        psw._KLINE_CACHE.clear()

    def test_reacting_short_circuits_remaining_targets(self):
        text = SIG.format(code="300843").replace(
            "- {code: 300843.SZ, name: 测试, thesis: t}",
            "- {code: 300843.SZ, name: 测试, thesis: t}\n- {code: 600186.SH, name: b, thesis: t}")
        fetched = []
        def fetch(c):
            fetched.append(c)
            return k(12.0, 1800)  # 第一个就 reacting
        self.assertEqual(psw.classify_signal(text, fetch=fetch), "reacting")
        self.assertEqual(len(fetched), 1)  # 第二个标的未取数

    def test_pusher_fail_closed_on_writer_exception(self):
        # pusher 集成：writer 抛异常 → 推文信号按 gray 延迟，不得放行推送
        import importlib.util as iu, json, os
        from unittest.mock import patch
        kb, run = Path(self.temp.name)/"kb", Path(self.temp.name)/"run"
        kb.mkdir(); run.mkdir()
        p = kb/"s.md"; p.write_text(SIG.format(code="300843"))
        (run/"step5_signal.json").write_text(json.dumps({"artifacts":[str(p)]}))
        with patch.dict(os.environ, {"INVESTRAG_KB_ROOT":str(kb), "INVESTRAG_RUN_DIR":str(run)}):
            sp = iu.spec_from_file_location("pusher_fc", ADAPTERS/"feishu_signal_pusher.py")
            mod = iu.module_from_spec(sp); sp.loader.exec_module(mod)
        with patch.object(mod, "feishu_push_markdown", side_effect=AssertionError("不得推送")), \
             patch("price_status_writer.ensure_price_status", side_effect=RuntimeError("boom")):
            rc = mod.main()
        out = json.loads((run/"step6_signal_push.json").read_text())
        self.assertEqual(rc, 0)
        self.assertFalse(out["pushed"])
        self.assertIn("push_gate_defer", out["summary"])


class FailClosedPersistenceTests(unittest.TestCase):
    """master 孤儿问题：失败态必须落盘（或旁路标记），裁决器次日可接管。"""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.kb = Path(self.temp.name)/"kb"; self.run = Path(self.temp.name)/"run"
        (self.kb/"03_memory"/"signals").mkdir(parents=True); self.run.mkdir()
        self.sig = self.kb/"03_memory"/"signals"/"s.md"
        self.sig.write_text(SIG.format(code="300843"))
        (self.run/"step5_signal.json").write_text(json.dumps({"artifacts":[str(self.sig)]}))
        import importlib.util as iu, os
        from unittest.mock import patch
        with patch.dict(os.environ, {"INVESTRAG_KB_ROOT":str(self.kb), "INVESTRAG_RUN_DIR":str(self.run)}):
            sp = iu.spec_from_file_location("pusher_persist", ADAPTERS/"feishu_signal_pusher.py")
            self.mod = iu.module_from_spec(sp); sp.loader.exec_module(self.mod)

    def tearDown(self):
        self.temp.cleanup()

    def test_writer_exception_persists_gray_with_source(self):
        from unittest.mock import patch
        with patch.object(self.mod, "feishu_push_markdown", side_effect=AssertionError("不得推送")), \
             patch("price_status_writer.ensure_price_status", side_effect=RuntimeError("net down")):
            rc = self.mod.main()
        self.assertEqual(rc, 0)
        t = self.sig.read_text()
        self.assertIn("price_status: gray", t)
        self.assertIn("price_status_source: fail_closed", t)
        # 裁决器扫描条件成立：文件里 gray 可被 _PRICE_RE 命中
        import importlib.util as iu
        sp = iu.spec_from_file_location("adj_scan", ADAPTERS/"gray_adjudicator.py")
        adj = iu.module_from_spec(sp); sp.loader.exec_module(adj)
        m = adj._PRICE_RE.search(t)
        self.assertTrue(m and m.group(2) == "gray")

    def test_persist_failure_writes_sidecar_and_adjudicator_recovers(self):
        from unittest.mock import patch
        with patch.object(self.mod, "feishu_push_markdown", side_effect=AssertionError("不得推送")), \
             patch("price_status_writer.ensure_price_status", side_effect=RuntimeError("net down")), \
             patch.object(self.mod, "_persist_fail_closed_gray", side_effect=OSError("disk full")):
            rc = self.mod.main()
        self.assertEqual(rc, 0)
        sidecar = Path(str(self.sig)+".pending-gray")
        self.assertTrue(sidecar.exists())
        # 裁决器回收旁路：补写 gray、删标记
        import importlib.util as iu, subprocess, sys, json as j
        p = subprocess.run([sys.executable, str(ADAPTERS/"gray_adjudicator.py"),
                            "--kb-root", str(self.kb)], capture_output=True, text=True, timeout=60)
        out = j.loads(p.stdout)
        self.assertTrue(any(r.get("recovered_from") == "pending-gray" for r in out["adjudicated"]))
        self.assertFalse(sidecar.exists())
        self.assertIn("price_status: gray", self.sig.read_text())

    def test_existing_price_status_not_overwritten_by_fail_closed(self):
        self.sig.write_text(SIG.format(code="300843").replace("rating: B+", "rating: B+\nprice_status: reacting"))
        self.mod._persist_fail_closed_gray(self.sig)
        self.assertEqual(self.sig.read_text().count("price_status:"), 1)
        self.assertIn("price_status: reacting", self.sig.read_text())


class TargetParsingTests(unittest.TestCase):
    """master缺陷①：flow/block/dict梯队三种写法都要解析出标的。"""
    def test_flow_and_block_parse_same_targets(self):
        flow = """---
date: 2026-12-02
signal_targets:
- {code: 688072.SH, name: 拓荆科技, thesis: t}
- {code: 301308.SZ, name: x, thesis: t}
---
body"""
        block = """---
date: 2026-12-02
signal_targets:
- code: '688072'
  name: 拓荆科技
- code: '301308'
  name: x
---
body"""
        self.assertEqual(psw.parse_targets(flow), [("688072","SH"),("301308","SZ")])
        self.assertEqual(psw.parse_targets(block), [("688072","SH"),("301308","SZ")])

    def test_dict_tier_style_codes_extracted(self):
        text = """---
date: 2026-12-02
signal_targets:
  第一梯队:
  - 002851_麦格米特 (配合英伟达)
  - 300870_欧陆通
  第二梯队:
  - 鼎龙股份 (300054)
---
body"""
        got = psw.parse_targets(text)
        self.assertIn(("002851","SZ"), got)
        self.assertIn(("300870","SZ"), got)
        self.assertIn(("300054","SZ"), got)

    def test_broken_yaml_falls_back_to_regex(self):
        text = """---
date: 2026-12-02
signal_targets:
- {code: 688072.SH, name: [broken
---
body"""
        self.assertIn(("688072","SH"), psw.parse_targets(text))

    def test_suffix_inference(self):
        self.assertEqual(psw._suffix_for("600186"), "SH")
        self.assertEqual(psw._suffix_for("688072"), "SH")
        self.assertEqual(psw._suffix_for("002371"), "SZ")
        self.assertEqual(psw._suffix_for("300843"), "SZ")
        self.assertEqual(psw._suffix_for("920045"), "BJ")


class IntradayClosedBarTests(unittest.TestCase):
    """master缺陷②（方案A）：盘中不用未收盘bar；当日信号未收盘→gray。"""
    def test_intraday_today_bar_skipped(self):
        ks = k(10.1, 400, date="2026-12-03")  # 当日部分量：量比0.4
        m = psw._metrics_for_date(ks, "2026-12-03", today="2026-12-03", now_hm=(11, 21))
        # 回退到12-02（close 10, vol 1000）→ chg 0%, 量比1.0
        self.assertIsNotNone(m)
        chg, vr, v20, _ = m
        self.assertAlmostEqual(chg, 0.0, places=3)
        self.assertAlmostEqual(vr, 1.0, places=3)

    def test_after_close_today_bar_used(self):
        ks = k(12.0, 2500, date="2026-12-03")
        m = psw._metrics_for_date(ks, "2026-12-03", today="2026-12-03", now_hm=(15, 45))
        chg, vr, _, _ = m
        self.assertAlmostEqual(chg, 20.0, places=3)
        self.assertAlmostEqual(vr, 2.5, places=3)

    def test_today_signal_intraday_is_gray_not_unreacted(self):
        from datetime import datetime
        text = SIG.format(code="300843").replace("date: 2026-12-02", "date: 2026-12-03")
        # 盘中即使量价看似平静也不得判 unreacted
        v = psw.classify_signal(text, fetch=lambda c: k(10.1, 400, date="2026-12-03"),
                                now=datetime(2026, 12, 3, 11, 21))
        self.assertEqual(v, "gray")

    def test_historical_signal_unaffected(self):
        from datetime import datetime
        v = psw.classify_signal(SIG.format(code="300843"),
                                fetch=lambda c: k(10.05, 900),
                                now=datetime(2026, 12, 3, 11, 21))
        self.assertEqual(v, "unreacted")  # 历史信号用已收盘bar，盘中跑也正确
