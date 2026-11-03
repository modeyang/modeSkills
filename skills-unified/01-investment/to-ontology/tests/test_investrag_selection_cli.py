"""Company selection regressions, exercised through the public CLI."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class CompanySelectionTest(unittest.TestCase):
    def setUp(self):
        self.kb = Path(tempfile.mkdtemp(prefix='ontology-selection-')) / 'kb'
        shutil.copytree(ROOT / 'tests/fixtures/investrag-kb', self.kb)
        self.cards = self.kb / '02_knowledge/companies'

    def cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=ROOT, text=True, capture_output=True)

    def test_unrelated_cards_and_other_industries_do_not_break_build(self):
        (self.cards / 'unrelated.md').write_text('---\nname: unrelated\nchain_nodes: [other.foo.bar]\n---\n', encoding='utf-8')
        card = self.cards / '900001_示例材料.md'
        parts = card.read_text().split('---', 2)
        data = yaml.safe_load(parts[1])
        data['chain_nodes'].append('other.foo.bar')
        data['chain_grade']['other.foo.bar'] = ['other:grade']
        data['exposures'].append(dict(data['exposures'][0], node='other.foo.bar', business_id='other'))
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = (self.kb / 'dist/index.html').read_text()
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        assert match is not None
        graph = json.loads(match[1])
        self.assertNotIn('other.foo.bar', json.dumps(graph))

    def test_notes_and_company_cards_without_frontmatter(self):
        note = self.cards / 'research-notes.md'
        note.write_text('# Research notes\nOrdinary notes without frontmatter.\n')
        for command in ('validate', 'coverage', 'build'):
            result = self.cli(command, self.kb)
            self.assertEqual(result.returncode, 0, result.stderr)
        out = self.kb / 'dist/index.html'
        original = out.read_text()
        for name, content in (('900099_Broken.md', '# missing frontmatter'),
                              ('company_broken.md', '# missing frontmatter'),
                              ('semantic.md', 'company_id: missing-frontmatter')):
            card = self.cards / name
            card.write_text(content)
            result = self.cli('build', self.kb)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('expected YAML frontmatter', result.stderr)
            self.assertEqual(out.read_text(), original)
            card.write_text('---\nname: Unmapped\nchain_nodes: []\n---\n')
        for frontmatter in ('[]', 'null', 'plain text'):
            note.write_text(f'---\n{frontmatter}\n---\n')
            result = self.cli('build', self.kb)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('expected YAML frontmatter mapping', result.stderr)

    def test_other_industry_invalid_evidence_does_not_block_selected_graph(self):
        card = self.cards / '900001_示例材料.md'
        parts = card.read_text().split('---', 2)
        data = yaml.safe_load(parts[1])
        data['exposures'].append({'node': 'other.foo.bar', 'business_id': 'other',
                                  'role': 'direct', 'evidence': ['missing.md']})
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        for command in ('validate', 'coverage', 'build'):
            result = self.cli(command, self.kb)
            self.assertEqual(result.returncode, 0, result.stderr)
        html = (self.kb / 'dist/index.html').read_text()
        self.assertNotIn('other.foo.bar', html)
        data['exposures'][0]['evidence'] = ['missing.md']
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        for command in ('validate', 'coverage', 'build'):
            result = self.cli(command, self.kb)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('.evidence:', result.stdout + result.stderr)
        self.assertEqual((self.kb / 'dist/index.html').read_text(), html)

    def test_nul_evidence_is_redacted_and_does_not_traceback(self):
        card = self.cards / '900001_示例材料.md'
        parts = card.read_text().split('---', 2)
        data = yaml.safe_load(parts[1])
        marker = 'private-marker\x00hidden.md'
        data['exposures'][0]['evidence'] = [marker]
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        for command in ('validate', 'coverage', 'build'):
            result = self.cli(command, self.kb)
            output = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('.evidence: invalid or missing', output)
            self.assertNotIn('private-marker', output)
            self.assertNotIn('Traceback', output)

    def test_nul_heat_path_evidence_is_redacted(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config['heat_path_kind'] = 'test-heat'
        config_path.write_text(yaml.safe_dump(config))
        concept = self.kb / config['paths']['concept']
        block = {'_kind': 'test-heat', 'paths': [{'label': 'test',
                 'nodes': ['ssb.mat.powder', 'ssb.cell.stack'],
                 'evidence': ['private-marker\x00secret.md']}]}
        concept.write_text(concept.read_text() + '\n```json\n' + json.dumps(block) + '\n```\n')
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('invalid or missing evidence', result.stderr)
        self.assertNotIn('private-marker', result.stdout + result.stderr)
        self.assertNotIn('Traceback', result.stdout + result.stderr)

    def test_nul_config_path_is_a_validation_error(self):
        config_path = self.kb / 'ontology.yaml'
        config = yaml.safe_load(config_path.read_text())
        config['paths']['companies'] = 'companies\x00secret'
        config_path.write_text(yaml.safe_dump(config, allow_unicode=True))
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('paths.companies', result.stderr)
        self.assertNotIn('Traceback', result.stdout + result.stderr)

    def test_fenced_company_example_in_a_note_is_not_a_card(self):
        note = self.cards / 'research-notes.md'
        note.write_text('# Notes\n```yaml\ncompany_id: 600000\nexposures: []\n```\n')
        for command in ('validate', 'coverage', 'build'):
            result = self.cli(command, self.kb)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_unclosed_relevant_frontmatter_fails_without_artifact(self):
        card = self.cards / '900002_示例设备.md'
        card.write_text('---\nname: 未完成卡片\n', encoding='utf-8')
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(card.name, result.stderr)
        self.assertIn('missing closing YAML frontmatter delimiter', result.stderr)
        self.assertFalse((self.kb / 'dist/index.html').exists())

    def test_malformed_exposure_cannot_hide_a_card(self):
        card = self.cards / 'malformed.md'
        out = self.kb / 'dist/index.html'
        out.parent.mkdir(exist_ok=True)
        out.write_text('existing artifact', encoding='utf-8')
        for field in ('exposures', 'chain_exposures'):
            for value in ({'node': 'ssb.mat.powder'}, [{'role': 'direct'}], ['ssb.mat.powder'], None):
                with self.subTest(field=field, value=value):
                    card.write_text('---\n' + yaml.safe_dump({'name': 'Synthetic', field: value}) + '---\n')
                    for command in ('validate', 'build'):
                        result = self.cli(command, self.kb)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(card.name, result.stderr)
                        self.assertIn(field, result.stderr)
                        self.assertEqual(out.read_text(), 'existing artifact')

    def test_malformed_legacy_mappings_cannot_hide_a_card(self):
        card = self.cards / 'malformed.md'
        out = self.kb / 'dist/index.html'
        out.parent.mkdir(exist_ok=True)
        out.write_text('existing artifact', encoding='utf-8')
        cases = {
            'chain_nodes': [[{'node': 'ssb.mat.powder'}], 'ssb.mat.powder', None,
                            ['other.foo.bar', {'node': 'ssb.mat.powder'}], ['']],
            'chain_adjacent': [[{'node': 'ssb.mat.powder'}], 'ssb.mat.powder', None,
                               ['other.foo.bar', {'node': 'ssb.mat.powder'}], ['']],
            'chain_grade': [[{'node': 'ssb.mat.powder'}], {'ssb.mat.powder': 'G1'},
                            {42: ['G1']}, {'other.foo.bar': []}],
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    card.write_text('---\n' + yaml.safe_dump({'name': 'Synthetic', field: value}) + '---\n')
                    for command in ('validate', 'build'):
                        result = self.cli(command, self.kb)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(card.name, result.stderr)
                        self.assertIn(field, result.stderr)
                        self.assertEqual(out.read_text(), 'existing artifact')

    def test_grade_only_card_is_validated(self):
        card = self.cards / 'grade-only.md'
        card.write_text('---\nname: Grade only\nchain_grade:\n  ssb.mat.powder: [G1]\n---\n')
        for command in ('validate', 'build', 'coverage'):
            result = self.cli(command, self.kb)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('not declared in chain_nodes, chain_adjacent, or exposures', result.stdout + result.stderr)
        self.assertFalse((self.kb / 'dist/index.html').exists())

    def test_unmapped_card_is_audited_and_warns_on_graph(self):
        card = self.cards / 'unmapped.md'
        card.write_text('---\nname: Unknown industry\nchain_nodes: []\n---\n')
        result = self.cli('coverage', self.kb, '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['unmappedCards'], [card.name])
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = (self.kb / 'dist/index.html').read_text()
        self.assertIn('行业未确定的未映射公司卡：unmapped.md', html)

    def test_yaml_errors_do_not_echo_private_source_lines(self):
        card = self.cards / 'broken.md'
        private_path = '/Users/private/research.md'
        card.write_text(f'---\nname: [ssb.mat.powder, {private_path}\n---\n')
        for command in ('validate', 'build', 'coverage'):
            result = self.cli(command, self.kb)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('invalid YAML', result.stdout + result.stderr)
            self.assertNotIn(private_path, result.stdout + result.stderr)
        card.unlink()
        (self.kb / 'ontology.yaml').write_text(f'title: [{private_path}\n')
        result = self.cli('validate', self.kb)
        self.assertIn('invalid YAML', result.stderr)
        self.assertNotIn(private_path, result.stderr)

    def test_multiple_businesses_keep_one_legacy_mapping_and_validate_each_evidence(self):
        card = self.cards / '900001_示例材料.md'
        parts = card.read_text().split('---', 2)
        data = yaml.safe_load(parts[1])
        duplicate = dict(data['exposures'][0], business_id='second-business')
        data['exposures'].append(duplicate)
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        html = (self.kb / 'dist/index.html').read_text()
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', html, re.S)
        assert match is not None
        company = next(c for c in json.loads(match[1])['companies'] if c['name'] == data['name'])
        businesses = [e for e in company['exposures'] if e['node'] == 'ssb.mat.powder']
        self.assertEqual({e['business_id'] for e in businesses}, {'powder-business', 'second-business'})
        self.assertEqual(data['chain_nodes'], ['ssb.mat.powder'])

        duplicate['evidence'] = ['01_sources/extracted/missing.md']
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('second-business', result.stderr)
        self.assertIn('evidence', result.stderr)
        self.assertEqual((self.kb / 'dist/index.html').read_text(), html)

    def test_unknown_node_in_selected_industry_is_reported(self):
        card = self.cards / '900002_示例设备.md'
        card.write_text(card.read_text().replace('ssb.equip.sinter', 'ssb.equip.unknown'))
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ssb.equip.unknown', result.stderr)
        self.assertFalse((self.kb / 'dist/index.html').exists())

class EdgeCompatibilityTest(CompanySelectionTest):
    def setUp(self):
        super().setUp()
        self.config_path = self.kb / 'ontology.yaml'
        self.config = yaml.safe_load(self.config_path.read_text())
        self.config['edge_kind'] = 'test-edges'
        self.concept = self.kb / self.config['paths']['concept']

    def save(self):
        self.config_path.write_text(yaml.safe_dump(self.config, allow_unicode=True))

    def block(self, edges):
        return '\n```json\n' + json.dumps({'_kind': 'test-edges', 'edges': edges}) + '\n```\n'

    def test_legacy_edge_defaults_and_first_matching_block(self):
        self.save()
        edge = {'from': 'ssb.mat.powder', 'to': 'ssb.cell.stack'}
        self.concept.write_text(self.concept.read_text() + self.block([edge]) + self.block([]))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        self.assertIsNotNone(match)
        assert match is not None
        graph = json.loads(match[1])
        self.assertEqual((graph['edges'][0]['relation'], graph['edges'][0]['confidence']), ('feeds', 'low'))

    def test_optional_missing_block(self):
        self.config['allow_missing_edges'] = True
        self.save()
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_optional_malformed_edge_block_fails_without_artifact(self):
        self.config['allow_missing_edges'] = True
        self.save()
        self.concept.write_text(self.concept.read_text() + '\n```json\n{"edges": [}\n```\n')
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('malformed JSON block', result.stderr)
        self.assertFalse((self.kb / 'dist/index.html').exists())

    def test_optional_unclosed_json_block_fails_without_artifact(self):
        self.config['allow_missing_edges'] = True
        self.save()
        self.concept.write_text(self.concept.read_text() + '\n```json\n{"_kind": "test-edges", "edges": []}')
        result = self.cli('build', self.kb)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unclosed JSON block', result.stderr)
        self.assertFalse((self.kb / 'dist/index.html').exists())

    def test_invalid_edge_kind_and_present_unsafe_edge_path(self):
        for value in ('', False, 0):
            with self.subTest(value=value):
                self.config['edge_kind'] = value
                self.save()
                result = self.cli('validate', self.kb)
                self.assertIn('edge_kind', result.stderr)
        self.config['edge_kind'] = 'test-edges'
        self.config['paths']['edges'] = '../escape.json'
        self.save()
        self.assertIn('paths.edges', self.cli('validate', self.kb).stderr)

    def test_generic_edge_kind_rejected(self):
        self.config['adapter'] = 'generic'
        self.save()
        self.assertIn('edge_kind', self.cli('validate', self.kb).stderr)

    def test_spaced_grade_range_and_chinese_node_header(self):
        self.config.pop('nodes')
        self.save()
        self.concept.write_text('| 节点 | 名称 | 说明 | 代际 |\n| --- | --- | --- | --- |\n| ssb.mat.powder | 粉末 | 原料 | M8 – M10:Q |\n| ssb.mat.sulfide | 材料 | 原料 | — |\n| ssb.equip.sinter | 设备 | 工具 | — |\n| ssb.cell.stack | 电芯 | 产品 | — |\n' + self.block([]))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        self.assertIsNotNone(match)
        assert match is not None
        graph = json.loads(match[1])
        self.assertEqual(graph['nodes'][0]['grades'], ['M8', 'M9', 'M10:Q'])

    def test_legacy_node_source_and_empty_bottleneck_are_preserved(self):
        self.config.pop('nodes')
        self.save()
        self.concept.write_text(
            '| ID | 名称 | 说明 | 卡点 |\n| --- | --- | --- | --- |\n'
            '| ssb.mat.powder | 粉末 | 说明文本 | |\n'
            '| ssb.mat.sulfide | 材料 | 说明文本 | |\n'
            '| ssb.equip.sinter | 设备 | 说明文本 | |\n'
            '| ssb.cell.stack | 电芯 | 说明文本 | |\n' + self.block([]))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        assert match is not None
        node = json.loads(match[1])['nodes'][0]
        self.assertEqual((node['summary'], node['source'], node['bottleneck']),
                         ('说明文本', '本体卡节点表', ''))

    def test_company_mapping_table_does_not_replace_nodes(self):
        self.config.pop('nodes')
        self.save()
        self.concept.write_text(
            '| ID | 名称 | 术语来源 | 卡点 | 代际 |\n'
            '| --- | --- | --- | --- | --- |\n'
            '| ssb.mat.powder | 粉末 | 原料 | 成本 | M8 |\n'
            '| ssb.mat.sulfide | 材料 | 原料 | 成本 | — |\n'
            '| ssb.equip.sinter | 设备 | 工具 | 成本 | — |\n'
            '| ssb.cell.stack | 电芯 | 产品 | 成本 | — |\n\n'
            '| 节点 | 已有映射 | 新增候选 |\n'
            '| --- | --- | --- |\n'
            '| ssb.mat.powder | 企业 | 候选 |\n'
            '| ssb.mat.unknown | 企业 | 候选 |\n' + self.block([]))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        assert match is not None
        nodes = json.loads(match[1])['nodes']
        self.assertEqual(len(nodes), 4)
        self.assertEqual((nodes[0]['name'], nodes[0]['summary'], nodes[0]['bottleneck'], nodes[0]['grades']),
                         ('粉末', '原料', '成本', ['M8']))

class ExternalConfigTest(CompanySelectionTest):
    def test_build_with_config_outside_knowledge_base(self):
        config = self.kb.parent / 'ontology-config.yaml'
        shutil.copyfile(self.kb / 'ontology.yaml', config)
        result = self.cli('build', self.kb, '--adapter', 'investrag', '--config', config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.kb / 'dist/index.html').is_file())

class LegacyFormatTest(CompanySelectionTest):
    def test_legacy_card_without_ticker_uses_title(self):
        card = self.cards / '900002_示例设备.md'
        parts = card.read_text().split('---', 2)
        data = yaml.safe_load(parts[1])
        data.pop('name')
        data.pop('code')
        data['title'] = '示例设备名称'
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        assert match is not None
        company = next(c for c in json.loads(match[1])['companies'] if c['name'] == '示例设备名称')
        self.assertEqual(company.get('ticker'), None)
        self.assertEqual(company['chain_grade']['ssb.equip.sinter'], ['G1'])

class YamlDateTest(CompanySelectionTest):
    def test_yaml_dates_are_serialized_in_graph(self):
        card = self.cards / '900001_示例材料.md'
        card.write_text(card.read_text().replace("'2026-01-01'", '2026-01-01'))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('2026-01-01', (self.kb / 'dist/index.html').read_text())

class OptionalLegacyFieldsTest(CompanySelectionTest):
    def test_legacy_exposure_optional_fields_remain_unknown(self):
        card = self.cards / '900001_示例材料.md'
        parts = card.read_text().split('---', 2)
        data = yaml.safe_load(parts[1])
        for key in ('facets', 'commercial', 'revenue_disclosed'):
            data['exposures'][0].pop(key)
        card.write_text('---\n' + yaml.safe_dump(data, allow_unicode=True) + '---' + parts[2])
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        assert match is not None
        company = next(c for c in json.loads(match[1])['companies'] if c['name'] == '示例材料科技')
        exposure = company['exposures'][0]
        self.assertEqual((exposure['facets'], exposure['commercial'], exposure['revenue_disclosed']), ([], None, '未知'))

class RepeatedNodesTest(EdgeCompatibilityTest):
    def test_embedded_host_paths_in_concept_cells_are_rejected(self):
        self.config.pop('nodes')
        self.save()
        template = ('| ID | 名称 | 说明 |\n| --- | --- | --- |\n'
                    '| ssb.mat.powder | 粉末 | {summary} |\n'
                    '| ssb.mat.sulfide | 材料 | 原料 |\n'
                    '| ssb.equip.sinter | 设备 | 工具 |\n'
                    '| ssb.cell.stack | 电芯 | 产品 |\n') + self.block([])
        for summary in ('see /Users/private/research.md', 'see ~/research.md',
                        r'see C:\\private\\research.md'):
            with self.subTest(summary=summary):
                self.concept.write_text(template.replace('{summary}', summary))
                result = self.cli('build', self.kb)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('host absolute path', result.stderr)
                self.assertNotIn(summary, result.stderr)
                self.assertFalse((self.kb / 'dist/index.html').exists())
        self.concept.write_text(template.replace('{summary}', 'https://example.com/Users/docs and ssb.mat/powder'))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('https://example.com/Users/docs', (self.kb / 'dist/index.html').read_text())

    def test_later_concept_row_replaces_earlier_row(self):
        self.config.pop('nodes')
        self.save()
        self.concept.write_text('| ID | 名称 |\n| --- | --- |\n| ssb.mat.powder | 初版 |\n| ssb.mat.sulfide | 材料 |\n| ssb.equip.sinter | 设备 |\n| ssb.cell.stack | 电芯 |\n| ssb.mat.powder | 修订版 |\n' + self.block([]))
        result = self.cli('build', self.kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'id="GRAPH_DATA">(.*?)</script>', (self.kb / 'dist/index.html').read_text(), re.S)
        assert match is not None
        nodes = json.loads(match[1])['nodes']
        self.assertEqual(next(n['name'] for n in nodes if n['id'] == 'ssb.mat.powder'), '修订版')
