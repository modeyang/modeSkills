from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.skill_harness.core import (
    build_context,
    build_deploy_plan,
    lock_check,
    lock_update,
    validate_registry,
)


REPO_ROOT = Path(__file__).parents[2]
SKILL_ID = "mode/to-ontology"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class ToOntologyRegistrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.context = build_context(REPO_ROOT, state_dir=Path(self.tempdir.name) / "state")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_registry_entry_declares_investment_metadata(self) -> None:
        registry = _read_json(REPO_ROOT / "control-plane" / "registry.json")
        entry = next(item for item in registry["entries"] if item["id"] == SKILL_ID)
        self.assertEqual("skill", entry["kind"])
        self.assertEqual("01-investment", entry["metadata"]["category"])
        self.assertEqual("to-ontology", entry["metadata"]["display_name"])
        self.assertEqual("to-ontology", entry["metadata"]["skill_name"])
        self.assertEqual("on_demand", entry["load_policy"])
        self.assertEqual("MIT", entry["license"])
        self.assertEqual("active", entry["status"])
        self.assertTrue(entry["description"].strip())
        commands = {item.split()[3] for item in entry["external_commands"]}
        self.assertLessEqual({"init", "validate", "build", "coverage"}, commands)
        self.assertTrue((REPO_ROOT / entry["source"]["path"] / "SKILL.md").exists())

    def test_registry_validation_and_lock_check_pass(self) -> None:
        validation = validate_registry(self.context)
        self.assertTrue(validation["ok"], validation["errors"])
        check = lock_check(self.context)
        self.assertTrue(check["ok"], check["diffs"])

    def test_lockfile_lists_skill_in_project_profile(self) -> None:
        lock = _read_json(REPO_ROOT / "control-plane" / "skills.lock.json")
        skill_ids = [item["id"] for item in lock["profiles"]["project/modeskills"]["skills"]]
        self.assertIn(SKILL_ID, skill_ids)

    def test_project_deploy_plan_includes_skill_without_writing(self) -> None:
        plan = build_deploy_plan(self.context, target_name="codex-project")
        self.assertTrue(plan["ok"], plan)
        self.assertIn(SKILL_ID, {action["skill_id"] for action in plan["actions"]})
        self.assertEqual(0, plan["conflict_count"])
        target = Path(plan["target"]["path"])
        self.assertTrue(target == REPO_ROOT or REPO_ROOT in target.parents)
        self.assertFalse((target / "to-ontology").exists())


class ToOntologyRemovalDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        skill_dir = self.root / "skills-unified" / "01-investment" / "to-ontology"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: to-ontology\ndescription: 产业链本体图谱\n---\n",
            encoding="utf-8",
        )
        control = self.root / "control-plane"
        (control / "profiles" / "projects").mkdir(parents=True)
        (control / "registry.json").write_text(json.dumps(self._registry()), encoding="utf-8")
        (control / "policies.json").write_text(
            json.dumps(
                {
                    "allowed_source_roots": ["skills-unified"],
                    "allowed_source_types": ["local"],
                    "allowed_statuses": ["active"],
                    "allowed_trust_levels": ["first_party"],
                }
            ),
            encoding="utf-8",
        )
        (control / "profiles" / "projects" / "modeskills.json").write_text(
            json.dumps(
                {
                    "profile_id": "project/modeskills",
                    "include_skills": [SKILL_ID],
                    "max_skills": 10,
                    "max_tokens": 4000,
                }
            ),
            encoding="utf-8",
        )
        (control / "deployments.json").write_text(
            json.dumps({"targets": {"codex-project": {"path": "target-skills", "profile": "project/modeskills"}}}),
            encoding="utf-8",
        )
        self.context = build_context(self.root, state_dir=self.root / ".state")
        lock_update(self.context, write=True)

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def _registry(self, include_skill: bool = True) -> dict:
        entry = {
            "id": SKILL_ID,
            "kind": "skill",
            "load_policy": "on_demand",
            "metadata": {
                "category": "01-investment",
                "display_name": "to-ontology",
                "skill_name": "to-ontology",
            },
            "metadata_hash": "sha256:" + "0" * 64,
            "source": {"path": "skills-unified/01-investment/to-ontology", "type": "local"},
            "status": "active",
            "trust": "first_party",
            "version": "0.1.0",
        }
        defaults = {
            "aliases": [],
            "category": "uncategorized",
            "description": "ModeSkills-managed skill.",
            "license": "LicenseRef-ModeSkills-Internal",
            "name": "",
            "owner": "modeSkills",
            "platforms": ["codex", "claude", "generic"],
            "tags": [],
        }
        return {"defaults": defaults, "entries": [entry] if include_skill else []}

    def _write_registry(self, include_skill: bool) -> None:
        (self.root / "control-plane" / "registry.json").write_text(
            json.dumps(self._registry(include_skill)), encoding="utf-8"
        )

    def test_present_skill_validates_and_plans(self) -> None:
        self.assertTrue(validate_registry(self.context)["ok"])
        self.assertTrue(lock_check(self.context)["ok"])
        plan = build_deploy_plan(self.context, target_name="codex-project")
        self.assertIn(SKILL_ID, {action["skill_id"] for action in plan["actions"]})
        self.assertFalse((self.root / "target-skills").exists())

    def test_removed_entry_is_reported_by_validate_and_lock_check(self) -> None:
        self._write_registry(include_skill=False)
        validation = validate_registry(self.context)
        skill_path = str(self.context.repo_root / "skills-unified" / "01-investment" / "to-ontology")
        self.assertIn(
            {"code": "unregistered_inventory_skill", "skill_id": "to-ontology", "path": skill_path},
            validation["warnings"],
        )
        check = lock_check(self.context)
        self.assertFalse(check["ok"])
        self.assertIn("registry_hash_mismatch", {diff["status"] for diff in check["diffs"]})
        plan = build_deploy_plan(self.context, target_name="codex-project")
        self.assertNotIn(SKILL_ID, {action["skill_id"] for action in plan["actions"]})


if __name__ == "__main__":
    unittest.main()
