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
        self.temp = Path(tempfile.mkdtemp(prefix='ontology-graph-regression-', dir='/tmp'))
        self.directory = self.temp / 'demo'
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
        self.assertFalse(data['include_adjacent'])
        self.assertEqual([c['company_id'] for c in data['companies']], ['demo-alpha'])
        self.assertEqual(data['tiers']['tier_1_verified_quantified'], [])
        self.assertEqual(data['tiers']['tier_2_unverified_estimated'], [])
        self.assertEqual([c['company_id'] for c in data['tiers']['tier_3_unquantified_or_disputed']], ['demo-alpha'])
        self.assertFalse(data['ranking_policy']['tier_3_ranked'])
        self.assertIn('未参与纯度排序', data['tier_3_notice'])
        with_adj = self.result('query', '--node', self.a, '--pure-plays', '--include-adjacent', '--json')
        self.assertTrue(with_adj['include_adjacent'])
        self.assertEqual([c['company_id'] for c in with_adj['companies']], ['demo-alpha', 'demo-beta'])

    def test_shock_and_export(self):
        data = self.result('simulate-shock', '--node', self.a, '--depth', '100', '--json')
        self.assertEqual([n['id'] for n in data['nodes']], [self.b, self.c])
        self.assertEqual(len(data['relations']), 2)
        self.assertIn('不等于公司受损', data['notice'])
        self.assertIn('不等于价格或利润传导成立', data['notice'])
        graph = self.result('export', '--format', 'networkx')
        self.assertEqual(len(graph['nodes']), 3)
        self.assertEqual(len(graph['edges']), 3)
        self.assertTrue(graph['graph']['companies'])
        lines = self.cli('export', '--format', 'jsonl')
        self.assertEqual([record['subject'] for record in map(json.loads, lines.stdout.splitlines()) if record['type'] == 'edge'],
                         [e['from'] for e in self.edges])
        self.assertIn('不构成投资建议', lines.stderr)

    @unittest.skipUnless(importlib.util.find_spec('networkx'), 'networkx is not installed')
    def test_graphml_networkx(self):
        import networkx as nx
        output = self.cli('export', '--format', 'graphml')
        self.assertEqual(output.returncode, 0, output.stderr)
        path = self.temp / 'graph.graphml'
        path.write_text(output.stdout)
        graph = nx.read_graphml(path, force_multigraph=True)
        self.assertEqual(set(graph), {self.a, self.b, self.c})
        self.assertEqual(graph.number_of_edges(), 3)
        self.assertTrue(json.loads(graph.graph['companies_json']))
        self.assertEqual(json.loads(graph.nodes[self.a]['data_json']), self.config['nodes'][0])
        self.assertEqual(json.loads(next(iter(graph[self.a][self.b].values()))['data_json']), self.edges[0])

    def setup_supply_graph(self):
        d = dict(self.config['nodes'][2], id='demo.act.extra', name='extra', stage='mature')
        self.config['nodes'].append(d)
        self.config['nodes'][2]['stage'] = 'mature'
        self.save_config()
        def edge(a, b, relation, **extra):
            return {'from': a, 'to': b, 'relation': relation, 'confidence': 'low',
                    'facets': [], **extra}
        self.edges = [edge(self.a, self.b, 'feeds', evidence=['extracted/demo-alpha-vision.md']),
                      edge(self.b, self.a, 'uses'), edge(self.a, self.b, 'feeds', confidence_note='parallel'),
                      edge(self.b, self.c, 'processed_into'),
                      edge(self.a, d['id'], 'feeds'), edge(d['id'], self.c, 'feeds'),
                      edge(self.c, self.a, 'feeds'), edge(self.a, self.c, 'competes_with'),
                      edge(self.a, self.c, 'adjacent_to'),
                      edge(self.a, self.c, 'substitute_for', tipping_point='test')]
        self.edges_path.write_text(json.dumps({'edges': self.edges}))
        return d['id']

    def test_supply_shortest_paths_filter(self):
        d = self.setup_supply_graph()
        result = self.result('query', '--node', self.a, '--downstream', '--depth', '4', '--stage', 'mature')
        self.assertEqual({n['id'] for n in result['nodes']}, {self.b, self.c, d})
        self.assertEqual(len(result['relations']), 6)
        self.assertEqual([e['traversal_direction'] for e in result['relations'][:2]], ['forward', 'reverse'])
        self.assertTrue(all(e['relation'] in ('feeds', 'uses', 'processed_into') for e in result['relations']))
        self.assertEqual({n['distance'] for n in result['nodes'] if n['id'] == self.c}, {2})
        upstream = self.result('query', '--node', self.b, '--upstream')
        self.assertEqual({e['traversal_direction'] for e in upstream['relations']}, {'forward', 'reverse'})
        shock = self.result('simulate-shock', '--node', self.a, '--depth', '4')
        self.assertEqual(len(shock['relations']), 6)

    @unittest.skipUnless(importlib.util.find_spec('networkx'), 'networkx is not installed')
    def test_supply_exports(self):
        import networkx as nx
        self.setup_supply_graph()
        network = self.result('export', '--format', 'networkx')
        graph = nx.node_link_graph(network)
        self.assertEqual(graph.number_of_edges(), len(self.edges))
        self.assertEqual(len(graph[self.a][self.b]), 2)
        self.assertEqual([v['ontology_edge'] for v in graph[self.a][self.b].values()], [self.edges[0], self.edges[2]])
        self.assertEqual(graph.graph['companies'][0]['exposures'][0]['evidence'], ['extracted/demo-alpha-vision.md'])
        graphml = self.cli('export', '--format', 'graphml')
        path = self.temp / 'roundtrip.graphml'
        path.write_text(graphml.stdout)
        restored = nx.read_graphml(path, force_multigraph=True)
        self.assertEqual(restored.number_of_edges(), len(self.edges))
        self.assertEqual(len(restored[self.a][self.b]), 2)
        self.assertEqual([json.loads(v['data_json']) for v in restored[self.a][self.b].values()], [self.edges[0], self.edges[2]])
        self.assertEqual(json.loads(restored.graph['companies_json']), graph.graph['companies'])
        lines = [json.loads(line) for line in self.cli('export', '--format', 'jsonl').stdout.splitlines()]
        self.assertEqual([x['attributes'] for x in lines if x['type'] == 'edge'], self.edges)
        self.assertEqual([x['data'] for x in lines if x['type'] == 'company'], graph.graph['companies'])
        self.assertEqual([x['data'] for x in lines if x['type'] == 'node'], self.config['nodes'])
        self.assertNotIn(str(self.temp), json.dumps(network))
        self.assertNotIn(str(self.temp), graphml.stdout)
        self.assertNotIn(str(self.temp), json.dumps(lines))

    def test_export_path_heuristic(self):
        for text, rejected in [('材料/设备/工艺', False),
                               ('材料 /设备/工艺', False),
                               ('材料 与 设备 与 工艺', False),
                               ('来源 https://example.com/tmp/private-source', False),
                               ('路径/tmp/private-source', True),
                               ('材料/设备/工艺/tmp/private-source', True),
                               (r'UNC \\server\share\secret', True),
                               ('local /other/private-source', True),
                               (r'file C:\private\source', True)]:
            self.config['nodes'][0]['summary'] = text
            self.save_config()
            for format in ('networkx', 'graphml', 'jsonl'):
                with self.subTest(text=text, format=format):
                    result = self.cli('export', '--format', format)
                    if rejected:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(result.stdout, '')
                        self.assertNotIn(text, result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn('材料' if text.startswith('材料') else 'example.com', result.stdout)

    def test_query_theses(self):
        self.assertEqual(self.result('query', '--theses')['theses'], [])
        thesis = {'id': 'test-thesis', 'statement': '假说', 'critical_path': [self.a, self.c],
                  'key_drivers': ['driver'], 'falsification_triggers': ['trigger']}
        self.edges_path.write_text(json.dumps({'edges': []}))
        self.config['theses'] = [thesis]
        self.save_config()
        for options in [('--theses',), ('--theses', '--json'), ('--theses', '--node', self.a)]:
            result = self.result('query', *options)
            self.assertEqual(result['theses'], [thesis])
            self.assertIn('未经边连通和因果验证', result['critical_path_notice'])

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
