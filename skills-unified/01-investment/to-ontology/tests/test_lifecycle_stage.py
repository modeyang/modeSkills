"""CLI behaviour for optional lifecycle stage, substitute tipping point and global twin fields."""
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
DEMO = ROOT / 'examples/demo-ontology'
SUBSTITUTE = {'from': 'demo.sense.vision', 'to': 'demo.compute.controller',
              'relation': 'substitute_for', 'confidence': 'low', 'facets': [],
              'tipping_point': '单位成本降至控制器方案的 80% 或良率稳定在 90% 以上'}


def graph_payload(text):
    match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)
    assert match is not None
    return json.loads(match[1])


def chrome_path():
    chrome = shutil.which('chromium') or shutil.which('google-chrome')
    mac_chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    return chrome or (str(mac_chrome) if mac_chrome.exists() else None)


class LifecycleStageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo'
        shutil.copytree(DEMO, self.demo)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              text=True, capture_output=True)

    def edit_config(self, edit):
        path = self.demo / 'ontology.yaml'
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        edit(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')

    def edit_edges(self, edit):
        path = self.demo / 'edges.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        edit(data)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def edit_card(self, edit):
        path = self.demo / 'companies/alpha.md'
        parts = path.read_text(encoding='utf-8').split('---', 2)
        company = yaml.safe_load(parts[1])
        edit(company)
        path.write_text('---\n' + yaml.safe_dump(company, allow_unicode=True, sort_keys=False) + '---' + parts[2],
                        encoding='utf-8')

    def add_lifecycle_data(self):
        self.edit_config(lambda d: d['nodes'][0].update(stage='0_to_1', global_benchmark='海外示例感知实验室'))
        self.edit_config(lambda d: d['nodes'][1].update(stage='1_to_10'))
        self.edit_edges(lambda d: d['edges'].append(dict(SUBSTITUTE)))

        def align(company):
            company['exposures'][0]['global_alignment'] = 'domestic_substitution'
            company['exposures'][1]['global_alignment'] = 'global_supply_chain'
        self.edit_card(align)

    def build(self):
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def test_absent_fields_stay_unknown_without_fabricated_values(self):
        out = self.build()
        text = out.read_text(encoding='utf-8')
        graph = graph_payload(text)
        for node in graph['nodes']:
            self.assertNotIn('stage', node)
            self.assertNotIn('global_benchmark', node)
        for exposure in (e for company in graph['companies'] for e in company['exposures']):
            self.assertNotIn('global_alignment', exposure)
        # No default stage such as mature is invented anywhere in the payload.
        self.assertNotIn('"stage":', text)
        self.assertNotIn('"global_alignment":', text)
        self.assertTrue(all('stage' not in node for node in graph['nodes']))
        # Stage filtering still works: undeclared stages are their own visible category.
        self.assertIn('id="stage-filters"', text)
        self.assertIn('阶段未知', text)

    def test_legal_values_flow_into_build_payload(self):
        self.add_lifecycle_data()
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)
        graph = graph_payload(self.build().read_text(encoding='utf-8'))
        stages = {node['id']: node.get('stage') for node in graph['nodes']}
        self.assertEqual(stages, {'demo.sense.vision': '0_to_1',
                                  'demo.compute.controller': '1_to_10',
                                  'demo.act.motion': None})
        self.assertEqual({node['id']: node.get('global_benchmark') for node in graph['nodes']},
                         {'demo.sense.vision': '海外示例感知实验室',
                          'demo.compute.controller': None,
                          'demo.act.motion': None})
        substitute = [edge for edge in graph['edges'] if edge['relation'] == 'substitute_for']
        self.assertEqual(len(substitute), 1)
        self.assertEqual(substitute[0]['tipping_point'], SUBSTITUTE['tipping_point'])
        alignments = {exposure['business_id']: exposure.get('global_alignment')
                      for company in graph['companies'] for exposure in company['exposures']}
        self.assertEqual(alignments, {'demo-vision-module': 'domestic_substitution',
                                      'demo-controller-service': 'global_supply_chain',
                                      'demo-vision-integration': None})

    def test_all_stage_values_are_accepted(self):
        for value in ('R&D', '0_to_1', '1_to_10', 'mature', 'declining'):
            with self.subTest(stage=value):
                self.edit_config(lambda d, value=value: d['nodes'][0].update(stage=value))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 0, result.stderr)
                graph = graph_payload(self.build().read_text(encoding='utf-8'))
                self.assertEqual(graph['nodes'][0]['stage'], value)

    def test_invalid_stage_names_the_node(self):
        for value in ('growth', 'mature_ish', 3, ['0_to_1'], None):
            with self.subTest(stage=value):
                self.edit_config(lambda d, value=value: d['nodes'][0].update(stage=value))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                for expected in ('demo.sense.vision', 'stage', '0_to_1'):
                    self.assertIn(expected, result.stderr)
                out = self.demo / 'dist/invalid.html'
                self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 1)
                self.assertFalse(out.exists())

    def test_non_substitute_edges_need_no_tipping_point(self):
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)
        graph = graph_payload(self.build().read_text(encoding='utf-8'))
        self.assertEqual({edge['relation'] for edge in graph['edges']}, {'feeds'})
        self.assertTrue(all('tipping_point' not in edge for edge in graph['edges']))

    def test_unknown_tipping_point_warns_without_blocking_build(self):
        for present in (False, True):
            with self.subTest(present=present):
                edge = dict(SUBSTITUTE)
                if present:
                    edge['tipping_point'] = None
                else:
                    edge.pop('tipping_point')
                self.edit_edges(lambda d: d.update(edges=d['edges'][:2] + [edge]))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 0, result.stderr)
                for expected in ('Warning', 'edges[2]', 'tipping_point', edge['from'], edge['to']):
                    self.assertIn(expected, result.stderr)
                result = self.run_cli('coverage', self.demo, '--json')
                self.assertEqual(result.returncode, 0, result.stderr)
                manifest = json.loads(result.stdout)
                self.assertEqual(manifest['missingTippingPoints'],
                                 [{'index': 2, 'from': edge['from'], 'to': edge['to']}])
                self.assertEqual(manifest['missingEvidence']['edgeCount'], 3)
                out = self.demo / 'dist/graph.html'
                result = self.run_cli('build', self.demo, '--out', out)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('tipping_point unknown', result.stderr)
                text = out.read_text(encoding='utf-8')
                warning = text.split('id="coverage-warning"', 1)[1].split('</p>', 1)[0]
                for expected in ('edges[2]', edge['from'], edge['to'], '替代临界条件未知'):
                    self.assertIn(expected, warning)
                self.assertEqual(graph_payload(text)['edges'][2], edge)

    def test_invalid_tipping_point_names_edge(self):
        for value in ('', '   ', 42, False, [], {}):
            with self.subTest(tipping_point=value):
                edge = dict(SUBSTITUTE, tipping_point=value)
                self.edit_edges(lambda d: d.update(edges=d['edges'][:2] + [edge]))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                for expected in ('edges[2]', 'substitute_for', 'tipping_point',
                                 'demo.sense.vision', 'demo.compute.controller'):
                    self.assertIn(expected, result.stderr)
                out = self.demo / 'dist/invalid.html'
                self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 1)
                self.assertFalse(out.exists())

    def test_invalid_global_alignment_names_the_exposure(self):
        self.add_lifecycle_data()
        self.edit_card(lambda company: company['exposures'][0].update(global_alignment='foreign_supply_chain'))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1, result.stdout)
        for expected in ('示例感知科技', 'demo.sense.vision', 'demo-vision-module',
                         'global_alignment', 'foreign_supply_chain'):
            self.assertIn(expected, result.stderr)
        out = self.demo / 'dist/invalid.html'
        self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 1)
        self.assertFalse(out.exists())

    def test_invalid_benchmark_names_the_node(self):
        for value in ('', '  ', 4, None):
            with self.subTest(benchmark=value):
                self.edit_config(lambda d, value=value: d['nodes'][0].update(global_benchmark=value))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('demo.sense.vision.global_benchmark', result.stderr)

    def test_viewer_exposes_stage_tipping_point_and_global_anchor(self):
        self.add_lifecycle_data()
        text = self.build().read_text(encoding='utf-8')
        for item in ('id="search"', 'id="segment-filters"', 'id="relation-filters"',
                     'id="stage-filters"', 'id="stage-filters" aria-label="阶段筛选"',
                     '替代临界条件', '全球锚点', '全球对齐', '阶段未知'):
            self.assertIn(item, text)
        script = (ROOT / 'assets/explorer.js').read_text(encoding='utf-8')
        for item in ('stageButtons', "stage === 'unknown' ? !node.stage", '替代临界条件',
                     '生命周期阶段', '全球锚点', '全球对齐', 'stageLabels', 'alignmentLabels'):
            self.assertIn(item, script)
        self.assertIn('column.style.display = visible.has(column.dataset.companiesFor)', script)
        self.assertIn("label: relationText(id)", script)

    def test_browser_stage_filter_and_details(self):
        chrome = chrome_path()
        if not chrome:
            self.skipTest('Chromium unavailable; run browser assertions in a browser')
        self.add_lifecycle_data()
        out = self.build()
        assertions = (ROOT / 'tests/browser-lifecycle.js').read_text(encoding='utf-8')
        text = out.read_text(encoding='utf-8').replace(
            '<head>',
            "<head><script>window.testErrors=[];window.addEventListener('error',e=>testErrors.push(e.message));"
            "window.addEventListener('unhandledrejection',e=>testErrors.push(String(e.reason)))</script>")
        out.write_text(text.replace('</body>', f'<script>{assertions}</script></body>'), encoding='utf-8')
        wrapper = self.demo / 'dist/wrapper.html'
        wrapper.write_text('<!doctype html><iframe width=390 height=900 src="graph.html#node=demo.sense.vision"></iframe>'
                           '<script>setTimeout(() => document.body.dataset.testResult = '
                           "document.querySelector('iframe').contentDocument.body.dataset.testResult || 'TIMEOUT', 2000)</script>",
                           encoding='utf-8')
        result = subprocess.run(
            [chrome, '--headless', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
             '--hide-scrollbars', '--allow-file-access-from-files', '--window-size=390,900',
             '--virtual-time-budget=3000', '--dump-dom', wrapper.as_uri()],
            text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('data-test-result="PASS"', result.stdout)


if __name__ == '__main__':
    unittest.main()
