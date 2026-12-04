"""手建正式 Signal 门禁入口：路径/类型边界、干跑影子、坏配置、重跑与审计定位。"""

import importlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
sys.path.insert(0, str(ADAPTERS))
pusher = importlib.import_module("feishu_signal_pusher")
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")
cli = importlib.import_module("push_signal")

FIXED = datetime(2026, 12, 2, 15, 5, tzinfo=md.SHANGHAI)


def fixed_now(now=None):
    return FIXED


def signal_text(tier: str | None = "B+", status=None, kind: str | None = "signal",
                source="x.com/a/status/1"):
    lines = ["---"]
    if kind is not None:
        lines.append(f"type: {kind}")
    lines += ["title: 手工测试信号", "signal_id: manual-signal", "date: 2026-12-02"]
    if tier is not None:
        lines.append(f"signal_tier: {tier}")
    if status is not None:
        lines.append(f"price_status: {status}")
    lines += ["sources:", f"- {source}", "signal_targets:", "- {code: 600519.SH, name: 测试}",
              "pushed: false", "---", "正文"]
    return "\n".join(lines) + "\n"


def real_signal_text():
    """按真实 KB Signal 形态（无 type、rating/signal_tier、companies fallback）。"""
    return """---
expiry: '2026-12-31'
knowledge_refs:
- theme_液冷散热产业链
pushed: false
rating: B+
signal_push_allowed: true
signal_tier: B+
source: 微信图片
sources:
- x.com/real/status/1
status: active
tags:
- AI算力
companies:
- 600519_贵州茅台
title: 真实形态Signal
sectors: [AI算力]
p2_classification: signal
---
正文
"""


def kline(close=10.1, volume=1000):
    rows = [[f"2026-11-{day:02d}", "10", "10", "10", "10", "2000"] for day in range(10, 30)]
    rows += [["2026-12-01", "10", "10", "10", "10", "2000"],
             ["2026-12-02", "10", str(close), str(close), "10", str(volume)]]
    return rows


def unreacted():
    return kline(close=10.1, volume=1000)


def deferred():
    return kline(close=10.6, volume=1000)


def reacting():
    return kline(close=11.0, volume=2000)


def no_send(*_args):
    raise AssertionError("transport must not be called")


class ManualSignalFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.kb = self.root / "kb"
        self.signals = self.kb / "03_memory/signals"
        self.signals.mkdir(parents=True)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.log_path = self.runtime / "logs/gate_decisions.jsonl"
        self.sig = self.signals / "2026-12-02_manual_signal.md"
        self.saved = {key: os.environ.get(key) for key in (
            "INVESTRAG_KB_ROOT", "INVESTRAG_RUNTIME_ROOT", "INVESTRAG_RUN_DIR", "INVESTRAG_RUN_ID",
            "INVESTRAG_PUSH_GATE_CONFIG", "INVESTRAG_PUSH_GATE_LOG", "FEISHU_APP_ID", "FEISHU_APP_SECRET")}
        for key in self.saved:
            os.environ.pop(key, None)
        os.environ.update({"INVESTRAG_KB_ROOT": str(self.kb),
                           "INVESTRAG_RUNTIME_ROOT": str(self.runtime)})
        self.time_patches = [patch.object(pg, "market_time", fixed_now),
                             patch.object(md, "market_time", fixed_now)]
        for item in self.time_patches:
            item.start()

    def tearDown(self):
        for item in self.time_patches:
            item.stop()
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.temp.cleanup()

    def write(self, text=None, name=None):
        path = self.sig if name is None else self.signals / name
        path.write_text(text if text is not None else signal_text(), encoding="utf-8")
        return path

    def call(self, *args, klines=None, channel=None, config=None, log=None):
        argv = list(args)
        if not any(not item.startswith("-") for item in argv):
            argv.insert(0, str(self.sig))

        def get_kline(_provider, _code, _suffix, _signal_date, _now):
            return klines(_code) if callable(klines) else klines

        extra = {}
        if config is not None:
            extra["INVESTRAG_PUSH_GATE_CONFIG"] = str(config)
        if log is not None:
            extra["INVESTRAG_PUSH_GATE_LOG"] = str(log)
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, extra) if extra else nullcontext(), \
                patch.object(md.MarketDataProvider, "get_kline", get_kline), \
                patch.object(pusher, "push_via_available_channel",
                             side_effect=channel or (lambda _text: {"code": 0, "channel": "mock"})), \
                redirect_stdout(out), redirect_stderr(err):
            rc = cli.main(argv)
        # 临时 step5 只属入口内部输入，退出后不得留下任何目录。
        self.assertEqual(list(self.runtime.glob("manual-signal-gate-*")), [])
        return rc, json.loads(out.getvalue()), err.getvalue()

    def rows(self):
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in self.log_path.read_text().splitlines() if line.strip()]

    def row(self, decision_id):
        return next(row for row in self.rows() if row["decision_id"] == decision_id)

    def valid_config(self, **global_override):
        config = pg.default_config()
        config["global"].update(global_override)
        path = self.root / "gate.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        return path


