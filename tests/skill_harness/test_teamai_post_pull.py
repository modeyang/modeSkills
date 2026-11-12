#!/usr/bin/env python3
"""
Tests for TeamAI postPull hook and legacy deployer deprecation.
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TeamAIPostPullTests(unittest.TestCase):
    def test_post_pull_script_exists_and_executes(self):
        script_path = REPO_ROOT / "scripts" / "post-pull.mjs"
        self.assertTrue(script_path.exists(), "scripts/post-pull.mjs must exist")

        # Execute node scripts/post-pull.mjs
        result = subprocess.run(
            ["node", str(script_path)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, f"post-pull.mjs failed: {result.stderr}")
        self.assertIn("[teamai postPull]", result.stdout)

    def test_teamai_manifest_declares_post_pull_hook(self):
        manifest_path = REPO_ROOT / "teamai.yaml"
        content = manifest_path.read_text(encoding="utf-8")
        self.assertIn("postPull:", content)
        self.assertIn("scripts/post-pull.mjs", content)

    def test_deploy_skills_emits_deprecation_warning(self):
        deploy_script = REPO_ROOT / "deploy_skills.py"
        self.assertTrue(deploy_script.exists())

        result = subprocess.run(
            [sys.executable, str(deploy_script)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertIn("DEPRECATION NOTICE", result.stdout)
        self.assertIn("teamai init", result.stdout)


if __name__ == "__main__":
    unittest.main()
