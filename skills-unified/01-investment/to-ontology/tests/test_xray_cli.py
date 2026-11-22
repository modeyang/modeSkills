"""CLI black-box tests for stateless redacted Portfolio X-Ray & Substitution Risk Radar."""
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
DEMO_ENERGY = ROOT / 'examples/demo-energy'
INVESTRAG_KB = ROOT / 'tests/fixtures/investrag-kb'
HOST_PATH_RE = re.compile(r'/(?:Users|home|private|tmp|var/folders)/')


def write_card(path: Path, frontmatter: dict, body: str = 'Synthetic test card.\n'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '---\n' + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False) + '---\n' + body,
        encoding='utf-8',
    )


class PortfolioXRayCLITest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='to-ontology-xray-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo-ontology'
        self.energy = self.base / 'demo-energy'
        shutil.copytree(DEMO, self.demo)
        shutil.copytree(DEMO_ENERGY, self.energy)

    def run_cli(self, *args, stdin_text: str | None = None):
        return subprocess.run(
            [sys.executable, '-m', 'ontology.cli', *map(str, args)],
            cwd=self.base,
            env=dict(os.environ, PYTHONPATH=str(ROOT)),
            input=stdin_text,
            text=True,
            capture_output=True,
        )

    def assert_no_host_paths(self, text: str):
        self.assertIsNone(HOST_PATH_RE.search(text), f'host path leaked in output: {text[:400]}')
        self.assertNotIn(str(self.base), text)
        self.assertNotIn(str(self.base.resolve()), text)

    def _seed_ambiguous_and_mapped_companies(self):
        write_card(
            self.demo / 'companies/cna_mapped.md',
            {
                'company_id': 'cna-vision',
                'name': '华视示例科技',
                'market': 'CN-A',
                'ticker': '688629.SH',
                'exposures': [
                    {
                        'business_id': 'vision-main',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '30%',
                        'revenue_exposure_pct': [25, 35],
                        'supply_tier': 'tier_1',
                        'customer_anchors': ['客户甲'],
                        'global_alignment': 'domestic_substitution',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        # Ambiguous bare code 00700: one CN-A company and one HK company sharing digits 00700 / 000700?
        # Use 000700 (CN-A) vs 00700 (HK) or two markets with bare 00700:
        # SecurityIndex treats 5-digit HK 00700.HK bare_exact='00700', short='700'.
        # Add TW 00700 to create exact cross-market bare ambiguity on '00700'.
        write_card(
            self.demo / 'companies/hk_00700.md',
            {
                'company_id': 'hk-00700',
                'name': '港股七百示例',
                'market': 'HK',
                'ticker': '00700.HK',
                'exposures': [
                    {
                        'business_id': 'hk-ctrl',
                        'node': 'demo.compute.controller',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )
        write_card(
            self.energy / 'companies/tw_00700.md',
            {
                'company_id': 'tw-00700',
                'name': '台股七百示例',
                'market': 'TW',
                'ticker': '00700',
                'exposures': [
                    {
                        'business_id': 'tw-bat',
                        'node': 'energy.store.battery',
                        'role': 'direct',
                        'facets': ['scale:site'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )

    def test_explicit_weights_stdin_and_file_mutually_exclusive_coverage_and_validation(self):
        self._seed_ambiguous_and_mapped_companies()
        portfolio = {
            'holdings': [
                {'ticker': 'SH688629', 'weight': 0.4},
                {'ticker': '00700', 'weight': 0.2},
                {'ticker': '999999.SH', 'weight': 0.15},
            ]
        }
        stdin_payload = json.dumps(portfolio)
        res = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--input', '-',
            stdin_text=stdin_payload,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_no_host_paths(res.stdout + res.stderr)
        data = json.loads(res.stdout)

        self.assertEqual(data['schema_version'], 1)
        self.assertEqual(data['weight_basis'], 'explicit_weights')
        self.assertFalse(data['include_adjacent'])
        self.assertIn('不构成投资建议', data['notice'])
        self.assertEqual(data['skipped_ontologies'], [])

        cov = data['coverage']
        self.assertTrue(cov['additive'])
        self.assertAlmostEqual(cov['mapped_weight'], 0.4, places=6)
        self.assertAlmostEqual(cov['ambiguous_weight'], 0.2, places=6)
        self.assertAlmostEqual(cov['unmapped_weight'], 0.15, places=6)
        self.assertAlmostEqual(
            cov['mapped_weight'] + cov['unmapped_weight'] + cov['ambiguous_weight'],
            0.75,
            places=6,
        )
        self.assertEqual(cov['mapped_count'], 1)
        self.assertEqual(cov['ambiguous_count'], 1)
        self.assertEqual(cov['unmapped_count'], 1)
        self.assertEqual([p['ticker'] for p in cov['unmapped_positions']], ['999999.SH'])
        self.assertEqual([p['ticker'] for p in cov['ambiguous_positions']], ['00700'])
        self.assertEqual(len(cov['ambiguous_positions'][0]['candidates']), 2)

        # File input with explicit --json should match stdin output.
        input_file = self.base / 'portfolio.json'
        input_file.write_text(stdin_payload, encoding='utf-8')
        res_file = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--input', input_file,
            '--json',
        )
        self.assertEqual(res_file.returncode, 0, res_file.stderr)
        self.assertEqual(json.loads(res_file.stdout), data)

        # Illegal explicit weights (> 1, < 0, or sum > 1) must exit non-zero.
        for bad_holdings in (
            [{'ticker': '688629.SH', 'weight': 40}],
            [{'ticker': '688629.SH', 'weight': -0.1}],
            [{'ticker': '688629.SH', 'weight': 0.6}, {'ticker': '999999.SH', 'weight': 0.5}],
        ):
            with self.subTest(bad_holdings=bad_holdings):
                bad_res = self.run_cli(
                    'xray',
                    '--ontology', self.demo,
                    '--input', '-',
                    stdin_text=json.dumps(bad_holdings),
                )
                self.assertNotEqual(bad_res.returncode, 0)
                self.assert_no_host_paths(bad_res.stdout + bad_res.stderr)


    def test_portfolio_sync_pipe_privacy_redaction_dedup_equal_weight_and_zero_disk_writes(self):
        self._seed_ambiguous_and_mapped_companies()
        before_files = sorted(p.relative_to(self.base).as_posix() for p in self.base.rglob('*'))

        # Simulate realistic portfolio-sync get_latest_holdings.py JSON output with multi-account dupes.
        secret_tokens = [
            'ACC-SECRET-998877',
            '张三私募主账户',
            '绝密未映射持仓名称',
            '123456.78',
            '20000',
            '30000',
            '50000',
            '100000',
            '35.6980',
            '42.15',
            '4800',
            'account_id',
            'quantity',
            'cost_basis',
            'market_value',
            'total_market_value',
            'cash',
        ]
        portfolio_sync_payload = {
            'status': 'observed',
            'date': '2026-11-22',
            'source_time': '2026-11-22T09:30:00+08:00',
            'account_id': 'ACC-SECRET-998877',
            'account_name': '张三私募主账户',
            'total_market_value': 100000.0,
            'cash': 123456.78,
            'source': 'portfolio_sync_sqlite',
            'positions': [
                {
                    'code': '688629',
                    'name': '华视示例科技-账户A',
                    'quantity': 4800,
                    'price': 42.15,
                    'cost': 35.6980,
                    'value': '20000.00',
                    'market': '1',
                },
                {
                    'code': 'SH688629',
                    'name': '华视示例科技-账户B',
                    'quantity': 1200,
                    'price': 42.15,
                    'cost': 35.6980,
                    'value': 30000.0,
                    'market': '1',
                },
                {
                    'code': '300999',
                    'name': '绝密未映射持仓名称',
                    'quantity': 900,
                    'price': 55.55,
                    'cost': 50.0,
                    'market_value': 50000.0,
                    'market': '1',
                },
            ],
        }
        res = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--input', '-',
            stdin_text=json.dumps(portfolio_sync_payload, ensure_ascii=False),
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        combined = res.stdout + '\n' + res.stderr
        self.assert_no_host_paths(combined)
        for token in secret_tokens:
            self.assertNotIn(token, combined, f'sensitive token leaked: {token}')
        # Also ensure bare private field keys 'price', 'cost', 'pnl' never appear in serialized JSON keys.
        self.assertNotIn('"price"', res.stdout)
        self.assertNotIn('"cost"', res.stdout)
        self.assertNotIn('"value"', res.stdout)

        data = json.loads(res.stdout)
        self.assertEqual(data['weight_basis'], 'equity_only_normalized')
        self.assertEqual(data['input_position_count'], 3)
        self.assertEqual(data['unique_position_count'], 2)
        self.assertTrue(len(data['warnings']) >= 1)
        # 688629 across two accounts: (20000 + 30000) / 100000 = 0.5
        self.assertAlmostEqual(data['coverage']['mapped_weight'], 0.5, places=6)
        self.assertAlmostEqual(data['coverage']['unmapped_weight'], 0.5, places=6)
        self.assertAlmostEqual(data['coverage']['ambiguous_weight'], 0.0, places=6)
        self.assertEqual(len(data['coverage']['mapped_positions']), 1)
        self.assertAlmostEqual(data['coverage']['mapped_positions'][0]['weight'], 0.5, places=6)
        self.assertEqual(data['coverage']['unmapped_positions'], [{'ticker': '300999', 'market': None, 'weight': 0.5}])

        # Equal-weight fallback when neither weight nor market value is supplied.
        eq_res = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--input', '-',
            stdin_text=json.dumps([
                {'ticker': '688629.SH', 'account_id': 'ACC-EQ-SECRET', 'name': '机密名A'},
                {'ticker': '300999.SZ', 'account_id': 'ACC-EQ-SECRET', 'name': '机密名B'},
            ], ensure_ascii=False),
        )
        self.assertEqual(eq_res.returncode, 0, eq_res.stderr)
        self.assertNotIn('ACC-EQ-SECRET', eq_res.stdout + eq_res.stderr)
        self.assertNotIn('机密名A', eq_res.stdout + eq_res.stderr)
        self.assertNotIn('机密名B', eq_res.stdout + eq_res.stderr)
        eq_data = json.loads(eq_res.stdout)
        self.assertEqual(eq_data['weight_basis'], 'equal_weight_fallback')
        self.assertTrue(any('equal_weight_fallback' in w for w in eq_data['warnings']))
        self.assertAlmostEqual(eq_data['coverage']['mapped_weight'], 0.5, places=6)
        self.assertAlmostEqual(eq_data['coverage']['unmapped_weight'], 0.5, places=6)

        # Error paths must also never echo sensitive fields/values.
        for bad_raw in (
            '{"account_id": "ACC-ERR-777", "value": 987654321.12, broken_json',
            json.dumps({'account_id': 'ACC-ERR-777', 'positions': [{'code': '688629', 'name': '机密错误名', 'value': -987654.32}]}),
            json.dumps({'account_id': 'ACC-ERR-777', 'positions': [{'code': '688629', 'market': 'SECRET_BROKER_999', 'weight': 0.2}]}),
        ):
            bad_res = self.run_cli('xray', '--ontology', self.demo, '--input', '-', stdin_text=bad_raw)
            self.assertNotEqual(bad_res.returncode, 0)
            err_text = bad_res.stdout + bad_res.stderr
            self.assert_no_host_paths(err_text)
            for forbidden in ('ACC-ERR-777', '987654321.12', '987654.32', '机密错误名', 'SECRET_BROKER_999'):
                self.assertNotIn(forbidden, err_text)

        # Zero files written to disk in cwd/worktree.
        after_files = sorted(p.relative_to(self.base).as_posix() for p in self.base.rglob('*'))
        self.assertEqual(before_files, after_files)

    def _seed_multi_dimension_companies(self):
        # Stock A: 688629.SH spans demo-intralogistics (2 direct + 1 adjacent) & demo-energy (1 direct)
        write_card(
            self.demo / 'companies/stock_a.md',
            {
                'company_id': 'stock-a',
                'name': '多业务龙头A',
                'market': 'CN-A',
                'ticker': '688629.SH',
                'exposures': [
                    {
                        'business_id': 'a-vision',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '20-30%',
                        'revenue_exposure_pct': [20, 30],
                        'supply_tier': 'tier_1',
                        'customer_anchors': ['客户甲', '客户乙'],
                        'global_alignment': 'domestic_substitution',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    },
                    {
                        'business_id': 'a-controller',
                        'node': 'demo.compute.controller',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '50%',
                        'revenue_exposure_pct': 50,
                        'supply_tier': 'tier_1',
                        'customer_anchors': ['客户甲'],
                        'global_alignment': 'global_supply_chain',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    },
                    {
                        'business_id': 'a-motion-adj',
                        'node': 'demo.act.motion',
                        'role': 'adjacent',
                        'facets': ['form:box'],
                        'commercial': '验证',
                        'revenue_disclosed': '10%',
                        'revenue_exposure_pct': 10,
                        'customer_anchors': ['客户丙'],
                        'global_alignment': 'domestic_substitution',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    },
                ],
            },
        )
        write_card(
            self.energy / 'companies/stock_a_energy.md',
            {
                'company_id': 'stock-a',
                'name': '多业务龙头A',
                'market': 'CN-A',
                'ticker': '688629.SH',
                'exposures': [
                    {
                        'business_id': 'a-battery',
                        'node': 'energy.store.battery',
                        'role': 'direct',
                        'facets': ['scale:site'],
                        'commercial': '试产',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )
        # Stock B: 002475.SZ direct in demo.sense.vision + adjacent in energy.dispatch.manager
        write_card(
            self.demo / 'companies/stock_b.md',
            {
                'company_id': 'stock-b',
                'name': '连接器企业B',
                'market': 'CN-A',
                'ticker': '002475.SZ',
                'exposures': [
                    {
                        'business_id': 'b-vision',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '10%',
                        'revenue_exposure_pct': 10,
                        'customer_anchors': ['客户甲'],
                        'global_alignment': 'domestic_substitution',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        write_card(
            self.energy / 'companies/stock_b_energy.md',
            {
                'company_id': 'stock-b',
                'name': '连接器企业B',
                'market': 'CN-A',
                'ticker': '002475.SZ',
                'exposures': [
                    {
                        'business_id': 'b-dispatch-adj',
                        'node': 'energy.dispatch.manager',
                        'role': 'adjacent',
                        'facets': ['scale:site'],
                        'commercial': '验证',
                        'revenue_disclosed': '5-15%',
                        'revenue_exposure_pct': [5, 15],
                        'customer_anchors': ['客户丁'],
                        'global_alignment': 'global_supply_chain',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )
        # Stock C: 300750.SZ adjacent-only in demo.act.motion
        write_card(
            self.demo / 'companies/stock_c.md',
            {
                'company_id': 'stock-c',
                'name': '纯相邻企业C',
                'market': 'CN-A',
                'ticker': '300750.SZ',
                'exposures': [
                    {
                        'business_id': 'c-motion-adj',
                        'node': 'demo.act.motion',
                        'role': 'adjacent',
                        'facets': ['form:box'],
                        'commercial': '研发',
                        'revenue_disclosed': '未知',
                        'customer_anchors': ['客户丙'],
                        'global_alignment': 'global_supply_chain',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )

    def test_six_dimensions_max_blast_radius_non_additive_adjacent_isolation_and_revenue_intervals(self):
        self._seed_multi_dimension_companies()
        holdings = [
            {'ticker': '688629.SH', 'weight': 0.4},
            {'ticker': '002475.SZ', 'weight': 0.3},
            {'ticker': '300750.SZ', 'weight': 0.2},
        ]
        res = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--input', '-',
            stdin_text=json.dumps(holdings),
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)

        # Coverage is additive and equals 0.90 (all 3 mapped, even adjacent-only stock C)
        self.assertAlmostEqual(data['coverage']['mapped_weight'], 0.9, places=6)
        self.assertAlmostEqual(data['coverage']['unmapped_weight'], 0.0, places=6)

        # Every risk bucket explicitly declares non_additive: true and metric: max_blast_radius
        for bucket_key in (
            'by_ontology',
            'by_segment',
            'by_node',
            'by_global_alignment',
            'by_customer_anchor',
            'by_facet',
            'substitution_risks',
        ):
            self.assertIn(bucket_key, data)
            self.assertTrue(data[bucket_key]['non_additive'], bucket_key)
            self.assertEqual(data[bucket_key]['metric'], 'max_blast_radius', bucket_key)
            self.assertIn('adjacent_reference', data[bucket_key], bucket_key)

        # 1. by_ontology: deduped direct weights; sum (0.7 + 0.4 = 1.1) > 0.9 proves non-additive blast radius
        by_onto = {i['ontology_id']: i for i in data['by_ontology']['items']}
        self.assertAlmostEqual(by_onto['demo-intralogistics']['max_blast_radius'], 0.7, places=6)
        self.assertAlmostEqual(by_onto['demo-energy']['max_blast_radius'], 0.4, places=6)
        onto_adj = {i['ontology_id']: i for i in data['by_ontology']['adjacent_reference']}
        self.assertAlmostEqual(onto_adj['demo-intralogistics']['max_blast_radius'], 0.6, places=6)
        self.assertAlmostEqual(onto_adj['demo-energy']['max_blast_radius'], 0.3, places=6)

        # 2. by_segment: adjacent-only segments never leak into direct items
        by_seg = {(i['ontology_id'], i['segment_id']): i for i in data['by_segment']['items']}
        self.assertEqual(
            set(by_seg.keys()),
            {('demo-intralogistics', 'sense'), ('demo-intralogistics', 'compute'), ('demo-energy', 'store')},
        )
        self.assertAlmostEqual(by_seg[('demo-intralogistics', 'sense')]['max_blast_radius'], 0.7, places=6)
        self.assertAlmostEqual(by_seg[('demo-intralogistics', 'compute')]['max_blast_radius'], 0.4, places=6)
        self.assertAlmostEqual(by_seg[('demo-energy', 'store')]['max_blast_radius'], 0.4, places=6)

        # 3. by_node: exact revenue_weighted_exposure intervals + scalar + null
        by_node = {i['node_id']: i for i in data['by_node']['items']}
        self.assertEqual(set(by_node.keys()), {'demo.sense.vision', 'demo.compute.controller', 'energy.store.battery'})
        vision = by_node['demo.sense.vision']
        self.assertAlmostEqual(vision['max_blast_radius'], 0.7, places=6)
        self.assertTrue(vision['revenue_exposure_complete'])
        self.assertEqual(vision['revenue_weighted_exposure'], [0.11, 0.15])
        vision_pos = {p['company_id']: p for p in vision['positions']}
        self.assertEqual(vision_pos['stock-a']['revenue_weighted_exposure'], [0.08, 0.12])
        self.assertAlmostEqual(vision_pos['stock-b']['revenue_weighted_exposure'], 0.03, places=6)

        controller = by_node['demo.compute.controller']
        self.assertAlmostEqual(controller['max_blast_radius'], 0.4, places=6)
        self.assertTrue(controller['revenue_exposure_complete'])
        self.assertAlmostEqual(controller['revenue_weighted_exposure'], 0.2, places=6)

        battery = by_node['energy.store.battery']
        self.assertAlmostEqual(battery['max_blast_radius'], 0.4, places=6)
        self.assertFalse(battery['revenue_exposure_complete'])
        self.assertIsNone(battery['revenue_weighted_exposure'])

        # Adjacent nodes only in adjacent_reference, compact by default
        adj_nodes_default = {i['node_id']: i for i in data['by_node']['adjacent_reference']}
        self.assertEqual(set(adj_nodes_default.keys()), {'demo.act.motion', 'energy.dispatch.manager'})
        self.assertAlmostEqual(adj_nodes_default['demo.act.motion']['max_blast_radius'], 0.6, places=6)
        self.assertIsNone(adj_nodes_default['demo.act.motion']['revenue_weighted_exposure'])
        self.assertEqual(adj_nodes_default['energy.dispatch.manager']['revenue_weighted_exposure'], [0.015, 0.045])
        self.assertNotIn('exposures', adj_nodes_default['energy.dispatch.manager']['positions'][0])

        # With --include-adjacent: main items remain strictly direct-only, adjacent_reference expands exposures
        res_adj = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--input', '-',
            '--include-adjacent',
            stdin_text=json.dumps(holdings),
        )
        self.assertEqual(res_adj.returncode, 0, res_adj.stderr)
        data_adj = json.loads(res_adj.stdout)
        self.assertTrue(data_adj['include_adjacent'])
        self.assertEqual(data_adj['by_node']['items'], data['by_node']['items'])
        adj_nodes_expanded = {i['node_id']: i for i in data_adj['by_node']['adjacent_reference']}
        self.assertIn('exposures', adj_nodes_expanded['energy.dispatch.manager']['positions'][0])
        self.assertEqual(
            adj_nodes_expanded['energy.dispatch.manager']['positions'][0]['exposures'][0]['role'],
            'adjacent',
        )

        # 4. by_global_alignment
        by_align = {i['global_alignment']: i for i in data['by_global_alignment']['items']}
        self.assertAlmostEqual(by_align['domestic_substitution']['max_blast_radius'], 0.7, places=6)
        self.assertAlmostEqual(by_align['global_supply_chain']['max_blast_radius'], 0.4, places=6)
        self.assertAlmostEqual(by_align['unknown']['max_blast_radius'], 0.4, places=6)

        # 5. by_customer_anchor: deduped across stock A's two exposures; adjacent anchors stay out of items
        by_anchor = {i['customer_anchor']: i for i in data['by_customer_anchor']['items']}
        self.assertEqual(set(by_anchor.keys()), {'客户甲', '客户乙'})
        self.assertAlmostEqual(by_anchor['客户甲']['max_blast_radius'], 0.7, places=6)
        self.assertAlmostEqual(by_anchor['客户乙']['max_blast_radius'], 0.4, places=6)
        adj_anchors = {i['customer_anchor']: i for i in data['by_customer_anchor']['adjacent_reference']}
        self.assertEqual(set(adj_anchors.keys()), {'客户丙', '客户丁'})
        self.assertAlmostEqual(adj_anchors['客户丙']['max_blast_radius'], 0.6, places=6)
        self.assertAlmostEqual(adj_anchors['客户丁']['max_blast_radius'], 0.3, places=6)

        # 6. by_facet: deduped per facet across stock A's two exposures
        by_facet = {i['facet_id']: i for i in data['by_facet']['items']}
        self.assertEqual(set(by_facet.keys()), {'form:box', 'scale:site'})
        self.assertAlmostEqual(by_facet['form:box']['max_blast_radius'], 0.7, places=6)
        self.assertAlmostEqual(by_facet['scale:site']['max_blast_radius'], 0.4, places=6)

    def test_substitution_risk_radar_tipping_points_adjacent_and_manifest_skip_invalid(self):
        self._seed_multi_dimension_companies()
        edges_path = self.demo / 'edges.json'
        edges_doc = json.loads(edges_path.read_text(encoding='utf-8'))
        edges_doc['edges'].extend([
            {
                'from': 'demo.compute.controller',
                'to': 'demo.sense.vision',
                'relation': 'substitute_for',
                'confidence': 'medium',
                'facets': ['form:box'],
                'tipping_point': '单位通道成本降至 $0.8/Gbps 以下且良率 > 95%',
            },
            {
                'from': 'demo.act.motion',
                'to': 'demo.compute.controller',
                'relation': 'substitute_for',
                'confidence': 'low',
                'facets': ['form:box'],
            },
            {
                'from': 'demo.sense.vision',
                'to': 'demo.act.motion',
                'relation': 'substitute_for',
                'confidence': 'high',
                'facets': ['form:box'],
                'tipping_point': '全固态执行器量产成本打平',
            },
        ])
        edges_path.write_text(json.dumps(edges_doc, ensure_ascii=False, indent=2), encoding='utf-8')

        holdings = [
            {'ticker': '688629.SH', 'weight': 0.4},
            {'ticker': '002475.SZ', 'weight': 0.3},
            {'ticker': '300750.SZ', 'weight': 0.2},
        ]
        res = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--input', '-',
            stdin_text=json.dumps(holdings),
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_no_host_paths(res.stdout + res.stderr)
        data = json.loads(res.stdout)

        sub = data['substitution_risks']
        self.assertTrue(sub['non_additive'])
        self.assertEqual(sub['metric'], 'max_blast_radius')

        by_pair = {(i['source_node'], i['target_node']): i for i in sub['items']}
        self.assertEqual(
            set(by_pair.keys()),
            {
                ('demo.compute.controller', 'demo.sense.vision'),
                ('demo.act.motion', 'demo.compute.controller'),
            },
        )
        r1 = by_pair[('demo.compute.controller', 'demo.sense.vision')]
        self.assertEqual(r1['ontology_id'], 'demo-intralogistics')
        self.assertEqual(r1['relation'], 'substitute_for')
        self.assertEqual(r1['confidence'], 'medium')
        self.assertEqual(r1['tipping_point'], '单位通道成本降至 $0.8/Gbps 以下且良率 > 95%')
        self.assertFalse(r1['tipping_point_missing'])
        self.assertAlmostEqual(r1['max_blast_radius'], 0.7, places=6)
        self.assertEqual(r1['revenue_weighted_exposure'], [0.11, 0.15])
        self.assertEqual({p['company_id'] for p in r1['positions']}, {'stock-a', 'stock-b'})

        r2 = by_pair[('demo.act.motion', 'demo.compute.controller')]
        self.assertEqual(r2['confidence'], 'low')
        self.assertIsNone(r2['tipping_point'])
        self.assertTrue(r2['tipping_point_missing'])
        self.assertAlmostEqual(r2['max_blast_radius'], 0.4, places=6)
        self.assertAlmostEqual(r2['revenue_weighted_exposure'], 0.2, places=6)

        # Adjacent-only target node must stay in adjacent_reference, not in main items
        adj_pair = {(i['source_node'], i['target_node']): i for i in sub['adjacent_reference']}
        self.assertEqual(set(adj_pair.keys()), {('demo.sense.vision', 'demo.act.motion')})
        r_adj = adj_pair[('demo.sense.vision', 'demo.act.motion')]
        self.assertEqual(r_adj['confidence'], 'high')
        self.assertEqual(r_adj['tipping_point'], '全固态执行器量产成本打平')
        self.assertFalse(r_adj['tipping_point_missing'])
        self.assertAlmostEqual(r_adj['max_blast_radius'], 0.6, places=6)

        # Manifest + broken ontology: fail-fast by default, succeed with --skip-invalid
        broken = self.base / 'broken-ontology'
        broken.mkdir()
        (broken / 'ontology.yaml').write_text('schema_version: 1\nid: broken-demo\n', encoding='utf-8')
        manifest = self.base / 'manifest.yaml'
        manifest.write_text(
            yaml.safe_dump(
                {
                    'schema_version': 1,
                    'targets': [
                        {'adapter': 'generic', 'path': 'demo-ontology'},
                        {'adapter': 'generic', 'path': 'demo-energy'},
                        {'adapter': 'generic', 'path': 'broken-ontology'},
                    ],
                },
                sort_keys=False,
            ),
            encoding='utf-8',
        )
        fail_res = self.run_cli('xray', '--manifest', manifest, '--input', '-', stdin_text=json.dumps(holdings))
        self.assertEqual(fail_res.returncode, 1)
        self.assert_no_host_paths(fail_res.stdout + fail_res.stderr)

        skip_res = self.run_cli(
            'xray', '--manifest', manifest, '--skip-invalid', '--input', '-', stdin_text=json.dumps(holdings)
        )
        self.assertEqual(skip_res.returncode, 0, skip_res.stderr)
        self.assert_no_host_paths(skip_res.stdout + skip_res.stderr)
        skip_data = json.loads(skip_res.stdout)
        self.assertEqual(len(skip_data['skipped_ontologies']), 1)
        self.assertEqual(skip_data['skipped_ontologies'][0]['target'], 'broken-demo')
        self.assertEqual(len(skip_data['substitution_risks']['items']), 2)

    def test_market_disambiguation_investrag_target_and_missing_input_file_redaction(self):
        self._seed_ambiguous_and_mapped_companies()
        # Explicit market hint disambiguates bare 00700 cleanly into hk-00700.
        res = self.run_cli(
            'xray',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--input', '-',
            stdin_text=json.dumps([{'ticker': '00700', 'market': 'HK', 'weight': 0.25}]),
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertAlmostEqual(data['coverage']['mapped_weight'], 0.25, places=6)
        self.assertAlmostEqual(data['coverage']['ambiguous_weight'], 0.0, places=6)
        self.assertEqual(data['coverage']['mapped_positions'][0]['company_id'], 'hk-00700')

        # Missing input file must exit 2 without leaking host directory path.
        missing_path = self.base / 'nonexistent_holdings.json'
        miss_res = self.run_cli('xray', '--ontology', self.demo, '--input', missing_path)
        self.assertEqual(miss_res.returncode, 2)
        self.assert_no_host_paths(miss_res.stdout + miss_res.stderr)

        # Boolean or mixed explicit weights must be rejected.
        for bad in (
            [{'ticker': '688629.SH', 'weight': True}],
            [{'ticker': '688629.SH', 'weight': 0.5}, {'ticker': '300999.SZ'}],
        ):
            bad_res = self.run_cli('xray', '--ontology', self.demo, '--input', '-', stdin_text=json.dumps(bad))
            self.assertEqual(bad_res.returncode, 2)

        # Investrag root + registry target loading works via shared target flags.
        kb_copy = self.base / 'investrag-kb'
        shutil.copytree(INVESTRAG_KB, kb_copy)
        inv_res = self.run_cli(
            'xray',
            '--investrag-root', kb_copy,
            '--registry', kb_copy / 'ontology.yaml',
            '--input', '-',
            stdin_text=json.dumps([{'ticker': '999999.SH', 'weight': 0.5}]),
        )
        self.assertEqual(inv_res.returncode, 0, inv_res.stderr)
        self.assert_no_host_paths(inv_res.stdout + inv_res.stderr)
        inv_data = json.loads(inv_res.stdout)
        self.assertTrue(len(inv_data['ontologies']) >= 1)
        self.assertAlmostEqual(inv_data['coverage']['unmapped_weight'], 0.5, places=6)

if __name__ == '__main__':
    unittest.main()
