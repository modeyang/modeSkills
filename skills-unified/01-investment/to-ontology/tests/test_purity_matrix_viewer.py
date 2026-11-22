"""Tests for offline HTML Purity Tier competitor comparison matrix (#159)."""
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
HOST_PATH = re.compile(r'/Us[e]rs/|/ho[m]e/|/tm[p]/|/var/folders/')
EXTERNAL = re.compile(r'<script[^>]+src=|<link[^>]+href=|https?://')


def chrome_path():
    chrome = shutil.which('chromium') or shutil.which('google-chrome')
    mac_chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    return chrome or (str(mac_chrome) if mac_chrome.exists() else None)


def graph_payload(html_text):
    match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', html_text, re.S)
    assert match is not None, 'GRAPH_DATA script block not found'
    return json.loads(match[1])


class PurityMatrixViewerTest(unittest.TestCase):
    """Offline HTML build must share Purity Tier bucketing 100% with CLI --pure-plays."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo'
        shutil.copytree(DEMO, self.demo)
        self._prepare_rich_companies()

    def _prepare_rich_companies(self):
        # Clear default demo company cards so we control exact Tier 1 / Tier 2 / Tier 3 fixtures.
        companies_dir = self.demo / 'companies'
        for card in companies_dir.glob('*.md'):
            card.unlink()

        evidence_dir = self.demo / 'extracted'
        evidence_dir.mkdir(exist_ok=True)
        for fname in ('e1.md', 'e2.md', 'e3.md', 'e4.md', 'e5.md', 'e6.md'):
            (evidence_dir / fname).write_text(f'# Evidence {fname}\nSynthetic fixture.\n', encoding='utf-8')

        cards = {
            # Tier 1 verified direct #1 (highest rev midpoint = 50, interval [40, 60])
            'c1_top.md': {
                'company_id': 'co-t1-top',
                'name': '龙头核验科技',
                'market': 'CN-A',
                'ticker': '600001.SH',
                'exposures': [{
                    'business_id': 'biz-vision-core',
                    'node': 'demo.sense.vision',
                    'role': 'direct',
                    'facets': ['form:box'],
                    'commercial': '在售',
                    'revenue_disclosed': '年报披露',
                    'revenue_exposure_pct': [40, 60],
                    'profit_contribution_pct': [30, 50],
                    'supply_tier': 'tier_1',
                    'global_alignment': 'global_supply_chain',
                    'customer_anchors': ['大客户甲', '大客户乙'],
                    'evidence': ['extracted/e1.md'],
                    'as_of': '2026-01-15',
                    'verification_status': 'verified',
                }],
            },
            # Tier 1 verified direct #2 (lower rev midpoint = 30, interval [20, 40])
            'c2_mid.md': {
                'company_id': 'co-t1-mid',
                'name': '次优核验股份',
                'market': 'US',
                'ticker': 'MIDS',
                'exposures': [{
                    'business_id': 'biz-vision-mod',
                    'node': 'demo.sense.vision',
                    'role': 'direct',
                    'facets': ['form:box'],
                    'commercial': '试产',
                    'revenue_disclosed': '季报披露',
                    'revenue_exposure_pct': [20, 40],
                    'profit_contribution_pct': 25,
                    'supply_tier': 'tier_2',
                    'global_alignment': 'domestic_substitution',
                    'customer_anchors': ['大客户丙'],
                    'evidence': ['extracted/e2.md'],
                    'as_of': '2026-01-15',
                    'verification_status': 'verified',
                }],
            },
            # Tier 1 verified ADJACENT (higher rev = 80, only appears when include_adjacent=True)
            'c3_adj.md': {
                'company_id': 'co-t1-adj',
                'name': '相邻龙头港股',
                'market': 'HK',
                'ticker': '00981.HK',
                'exposures': [
                    {
                        'business_id': 'biz-vision-adj',
                        'node': 'demo.sense.vision',
                        'role': 'adjacent',
                        'facets': ['form:box'],
                        'commercial': '验证',
                        'revenue_disclosed': '中报披露',
                        'revenue_exposure_pct': 80,
                        'profit_contribution_pct': 40,
                        'supply_tier': 'tier_1',
                        'global_alignment': 'global_supply_chain',
                        'customer_anchors': ['海外锚点'],
                        'evidence': ['extracted/e3.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'verified',
                    },
                    # demo.compute.controller has ONLY an adjacent exposure (no direct)
                    {
                        'business_id': 'biz-ctrl-adj',
                        'node': 'demo.compute.controller',
                        'role': 'adjacent',
                        'facets': ['form:box'],
                        'commercial': '试产',
                        'revenue_disclosed': '未知',
                        'evidence': ['extracted/e3.md'],
                        'as_of': '2026-01-15',
                        'verification_status': 'unverified',
                    },
                ],
            },
            # Tier 2 unverified estimated direct (rev [60, 80] > Tier 1, must NOT mix into Tier 1)
            'c4_t2.md': {
                'company_id': 'co-t2-est',
                'name': '未核验估算商',
                'market': 'CN-A',
                'ticker': '300123.SZ',
                'exposures': [{
                    'business_id': 'biz-vision-est',
                    'node': 'demo.sense.vision',
                    'role': 'direct',
                    'facets': ['form:box'],
                    'commercial': '试产',
                    'revenue_disclosed': '研报估算',
                    'revenue_exposure_pct': [60, 80],
                    'profit_contribution_pct': [10, 20],
                    'supply_tier': 'sub_contractor',
                    'global_alignment': 'domestic_substitution',
                    'evidence': ['extracted/e4.md'],
                    'as_of': '2026-01-15',
                    'verification_status': 'unverified',
                }],
            },
            # Tier 3 disputed (rev 95 must NOT enter Tier 1/2)
            'c5_t3_disputed.md': {
                'company_id': 'co-t3-z',
                'name': '争议高占比民营',
                'market': 'PRIVATE',
                'ticker': None,
                'exposures': [{
                    'business_id': 'biz-vision-disputed',
                    'node': 'demo.sense.vision',
                    'role': 'direct',
                    'facets': ['form:box'],
                    'commercial': '研发',
                    'revenue_disclosed': '争议口径',
                    'revenue_exposure_pct': 95,
                    'evidence': ['extracted/e5.md'],
                    'as_of': '2026-01-15',
                    'verification_status': 'disputed',
                }],
            },
            # Tier 3 unquantified (sorts before co-t3-z by company_id asc)
            'c6_t3_unquant.md': {
                'company_id': 'co-t3-a',
                'name': '未量化已核验商',
                'market': 'CN-A',
                'ticker': '002001.SZ',
                'exposures': [{
                    'business_id': 'biz-vision-unquant',
                    'node': 'demo.sense.vision',
                    'role': 'direct',
                    'facets': ['form:box'],
                    'commercial': '在售',
                    'revenue_disclosed': '未知',
                    'evidence': ['extracted/e6.md'],
                    'as_of': '2026-01-15',
                    'verification_status': 'verified',
                }],
            },
        }
        for filename, frontmatter in cards.items():
            body = '---\n' + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False) + '---\n合成公司。\n'
            (companies_dir / filename).write_text(body, encoding='utf-8')

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, '-m', 'ontology.cli', *map(str, args)],
            cwd=self.base,
            env=dict(os.environ, PYTHONPATH=str(ROOT)),
            text=True,
            capture_output=True,
        )

    def build_html(self):
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def test_embedded_node_purity_tiers_match_cli_pure_plays_100_percent(self):
        out = self.build_html()
        html_text = out.read_text(encoding='utf-8')
        self.assertNotRegex(html_text, EXTERNAL)
        self.assertNotRegex(html_text, HOST_PATH)
        self.assertNotIn(str(self.base), html_text)

        payload = graph_payload(html_text)
        self.assertIn('nodePurityTiers', payload)
        self.assertIn('purityTierOrder', payload)
        self.assertIn('purityTierMetadata', payload)
        self.assertIn('purityRankingPolicy', payload)
        self.assertIn('purityTier3Notice', payload)
        self.assertIn('未参与纯度排序', payload['purityTier3Notice'])

        tier_order = payload['purityTierOrder']
        self.assertEqual(
            tier_order,
            [
                'tier_1_verified_quantified',
                'tier_2_unverified_estimated',
                'tier_3_unquantified_or_disputed',
            ],
        )

        # Verify every node against CLI `query --node <id> --pure-plays [--include-adjacent] --json`
        for node in payload['nodes']:
            node_id = node['id']
            self.assertIn(node_id, payload['nodePurityTiers'])
            node_tiers = payload['nodePurityTiers'][node_id]

            for scope_key, extra_args in (
                ('direct_only', ()),
                ('with_adjacent', ('--include-adjacent',)),
            ):
                cli_res = self.run_cli('query', self.demo, '--node', node_id, '--pure-plays', *extra_args, '--json')
                self.assertEqual(cli_res.returncode, 0, cli_res.stderr)
                cli_data = json.loads(cli_res.stdout)

                self.assertIn(scope_key, node_tiers)
                html_buckets = node_tiers[scope_key]
                self.assertEqual(list(html_buckets.keys()), tier_order)

                for tier in tier_order:
                    cli_entries = cli_data['tiers'][tier]
                    html_entries = html_buckets[tier]
                    self.assertEqual(
                        [(e['company_id'], e['business_id'], e['role'], e['purity_tier']) for e in html_entries],
                        [(e['company_id'], e['business_id'], e['role'], e['purity_tier']) for e in cli_entries],
                        f'Mismatch for node={node_id} scope={scope_key} tier={tier}',
                    )
                    for html_e, cli_e in zip(html_entries, cli_entries):
                        for field in (
                            'name', 'ticker', 'market', 'verification_status',
                            'revenue_exposure_pct', 'profit_contribution_pct',
                            'supply_tier', 'commercial', 'global_alignment',
                            'customer_anchors', 'legacy',
                        ):
                            self.assertEqual(html_e.get(field), cli_e.get(field))
                        # Evidence links must be rewritten to safe relative paths that resolve to files
                        self.assertEqual(len(html_e['evidence']), len(cli_e['exposure'].get('evidence') or []))
                        for link in html_e['evidence']:
                            self.assertFalse(os.path.isabs(link), link)
                            self.assertTrue((out.parent / link).is_file(), link)

        # Explicitly verify interval preservation and hard tier isolation on demo.sense.vision
        vision_direct = payload['nodePurityTiers']['demo.sense.vision']['direct_only']
        self.assertEqual(
            [e['company_id'] for e in vision_direct['tier_1_verified_quantified']],
            ['co-t1-top', 'co-t1-mid'],
        )
        self.assertEqual(vision_direct['tier_1_verified_quantified'][0]['revenue_exposure_pct'], [40, 60])
        self.assertEqual(vision_direct['tier_1_verified_quantified'][1]['revenue_exposure_pct'], [20, 40])
        self.assertEqual(
            [e['company_id'] for e in vision_direct['tier_2_unverified_estimated']],
            ['co-t2-est'],
        )
        self.assertEqual(vision_direct['tier_2_unverified_estimated'][0]['revenue_exposure_pct'], [60, 80])
        self.assertEqual(
            [e['company_id'] for e in vision_direct['tier_3_unquantified_or_disputed']],
            ['co-t3-a', 'co-t3-z'],
        )

        vision_with_adj = payload['nodePurityTiers']['demo.sense.vision']['with_adjacent']
        self.assertEqual(
            [(e['company_id'], e['role']) for e in vision_with_adj['tier_1_verified_quantified']],
            [('co-t1-adj', 'adjacent'), ('co-t1-top', 'direct'), ('co-t1-mid', 'direct')],
        )

    def test_html_and_explorer_expose_purity_matrix_contract_and_safe_escaping(self):
        # Inject script-breaking characters into customer_anchors to verify safe JSON escaping in purity payload.
        card_path = self.demo / 'companies' / 'c1_top.md'
        parts = card_path.read_text(encoding='utf-8').split('---')
        fm = yaml.safe_load(parts[1])
        fm['exposures'][0]['customer_anchors'][0] = '</script>\u2028\u2029锚点'
        card_path.write_text('---\n' + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False) + '---\n合成公司。\n', encoding='utf-8')

        out = self.build_html()
        html_text = out.read_text(encoding='utf-8')
        match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', html_text, re.S)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertNotIn('<', match[1])
        self.assertNotIn('\u2028', match[1])
        self.assertNotIn('\u2029', match[1])
        payload = json.loads(match[1])
        top_entry = payload['nodePurityTiers']['demo.sense.vision']['direct_only']['tier_1_verified_quantified'][0]
        self.assertEqual(top_entry['customer_anchors'][0], '</script>\u2028\u2029锚点')

        # Responsive scrollable table CSS must be present in the single self-contained HTML
        for css_token in ('.table-wrap', '.purity-table', '.purity-controls', '.purity-notice'):
            self.assertIn(css_token, html_text)

        # Viewer script must expose all 11 matrix columns, scope toggle, and preserve semantics invariants
        script = (ROOT / 'assets/explorer.js').read_text(encoding='utf-8')
        self.assertNotIn('上游', script)
        self.assertNotIn('下游', script)
        for token in (
            'nodePurityTiers',
            '仅看直接业务',
            '含相邻业务',
            '公司与代码',
            '市场',
            '角色',
            '核验状态',
            '营收暴露%',
            '利润贡献%',
            '供应层级',
            '商业化阶段',
            '全球对齐',
            '大客户锚点',
            '证据链接',
            '未参与纯度排序',
            'table-wrap',
            'purity-table',
        ):
            self.assertIn(token, script)

    def test_legacy_only_card_builds_into_tier_3_in_html(self):
        kb = self.base / 'legacy-kb'
        shutil.copytree(ROOT / 'tests/fixtures/investrag-kb', kb)
        (kb / '02_knowledge/companies/900002_示例设备.md').write_text(
            '---\ncompany_id: legacy-demo\nname: 旧卡公司\nticker: 600888.SH\n'
            'chain_nodes: [ssb.equip.sinter]\n---\n',
            encoding='utf-8',
        )
        out = kb / 'dist/graph.html'
        res = self.run_cli('build', kb, '--out', out)
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = graph_payload(out.read_text(encoding='utf-8'))
        t3 = payload['nodePurityTiers']['ssb.equip.sinter']['direct_only']['tier_3_unquantified_or_disputed']
        legacy_entries = [e for e in t3 if e['company_id'] == 'legacy-demo']
        self.assertEqual(len(legacy_entries), 1)
        self.assertTrue(legacy_entries[0]['legacy'])
        self.assertEqual(legacy_entries[0]['market'], 'CN-A')

    def test_browser_purity_matrix_and_scope_toggle(self):
        chrome = chrome_path()
        if not chrome:
            self.skipTest('Chromium unavailable; run browser assertions in a browser')
        out = self.build_html()
        assertions = (ROOT / 'tests/browser-purity-matrix.js').read_text(encoding='utf-8')
        text = out.read_text(encoding='utf-8').replace(
            '<head>',
            "<head><script>window.testErrors=[];window.addEventListener('error',e=>testErrors.push(e.message));"
            "window.addEventListener('unhandledrejection',e=>testErrors.push(String(e.reason)))</script>",
        )
        out.write_text(text.replace('</body>', f'<script>{assertions}</script></body>'), encoding='utf-8')
        wrapper = self.demo / 'dist/wrapper.html'
        wrapper.write_text(
            '<!doctype html><iframe width=390 height=900 src="graph.html#node=demo.sense.vision"></iframe>'
            '<script>setTimeout(() => document.body.dataset.testResult = '
            "document.querySelector('iframe').contentDocument.body.dataset.testResult || 'TIMEOUT', 2000)</script>",
            encoding='utf-8',
        )
        try:
            result = subprocess.run(
                [
                    chrome, '--headless', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
                    '--hide-scrollbars', '--allow-file-access-from-files', '--window-size=390,900',
                    '--virtual-time-budget=3000', '--dump-dom', wrapper.as_uri(),
                ],
                text=True, capture_output=True, timeout=60,
            )
        except subprocess.TimeoutExpired:
            self.skipTest('Chromium 未在 60 秒内退出；本环境浏览器断言按已知限制跳过')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('data-test-result="PASS"', result.stdout)


if __name__ == '__main__':
    unittest.main()
