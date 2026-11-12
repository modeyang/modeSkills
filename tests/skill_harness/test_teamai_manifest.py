#!/usr/bin/env python3
"""
Tests for TeamAI manifest and dual-track skill mappings.
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TeamAIManifestTests(unittest.TestCase):
    def test_teamai_manifest_exists_and_declares_team(self):
        manifest_path = REPO_ROOT / "teamai.yaml"
        self.assertTrue(manifest_path.exists(), "teamai.yaml must exist at repo root")
        content = manifest_path.read_text(encoding="utf-8")
        self.assertIn("team:", content)
        self.assertIn("repo:", content)

    def test_dual_track_skills_directory_mirrors_unified_skills(self):
        skills_dir = REPO_ROOT / "skills"
        self.assertTrue(skills_dir.exists(), "skills/ must exist as dual-track directory")
        self.assertTrue(skills_dir.is_dir(), "skills/ must be a directory")

        # Find all skills in skills-unified/*/*
        unified_skills = [
            p.name for p in (REPO_ROOT / "skills-unified").glob("*/*")
            if p.is_dir() and not p.name.startswith(".")
        ]
        self.assertGreater(len(unified_skills), 0, "There should be skills in skills-unified")

        for skill_name in unified_skills:
            link_path = skills_dir / skill_name
            self.assertTrue(
                link_path.exists(),
                f"skills/{skill_name} must exist and link to its unified source",
            )
            # Must contain SKILL.md
            skill_md = link_path / "SKILL.md"
            self.assertTrue(
                skill_md.exists(),
                f"skills/{skill_name}/SKILL.md must resolve to a valid file",
            )


if __name__ == "__main__":
    unittest.main()
