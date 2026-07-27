from __future__ import annotations

import unittest
from pathlib import Path


class StartWorkbenchScriptTests(unittest.TestCase):
    def test_script_is_a_loopback_launcher_with_conflict_protection(self) -> None:
        script = Path(__file__).parents[2] / "scripts" / "start_skill_governance_workbench.command"
        content = script.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("#!/usr/bin/env bash"))
        self.assertIn('HOST="127.0.0.1"', content)
        self.assertIn("workbench serve", content)
        self.assertIn("lsof -t", content)
        self.assertIn("--no-browser", content)

