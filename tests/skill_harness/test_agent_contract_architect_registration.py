from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

from tools.skill_harness.core import build_context, hash_skill_tree, lock_check, validate_registry

ROOT = Path(__file__).resolve().parents[2]
SKILL_ID = 'mode/agent-contract-architect'
SKILL_DIR = ROOT / 'skills-unified/03-agent-framework/agent-contract-architect'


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
        _, header, body = text.split('---\n', 2)
        frontmatter = yaml.safe_load(header)
        self.assertEqual('agent-contract-architect', frontmatter['name'])
        self.assertTrue(frontmatter['description'].strip())
        self.assertEqual('MIT', frontmatter['license'])
        for reference in ('references/method.md', 'references/workflow.md'):
            self.assertIn(f']({reference})', body)
            self.assertTrue((SKILL_DIR / reference).is_file())
        self.assertTrue((SKILL_DIR / 'scripts/contract_tool.py').is_file())

    def test_profiles_and_lock_consistency(self):
        for path in (ROOT / 'control-plane/profiles').rglob('*.json'):
            self.assertNotIn(SKILL_ID, path.read_text(encoding='utf-8'), str(path))
        lock = json.loads((ROOT / 'control-plane/skills.lock.json').read_text())
        for profile in lock['profiles'].values():
            self.assertNotIn(SKILL_ID, [skill['id'] for skill in profile['skills']])
        with tempfile.TemporaryDirectory() as directory:
            context = build_context(ROOT, state_dir=Path(directory) / 'state')
            validation = validate_registry(context)
            self.assertTrue(validation['ok'], validation['errors'])
            check = lock_check(context)
            self.assertTrue(check['ok'], check['diffs'])
