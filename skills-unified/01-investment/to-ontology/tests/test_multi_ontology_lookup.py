"""CLI black-box tests for multi-ontology loading, security normalization, and lookup."""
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


class MultiOntologyLookupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='to-ontology-lookup-')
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

    def test_generic_multi_ontology_dedup_and_ticker_variants(self):
        # Add CN-A, HK, and US companies into demo-ontology and demo-energy.
        write_card(
            self.demo / 'companies/cna.md',
            {
                'company_id': 'cna-connector',
                'name': '华丰示例科技',
                'market': 'CN-A',
                'ticker': '688629.SH',
                'exposures': [
                    {
                        'business_id': 'cna-vision',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '30%',
                        'revenue_exposure_pct': [25, 35],
                        'profit_contribution_pct': 20,
                        'supply_tier': 'tier_1',
                        'customer_anchors': ['示例客户A'],
                        'global_alignment': 'domestic_substitution',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        write_card(
            self.energy / 'companies/hk_co.md',
            {
                'company_id': 'hk-storage',
                'name': '港股储能示例',
                'market': 'HK',
                'ticker': '0700.HK',
                'exposures': [
                    {
                        'business_id': 'hk-cell',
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
        write_card(
            self.energy / 'companies/us_co.md',
            {
                'company_id': 'us-grid',
                'name': '美股电网示例',
                'market': 'US',
                'ticker': 'NVDA',
                'exposures': [
                    {
                        'business_id': 'us-bms',
                        'node': 'energy.dispatch.manager',
                        'role': 'adjacent',
                        'facets': ['scale:site'],
                        'commercial': '验证',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )

        # Duplicate --ontology flags must be deduplicated cleanly.
        for variant in ('688629.SH', 'SH688629', 'sh688629', '688629'):
            with self.subTest(cna_variant=variant):
                res = self.run_cli(
                    'lookup',
                    '--ontology', self.demo,
                    '--ontology', self.demo,
                    '--ontology', self.energy,
                    '--ticker', variant,
                    '--json',
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assert_no_host_paths(res.stdout + res.stderr)
                payload = json.loads(res.stdout)
                self.assertEqual(payload['status'], 'matched')
                self.assertEqual(payload['normalized_key'], '688629.SH')
                self.assertEqual([o['id'] for o in payload['ontologies']], ['demo-intralogistics', 'demo-energy'])
                self.assertEqual(len(payload['matches']), 1)
                match = payload['matches'][0]
                self.assertEqual(match['company_id'], 'cna-connector')
                self.assertEqual(len(match['exposures_by_ontology']), 1)
                exp = match['exposures_by_ontology'][0]['exposures'][0]
                self.assertEqual(exp['node'], 'demo.sense.vision')
                self.assertEqual(exp['node_kind'], 'supply')
                self.assertEqual(exp['revenue_exposure_pct'], [25, 35])
                self.assertEqual(exp['verification_status'], 'verified')
                self.assertFalse(exp['legacy'])
                self.assertEqual(payload['skipped_ontologies'], [])
                self.assertIn('不构成投资建议', payload['notice'])

        # HK leading zero variants
        for variant in ('0700.HK', '00700.HK', '700.HK', 'HK0700', '00700', '700'):
            with self.subTest(hk_variant=variant):
                res = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', variant)
                self.assertEqual(res.returncode, 0, res.stderr)
                payload = json.loads(res.stdout)
                self.assertEqual(payload['status'], 'matched')
                self.assertEqual(payload['normalized_key'], '00700.HK')
                self.assertEqual(payload['matches'][0]['company_id'], 'hk-storage')

        # US lowercase and synthetic ticker
        for raw, expected_key, expected_id in (
            (' nvda ', 'NVDA', 'us-grid'),
            ('demo-a', 'DEMO-A', 'demo-alpha'),
        ):
            with self.subTest(symbol=raw):
                res = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', raw)
                self.assertEqual(res.returncode, 0, res.stderr)
                payload = json.loads(res.stdout)
                self.assertEqual(payload['status'], 'matched')
                self.assertEqual(payload['normalized_key'], expected_key)
                self.assertEqual(payload['matches'][0]['company_id'], expected_id)

        # Not found
        missing = self.run_cli('lookup', '--ontology', self.demo, '--ticker', '600519.SH', '--json')
        self.assertEqual(missing.returncode, 0, missing.stderr)
        payload = json.loads(missing.stdout)
        self.assertEqual(payload['status'], 'not_found')
        self.assertEqual(payload['normalized_key'], '600519.SH')
        self.assertEqual(payload['matches'], [])
        self.assertEqual(payload['candidates'], [])


    def test_dual_listings_merge_across_ontologies_and_cross_market_ambiguity(self):
        # Dual-listed A+H company present in both ontologies via different primary tickers.
        write_card(
            self.demo / 'companies/dual_a.md',
            {
                'company_id': 'dual-mining-a',
                'name': '紫金示例矿业',
                'market': 'CN-A',
                'ticker': '601899.SH',
                'listings': [{'market': 'HK', 'ticker': '02899.HK'}],
                'exposures': [
                    {
                        'business_id': 'dual-sense',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )
        write_card(
            self.energy / 'companies/dual_h.md',
            {
                'company_id': 'dual-mining-h',
                'name': '紫金示例矿业',
                'market': 'HK',
                'ticker': '2899.HK',
                'exposures': [
                    {
                        'business_id': 'dual-battery',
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

        for query_ticker, expected_key in (
            ('601899', '601899.SH'),
            ('SH601899', '601899.SH'),
            ('2899.HK', '02899.HK'),
            ('02899.HK', '02899.HK'),
            ('2899', '02899.HK'),
        ):
            with self.subTest(dual_ticker=query_ticker):
                res = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', query_ticker)
                self.assertEqual(res.returncode, 0, res.stderr)
                payload = json.loads(res.stdout)
                self.assertEqual(payload['status'], 'matched')
                self.assertEqual(payload['normalized_key'], expected_key)
                self.assertEqual(len(payload['matches']), 1)
                match = payload['matches'][0]
                onto_ids = [item['ontology_id'] for item in match['exposures_by_ontology']]
                self.assertEqual(onto_ids, ['demo-intralogistics', 'demo-energy'])
                listing_keys = {(item['market'], item['normalized_ticker']) for item in match['listings']}
                self.assertEqual(listing_keys, {('CN-A', '601899.SH'), ('HK', '02899.HK')})

        # Cross-market bare numeric ambiguity: 6-digit CN-A vs KR, and 4-digit TW vs HK.
        write_card(
            self.demo / 'companies/cna_005930.md',
            {
                'company_id': 'cna-005930',
                'name': '深圳示例电子',
                'market': 'CN-A',
                'ticker': '005930.SZ',
                'exposures': [
                    {
                        'business_id': 'sz-ctrl',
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
            self.energy / 'companies/kr_005930.md',
            {
                'company_id': 'kr-005930',
                'name': '韩国示例半导体',
                'market': 'KR',
                'ticker': '005930',
                'exposures': [
                    {
                        'business_id': 'kr-batt',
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
        write_card(
            self.demo / 'companies/tw_2330.md',
            {
                'company_id': 'tw-2330',
                'name': '台湾示例晶圆',
                'market': 'TW',
                'ticker': '2330',
                'exposures': [
                    {
                        'business_id': 'tw-ctrl',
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
            self.energy / 'companies/hk_2330.md',
            {
                'company_id': 'hk-2330',
                'name': '港股示例电池',
                'market': 'HK',
                'ticker': '02330.HK',
                'exposures': [
                    {
                        'business_id': 'hk-2330-batt',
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

        # Bare 005930 is ambiguous without market hint
        amb6 = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', '005930')
        self.assertEqual(amb6.returncode, 0, amb6.stderr)
        payload = json.loads(amb6.stdout)
        self.assertEqual(payload['status'], 'ambiguous')
        self.assertEqual(payload['matches'], [])
        self.assertEqual({c['company_id'] for c in payload['candidates']}, {'cna-005930', 'kr-005930'})

        # Disambiguated by --market or explicit suffix
        for args, expected_id, expected_key in (
            (('--ticker', '005930', '--market', 'CN-A'), 'cna-005930', '005930.SZ'),
            (('--ticker', '005930.SZ'), 'cna-005930', '005930.SZ'),
            (('--ticker', '005930', '--market', 'KR'), 'kr-005930', '005930'),
        ):
            with self.subTest(disambig=args):
                res = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, *args)
                self.assertEqual(res.returncode, 0, res.stderr)
                p_out = json.loads(res.stdout)
                self.assertEqual(p_out['status'], 'matched')
                self.assertEqual(p_out['normalized_key'], expected_key)
                self.assertEqual(p_out['matches'][0]['company_id'], expected_id)

        # Bare 2330 is ambiguous between TW 2330 and HK 02330.HK
        amb4 = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', '2330')
        self.assertEqual(amb4.returncode, 0, amb4.stderr)
        payload = json.loads(amb4.stdout)
        self.assertEqual(payload['status'], 'ambiguous')
        self.assertEqual({c['company_id'] for c in payload['candidates']}, {'tw-2330', 'hk-2330'})

        res_tw = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', '2330', '--market', 'TW')
        self.assertEqual(json.loads(res_tw.stdout)['matches'][0]['company_id'], 'tw-2330')
        res_hk = self.run_cli('lookup', '--ontology', self.demo, '--ontology', self.energy, '--ticker', '2330.HK')
        self.assertEqual(json.loads(res_hk.stdout)['matches'][0]['company_id'], 'hk-2330')

    def test_query_private_entity_depth_neighbors_and_linked_theses(self):
        # Add a thesis touching demo.compute.controller and demo.act.motion, plus a PRIVATE entity on demo.compute.controller.
        cfg_path = self.demo / 'ontology.yaml'
        cfg = yaml.safe_load(cfg_path.read_text(encoding='utf-8'))
        cfg['theses'] = [
            {
                'id': 'controller-bottleneck',
                'statement': '控制器决定整机响应延迟上限',
                'critical_path': ['demo.compute.controller', 'demo.act.motion'],
                'key_drivers': ['实时总线渗透率'],
                'falsification_triggers': ['通用MCU替代专用控制器'],
            },
            {
                'id': 'vision-only-thesis',
                'statement': '仅涉及视觉感知节点',
                'critical_path': ['demo.sense.vision'],
                'key_drivers': ['镜头降本'],
                'falsification_triggers': ['激光雷达全面替代'],
            },
        ]
        cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding='utf-8')

        write_card(
            self.demo / 'companies/private_co.md',
            {
                'company_id': 'private-ctrl-lab',
                'name': '非上市核心控制实验室',
                'market': 'PRIVATE',
                'ticker': None,
                'exposures': [
                    {
                        'business_id': 'priv-ctrl',
                        'node': 'demo.compute.controller',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '试产',
                        'revenue_disclosed': '未披露',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-20',
                        'verification_status': 'verified',
                    }
                ],
            },
        )

        # Query by Chinese company name with default depth=0
        by_name = self.run_cli('lookup', '--ontology', self.demo, '--query', '非上市核心控制实验室', '--json')
        self.assertEqual(by_name.returncode, 0, by_name.stderr)
        self.assert_no_host_paths(by_name.stdout + by_name.stderr)
        payload = json.loads(by_name.stdout)
        self.assertEqual(payload['status'], 'matched')
        self.assertEqual(payload['query_type'], 'query')
        self.assertEqual(payload['depth'], 0)
        self.assertEqual(len(payload['matches']), 1)
        match = payload['matches'][0]
        self.assertEqual(match['company_id'], 'private-ctrl-lab')
        self.assertEqual(match['market'], 'PRIVATE')
        self.assertIsNone(match['ticker'])
        self.assertEqual(match['listings'], [])
        exp = match['exposures_by_ontology'][0]['exposures'][0]
        self.assertEqual(exp['upstream'], [])
        self.assertEqual(exp['downstream'], [])
        self.assertEqual([t['id'] for t in exp['theses']], ['controller-bottleneck'])
        self.assertEqual([t['id'] for t in match['exposures_by_ontology'][0]['theses']], ['controller-bottleneck'])

        # Query by company_id with --depth 1 expands directed supply upstream/downstream neighbors.
        # In demo-ontology/edges.json: demo.sense.vision --feeds--> demo.compute.controller --feeds--> demo.act.motion
        by_id = self.run_cli('lookup', '--ontology', self.demo, '--query', 'private-ctrl-lab', '--depth', '1')
        self.assertEqual(by_id.returncode, 0, by_id.stderr)
        payload1 = json.loads(by_id.stdout)
        self.assertEqual(payload1['status'], 'matched')
        self.assertEqual(payload1['depth'], 1)
        exp1 = payload1['matches'][0]['exposures_by_ontology'][0]['exposures'][0]
        self.assertEqual([n['id'] for n in exp1['upstream']], ['demo.sense.vision'])
        self.assertEqual([n['id'] for n in exp1['downstream']], ['demo.act.motion'])
        self.assertEqual(exp1['upstream'][0]['distance'], 1)
        self.assertEqual(exp1['downstream'][0]['distance'], 1)

        # Partial name query matches case-insensitively and unknown query returns not_found
        partial = self.run_cli('lookup', '--ontology', self.demo, '--query', '核心控制')
        self.assertEqual(partial.returncode, 0, partial.stderr)
        self.assertEqual(json.loads(partial.stdout)['matches'][0]['company_id'], 'private-ctrl-lab')

        not_found = self.run_cli('lookup', '--ontology', self.demo, '--query', '不存在的公司')
        self.assertEqual(not_found.returncode, 0, not_found.stderr)
        self.assertEqual(json.loads(not_found.stdout)['status'], 'not_found')

        # Negative depth is rejected with exit code 2
        bad_depth = self.run_cli('lookup', '--ontology', self.demo, '--query', 'private-ctrl-lab', '--depth', '-1')
        self.assertEqual(bad_depth.returncode, 2)

    def _setup_investrag_multi_registry(self):
        kb = self.base / 'investrag-kb'
        shutil.copytree(INVESTRAG_KB, kb)
        reg_dir = self.base / 'registries'
        (reg_dir / 'ssb').mkdir(parents=True)
        shutil.copyfile(kb / 'ontology.yaml', reg_dir / 'ssb/ontology.yaml')

        # Second industry config sharing the same investrag knowledge base
        opt_cfg = {
            'schema_version': 1,
            'id': 'demo-opt',
            'root': 'opt',
            'title': '合成示例：光模块',
            'subtitle': '合成数据 · 第二行业',
            'adapter': 'investrag',
            'allow_missing_edges': True,
            'segments': [{'id': 'chip', 'label': '芯片', 'short': '芯片'}],
            'facets': [{'id': 'speed:800g', 'label': '800G'}],
            'nodes': [
                {
                    'id': 'opt.chip.dsp',
                    'name': '光模块DSP',
                    'segment': 'chip',
                    'summary': '合成DSP节点',
                    'bottleneck': '先进制程',
                    'facets': ['speed:800g'],
                }
            ],
            'paths': {
                'sources': '01_sources/raw',
                'source_index': '01_sources/source_index',
                'extracted': '01_sources/extracted',
                'companies': '02_knowledge/companies',
                'concepts': '02_knowledge/concepts',
                'concept': '02_knowledge/concepts/concept_合成固态电池本体.md',
                'edges': '02_knowledge/_generated/opt_edges.json',
                'output': 'dist',
            },
        }
        (kb / '02_knowledge/_generated/opt_edges.json').write_text('{"edges": []}', encoding='utf-8')
        (reg_dir / 'opt.yaml').write_text(
            yaml.safe_dump(opt_cfg, allow_unicode=True, sort_keys=False),
            encoding='utf-8',
        )

        # Shared company card participating in both investrag industries (ssb + opt)
        write_card(
            kb / '02_knowledge/companies/688629_跨行业示例.md',
            {
                'code': '688629.SH',
                'market': 'CN-A',
                'name': '跨行业示例光电',
                'exposures': [
                    {
                        'business_id': 'ssb-powder',
                        'node': 'ssb.mat.powder',
                        'role': 'direct',
                        'facets': ['route:sulfide'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['01_sources/extracted/2026-01-01_synthetic_ssb_extracted.md'],
                        'as_of': '2026-01-05',
                        'verification_status': 'verified',
                    },
                    {
                        'business_id': 'opt-dsp',
                        'node': 'opt.chip.dsp',
                        'role': 'adjacent',
                        'facets': ['speed:800g'],
                        'commercial': '验证',
                        'revenue_disclosed': '未知',
                        'evidence': ['01_sources/extracted/2026-01-01_synthetic_ssb_extracted.md'],
                        'as_of': '2026-01-05',
                        'verification_status': 'unverified',
                    },
                ],
            },
        )
        return kb, reg_dir

    def test_investrag_registry_scan_mixed_targets_and_legacy_only_cards(self):
        kb, reg_dir = self._setup_investrag_multi_registry()
        # Same CN-A ticker also exists in standalone generic demo-ontology
        write_card(
            self.demo / 'companies/shared_688629.md',
            {
                'company_id': 'generic-688629',
                'name': '跨行业示例光电',
                'market': 'CN-A',
                'ticker': 'SH688629',
                'exposures': [
                    {
                        'business_id': 'demo-vision',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-05',
                        'verification_status': 'verified',
                    }
                ],
            },
        )

        # Combine --ontology, --investrag-root + directory --registry + duplicate file --registry
        res = self.run_cli(
            'lookup',
            '--ontology', self.demo,
            '--investrag-root', kb,
            '--registry', reg_dir,
            '--registry', reg_dir / 'ssb/ontology.yaml',
            '--ticker', '688629',
            '--json',
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_no_host_paths(res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload['status'], 'matched')
        self.assertEqual(payload['normalized_key'], '688629.SH')
        self.assertEqual([o['id'] for o in payload['ontologies']], ['demo-intralogistics', 'demo-opt', 'demo-ssb'])
        self.assertEqual(len(payload['matches']), 1)
        by_onto = {item['ontology_id']: item for item in payload['matches'][0]['exposures_by_ontology']}
        self.assertEqual(set(by_onto), {'demo-intralogistics', 'demo-opt', 'demo-ssb'})
        self.assertEqual(by_onto['demo-opt']['exposures'][0]['node'], 'opt.chip.dsp')
        self.assertEqual(by_onto['demo-ssb']['exposures'][0]['node'], 'ssb.mat.powder')

        # Lookup legacy_only card 900002.DEMO -> must enforce legacy=True and verification_status=unverified
        legacy_res = self.run_cli(
            'lookup',
            '--investrag-root', kb,
            '--registry', reg_dir,
            '--ticker', '900002.DEMO',
        )
        self.assertEqual(legacy_res.returncode, 0, legacy_res.stderr)
        self.assert_no_host_paths(legacy_res.stdout + legacy_res.stderr)
        legacy_payload = json.loads(legacy_res.stdout)
        self.assertEqual(legacy_payload['status'], 'matched')
        exps = legacy_payload['matches'][0]['exposures_by_ontology'][0]['exposures']
        self.assertEqual(len(exps), 2)
        for exp in exps:
            self.assertTrue(exp['legacy'])
            self.assertEqual(exp['verification_status'], 'unverified')
        self.assertEqual({(e['node'], e['role']) for e in exps},
                         {('ssb.equip.sinter', 'direct'), ('ssb.mat.sulfide', 'adjacent')})

        # --registry without --investrag-root fails with exit code 2 and no host path leak
        bad = self.run_cli('lookup', '--registry', reg_dir, '--ticker', '900002.DEMO')
        self.assertEqual(bad.returncode, 2)
        self.assert_no_host_paths(bad.stdout + bad.stderr)

    def test_manifest_loading_path_safety_and_skip_invalid_behavior(self):
        kb, reg_dir = self._setup_investrag_multi_registry()

        # Build a valid Ontology Manifest mixing generic + investrag targets
        manifest_path = self.base / 'ontologies-manifest.yaml'
        manifest_data = {
            'schema_version': 1,
            'targets': [
                {'adapter': 'generic', 'path': 'demo-ontology'},
                {'adapter': 'investrag', 'investrag_root': 'investrag-kb', 'registry': 'registries'},
            ],
        }
        manifest_path.write_text(
            yaml.safe_dump(manifest_data, allow_unicode=True, sort_keys=False),
            encoding='utf-8',
        )

        # Combine manifest with duplicate --ontology to verify cross-source deduplication
        res = self.run_cli(
            'lookup',
            '--manifest', manifest_path,
            '--ontology', self.demo,
            '--ticker', '688629.SH',
            '--json',
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_no_host_paths(res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload['status'], 'matched')
        self.assertEqual([o['id'] for o in payload['ontologies']], ['demo-intralogistics', 'demo-opt', 'demo-ssb'])
        self.assertEqual(payload['skipped_ontologies'], [])

        # Manifest path traversal or absolute host path must be rejected (exit code 2, no host path leak)
        for bad_path in ('../outside-dir', str(self.demo)):
            with self.subTest(bad_manifest_path=bad_path):
                bad_manifest = self.base / 'bad-manifest.yaml'
                bad_manifest.write_text(
                    yaml.safe_dump({'schema_version': 1, 'targets': [{'adapter': 'generic', 'path': bad_path}]}, allow_unicode=True),
                    encoding='utf-8',
                )
                bad_res = self.run_cli('lookup', '--manifest', bad_manifest, '--ticker', 'DEMO-A')
                self.assertEqual(bad_res.returncode, 2)
                self.assert_no_host_paths(bad_res.stdout + bad_res.stderr)

        # Create a broken ontology alongside healthy demo-ontology
        broken = self.base / 'broken-ontology'
        shutil.copytree(DEMO, broken)
        broken_cfg = yaml.safe_load((broken / 'ontology.yaml').read_text(encoding='utf-8'))
        broken_cfg['id'] = 'broken-demo'
        (broken / 'ontology.yaml').write_text(yaml.safe_dump(broken_cfg, allow_unicode=True), encoding='utf-8')
        # Corrupt one company card's evidence to trigger validation failure
        (broken / 'extracted/demo-alpha-vision.md').unlink()

        missing_dir = self.base / 'does-not-exist-ontology'

        # Default strict fail-fast: non-zero exit naming failing ontology without host path leak
        strict = self.run_cli(
            'lookup',
            '--ontology', self.demo,
            '--ontology', broken,
            '--ontology', missing_dir,
            '--ticker', 'DEMO-A',
        )
        self.assertEqual(strict.returncode, 1)
        self.assertIn('broken-demo', strict.stderr)
        self.assertIn('does-not-exist-ontology', strict.stderr)
        self.assert_no_host_paths(strict.stdout + strict.stderr)

        # --skip-invalid: succeeds with healthy ontologies and explicitly reports skipped_ontologies
        tolerant = self.run_cli(
            'lookup',
            '--ontology', self.demo,
            '--ontology', broken,
            '--ontology', missing_dir,
            '--skip-invalid',
            '--ticker', 'DEMO-A',
            '--json',
        )
        self.assertEqual(tolerant.returncode, 0, tolerant.stderr)
        self.assert_no_host_paths(tolerant.stdout + tolerant.stderr)
        t_payload = json.loads(tolerant.stdout)
        self.assertEqual(t_payload['status'], 'matched')
        self.assertEqual(t_payload['matches'][0]['company_id'], 'demo-alpha')
        self.assertEqual([o['id'] for o in t_payload['ontologies']], ['demo-intralogistics'])
        skipped_targets = {item['target']: item for item in t_payload['skipped_ontologies']}
        self.assertIn('broken-demo', skipped_targets)
        self.assertIn('generic:does-not-exist-ontology', skipped_targets)
        self.assertTrue(skipped_targets['broken-demo']['errors'])
        self.assertTrue(skipped_targets['generic:does-not-exist-ontology']['errors'])

    def test_sz_bj_variants_alpha_ambiguity_and_corrupt_registry_yaml(self):
        # SZ & BJ exchange prefix/suffix/bare normalization
        write_card(
            self.demo / 'companies/sz_co.md',
            {
                'company_id': 'sz-example',
                'name': '深市示例科技',
                'market': 'CN-A',
                'ticker': '301413.SZ',
                'exposures': [
                    {
                        'business_id': 'sz-biz',
                        'node': 'demo.sense.vision',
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
            self.demo / 'companies/bj_co.md',
            {
                'company_id': 'bj-example',
                'name': '北交所示例精密',
                'market': 'CN-A',
                'ticker': '830799.BJ',
                'exposures': [
                    {
                        'business_id': 'bj-biz',
                        'node': 'demo.act.motion',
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
        for raw, expected_key, expected_id in (
            ('sz301413', '301413.SZ', 'sz-example'),
            ('301413', '301413.SZ', 'sz-example'),
            ('BJ830799', '830799.BJ', 'bj-example'),
            ('830799', '830799.BJ', 'bj-example'),
        ):
            with self.subTest(exchange_variant=raw):
                res = self.run_cli('lookup', '--ontology', self.demo, '--ticker', raw)
                self.assertEqual(res.returncode, 0, res.stderr)
                payload = json.loads(res.stdout)
                self.assertEqual(payload['status'], 'matched')
                self.assertEqual(payload['normalized_key'], expected_key)
                self.assertEqual(payload['matches'][0]['company_id'], expected_id)

        # Corrupt YAML inside registry directory: fail-fast vs --skip-invalid
        kb, reg_dir = self._setup_investrag_multi_registry()
        (reg_dir / 'corrupt.yaml').write_text('schema_version: [unclosed', encoding='utf-8')
        strict = self.run_cli('lookup', '--investrag-root', kb, '--registry', reg_dir, '--ticker', '688629.SH')
        self.assertEqual(strict.returncode, 1)
        self.assertIn('investrag:corrupt', strict.stderr)
        self.assert_no_host_paths(strict.stdout + strict.stderr)

        skipped = self.run_cli(
            'lookup', '--investrag-root', kb, '--registry', reg_dir, '--skip-invalid', '--ticker', '688629.SH'
        )
        self.assertEqual(skipped.returncode, 0, skipped.stderr)
        self.assert_no_host_paths(skipped.stdout + skipped.stderr)
        payload = json.loads(skipped.stdout)
        self.assertEqual(payload['status'], 'matched')
        self.assertEqual([s['target'] for s in payload['skipped_ontologies']], ['investrag:corrupt'])

    def test_mixed_explicit_market_and_legacy_untyped_merge_vs_collision(self):
        # Ontology A: legacy-style card omitting `market` for ticker NVDA
        write_card(
            self.demo / 'companies/nvda_legacy.md',
            {
                'company_id': 'nvda-legacy-demo',
                'name': '英伟达示例(遗留卡)',
                'ticker': 'NVDA',
                'exposures': [
                    {
                        'business_id': 'nvda-vision-legacy',
                        'node': 'demo.sense.vision',
                        'role': 'direct',
                        'facets': ['form:box'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/demo-alpha-vision.md'],
                        'as_of': '2026-01-10',
                        'verification_status': 'unverified',
                    }
                ],
            },
        )
        # Ontology B: explicit `market: US` for the same symbol NVDA
        write_card(
            self.energy / 'companies/nvda_us.md',
            {
                'company_id': 'nvda-us-energy',
                'name': 'NVIDIA Energy Example',
                'market': 'US',
                'ticker': 'NVDA',
                'exposures': [
                    {
                        'business_id': 'nvda-grid-direct',
                        'node': 'energy.dispatch.manager',
                        'role': 'direct',
                        'facets': ['scale:site'],
                        'commercial': '在售',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/synthetic-battery.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    }
                ],
            },
        )

        # Regardless of ontology load order, unique explicit market US absorbs the untyped NVDA card.
        for order in ((self.demo, self.energy), (self.energy, self.demo)):
            with self.subTest(order=[p.name for p in order]):
                res = self.run_cli(
                    'lookup',
                    '--ontology', order[0],
                    '--ontology', order[1],
                    '--ticker', 'NVDA',
                    '--json',
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                payload = json.loads(res.stdout)
                self.assertEqual(payload['status'], 'matched')
                self.assertEqual(payload['normalized_key'], 'NVDA')
                self.assertEqual(len(payload['matches']), 1)
                match = payload['matches'][0]
                self.assertEqual(match['market'], 'US')
                self.assertEqual(
                    {(lst['market'], lst['normalized_ticker']) for lst in match['listings']},
                    {('US', 'NVDA')},
                )
                onto_ids = {item['ontology_id'] for item in match['exposures_by_ontology']}
                self.assertEqual(onto_ids, {'demo-intralogistics', 'demo-energy'})

        # Explicit --market US lookup also returns the unified entity with both ontologies.
        res_market = self.run_cli(
            'lookup', '--ontology', self.demo, '--ontology', self.energy,
            '--ticker', 'NVDA', '--market', 'US', '--json',
        )
        self.assertEqual(res_market.returncode, 0, res_market.stderr)
        m_payload = json.loads(res_market.stdout)
        self.assertEqual(m_payload['status'], 'matched')
        self.assertEqual(
            {item['ontology_id'] for item in m_payload['matches'][0]['exposures_by_ontology']},
            {'demo-intralogistics', 'demo-energy'},
        )

        # Portfolio X-Ray also resolves NVDA as a single mapped position across both ontologies.
        xray_input = self.base / 'nvda_portfolio.json'
        xray_input.write_text(json.dumps({'positions': [{'ticker': 'NVDA', 'weight': 0.5}]}), encoding='utf-8')
        xray_res = self.run_cli(
            'xray', '--ontology', self.demo, '--ontology', self.energy,
            '--input', xray_input, '--json',
        )
        self.assertEqual(xray_res.returncode, 0, xray_res.stderr)
        x_payload = json.loads(xray_res.stdout)
        self.assertEqual(x_payload['coverage']['mapped_count'], 1)
        self.assertEqual(x_payload['coverage']['ambiguous_count'], 0)
        self.assertEqual(
            set(x_payload['coverage']['mapped_positions'][0]['ontologies']),
            {'demo-intralogistics', 'demo-energy'},
        )

        # Multi-market collision: 00700 in CN-A and HK, plus a third legacy card omitting market -> MUST stay ambiguous!
        third_onto = self.base / 'third-legacy'
        shutil.copytree(DEMO, third_onto)
        third_cfg = yaml.safe_load((third_onto / 'ontology.yaml').read_text(encoding='utf-8'))
        third_cfg['id'] = 'third-legacy'
        (third_onto / 'ontology.yaml').write_text(yaml.safe_dump(third_cfg, allow_unicode=True), encoding='utf-8')

        write_card(
            self.demo / 'companies/cna_00700.md',
            {
                'company_id': 'cna-00700',
                'name': 'A股00700示例',
                'market': 'CN-A',
                'ticker': '00700',
                'exposures': [
                    {
                        'business_id': 'cna-00700-biz',
                        'node': 'demo.sense.vision',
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
            self.energy / 'companies/hk_00700.md',
            {
                'company_id': 'hk-00700',
                'name': '港股00700示例',
                'market': 'HK',
                'ticker': '00700.HK',
                'exposures': [
                    {
                        'business_id': 'hk-00700-biz',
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
        write_card(
            third_onto / 'companies/legacy_00700.md',
            {
                'company_id': 'legacy-00700',
                'name': '遗留00700示例',
                'ticker': '00700',
                'exposures': [
                    {
                        'business_id': 'legacy-00700-biz',
                        'node': 'demo.sense.vision',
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
        amb_00700 = self.run_cli(
            'lookup',
            '--ontology', self.demo,
            '--ontology', self.energy,
            '--ontology', third_onto,
            '--ticker', '00700',
            '--json',
        )
        self.assertEqual(amb_00700.returncode, 0, amb_00700.stderr)
        amb_payload = json.loads(amb_00700.stdout)
        self.assertEqual(amb_payload['status'], 'ambiguous')
        self.assertEqual(amb_payload['matches'], [])
        self.assertEqual(
            {c['company_id'] for c in amb_payload['candidates']},
            {'cna-00700', 'hk-00700', 'legacy-00700'},
        )

if __name__ == '__main__':
    unittest.main()
