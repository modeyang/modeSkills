"""Tests for post-log sync in finagent-workflow-runner."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

SCRIPT = Path(__file__).resolve().parents[1] / "finagent-workflow-runner.py"
SPEC = importlib.util.spec_from_file_location("finagent_workflow_runner", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load {SCRIPT}")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class PostLogSyncTests(unittest.TestCase):
    def test_manifest_uses_only_actual_workflow_products(self):
        with tempfile.TemporaryDirectory() as td:
            kb = Path(td) / "kb"
            runtime = Path(td) / "runtime"
            kb.mkdir()
            runtime.mkdir()
            raw = kb / "01_sources/raw/finagent/raw.md"
            extracted = kb / "01_sources/extracted/finagent/extracted.md"
            source_index = kb / "01_sources/source_index/finagent/index.md"
            log = kb / "log.md"
            research = kb / "01_sources/research/themes/research.md"
            for path in (raw, extracted, source_index, log, research):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("artifact\n", encoding="utf-8")
            outputs = {}
            for name, artifacts in {
                "ingest": [raw], "extract": [extracted, research, source_index],
                "log": [log, source_index],
            }.items():
                output = runtime / f"{name}.json"
                output.write_text(json.dumps({"artifacts": [str(p) for p in artifacts]}), encoding="utf-8")
                outputs[name] = output
            steps = [{"step_name": name, "status": "success", "output_ref": str(outputs[name])}
                     for name in ("ingest", "extract", "log")]
            fake = Mock(return_value=subprocess.CompletedProcess([], 0, "NOOP", ""))
            runner.sync_completed_run(steps, kb, subprocess_run=fake)
            args = fake.call_args.args[0]
            self.assertEqual(args[0], str(kb / "scripts/sync_github.sh"))
            self.assertEqual(args[1], "finagent: 入库完成")
            self.assertEqual(set(args[2:]), {str(p.resolve()) for p in (raw, extracted, source_index, log, research)})
            self.assertNotIn(str(runtime), " ".join(args))
            self.assertEqual(fake.call_args.kwargs["cwd"], str(kb))

    def test_failed_sync_logs_retry_without_raising(self):
        with tempfile.TemporaryDirectory() as td:
            kb = Path(td) / "kb"
            kb.mkdir()
            runtime = Path(td) / "runtime"
            runtime.mkdir()
            products = [kb / "log.md", kb / "01_sources/raw/finagent/raw.md",
                        kb / "01_sources/extracted/finagent/extracted.md",
                        kb / "01_sources/source_index/finagent/index.md"]
            for path in products:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("artifact\n", encoding="utf-8")
            outputs = {}
            for name, artifacts in {"ingest": [products[1]], "extract": [products[2], products[3]],
                                    "log": [products[0], products[3]]}.items():
                output = runtime / f"{name}.json"
                output.write_text(json.dumps({"artifacts": [str(p) for p in artifacts]}), encoding="utf-8")
                outputs[name] = output
            steps = [{"step_name": name, "status": "success", "output_ref": str(outputs[name])}
                     for name in outputs]
            fake = Mock(side_effect=OSError("offline"))
            logger = Mock()
            runner.sync_completed_run(steps, kb, subprocess_run=fake, logger=logger)
            logger.exception.assert_called_once()
            retry = kb / "outputs/finagent_sync_retry.jsonl"
            self.assertTrue(retry.is_file())
            record = json.loads(retry.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["status"], "retry_required")
            self.assertIn("offline", record["error"])

    def test_failed_log_step_does_not_sync(self):
        with tempfile.TemporaryDirectory() as td:
            fake = Mock()
            runner.sync_completed_run([{"step_name": "log", "status": "failed"}], Path(td),
                                      subprocess_run=fake)
            fake.assert_not_called()


class RunnerKbRootAndSyncIntegration(unittest.TestCase):
    """真实 runner run/retry：kb_root 持久化、同步清单、生产根不写。

    用临时 KB（git 仓 + 本地裸远端 + SYNC_GITHUB_TEST_REMOTE_ROOT 接缝）跑真实的
    finagent-workflow-runner.py，--library 指向仓内 investrag-workflow 技能，
    走完整 ingest→…→log→sync_github.sh 链路。
    """

    RUNNER = Path(__file__).resolve().parents[1] / "finagent-workflow-runner.py"
    LIBRARY = Path(__file__).resolve().parents[3] / "investrag-workflow"
    INVESTRAG_SCRIPTS = Path.home() / "INVESTRAG" / "scripts"

    def setUp(self) -> None:
        if not (self.LIBRARY / "scripts/harness/orchestrator.py").is_file():
            self.skipTest("in-repo investrag-workflow skill required")
        if not (self.INVESTRAG_SCRIPTS / "sync_github.sh").is_file():
            self.skipTest("~/INVESTRAG sync scripts required")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.bare = self.base / "origin.git"
        self.kb = self.base / "kb"
        self.runtime = self.base / "runtime"
        self.runtime.mkdir()
        subprocess.run(["git", "init", "-q", "--bare", "--initial-branch=main", str(self.bare)], check=True)
        self.kb.mkdir()
        self.env = {**os.environ,
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
                    "SYNC_GITHUB_TEST_REMOTE_ROOT": str(self.base)}
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(self.bare))
        (self.kb / "AGENTS.md").write_text("fixture\n", encoding="utf-8")
        (self.kb / "SCHEMA.md").write_text("fixture\n", encoding="utf-8")
        scripts = self.kb / "scripts"
        scripts.mkdir()
        for name in ("sync_github.sh", "sync_github.py"):
            target = scripts / name
            target.write_bytes((self.INVESTRAG_SCRIPTS / name).read_bytes())
            target.chmod(0o755)
        self.git("add", "--", "AGENTS.md", "SCHEMA.md", "scripts/sync_github.sh", "scripts/sync_github.py")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "seed")
        self.git("push", "-q", "-u", "origin", "main")
        self.db_path = self.runtime / "harness.db"
        self.production_before = self._production_snapshot()
        self._write_source()

    def tearDown(self) -> None:
        self.assertEqual(self._production_snapshot(), self.production_before,
                         "集成验证改动了生产 INVESTRAG")

    def _production_snapshot(self) -> bytes:
        home_kb = Path.home() / "INVESTRAG"
        if not (home_kb / ".git").exists():
            return b""
        head = subprocess.run(["git", "-C", str(home_kb), "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout
        status = subprocess.run(["git", "-C", str(home_kb), "status", "--porcelain=v1", "-uall"],
                                capture_output=True, text=True, check=True,
                                env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"}).stdout
        return head.encode() + status.encode()

    def git(self, *args: str) -> str:
        res = subprocess.run(["git", *args], cwd=self.kb, capture_output=True, text=True, env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def _write_source(self) -> None:
        body = "甲公司产业研究：订单支持产能扩张。公司营收同比增长百分之二十。新增订单覆盖新增产能，因此单位成本可能下降。需求继续增长是关键假设，若客户砍单则论点失效。"
        assessment = {
            "policy_version": 4, "purpose": "research", "gate": "accepted",
            "body_sha256": hashlib.sha256(body.encode()).hexdigest(),
            "summary": "作者认为甲公司扩产可能降低成本，前提是需求持续增长。",
            "entities": ["甲公司"],
            "claims": [{"claim": "订单支持扩产", "quote": "新增订单覆盖新增产能，因此单位成本可能下降"}],
            "criteria": {
                "question": "甲公司产业研究：订单支持产能扩张",
                "evidence": "公司营收同比增长百分之二十",
                "reasoning": "新增订单覆盖新增产能，因此单位成本可能下降",
                "conditions": "需求继续增长是关键假设，若客户砍单则论点失效。",
            },
            "report_date": None,
        }
        source = self.base / "source.json"
        source.write_text(json.dumps({
            "signal": {"raw_event_id": 1, "signal_id": 1, "full_text": body, "canonical_text": body,
                       "source_url": "https://x.com/author/status/123", "complete_source": True,
                       "post_created_at": "2026-12-04T08:00:00+00:00", "author_username": "author"},
            "analysis": {"assessment": assessment}}, ensure_ascii=False), encoding="utf-8")
        self.source = source

    def runner(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.RUNNER), "--library", str(self.LIBRARY),
             "--db-path", str(self.db_path), "--kb-root", str(self.kb), *args],
            capture_output=True, text=True, timeout=60, env=self.env)

    def recorded_kb_root(self, run_id: str) -> str | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT kb_root FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return row[0] if row else None

    def test_run_persists_kb_root_and_syncs_exact_manifest_then_retry_noops(self):
        res = self.runner("run", "--source-uri", str(self.source))
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["status"], "succeeded", payload)
        self.assertEqual(self.recorded_kb_root(payload["run_id"]), str(self.kb.resolve()))

        local_head = self.git("rev-parse", "HEAD")
        remote_tip = self.git("ls-remote", "origin", "refs/heads/main").split()[0]
        self.assertEqual(remote_tip, local_head, "log 后的 sync 没有推送成功")
        # 实际同步清单：本次产出的 01_sources 全部文件 + log.md；seed 的 AGENTS/SCHEMA/scripts 不在内
        committed = set(self.git("show", "--pretty=format:", "--name-only", local_head).splitlines())
        expected = set(self.git("ls-files", "01_sources").splitlines()) | {"log.md"}
        self.assertEqual(committed, expected, committed)

        tip_before_retry = remote_tip
        retry = self.runner("retry", "--run-id", payload["run_id"])
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(json.loads(retry.stdout)["status"], "succeeded", retry.stdout)
        self.assertEqual(self.git("ls-remote", "origin", "refs/heads/main").split()[0],
                         tip_before_retry, "重试产生了新的空提交或重复推送")
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "2", "重试产生了空提交")
