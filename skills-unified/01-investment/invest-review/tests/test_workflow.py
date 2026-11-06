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
NAMES = ('holdings.md', 'holdings.json', 'trades.md', 'trade_review.md')


def payload(day):
    date = day.isoformat()
    snapshot = {'date': date, 'source_time': date + 'T15:00:00+08:00',
                'fetched_at': date + 'T16:00:00+08:00', 'provenance': 'observed',
                'date_confirmed': True, 'completeness': 'complete',
                'account': {'name': 'synthetic'}, 'positions': [{'code': '000001', 'quantity': '2'}]}
    return {'date': date, 'trading_day': True, 'snapshot': snapshot,
            'historical_eod_evidence': {'date': date, 'source': 'synthetic archive',
                                        'description': 'synthetic end-of-day record'},
            'result_reconciled': False,
            'outputs': {'holdings.md': '# 持仓\n合成持仓 000001',
                        'holdings.json': json.dumps({'snapshot': snapshot, 'account_updated_at': None,
                                                     'gaps': ['账户更新时间缺失']}),
                        'trades.md': '# 成交\n覆盖不足，不能认定无成交',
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

    def test_valid_na_writes_exact_outputs_and_relative_links(self):
        result = self.run_cli(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in NAMES:
            path = self.daily / self.day.isoformat() / name
            self.assertEqual(path.read_text(), self.data['outputs'][name])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        for extension in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + extension)),
                             f'{self.day}/holdings.{extension}')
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

    def test_existing_file_and_newer_latest_are_protected(self):
        self.daily.mkdir(parents=True)
        (self.daily / 'latest_holdings.md').write_text('user file')
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        self.assertEqual((self.daily / 'latest_holdings.md').read_text(), 'user file')
        self.assertFalse((self.daily / str(self.day)).exists())
        (self.daily / 'latest_holdings.md').unlink()
        newer = payload(self.day + dt.timedelta(days=1))
        self.assertEqual(self.run_cli(newer).returncode, 0)
        result = self.run_cli(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('preserved newer links', result.stdout)
        self.assertEqual(os.readlink(self.daily / 'latest_holdings.md'), f"{newer['date']}/holdings.md")
        self.assertEqual(os.readlink(self.daily / 'latest_holdings.json'), f"{newer['date']}/holdings.json")

    def test_older_links_update_to_newer_review(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        newer = payload(self.day + dt.timedelta(days=1))
        result = self.run_cli(newer)
        self.assertEqual(result.returncode, 0, result.stderr)
        for ext in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + ext)),
                             f"{newer['date']}/holdings.{ext}")

    def test_second_link_failure_restores_previous_pair(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        newer = payload(self.day + dt.timedelta(days=1))
        runner = '''import os, runpy, sys
replace = os.replace
calls = 0
def fail_second(src, dst):
    global calls
    calls += 1
    if calls == 2:
        raise OSError('synthetic failure')
    return replace(src, dst)
os.replace = fail_second
sys.argv = [sys.argv[1], '--root', sys.argv[2]]
runpy.run_path(sys.argv[0], run_name='__main__')
'''
        result = subprocess.run([sys.executable, '-c', runner, str(SCRIPT), str(self.root)],
                                input=json.dumps(newer), text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('previous links restored', result.stderr)
        for ext in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + ext)),
                             f'{self.day}/holdings.{ext}')

    def test_unsafe_paths_and_existing_date_protected(self):
        self.daily.mkdir(parents=True)
        (self.daily / 'latest_holdings.md').symlink_to('../elsewhere/holdings.md')
        (self.daily / 'latest_holdings.json').symlink_to('../elsewhere/holdings.json')
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        for ext in ('md', 'json'):
            (self.daily / ('latest_holdings.' + ext)).unlink()
        destination = self.daily / str(self.day)
        destination.mkdir()
        (destination / 'holdings.md').write_text('existing')
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        self.assertEqual((destination / 'holdings.md').read_text(), 'existing')

    def test_symlinked_output_directory_rejected(self):
        outside = self.root / 'outside'
        outside.mkdir()
        (self.root / '01_sources').symlink_to(outside)
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