class PathAndTypeTests(ManualSignalFixture):
    def test_outside_signals_dir_rejected(self):
        outside = self.root / "outside.md"
        outside.write_text(signal_text(), encoding="utf-8")
        rc, out, err = self.call(str(outside), channel=no_send)
        self.assertEqual(rc, 2)
        self.assertEqual(out["verdict"], "error")
        self.assertIn("top-level file", out["reason"])
        self.assertIn("input error", err)
        self.assertEqual(self.rows(), [])

    def test_archive_machine_and_nested_rejected(self):
        for sub in ("_archive", "_machine", "nested"):
            path = self.signals / sub / "signal.md"
            path.parent.mkdir()
            path.write_text(signal_text(), encoding="utf-8")
            rc, out, _ = self.call(str(path), channel=no_send)
            self.assertEqual(rc, 2, sub)
            self.assertIn("top-level file", out["reason"])

    def test_symlink_escape_rejected(self):
        outside = self.root / "outside.md"
        outside.write_text(signal_text(), encoding="utf-8")
        link = self.signals / "link.md"
        link.symlink_to(outside)
        rc, out, _ = self.call(str(link), channel=no_send)
        self.assertEqual(rc, 2)
        self.assertIn("top-level file", out["reason"])

    def test_non_markdown_and_missing_rejected(self):
        text_file = self.signals / "signal.txt"
        text_file.write_text(signal_text(), encoding="utf-8")
        rc, out, _ = self.call(str(text_file), channel=no_send)
        self.assertEqual(rc, 2)
        self.assertIn("not a Markdown file", out["reason"])
        rc, out, _ = self.call(str(self.signals / "missing.md"), channel=no_send)
        self.assertEqual(rc, 2)
        self.assertIn("not found", out["reason"])

    def test_known_non_signal_types_rejected(self):
        for kind in ("readme", "committee_analysis"):
            path = self.write(signal_text(kind=kind))
            rc, out, _ = self.call(str(path), "--dry-run", klines=unreacted(), channel=no_send)
            self.assertEqual(rc, 2, kind)
            self.assertIn("is not a signal", out["reason"])

    def test_signal_like_types_and_missing_type_accepted(self):
        for kind in (None, "signal", '"signal"', "投资信号", "chain_signal"):
            self.write(signal_text(kind=kind))
            rc, out, _ = self.call("--dry-run", klines=unreacted(), channel=no_send)
            self.assertEqual(rc, 0, kind)
            self.assertTrue(out["dry_run"])

    def test_missing_rating_is_input_error(self):
        self.write(signal_text(tier=None))
        rc, out, err = self.call("--dry-run", klines=unreacted(), channel=no_send)
        self.assertEqual(rc, 2)
        self.assertIn("missing rating", out["reason"])
        self.assertIn("input error", err)
        self.assertEqual(self.rows(), [])

    def test_missing_frontmatter_rejected(self):
        path = self.write("正文没有 frontmatter\n")
        rc, out, _ = self.call(str(path), "--dry-run", channel=no_send)
        self.assertEqual(rc, 2)
        self.assertIn("no frontmatter", out["reason"])

    def test_real_signal_shape_dry_run_is_byte_identical(self):
        path = self.write(real_signal_text())
        before = path.read_bytes()
        rc, out, _ = self.call("--dry-run", klines=unreacted(), channel=no_send)
        self.assertEqual((rc, out["pushed"]), (0, False))
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(pg.pending_path(path).exists())
        row = self.row(out["decision_id"])
        self.assertEqual(row["signal_file"], "03_memory/signals/2026-12-02_manual_signal.md")
        self.assertEqual(row["tier"], "B+")

    def test_quoted_signal_type_and_relative_path_accepted(self):
        self.write(signal_text(kind='"signal"'))
        rc, out, _ = self.call("03_memory/signals/2026-12-02_manual_signal.md", "--dry-run",
                               klines=unreacted(), channel=no_send)
        self.assertEqual(rc, 0)
        self.assertEqual(out["signal"], str(self.sig))
        self.assertTrue(out["dry_run"])


