from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from http.server import ThreadingHTTPServer

from tools.skill_harness.core import (
    HarnessError,
    build_context,
    event_history,
    external_scan,
    governance_apply,
    governance_plan,
)
from tools.skill_harness.workbench import _build_handler


class GovernanceWorkbenchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        (self.root / "skills-unified" / "01-test" / "alpha").mkdir(parents=True)
        (self.root / "skills-unified" / "01-test" / "alpha" / "SKILL.md").write_text("---\nname: alpha\ndescription: Alpha\n---\n", encoding="utf-8")
        control = self.root / "control-plane"
        (control / "schemas").mkdir(parents=True)
        (control / "registry.json").write_text(json.dumps({"entries": [{"id": "mode/alpha", "status": "active"}]}), encoding="utf-8")
        (control / "policies.json").write_text(json.dumps({"external_registry": {"path": "control-plane/external-registry.json"}}), encoding="utf-8")
        (control / "external-registry.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
        self.context = build_context(self.root, state_dir=self.root / ".state")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_external_scan_reads_without_copying_source(self) -> None:
        source = self.root / "outside" / "candidate"
        source.mkdir(parents=True)
        skill_md = source / "SKILL.md"
        skill_md.write_text("---\nname: candidate\ndescription: Candidate\n---\n", encoding="utf-8")
        result = external_scan(self.context, [source])
        self.assertEqual(1, result["count"])
        self.assertEqual("quarantined", result["candidates"][0]["status"])
        self.assertEqual("reference_only", result["copy_mode"])
        self.assertEqual("---\nname: candidate\ndescription: Candidate\n---\n", skill_md.read_text(encoding="utf-8"))
        self.assertFalse((self.context.state_dir / "candidate").exists())

    def test_governance_dry_run_never_changes_registry_and_records_event(self) -> None:
        before = (self.root / "control-plane" / "registry.json").read_text(encoding="utf-8")
        plan = governance_plan(self.context, action="status", skill_id="mode/alpha", status="disabled")
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        result = governance_apply(self.context, plan_path=plan_path, execute=False)
        self.assertTrue(result["dry_run"])
        self.assertEqual(before, (self.root / "control-plane" / "registry.json").read_text(encoding="utf-8"))
        self.assertEqual("governance_runs", event_history(self.context)["events"][0]["kind"])

    def test_governance_rejects_stale_control_plane_plan(self) -> None:
        plan = governance_plan(self.context, action="status", skill_id="mode/alpha", status="disabled")
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        (self.root / "control-plane" / "registry.json").write_text(json.dumps({"entries": [{"id": "mode/alpha", "status": "deprecated"}]}), encoding="utf-8")
        with self.assertRaises(HarnessError) as caught:
            governance_apply(self.context, plan_path=plan_path)
        self.assertEqual("governance_state_changed", caught.exception.code)

    def test_governance_execute_updates_only_reviewed_control_plane_action(self) -> None:
        plan = governance_plan(self.context, action="status", skill_id="mode/alpha", status="disabled")
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        result = governance_apply(self.context, plan_path=plan_path, execute=True)
        registry = json.loads((self.root / "control-plane" / "registry.json").read_text(encoding="utf-8"))
        self.assertFalse(result["dry_run"])
        self.assertEqual("disabled", registry["entries"][0]["status"])

    def test_workbench_serves_summary_and_never_exposes_apply_endpoint(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _build_handler(self.context))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            with urlopen(f"{base}/api/summary", timeout=3) as response:
                payload = json.loads(response.read())
            self.assertTrue(payload["ok"])
            self.assertEqual(1, payload["inventory"]["count"])
            with self.assertRaises(HTTPError) as missing:
                urlopen(f"{base}/api/governance-apply", timeout=3)
            self.assertEqual(404, missing.exception.code)
            missing.exception.close()
        finally:
            server.shutdown()
            server.server_close()
