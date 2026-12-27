import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"


class AnalyzeVerifyWrapperTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        scripts = self.root / "scripts"
        (scripts / "v3" / "ops").mkdir(parents=True)
        shutil.copy(SCRIPTS / "finagent-invest-analyze.sh", scripts)
        shutil.copy(SCRIPTS / "finagent-invest-analyze-fast.sh", scripts)
        shutil.copy(SCRIPTS / "finagent-runtime-paths.sh", scripts)
        (scripts / "fact_signal_invest_analyzer.py").touch()
        self.events = self.root / "events.log"
        self.python = self.root / "python-wrapper"
        self.python.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "if sys.argv[1].endswith('fact_signal_invest_analyzer.py'):\n"
            " open(os.environ['TEST_EVENTS'], 'a').write('analyze\\n')\n"
            " if os.environ.get('TEST_CAPTURE_ARGS'):\n"
            "  open(os.environ['TEST_CAPTURE_ARGS'], 'w').write(json.dumps({'argv': sys.argv[2:], 'lookback': os.environ.get('FINAGENT_INVEST_LOOKBACK')}))\n"
            " if os.environ.get('TEST_ANALYZE_FAIL'): raise SystemExit(int(os.environ['TEST_ANALYZE_FAIL']))\n"
            " if os.environ.get('TEST_ANALYZE_JSON') is not None:\n"
            "  print(os.environ['TEST_ANALYZE_JSON'])\n"
            " else:\n"
            "  print(json.dumps({'accepted_research':1,'completed_sources':1,'formal_promotions':0,'pending_retry':3 if os.environ.get('TEST_ANALYZE_EXIT') == '2' else 0}))\n"
            " if os.environ.get('TEST_ANALYZE_EXIT'): raise SystemExit(int(os.environ['TEST_ANALYZE_EXIT']))\n"
            "else: os.execv(sys.executable, [sys.executable, *sys.argv[1:]])\n"
        )
        self.python.chmod(0o755)
        (scripts / "v3" / "ops" / "verify_signals.py").write_text(
            "import json, os, sys\n"
            "assert open(os.environ['TEST_EVENTS']).read().splitlines()[-1] == 'analyze'\n"
            "open(os.environ['TEST_EVENTS'], 'a').write('verify\\n')\n"
            "if os.environ.get('TEST_VERIFY_FAIL'): raise SystemExit(9)\n"
            "print(json.dumps({'checked':4,'errors':[],'distribution':{"
            "'verified_primary':0,'verified_secondary':1,'corroborated':1,'unverified':2}}))\n"
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _run(self, **extra_env: str) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "HOME": str(self.root),
            "FINAGENT_DATA_DIR": str(self.root / "data"),
            "FINAGENT_DB_PATH": str(self.root / "data" / "test.db"),
            "FINAGENT_LOG_DIR": str(self.root / "data" / "logs"),
            "FINAGENT_PYTHON_BIN": str(self.python),
            "TEST_EVENTS": str(self.events),
            **extra_env,
        }
        return subprocess.run(
            ["/bin/bash", str(self.root / "scripts" / "finagent-invest-analyze.sh")],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def _stub_prefilter(self, exit_code: int = 0) -> None:
        (self.root / "scripts" / "v3" / "ops" / "prefilter_gate.py").write_text(
            "import json, os, sys\n"
            "open(os.environ['TEST_EVENTS'], 'a').write('prefilter\\n')\n"
            f"if {exit_code}: raise SystemExit({exit_code})\n"
            "print(json.dumps({'processed':1,'errors':0,'verdict_distribution':{'research':1},"
            "'backends':{'jev_ok':1,'flash_used':0}}))\n"
        )

    def test_prefilter_runs_before_analyze(self) -> None:
        self._stub_prefilter()
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(),
                         ["prefilter", "analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("PREFILTER_DONE", log)
        self.assertIn("research=1", log)

    def test_prefilter_failure_does_not_block_analyze(self) -> None:
        self._stub_prefilter(exit_code=7)
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["prefilter", "analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("PREFILTER_FAILED exit=7", log)

    def test_runs_analyzer_then_verification_and_logs_distribution(self) -> None:
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertLess(log.index("ANALYZE_DONE"), log.index("VERIFY_DONE"))
        self.assertIn("verified_secondary=1", log)
        self.assertIn("corroborated=1", log)
        self.assertIn("unverified=2", log)

    def test_analyzer_exit_zero_runs_verification(self) -> None:
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("ANALYZE_DONE elapsed=", log)
        self.assertNotIn("ANALYZE_DONE retry=", log)
        self.assertIn("VERIFY_DONE", log)

    def test_analyzer_exit_two_runs_verification_and_logs_retry_count(self) -> None:
        result = self._run(TEST_ANALYZE_EXIT="2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("ANALYZE_DONE retry=3", log)
        self.assertIn("VERIFY_DONE", log)

    def test_analyzer_exit_one_skips_verification_and_preserves_exit(self) -> None:
        result = self._run(TEST_ANALYZE_FAIL="1")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("ANALYZE_FAILED exit=1", log)
        self.assertIn("analyze 失败，跳过 verify", log)
        self.assertNotIn("VERIFY_DONE", log)

    def test_verification_failure_is_logged_without_failing_job(self) -> None:
        result = self._run(TEST_VERIFY_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("VERIFY_FAILED exit=9", log)
        self.assertNotIn("VERIFY_DONE", log)

    def test_analyzer_busy_minimal_json_skips_verify_without_keyerror(self) -> None:
        result = self._run(
            TEST_ANALYZE_EXIT="2",
            TEST_ANALYZE_JSON='{"status":"busy","reason":"another research analyzer is active"}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("KeyError", result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("ANALYZE_BUSY", log)
        self.assertNotIn("KeyError", log)
        self.assertNotIn("ANALYZE_FAILED", log)
        self.assertNotIn("VERIFY_DONE", log)

    def test_analyzer_busy_full_schema_skips_verify(self) -> None:
        busy_payload = (
            '{"status":"busy","reason":"another research analyzer is active",'
            '"accepted_research":0,"completed_sources":0,"formal_promotions":0,"pending_retry":0}'
        )
        result = self._run(TEST_ANALYZE_EXIT="2", TEST_ANALYZE_JSON=busy_payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("ANALYZE_BUSY", log)
        self.assertNotIn("VERIFY_DONE", log)

    def test_analyzer_missing_required_keys_fails_cleanly_without_traceback(self) -> None:
        result = self._run(TEST_ANALYZE_JSON="{}")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("missing_keys=accepted_research", log)
        self.assertIn("ANALYZE_FAILED invalid_json_or_missing_keys", log)
        self.assertNotIn("KeyError", log)
        self.assertNotIn("VERIFY_DONE", log)

    def test_analyzer_empty_collection_zero_counts_runs_verify(self) -> None:
        empty_payload = (
            '{"accepted_research":0,"completed_sources":0,"formal_promotions":0,"pending_retry":0}'
        )
        result = self._run(TEST_ANALYZE_JSON=empty_payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze", "verify"])
        log = (self.root / "data" / "logs" / "invest-analyzer.log").read_text()
        self.assertIn("ANALYZE_DONE elapsed=", log)
        self.assertIn("accepted=0 completed_sources=0 formal_promotions=0 pending_retry=0", log)
        self.assertIn("VERIFY_DONE", log)

    def test_fast_wrapper_runs_independent_of_working_directory(self) -> None:
        other_cwd = self.root / "unrelated_cwd"
        other_cwd.mkdir()
        capture = self.root / "captured.json"
        env = {
            **os.environ,
            "HOME": str(self.root),
            "FINAGENT_DATA_DIR": str(self.root / "data"),
            "FINAGENT_DB_PATH": str(self.root / "data" / "test.db"),
            "FINAGENT_LOG_DIR": str(self.root / "data" / "logs"),
            "FINAGENT_PYTHON_BIN": str(self.python),
            "TEST_EVENTS": str(self.events),
            "TEST_CAPTURE_ARGS": str(capture),
        }
        result = subprocess.run(
            ["/bin/bash", str(self.root / "scripts" / "finagent-invest-analyze-fast.sh")],
            cwd=str(other_cwd),
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.events.read_text().splitlines(), ["analyze", "verify"])
        import json
        captured = json.loads(capture.read_text())
        self.assertEqual(captured["lookback"], "2")
        self.assertIn("--limit", captured["argv"])
        self.assertIn("5", captured["argv"])


if __name__ == "__main__":
    unittest.main()
