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
DEMO = ROOT / 'examples/demo-ontology'


class CliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo'
        shutil.copytree(DEMO, self.demo)

    def run_cli(self, *args, shim=False):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        entry = [str(ROOT / 'scripts/ontology.py')] if shim else ['-m', 'ontology.cli']
        return subprocess.run([sys.executable, *entry, *map(str, args)], cwd=self.base,
                              env=env, text=True, capture_output=True)

    def config(self, edit):
        path = self.demo / 'ontology.yaml'
        data = yaml.safe_load(path.read_text())
        edit(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True))

    def test_build_and_validate(self):
        self.assertEqual(self.run_cli('validate', self.demo).returncode, 0)
        out = self.base / 'graph.html'
        result = self.run_cli('build', self.demo, '--out', out, shim=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        graph = json.loads(re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)[1])
        self.assertEqual((len(graph['nodes']), len(graph['edges'])), (3, 2))
        self.assertIn('<svg', text)
        self.assertIn('tabindex="0"', text)
        self.assertNotRegex(text, r'<script[^>]+src=|<link[^>]+href=|https?://')
        self.assertNotIn(str(self.base), text)
        self.assertIn('合成', text)

    def test_safe_json(self):
        self.config(lambda d: d['nodes'][0].update(name='</script>\u2028\u2029'))
        out = self.base / 'graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        payload = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)[1]
        self.assertNotIn('<', payload)
        self.assertNotIn('\u2028', payload)
        self.assertNotIn('\u2029', payload)
        self.assertEqual(json.loads(payload)['nodes'][0]['name'], '</script>\u2028\u2029')

    def test_invalid_config_and_edges_do_not_write(self):
        for edit, expected in [
            (lambda d: d['nodes'].append(d['nodes'][0]), 'duplicate'),
            (lambda d: d['nodes'][0].update(segment='missing'), 'segment'),
            (lambda d: d['paths'].update(companies='../secret'), 'paths.companies'),
            (lambda d: d['paths'].pop('companies'), 'paths.companies'),
            (lambda d: d.update(adapter='other'), 'adapter'),
        ]:
            with self.subTest(expected=expected):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                self.config(edit)
                out = self.base / 'invalid.html'
                result = self.run_cli('build', self.demo, '--out', out)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(expected, result.stderr)
                self.assertFalse(out.exists())
        edges = self.demo / 'edges.json'
        shutil.rmtree(self.demo)
        shutil.copytree(DEMO, self.demo)
        edges.write_text(json.dumps({'edges': [{'from': 'demo.sense.vision', 'to': 'demo.missing.node', 'relation': 'unknown', 'confidence': 'medium', 'facets': []}]}))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1)
        self.assertIn('unknown', result.stderr)
        self.assertIn('demo.missing.node', result.stderr)

    def test_usage_and_missing_input(self):
        self.assertEqual(self.run_cli('--help').returncode, 0)
        self.assertEqual(self.run_cli('build').returncode, 2)
        self.assertEqual(self.run_cli('validate', self.base / 'missing').returncode, 1)


if __name__ == '__main__':
    unittest.main()
