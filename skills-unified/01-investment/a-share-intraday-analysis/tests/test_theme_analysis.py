import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'theme_analysis.py'


def run(data):
    result = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


class ThemeAnalysisTest(unittest.TestCase):
    def test_concentrated_board_and_sourced_exposures(self):
        result = run({'themes': [{'name': '机器人', 'source': 'board-source', 'coverage': 'partial', 'change_pct': 2, 'constituents': [{'code': 'A', 'change_pct': 5}, {'code': 'B', 'change_pct': -1}, {'code': 'C', 'change_pct': -2}], 'companies': [{'code': 'A', 'relative_strength': 3, 'drawdown_pct': -1, 'turnover': 100, 'exposures': [{'level': 'theme_association', 'claim': '概念关联', 'source': 'catalog'}, {'level': 'direct_business', 'claim': '生产电机', 'source': 'filing'}, {'level': 'revenue_realization', 'claim': '收入已确认', 'source': 'annual report'}]}]}]})
        theme = result['themes'][0]
        self.assertEqual(theme['participation']['assessment'], 'concentrated_move')
        self.assertEqual(theme['participation']['up'], 1)
        self.assertEqual(theme['ranking_scope'], 'covered_sample')
        self.assertEqual([e['level'] for e in theme['companies'][0]['exposures']], ['theme_association', 'direct_business', 'revenue_realization'])
        self.assertEqual(theme['companies'][0]['relative_strength'], 3)

    def test_unknown_mapping_and_independent_move_are_explicit(self):
        result = run({'themes': [{'name': '物理AI', 'constituents': [], 'companies': [{'code': 'X', 'change_pct': 8, 'exposures': [{'level': 'direct_business', 'claim': '传感器'}]}]}]})
        theme = result['themes'][0]
        self.assertEqual(theme['coverage'], 'unknown')
        self.assertEqual(theme['participation']['assessment'], 'unavailable')
        self.assertEqual(theme['companies'][0]['board_resonance'], 'unverified')
        self.assertEqual(theme['companies'][0]['exposures'][0]['status'], 'unverified_missing_source')

    def test_unknown_exposure_fields_are_not_serialized(self):
        marker = 'ACCOUNT_SECRET_SENTINEL'
        result = run({'themes': [{'name': 'x', 'companies': [{'code': 'A', 'exposures': [
            {'level': 'direct_business', 'claim': 'public claim', 'source': 'filing',
             'account_id': marker, 'nested': {'quantity': marker}}]}]}]})
        self.assertNotIn(marker, json.dumps(result, ensure_ascii=False))
        self.assertEqual(set(result['themes'][0]['companies'][0]['exposures'][0]),
                         {'level', 'claim', 'source', 'status'})

    def test_null_entries_are_rejected_without_traceback_or_echo(self):
        for data in ({'themes': [None]}, {'themes': [{'name': 'x', 'constituents': [None]}]},
                     {'themes': [{'name': 'x', 'companies': [None]}]}):
            proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True,
                                  capture_output=True)
            self.assertEqual(proc.returncode, 1)
            self.assertNotIn('Traceback', proc.stderr)
            self.assertNotIn('AttributeError', proc.stderr)
            self.assertIn('gaps: invalid_theme_input', proc.stderr)

    def test_missing_themes_and_invalid_constituent_values_are_gaps(self):
        proc = subprocess.run([sys.executable, str(SCRIPT)], input='{}', text=True,
                              capture_output=True, check=True)
        self.assertIn('themes_unavailable', json.loads(proc.stdout)['gaps'])

        invalid_values = (float('nan'), float('inf'), 10 ** 1000)
        for value in invalid_values:
            with self.subTest(value=str(value)[:32]):
                data = {'themes': [{'name': 'x', 'source': 's', 'change_pct': 1,
                                    'constituents': [{'change_pct': 1}, {'change_pct': value}]}]}
                proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data),
                                      text=True, capture_output=True, check=True)
                result = json.loads(proc.stdout)
                self.assertEqual(result['themes'][0]['participation']['observed'], 1)
                self.assertEqual(result['themes'][0]['participation']['supplied'], 2)
                self.assertIn('theme_0_constituent_1_change_pct_unavailable', result['gaps'])
                self.assertNotIn('NaN', proc.stdout)
                self.assertNotIn('Infinity', proc.stdout)
                self.assertNotIn('Traceback', proc.stderr)

    def test_invalid_theme_and_company_metrics_are_reported_as_gaps(self):
        invalid_values = (None, float('nan'), float('inf'), 10 ** 1000, 'not-a-number')
        themes = []
        for value in invalid_values:
            themes.append({'name': str(value)[:12], 'source': 's', 'change_pct': value,
                           'constituents': [], 'companies': [{'code': 'X',
                               'change_pct': value, 'relative_strength': value,
                               'drawdown_pct': value, 'turnover': value}]})
        result = run({'themes': themes})
        for index, theme in enumerate(result['themes']):
            self.assertIsNone(theme['change_pct'])
            self.assertTrue(any(gap.startswith(f'theme_{index}_change_pct_') for gap in result['gaps']))
            for field in ('change_pct', 'relative_strength', 'drawdown_pct', 'turnover'):
                self.assertTrue(any(gap.startswith(f'theme_{index}_company_0_{field}_')
                                    for gap in result['gaps']), result['gaps'])
        self.assertNotIn('Infinity', json.dumps(result))
        self.assertNotIn('NaN', json.dumps(result))

    def test_null_and_non_object_input_have_fixed_errors_without_traceback(self):
        for value in ('null', '[]', '"bad"'):
            proc = subprocess.run([sys.executable, str(SCRIPT)], input=value, text=True,
                                  capture_output=True)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, '❌ Invalid input; gaps: invalid_theme_input\n')

    def test_large_finite_constituents_keep_median_finite(self):
        data = {'themes': [{'name': 'x', 'constituents': [
            {'change_pct': 1e308}, {'change_pct': 1e308}]}]}
        proc = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data), text=True,
                              capture_output=True, check=True)
        result = json.loads(proc.stdout)
        self.assertEqual(result['themes'][0]['participation']['sample_median_change_pct'], 1e308)
        self.assertNotIn('Infinity', proc.stdout)

    def test_broad_participation_and_generic_theme(self):
        result = run({'themes': [{'name': '自定义', 'source': 'S', 'coverage': 'complete', 'change_pct': 1, 'constituents': [{'code': 'A', 'change_pct': 1}, {'code': 'B', 'change_pct': 2}, {'code': 'C', 'change_pct': -1}], 'companies': [{'code': 'A'}]}]})
        self.assertEqual(result['themes'][0]['participation']['assessment'], 'broad_participation')
        self.assertEqual(result['themes'][0]['companies'][0]['mapping_status'], 'unknown')

if __name__ == '__main__':
    unittest.main()
