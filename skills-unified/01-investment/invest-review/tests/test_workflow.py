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
COLLECTOR = SCRIPT.parents[2] / 'portfolio-sync/scripts/portfolio_collector.py'
NAMES = ('holdings.md', 'holdings.json', 'trades.md', 'trade_review.md')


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
            'outputs': {'holdings.md': '# 持仓\n合成持仓 000001',
                        'holdings.json': json.dumps({'snapshot': snapshot, 'date': date,
                                                     'account': {**snapshot['account'], 'account_id': snapshot['account_id']},
                                                     'positions': snapshot['positions'], 'source': 'synthetic source',
                                                     'snapshot_date_confirmed': True, 'query_time': date + 'T17:00:00+08:00',
                                                     'historical_eod_evidence': evidence, 'account_updated_at': None,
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

    def test_older_legacy_without_evidence_is_superseded_and_preserved(self):
        older = self.day - dt.timedelta(days=1)
        directory = self.daily / str(older)
        directory.mkdir(parents=True)
        original = {'date': str(older), 'account': {'name': 'synthetic'}, 'positions': []}
        (directory / 'holdings.md').write_text('legacy synthetic holdings')
        (directory / 'holdings.json').write_text(json.dumps(original))
        for ext in ('md', 'json'):
            (self.daily / ('latest_holdings.' + ext)).symlink_to(f'{older}/holdings.{ext}')
        result = self.run_cli(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('updated', result.stdout)
        self.assertIn('结果：N/A', (self.daily / str(self.day) / 'trade_review.md').read_text())
        self.assertEqual((directory / 'holdings.md').read_text(), 'legacy synthetic holdings')
        self.assertEqual(json.loads((directory / 'holdings.json').read_text()), original)
        for ext in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + ext)),
                             f'{self.day}/holdings.{ext}')

    def test_legacy_same_or_newer_requires_full_evidence(self):
        for offset in (0, 1):
            with self.subTest(offset=offset), tempfile.TemporaryDirectory() as tmp:
                self.root = Path(tmp).resolve()
                self.daily = self.root / '01_sources/research/daily'
                old_day = self.day + dt.timedelta(days=offset)
                directory = self.daily / str(old_day)
                directory.mkdir(parents=True)
                (directory / 'holdings.md').write_text('legacy')
                (directory / 'holdings.json').write_text(json.dumps({'date': str(old_day)}))
                for ext in ('md', 'json'):
                    (self.daily / ('latest_holdings.' + ext)).symlink_to(f'{old_day}/holdings.{ext}')
                self.assertNotEqual(self.run_cli(self.data).returncode, 0)
                self.assertEqual(os.readlink(self.daily / 'latest_holdings.json'), f'{old_day}/holdings.json')
                self.assertEqual((directory / 'holdings.md').read_text(), 'legacy')

    def test_older_legacy_unsafe_entries_are_rejected(self):
        for case in ('bad_json', 'wrong_date', 'nested_date', 'conflict', 'bad_evidence',
                     'bad_time', 'bad_structure', 'traversal', 'mismatched_links', 'directory_symlink', 'target_symlink'):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                self.root = Path(tmp).resolve()
                self.daily = self.root / '01_sources/research/daily'
                older = self.day - dt.timedelta(days=1)
                directory = self.daily / str(older)
                directory.mkdir(parents=True)
                (directory / 'holdings.md').write_text('legacy')
                contents = {'date': str(older)}
                if case == 'wrong_date':
                    contents['date'] = str(self.day)
                elif case == 'nested_date':
                    contents['snapshot'] = {'date': str(self.day)}
                elif case == 'bad_time':
                    contents['source_time'] = str(self.day) + 'T15:00:00+08:00'
                elif case == 'bad_structure':
                    contents['positions'] = 'invalid'
                elif case == 'conflict':
                    contents['provenance'] = 'imported'
                elif case == 'bad_evidence':
                    contents['historical_eod_evidence'] = {'date': str(self.day)}
                (directory / 'holdings.json').write_text('{' if case == 'bad_json' else json.dumps(contents))
                if case == 'target_symlink':
                    (directory / 'holdings.md').unlink()
                    (directory / 'holdings.md').symlink_to(directory / 'holdings.json')
                if case == 'directory_symlink':
                    actual = self.daily / 'actual'
                    directory.rename(actual)
                    directory.symlink_to(actual, target_is_directory=True)
                for ext in ('md', 'json'):
                    target = f'{older}/holdings.{ext}'
                    if case == 'traversal':
                        target = f'../daily/{target}'
                    elif case == 'mismatched_links' and ext == 'md':
                        target = f'{self.day}/holdings.md'
                    (self.daily / ('latest_holdings.' + ext)).symlink_to(target)
                result = self.run_cli(self.data)
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertFalse((self.daily / str(self.day)).exists())
                self.assertEqual((directory / 'holdings.json').read_text(),
                                 '{' if case == 'bad_json' else json.dumps(contents))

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
        self.assertEqual(list((self.daily / newer['date']).iterdir()), [])
        self.assertEqual(self.run_cli(newer).returncode, 0)
        for ext in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + ext)),
                             f"{newer['date']}/holdings.{ext}")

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

    def test_existing_date_directory_and_collision_rollback(self):
        destination = self.daily / str(self.day)
        destination.mkdir(parents=True)
        (destination / 'other.md').write_text('unrelated')
        (destination / 'trades.md').write_text('existing')
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        self.assertEqual(sorted(p.name for p in destination.iterdir()), ['other.md', 'trades.md'])
        self.assertEqual((destination / 'trades.md').read_text(), 'existing')
        (destination / 'trades.md').unlink()
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        self.assertEqual((destination / 'other.md').read_text(), 'unrelated')

    def test_flat_legacy_latest_evidence(self):
        newer = payload(self.day + dt.timedelta(days=1))
        destination = self.daily / newer['date']
        destination.mkdir(parents=True)
        (destination / 'holdings.md').write_text('legacy')
        flat = dict(newer['snapshot'])
        flat['snapshot_date_confirmed'] = flat.pop('date_confirmed')
        flat['historical_eod_evidence'] = newer['historical_eod_evidence']
        (destination / 'holdings.json').write_text(json.dumps(flat))
        for ext in ('md', 'json'):
            (self.daily / ('latest_holdings.' + ext)).symlink_to(f"{newer['date']}/holdings.{ext}")
        unknown = dict(flat, provenance='unknown')
        (destination / 'holdings.json').write_text(json.dumps(unknown))
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        self.assertFalse((self.daily / str(self.day)).exists())
        (destination / 'holdings.json').write_text(json.dumps(dict(flat, verification_status='unconfirmed')))
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        (destination / 'holdings.json').write_text(json.dumps(flat))
        result = self.run_cli(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('preserved newer links', result.stdout)

    def test_query_time_snapshot_and_historical_evidence_validation(self):
        for change in ('missing_query', 'same_query', 'bad_query', 'boolean', 'evidence'):
            item = copy.deepcopy(self.data)
            holdings = json.loads(item['outputs']['holdings.json'])
            if change == 'missing_query':
                del holdings['query_time']
            elif change == 'same_query':
                holdings['query_time'] = item['snapshot']['fetched_at']
            elif change == 'bad_query':
                holdings['query_time'] = 'synthetic'
            elif change == 'boolean':
                holdings['snapshot']['date_confirmed'] = 1
            else:
                holdings['historical_eod_evidence']['description'] = 'different'
            item['outputs']['holdings.json'] = json.dumps(holdings)
            with self.subTest(change=change):
                self.assertNotEqual(self.run_cli(item).returncode, 0)
                self.assertFalse(self.daily.exists())

    def test_stored_snapshot_mismatch_rejected(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        path = self.daily / str(self.day) / 'holdings.json'
        holdings = json.loads(path.read_text())
        holdings['snapshot_date_confirmed'] = 1
        path.write_text(json.dumps(holdings))
        result = self.run_cli(payload(self.day + dt.timedelta(days=1)))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.daily / str(self.day + dt.timedelta(days=1))).exists())

    def test_existing_latest_requires_complete_contract_and_consistent_evidence(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        path = self.daily / str(self.day) / 'holdings.json'
        original = json.loads(path.read_text())
        newer = payload(self.day - dt.timedelta(days=1))
        variants = []
        for field in ('date', 'account', 'positions', 'snapshot_date_confirmed', 'source',
                      'query_time', 'account_updated_at', 'gaps', 'historical_eod_evidence'):
            item = copy.deepcopy(original)
            del item[field]
            variants.append(item)
        for location in ('top', 'snapshot', 'position'):
            for field, value in [('verification_status', 'unconfirmed'), ('positions_are_calculated', True),
                                 ('snapshot_date_status', 'reconstructed_from_trades')]:
                if location == 'position':
                    continue
                item = copy.deepcopy(original)
                (item if location == 'top' else item['snapshot'])[field] = value
                variants.append(item)
            item = copy.deepcopy(original)
            target = item['positions'][0] if location == 'top' else item['snapshot']['positions'][0]
            target['quantity_source'] = 'reconstructed'
            variants.append(item)
        item = copy.deepcopy(original)
        item['source_time'] = '2000-01-01T15:00:00+08:00'
        variants.append(item)
        for field, value in [('account_id', 'other'), ('account_id', ''), ('positions', [{'quantity': '1'}])]:
            item = copy.deepcopy(original)
            item['snapshot'][field] = value
            variants.append(item)
        flat = dict(self.data['snapshot'], snapshot_date_confirmed=True,
                    historical_eod_evidence=self.data['historical_eod_evidence'])
        for mutation in ('missing_account', 'missing_evidence', 'bad_evidence', 'quantity', 'conflict'):
            item = copy.deepcopy(flat)
            if mutation == 'missing_account':
                del item['account_id']
            elif mutation == 'missing_evidence':
                del item['historical_eod_evidence']
            elif mutation == 'bad_evidence':
                item['historical_eod_evidence']['date'] = '2000-01-01'
            elif mutation == 'quantity':
                item['positions'][0]['quantity_source'] = 'reconstructed'
            else:
                item['verification_status'] = 'unconfirmed'
            variants.append(item)
        for item in variants:
            with self.subTest(item=item):
                path.write_text(json.dumps(item))
                self.assertNotEqual(self.run_cli(newer).returncode, 0)
                self.assertFalse((self.daily / newer['date']).exists())
                self.assertEqual(os.readlink(self.daily / 'latest_holdings.md'), f'{self.day}/holdings.md')
        path.write_text(json.dumps(original))
        self.assertEqual(self.run_cli(newer).returncode, 0)

    def test_nonfinite_numbers_rejected_everywhere(self):
        for value in ('NaN', 'Infinity', '-Infinity', '1e999'):
            with self.subTest(value=value):
                raw = json.dumps(self.data)[:-1] + ', "unused": ' + value + '}'
                result = subprocess.run([sys.executable, str(SCRIPT), '--root', str(self.root)],
                                        input=raw, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                item = copy.deepcopy(self.data)
                item['outputs']['holdings.json'] = item['outputs']['holdings.json'][:-1] + ', "unused": ' + value + '}'
                self.assertNotEqual(self.run_cli(item).returncode, 0)
                self.assertFalse(self.daily.exists())
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        path = self.daily / str(self.day) / 'holdings.json'
        path.write_text(path.read_text()[:-1] + ', "unused": NaN}')
        self.assertNotEqual(self.run_cli(payload(self.day + dt.timedelta(days=1))).returncode, 0)

    def test_failed_link_restoration_preserves_outputs_for_inspection(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        newer = payload(self.day + dt.timedelta(days=1))
        runner = """import os, runpy, sys
replace = os.replace
calls = 0
def fail_after_first(src, dst):
    global calls
    calls += 1
    if calls >= 2:
        raise OSError('synthetic failure')
    return replace(src, dst)
os.replace = fail_after_first
sys.argv = [sys.argv[1], '--root', sys.argv[2]]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, '-c', runner, str(SCRIPT), str(self.root)],
                                input=json.dumps(newer), text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('inspect both links', result.stderr)
        for name in NAMES:
            self.assertEqual((self.daily / newer['date'] / name).read_text(), newer['outputs'][name])

    def test_failed_output_rollback_reports_manual_inspection(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        newer = payload(self.day + dt.timedelta(days=1))
        runner = """import os, pathlib, runpy, sys
replace = os.replace
calls = 0
def fail_second(src, dst):
    global calls
    calls += 1
    if calls == 2:
        raise OSError('synthetic link failure')
    return replace(src, dst)
def fail_unlink(self, *args, **kwargs):
    if self.name == 'trade_review.md':
        raise OSError('synthetic output cleanup failure')
    return unlink(self, *args, **kwargs)
unlink = pathlib.Path.unlink
os.replace = fail_second
pathlib.Path.unlink = fail_unlink
sys.argv = [sys.argv[1], '--root', sys.argv[2]]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, '-c', runner, str(SCRIPT), str(self.root)],
                                input=json.dumps(newer), text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('inspect date directory', result.stderr)
        for name in NAMES:
            self.assertEqual((self.daily / newer['date'] / name).read_text(), newer['outputs'][name])
        for ext in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + ext)), f'{self.day}/holdings.{ext}')

    def test_collector_snapshot_to_writer_and_import_preview(self):
        db = self.root / 'synthetic.sqlite'
        base = [sys.executable, str(COLLECTOR), '--db', str(db)]
        fake = self.root / 'opencli'
        timestamp = str(int(dt.datetime.combine(self.day, dt.time(15), dt.timezone(dt.timedelta(hours=8))).timestamp()))
        fake.write_text("""#!/usr/bin/env python3
import json, sys
kind = sys.argv[sys.argv.index('--kind') + 1]
timestamp = TIMESTAMP
values = {'accounts': {'manual': [{'manual_id': 'synthetic-account', 'upload_time': timestamp}], 'common': [], 'rzrq': [], 'fund': []},
          'positions': {'upload_time': timestamp, 'position': [{'code': '000001', 'count': '2'}]},
          'trades': {'total': '0', 'page': '1', 'max_page': '1', 'count': '200', 'list': []}}
print(json.dumps({'ok': True, 'data': {'status': 200, 'body': json.dumps({'error_code': 0, 'ex_data': values[kind]})}}))
""".replace('TIMESTAMP', repr(timestamp)))
        fake.chmod(0o700)
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ['PATH'])
        subprocess.run(base + ['collect'], check=True, capture_output=True, text=True, env=env)
        result = subprocess.run(base + ['snapshots', '--date', str(self.day)], check=True, capture_output=True, text=True)
        snapshot = json.loads(result.stdout)['snapshots'][0]
        self.data['snapshot'] = snapshot
        holdings = json.loads(self.data['outputs']['holdings.json'])
        holdings.update(snapshot=snapshot, account={**snapshot['account'], 'account_id': snapshot['account_id']},
                        positions=snapshot['positions'], query_time=dt.datetime.now(dt.timezone.utc).isoformat())
        self.data['outputs']['holdings.json'] = json.dumps(holdings)
        result = self.run_cli(self.data)
        self.assertEqual(result.returncode, 0, result.stderr)
        path = self.daily / str(self.day) / 'holdings.json'
        result = subprocess.run(base + ['import-holdings', str(path), '--preview'], check=True, capture_output=True, text=True)
        imported = json.loads(result.stdout)
        self.assertEqual(imported['position_count'], 1)
        self.assertTrue(imported['source_evidence']['query_time'])
        self.assertTrue(imported['source_evidence']['snapshot_date_confirmed'])
        self.assertFalse(imported['date_confirmed'])

    def test_link_temp_cleanup_failure_restores_previous_pair(self):
        self.assertEqual(self.run_cli(self.data).returncode, 0)
        runner = """import runpy, sys, tempfile
cleanup = tempfile.TemporaryDirectory.cleanup
calls = 0
def fail_once(self):
    global calls
    calls += 1
    cleanup(self)
    if calls == 1:
        raise OSError('synthetic cleanup failure')
tempfile.TemporaryDirectory.cleanup = fail_once
sys.argv = [sys.argv[1], '--root', sys.argv[2]]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        result = subprocess.run([sys.executable, '-c', runner, str(SCRIPT), str(self.root)],
                                input=json.dumps(payload(self.day + dt.timedelta(days=1))), text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('previous links restored', result.stderr)
        for ext in ('md', 'json'):
            self.assertEqual(os.readlink(self.daily / ('latest_holdings.' + ext)), f'{self.day}/holdings.{ext}')

    def test_symlinked_output_directory_rejected(self):
        outside = self.root / 'outside'
        outside.mkdir()
        (self.root / '01_sources').symlink_to(outside)
        self.assertNotEqual(self.run_cli(self.data).returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
