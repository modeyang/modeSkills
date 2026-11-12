#!/usr/bin/env python3
"""
Tests for TeamAI rules, mcp configurations, and learnings assets.
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TeamAIAssetsTests(unittest.TestCase):
    def test_rules_directory_and_markdown_rules(self):
        rules_dir = REPO_ROOT / "rules"
        self.assertTrue(rules_dir.exists(), "rules/ directory must exist")
        self.assertTrue(rules_dir.is_dir(), "rules/ must be a directory")

        expected_rules = ["a-share-trading.md", "point-in-time.md", "agent-boundaries.md"]
        for r in expected_rules:
            rule_path = rules_dir / r
            self.assertTrue(rule_path.exists(), f"Rule file {r} must exist")
            content = rule_path.read_text(encoding="utf-8")
            self.assertTrue(len(content) > 50, f"Rule file {r} must have substantive content")

    def test_mcp_configuration(self):
        mcp_file = REPO_ROOT / "mcp" / "mcp.yaml"
        self.assertTrue(mcp_file.exists(), "mcp/mcp.yaml must exist")
        content = mcp_file.read_text(encoding="utf-8")
        self.assertIn("mcpServers:", content)
        self.assertIn("rea:", content)

    def test_learnings_directory(self):
        learnings_dir = REPO_ROOT / "learnings"
        self.assertTrue(learnings_dir.exists(), "learnings/ directory must exist")
        self.assertTrue(learnings_dir.is_dir(), "learnings/ must be a directory")

        expected_learnings = ["rate-limit-backoff.md", "portfolio-sync-integrity.md"]
        for l in expected_learnings:
            l_path = learnings_dir / l
            self.assertTrue(l_path.exists(), f"Learning file {l} must exist")
            content = l_path.read_text(encoding="utf-8")
            self.assertIn("# Learning:", content)


if __name__ == "__main__":
    unittest.main()
