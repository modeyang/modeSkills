import json
import unittest
from pathlib import Path

from tools.skill_harness.core import hash_skill_tree

ROOT = Path(__file__).resolve().parents[2]
SKILL_ID = "mode/project-flow"


class ProjectFlowRegistrationTests(unittest.TestCase):
    def test_registration_and_profiles(self):
        registry = json.loads((ROOT / "control-plane/registry.json").read_text())
        entry = next(e for e in registry["entries"] if e["id"] == SKILL_ID)
        self.assertEqual(entry["trust"], "first_party")
        self.assertEqual(entry["load_policy"], "on_demand")
        self.assertEqual(entry["metadata"]["category"], "03-agent-framework")
        self.assertEqual(entry["version"], "0.1.0")
        self.assertEqual(entry["license"], "MIT")
        self.assertEqual(entry["risk_level"], "medium")
        self.assertTrue(entry["tags"])
        self.assertEqual(entry["source"], {"type": "local", "path": "skills-unified/03-agent-framework/project-flow"})
        self.assertEqual(entry["metadata_hash"], "sha256:" + hash_skill_tree(ROOT / entry["source"]["path"]))
        for path in (ROOT / "control-plane/profiles").rglob("*.json"):
            profile = json.loads(path.read_text())
            self.assertNotIn(SKILL_ID, profile.get("include_skills", []), str(path))
