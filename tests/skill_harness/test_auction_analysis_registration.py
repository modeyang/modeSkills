from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.skill_harness.core import build_context, lock_check, validate_registry

REPO_ROOT = Path(__file__).parents[2]
SKILL_ID = "mode/a-share-auction-analysis"
SKILL_DIR = REPO_ROOT / "skills-unified" / "01-investment" / "a-share-auction-analysis"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        return {}
    block = text.split("---\n", 2)[1]
    fields: dict[str, str] = {}
    for line in block.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


class AuctionAnalysisEntryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.context = build_context(REPO_ROOT, state_dir=Path(self.tempdir.name) / "state")
        self.registry = _read_json(REPO_ROOT / "control-plane" / "registry.json")
        self.entry = next(item for item in self.registry["entries"] if item["id"] == SKILL_ID)
        self.skill_text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_registry_entry_declares_investment_metadata(self) -> None:
        entry = self.entry
        self.assertEqual("skill", entry["kind"])
        self.assertEqual("01-investment", entry["metadata"]["category"])
        self.assertEqual("a-share-auction-analysis", entry["metadata"]["display_name"])
        self.assertEqual("a-share-auction-analysis", entry["metadata"]["skill_name"])
        self.assertEqual("on_demand", entry["load_policy"])
        self.assertEqual("active", entry["status"])
        self.assertEqual("first_party", entry["trust"])
        self.assertTrue(entry["description"].strip())
        self.assertIn("auction", entry["tags"])
        self.assertIn(entry["risk_level"], {"low", "medium", "high", "critical"})
        self.assertTrue(entry["metadata_hash"].startswith("sha256:"))
        self.assertTrue((REPO_ROOT / entry["source"]["path"]).exists())

    def test_frontmatter_states_trigger_and_privacy_boundary(self) -> None:
        frontmatter = _frontmatter(self.skill_text)
        self.assertEqual("a-share-auction-analysis", frontmatter["name"])
        self.assertEqual("true", frontmatter["disable-model-invocation"])
        description = frontmatter["description"]
        self.assertIn("09:25", description)
        self.assertIn("09:26", description)
        self.assertIn("脱敏", description)

    def test_skill_body_carries_the_hard_rules(self) -> None:
        # The rules the ticket requires in SKILL.md; the contract itself is linked, not restated.
        body = self.skill_text.split("---\n", 2)[2]
        for token in ("09:25", "09:26", "09:30", "10 秒", "--today", "--deliver", "OUTPUT_CONTRACT.md", "脱敏"):
            self.assertIn(token, body)
        self.assertIn("回放", body)

    def test_registry_validation_and_lock_check_pass(self) -> None:
        validation = validate_registry(self.context)
        self.assertTrue(validation["ok"], validation["errors"])
        check = lock_check(self.context)
        self.assertTrue(check["ok"], check["diffs"])

    def test_profile_and_lock_include_skill(self) -> None:
        profile = _read_json(REPO_ROOT / "control-plane" / "profiles" / "projects" / "modeskills.json")
        self.assertIn(SKILL_ID, profile["include_skills"])
        lock = _read_json(REPO_ROOT / "control-plane" / "skills.lock.json")
        skill_ids = [item["id"] for item in lock["profiles"]["project/modeskills"]["skills"]]
        self.assertIn(SKILL_ID, skill_ids)


if __name__ == "__main__":
    unittest.main()