class AdmissionAndBusinessTests(ManualSignalFixture):
    def test_low_tier_skips_in_formal_and_dry_run(self):
        path = self.write(signal_text(tier="C"))
        before = path.read_bytes()
        for args in ((), ("--dry-run",)):
            rc, out, _ = self.call(*args, klines=unreacted(), channel=no_send)
            self.assertEqual((rc, out["verdict"], out["pushed"]), (0, "veto", False))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(self.row(out["decision_id"])["final_verdict"], "veto")

    def test_require_push_never_sent_is_nonzero(self):
        self.write(signal_text(tier="C"))
        rc, out, _ = self.call("--require-push", klines=unreacted(), channel=no_send)
        self.assertEqual(rc, 1)
        self.assertIn("--require-push", out["reason"])
        self.write(signal_text())
        rc, _, _ = self.call("--dry-run", "--require-push", klines=unreacted(), channel=no_send)
        self.assertEqual(rc, 1)
        self.write(signal_text())
        rc, out, _ = self.call("--require-push", klines=deferred(), channel=no_send)
        self.assertEqual((rc, out["verdict"]), (1, "defer"))

    def test_veto_and_defer_rerun_new_decision_id(self):
        for status, verdict in (("gray", "defer"), ("reacting", "veto")):
            self.write(signal_text(status=status))
            first = self.call(klines=None, channel=no_send)
            second = self.call(klines=None, channel=no_send)
            self.assertEqual((first[0], first[1]["verdict"]), (0, verdict))
            self.assertEqual((second[0], second[1]["verdict"]), (0, verdict))
            self.assertNotEqual(first[1]["decision_id"], second[1]["decision_id"])
            self.assertEqual(self.row(first[1]["decision_id"])["final_verdict"], verdict)

    def test_success_then_rerun_does_not_resend(self):
        path = self.write(signal_text())
        calls = []

        def channel(text):
            calls.append(text)
            return {"code": 0, "channel": "mock"}

        first = self.call(klines=unreacted(), channel=channel)
        self.assertEqual((first[0], first[1]["pushed"]), (0, True))
        self.assertEqual((first[1]["shadow_verdict"], first[1]["final_verdict"]), ("allow", "allow"))
        self.assertIn("pushed: true", path.read_text(encoding="utf-8"))
        second = self.call(klines=unreacted(), channel=channel)
        self.assertEqual((second[0], second[1]["pushed"]), (0, False))
        self.assertTrue(second[1]["skipped"])
        self.assertEqual(second[1]["reason"], "already_pushed")
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(first[1]["decision_id"], second[1]["decision_id"])
        self.assertEqual(first[1]["reason"], "sent:mock")

    def test_explicit_send_failure_is_retryable(self):
        path = self.write(signal_text())
        calls = []

        def channel(text):
            calls.append(text)
            return {"code": -1, "channel": "mock"} if len(calls) == 1 else {"code": 0, "channel": "mock"}

        first = self.call(klines=unreacted(), channel=channel)
        self.assertEqual((first[0], first[1]["pushed"]), (1, False))
        self.assertFalse(first[1]["manual_verify"])
        self.assertEqual(first[1]["reason"], "send_failed:mock:-1")
        second = self.call(klines=unreacted(), channel=channel)
        self.assertEqual((second[0], second[1]["pushed"]), (0, True))
        self.assertEqual(len(calls), 2)
        self.assertIn("pushed: true", path.read_text(encoding="utf-8"))

    def test_accepted_but_flag_write_failed_needs_manual_verify(self):
        path = self.write(signal_text())
        calls = []

        def channel(text):
            calls.append(text)
            return {"code": 0, "channel": "mock"}

        with patch.object(pusher, "update_frontmatter", side_effect=OSError("disk full")):
            rc, out, _ = self.call(klines=unreacted(), channel=channel)
        self.assertEqual((rc, out["pushed"], out["manual_verify"]), (1, True, True))
        self.assertIn("verify the receipt manually", out["reason"])
        self.assertEqual(len(calls), 1)
        self.assertNotIn("pushed: true", path.read_text(encoding="utf-8"))
        self.assertTrue(self.row(out["decision_id"])["pushed"])

    def test_unstructured_pusher_result_is_delivery_unknown(self):
        self.write(signal_text())
        with patch.object(pusher, "main", side_effect=RuntimeError("killed")):
            rc, out, _ = self.call(klines=unreacted(), channel=no_send)
        self.assertEqual((rc, out["verdict"], out["manual_verify"]), (2, "unknown", True))
        self.assertIn("pusher_result_unavailable", out["reason"])
        self.assertIsNone(out["decision_id"])

    def test_audit_failure_is_nonzero(self):
        self.write(signal_text())
        log_dir = self.runtime / "logs_as_dir"
        log_dir.mkdir()
        rc, out, _ = self.call("--dry-run", klines=unreacted(), channel=no_send, log=log_dir)
        self.assertEqual(rc, 1)
        self.assertIsNone(out["decision_id"])
        self.assertIn("audit row not found", out["reason"])

    def test_formal_takes_lock_but_dry_run_does_not(self):
        self.write(signal_text())
        with patch.object(pusher, "signal_lock", wraps=pg.signal_lock) as lock:
            rc, _, _ = self.call(klines=unreacted())
        self.assertEqual(rc, 0)
        self.assertEqual(lock.call_count, 1)
        with patch.object(pusher, "signal_lock", side_effect=AssertionError("dry-run must not lock")):
            rc, out, _ = self.call("--dry-run", klines=unreacted(), channel=no_send)
        self.assertEqual((rc, out["dry_run"]), (0, True))


