"""#153 验收：2026-11-20 已授权快照离线回放，断言产物与卡片的外部行为。

fixture 来自 ~/.investrag/assets/.../2026-11-20/raw/ 的竞价终态与指数快照，
观察池为脱敏重放样本（无账户字段、无数量/成本/市值）。
"""
import copy
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'replay_20261120'
RAW = FIXTURE / 'raw'
ROOT = FIXTURE / 'root'
ENGINE = SKILL / 'scripts' / 'auction_engine.py'
RENDER = SKILL / 'scripts' / 'render.py'

sys.path.insert(0, str(SKILL / 'scripts'))
deliver = importlib.import_module('deliver')
render = importlib.import_module('render')


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / 'out'
        cls.env = dict(os.environ, INVESTRAG_ROOT=str(ROOT))
        cls.completed = subprocess.run(
            [sys.executable, str(ENGINE), '--today', '--fixture', str(RAW),
             '--out-dir', str(cls.out)], text=True, capture_output=True, env=cls.env)
        cls.payload = (json.loads((cls.out / 'auction.json').read_text(encoding='utf-8'))
                       if cls.completed.returncode == 0 else {})

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_replay_is_valid_and_reproducible(self):
        self.assertEqual(self.completed.returncode, 0, self.completed.stderr)
        self.assertEqual(render.validate_auction(self.payload), [])
        check = subprocess.run([sys.executable, str(RENDER), '--validate',
                                str(self.out / 'auction.json')],
                               text=True, capture_output=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertEqual(self.payload['schema_version'], 3)
        self.assertEqual(render.CONTRACT_VERSION, '3.0')

    def test_indices_keep_unknown_observation_time(self):
        block = self.payload['indices']
        self.assertIsNone(block['observed_at'])
        self.assertEqual(block['assembled_at'], '2026-11-20T09:27:23+08:00')
        levels = {item['thscode']: item['level'] for item in block['items']}
        self.assertEqual(levels['000001.SH'], 3527.3)
        self.assertAlmostEqual(
            next(item['pct'] for item in block['items'] if item['thscode'] == '000001.SH'),
            -1.406522, places=4)

    def test_holdings_carry_multi_dimensional_facts_and_threshold_distance(self):
        items = {item['thscode']: item for item in self.payload['holdings_note']['items']}
        self.assertEqual(sorted(items), ['002396.SZ', '300209.SZ', '603186.SH'])
        hua = items['603186.SH']
        self.assertEqual(hua['auction_price'], 116.8)
        self.assertEqual(hua['amount_unit'], 'yuan')
        self.assertIsNone(hua['yesterday_ratio'])
        groups = {group['purpose']: group for group in self.payload['watchlist_groups']}
        member = groups['holdings']['members'][0]
        self.assertEqual(member['status'], 'pending_close')
        threshold = [m for m in groups['core_candidates']['members']
                     if m['thscode'] == '603186.SH'][0]['threshold_distance']
        self.assertAlmostEqual(threshold['distance_abs'], -0.17, places=4)
        self.assertEqual(threshold['status'], 'pending_close')

    def test_two_two_artifact_still_validates_without_the_new_keys(self):
        legacy = copy.deepcopy(self.payload)
        for key in ('indices', 'watchlist_groups', 'direction_entries'):
            legacy.pop(key, None)
        legacy['holdings_note'].pop('items', None)
        legacy['holdings_note'].pop('mismatch', None)
        self.assertEqual(render.validate_auction(legacy), [])

    def test_direction_entry_is_a_gap_not_a_stock(self):
        self.assertEqual(self.payload['direction_entries'],
                         [{'purpose': 'core_candidates', 'label': '白酒'}])
        self.assertTrue(any('方向级条目' in gap and '白酒' in gap
                            for gap in self.payload['gaps']))

    def test_holdings_caliber_gap_reaches_the_report_and_the_card(self):
        self.assertTrue(any('相对昨日指标口径未核实' in gap
                            for gap in self.payload['gaps']))
        card = deliver.build_card(self.payload)
        self.assertIn('相对昨日指标口径未核实', '\n'.join(deliver.card_texts(card)))

    def test_card_matches_artifact_and_hides_private_or_local_paths(self):
        card = deliver.build_card(self.payload)
        deliver.guard_card(card)
        text = '\n'.join(deliver.card_texts(card))
        for item in self.payload['holdings_note']['items']:
            self.assertIn(item['thscode'], text)
        self.assertIn(render.DETAIL_NOTE, text)
        for token in ('/Users/', 'quantity', 'market_value', 'pnl', 'account'):
            self.assertNotIn(token, text)
        for gap in render._material_gaps(self.payload['gaps']):
            self.assertIn(render._no_local_paths(gap), text)

    def test_markdown_keeps_every_gap_for_audit(self):
        markdown = (self.out / 'auction.md').read_text(encoding='utf-8')
        for gap in self.payload['gaps']:
            self.assertIn(gap, markdown)
        for section in render.SECTIONS:
            self.assertIn(f'## {section}', markdown)

    def test_rerun_never_overwrites_the_same_artifact(self):
        second = subprocess.run(
            [sys.executable, str(ENGINE), '--today', '--fixture', str(RAW),
             '--out-dir', str(self.out)], text=True, capture_output=True, env=self.env)
        self.assertEqual(second.returncode, 5)
        self.assertIn('artifact-exists', second.stdout)


if __name__ == '__main__':
    unittest.main()
