import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class GenericAdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.kb = self.base / 'kb'
        shutil.copytree(ROOT / 'tests/fixtures/knowledge-base', self.kb)

    def cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              text=True, capture_output=True)

    def test_custom_layout_build_coverage_and_repeatability(self):
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.cli('coverage', self.kb, '--json')
        self.assertEqual(report.returncode, 0, report.stdout)
        self.assertEqual(json.loads(report.stdout)['unmappedNodes'], ['water.output.tank'])
        graphs = []
        for _ in range(2):
            result = self.cli('build', self.kb)
            self.assertEqual(result.returncode, 0, result.stderr)
            html = (self.kb / 'artifacts/index.html').read_text()
            self.assertNotIn(str(self.base), html)
            graphs.append(json.loads(re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', html, re.S)[1]))
        self.assertEqual(graphs[0], graphs[1])
        self.assertEqual(graphs[0]['edges'][0]['to'], 'water.output.tank')
        link = graphs[0]['companies'][0]['exposures'][0]['evidence'][0]
        self.assertTrue((self.kb / 'artifacts' / link).is_file())

    def test_missing_and_escaping_paths_and_evidence_are_actionable(self):
        path = self.kb / 'ontology.yaml'
        original = yaml.safe_load(path.read_text())
        for key, value in [('sources', 'missing/original'), ('extracted', 'missing/notes'),
                           ('concept', 'missing/definition.md'), ('edges', 'missing/links.json'),
                           ('companies', '../outside'), ('output', '/tmp/outside')]:
            with self.subTest(key=key):
                config = dict(original, paths=dict(original['paths'], **{key: value}))
                path.write_text(yaml.safe_dump(config))
                result = self.cli('validate', self.kb)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('paths.' + key, result.stderr)
                self.assertIn(value, result.stderr)
        path.write_text(yaml.safe_dump(original))
        card = self.kb / 'entities/firms/company.md'
        card.write_text(card.read_text().replace('records/notes/evidence.md', 'records/notes/absent.md'))
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 1)
        self.assertIn('company.md', result.stderr)
        self.assertIn('records/notes/absent.md', result.stderr)
        self.assertIn('evidence', result.stderr)


if __name__ == '__main__':
    unittest.main()
