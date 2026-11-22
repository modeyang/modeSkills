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
INVESTRAG_KB = ROOT / 'tests/fixtures/investrag-kb'


def graph_payload(html_text):
    match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', html_text, re.S)
    assert match is not None
    return json.loads(match[1])


class SchemaAndCoverageTest(unittest.TestCase):
    """CLI black-box contract for Node Kind, Security Listing, and coverage gap classification."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo'
        shutil.copytree(DEMO, self.demo)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, '-m', 'ontology.cli', *map(str, args)],
            cwd=self.base,
            env=dict(os.environ, PYTHONPATH=str(ROOT)),
            text=True,
            capture_output=True,
        )

    def edit_config(self, mutate):
        path = self.demo / 'ontology.yaml'
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
        mutate(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')

    def edit_card(self, mutate, filename='alpha.md'):
        path = self.demo / 'companies' / filename
        parts = path.read_text(encoding='utf-8').split('---', 2)
        company = yaml.safe_load(parts[1])
        mutate(company)
        path.write_text(
            '---\n' + yaml.safe_dump(company, allow_unicode=True, sort_keys=False) + '---' + parts[2],
            encoding='utf-8',
        )

    def test_node_kind_omitted_and_valid_values_pass_validation(self):
        # Omitted node_kind stays valid and defaults to supply semantics.
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)

        for kind in ('supply', 'sink', 'external', 'bridge'):
            with self.subTest(node_kind=kind):
                self.edit_config(lambda d, kind=kind: d['nodes'][0].update(node_kind=kind))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 0, result.stderr)
                out = self.demo / f'dist/{kind}.html'
                build = self.run_cli('build', self.demo, '--out', out)
                self.assertEqual(build.returncode, 0, build.stderr)
                graph = graph_payload(out.read_text(encoding='utf-8'))
                self.assertEqual(graph['nodes'][0]['node_kind'], kind)

    def test_invalid_node_kind_rejected_and_names_node(self):
        for bad in ('demand', 'internal', '', 42, ['supply'], None):
            with self.subTest(node_kind=bad):
                self.edit_config(lambda d, bad=bad: d['nodes'][0].update(node_kind=bad))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                for expected in ('demo.sense.vision', 'node_kind', 'supply', 'sink', 'external', 'bridge'):
                    self.assertIn(expected, result.stderr)
                out = self.demo / 'dist/invalid.html'
                self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 1)
                self.assertFalse(out.exists())

    def test_coverage_excludes_sink_and_bridge_and_separates_external_unmapped_nodes(self):
        def add_nodes(config):
            # Existing demo.act.motion is unmapped and omits node_kind (implicit supply).
            config['nodes'].extend([
                {
                    'id': 'demo.act.explicit_supply',
                    'name': '显式供给节点',
                    'segment': 'act',
                    'node_kind': 'supply',
                    'summary': '合成显式供给节点',
                    'bottleneck': '合成瓶颈',
                    'facets': ['form:box'],
                },
                {
                    'id': 'demo.act.demand_sink',
                    'name': '终端需求预算端',
                    'segment': 'act',
                    'node_kind': 'sink',
                    'summary': '合成需求端',
                    'bottleneck': '合成预算周期',
                    'facets': ['form:box'],
                },
                {
                    'id': 'demo.act.cross_bridge',
                    'name': '跨本体桥接节点',
                    'segment': 'act',
                    'node_kind': 'bridge',
                    'summary': '合成桥接节点',
                    'bottleneck': '合成跨行业耦合',
                    'facets': ['form:box'],
                },
                {
                    'id': 'demo.act.overseas_unmapped',
                    'name': '未映射海外节点',
                    'segment': 'act',
                    'node_kind': 'external',
                    'summary': '合成海外外部主体',
                    'bottleneck': '合成海外工艺',
                    'facets': ['form:box'],
                },
                {
                    'id': 'demo.act.overseas_mapped',
                    'name': '已映射海外节点',
                    'segment': 'act',
                    'node_kind': 'external',
                    'summary': '合成已映射海外主体',
                    'bottleneck': '合成海外工艺',
                    'facets': ['form:box'],
                },
            ])

        self.edit_config(add_nodes)
        self.edit_card(
            lambda company: company['exposures'].append({
                'business_id': 'demo-overseas-mapped',
                'node': 'demo.act.overseas_mapped',
                'role': 'direct',
                'facets': ['form:box'],
                'commercial': '在售',
                'revenue_disclosed': '未知',
                'evidence': ['extracted/demo-beta-vision.md'],
                'as_of': '2026-01-01',
                'verification_status': 'unverified',
            }),
            filename='beta.md',
        )

        result = self.run_cli('coverage', self.demo, '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(
            manifest['unmappedNodes'],
            ['demo.act.motion', 'demo.act.explicit_supply'],
        )
        self.assertEqual(
            manifest['externalUnmappedNodes'],
            ['demo.act.overseas_unmapped'],
        )
        # sink and bridge must not appear in either gap bucket, nor in build coverage-warning.
        out = self.demo / 'dist/graph.html'
        build = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(build.returncode, 0, build.stderr)
        warning = out.read_text(encoding='utf-8').split('id="coverage-warning"', 1)[1].split('</p>', 1)[0]
        self.assertIn('demo.act.motion', warning)
        self.assertIn('demo.act.explicit_supply', warning)
        for excluded in ('demo.act.demand_sink', 'demo.act.cross_bridge', 'demo.act.overseas_unmapped'):
            self.assertNotIn(excluded, warning)

    def test_company_market_omitted_and_valid_markets_pass_validation(self):
        # Legacy cards without market or listings stay valid.
        self.assertEqual(self.run_cli('validate', self.demo).returncode, 0)

        for market in ('CN-A', 'HK', 'US', 'JP', 'TW', 'KR', 'EU', 'PRIVATE', 'OTHER'):
            with self.subTest(market=market):
                self.edit_card(lambda c, market=market: c.update(market=market))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_private_market_allows_missing_or_null_ticker_and_non_private_requires_ticker(self):
        # PRIVATE with omitted ticker passes validate, build, and query.
        self.edit_card(lambda c: (c.update(market='PRIVATE'), c.pop('ticker', None)))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.demo / 'dist/private.html'
        self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 0)
        q = self.run_cli('simulate-shock', self.demo, '--node', 'demo.sense.vision', '--depth', '1', '--json')
        self.assertEqual(q.returncode, 0, q.stderr)
        companies = json.loads(q.stdout)['companies']
        alpha = next(c for c in companies if c['company_id'] == 'demo-alpha')
        self.assertIsNone(alpha['ticker'])

        # PRIVATE with explicit null ticker also passes.
        self.edit_card(lambda c: c.update(market='PRIVATE', ticker=None))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)

        # Non-PRIVATE (both explicit public market and omitted market) requires non-empty ticker.
        for mutate, case in [
            (lambda c: (c.pop('market', None), c.pop('ticker', None)), 'omitted-market-no-ticker'),
            (lambda c: (c.update(market='CN-A'), c.pop('ticker', None)), 'cna-no-ticker'),
            (lambda c: c.update(market='US', ticker='   '), 'us-blank-ticker'),
            (lambda c: c.update(market='HK', ticker=None), 'hk-null-ticker'),
        ]:
            with self.subTest(case=case):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                self.edit_card(mutate)
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('alpha.md', result.stderr)
                self.assertIn('ticker', result.stderr)

    def test_invalid_company_market_is_rejected_and_identifies_card(self):
        for bad in ('A-SHARE', 'cn-a', '', 123, ['US'], None):
            with self.subTest(market=bad):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                self.edit_card(lambda c, bad=bad: c.update(market=bad))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('alpha.md', result.stderr)
                self.assertIn('market', result.stderr)

    def test_valid_dual_listings_pass_validation(self):
        self.edit_card(lambda c: c.update(
            market='CN-A',
            ticker='600000.SH',
            listings=[
                {'market': 'HK', 'ticker': '00700.HK'},
                {'market': 'US', 'ticker': 'DEMO'},
            ],
        ))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)

        # Same bare digits across distinct markets do not conflict.
        self.edit_card(lambda c: c.update(
            market='CN-A',
            ticker='000001',
            listings=[{'market': 'HK', 'ticker': '00001.HK'}],
        ))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_listings_entries_are_rejected_and_identify_card(self):
        cases = [
            ('not-a-list', '00700.HK', 'listings'),
            ('entry-not-dict', ['00700.HK'], 'listings[0]'),
            ('private-in-listings', [{'market': 'PRIVATE', 'ticker': 'PRIV'}], 'listings[0].market'),
            ('bad-market-in-listings', [{'market': 'A-SHARE', 'ticker': '688629.SH'}], 'listings[0].market'),
            ('missing-market-in-listings', [{'ticker': '00700.HK'}], 'listings[0].market'),
            ('missing-ticker-in-listings', [{'market': 'HK'}], 'listings[0].ticker'),
            ('blank-ticker-in-listings', [{'market': 'HK', 'ticker': '  '}], 'listings[0].ticker'),
        ]
        for case, listings, expected in cases:
            with self.subTest(case=case):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                self.edit_card(lambda c, listings=listings: c.update(market='CN-A', ticker='688629.SH', listings=listings))
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('alpha.md', result.stderr)
                self.assertIn(expected, result.stderr)

    def test_duplicate_normalized_listings_are_rejected(self):
        cases = [
            (
                'primary-cna-bare-vs-listing-prefix',
                {'market': 'CN-A', 'ticker': '688629', 'listings': [{'market': 'CN-A', 'ticker': 'SH688629'}]},
            ),
            (
                'primary-inferred-cna-vs-listing',
                {'ticker': '688629.SH', 'listings': [{'market': 'CN-A', 'ticker': '688629'}]},
            ),
            (
                'primary-us-case-insensitive',
                {'market': 'US', 'ticker': 'NVDA', 'listings': [{'market': 'US', 'ticker': ' nvda '}]},
            ),
            (
                'listings-internal-hk-leading-zeros',
                {
                    'market': 'CN-A',
                    'ticker': '600000.SH',
                    'listings': [
                        {'market': 'HK', 'ticker': '0700.HK'},
                        {'market': 'HK', 'ticker': '00700.HK'},
                    ],
                },
            ),
            (
                'listings-internal-cna-sz-variants',
                {
                    'market': 'HK',
                    'ticker': '00700.HK',
                    'listings': [
                        {'market': 'CN-A', 'ticker': 'sz301413'},
                        {'market': 'CN-A', 'ticker': '301413.SZ'},
                    ],
                },
            ),
            (
                'listings-internal-cna-bj-variants',
                {
                    'market': 'HK',
                    'ticker': '00700.HK',
                    'listings': [
                        {'market': 'CN-A', 'ticker': '830799'},
                        {'market': 'CN-A', 'ticker': '830799.BJ'},
                    ],
                },
            ),
        ]
        for case, patch in cases:
            with self.subTest(case=case):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                def apply_patch(c, patch=patch):
                    c.pop('market', None)
                    c.pop('listings', None)
                    c.update(patch)
                self.edit_card(apply_patch)
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('alpha.md', result.stderr)
                self.assertIn('duplicate', result.stderr)

    def test_investrag_adapter_supports_private_and_listings_while_staying_backward_compatible(self):
        kb = self.base / 'investrag-kb'
        shutil.copytree(INVESTRAG_KB, kb)
        companies_dir = kb / '02_knowledge/companies'
        # Add a PRIVATE company card with neither code nor ticker.
        (companies_dir / 'company_private_lab.md').write_text(
            '---\n'
            'company_id: ssb-private-lab\n'
            'name: 合成非上市实验室\n'
            'market: PRIVATE\n'
            'exposures:\n'
            '  - business_id: private-electrolyte\n'
            '    node: ssb.mat.powder\n'
            '    role: direct\n'
            '    facets: [route:sulfide]\n'
            '    commercial: 试产\n'
            '    revenue_disclosed: 未知\n'
            '    evidence: [01_sources/extracted/2026-01-01_synthetic_ssb_extracted.md]\n'
            '    as_of: "2026-01-04"\n'
            '    verification_status: unverified\n'
            '---\n',
            encoding='utf-8',
        )
        # Add dual listings to an existing investrag card using `code`.
        card = companies_dir / '900001_示例材料.md'
        parts = card.read_text(encoding='utf-8').split('---', 2)
        company = yaml.safe_load(parts[1])
        company['market'] = 'CN-A'
        company['code'] = '688629.SH'
        company['listings'] = [{'market': 'HK', 'ticker': '00700.HK'}]
        card.write_text(
            '---\n' + yaml.safe_dump(company, allow_unicode=True, sort_keys=False) + '---' + parts[2],
            encoding='utf-8',
        )

        result = self.run_cli('validate', kb)
        self.assertEqual(result.returncode, 0, result.stderr)
        cov = self.run_cli('coverage', kb, '--json')
        self.assertEqual(cov.returncode, 0, cov.stderr)
        manifest = json.loads(cov.stdout)
        self.assertIn('externalUnmappedNodes', manifest)
        self.assertEqual(manifest['externalUnmappedNodes'], [])

        # Duplicate listing against `code` mapped to `ticker` must fail in investrag too.
        company['listings'].append({'market': 'CN-A', 'ticker': 'SH688629'})
        card.write_text(
            '---\n' + yaml.safe_dump(company, allow_unicode=True, sort_keys=False) + '---' + parts[2],
            encoding='utf-8',
        )
        bad = self.run_cli('validate', kb)
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn('duplicate', bad.stderr)


if __name__ == '__main__':
    unittest.main()
