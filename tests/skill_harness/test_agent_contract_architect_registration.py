from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.skill_harness.core import build_context, hash_skill_tree, lock_check, validate_registry

ROOT = Path(__file__).resolve().parents[2]
SKILL_ID = 'mode/agent-contract-architect'
SKILL_DIR = ROOT / 'skills-unified/03-agent-framework/agent-contract-architect'


def _frontmatter(text: str) -> dict[str, str]:
    """Parse top-level scalar keys, joining folded (>) block continuation lines."""
    fields: dict[str, str] = {}
    key = ""
    for line in text.split("---\n", 2)[1].splitlines():
        if line.startswith((" ", "\t")):
            if key:
                fields[key] += " " + line.strip()
            continue
        name, _, value = line.partition(":")
        key = name.strip()
        if key:
            fields[key] = "" if value.strip() in (">", "|") else value.strip()
    return {k: v.strip() for k, v in fields.items()}



class AgentContractArchitectRegistrationTests(unittest.TestCase):
    def test_registration_and_source(self):
        registry = json.loads((ROOT / 'control-plane/registry.json').read_text())
        entries = [entry for entry in registry['entries'] if entry['id'] == SKILL_ID]
        self.assertEqual(1, len(entries))
        entry = entries[0]
        for key, value in {'kind': 'skill', 'load_policy': 'on_demand', 'status': 'active', 'trust': 'first_party', 'risk_level': 'low'}.items():
            self.assertEqual(value, entry[key])
        self.assertEqual({'category': '03-agent-framework', 'display_name': 'agent-contract-architect', 'skill_name': 'agent-contract-architect'}, entry['metadata'])
        self.assertEqual({'type': 'local', 'path': str(SKILL_DIR.relative_to(ROOT))}, entry['source'])
        self.assertEqual('sha256:' + hash_skill_tree(SKILL_DIR), entry['metadata_hash'])

    def test_frontmatter_and_references(self):
        text = (SKILL_DIR / 'SKILL.md').read_text(encoding='utf-8')
        frontmatter = _frontmatter(text)
        body = text.split('---\n', 2)[2]
        self.assertEqual('agent-contract-architect', frontmatter['name'])
        self.assertTrue(frontmatter['description'].strip())
        self.assertEqual('MIT', frontmatter['license'])
        for reference in ('references/method.md', 'references/workflow.md'):
            self.assertIn(f']({reference})', body)
            self.assertTrue((SKILL_DIR / reference).is_file())
        self.assertTrue((SKILL_DIR / 'scripts/contract_tool.py').is_file())

    def test_profiles_and_lock_consistency(self):
        global_profile = json.loads((ROOT / 'control-plane/profiles/agents/global.json').read_text())
        self.assertIn(SKILL_ID, global_profile['include_skills'])
        project = (ROOT / 'control-plane/profiles/projects/modeskills.json').read_text()
        self.assertNotIn(SKILL_ID, project)
        resolved = json.loads(subprocess.check_output([sys.executable, 'scripts/skill_harness.py', 'profile', 'resolve', 'agent/global'], cwd=ROOT))
        self.assertLess(resolved['total_tokens'], 8000)
        self.assertIn(SKILL_ID, [skill['id'] for skill in resolved['skills']])
        plan = json.JSONDecoder().raw_decode(subprocess.check_output([sys.executable, 'deploy_skills.py'], cwd=ROOT, text=True))[0]
        action = next(item for item in plan['actions'] if item['skill_id'] == SKILL_ID)
        self.assertTrue((Path(action['source']) / 'SKILL.md').is_file())
        self.assertTrue((Path(action['source']) / 'scripts/contract_tool.py').is_file())
        with tempfile.TemporaryDirectory() as directory:
            context = build_context(ROOT, state_dir=Path(directory) / 'state')
            validation = validate_registry(context)
            self.assertTrue(validation['ok'], validation['errors'])
            check = lock_check(context)
            self.assertTrue(check['ok'], check['diffs'])
