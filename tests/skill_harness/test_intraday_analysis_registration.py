from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.skill_harness.core import (
    build_context,
    hash_skill_tree,
    lock_check,
    validate_registry,
)

REPO_ROOT = Path(__file__).parents[2]
SKILL_ID = "mode/a-share-intraday-analysis"
SKILL_DIR = REPO_ROOT / "skills-unified" / "01-investment" / "a-share-intraday-analysis"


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


class IntradayAnalysisEntryTests(unittest.TestCase):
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
        self.assertEqual("a-share-intraday-analysis", entry["metadata"]["display_name"])
        self.assertEqual("a-share-intraday-analysis", entry["metadata"]["skill_name"])
        self.assertEqual("on_demand", entry["load_policy"])
        self.assertEqual("active", entry["status"])
        self.assertEqual("first_party", entry["trust"])
        self.assertTrue(entry["description"].strip())
        self.assertIn("investment", entry["tags"])
        self.assertIn("intraday", entry["tags"])
        self.assertIn(entry["risk_level"], {"low", "medium", "high", "critical"})
        self.assertTrue(entry["metadata_hash"].startswith("sha256:"))
        self.assertEqual("sha256:" + hash_skill_tree(SKILL_DIR), entry["metadata_hash"])
        self.assertEqual("local", entry["source"]["type"])
        self.assertTrue((REPO_ROOT / entry["source"]["path"]).exists())

    def test_frontmatter_states_trigger_and_scope(self) -> None:
        frontmatter = _frontmatter(self.skill_text)
        self.assertEqual("a-share-intraday-analysis", frontmatter["name"])
        self.assertNotEqual("true", frontmatter.get("disable-model-invocation"))
        description = frontmatter["description"]
        for token in ("盘中", "动量", "持仓", "Top10"):
            self.assertIn(token, description)

    def test_skill_body_carries_the_workflow_and_degradation_rules(self) -> None:
        body = self.skill_text.split("---\n", 2)[2]
        for token in ("不默认持续监控", "不写 INVESTRAG", "普通问答", "点名主题", "Top10",
                      "分钟序列", "连续快照", "单次快照", "缺口", "未验证分钟级完整覆盖",
                      "intraday_metrics.py", "momentum", "theme_analysis.py",
                      "snapshot_store.py", "holdings_analysis.py", "不构成投资建议"):
            self.assertIn(token, body)

    def test_registry_validation_and_lock_check_pass(self) -> None:
        validation = validate_registry(self.context)
        self.assertTrue(validation["ok"], validation["errors"])
        check = lock_check(self.context)
        self.assertTrue(check["ok"], check["diffs"])

    def test_profiles_and_lock_include_skill(self) -> None:
        for profile_path in ("profiles/projects/modeskills.json", "profiles/agents/global.json"):
            profile = _read_json(REPO_ROOT / "control-plane" / profile_path)
            self.assertIn(SKILL_ID, profile["include_skills"])
        lock = _read_json(REPO_ROOT / "control-plane" / "skills.lock.json")
        for profile_name in ("project/modeskills", "agent/global"):
            skill_ids = [item["id"] for item in lock["profiles"][profile_name]["skills"]]
            self.assertIn(SKILL_ID, skill_ids)

    def test_dual_track_skills_link_resolves(self) -> None:
        link = REPO_ROOT / "skills" / "a-share-intraday-analysis" / "SKILL.md"
        self.assertTrue(link.exists())
        self.assertEqual((SKILL_DIR / "SKILL.md").resolve(), link.resolve())


if __name__ == "__main__":
    unittest.main()
