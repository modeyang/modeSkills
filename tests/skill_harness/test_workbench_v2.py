from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.skill_harness.core import (
    approve_governance_change_plan,
    build_context,
    create_governance_change_plan,
    execute_governance_change_plan,
    generate_test_plan,
    list_skill_views,
    record_skill_event,
    skill_capability_profile,
    usage_summary,
    event_history,
)


class WorkbenchV2CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        skill_dir = self.root / "skills-unified" / "01-test" / "alpha"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("---\nname: Alpha\ndescription: Alpha introduction\n---\n", encoding="utf-8")
        control = self.root / "control-plane"
        control.mkdir()
        registry = {
            "defaults": {"tags": [], "owner": "test", "description": "", "platforms": [], "environment_variables": [], "external_commands": [], "skill_dependencies": [], "license": "MIT"},
            "entries": [{"id": "mode/alpha", "kind": "skill", "source": {"type": "local", "path": "skills-unified/01-test/alpha/SKILL.md"}, "version": "0", "trust": "first_party", "status": "active", "load_policy": "on_demand", "metadata_hash": "sha256:" + "0" * 64, "metadata": {"category": "01-test", "display_name": "Alpha", "skill_name": "alpha"}}],
        }
        (control / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
        (control / "policies.json").write_text(json.dumps({"external_registry": {"path": "control-plane/external-registry.json"}}), encoding="utf-8")
        (control / "external-registry.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
        (control / "taxonomy.json").write_text(json.dumps({"groups": [{"id": "test-group", "display_name": "Test", "match": {"categories": ["01-test"], "tags": []}, "include": [], "exclude": []}]}), encoding="utf-8")
        self.context = build_context(self.root, state_dir=self.root / ".state")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_static_workbench_javascript_is_valid(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        source = Path(__file__).parents[2] / "tools" / "skill_harness" / "static" / "workbench.js"
        result = subprocess.run([node, "--check", str(source)], capture_output=True, text=True, check=False)
        self.assertEqual(0, result.returncode, result.stderr)

    def test_skill_view_uses_canonical_id_and_derived_description(self) -> None:
        view = list_skill_views(self.context)["skills"][0]
        self.assertEqual("mode/alpha", view["skill_id"])
        self.assertEqual("Alpha introduction", view["description"])
        self.assertEqual("test-group", view["peer_group"])

    def test_create_plan_is_approved_before_atomic_execution(self) -> None:
        plan = create_governance_change_plan(self.context, action="create", payload={"slug": "beta", "category": "01-test", "display_name": "Beta", "description": "Beta introduction"})
        self.assertFalse((self.root / "skills-unified" / "01-test" / "beta").exists())
        approval = approve_governance_change_plan(self.context, plan["plan_id"])
        execute_governance_change_plan(self.context, plan["plan_id"], approval_token=approval["approval_token"])
        self.assertTrue((self.root / "skills-unified" / "01-test" / "beta" / "SKILL.md").exists())

    def test_telemetry_is_idempotent_and_success_requires_start(self) -> None:
        with self.assertRaises(Exception):
            record_skill_event(self.context, {"event_id": "bad", "skill_id": "mode/alpha", "event_type": "succeeded", "correlation_id": "run-1"})
        record_skill_event(self.context, {"event_id": "start", "skill_id": "mode/alpha", "event_type": "started", "correlation_id": "run-1", "session_id": "s1"})
        record_skill_event(self.context, {"event_id": "done", "skill_id": "mode/alpha", "event_type": "succeeded", "correlation_id": "run-1", "session_id": "s1"})
        duplicate = record_skill_event(self.context, {"event_id": "done", "skill_id": "mode/alpha", "event_type": "succeeded", "correlation_id": "run-1", "session_id": "s1"})
        self.assertEqual("duplicate", duplicate["event"]["status"])
        self.assertEqual(1.0, usage_summary(self.context, "mode/alpha")["success_rate"])
        self.assertIn("skill_events", [item["kind"] for item in event_history(self.context)["events"]])
        filtered = event_history(self.context, skill_id="mode/alpha", event_type="succeeded", limit=1)
        self.assertEqual(1, filtered["total"])
        self.assertEqual("done", filtered["events"][0]["payload"]["event_id"])

    def test_soft_delete_is_reversible_and_plans_reject_stale_state(self) -> None:
        delete_plan = create_governance_change_plan(self.context, action="soft-delete", payload={"skill_id": "mode/alpha", "reason": "obsolete"})
        approval = approve_governance_change_plan(self.context, delete_plan["plan_id"])
        execute_governance_change_plan(self.context, delete_plan["plan_id"], approval_token=approval["approval_token"])
        self.assertEqual(0, list_skill_views(self.context)["count"])
        self.assertEqual("disabled", list_skill_views(self.context, include_deleted=True)["skills"][0]["status"])
        restore_plan = create_governance_change_plan(self.context, action="restore", payload={"skill_id": "mode/alpha"})
        approval = approve_governance_change_plan(self.context, restore_plan["plan_id"])
        execute_governance_change_plan(self.context, restore_plan["plan_id"], approval_token=approval["approval_token"])
        self.assertEqual("active", list_skill_views(self.context)["skills"][0]["status"])
        stale_plan = create_governance_change_plan(self.context, action="update", payload={"skill_id": "mode/alpha", "patch": {"description": "changed"}})
        approval = approve_governance_change_plan(self.context, stale_plan["plan_id"])
        registry_path = self.root / "control-plane" / "registry.json"
        registry_path.write_text(registry_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaises(Exception):
            execute_governance_change_plan(self.context, stale_plan["plan_id"], approval_token=approval["approval_token"])

    def test_test_plan_and_capability_profile_keep_missing_data_explicit(self) -> None:
        plan = generate_test_plan(self.context, skill_id="mode/alpha")
        self.assertEqual(3, len(plan["cases"]))
        self.assertTrue({"objective", "preconditions", "input", "expected_result", "assertion", "failure_modes", "requires_network", "requires_credentials", "requires_paid_service", "side_effect", "risk", "evidence_source"}.issubset(plan["cases"][0]))
        profile = skill_capability_profile(self.context, "mode/alpha")
        self.assertIsNone(profile["dimensions"]["task_effectiveness"]["score"])
        self.assertIsNone(profile["dimensions"]["efficiency_cost"]["score"])

    def test_skill_list_paginates_without_changing_canonical_identity(self) -> None:
        page = list_skill_views(self.context, limit=1, offset=0)
        self.assertEqual(1, page["total"])
        self.assertEqual(1, page["count"])
        self.assertEqual("mode/alpha", page["skills"][0]["skill_id"])
