"""KB isolation regression tests.

背景：2026-12-03 的一次 /tmp 隔离验证通过外部 log 步骤命令（log_writer.py）把
PROCESSED 条目写进了生产 ~/INVESTRAG/log.md。根因是基类 WorkflowStepBridge
对非 manual 来源在 context 无 kb_root 覆盖时静默回退到硬编码生产根。
修复后：非 manual 且无显式 kb_root 一律 fail-closed。

断言约定（owner 要求）：隔离验证前后，生产 INVESTRAG 的
`git rev-parse HEAD` + `git status --porcelain=v1 -uall` 输出必须逐字节不变。
若断言失败，先分辨是本验证写入还是生产 launchd（finagent-monitor.v3-ingest 等）
并发写入，再下结论。
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.harness.cli import main
from scripts.harness.models import KNOWLEDGE_BASE_ROOT, WORKFLOW_STEPS

PRODUCTION_KB = Path(KNOWLEDGE_BASE_ROOT)
LOG_WRITER = Path(__file__).resolve().parents[2] / "scripts" / "harness" / "adapters" / "log_writer.py"


def production_snapshot() -> bytes:
    """生产库 HEAD 与全部工作树状态的逐字节快照（含未跟踪文件）。"""
    if not (PRODUCTION_KB / ".git").is_dir():
        return b""  # 非生产检出环境（CI 等）：快照恒为空，等价于不比对
    head = subprocess.run(["git", "-C", str(PRODUCTION_KB), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout
    status = subprocess.run(
        ["git", "-C", str(PRODUCTION_KB), "status", "--porcelain=v1", "-uall"],
        capture_output=True, text=True, check=True,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout
    return head.encode() + status.encode()


@unittest.skipUnless((PRODUCTION_KB / ".git").exists(), "production INVESTRAG checkout required")
class KBIsolationGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kb = Path(self.temp.name) / "kb"
        self.kb.mkdir()
        (self.kb / "AGENTS.md").write_text("fixture\n", encoding="utf-8")
        (self.kb / "SCHEMA.md").write_text("fixture\n", encoding="utf-8")
        self.db_path = Path(self.temp.name) / "runtime" / "harness.db"
        self.before = production_snapshot()

    def tearDown(self) -> None:
        self.assertEqual(production_snapshot(), self.before,
                         "验证流程改动了生产 INVESTRAG：HEAD 或 git status 逐字节不一致")

    def _run_cli(self, args: list[str]) -> tuple[int, dict]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--db-path", str(self.db_path)] + args)
        return code, json.loads(output.getvalue().strip())

    def _source_note(self) -> Path:
        note = Path(self.temp.name) / "source.md"
        note.write_text("# 白酒跟踪\n贵州茅台 600519 #白酒\n", encoding="utf-8")
        return note

    def test_non_manual_run_without_kb_root_fails_closed(self):
        code, payload = self._run_cli([
            "run", "--source-type", "extracted",
            "--source-uri", str(self._source_note()),
        ])
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "failed", payload)
        code, status = self._run_cli(["status", "--run-id", payload["run_id"]])
        self.assertEqual(code, 0)
        ingest = next(s for s in status["steps"] if s["step_name"] == "ingest")
        self.assertEqual(ingest["status"], "failed")
        self.assertIn("kb_root", ingest["error_message"])
        # 生产库未被触碰由 tearDown 断言；临时 KB 也不应产生 log.md。
        self.assertFalse((self.kb / "log.md").exists())

    def test_isolated_run_with_kb_root_override_writes_only_temp_kb(self):
        env_key = "INVESTRAG_STEP_CMD_LOG"
        original = os.environ.get(env_key)
        os.environ[env_key] = f"python3 '{LOG_WRITER}'"
        try:
            code, payload = self._run_cli([
                "run", "--source-type", "extracted",
                "--source-uri", str(self._source_note()),
                "--kb-root", str(self.kb),
            ])
        finally:
            if original is None:
                os.environ.pop(env_key, None)
            else:
                os.environ[env_key] = original
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "succeeded", payload)
        log_text = (self.kb / "log.md").read_text(encoding="utf-8")
        self.assertIn("PROCESSED", log_text)
        self.assertIn(str(Path(self.temp.name)), log_text)  # 来源路径落在隔离临时目录内
        self.assertNotIn(str(PRODUCTION_KB), log_text)

    def test_manual_run_keeps_mock_root_without_override(self):
        code, payload = self._run_cli(["run", "--source-uri", "manual://iso-check"])
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "succeeded", payload)

    def test_step_commands_pin_branch_adapters_for_log_and_signal_push(self):
        """隔离验证的 log/signal_push 必须运行被测分支的适配器文件，且外发被阻断。

        环境变量只接受字面路径（env 加载器不做 ${...} 展开）；探针阻断真实外发，
        只记录被加载模块的 __file__ 作为「实际运行的是分支适配器」的证据。
        """
        branch_pusher = LOG_WRITER.parent / "feishu_signal_pusher.py"
        probe = Path(self.temp.name) / "pusher_probe.py"
        probe.write_text(
            "import json, os, sys\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(LOG_WRITER.parent)!r})\n"
            "import feishu_signal_pusher as pusher\n"
            "calls = []\n"
            "def blocked_send(_text):\n"
            "    calls.append('blocked')\n"
            "    return {'code': -1, 'channel': 'validation-mock'}\n"
            "pusher.push_via_available_channel = blocked_send\n"
            "rc = pusher.main()\n"
            "Path(os.environ['INVESTRAG_RUN_DIR'], 'push_probe.json').write_text(\n"
            "    json.dumps({'rc': rc, 'calls': len(calls), 'module_file': pusher.__file__}))\n"
            "sys.exit(rc)\n",
            encoding="utf-8")
        env_log, env_push = "INVESTRAG_STEP_CMD_LOG", "INVESTRAG_STEP_CMD_SIGNAL_PUSH"
        original = {key: os.environ.get(key) for key in (env_log, env_push)}
        os.environ[env_log] = f"python3 '{LOG_WRITER}'"
        os.environ[env_push] = f"python3 '{probe}'"
        try:
            code, payload = self._run_cli([
                "run", "--source-type", "extracted",
                "--source-uri", str(self._source_note()),
                "--kb-root", str(self.kb),
            ])
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "succeeded", payload)
        run_dir = next((Path(self.temp.name) / "runtime" / "exports").glob("run_*"))
        log_step = json.loads((run_dir / "step8_log.json").read_text(encoding="utf-8"))
        self.assertEqual(log_step["command"], f"python3 '{LOG_WRITER}'")
        push_step = json.loads((run_dir / "step6_signal_push.json").read_text(encoding="utf-8"))
        self.assertEqual(push_step["command"], f"python3 '{probe}'")
        self.assertIn(str(LOG_WRITER.parent), probe.read_text(encoding="utf-8"), "探针必须钉住分支适配器目录")
        probe_result = json.loads((run_dir / "push_probe.json").read_text(encoding="utf-8"))
        self.assertEqual(probe_result["module_file"], str(branch_pusher), probe_result)
        self.assertEqual(probe_result["calls"], 0, "探针应当阻断全部外发")

    def test_run_persists_canonical_kb_root_and_retry_reuses_it(self):
        """新 run 持久化 realpath 形式的 kb_root；重试不传覆盖也用记录值。"""
        # 通过指向隔离 KB 的符号链接传参，验证持久化的是 realpath 规范形式
        link = Path(self.temp.name) / "kb-link"
        link.symlink_to(self.kb, target_is_directory=True)
        env_key = "INVESTRAG_STEP_CMD_LOG"
        original = os.environ.get(env_key)
        os.environ[env_key] = f"python3 '{LOG_WRITER}'"
        try:
            code, payload = self._run_cli([
                "run", "--source-type", "extracted",
                "--source-uri", str(self._source_note()),
                "--kb-root", str(link),
            ])
        finally:
            if original is None:
                os.environ.pop(env_key, None)
            else:
                os.environ[env_key] = original
        self.assertEqual(code, 0)
        self.assertEqual(payload["status"], "succeeded", payload)
        code, status = self._run_cli(["status", "--run-id", payload["run_id"]])
        self.assertEqual(status["run"]["kb_root"], str(Path(self.kb).resolve()))
        # 再次跑 retry：不传 --kb-root，必须用记录值而不是回退生产根
        code, retry = self._run_cli(["retry", "--run-id", payload["run_id"]])
        self.assertEqual(code, 0)
        self.assertIn(retry["status"], ("succeeded", "no retry needed"), retry)
        log_text = (self.kb / "log.md").read_text(encoding="utf-8") if (self.kb / "log.md").exists() else ""
        self.assertNotIn(str(PRODUCTION_KB), log_text)

    def test_retry_rejects_override_pointing_to_different_root(self):
        code, payload = self._run_cli([
            "run", "--source-type", "extracted",
            "--source-uri", str(self._source_note()),
            "--kb-root", str(self.kb),
            "--fail-step", "verify", "--fail-error", "seed failure",
        ])
        self.assertEqual(payload["status"], "failed", payload)
        code, retry = self._run_cli(["retry", "--run-id", payload["run_id"],
                                     "--kb-root", str(Path(self.temp.name) / "other-kb")])
        self.assertEqual(code, 1)
        self.assertEqual(retry["error"], "retry_refused")
        self.assertIn("does not match", retry["message"])
        # 跨库重放被拒后，原 run 不应被改动（仍可在正确根上重试）
        code, again = self._run_cli(["retry", "--run-id", payload["run_id"]])
        self.assertEqual(code, 0)
        self.assertIn(again["status"], ("succeeded", "no retry needed"), again)


@unittest.skipUnless((PRODUCTION_KB / '.git').is_dir(), 'production INVESTRAG checkout required')
class LegacyLedgerMigration(unittest.TestCase):
    """旧库（无 kb_root 列）迁移后可读；旧 non-manual run 重试必须显式声明。"""

    OLD_SCHEMA = """
    CREATE TABLE runs (
        run_id TEXT PRIMARY KEY,
        source_type TEXT NOT NULL,
        source_uri TEXT NOT NULL,
        rating TEXT,
        status TEXT NOT NULL,
        current_step TEXT,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        duration_ms INTEGER,
        retry_count INTEGER NOT NULL DEFAULT 0,
        error_category TEXT,
        error_message TEXT,
        resolution_mode TEXT,
        needs_review_reason TEXT
    );
    """

    def setUp(self) -> None:
        import sqlite3
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.kb = Path(self.temp.name) / "kb"
        self.kb.mkdir()
        (self.kb / "AGENTS.md").write_text("fixture\n", encoding="utf-8")
        (self.kb / "SCHEMA.md").write_text("fixture\n", encoding="utf-8")
        self.db_path = Path(self.temp.name) / "legacy.db"
        conn = sqlite3.connect(self.db_path)
        conn.executescript(self.OLD_SCHEMA)
        conn.execute(
            "INSERT INTO runs (run_id, source_type, source_uri, rating, status, started_at) "
            "VALUES ('run_legacy', 'extracted', 'legacy://x', 'B', 'failed', '2026-01-01T00:00:00+00:00')")
        conn.commit()
        conn.close()
        self.before = production_snapshot()

    def tearDown(self) -> None:
        self.assertEqual(production_snapshot(), self.before)

    def _run_cli(self, args: list[str]) -> tuple[int, dict]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--db-path", str(self.db_path)] + args)
        return code, json.loads(output.getvalue().strip())

    def test_ensure_schema_migrates_legacy_column(self):
        import sqlite3

        from scripts.harness.ledger import HarnessLedger
        HarnessLedger(str(self.db_path))  # 构造时 ensure_schema 自动补列
        columns = {row[1] for row in sqlite3.connect(self.db_path).execute("PRAGMA table_info(runs)")}
        self.assertIn("kb_root", columns)
        legacy_run = HarnessLedger(str(self.db_path)).get_run("run_legacy")
        if legacy_run is None:
            self.fail("legacy run should exist after migration")
        self.assertIsNone(legacy_run["kb_root"])

    def test_legacy_retry_without_kb_root_is_refused(self):
        from scripts.harness.ledger import HarnessLedger
        HarnessLedger(str(self.db_path))  # 触发迁移
        code, payload = self._run_cli(["retry", "--run-id", "run_legacy"])
        self.assertEqual(code, 1)
        self.assertEqual(payload["error"], "retry_refused")
        self.assertIn("--kb-root", payload["message"])
        self.assertIn("production knowledge base", payload["message"])

    def test_legacy_retry_with_explicit_kb_root_succeeds(self):
        from scripts.harness.ledger import HarnessLedger
        ledger = HarnessLedger(str(self.db_path))
        for step in WORKFLOW_STEPS:
            ledger.create_step("run_legacy", step, attempt=1, status="pending")
        ledger.update_step("run_legacy", "verify", attempt=1, status="failed", error_message="legacy failure")
        code, payload = self._run_cli(["retry", "--run-id", "run_legacy", "--kb-root", str(self.kb)])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "succeeded", payload)
        # 显式声明的根被记入 run，后续重试不再需要覆盖
        code, status = self._run_cli(["status", "--run-id", "run_legacy"])
        self.assertEqual(status["run"]["kb_root"], str(Path(self.kb).resolve()))


class RetryKbRootResolution(unittest.TestCase):
    """重试语义单测：记录值优先、覆盖必须一致、旧库必须显式声明。"""

    def test_canonicalizes_override(self):
        from scripts.harness.orchestrator import _canonical_kb_root
        raw = Path(tempfile.gettempdir()) / "kb-root-canonical-check"
        self.assertEqual(_canonical_kb_root(str(raw)), str(raw.resolve()))
        self.assertIsNone(_canonical_kb_root(None))
        self.assertIsNone(_canonical_kb_root(""))

    def test_manual_runs_ignore_missing_record(self):
        from scripts.harness.orchestrator import _resolve_retry_kb_root
        self.assertIsNone(_resolve_retry_kb_root({"source_type": "manual"}, None))

    def test_recorded_root_wins_without_override(self):
        from scripts.harness.orchestrator import _resolve_retry_kb_root
        recorded = "/isolated/kb"
        self.assertEqual(_resolve_retry_kb_root({"source_type": "extracted", "kb_root": recorded}, None), recorded)

    def test_mismatched_override_is_rejected(self):
        from scripts.harness.orchestrator import _resolve_retry_kb_root
        with self.assertRaises(ValueError) as ctx:
            _resolve_retry_kb_root({"source_type": "extracted", "kb_root": "/kb/a"}, "/kb/b")
        self.assertIn("does not match", str(ctx.exception))

    def test_legacy_run_without_record_requires_explicit_root(self):
        from scripts.harness.orchestrator import _resolve_retry_kb_root
        with self.assertRaises(ValueError) as ctx:
            _resolve_retry_kb_root({"source_type": "extracted", "kb_root": None}, None)
        self.assertIn("--kb-root", str(ctx.exception))
        legacy = str(Path(tempfile.gettempdir()) / "legacy-kb")
        self.assertEqual(_resolve_retry_kb_root({"source_type": "extracted", "kb_root": None}, legacy),
                         str(Path(legacy).resolve()))


if __name__ == "__main__":
    unittest.main()
