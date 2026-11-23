import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'examples/high-speed-interconnect'
SEGMENTS = ['materials', 'tooling', 'components', 'subsystems', 'applications']
SUBSTITUTE = {'from': 'interconnect.components.flyover_cable',
              'to': 'interconnect.components.backplane_connector'}
COVERAGE_KEYS = {'unmappedNodes', 'externalUnmappedNodes', 'unresolved', 'staleAssignments',
                 'missingAssignments', 'invalidEvidence', 'unmigratedCards',
                 'unquantifiedExposures', 'missingEvidence', 'missingTippingPoints', 'errors'}


def endpoints(edge):
    return {key: edge[key] for key in ('from', 'to')}


class HighSpeedInterconnectExampleTest(unittest.TestCase):
    """The second real-topic example must stay a real, explicitly unverified sketch."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.example = self.base / 'high-speed-interconnect'
        shutil.copytree(EXAMPLE, self.example, ignore=shutil.ignore_patterns('dist'))

    def config(self):
        return yaml.safe_load((EXAMPLE / 'ontology.yaml').read_text(encoding='utf-8'))

    def edges(self):
        return json.loads((EXAMPLE / 'edges.json').read_text(encoding='utf-8'))['edges']

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              text=True, capture_output=True)

    def test_config_declares_competing_granularity_and_orthogonal_facets(self):
        config = self.config()
        self.assertEqual(config['adapter'], 'generic')
        self.assertEqual([s['id'] for s in config['segments']], SEGMENTS)
        self.assertEqual(len(config['nodes']), 18)
        # Node ids carry root + segment, so lanes cannot silently disagree with names.
        for node in config['nodes']:
            self.assertEqual(node['id'].split('.')[1], node['segment'])
            self.assertTrue(node['id'].startswith('interconnect.'))
            self.assertNotIn('壁垒', node['bottleneck'])
        # Facet families stay orthogonal: form / arch / rate / medium.
        families = {facet['id'].split(':')[0] for facet in config['facets']}
        self.assertEqual(families, {'form', 'arch', 'rate', 'medium'})
        declared = {facet['id'] for facet in config['facets']}
        for node in config['nodes']:
            self.assertTrue(set(node['facets']) <= declared)
            self.assertTrue(any(facet.startswith('form:') for facet in node['facets']))

    def test_edges_stay_unverified_and_keep_one_visible_substitution_gap(self):
        edges = self.edges()
        self.assertEqual(len(edges), 18)
        self.assertEqual({edge['confidence'] for edge in edges}, {'low'})
        self.assertTrue(all('evidence' not in edge for edge in edges))
        substitutes = [edge for edge in edges if edge['relation'] == 'substitute_for']
        self.assertEqual([endpoints(edge) for edge in substitutes], [SUBSTITUTE])
        self.assertTrue(all('tipping_point' not in edge for edge in substitutes))
        # No isolated nodes: an unconnected node makes coverage look complete while leaking.
        connected = {edge['from'] for edge in edges} | {edge['to'] for edge in edges}
        self.assertEqual({node['id'] for node in self.config()['nodes']} - connected, set())
        # processed_into is reserved for real material conversion, not process order.
        self.assertEqual({(e['from'], e['to']) for e in edges if e['relation'] == 'processed_into'}, {
            ('interconnect.materials.copper_alloy', 'interconnect.components.contact_terminal'),
            ('interconnect.materials.plating_chemistry', 'interconnect.components.contact_terminal'),
            ('interconnect.materials.dielectric_resin', 'interconnect.components.backplane_connector'),
            ('interconnect.components.contact_terminal', 'interconnect.components.backplane_connector'),
            ('interconnect.components.contact_terminal', 'interconnect.components.io_cage'),
        })

    def test_example_has_no_company_mapping_and_states_source_gaps(self):
        self.assertEqual(list((EXAMPLE / 'companies').glob('*.md')), [])
        for name in ('sources/README.md', 'extracted/README.md'):
            self.assertIn('不是证据', (EXAMPLE / name).read_text(encoding='utf-8'))
        concept = (EXAMPLE / 'concept.md').read_text(encoding='utf-8')
        self.assertIn('来源缺失', concept)
        self.assertIn('未核验', concept)
        self.assertIn('公司候选发现队列', concept)
        self.assertIn('仅名单', concept)
        self.assertIn('688629', concept)
        queue = concept.split('## 公司候选发现队列', 1)[1]
        self.assertIn('不代表已核验归属', queue)
        self.assertIn('不能当作推荐清单', queue)

    def test_validate_and_coverage_report_the_declared_gaps(self):
        result = self.run_cli('validate', self.example)
        self.assertEqual(result.returncode, 0, result.stderr)
        coverage = self.run_cli('coverage', self.example, '--json')
        self.assertEqual(coverage.returncode, 0, coverage.stderr)
        manifest = json.loads(coverage.stdout)
        self.assertEqual(manifest['unmappedNodes'], [node['id'] for node in self.config()['nodes']])
        self.assertEqual(manifest['unresolved'] + manifest['invalidEvidence'] + manifest['errors'], [])
        self.assertEqual(set(manifest), COVERAGE_KEYS)
        self.assertEqual(manifest['missingEvidence']['nodeCount'], 18)
        self.assertEqual(manifest['missingEvidence']['edgeCount'], 18)
        # The substitution gap must be reported by index, not silently dropped.
        gap = manifest['missingTippingPoints']
        self.assertEqual(len(gap), 1)
        self.assertEqual(endpoints(gap[0]), SUBSTITUTE)
        self.assertEqual(gap[0]['index'],
                         [i for i, edge in enumerate(self.edges()) if edge['relation'] == 'substitute_for'][0])

    def test_build_output_is_offline_safe_and_marks_the_sketch(self):
        result = self.run_cli('build', self.example)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (self.example / 'dist/index.html').read_text(encoding='utf-8')
        self.assertIn('未核验结构草图', text)
        self.assertIn('替代临界条件未知', text)
        self.assertEqual(text.count('class="edge confidence-low"'), 18)
        self.assertIn('虚线为低置信度', text)
        self.assertIn('不构成投资建议', text)
        self.assertNotRegex(text, r'<script[^>]+src=|<link[^>]+href=|https?://')
        self.assertIsNone(re.search(r'/Us[e]rs/|/ho[m]e/|/tm[p]/|/var/folders/', text))
        match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)
        self.assertIsNotNone(match)
        assert match is not None
        payload = match[1]
        graph = json.loads(payload)
        self.assertEqual(len(graph['nodes']), 18)
        self.assertEqual(len(graph['edges']), 18)
        self.assertEqual(graph['companies'], [])
        self.assertNotIn('<', payload)


if __name__ == '__main__':
    unittest.main()
