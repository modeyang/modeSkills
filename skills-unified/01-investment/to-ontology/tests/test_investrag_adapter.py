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
FIXTURE = ROOT / 'tests/fixtures/investrag-kb'
LEGACY_CARD = '900002_示例设备.md'
DUAL_CARD = '900001_示例材料.md'
EVIDENCE = '01_sources/extracted/2026-01-01_synthetic_ssb_extracted.md'


class InvestragAdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.kb = self.base / 'kb'
        shutil.copytree(FIXTURE, self.kb)

    def cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              text=True, capture_output=True)

    def build(self):
        out = self.kb / 'dist/graph.html'
        result = self.cli('build', self.kb, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)
        self.assertIsNotNone(match)
        assert match is not None
        graph = json.loads(match[1])
        return graph, text, out

    def card(self, name):
        return self.kb / '02_knowledge/companies' / name

    def edit_card(self, name, edit):
        path = self.card(name)
        parts = path.read_text().split('---', 2)
        company = yaml.safe_load(parts[1])
        edit(company)
        path.write_text('---\n' + yaml.safe_dump(company, allow_unicode=True, sort_keys=False) + '---' + parts[2])

    def test_build_reads_concept_node_tables(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config.pop('nodes')
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        concept = self.kb / config['paths']['concept']
        concept.write_text("""### 合成材料
| ID | 名称 | 上游 | 下游 | 卡点 | 标记 |
| --- | --- | --- | --- | --- | --- |
| `ssb.mat.powder` | 正极粉末 | 原料 | 电芯 | 粒度 | route:sulfide |
| `ssb.mat.sulfide` | 硫化物电解质 | 原料 | 电芯 | 稳定性 | route:sulfide |
| `ssb.equip.sinter` | 烧结设备 | 工具 | 电芯 | 温度 | — |
| `ssb.cell.stack` | 电芯叠片 | 材料 | 产品 | 阻抗 | route:oxide |
""")
        graph, _, _ = self.build()
        nodes = {node['id']: node for node in graph['nodes']}
        self.assertEqual(set(nodes), {'ssb.mat.powder', 'ssb.mat.sulfide',
                                      'ssb.equip.sinter', 'ssb.cell.stack'})
        self.assertEqual(nodes['ssb.mat.powder']['bottleneck'], '粒度')
        self.assertEqual(nodes['ssb.mat.powder']['facets'], ['route:sulfide'])

    def test_concept_table_expands_historical_grade_range(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config.pop('nodes')
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        concept = self.kb / config['paths']['concept']
        concept.write_text("""| ID | 名称 | 卡点 | 代际 |
| --- | --- | --- | --- |
| ssb.mat.powder | 正极粉末 | 粒度 | M8–M10:Q |
| ssb.mat.sulfide | 电解质 | 稳定性 | — |
| ssb.equip.sinter | 烧结 | 温度 | — |
| ssb.cell.stack | 叠片 | 阻抗 | — |
""")
        graph, _, _ = self.build()
        node = next(n for n in graph['nodes'] if n['id'] == 'ssb.mat.powder')
        self.assertEqual(node['grades'], ['M8', 'M9', 'M10:Q'])

    def test_concept_table_rejects_host_paths(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config.pop('nodes')
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        concept = self.kb / config['paths']['concept']
        concept.write_text("""| ID | 名称 | 术语来源 |
| --- | --- | --- |
| ssb.mat.powder | 粉末 | /Users/private/research.md |
""")
        out = self.kb / 'dist/graph.html'
        result = self.cli('build', self.kb, '--out', out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('summary', result.stderr)
        self.assertFalse(out.exists())

    def test_build_reads_selected_embedded_concept_edges(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config['edge_kind'] = 'synthetic-ontology-edges'
        config['paths'].pop('edges')
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        concept = self.kb / config['paths']['concept']
        concept.write_text(concept.read_text() + '\n```json\n' + json.dumps({
            '_kind': 'synthetic-ontology-edges',
            'edges': [{'from': 'ssb.mat.powder', 'to': 'ssb.cell.stack',
                       'relation': 'feeds', 'confidence': 'high', 'grades': ['G1'],
                       'source_refs': [EVIDENCE]}],
        }) + '\n```\n')
        graph, _, _ = self.build()
        self.assertEqual(len(graph['edges']), 1)
        self.assertEqual(graph['edges'][0]['from'], 'ssb.mat.powder')
        self.assertEqual(graph['edges'][0]['to'], 'ssb.cell.stack')
        self.assertEqual(graph['edges'][0]['grades'], ['G1'])
        self.assertEqual(graph['edges'][0]['source_refs'], [EVIDENCE])

    def test_heat_paths_are_rendered_with_safe_local_evidence_links(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config['heat_path_kind'] = 'synthetic-heat-paths'
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
        concept = self.kb / config['paths']['concept']
        concept.write_text(concept.read_text() + '\n```json\n' + json.dumps({
            '_kind': 'synthetic-heat-paths',
            'paths': [{'id': 'powder-to-cell', 'label': '合成材料至电芯',
                       'nodes': ['ssb.mat.powder', 'ssb.cell.stack'],
                       'route': 'route:sulfide', 'conditional': '合成示意，不代表普遍配置。',
                       'evidence': [EVIDENCE]}],
        }, ensure_ascii=False) + '\n```\n')
        graph, text, out = self.build()
        path = graph['heatPaths'][0]
        self.assertEqual(path['nodes'], ['ssb.mat.powder', 'ssb.cell.stack'])
        self.assertEqual(path['route'], 'route:sulfide')
        self.assertIn('合成材料至电芯', text)
        self.assertIn('facet-filters', text)
        self.assertTrue((out.parent / path['evidence'][0]).is_file())
        self.assertNotIn(str(self.base), text)

    def test_heat_paths_reject_traversal_evidence_before_writing(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config['heat_path_kind'] = 'synthetic-heat-paths'
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False))
        concept = self.kb / config['paths']['concept']
        rejected = ['/Users/private/research.md', '../outside.md', r'C:\private\secret.md']
        concept.write_text(concept.read_text() + '\n```json\n' + json.dumps({
            '_kind': 'synthetic-heat-paths',
            'paths': [{'label': 'Unsafe synthetic path',
                       'nodes': ['ssb.mat.powder', 'ssb.cell.stack'],
                       'evidence': rejected}],
        }) + '\n```\n')
        out = self.kb / 'dist/graph.html'
        result = self.cli('build', self.kb, '--out', out)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f'{concept.name}: heat_paths[0]: invalid or missing evidence', result.stderr)
        for ref in rejected:
            self.assertNotIn(ref, result.stderr)
            self.assertNotIn(repr(ref), result.stderr)
            self.assertNotIn(ref, result.stdout)
        self.assertFalse(out.exists())

    def test_embedded_edges_reject_host_paths_before_writing(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config['edge_kind'] = 'synthetic-ontology-edges'
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        concept = self.kb / config['paths']['concept']
        concept.write_text('```json\n' + json.dumps({
            '_kind': config['edge_kind'], 'edges': [{
                'from': 'ssb.mat.powder', 'to': 'ssb.cell.stack',
                'relation': 'feeds', 'confidence': 'high',
                'source_refs': ['/Users/private/research.md'],
            }],
        }) + '\n```\n')
        out = self.kb / 'dist/graph.html'
        result = self.cli('build', self.kb, '--out', out)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('source_refs', result.stderr)
        self.assertFalse(out.exists())

    def test_build_adapter_option_confirms_configured_adapter(self):
        result = self.cli('build', self.kb, '--adapter', 'investrag')
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.cli('build', self.kb, '--adapter', 'generic')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('adapter', result.stderr)

    def test_investrag_layout_build_keeps_direct_adjacent_grades_and_evidence(self):
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        graph, text, out = self.build()
        self.assertEqual({c['name'] for c in graph['companies']},
                         {'示例材料科技', '示例烧结设备', '示例回收'})
        exposures = [e for c in graph['companies'] for e in c['exposures']]
        self.assertEqual({e['role'] for e in exposures}, {'direct', 'adjacent'})
        self.assertTrue(all(e['node'] in {n['id'] for n in graph['nodes']} for e in exposures))
        # The directory-nested card and code-derived ticker/company_id are read.
        nested = next(c for c in graph['companies'] if c['name'] == '示例回收')
        self.assertEqual((nested['ticker'], nested['company_id']), ('900003.DEMO', 'demo-recycle'))
        legacy = next(c for c in graph['companies'] if c['name'] == '示例材料科技')
        self.assertEqual((legacy['ticker'], legacy['company_id']), ('900001.DEMO', '900001_示例材料'))
        self.assertEqual(legacy['chain_grade'], {'ssb.mat.powder': ['G1', 'G2']})
        # Structured evidence stays clickable: links resolve next to the built file.
        links = [link for e in exposures for link in e['evidence']]
        self.assertEqual(len(links), 3)
        for link in links:
            self.assertTrue((out.parent / link).is_file(), link)
        self.assertNotIn(str(self.base), text)

    def test_legacy_only_card_is_read_only_and_reported_unmigrated(self):
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.cli('coverage', self.kb, '--json')
        self.assertEqual(report.returncode, 0, report.stderr)
        manifest = json.loads(report.stdout)
        self.assertEqual(manifest['unmigratedCards'], ['900002_示例设备'])
        self.assertEqual(manifest['staleAssignments'], [])
        self.assertEqual(manifest['missingAssignments'], [])
        self.assertNotIn('ssb.equip.sinter', manifest['unmappedNodes'])
        graph, _, _ = self.build()
        legacy = next(c for c in graph['companies'] if c['name'] == '示例烧结设备')
        self.assertTrue(legacy['legacy_only'])
        self.assertEqual({(e['node'], e['role']) for e in legacy['exposures']},
                         {('ssb.equip.sinter', 'direct'), ('ssb.mat.sulfide', 'adjacent')})
        self.assertTrue(all(e['legacy'] and e['evidence'] == [] for e in legacy['exposures']))

    def test_direct_exposure_allows_undisclosed_revenue(self):
        self.edit_card(DUAL_CARD, lambda c: c['exposures'][0].update(revenue_disclosed='未披露'))
        result = self.cli('build', self.kb, '--adapter', 'investrag')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_card_cannot_forge_generated_legacy_exposure(self):
        def forge(company):
            company['legacy_only'] = True
            company['chain_nodes'] = []
            company['exposures'][0] = {'business_id': 'forged', 'node': 'ssb.mat.powder',
                                       'role': 'direct', 'facets': [], '_legacy_generated': True}
        self.edit_card(DUAL_CARD, forge)
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 1)
        self.assertIn('evidence', result.stderr)
        self.assertIn('chain_nodes', result.stderr)

    def test_dual_write_consistent_cards_pass_reconciliation(self):
        report = self.cli('coverage', self.kb, '--json')
        self.assertEqual(report.returncode, 0, report.stderr)
        manifest = json.loads(report.stdout)
        for key in ('staleAssignments', 'missingAssignments'):
            self.assertEqual(manifest[key], [], key)

    def test_dual_write_conflict_names_company_and_node(self):
        self.edit_card(DUAL_CARD, lambda c: c.update(chain_nodes=['ssb.mat.sulfide']))
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 1, result.stderr)
        for value in ('示例材料科技', 'ssb.mat.powder', 'chain_nodes'):
            self.assertIn(value, result.stderr)
        report = self.cli('coverage', self.kb, '--json')
        manifest = json.loads(report.stdout)
        self.assertIn('ssb.mat.sulfide', str(manifest['staleAssignments']))
        self.assertIn('ssb.mat.powder', str(manifest['missingAssignments']))
        out = self.kb / 'dist/graph.html'
        self.assertEqual(self.cli('build', self.kb, '--out', out).returncode, 1)
        self.assertFalse(out.exists())

    def test_legacy_grade_mismatch_and_bad_evidence_are_named(self):
        self.edit_card(LEGACY_CARD, lambda c: c.update(chain_grade={'ssb.cell.stack': ['G1']}))
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 1, result.stderr)
        for value in ('示例烧结设备', 'ssb.cell.stack', 'chain_grade'):
            self.assertIn(value, result.stderr)
        for edit in (lambda c: c.update(chain_grade={'ssb.unknown.node': ['G1']}),
                     lambda c: c.update(chain_grade={'ssb.equip.sinter': 'G1'})):
            with self.subTest(edit=edit):
                shutil.rmtree(self.kb)
                shutil.copytree(FIXTURE, self.kb)
                self.edit_card(LEGACY_CARD, edit)
                result = self.cli('validate', self.kb)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('chain_grade', result.stderr)
        shutil.rmtree(self.kb)
        shutil.copytree(FIXTURE, self.kb)
        self.edit_card(DUAL_CARD, lambda c: c['exposures'][0].update(evidence=['../outside.md']))
        result = self.cli('validate', self.kb)
        self.assertEqual(result.returncode, 1, result.stderr)
        for value in ('示例材料科技', '../outside.md', 'evidence'):
            self.assertIn(value, result.stderr)

    def test_investrag_paths_are_required_and_share_one_entry(self):
        config_path = self.kb / 'ontology.yaml'
        original = yaml.safe_load(config_path.read_text())
        for edit, expected in [
            (lambda d: d['paths'].pop('source_index'), 'paths.source_index'),
            (lambda d: d['paths'].update(concepts='02_knowledge/missing'), 'paths.concepts'),
            (lambda d: d.update(adapter='other'), 'adapter'),
            (lambda d: d.update(adapter='generic'), 'exposures'),
        ]:
            with self.subTest(expected=expected):
                config = yaml.safe_load(yaml.safe_dump(original))
                edit(config)
                config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
                result = self.cli('validate', self.kb)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(expected, result.stderr)
        config_path.write_text(yaml.safe_dump(original, allow_unicode=True))
        self.assertEqual(self.cli('validate', self.kb).returncode, 0)
        self.assertEqual(self.cli('coverage', self.kb).returncode, 0)
        self.assertEqual(self.cli('build', self.kb).returncode, 0)


if __name__ == '__main__':
    unittest.main()
