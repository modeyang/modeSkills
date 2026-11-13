import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'intraday_metrics.py'

class SnapshotTest(unittest.TestCase):
    def test_partial_report_preserves_data_and_marks_source_change(self):
        data = {'as_of': '2026-11-13T10:30:00+08:00', 'trading_day': True,
                'market': {'source': 'A', 'quote_time': '2026-11-13T10:29:00+08:00', 'collected_at': '2026-11-13T10:30:00+08:00', 'indices': [{'name': '沪指', 'change_pct': 1, 'nested': {'account_id': 'ACCOUNT_SECRET_SENTINEL'}}], 'turnover': 100},
                'industry': {'source': 'B', 'quote_time': '2026-11-13T10:29:00+08:00', 'collected_at': '2026-11-13T10:30:00+08:00', 'coverage': 'partial', 'items': [{'name': '机械', 'change_pct': 2, 'up': 2, 'total': 5}]},
                'previous': {'industry': {'source': 'C', 'items': [{'name': '机械', 'rank': 2}]} }}
        run = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True, capture_output=True, check=True)
        report = json.loads(run.stdout)
        self.assertEqual(report['phase'], 'continuous_morning')
        self.assertNotIn('invalid_market_indices', report['market']['gaps'])
        self.assertEqual(report['market']['indices'][0]['name'], '沪指')
        self.assertNotIn('ACCOUNT_SECRET_SENTINEL', json.dumps(report))
        self.assertEqual(report['industry']['items'][0]['rank'], 1)
        self.assertIsNone(report['industry']['items'][0]['rank_change'])
        self.assertIn('source_changed', report['industry']['gaps'])
        self.assertIn('unavailable', report['concept']['gaps'])
        self.assertEqual(report['industry']['coverage'], 'partial')

    def test_invalid_time_and_incomparable_turnover_are_visible(self):
        data = {'as_of': '2026-11-13T10:30:00+08:00', 'trading_day': True,
                'market': {'source': 'A', 'quote_time': '2026-11-12T15:00:00+08:00', 'collected_at': '2026-11-13T10:30:00+08:00', 'turnover_window': '09:30-10:30', 'turnover_comparison': {'window': 'full_day', 'value': 200}}}
        run = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True, capture_output=True, check=True)
        market = json.loads(run.stdout)['market']
        self.assertIn('invalid_or_stale_time', market['gaps'])
        self.assertIn('incomparable_turnover_window', market['gaps'])
        self.assertNotIn('turnover_comparison', market)
        self.assertEqual(market['daily_bar_status'], 'intraday_unclosed')

    def test_allowlists_rankings_and_invalid_items(self):
        branch = {'source': 'S', 'quote_time': '2026-11-13T10:29:00+08:00',
                  'collected_at': '2026-11-13T10:30:00+08:00', 'coverage': 'complete',
                  'universe_id': 'u', 'sample_count': 2,
                  'items': [{'name': 'A', 'change_pct': 3, 'momentum_change_pct': 1},
                            {'name': 'B', 'change_pct': 2, 'momentum_change_pct': -1}]}
        data = {'as_of': '2026-11-13T10:30:00+08:00', 'trading_day': True,
                'industry': dict(branch, secret={'account_id': 'SECRET_SENTINEL'}),
                'concept': branch}
        result = json.loads(subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data),
                                           text=True, capture_output=True, check=True).stdout)
        self.assertEqual([x['name'] for x in result['industry']['top10']], ['A', 'B'])
        self.assertEqual(result['industry']['momentum_ranking']['items'][0]['momentum_change_pct'], 1)
        self.assertNotIn('SECRET_SENTINEL', json.dumps(result))
        unavailable = json.loads(json.dumps(data))
        unavailable['industry']['items'][0].pop('momentum_change_pct')
        result = json.loads(subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(unavailable),
                                           text=True, capture_output=True, check=True).stdout)
        self.assertEqual(result['industry']['momentum_ranking']['status'], 'unavailable')
        self.assertTrue(result['industry']['momentum_ranking']['gaps'])
        data['industry']['items'][0].pop('change_pct')
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True, capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn('Traceback', proc.stderr)

    def test_trading_day_requires_boolean_without_echoing_input(self):
        data = {'as_of': '2026-11-13T10:30:00+08:00',
                'trading_day': {'account_id': 'SENTINEL'}}
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True,
                              capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('invalid_snapshot_input', proc.stderr)
        self.assertNotIn('SENTINEL', proc.stdout + proc.stderr)
        self.assertNotIn('Traceback', proc.stderr)

    def test_numeric_allowlist_rejects_text_and_nonfinite_values_with_field_gaps(self):
        base = {'as_of': '2026-11-13T10:30:00+08:00', 'trading_day': True,
                'market': {'source': 'S', 'quote_time': '2026-11-13T10:29:00+08:00',
                           'collected_at': '2026-11-13T10:30:00+08:00',
                           'breadth': {'up': 10}}}
        invalid_values = ('SENTINEL_cost_basis', float('nan'), float('inf'), 10 ** 1000)
        for value in invalid_values:
            with self.subTest(value=str(value)[:32]):
                data = json.loads(json.dumps(base))
                data['market']['breadth']['up'] = value
                proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data),
                                      text=True, capture_output=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                result = json.loads(proc.stdout)
                self.assertNotIn('up', result['market']['breadth'])
                self.assertIn('invalid_market_breadth_up', result['market']['gaps'])
                self.assertNotIn('SENTINEL_cost_basis', proc.stdout)
                self.assertNotIn('NaN', proc.stdout)
                self.assertNotIn('Infinity', proc.stdout)

    def test_comparable_rank_changes(self):
        sector = {'source': 'A', 'quote_time': '2026-11-13T10:29:00+08:00', 'collected_at': '2026-11-13T10:30:00+08:00', 'coverage': 'complete', 'universe_id': 'v1', 'items': [{'name': 'A', 'change_pct': 2}, {'name': 'B', 'change_pct': 1}]}
        previous = {'source': 'A', 'coverage': 'complete', 'universe_id': 'v1', 'items': [{'name': 'A', 'rank': 2}, {'name': 'B', 'rank': 1}]}
        data = {'as_of': '2026-11-13T10:30:00+08:00', 'trading_day': True, 'industry': sector, 'previous': {'industry': previous}}
        run = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout)['industry']['items'][0]['rank_change'], 1)

if __name__ == '__main__':
    unittest.main()