class DryRunTests(ManualSignalFixture):
    def test_dry_run_zero_side_effects_and_config_untouched(self):
        path = self.write(signal_text())
        config = self.valid_config(dry_run=False)
        config_bytes = config.read_bytes()
        before = path.read_bytes()
        rc, out, _ = self.call("--dry-run", klines=deferred(), channel=no_send, config=config)
        self.assertEqual((rc, out["dry_run"], out["pushed"]), (0, True, False))
        self.assertEqual(out["verdict"], "defer")
        self.assertEqual((out["shadow_verdict"], out["final_verdict"]), ("defer", "allow"))
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(pg.pending_path(path).exists())
        self.assertEqual(config.read_bytes(), config_bytes)
        row = self.row(out["decision_id"])
        self.assertEqual((row["final_verdict"], row["shadow_verdict"]), ("allow", "defer"))
        self.assertEqual(row["signal_file"], "03_memory/signals/2026-12-02_manual_signal.md")
        self.assertTrue(Path(out["decision_log"]).is_absolute())

    def test_bad_config_dry_run_writes_audit_only(self):
        path = self.write(signal_text())
        broken = self.root / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        broken_bytes = broken.read_bytes()
        before = path.read_bytes()
        rc, out, _ = self.call("--dry-run", klines=None, channel=no_send, config=broken)
        self.assertEqual((rc, out["verdict"], out["dry_run"]), (1, "defer", True))
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(pg.pending_path(path).exists())
        self.assertFalse(list(self.runtime.rglob("step6_signal_push.json")))
        self.assertEqual(broken.read_bytes(), broken_bytes)
        row = self.row(out["decision_id"])
        self.assertEqual((row["config_version"], row["final_verdict"]), ("invalid", "allow"))
        self.assertTrue(row["fail_closed_triggered"])

    def test_bad_config_formal_still_fail_closed(self):
        path = self.write(signal_text())
        broken = self.root / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        rc, out, _ = self.call(klines=None, channel=no_send, config=broken)
        self.assertEqual((rc, out["verdict"], out["pushed"]), (1, "defer", False))
        self.assertEqual((out["shadow_verdict"], out["final_verdict"]), ("defer", "defer"))
        text = path.read_text(encoding="utf-8")
        self.assertIn("price_status: gray", text)
        self.assertIn("price_status_source: fail_closed", text)
        self.assertEqual(self.row(out["decision_id"])["config_version"], "invalid")

    def test_bad_config_dry_run_keeps_admission(self):
        path = self.write(signal_text(tier="C"))
        broken = self.root / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        before = path.read_bytes()
        rc, out, _ = self.call("--dry-run", klines=None, channel=no_send, config=broken)
        self.assertEqual((rc, out["verdict"]), (1, "veto"))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.row(out["decision_id"])["final_verdict"], "allow")
        rc, out, _ = self.call(klines=None, channel=no_send, config=broken)
        self.assertEqual((rc, out["verdict"]), (1, "veto"))
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
