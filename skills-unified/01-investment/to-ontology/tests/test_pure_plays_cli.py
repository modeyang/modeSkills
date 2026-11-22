import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class PurePlaysCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(tempfile.mkdtemp(prefix='ontology-pure-plays-', dir='/tmp'))
        self.directory = self.temp / 'demo'
        shutil.copytree(ROOT / 'examples/demo-ontology', self.directory)
        self.config_path = self.directory / 'ontology.yaml'
        self.config = yaml.safe_load(self.config_path.read_text(encoding='utf-8'))
        self.node_a = self.config['nodes'][0]['id']
        self.node_b = self.config['nodes'][1]['id']
        # Clean default demo company cards so every scenario controls its exact fixture.
        for card in (self.directory / 'companies').glob('*.md'):
            card.unlink()

    def tearDown(self):
        shutil.rmtree(self.temp, ignore_errors=True)

    def write_company(self, filename, frontmatter, body='合成公司，仅供测试。'):
        text = '---\n' + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False) + '---\n' + body + '\n'
        (self.directory / 'companies' / filename).write_text(text, encoding='utf-8')

    def base_exposure(self, business_id, node=None, **overrides):
        exposure = {
            'business_id': business_id,
            'node': node or self.node_a,
            'role': 'direct',
            'facets': ['form:box'],
            'commercial': '在售',
            'revenue_disclosed': '年报披露',
            'evidence': ['extracted/demo-alpha-vision.md'],
            'as_of': '2026-06-01',
            'verification_status': 'unverified',
        }
        exposure.update(overrides)
        return exposure

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, '-m', 'ontology.cli', 'query', str(self.directory), *args],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )

    def query_json(self, *args):
        proc = self.cli(*args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_hard_purity_tier_bucketing_and_default_direct_filter(self):
        # Tier 1: verified + quantified (even with lower pct than Tier 2)
        self.write_company('c1.md', {
            'company_id': 'c-verified-low',
            'name': '已核验龙头',
            'market': 'CN-A',
            'ticker': '600001.SH',
            'exposures': [
                self.base_exposure(
                    'biz-v1',
                    verification_status='verified',
                    revenue_exposure_pct=25,
                    profit_contribution_pct=30,
                    supply_tier='tier_1',
                    global_alignment='global_supply_chain',
                    customer_anchors=['客户A'],
                ),
            ],
        })
        # Tier 2: unverified + quantified (higher pct must NEVER outrank Tier 1)
        self.write_company('c2.md', {
            'company_id': 'c-unverified-high',
            'name': '未核验高估',
            'market': 'US',
            'ticker': 'ESTH',
            'exposures': [
                self.base_exposure(
                    'biz-u1',
                    verification_status='unverified',
                    revenue_exposure_pct=95,
                ),
            ],
        })
        # Tier 3: missing revenue_exposure_pct, disputed, outdated
        self.write_company('c3.md', {
            'company_id': 'c-unquantified',
            'name': '未量化厂商',
            'market': 'HK',
            'ticker': '00700.HK',
            'exposures': [
                self.base_exposure(
                    'biz-nq',
                    verification_status='verified',
                ),
            ],
        })
        self.write_company('c4.md', {
            'company_id': 'c-disputed',
            'name': '争议厂商',
            'market': 'CN-A',
            'ticker': '000002.SZ',
            'exposures': [
                self.base_exposure(
                    'biz-disp',
                    verification_status='disputed',
                    revenue_exposure_pct=90,
                ),
            ],
        })
        self.write_company('c5.md', {
            'company_id': 'c-outdated',
            'name': '过期厂商',
            'market': 'CN-A',
            'ticker': '300003.SZ',
            'exposures': [
                self.base_exposure(
                    'biz-old',
                    verification_status='outdated',
                    revenue_exposure_pct=88,
                ),
            ],
        })
        # Adjacent exposure: must be excluded by default
        self.write_company('c6.md', {
            'company_id': 'c-adjacent',
            'name': '相邻业务公司',
            'market': 'PRIVATE',
            'ticker': None,
            'exposures': [
                self.base_exposure(
                    'biz-adj',
                    role='adjacent',
                    verification_status='verified',
                    revenue_exposure_pct=99,
                ),
            ],
        })

        data = self.query_json('--node', self.node_a, '--pure-plays', '--json')

        self.assertIn('tiers', data)
        self.assertFalse(data['include_adjacent'])
        self.assertIn('ranking_policy', data)
        self.assertIn('notice', data)

        tiers = data['tiers']
        self.assertEqual(
            [e['company_id'] for e in tiers['tier_1_verified_quantified']],
            ['c-verified-low'],
        )
        self.assertEqual(
            [e['company_id'] for e in tiers['tier_2_unverified_estimated']],
            ['c-unverified-high'],
        )
        self.assertEqual(
            [e['company_id'] for e in tiers['tier_3_unquantified_or_disputed']],
            ['c-disputed', 'c-outdated', 'c-unquantified'],
        )
        # Adjacent excluded by default; compatible flat companies list follows tier order.
        self.assertEqual(
            [e['company_id'] for e in data['companies']],
            ['c-verified-low', 'c-unverified-high', 'c-disputed', 'c-outdated', 'c-unquantified'],
        )
        self.assertFalse(data['ranking_policy']['tier_3_ranked'])


    def test_intra_tier_sorting_intervals_and_tie_breakers(self):
        # All in Tier 1 to test full multi-level tie-breaking and interval preservation.
        # Midpoints:
        #   rev-top: [40, 60] -> mid 50
        #   rev-mid-profit-high: [20, 40] -> mid 30, profit [30, 50] (mid 40)
        #   rev-mid-profit-zero: 30 -> mid 30, profit 0
        #   rev-mid-profit-none-t1: [10, 50] -> mid 30, profit None, supply_tier tier_1
        #   rev-mid-profit-none-t2: 30 -> mid 30, profit None, supply_tier tier_2
        #   rev-mid-profit-none-sub: 30 -> mid 30, profit None, supply_tier sub_contractor
        #   rev-mid-profit-none-unk-a (2 exposures): 30 -> mid 30, profit None, supply_tier None, company_id 'co-a', biz-1 & biz-2
        #   rev-mid-profit-none-unk-b: 30 -> mid 30, profit None, supply_tier None, company_id 'co-b'
        self.write_company('top.md', {
            'company_id': 'co-z-top',
            'name': '最高营收区间',
            'market': 'CN-A',
            'ticker': '600010.SH',
            'exposures': [self.base_exposure('biz-top', verification_status='verified', revenue_exposure_pct=[40, 60])],
        })
        self.write_company('mid_p_high.md', {
            'company_id': 'co-y-profit',
            'name': '中值同分高利润',
            'market': 'CN-A',
            'ticker': '600011.SH',
            'exposures': [self.base_exposure(
                'biz-ph', verification_status='verified',
                revenue_exposure_pct=[20, 40], profit_contribution_pct=[30, 50],
            )],
        })
        self.write_company('mid_p_zero.md', {
            'company_id': 'co-x-pzero',
            'name': '利润为零排在缺失前',
            'market': 'CN-A',
            'ticker': '600012.SH',
            'exposures': [self.base_exposure(
                'biz-pz', verification_status='verified',
                revenue_exposure_pct=30, profit_contribution_pct=0,
            )],
        })
        self.write_company('mid_t1.md', {
            'company_id': 'co-w-t1',
            'name': '一级供应',
            'market': 'CN-A',
            'ticker': '600013.SH',
            'exposures': [self.base_exposure(
                'biz-t1', verification_status='verified',
                revenue_exposure_pct=[10, 50], supply_tier='tier_1',
            )],
        })
        self.write_company('mid_t2.md', {
            'company_id': 'co-v-t2',
            'name': '二级供应',
            'market': 'CN-A',
            'ticker': '600014.SH',
            'exposures': [self.base_exposure(
                'biz-t2', verification_status='verified',
                revenue_exposure_pct=30, supply_tier='tier_2',
            )],
        })
        self.write_company('mid_sub.md', {
            'company_id': 'co-u-sub',
            'name': '分包商',
            'market': 'CN-A',
            'ticker': '600015.SH',
            'exposures': [self.base_exposure(
                'biz-sub', verification_status='verified',
                revenue_exposure_pct=30, supply_tier='sub_contractor',
            )],
        })
        self.write_company('mid_unk_b.md', {
            'company_id': 'co-b',
            'name': '未知层级B',
            'market': 'CN-A',
            'ticker': '600016.SH',
            'exposures': [self.base_exposure(
                'biz-1', verification_status='verified',
                revenue_exposure_pct=30,
            )],
        })
        self.write_company('mid_unk_a.md', {
            'company_id': 'co-a',
            'name': '未知层级A',
            'market': 'CN-A',
            'ticker': '600017.SH',
            'exposures': [
                self.base_exposure('biz-2', verification_status='verified', revenue_exposure_pct=30),
                self.base_exposure('biz-1', verification_status='verified', revenue_exposure_pct=30),
            ],
        })

        # Tier 2 sorting check (same rules)
        self.write_company('t2_low.md', {
            'company_id': 'co-t2-a',
            'name': '估算低',
            'market': 'US',
            'ticker': 'LOWE',
            'exposures': [self.base_exposure('biz-low', verification_status='unverified', revenue_exposure_pct=[10, 20])],
        })
        self.write_company('t2_high.md', {
            'company_id': 'co-t2-z',
            'name': '估算高',
            'market': 'US',
            'ticker': 'HIGE',
            'exposures': [self.base_exposure('biz-high', verification_status='unverified', revenue_exposure_pct=[60, 80])],
        })

        # Tier 3: must ignore revenue_exposure_pct and sort strictly by (company_id, business_id) ASC
        self.write_company('t3_z.md', {
            'company_id': 'co-t3-z',
            'name': '争议高营收',
            'market': 'CN-A',
            'ticker': '600020.SH',
            'exposures': [self.base_exposure('biz-z', verification_status='disputed', revenue_exposure_pct=99)],
        })
        self.write_company('t3_a.md', {
            'company_id': 'co-t3-a',
            'name': '未量化靠前',
            'market': 'CN-A',
            'ticker': '600021.SH',
            'exposures': [
                self.base_exposure('biz-b', verification_status='verified'),
                self.base_exposure('biz-a', verification_status='verified'),
            ],
        })

        data = self.query_json('--node', self.node_a, '--pure-plays', '--json')

        t1 = data['tiers']['tier_1_verified_quantified']
        self.assertEqual(
            [(e['company_id'], e['business_id']) for e in t1],
            [
                ('co-z-top', 'biz-top'),
                ('co-y-profit', 'biz-ph'),
                ('co-x-pzero', 'biz-pz'),
                ('co-w-t1', 'biz-t1'),
                ('co-v-t2', 'biz-t2'),
                ('co-u-sub', 'biz-sub'),
                ('co-a', 'biz-1'),
                ('co-a', 'biz-2'),
                ('co-b', 'biz-1'),
            ],
        )
        # Intervals preserved intact, never collapsed to midpoint
        self.assertEqual(t1[0]['revenue_exposure_pct'], [40, 60])
        self.assertEqual(t1[1]['revenue_exposure_pct'], [20, 40])
        self.assertEqual(t1[1]['profit_contribution_pct'], [30, 50])
        self.assertEqual(t1[3]['revenue_exposure_pct'], [10, 50])

        t2 = data['tiers']['tier_2_unverified_estimated']
        self.assertEqual([e['company_id'] for e in t2], ['co-t2-z', 'co-t2-a'])
        self.assertEqual(t2[0]['revenue_exposure_pct'], [60, 80])

        t3 = data['tiers']['tier_3_unquantified_or_disputed']
        self.assertEqual(
            [(e['company_id'], e['business_id']) for e in t3],
            [('co-t3-a', 'biz-a'), ('co-t3-a', 'biz-b'), ('co-t3-z', 'biz-z')],
        )
        self.assertFalse(data['tier_metadata']['tier_3_unquantified_or_disputed']['ranked_by_purity'])
        self.assertIn('未参与纯度排序', data['tier_3_notice'])

    def test_legacy_only_card_goes_to_tier_3(self):
        kb = self.temp / 'legacy-kb'
        shutil.copytree(ROOT / 'tests/fixtures/investrag-kb', kb)
        (kb / '02_knowledge/companies/900002_示例设备.md').write_text(
            '---\ncompany_id: legacy-demo\nname: 旧卡公司\nticker: 600888.SH\n'
            'chain_nodes: [ssb.equip.sinter]\n---\n',
            encoding='utf-8',
        )
        proc = subprocess.run(
            [sys.executable, '-m', 'ontology.cli', 'query', str(kb),
             '--node', 'ssb.equip.sinter', '--pure-plays', '--json'],
            cwd=ROOT, text=True, capture_output=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        t3_ids = [e['company_id'] for e in data['tiers']['tier_3_unquantified_or_disputed']]
        self.assertIn('legacy-demo', t3_ids)
        legacy_entry = next(e for e in data['tiers']['tier_3_unquantified_or_disputed'] if e['company_id'] == 'legacy-demo')
        self.assertTrue(legacy_entry['legacy'])
        self.assertEqual(legacy_entry['market'], 'CN-A')

    def test_include_adjacent_toggle_and_validation(self):
        self.write_company('direct.md', {
            'company_id': 'co-direct',
            'name': '直接业务厂商',
            'market': 'CN-A',
            'ticker': '600100.SH',
            'exposures': [self.base_exposure('biz-d', role='direct', verification_status='verified', revenue_exposure_pct=40)],
        })
        self.write_company('adj.md', {
            'company_id': 'co-adj',
            'name': '相邻业务厂商',
            'market': 'HK',
            'ticker': '00981.HK',
            'exposures': [self.base_exposure('biz-a', role='adjacent', verification_status='verified', revenue_exposure_pct=80)],
        })

        without_adj = self.query_json('--node', self.node_a, '--pure-plays', '--json')
        self.assertFalse(without_adj['include_adjacent'])
        self.assertEqual([e['company_id'] for e in without_adj['tiers']['tier_1_verified_quantified']], ['co-direct'])

        with_adj = self.query_json('--node', self.node_a, '--pure-plays', '--include-adjacent', '--json')
        self.assertTrue(with_adj['include_adjacent'])
        t1 = with_adj['tiers']['tier_1_verified_quantified']
        self.assertEqual([(e['company_id'], e['role']) for e in t1], [('co-adj', 'adjacent'), ('co-direct', 'direct')])

        bad = self.cli('--node', self.node_a, '--include-adjacent', '--json')
        self.assertNotEqual(bad.returncode, 0)
        self.assertEqual(bad.stdout, '')
        self.assertIn('--include-adjacent', bad.stderr)

    def test_terminal_table_output_without_json(self):
        self.write_company('t1.md', {
            'company_id': 'co-t1',
            'name': '已核验龙头',
            'market': 'CN-A',
            'ticker': '600001.SH',
            'exposures': [self.base_exposure(
                'biz-t1',
                verification_status='verified',
                revenue_exposure_pct=[20, 40],
                profit_contribution_pct=[15, 25],
                supply_tier='tier_1',
                commercial='在售',
                global_alignment='global_supply_chain',
                customer_anchors=['客户A', '客户B'],
            )],
        })
        self.write_company('t2.md', {
            'company_id': 'co-t2',
            'name': '未核验估算商',
            'market': 'US',
            'ticker': 'ESTM',
            'exposures': [self.base_exposure(
                'biz-t2',
                verification_status='unverified',
                revenue_exposure_pct=75,
                supply_tier='tier_2',
                commercial='试产',
                global_alignment='domestic_substitution',
            )],
        })
        self.write_company('t3.md', {
            'company_id': 'co-t3',
            'name': '未量化民营',
            'market': 'PRIVATE',
            'ticker': None,
            'exposures': [self.base_exposure(
                'biz-t3',
                verification_status='disputed',
                revenue_exposure_pct=90,
            )],
        })
        self.write_company('adj.md', {
            'company_id': 'co-adj',
            'name': '相邻业务商',
            'market': 'HK',
            'ticker': '00700.HK',
            'exposures': [self.base_exposure(
                'biz-adj',
                role='adjacent',
                verification_status='verified',
                revenue_exposure_pct=55,
            )],
        })

        proc = self.cli('--node', self.node_a, '--pure-plays')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        with self.assertRaises(json.JSONDecodeError):
            json.loads(out)

        idx_t1 = out.index('Tier 1')
        idx_t2 = out.index('Tier 2')
        idx_t3 = out.index('Tier 3')
        self.assertLess(idx_t1, idx_t2)
        self.assertLess(idx_t2, idx_t3)
        self.assertIn('未参与纯度排序', out)
        # All required columns and values present; interval preserved intact
        for token in (
            '已核验龙头', '600001.SH', 'CN-A', 'direct', 'verified',
            '[20, 40]%', '[15, 25]%', 'tier_1', '在售', 'global_supply_chain', '客户A, 客户B',
            '未核验估算商', 'ESTM', '75%', 'tier_2', '试产', 'domestic_substitution',
            '未量化民营', 'PRIVATE', 'disputed', '90%', '不构成投资建议',
        ):
            self.assertIn(token, out)
        self.assertNotIn('相邻业务商', out)

        proc_adj = self.cli('--node', self.node_a, '--pure-plays', '--include-adjacent')
        self.assertEqual(proc_adj.returncode, 0, proc_adj.stderr)
        self.assertIn('相邻业务商', proc_adj.stdout)
        self.assertIn('00700.HK', proc_adj.stdout)
        self.assertIn('adjacent', proc_adj.stdout)

    def test_stage_filter_empty_pure_plays_table_and_json(self):
        self.config['nodes'][0]['stage'] = 'mature'
        self.config_path.write_text(yaml.safe_dump(self.config, allow_unicode=True), encoding='utf-8')
        self.write_company('c1.md', {
            'company_id': 'co-1',
            'name': '成熟厂商',
            'market': 'CN-A',
            'ticker': '600001.SH',
            'exposures': [self.base_exposure('biz-1', verification_status='verified', revenue_exposure_pct=50)],
        })
        data = self.query_json('--node', self.node_a, '--stage', 'R&D', '--pure-plays', '--json')
        self.assertEqual(data['companies'], [])
        self.assertEqual(data['tiers']['tier_1_verified_quantified'], [])

        table = self.cli('--node', self.node_a, '--stage', 'R&D', '--pure-plays')
        self.assertEqual(table.returncode, 0, table.stderr)
        self.assertIn('Tier 1', table.stdout)
        self.assertIn('无记录', table.stdout)

if __name__ == '__main__':
    unittest.main()
