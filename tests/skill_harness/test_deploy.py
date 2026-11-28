from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _api


class ManagedDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.source = self.root / "source"
        self.target = self.root / "target"
        self.managed_root = self.target / ".skill-harness"
        self.source.mkdir(parents=True)
        self.target.mkdir(parents=True)
        (self.source / "alpha.txt").write_text("alpha\n", encoding="utf-8")

    def tearDown(self):
        self.tempdir.cleanup()

    def test_plan_marks_changes_as_managed(self):
        plan = _api.normalize_mapping(
            _api.plan_deployment(self.source, self.target, self.managed_root)
        )
        self.assertTrue(plan.get("managed", True))

    def test_apply_copies_managed_files_into_target(self):
        plan = _api.plan_deployment(self.source, self.target, self.managed_root)
        _api.apply_deployment(plan)
        self.assertEqual("alpha\n", (self.target / "alpha.txt").read_text(encoding="utf-8"))

    def test_rollback_removes_applied_managed_files(self):
        plan = _api.plan_deployment(self.source, self.target, self.managed_root)
        _api.apply_deployment(plan)
        _api.rollback_deployment(plan)
        self.assertFalse((self.target / "alpha.txt").exists())

    def test_refuses_collision_with_unmanaged_target_file(self):
        (self.target / "alpha.txt").write_text("user-owned\n", encoding="utf-8")
        with self.assertRaises(Exception):
            _api.plan_deployment(self.source, self.target, self.managed_root)


class AntigravityDeploymentConfigTests(unittest.TestCase):
    def test_agy_target_uses_native_global_skills_root(self):
        root = Path(__file__).parents[2]
        deployments = json.loads((root / "control-plane" / "deployments.json").read_text(encoding="utf-8"))
        self.assertEqual("~/.gemini/config/skills", deployments["targets"]["agy-user"]["path"])
        profile = json.loads((root / "control-plane" / "profiles" / "agents" / "global.json").read_text(encoding="utf-8"))
        self.assertIn("mode/portfolio-sync", profile["include_skills"])
