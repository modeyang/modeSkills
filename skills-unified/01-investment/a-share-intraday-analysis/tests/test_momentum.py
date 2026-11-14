import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'intraday_metrics.py'

class MomentumTest(unittest.TestCase):
    def run_report(self, momentum):
        data = {'as_of': '2026-11-13T10:00:00+08:00', 'trading_day': True, 'momentum': momentum}
        result = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True, capture_output=True, check=True)
        return json.loads(result.stdout)['momentum']

    def test_single_snapshot_does_not_invent_momentum(self):
        result = self.run_report({'source': 'A', 'current': {'time': '2026-11-13T10:00:00+08:00', 'price': 9, 'high': 10}})
        self.assertEqual(result['mode'], 'single_snapshot')
        self.assertAlmostEqual(result['drawdown_pct'], -10)
        self.assertIsNone(result['returns_pct']['5'])
        self.assertEqual(result['change_status'], 'unavailable')

    def test_minutes_and_gaps(self):
        from datetime import datetime, timedelta
        start = datetime.fromisoformat('2026-11-13T09:30:00+08:00')
        points = [{'time': (start + timedelta(minutes=i)).isoformat(), 'price': 100 + i, 'amount': 100} for i in range(31)]
        data = {'source': 'A', 'current': dict(points[-1], high=132, cumulative_amount=13000, cumulative_volume=100), 'minutes': points, 'amount_unit': 'CNY', 'volume_unit': 'shares'}
        result = self.run_report(data)
        self.assertAlmostEqual(result['returns_pct']['5'], 4)
        self.assertAlmostEqual(result['returns_pct']['30'], 30)
        self.assertAlmostEqual(result['turnover_change_pct'], 0)
        self.assertEqual(result['vwap'], 130)
        del points[28]
        result = self.run_report(data)
        self.assertIsNone(result['returns_pct']['5'])
        self.assertIn('incomplete_5_minute_window', result['gaps'])

    def test_single_snapshot_has_no_vwap_and_bad_items_fail_cleanly(self):
        data = {'source': 'A', 'current': {'time': '2026-11-13T10:00:00+08:00', 'price': 10,
                'high': 11, 'cumulative_amount': 1000, 'cumulative_volume': 100}}
        result = self.run_report(data)
        self.assertIsNone(result['vwap'])
        malformed = {'as_of': '2026-11-13T10:00:00+08:00', 'trading_day': True,
                     'industry': {'source': 'A', 'quote_time': '2026-11-13T09:59:00+08:00',
                                  'collected_at': '2026-11-13T10:00:00+08:00',
                                  'items': [{'name': 'bad', 'change_pct': float('nan')}]}}
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(malformed), text=True,
                              capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn('Traceback', proc.stderr)
        malformed['industry']['items'][0]['change_pct'] = float('inf')
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(malformed), text=True,
                              capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn('Traceback', proc.stderr)
        huge = {'as_of': '2026-11-13T10:00:00+08:00', 'trading_day': True,
                'industry': {'source': 'A', 'quote_time': '2026-11-13T09:59:00+08:00',
                             'collected_at': '2026-11-13T10:00:00+08:00',
                             'items': [{'name': 'bad', 'change_pct': 10 ** 400}]}}
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(huge), text=True,
                              capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn('Traceback', proc.stderr)

    def test_snapshot_boundaries_and_units(self):
        current = {'time': '2026-11-13T10:00:00+08:00', 'price': 10, 'high': 11, 'cumulative_amount': 1000, 'cumulative_volume': 100}
        data = {'source': 'A', 'current': current, 'previous': {'source': 'A', 'time': '2026-11-13T09:53:00+08:00', 'price': 9}}
        result = self.run_report(data)
        self.assertEqual(result['interval_minutes'], 7)
        self.assertIsNone(result['returns_pct']['5'])
        self.assertIsNone(result['vwap'])
        for previous in [dict(data['previous'], source='B'), dict(data['previous'], time='2026-11-12T09:53:00+08:00'), dict(data['previous'], time='2026-11-13T09:25:00+08:00')]:
            data['previous'] = previous
            self.assertIn('incomparable_previous_snapshot', self.run_report(data)['gaps'])

    def test_lunch_and_breadth_membership(self):
        data = {'source': 'A', 'current': {'time': '2026-11-13T10:00:00+08:00', 'price': 10}, 'previous': {'source': 'A', 'time': '2026-11-13T09:55:00+08:00', 'price': 9}, 'members': [{'id': 'a', 'change_pct': 2}, {'id': 'b', 'change_pct': -1}, {'id': 'c', 'change_pct': -2}], 'previous_members': [{'id': 'a', 'change_pct': -1}, {'id': 'b', 'change_pct': -1}, {'id': 'c', 'change_pct': -1}]}
        result = self.run_report(data)
        self.assertEqual(result['breadth']['up_count_change'], 1)
        self.assertEqual(result['breadth']['median_pct'], -1)
        data['previous_members'][0]['id'] = 'd'
        self.assertIn('incomparable_members', self.run_report(data)['gaps'])
        data['current']['time'] = '2026-11-13T11:45:00+08:00'
        self.assertIn('invalid_current_time_source_or_price', self.run_report(data)['gaps'])
