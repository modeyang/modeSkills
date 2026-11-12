#!/usr/bin/env python3
"""
Tests for TeamAI role-based namespace partitioning.
"""

from __future__ import annotations

import unittest
from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def parse_roles_from_yaml(content: str) -> dict[str, dict[str, list[str]]]:
    """Lightweight yaml parser for roles in teamai.yaml without external dependencies."""
    roles = {}
    in_roles_section = False
    current_role = None
    current_key = None

    for line in content.splitlines():
        # Top-level key check
        if re.match(r"^[a-zA-Z0-9_-]+:\s*", line):
            in_roles_section = line.startswith("roles:")
            current_role = None
            current_key = None
            continue

        if not in_roles_section:
            continue

        # Match role definition: "  trader:"
        role_match = re.match(r"^  ([a-zA-Z0-9_-]+):\s*$", line)
        if role_match and not line.startswith("    "):
            current_role = role_match.group(1)
            roles[current_role] = {"skills": [], "rules": []}
            current_key = None
            continue

        if current_role is None:
            continue

        # Match section: "    skills:" or "    rules:"
        sec_match = re.match(r"^    ([a-zA-Z0-9_-]+):\s*$", line)
        if sec_match:
            current_key = sec_match.group(1)
            continue

        # Match list item: "      - a-share-auction-analysis"
        item_match = re.match(r"^\s+-\s+([a-zA-Z0-9_./-]+)", line)
        if item_match and current_key in ("skills", "rules"):
            roles[current_role][current_key].append(item_match.group(1).strip())

    return roles


class TeamAIRolesTests(unittest.TestCase):
    def setUp(self):
        manifest_path = REPO_ROOT / "teamai.yaml"
        self.assertTrue(manifest_path.exists(), "teamai.yaml must exist")
        self.content = manifest_path.read_text(encoding="utf-8")
        self.roles = parse_roles_from_yaml(self.content)

    def test_expected_roles_declared(self):
        expected_roles = {"trader", "researcher", "collector", "developer"}
        self.assertEqual(set(self.roles.keys()), expected_roles, "All 4 roles must be declared")

    def test_role_skills_exist_and_resolve(self):
        for role_name, config in self.roles.items():
            self.assertGreater(len(config["skills"]), 0, f"Role {role_name} must declare skills")
            for skill_name in config["skills"]:
                skill_dir = REPO_ROOT / "skills" / skill_name
                self.assertTrue(
                    skill_dir.exists(),
                    f"Skill '{skill_name}' for role '{role_name}' must exist in skills/",
                )
                skill_md = skill_dir / "SKILL.md"
                self.assertTrue(
                    skill_md.exists(),
                    f"Skill '{skill_name}' must have a valid SKILL.md",
                )

    def test_role_rules_exist(self):
        for role_name, config in self.roles.items():
            for rule_path_str in config["rules"]:
                rule_file = REPO_ROOT / rule_path_str
                self.assertTrue(
                    rule_file.exists(),
                    f"Rule file '{rule_path_str}' for role '{role_name}' must exist",
                )

    def test_role_isolation_and_scoping(self):
        trader_skills = set(self.roles["trader"]["skills"])
        researcher_skills = set(self.roles["researcher"]["skills"])
        developer_skills = set(self.roles["developer"]["skills"])

        # Trader must not have developer or crawler skills
        self.assertNotIn("git-task-sync", trader_skills)
        self.assertNotIn("wechat-article-search", trader_skills)

        # Researcher must not have execution skills
        self.assertNotIn("portfolio-sync", researcher_skills)

        # Developer must not have trading execution rules
        developer_rules = set(self.roles["developer"]["rules"])
        self.assertNotIn("rules/a-share-trading.md", developer_rules)


if __name__ == "__main__":
    unittest.main()
