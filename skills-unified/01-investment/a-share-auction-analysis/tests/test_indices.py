"""#149 离线验收：主要指数参考腿的裁剪、缺口与卡片口径。"""
import importlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
TRADING_DAY = FIXTURES / 'trading_day'

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')
metrics = importlib.import_module('metrics')
render = importlib.import_module('render')

ENVELOPE = {'data': {
    'timestamp': 1795138043000,
    'item': [{'thscode': '000001.SH', 'last_price': 3527.3, 'prev_price': 3577.62,
              'price_change_ratio_pct': -1.406522, 'open_price': 3527.3},
             {'thscode': '399006.SZ', 'last_price': 2244.062, 'prev_price': 2293.3416,
              'price_change_ratio_pct': -2.148812}],
}}


class IndexSanitizeTest(unittest.TestCase):
    def test_vendor_names_are_renamed_and_session_fields_dropped(self):
        clean = datasource.sanitize_indices(ENVELOPE)
        keys = {key for item in clean['item'] for key in item}
        for forbidden in ('last_price', 'open_price', 'prev_close', 'latest_price'):
            self.assertNotIn(forbidden, keys)
        self.assertEqual(clean['item'][0]['level'], 3527.3)
        self.assertEqual(clean['item'][0]['reference_close'], 3577.62)
        self.assertEqual(clean['timestamp'], 1795138043000)


class IndexContextTest(unittest.TestCase):
    def test_missing_index_is_na_with_a_gap_and_never_zero(self):
        block = metrics.indices_context(datasource.sanitize_indices(ENVELOPE))
        by_name = {item['name']: item for item in block['items']}
        self.assertEqual(by_name['上证指数']['level'], 3527.3)
        self.assertIsNone(by_name['中证500']['level'])
        self.assertIsNone(by_name['中证500']['pct'])
        self.assertEqual(len(block['items']), 3)
        self.assertTrue(any('中证500(000905.SH)' in gap and 'N/A' in gap
                            for gap in block['gaps']))
        self.assertIsNone(block['observed_at'])
        self.assertEqual(block['assembled_at'], '2026-11-20T09:27:23+08:00')
        self.assertIn('没有集合竞价撮合价', block['caliber'])

    def test_absent_snapshot_is_one_gap_not_three(self):
        block = metrics.indices_context(None)
        self.assertEqual(len(block['gaps']), 1)
        self.assertTrue(all(item['level'] is None for item in block['items']))

    def test_tech_growth_representative_is_named_accurately(self):
        block = metrics.indices_context(datasource.sanitize_indices(ENVELOPE))
        names = [item['name'] for item in block['items']]
        self.assertEqual(names, ['上证指数', '创业板指', '中证500'])
        text = render.render_message({'target_date': '2026-11-20', 'indices': block,
                                      'request': {'command': 'x', 'stage': 'final',
                                                  'codes': ['000001.SH'], 'source': 'fixture'},
                                      'assembled_at': '2026-11-20T09:27:23+08:00',
                                      'run_started_at': '2026-11-20T09:26:00+08:00',
                                      'artifact_ready_at': '2026-11-20T09:26:01+08:00',
                                      'observed_at': None, 'send_requested_at': None,
                                      'server_confirmed_at': None, 'stage': 'final',
                                      'data_status': 'final', 'universe_source': {},
                                      'universe': [], 'quotes': [], 'sector_groups': [],
                                      'sentiment': {}, 'benchmark': None,
                                      'recheck_anchors': [], 'holdings_note': {},
                                      'gaps': [], 'forecast': {'kind': 'observation_only',
                                                               'statement': 'x',
                                                               'conditions': [], 'support': [],
                                                               'counter': [], 'recheck_0935': []},
                                      'delivery': {}, 'timing': {}})
        self.assertIn('创业板指', text)
        self.assertNotIn('双创', text)
        self.assertNotIn('科创50 ', text)


class IndexEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.out = Path(self.tmpdir) / 'out'

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_fixture_run_carries_indices_and_validates(self):
        code = engine.main(['--today', '--fixture', str(TRADING_DAY), '--out-dir', str(self.out),
                           '--codes', '600519.SH'])
        self.assertEqual(code, 0)
        payload = json.loads((self.out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(render.validate_auction(payload), [])
        self.assertEqual(len(payload['indices']['items']), 3)
        self.assertEqual(payload['indices']['items'][1]['name'], '创业板指')
        self.assertIn('## 指数', (self.out / 'auction.md').read_text(encoding='utf-8'))

    def test_missing_index_fixture_is_na_and_does_not_fail_the_run(self):
        empty = Path(self.tmpdir) / 'fixture'
        shutil.copytree(TRADING_DAY, empty)
        (empty / 'index-snapshot.json').unlink()
        code = engine.main(['--today', '--fixture', str(empty), '--out-dir', str(self.out),
                           '--codes', '600519.SH'])
        self.assertEqual(code, 0)
        payload = json.loads((self.out / 'auction.json').read_text(encoding='utf-8'))
        self.assertTrue(all(item['level'] is None for item in payload['indices']['items']))
        self.assertTrue(any('指数' in gap for gap in payload['gaps']))
        self.assertIsNone(payload['indices']['assembled_at'])


if __name__ == '__main__':
    unittest.main()
