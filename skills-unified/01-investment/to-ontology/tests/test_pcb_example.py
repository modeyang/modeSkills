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
PCB = ROOT / 'examples/pcb-industry'


class PcbIndustryExampleTest(unittest.TestCase):
    """The real-topic example must stay real in content but explicitly unverified."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.pcb = self.base / 'pcb-industry'
        shutil.copytree(PCB, self.pcb, ignore=shutil.ignore_patterns('dist'))

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              text=True, capture_output=True)

    def test_example_is_real_topic_but_unverified(self):
        config = yaml.safe_load((PCB / 'ontology.yaml').read_text(encoding='utf-8'))
        self.assertEqual(config['adapter'], 'generic')
        self.assertEqual([s['id'] for s in config['segments']],
                         ['materials', 'fabrication', 'assembly', 'applications'])
        self.assertEqual(len(config['nodes']), 20)
        self.assertEqual(list((PCB / 'companies').glob('*.md')), [])
        self.assertIn('不是证据', (PCB / 'sources/README.md').read_text(encoding='utf-8'))
        edges = json.loads((PCB / 'edges.json').read_text(encoding='utf-8'))['edges']
        self.assertEqual(len(edges), 17)
        self.assertTrue(all('tipping_point' not in e for e in edges if e['relation'] == 'substitute_for'))
        self.assertEqual({edge['confidence'] for edge in edges}, {'low'})
        # Only real material conversion stays processed_into; process order is feeds.
        self.assertEqual({(e['from'], e['to']) for e in edges if e['relation'] == 'processed_into'},
                         {('pcb.fabrication.inner_layer', 'pcb.fabrication.lamination')})
        self.assertFalse([e for e in edges if e['to'] == 'pcb.assembly.functional_test'
                          and e['from'].startswith('pcb.applications.')])
        config_text = (PCB / 'concept.md').read_text(encoding='utf-8')
        self.assertIn('来源缺失', config_text)
        self.assertIn('未核验', config_text)

        result = self.run_cli('validate', self.pcb)
        self.assertEqual(result.returncode, 0, result.stderr)
        coverage = self.run_cli('coverage', self.pcb, '--json')
        self.assertEqual(coverage.returncode, 0, coverage.stderr)
        manifest = json.loads(coverage.stdout)
        self.assertEqual(manifest['unmappedNodes'], [node['id'] for node in config['nodes']])
        self.assertEqual(manifest['unresolved'] + manifest['invalidEvidence'] + manifest['errors'], [])
        self.assertEqual(manifest['missingEvidence']['nodeCount'], len(config['nodes']))
        self.assertEqual(manifest['missingEvidence']['edgeCount'], len(edges))
        self.assertEqual(manifest['missingTippingPoints'], [{'index': 15, 'from': 'pcb.fabrication.laser_drilling',
                                                            'to': 'pcb.fabrication.mechanical_drilling'}])

        result = self.run_cli('build', self.pcb)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = (self.pcb / 'dist/index.html').read_text(encoding='utf-8')
        self.assertIn('未核验结构草图', text)
        self.assertIn('替代临界条件未知', text)
        self.assertEqual(text.count('class="edge confidence-low"'), len(edges))
        self.assertIn('虚线为低置信度', text)
        self.assertNotRegex(text, r'<script[^>]+src=|<link[^>]+href=|https?://')
        self.assertIsNone(re.search(r'/Us[e]rs/|/ho[m]e/|/tm[p]/|/var/folders/', text))
        self.assertIn('不构成投资建议', text)


if __name__ == '__main__':
    unittest.main()
