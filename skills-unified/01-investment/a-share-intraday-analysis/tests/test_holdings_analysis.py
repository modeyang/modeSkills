import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'holdings_analysis.py'


def analyze(data):
    result = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True,
                            capture_output=True, check=True)
    return json.loads(result.stdout)


class HoldingsAnalysisTest(unittest.TestCase):
    def test_positions_portfolio_theme_overlap_and_risk_proxy(self):
        result = analyze({
            'account_snapshot': {'as_of': '2026-11-12T10:00:00+08:00', 'status': 'current'},
            'market': {'as_of': '2026-11-12T10:00:00+08:00', 'status': 'ok', 'items': [
                {'code': '600001.SH', 'change_pct': 4.0, 'evidence': ['quote']},
                {'code': '000002.SZ', 'change_pct': -2.0, 'evidence': ['quote']}]},
            'themes': {'status': 'ok', 'items': [
                {'name': '机器人', 'change_pct': 2.0, 'companies': [{'code': '600001.SH', 'exposures': [
                    {'level': 'direct_business', 'claim': '伺服电机', 'source': 'filing'}]}]},
                {'name': '高端制造', 'change_pct': 1.0, 'companies': [{'code': '600001.SH', 'exposures': [
                    {'level': 'theme_association', 'claim': '主题关联', 'source': 'catalog'}]}]}]},
            'momentum': {'status': 'ok', 'items': [
                {'code': '600001.SH', 'change': 'strengthening', 'evidence': ['5m acceleration']}]},
            'holdings': [{'code': '600001.SH', 'name': '合成甲', 'quantity': 10, 'market_value': 600,
                          'cost_basis': 40, 'available_quantity': 0},
                         {'code': '000002.SZ', 'name': '合成乙', 'quantity': 10, 'market_value': 400,
                          'cost_basis': 50, 'available_quantity': 0}],
            'account_fields': {'cash': None, 'financing': None},
            'trading_fields': {'restrictions': None, 'lot_size': None, 'fees': None}
        })
        self.assertEqual(result['snapshot_status'], 'current')
        self.assertEqual(result['portfolio']['denominator'], 'supplied_holdings_market_value')
        self.assertEqual(result['portfolio']['market_value_denominator'], 1000)
        self.assertEqual([x['weight_pct'] for x in result['positions']], [60, 40])
        self.assertEqual(result['positions'][0]['theme_matches'][0]['name'], '机器人')
        self.assertEqual(result['portfolio']['theme_overlap'][0]['name'], '机器人')
        self.assertEqual(result['portfolio']['risk_contribution'][0]['code'], '600001.SH')
        self.assertEqual(result['positions'][0]['momentum_change'], 'strengthening')
        self.assertTrue(result['positions'][0]['conditional_observation'])
        serialized = repr(result)
        for secret in ('合成甲', '合成乙', "'quantity':", "'cost_basis':", "'market_value':"):
            self.assertNotIn(secret, serialized)

    def test_old_snapshot_and_missing_execution_context_are_gaps(self):
        result = analyze({
            'account_snapshot': {'as_of': '2026-11-11T15:00:00+08:00', 'status': 'previous'},
            'market': {'as_of': '2026-11-12T10:01:00+08:00', 'status': 'ok', 'items': []},
            'holdings': [{'code': '600001.SH', 'quantity': 2, 'market_value': 100}],
            'account_fields': {}, 'trading_fields': {}
        })
        self.assertEqual(result['snapshot_status'], 'previous_known')
        self.assertTrue(any('snapshot_or_market_time_misaligned' in gap for gap in result['gaps']))
        self.assertIn('cash_unavailable', result['gaps'])
        self.assertIn('financing_unavailable', result['gaps'])
        for field in ('available_quantity', 'restrictions', 'lot_size', 'fees'):
            self.assertIn(field + '_unavailable', result['gaps'])
        self.assertIn('板块或主题证据变化', result['positions'][0]['invalidations'])
        self.assertIn('不得判断做T可行性', result['positions'][0]['conditional_observation'])
        self.assertNotIn('leverage', result)
        self.assertNotIn('total_position_pct', result['portfolio'])

    def test_failed_branches_preserve_available_market_data(self):
        result = analyze({
            'account_snapshot': {'as_of': '2026-11-12T10:00:00+08:00', 'status': 'current'},
            'market': {'status': 'failed', 'error': 'synthetic offline failure'},
            'themes': {'status': 'failed'}, 'momentum': {'status': 'failed'},
            'holdings': [{'code': '600001.SH', 'quantity': 3, 'market_value': 300}]
        })
        position = result['positions'][0]
        self.assertIn('market_unavailable', position['gaps'])
        self.assertIn('themes_unavailable', position['gaps'])
        self.assertIn('momentum_unavailable', position['gaps'])
        self.assertIn('行情分支不可用', position['invalidations'])
        self.assertEqual(result['portfolio']['market_value_denominator'], 300)
        self.assertNotIn('synthetic offline failure', repr(result))

    def test_private_evidence_is_projected_and_attention_and_news_are_reported(self):
        marker = 'ACCOUNT_SECRET_SENTINEL'
        result = analyze({
            'account_snapshot': {'as_of': '2026-11-12T10:00:00+08:00', 'status': 'current'},
            'market': {'as_of': '2026-11-12T10:00:00+08:00', 'status': 'ok',
                       'items': [{'code': '600001.SH', 'change_pct': 1,
                                  'evidence': [{'account_id': marker, 'detail': marker}]}]},
            'themes': {'status': 'ok', 'items': []},
            'momentum': {'status': 'ok', 'items': [{'code': '600001.SH',
                       'evidence': [{'quantity': marker, 'detail': marker}]}]},
            'news': {'status': 'failed', 'error': marker},
            'holdings': [{'code': '600001.SH', 'quantity': 12345, 'cost_basis': 67,
                          'market_value': 100}],
        })
        payload = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(marker, payload)
        self.assertNotIn('12345', payload)
        self.assertNotIn('67', payload)
        self.assertEqual(result['positions'][0]['attention_order'], '等待确认')
        self.assertIn('news_unavailable', result['gaps'])
        self.assertIn('news_unavailable', result['portfolio']['gaps'])

    def test_invalid_or_misaligned_times_cannot_be_current(self):
        result = analyze({'account_snapshot': {'as_of': '2026-11-12T04:00:00Z', 'status': 'current'},
                          'market': {'as_of': '2026-11-12T10:00:00+08:00', 'items': []},
                          'holdings': [{'code': 'X', 'market_value': 1}]})
        self.assertEqual(result['snapshot_status'], 'unknown')
        self.assertTrue(any('snapshot_or_market' in gap for gap in result['gaps']))
        no_zone = analyze({'account_snapshot': {'as_of': '2026-11-12T10:00:00', 'status': 'current'},
                           'market': {'as_of': '2026-11-12T10:00:00+08:00', 'items': []},
                           'holdings': []})
        self.assertEqual(no_zone['snapshot_status'], 'unknown')
        self.assertIn('snapshot_or_market_time_invalid', no_zone['gaps'])
        invalid = analyze({'account_snapshot': {'as_of': 'ACCOUNT_SECRET_SENTINEL', 'status': 'current'},
                           'market': {'as_of': '2026-11-12T10:00:00+08:00', 'items': []},
                           'holdings': []})
        self.assertNotIn('ACCOUNT_SECRET_SENTINEL', json.dumps(invalid))

    def test_overflowing_risk_proxy_is_null_with_gaps_and_keeps_other_positions(self):
        result = analyze({
            'market': {'status': 'ok', 'items': [
                {'code': 'HUGE', 'change_pct': 1e308}, {'code': 'NORMAL', 'change_pct': 2}]},
            'holdings': [{'code': 'HUGE', 'market_value': 1e308},
                         {'code': 'NORMAL', 'market_value': 1}]})
        huge = next(item for item in result['positions'] if item['code'] == 'HUGE')
        self.assertEqual(huge['weight_pct'], 100)
        self.assertTrue(any('risk_contribution' in gap for gap in huge['gaps']))
        contributions = {item['code']: item['risk_contribution_pct']
                         for item in result['portfolio']['risk_contribution']}
        self.assertIsNone(contributions['HUGE'])
        self.assertEqual(contributions['NORMAL'], 100)
        encoded = json.dumps(result, allow_nan=False)
        self.assertNotIn('Infinity', encoded)
        self.assertNotIn('NaN', encoded)

    def test_overflowing_market_value_denominator_is_reported_without_losing_positions(self):
        result = analyze({'holdings': [{'code': 'A', 'market_value': 1e308},
                                       {'code': 'B', 'market_value': 1e308}]})
        self.assertEqual(len(result['positions']), 2)
        self.assertTrue(all(item['weight_pct'] is None for item in result['positions']))
        self.assertIsNone(result['portfolio']['market_value_denominator'])
        self.assertIn('market_value_denominator_overflow', result['gaps'])
        self.assertNotIn('Infinity', json.dumps(result, allow_nan=False))

    def test_zero_or_missing_market_values_do_not_invent_weights(self):
        result = analyze({'holdings': [
            {'code': '600001.SH', 'quantity': 1, 'market_value': None},
            {'code': '000002.SZ', 'quantity': 1, 'market_value': 0}]})
        self.assertIsNone(result['positions'][0]['weight_pct'])
        self.assertIsNone(result['portfolio']['market_value_denominator'])
        self.assertIn('market_value_denominator_unavailable', result['gaps'])


if __name__ == '__main__':
    unittest.main()
