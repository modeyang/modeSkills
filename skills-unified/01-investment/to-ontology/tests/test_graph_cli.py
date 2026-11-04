import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class GraphCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name) / 'demo'
        shutil.copytree(ROOT / 'examples/demo-ontology', self.directory)
        self.config_path = self.directory / 'ontology.yaml'
        self.config = yaml.safe_load(self.config_path.read_text())
        self.a, self.b, self.c = [node['id'] for node in self.config['nodes']]
        self.config['nodes'][1]['stage'] = 'R&D'
        self.save_config()
        self.edges_path = self.directory / 'edges.json'
        self.edges = [{'from': a, 'to': b, 'relation': 'feeds', 'confidence': 'low', 'facets': []}
                      for a, b in [(self.a, self.b), (self.b, self.c), (self.c, self.a)]]
        self.edges_path.write_text(json.dumps({'edges': self.edges}))

    def save_config(self):
        self.config_path.write_text(yaml.safe_dump(self.config, allow_unicode=True))

    def cli(self, command, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', command, str(self.directory), *args],
                              cwd=ROOT, text=True, capture_output=True)

    def result(self, command, *args):
        result = self.cli(command, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_directions_depth_cycles_and_empty(self):
        def ids(*args):
            return [n['id'] for n in self.result('query', '--node', self.a, *args, '--json')['nodes']]
        self.assertEqual(ids('--downstream'), [self.b])
        self.assertEqual(ids('--upstream'), [self.c])
        self.assertEqual(ids('--downstream', '--depth', '2'), [self.b, self.c])
        self.assertEqual(ids('--downstream', '--depth', '100'), [self.b, self.c])
        self.edges_path.write_text(json.dumps({'edges': []}))
        self.assertEqual(ids('--downstream'), [])
        bad = self.cli('query', '--node', 'missing', '--downstream')
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('missing', bad.stderr)
        self.assertEqual(bad.stdout, '')

    def test_stage_and_exposures(self):
        data = self.result('query', '--stage', 'R&D', '--json')
        self.assertEqual([n['id'] for n in data['nodes']], [self.b])
        data = self.result('query', '--node', self.a, '--pure-plays', '--json')
        roles = [c['exposure']['role'] for c in data['companies']]
        self.assertTrue(roles)
        self.assertEqual(roles, sorted(roles, key=lambda role: role != 'direct'))
        self.assertIn('未计算纯度', data['ranking'])

    def test_shock_and_export(self):
        data = self.result('simulate-shock', '--node', self.a, '--depth', '100', '--json')
        self.assertEqual([n['id'] for n in data['nodes']], [self.b, self.c])
        self.assertEqual(len(data['relations']), 3)
        self.assertIn('不等于公司受损', data['notice'])
        self.assertIn('不等于价格或利润传导成立', data['notice'])
        graph = self.result('export', '--format', 'networkx')
        self.assertEqual(len(graph['nodes']), 3)
        self.assertEqual(len(graph['links']), 3)
        lines = self.cli('export', '--format', 'jsonl')
        self.assertEqual([json.loads(line)['subject'] for line in lines.stdout.splitlines()],
                         [e['from'] for e in self.edges])
        self.assertIn('不构成投资建议', lines.stderr)

    @unittest.skipUnless(importlib.util.find_spec('networkx'), 'networkx is not installed')
    def test_graphml_networkx(self):
        import networkx as nx
        output = self.cli('export', '--format', 'graphml')
        self.assertEqual(output.returncode, 0, output.stderr)
        path = Path(self.temp.name) / 'graph.graphml'
        path.write_text(output.stdout)
        graph = nx.read_graphml(path, force_multigraph=True)
        self.assertEqual(set(graph), {self.a, self.b, self.c})
        self.assertEqual(graph.number_of_edges(), 3)
        self.assertEqual(json.loads(graph.nodes[self.a]['data_json']), self.config['nodes'][0])
        self.assertEqual(json.loads(next(iter(graph[self.a][self.b].values()))['data_json']), self.edges[0])

    def test_theses_validation(self):
        thesis = {'id': 'test-thesis', 'statement': 'test', 'critical_path': [self.a],
                  'key_drivers': ['driver'], 'falsification_triggers': ['trigger']}
        self.config['theses'] = [thesis]
        self.save_config()
        self.assertEqual(self.cli('validate').returncode, 0)
        for field, invalid in [('id', 'Bad ID'), ('statement', ' '), ('critical_path', []),
                               ('critical_path', ['missing']), ('critical_path', [12]),
                               ('key_drivers', []), ('key_drivers', [12]),
                               ('falsification_triggers', []), ('falsification_triggers', [' '])]:
            with self.subTest(field=field, invalid=invalid):
                bad = dict(thesis, **{field: invalid})
                self.config['theses'] = [bad]
                self.save_config()
                result = self.cli('export', '--format', 'networkx')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertIn(str(bad['id']), result.stderr)
                self.assertIn(field, result.stderr)
        self.config['theses'] = [thesis, thesis]
        self.save_config()
        self.assertIn('duplicate', self.cli('validate').stderr)
        for invalid in ({}, [None]):
            self.config['theses'] = invalid
            self.save_config()
            self.assertNotEqual(self.cli('validate').returncode, 0)


if __name__ == '__main__':
    unittest.main()
