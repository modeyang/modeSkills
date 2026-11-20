"""#151 离线验收：观察池用途分组、角色去重、结构化阈值距离与方向缺口。"""
import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
WATCHLIST = FIXTURES / 'watchlist'
ENGINE = SKILL / 'scripts' / 'auction_engine.py'

sys.path.insert(0, str(SKILL / 'scripts'))
metrics = importlib.import_module('metrics')
render = importlib.import_module('render')
universe = importlib.import_module('universe')

QUOTE = {'thscode': '603186.SH', 'name': '华正新材', 'auction_price': 116.8,
         'auction_pct': -5.0792, 'auction_amount': 23827200, 'auction_volume_ratio': 1.3664}
THRESHOLD = {'metric': 'close_price', 'op': '>=', 'value': 116.97, 'window': 'close',
             'source': 'watchlist'}


def row(**overrides):
    base = {'thscode': '603186.SH', 'name': '华正新材', 'source_roles': ['holdings'],
            'direction': 'PCB与覆铜板', 'declared_role': 'portfolio_holding',
            'condition_text': '2026-11-20 收盘 ≥ 116.97', 'invalidation_text': '收盘 < 116.97',
            'threshold': THRESHOLD}
    base.update(overrides)
    return base


class ThresholdTest(unittest.TestCase):
    def test_distance_and_side_are_computed_but_status_stays_pending(self):
        distance = metrics.threshold_distance(QUOTE, THRESHOLD)
        self.assertEqual(distance['status'], 'pending_close')
        self.assertAlmostEqual(distance['distance_abs'], -0.17, places=4)
        self.assertAlmostEqual(distance['distance_pct'], -0.1453, places=3)
        self.assertEqual(distance['side'], 'below')

    def test_missing_price_keeps_distance_null_not_zero(self):
        distance = metrics.threshold_distance({'thscode': '603186.SH'}, THRESHOLD)
        self.assertIsNone(distance['distance_abs'])
        self.assertIsNone(distance['distance_pct'])
        self.assertIsNone(distance['side'])

    def test_unstructured_threshold_is_manual_not_parsed_from_text(self):
        gaps = []
        self.assertIsNone(universe.threshold({'code': '603186.SH'}, gaps))
        self.assertIsNone(universe.threshold(
            {'code': '603186.SH', 'condition': '收盘 ≥ 116.97'}, gaps))
        self.assertEqual(gaps, [], '缺 threshold 字段不是错误，只是交人工核验')

    def test_invalid_threshold_is_a_gap_and_never_guessed(self):
        gaps = []
        self.assertIsNone(universe.threshold(
            {'code': '603186.SH', 'threshold': {'metric': 'auction_price', 'op': '>=',
                                                'value': 1, 'window': 'close'}}, gaps))
        self.assertTrue(any('阈值不可识别' in gap for gap in gaps))


class GroupTest(unittest.TestCase):
    def test_same_security_keeps_every_role_and_appears_once_per_group(self):
        rows = [row(), row(source_roles=['core_candidates', 'risk'], declared_role='风向标')]
        groups = metrics.watchlist_groups(rows, [QUOTE])
        by_purpose = {group['purpose']: group for group in groups}
        self.assertEqual(by_purpose['holdings']['count'], 1)
        self.assertEqual(by_purpose['core_candidates']['count'], 1)
        self.assertEqual(by_purpose['risk']['count'], 1)
        member = by_purpose['core_candidates']['members'][0]
        self.assertEqual(member['source_roles'], ['core_candidates', 'risk'])
        self.assertEqual(member['status'], 'pending_close')

    def test_free_text_condition_is_manual_and_never_promoted_to_a_conclusion(self):
        groups = metrics.watchlist_groups([row(threshold=None)], [QUOTE])
        member = groups[0]['members'][0]
        self.assertEqual(member['status'], 'manual')
        line = render._watchlist_line(member)
        self.assertIn('人工核验', line)
        self.assertIn('收盘待验证', render._watchlist_line(
            metrics.watchlist_groups([row()], [QUOTE])[0]['members'][0]))
        self.assertIn('不猜测止损位', line)
        for word in ('目标价', '建议买入', '建议卖出'):
            self.assertNotIn(word, line)

    def test_direction_level_entry_is_gap_not_a_stock(self):
        rows = [row(thscode='603186.SH')]
        self.assertEqual(metrics.watchlist_groups(rows, [QUOTE])[0]['count'], 1)
        lines = render._group_lines(metrics.watchlist_groups(rows, [QUOTE]),
                                    [{'purpose': 'core_candidates', 'label': '白酒'}])
        self.assertTrue(any('白酒' in line and '不代表板块宽度' in line for line in lines))
        self.assertTrue(any('不代表行业宽度或板块确认' in line
                            for line in render._section_watchlist(
                                {'watchlist_groups': metrics.watchlist_groups(rows, [QUOTE]),
                                 'direction_entries': []})))


class EngineWatchlistTest(unittest.TestCase):
    def test_engine_emits_valid_grouped_watchlist(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            env = dict(os.environ, INVESTRAG_ROOT=str(WATCHLIST))
            completed = subprocess.run(
                [sys.executable, str(ENGINE), '--today', '--fixture',
                 str(FIXTURES / 'trading_day'), '--out-dir', str(out)],
                text=True, capture_output=True, env=env)
            self.assertEqual(completed.returncode, 0, completed.stderr + completed.stdout)
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(render.validate_auction(payload), [])
        purposes = [group['purpose'] for group in payload['watchlist_groups']]
        self.assertEqual(purposes, ['holdings', 'core_candidates', 'bellwether', 'risk'])
        request = payload['request']['codes']
        self.assertEqual(len(request), len(set(request)), '多用途同一证券只请求一次')


if __name__ == '__main__':
    unittest.main()
