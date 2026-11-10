import copy
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/write_review.py'
NAMES = ('trades.md', 'trade_review.md')


def payload(day):
    date = day.isoformat()
    snapshot = {'date': date, 'source_time': date + 'T15:00:00+08:00',
                'fetched_at': date + 'T16:00:00+08:00', 'provenance': 'observed', 'account_id': 'synthetic-account',
                'date_confirmed': True, 'completeness': 'complete',
                'account': {'name': 'synthetic'}, 'positions': [{'code': '000001', 'quantity': '2'}]}
    evidence = {'date': date, 'source': 'synthetic archive', 'description': 'synthetic end-of-day record'}
    return {'date': date, 'trading_day': True, 'snapshot': snapshot,
            'historical_eod_evidence': evidence,
            'result_reconciled': False,
            'outputs': {'trades.md': '# 成交\n覆盖不足，不能认定无成交',
                        'trade_review.md': '# 数据质量门\n费用缺失\n# 结果评价\n结果：N/A（数据不可对账）\n'
                                           '# 过程评分\n执行 N/A：证据不足\n# 事实/计算/推断\n'
                                           '事实：覆盖不足；计算：无；推断：无法确认\n# 流程改进\n补充证据'}}


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.daily = self.root / '01_sources/research/daily'
        self.day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date() - dt.timedelta(days=2)
        self.data = payload(self.day)

    def run_cli(self, data):
        return subprocess.run([sys.executable, str(SCRIPT), '--root', str(self.root)],
                              input=json.dumps(data), text=True, capture_output=True)

    def test_valid_na_writes_exact_outputs(self):
        result = self.run_cli(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        dest = self.daily / self.day.isoformat()
        self.assertTrue(dest.is_dir())
        for name in NAMES:
            path = dest / name
            self.assertEqual(path.read_text(encoding='utf-8'), self.data['outputs'][name])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        # Assert holdings files are NOT written
        self.assertFalse((dest / 'holdings.md').exists())
        self.assertFalse((dest / 'holdings.json').exists())
        # Assert latest symlinks are NOT managed
        self.assertFalse((self.daily / 'latest_holdings.md').exists())
        self.assertFalse((self.daily / 'latest_holdings.json').exists())
        self.assertNotIn('synthetic', result.stdout)

    def test_invalid_snapshot_historical_and_required_fields_write_nothing(self):
        variants = []
        for key, value in [('date', '2000-01-01'), ('source_time', '2000-01-01T15:00:00+08:00'),
                           ('provenance', 'imported'), ('date_confirmed', False),
                           ('completeness', 'partial')]:
            item = copy.deepcopy(self.data)
            item['snapshot'][key] = value
            variants.append(item)
        for key in ('historical_eod_evidence', 'trading_day'):
            item = copy.deepcopy(self.data)
            del item[key]
            variants.append(item)
        item = copy.deepcopy(self.data)
        item['outputs']['trade_review.md'] = '结果：N/A（数据不可对账）'
        variants.append(item)
        item = copy.deepcopy(self.data)
        item['outputs']['trade_review.md'] = item['outputs']['trade_review.md'].replace('结果：N/A（数据不可对账）', '结果：盈利')
        variants.append(item)
        item = copy.deepcopy(self.data)
        item['date'] = '../escape'
        variants.append(item)
        for item in variants:
            with self.subTest(item=item):
                self.assertNotEqual(self.run_cli(item).returncode, 0)
                self.assertFalse(self.daily.exists())

    def test_missing_or_extra_output_keys_rejected(self):
        # Missing trade_review.md
        item = copy.deepcopy(self.data)
        del item['outputs']['trade_review.md']
        self.assertNotEqual(self.run_cli(item).returncode, 0)

        # Extra holdings.json
        item2 = copy.deepcopy(self.data)
        item2['outputs']['holdings.json'] = '{}'
        self.assertNotEqual(self.run_cli(item2).returncode, 0)

    def test_existing_file_protected_from_overwrite(self):
        dest = self.daily / self.day.isoformat()
        dest.mkdir(parents=True)
        (dest / 'trades.md').write_text('already exists')
        result = self.run_cli(self.data)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((dest / 'trades.md').read_text(), 'already exists')
        self.assertFalse((dest / 'trade_review.md').exists())

    def test_nonfinite_numbers_rejected(self):
        for value in ('NaN', 'Infinity', '-Infinity'):
            with self.subTest(value=value):
                raw = json.dumps(self.data)[:-1] + ', "unused": ' + value + '}'
                result = subprocess.run([sys.executable, str(SCRIPT), '--root', str(self.root)],
                                        input=raw, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.daily.exists())

    def test_future_day_rejected(self):
        future_day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date() + dt.timedelta(days=1)
        data = payload(future_day)
        result = self.run_cli(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.daily.exists())

    def test_rollback_on_write_error(self):
        dest = self.daily / self.day.isoformat()
        dest.mkdir(parents=True)
        # Create trade_review.md so that second file write fails
        (dest / 'trade_review.md').write_text('blocked')
        result = self.run_cli(self.data)
        self.assertNotEqual(result.returncode, 0)
        # First file trades.md should have been rolled back
        self.assertFalse((dest / 'trades.md').exists())


if __name__ == '__main__':
    unittest.main()
