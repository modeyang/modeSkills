"""CLI black-box tests for the read-only Watchlist Contract (`watchlist` command)."""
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


def update_yaml(path: Path, mutator):
    doc = yaml.safe_load(path.read_text(encoding='utf-8'))
    mutator(doc)
    path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding='utf-8')


class WatchlistCliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='to-ontology-watchlist-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo-ontology'
        self.energy = self.base / 'demo-energy'
        shutil.copytree(DEMO, self.demo)
        shutil.copytree(DEMO_ENERGY, self.energy)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, '-m', 'ontology.cli', *map(str, args)],
            cwd=self.base,
            env=dict(os.environ, PYTHONPATH=str(ROOT)),
            text=True,
            capture_output=True,
        )

    def assert_no_host_paths(self, text: str):
        self.assertIsNone(HOST_PATH_RE.search(text), f'host path leaked in output: {text[:400]}')
        self.assertNotIn(str(self.base), text)
        self.assertNotIn(str(self.base.resolve()), text)

    def test_basic_contract_multi_ontology_dedup_and_intervals(self):
        # Same CN-A company appears across demo-ontology and demo-energy with dual listing
        write_card(
            self.demo / 'companies/shared_cna.md',
            {
                'company_id': 'shared-a',
                'name': '双本体示例科技',
                'market': 'CN-A',
                'ticker': '688629.SH',
                'listings': [{'market': 'HK', 'ticker': '0700.HK'}],
                'exposures': [
                    {
                        'business_id': 'shared-vision',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '25%-35%',
                        'revenue_exposure_pct': [25, 35],
                        'profit_contribution_pct': [15, 20],
                        'supply_tier': 'tier_1',
                        'customer_anchors': ['头部客户A'],
                        'global_alignment': 'domestic_substitution',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        write_card(
            self.energy / 'companies/shared_hk.md',
            {
                'company_id': 'shared-hk-alias',
                'name': '双本体示例科技',
                'market': 'HK',
                'ticker': '700.HK',
                'exposures': [
                    {
                        'business_id': 'shared-battery',
                        'node': 'energy.store.battery',
                        'role': 'adjacent',
                        'facets': ['scale:site'],
                        'commercial': '验证',
                        'revenue_disclosed': '约10%',
                        'revenue_exposure_pct': 10,
                        'customer_anchors': ['海外大客户B'],
                        'global_alignment': 'global_supply_chain',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )
        # Add a thesis to demo-ontology referencing demo.sense.vision
        update_yaml(
            self.demo / 'ontology.yaml',
            lambda doc: doc.__setitem__(
                'theses',
                [
                    {
                        'id': 'vision-upgrade',
                        'statement': '视觉感知升级驱动国产替代',
                        'critical_path': ['demo.sense.vision', 'demo.compute.controller'],
                        'key_drivers': ['良率提升'],
                        'falsification_triggers': ['导入不及预期'],
                    }
                ],
            ),
        )

        res = self.run_cli(
            'watchlist',
            '--ontology', self.demo,
            '--ontology', self.demo,  # duplicate target must dedup
            '--ontology', self.energy,
            '--json',
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_no_host_paths(res.stdout + res.stderr)
        payload = json.loads(res.stdout)

        self.assertEqual(payload['schema_version'], 1)
        self.assertIn('不构成投资建议', payload['notice'])
        self.assertIn('实时行情', payload['notice'])
        self.assertEqual([o['id'] for o in payload['ontologies']], ['demo-intralogistics', 'demo-energy'])
        self.assertEqual(payload['skipped_ontologies'], [])
        self.assertEqual(payload['filters']['role'], 'all')
        self.assertFalse(payload['filters']['include_external'])
        self.assertEqual(payload['filters']['excluded_node_kinds'], ['sink', 'bridge'])

        # Merged company appears exactly once in items with both listings & both exposures
        merged = [item for item in payload['items'] if item['company_id'] == 'shared-a']
        self.assertEqual(len(merged), 1)
        item = merged[0]
        self.assertEqual(item['name'], '双本体示例科技')
        self.assertEqual(item['ticker'], '688629.SH')
        self.assertEqual(item['market'], 'CN-A')
        listing_keys = {(l['market'], l['normalized_ticker']) for l in item['listings']}
        self.assertEqual(listing_keys, {('CN-A', '688629.SH'), ('HK', '00700.HK')})
        self.assertEqual(item['ontologies'], ['demo-energy', 'demo-intralogistics'])
        self.assertEqual(item['node_ids'], ['demo.sense.vision', 'energy.store.battery'])
        self.assertEqual(item['roles'], ['adjacent', 'direct'])
        self.assertEqual(item['role'], 'direct')
        self.assertEqual(item['global_alignment'], ['domestic_substitution', 'global_supply_chain'])
        self.assertEqual(item['customer_anchors'], ['头部客户A', '海外大客户B'])
        self.assertEqual(item['verification_statuses'], ['unverified', 'verified'])
        self.assertEqual(item['purity_tier'], 'tier_1_verified_quantified')
        self.assertFalse(item['legacy'])
        self.assertEqual(item['thesis_ids'], ['vision-upgrade'])

        # Intervals are preserved intact on exposure summary
        by_bid = {exp['business_id']: exp for exp in item['exposures']}
        self.assertEqual(by_bid['shared-vision']['revenue_exposure_pct'], [25, 35])
        self.assertEqual(by_bid['shared-vision']['profit_contribution_pct'], [15, 20])
        self.assertEqual(by_bid['shared-vision']['purity_tier'], 'tier_1_verified_quantified')
        self.assertEqual(by_bid['shared-vision']['thesis_ids'], ['vision-upgrade'])
        self.assertEqual(by_bid['shared-battery']['purity_tier'], 'tier_2_unverified_estimated')

        # Reverse indices by_node and by_thesis
        self.assertIn('demo.sense.vision', payload['by_node'])
        self.assertIn('shared-a', payload['by_node']['demo.sense.vision']['company_ids'])
        self.assertIn('shared-a', payload['by_node']['demo.sense.vision']['direct_company_ids'])
        self.assertIn('energy.store.battery', payload['by_node'])
        self.assertIn('shared-a', payload['by_node']['energy.store.battery']['adjacent_company_ids'])
        self.assertIn('vision-upgrade', payload['by_thesis'])
        self.assertIn('shared-a', payload['by_thesis']['vision-upgrade']['company_ids'])
        self.assertEqual(payload['external_items'], [])
        self.assertEqual(payload['summary']['item_count'], len(payload['items']))
        self.assertEqual(payload['summary']['external_item_count'], 0)


    def test_node_kind_excludes_sink_and_bridge_and_isolates_external_by_default(self):
        def add_nodes_and_thesis(doc):
            doc['nodes'].extend([
                {
                    'id': 'demo.act.cloud_sink',
                    'name': '下游终端需求',
                    'segment': 'act',
                    'node_kind': 'sink',
                    'summary': '下游预算端',
                    'bottleneck': '预算周期',
                    'facets': ['form:box'],
                },
                {
                    'id': 'demo.compute.cross_bridge',
                    'name': '跨本体桥接',
                    'segment': 'compute',
                    'node_kind': 'bridge',
                    'summary': '跨行业桥接节点',
                    'bottleneck': '接口标准',
                    'facets': ['form:box'],
                },
                {
                    'id': 'demo.sense.overseas_ext',
                    'name': '海外对标感知芯片',
                    'segment': 'sense',
                    'node_kind': 'external',
                    'summary': '海外核心对标',
                    'bottleneck': '出口管制',
                    'facets': ['form:box'],
                },
            ])
            doc['theses'] = [
                {
                    'id': 'ext-vs-supply',
                    'statement': '本土感知追赶海外标杆',
                    'critical_path': ['demo.sense.vision', 'demo.sense.overseas_ext', 'demo.act.cloud_sink'],
                    'key_drivers': ['国产替代'],
                    'falsification_triggers': ['技术差距拉大'],
                }
            ]

        update_yaml(self.demo / 'ontology.yaml', add_nodes_and_thesis)

        write_card(
            self.demo / 'companies/sink_only.md',
            {
                'company_id': 'sink-co',
                'name': '终端需求方示例',
                'market': 'US',
                'ticker': 'SINK',
                'exposures': [
                    {
                        'business_id': 'sink-b1',
                        'node': 'demo.act.cloud_sink',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '100%',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        write_card(
            self.demo / 'companies/bridge_only.md',
            {
                'company_id': 'bridge-co',
                'name': '桥接噪音方示例',
                'market': 'CN-A',
                'ticker': '600001.SH',
                'exposures': [
                    {
                        'business_id': 'bridge-b1',
                        'node': 'demo.compute.cross_bridge',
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
            self.demo / 'companies/external_only.md',
            {
                'company_id': 'ext-leader',
                'name': '海外龙头示例',
                'market': 'US',
                'ticker': 'NVDA',
                'exposures': [
                    {
                        'business_id': 'ext-b1',
                        'node': 'demo.sense.overseas_ext',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '80%',
                        'revenue_exposure_pct': 80,
                        'global_alignment': 'global_supply_chain',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        write_card(
            self.demo / 'companies/hybrid_co.md',
            {
                'company_id': 'hybrid-co',
                'name': '跨供给外部混合示例',
                'market': 'HK',
                'ticker': '0981.HK',
                'exposures': [
                    {
                        'business_id': 'hybrid-supply',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '40%',
                        'revenue_exposure_pct': 40,
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    },
                    {
                        'business_id': 'hybrid-ext',
                        'node': 'demo.sense.overseas_ext',
                        'role': 'adjacent',
                        'facets': ['form:box'],
                        'commercial': '验证',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    },
                ],
            },
        )

        # Default mode: sink & bridge excluded; external isolated in external_items
        res_default = self.run_cli('watchlist', '--ontology', self.demo)
        self.assertEqual(res_default.returncode, 0, res_default.stderr)
        self.assert_no_host_paths(res_default.stdout + res_default.stderr)
        p_def = json.loads(res_default.stdout)

        main_ids = {item['company_id'] for item in p_def['items']}
        ext_ids = {item['company_id'] for item in p_def['external_items']}
        self.assertNotIn('sink-co', main_ids | ext_ids)
        self.assertNotIn('bridge-co', main_ids | ext_ids)
        self.assertNotIn('demo.act.cloud_sink', p_def['by_node'])
        self.assertNotIn('demo.compute.cross_bridge', p_def['by_node'])
        self.assertNotIn('demo.sense.overseas_ext', p_def['by_node'])
        self.assertNotIn('ext-leader', main_ids)
        self.assertEqual(ext_ids, {'ext-leader', 'hybrid-co'})

        hybrid_main = next(i for i in p_def['items'] if i['company_id'] == 'hybrid-co')
        self.assertEqual([e['node_kind'] for e in hybrid_main['exposures']], ['supply'])
        hybrid_ext = next(i for i in p_def['external_items'] if i['company_id'] == 'hybrid-co')
        self.assertEqual([e['node_kind'] for e in hybrid_ext['exposures']], ['external'])
        self.assertNotIn('ext-leader', p_def['by_thesis']['ext-vs-supply']['company_ids'])

        # --include-external mode: external merged into items & reverse indices; sink/bridge still excluded
        res_inc = self.run_cli('watchlist', '--ontology', self.demo, '--include-external')
        self.assertEqual(res_inc.returncode, 0, res_inc.stderr)
        p_inc = json.loads(res_inc.stdout)
        self.assertTrue(p_inc['filters']['include_external'])

        inc_main_ids = {item['company_id'] for item in p_inc['items']}
        self.assertNotIn('sink-co', inc_main_ids)
        self.assertNotIn('bridge-co', inc_main_ids)
        self.assertIn('ext-leader', inc_main_ids)
        self.assertIn('demo.sense.overseas_ext', p_inc['by_node'])
        self.assertEqual(p_inc['by_node']['demo.sense.overseas_ext']['node_kind'], 'external')
        self.assertIn('ext-leader', p_inc['by_thesis']['ext-vs-supply']['company_ids'])

        hybrid_merged = next(i for i in p_inc['items'] if i['company_id'] == 'hybrid-co')
        self.assertEqual({e['node_kind'] for e in hybrid_merged['exposures']}, {'supply', 'external'})

    def test_filters_individual_and_combined_including_facet_syntax_dual_listing_and_private(self):
        # Add route facets to demo-energy and thesis covering energy.store.battery
        def enrich_energy(doc):
            doc['facets'].extend([
                {'id': 'route:lfp', 'label': '磷酸铁锂'},
                {'id': 'route:sodium', 'label': '钠离子'},
            ])
            for node in doc['nodes']:
                if node['id'] == 'energy.store.battery':
                    node['facets'] = ['medium:electric', 'scale:site', 'route:lfp', 'route:sodium']
            doc['theses'] = [
                {
                    'id': 'storage-lfp',
                    'statement': '大储主力磷酸铁锂路线',
                    'critical_path': ['energy.store.battery'],
                    'key_drivers': ['电芯降本'],
                    'falsification_triggers': ['原材料暴涨'],
                },
                {
                    'id': 'solar-capture',
                    'statement': '光能采集效率提升',
                    'critical_path': ['energy.capture.solar'],
                    'key_drivers': ['转换效率'],
                    'falsification_triggers': ['装机放缓'],
                },
            ]

        update_yaml(self.energy / 'ontology.yaml', enrich_energy)

        # Company 1: A+H dual listed, direct, route:lfp on energy.store.battery
        write_card(
            self.energy / 'companies/lfp_ah.md',
            {
                'company_id': 'lfp-ah-co',
                'name': '铁锂两地示例',
                'market': 'CN-A',
                'ticker': '300750.SZ',
                'listings': [{'market': 'HK', 'ticker': '3750.HK'}],
                'exposures': [
                    {
                        'business_id': 'lfp-cell',
                        'node': 'energy.store.battery',
                        'role': 'direct',
                        'facets': ['route:lfp'],
                        'commercial': '在售',
                        'revenue_disclosed': '70%',
                        'revenue_exposure_pct': 70,
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        # Company 2: PRIVATE entity, direct, route:sodium on energy.store.battery
        write_card(
            self.energy / 'companies/sodium_private.md',
            {
                'company_id': 'sodium-priv',
                'name': '钠电未上市示例',
                'market': 'PRIVATE',
                'exposures': [
                    {
                        'business_id': 'sodium-cell',
                        'node': 'energy.store.battery',
                        'role': 'direct',
                        'facets': ['route:sodium'],
                        'commercial': '试产',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )
        # Company 3: US company, adjacent on energy.capture.solar
        write_card(
            self.energy / 'companies/solar_us.md',
            {
                'company_id': 'solar-us-co',
                'name': '海外光伏示例',
                'market': 'US',
                'ticker': 'FSLR',
                'exposures': [
                    {
                        'business_id': 'solar-adj',
                        'node': 'energy.capture.solar',
                        'role': 'adjacent',
                        'facets': ['medium:electric'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )

        # 1. --node filter (repeatable OR)
        res_node = self.run_cli('watchlist', '--ontology', self.energy, '--node', 'energy.capture.solar')
        self.assertEqual(res_node.returncode, 0, res_node.stderr)
        p_node = json.loads(res_node.stdout)
        self.assertEqual([i['company_id'] for i in p_node['items']], ['solar-us-co'])

        # 2. --segment filter
        res_seg = self.run_cli('watchlist', '--ontology', self.energy, '--segment', 'capture')
        self.assertEqual(res_seg.returncode, 0, res_seg.stderr)
        p_seg = json.loads(res_seg.stdout)
        self.assertEqual([i['company_id'] for i in p_seg['items']], ['solar-us-co'])

        # 3. --facet key=value vs key:value, same-dimension non-bleed, cross-dimension inheritance & AND
        res_lfp_eq = self.run_cli('watchlist', '--ontology', self.energy, '--facet', 'route=lfp')
        res_lfp_col = self.run_cli('watchlist', '--ontology', self.energy, '--facet', 'route:lfp')
        self.assertEqual(res_lfp_eq.returncode, 0, res_lfp_eq.stderr)
        self.assertEqual(res_lfp_col.returncode, 0, res_lfp_col.stderr)
        self.assertEqual(res_lfp_eq.stdout, res_lfp_col.stdout)
        p_lfp = json.loads(res_lfp_eq.stdout)
        self.assertIn('lfp-ah-co', [i['company_id'] for i in p_lfp['items']])
        self.assertNotIn('sodium-priv', [i['company_id'] for i in p_lfp['items']])

        # Cross-dimension AND (medium:electric inherited from node + route:sodium on exposure)
        res_and = self.run_cli(
            'watchlist', '--ontology', self.energy,
            '--facet', 'medium=electric',
            '--facet', 'route=sodium',
        )
        self.assertEqual(res_and.returncode, 0, res_and.stderr)
        p_and = json.loads(res_and.stdout)
        self.assertEqual([i['company_id'] for i in p_and['items']], ['sodium-priv'])

        # Same-dimension OR (route=lfp OR route=sodium)
        res_or = self.run_cli(
            'watchlist', '--ontology', self.energy,
            '--facet', 'route=lfp',
            '--facet', 'route=sodium',
        )
        self.assertEqual(res_or.returncode, 0, res_or.stderr)
        p_or = json.loads(res_or.stdout)
        or_ids = {i['company_id'] for i in p_or['items']}
        self.assertTrue({'lfp-ah-co', 'sodium-priv'}.issubset(or_ids))

        # 4. --market filter: dual-listed A+H matches HK; PRIVATE matches without ticker
        res_hk = self.run_cli('watchlist', '--ontology', self.energy, '--market', 'HK')
        self.assertEqual(res_hk.returncode, 0, res_hk.stderr)
        p_hk = json.loads(res_hk.stdout)
        self.assertEqual([i['company_id'] for i in p_hk['items']], ['lfp-ah-co'])

        res_priv = self.run_cli('watchlist', '--ontology', self.energy, '--market', 'PRIVATE')
        self.assertEqual(res_priv.returncode, 0, res_priv.stderr)
        p_priv = json.loads(res_priv.stdout)
        self.assertEqual([i['company_id'] for i in p_priv['items']], ['sodium-priv'])
        priv_item = p_priv['items'][0]
        self.assertIsNone(priv_item['ticker'])
        self.assertEqual(priv_item['market'], 'PRIVATE')
        self.assertEqual(priv_item['listings'], [])
        self.assertEqual(p_priv['by_node']['energy.store.battery']['tickers'], [])

        # 5. --role direct vs adjacent
        res_adj = self.run_cli('watchlist', '--ontology', self.energy, '--role', 'adjacent')
        self.assertEqual(res_adj.returncode, 0, res_adj.stderr)
        p_adj = json.loads(res_adj.stdout)
        self.assertIn('solar-us-co', [i['company_id'] for i in p_adj['items']])
        self.assertNotIn('lfp-ah-co', [i['company_id'] for i in p_adj['items']])

        # 6. --thesis combined with --market and --role
        res_combo = self.run_cli(
            'watchlist', '--ontology', self.energy,
            '--thesis', 'storage-lfp',
            '--market', 'CN-A',
            '--role', 'direct',
            '--segment', 'store',
        )
        self.assertEqual(res_combo.returncode, 0, res_combo.stderr)
        p_combo = json.loads(res_combo.stdout)
        self.assertEqual([i['company_id'] for i in p_combo['items']], ['lfp-ah-co'])
        self.assertEqual(list(p_combo['by_thesis'].keys()), ['storage-lfp'])

        # 7. Invalid facet / empty filter value returns exit code 2
        res_bad = self.run_cli('watchlist', '--ontology', self.energy, '--facet', '=broken')
        self.assertEqual(res_bad.returncode, 2)
        self.assertIn('--facet', res_bad.stderr)

    def test_investrag_manifest_legacy_only_and_skip_invalid(self):
        investrag = self.base / 'investrag-kb'
        shutil.copytree(INVESTRAG_KB, investrag)

        broken = self.base / 'broken-ontology'
        shutil.copytree(DEMO, broken)
        (broken / 'ontology.yaml').write_text('schema_version: [\n', encoding='utf-8')

        manifest = self.base / 'manifest.yaml'
        manifest.write_text(
            yaml.safe_dump(
                {
                    'schema_version': 1,
                    'targets': [
                        {'adapter': 'generic', 'path': 'demo-ontology'},
                        {'adapter': 'generic', 'path': 'broken-ontology'},
                        {
                            'adapter': 'investrag',
                            'investrag_root': 'investrag-kb',
                            'registry': 'investrag-kb/ontology.yaml',
                        },
                    ],
                },
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding='utf-8',
        )

        # Default strict mode fails fast on broken ontology without leaking host paths
        res_fail = self.run_cli('watchlist', '--manifest', manifest)
        self.assertEqual(res_fail.returncode, 1)
        self.assert_no_host_paths(res_fail.stdout + res_fail.stderr)
        self.assertIn('broken-ontology', res_fail.stderr)

        # --skip-invalid succeeds and records skipped_ontologies cleanly
        res_skip = self.run_cli('watchlist', '--manifest', manifest, '--skip-invalid', '--json')
        self.assertEqual(res_skip.returncode, 0, res_skip.stderr)
        self.assert_no_host_paths(res_skip.stdout + res_skip.stderr)
        payload = json.loads(res_skip.stdout)

        self.assertEqual([o['id'] for o in payload['ontologies']], ['demo-intralogistics', 'demo-ssb'])
        self.assertEqual(len(payload['skipped_ontologies']), 1)
        self.assertEqual(payload['skipped_ontologies'][0]['target'], 'generic:broken-ontology')
        self.assertEqual(payload['summary']['skipped_ontology_count'], 1)

        # legacy_only card (900002.DEMO) is indexed with legacy=True, unverified, tier_3
        legacy_items = [i for i in payload['items'] if i['ticker'] == '900002.DEMO']
        self.assertEqual(len(legacy_items), 1)
        legacy_item = legacy_items[0]
        self.assertTrue(legacy_item['legacy'])
        self.assertEqual(legacy_item['verification_statuses'], ['unverified'])
        self.assertEqual(legacy_item['purity_tier'], 'tier_3_unquantified_or_disputed')
        self.assertTrue(all(e['legacy'] for e in legacy_item['exposures']))
        self.assertEqual(
            {e['node'] for e in legacy_item['exposures']},
            {'ssb.equip.sinter', 'ssb.mat.sulfide'},
        )

        # Direct --investrag-root + --registry with --facet route=sulfide hits both modern and legacy cards
        res_sulfide = self.run_cli(
            'watchlist',
            '--investrag-root', investrag,
            '--registry', investrag / 'ontology.yaml',
            '--facet', 'route=sulfide',
        )
        self.assertEqual(res_sulfide.returncode, 0, res_sulfide.stderr)
        p_sulfide = json.loads(res_sulfide.stdout)
        self.assertEqual({i['ticker'] for i in p_sulfide['items']}, {'900001.DEMO', '900002.DEMO', '900003.DEMO'})

        # Adding --role direct narrows to 900001.DEMO (900002.DEMO is only adjacent on ssb.mat.sulfide)
        res_sulfide_direct = self.run_cli(
            'watchlist',
            '--investrag-root', investrag,
            '--registry', investrag / 'ontology.yaml',
            '--facet', 'route=sulfide',
            '--role', 'direct',
        )
        self.assertEqual(res_sulfide_direct.returncode, 0, res_sulfide_direct.stderr)
        p_sulfide_direct = json.loads(res_sulfide_direct.stdout)
        self.assertEqual([i['ticker'] for i in p_sulfide_direct['items']], ['900001.DEMO'])

    def test_deterministic_ordering_empty_result_and_missing_target_error(self):
        # Missing targets returns exit code 2
        res_missing = self.run_cli('watchlist')
        self.assertEqual(res_missing.returncode, 2)
        self.assert_no_host_paths(res_missing.stdout + res_missing.stderr)

        # Two identical runs produce byte-identical JSON
        res1 = self.run_cli('watchlist', '--ontology', self.demo, '--ontology', self.energy)
        res2 = self.run_cli('watchlist', '--ontology', self.demo, '--ontology', self.energy)
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertEqual(res1.stdout, res2.stdout)

        # Reversing target order preserves deterministic sorting of items and reverse indices
        res_rev = self.run_cli('watchlist', '--ontology', self.energy, '--ontology', self.demo)
        self.assertEqual(res_rev.returncode, 0, res_rev.stderr)
        p1 = json.loads(res1.stdout)
        p_rev = json.loads(res_rev.stdout)
        self.assertEqual(p1['items'], p_rev['items'])
        self.assertEqual(p1['external_items'], p_rev['external_items'])
        self.assertEqual(p1['by_node'], p_rev['by_node'])
        self.assertEqual(p1['by_thesis'], p_rev['by_thesis'])

        # Unmatched filter produces stable empty contract
        res_empty = self.run_cli('watchlist', '--ontology', self.demo, '--node', 'demo.sense.nonexistent')
        self.assertEqual(res_empty.returncode, 0, res_empty.stderr)
        p_empty = json.loads(res_empty.stdout)
        self.assertEqual(p_empty['schema_version'], 1)
        self.assertEqual(p_empty['items'], [])
        self.assertEqual(p_empty['external_items'], [])
        self.assertEqual(p_empty['by_node'], {})
        self.assertEqual(p_empty['by_thesis'], {})
        self.assertEqual(p_empty['summary']['item_count'], 0)
        self.assertEqual(p_empty['summary']['node_count'], 0)

        # Filter value resembling a host path is rejected rather than echoed into JSON
        res_host = self.run_cli('watchlist', '--ontology', self.demo, '--node', '/Users/alice/secret')
        self.assertEqual(res_host.returncode, 2)
        self.assert_no_host_paths(res_host.stdout + res_host.stderr)

if __name__ == '__main__':
    unittest.main()
