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
from scripts.harness.models import KNOWLEDGE_BASE_ROOT

PRODUCTION_KB = Path(KNOWLEDGE_BASE_ROOT)
LOG_WRITER = Path(__file__).resolve().parents[2] / "scripts" / "harness" / "adapters" / "log_writer.py"


def production_snapshot() -> bytes:
    """生产库 HEAD 与全部工作树状态的逐字节快照（含未跟踪文件）。"""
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


if __name__ == "__main__":
    unittest.main()
