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


class SecondOntologyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.first = self.base / 'first'
        self.second = self.base / 'second'
        shutil.copytree(ROOT / 'examples/demo-ontology', self.first)
        shutil.copytree(ROOT / 'examples/demo-energy', self.second)

    def cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              capture_output=True, text=True)

    def edit_config(self, edit):
        path = self.second / 'ontology.yaml'
        config = yaml.safe_load(path.read_text(encoding='utf-8'))
        edit(config)
        path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding='utf-8')

    def graph(self, path):
        html = path.read_text(encoding='utf-8')
        return json.loads(re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', html, re.S)[1])

    def test_independent_builds_and_config_only_extension(self):
        self.edit_config(lambda d: (d.update(title='合成示例：新标题'),
            d['nodes'].append(dict(id='energy.store.thermal', name='热储存', segment='store',
                                   summary='合成扩展', bottleneck='热损失', facets=['medium:heat']))))
        for directory in (self.first, self.second):
            result = self.cli('build', directory)
            self.assertEqual(result.returncode, 0, result.stderr)
        first_path = self.first / 'dist/index.html'
        second_path = self.second / 'dist/index.html'
        first_bytes = first_path.read_bytes()
        first, second = self.graph(first_path), self.graph(second_path)
        first_ids = {n['id'] for n in first['nodes']}
        second_ids = {n['id'] for n in second['nodes']}
        self.assertTrue(first_ids.isdisjoint(second_ids))
        self.assertIn('energy.store.thermal', second_ids)
        self.assertIn('合成示例：新标题', second_path.read_text(encoding='utf-8'))
        self.assertTrue(second['companies'])
        self.assertTrue(all(e['node'] in second_ids for c in second['companies'] for e in c['exposures']))
        self.assertEqual(self.cli('build', self.second).returncode, 0)
        self.assertEqual(first_path.read_bytes(), first_bytes)

    def test_invalid_copy_fails_before_writing_output(self):
        for edit, expected in [
            (lambda d: d['nodes'][0].update(segment='unknown'), 'unknown segment'),
            (lambda d: d['nodes'][0].update(facets=['unknown:facet']), 'facets'),
            (lambda d: d['nodes'].append(dict(d['nodes'][0])), 'duplicate'),
        ]:
            with self.subTest(expected=expected):
                shutil.rmtree(self.second)
                shutil.copytree(ROOT / 'examples/demo-energy', self.second)
                self.edit_config(edit)
                output = self.second / 'dist/index.html'
                result = self.cli('build', self.second)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(expected, result.stderr)
                self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
