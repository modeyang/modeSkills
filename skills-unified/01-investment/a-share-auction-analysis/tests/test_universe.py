"""Offline tests for T2 universe assembly: watchlist four purposes -> capped universe."""
import contextlib
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ENGINE = SKILL / 'scripts/auction_engine.py'
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
WATCHLIST = FIXTURES / 'watchlist'
WATCHLIST_CAP = FIXTURES / 'watchlist_cap'
RECORDED_DAY = '2026-11-11'
DAILY = Path('01_sources/research/daily')

sys.path.insert(0, str(SKILL / 'scripts'))
universe = importlib.import_module('universe')

PRIVATE_KEYS = ('account', 'quantity', 'cost', 'market_value', 'pnl', 'profit',
                'liability', 'broker', 'position_id')


def write_watchlist(base, day, payload):
    path = Path(base) / DAILY / day / 'watchlist.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {'created_at': f'{day}T20:00:00+08:00',
               'published_at': f'{day}T20:00:00+08:00', **payload}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    return path


def keys_of(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from keys_of(child)
    elif isinstance(value, list):
        for child in value:
            yield from keys_of(child)


@contextlib.contextmanager
def investrag_root(path):
    previous = os.environ.get('INVESTRAG_ROOT')
    os.environ['INVESTRAG_ROOT'] = str(path)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop('INVESTRAG_ROOT', None)
        else:
            os.environ['INVESTRAG_ROOT'] = previous


def run_engine(*args, root=None):
    env = dict(os.environ)
    if root is not None:
        env['INVESTRAG_ROOT'] = str(root)
    started = time.monotonic()
    result = subprocess.run([sys.executable, str(ENGINE), *args], text=True,
                            capture_output=True, env=env)
    return result, time.monotonic() - started


class ResearchRootTest(unittest.TestCase):
    def test_default_root_is_home_relative_not_a_machine_literal(self):
        self.assertEqual(universe.DEFAULT_ROOT, Path.home() / 'INVESTRAG')
        shipped = (SKILL / 'scripts/universe.py').read_text(encoding='utf-8')
        self.assertNotIn('/Users/', shipped, 'no machine-specific absolute path may ship')

    def test_env_override_wins(self):
        previous = os.environ.get('INVESTRAG_ROOT')
        with tempfile.TemporaryDirectory() as other:
            os.environ['INVESTRAG_ROOT'] = other
            try:
                self.assertEqual(universe.root(), Path(other))
            finally:
                if previous is None:
                    os.environ.pop('INVESTRAG_ROOT', None)
                else:
                    os.environ['INVESTRAG_ROOT'] = previous


class WatchlistAssemblyTest(unittest.TestCase):
    def test_four_purposes_merge_in_priority_order_keeping_all_source_roles(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=WATCHLIST)
        codes = [row['thscode'] for row in assembled['universe']]
        # holdings -> core_candidates -> bellwether -> risk, dedupe keeps first sighting
        self.assertEqual(codes, ['000001.SZ', '300007.SZ', '688655.SH', '920157.BJ',
                                 '600519.SH', '002931.SZ', '600408.SH', '601188.SH'])
        roles = {row['thscode']: row['source_roles'] for row in assembled['universe']}
        self.assertEqual(roles['000001.SZ'], ['holdings', 'core_candidates'])
        self.assertEqual(roles['600519.SH'], ['core_candidates', 'bellwether'])
        self.assertEqual(roles['600408.SH'], ['bellwether', 'risk'])
        self.assertEqual(roles['601188.SH'], ['risk'])
        self.assertEqual(assembled['source']['counts'],
                         {'holdings': 4, 'core_candidates': 3, 'bellwether': 2, 'risk': 2})
        self.assertEqual(assembled['source']['matched'], True)
        self.assertEqual(assembled['source']['target_trade_date'], RECORDED_DAY)
        self.assertEqual(assembled['gaps'], [])

    def test_cap_keeps_fifteen_and_records_count_and_reason(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=WATCHLIST_CAP)
        self.assertEqual(len(assembled['universe']), 15)
        self.assertEqual(assembled['source']['unique'], 18)
        self.assertEqual(assembled['source']['truncated'], 3)
        truncated = [gap for gap in assembled['gaps'] if gap.startswith('截断')]
        self.assertEqual(len(truncated), 1)
        self.assertIn('3', truncated[0])
        self.assertIn('15', truncated[0])
        self.assertIn('holdings', truncated[0])
        # truncation drops from the tail, so late purposes lose their entries first
        self.assertEqual(assembled['universe'][-1]['thscode'], '002578.SZ')
        self.assertNotIn('000530.SZ', [row['thscode'] for row in assembled['universe']])

    def test_same_input_yields_the_same_universe(self):
        first = universe.from_watchlist(RECORDED_DAY, base=WATCHLIST_CAP)
        second = universe.from_watchlist(RECORDED_DAY, base=WATCHLIST_CAP)
        self.assertEqual(first, second)


class StrictAdmissionTest(unittest.TestCase):
    def test_newer_late_version_is_rejected_and_older_version_selected(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            old = write_watchlist(root, '2026-11-09', {'target_trade_date': RECORDED_DAY,
                'created_at': '2026-11-11T09:24:00+08:00',
                'holdings': {'deidentified_security_ids': ['600519']}})
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'created_at': '2026-11-11T09:25:00+08:00',
                'holdings': {'deidentified_security_ids': ['000001']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['source']['path'], str(old))
            self.assertEqual(result['universe'][0]['ticker'], '600519')
            self.assertTrue(any('09:25' in gap for gap in result['gaps']))

    def test_latest_time_wins_over_directory_order_and_roles_are_unique(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            latest = write_watchlist(root, '2026-11-09', {
                'target_trade_date': RECORDED_DAY, 'created_at': '2026-11-11T09:24:00+08:00',
                'holdings': {'deidentified_security_ids': ['600519', '600519']},
                **{purpose: {'items': [{'code': '600519.SH'}]} for purpose in
                   ('core_candidates', 'bellwether', 'risk')}})
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'created_at': '2026-11-10T21:00:00+08:00'})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['source']['path'], str(latest))
            self.assertEqual(result['source']['version_time'], '2026-11-11T09:24:00+08:00')
            self.assertEqual(len(result['universe']), 1)
            self.assertEqual(result['universe'][0]['source_roles'],
                             ['holdings', 'core_candidates', 'bellwether', 'risk'])

    def test_missing_timestamp_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'created_at': None, 'published_at': None,
                'holdings': {'deidentified_security_ids': ['600519']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [])
            self.assertFalse(result['source']['matched'])
            self.assertTrue(any('时点' in gap for gap in result['gaps']))

    def test_empty_sample_reports_coverage(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'holdings': {'deidentified_security_ids': []},
                **{purpose: {'items': []} for purpose in ('core_candidates', 'bellwether', 'risk')}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [])
            self.assertTrue(result['source']['matched'])
            self.assertTrue(any('样本' in gap and '宽度' in gap for gap in result['gaps']))

    def test_modified_after_cutoff_rejected(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'updated_at': '2026-11-11T10:00:00+08:00',
                'holdings': {'deidentified_security_ids': ['600519']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [])
            self.assertTrue(any('09:25' in gap for gap in result['gaps']))

    def test_null_optional_timestamp_counts_as_undeclared_not_corrupt(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'published_at': '2026-11-10T20:54:00+08:00', 'updated_at': None, 'frozen_at': None,
                'holdings': {'deidentified_security_ids': ['600519']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertTrue(result['source']['matched'], result['gaps'])
            self.assertEqual(result['source']['version_time'], '2026-11-10T20:54:00+08:00')
            self.assertFalse(any('时点无法确认' in gap for gap in result['gaps']))

    def test_generation_time_alone_is_not_publication_proof(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'published_at': None,
                'holdings': {'deidentified_security_ids': ['600519']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [])
            self.assertFalse(result['source']['matched'])
            self.assertTrue(any('发布时点无法确认' in gap for gap in result['gaps']), result['gaps'])

    def test_updated_at_alone_does_not_admit_a_version(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'created_at': None, 'published_at': None,
                'updated_at': '2026-11-11T09:24:00+08:00',
                'holdings': {'deidentified_security_ids': ['600519']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [])
            self.assertFalse(result['source']['matched'])
            self.assertTrue(any('时点无法确认' in gap for gap in result['gaps']))

    def test_unreadable_timestamp_is_reported_in_plain_words(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'published_at': 42, 'holdings': {'deidentified_security_ids': ['600519']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [])
            gap = next(gap for gap in result['gaps'] if '时点无法确认' in gap)
            self.assertIn('published_at 不是 ISO8601 字符串', gap)
            self.assertNotIn('fromisoformat', gap, '不得把 Python 异常文案当缺口')

    def test_identical_latest_version_time_refuses_and_names_both_files(self):
        with tempfile.TemporaryDirectory() as root, investrag_root(root):
            first = write_watchlist(root, '2026-11-09', {'target_trade_date': RECORDED_DAY,
                'published_at': '2026-11-10T20:54:00+08:00',
                'holdings': {'deidentified_security_ids': ['600519']}})
            second = write_watchlist(root, '2026-11-10', {'target_trade_date': RECORDED_DAY,
                'published_at': '2026-11-10T20:54:00+08:00',
                'holdings': {'deidentified_security_ids': ['000001']}})
            result = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual(result['universe'], [], '同一最新时点不得任选一个')
            gap = next(gap for gap in result['gaps'] if '时点相同' in gap)
            self.assertIn(str(first), gap)
            self.assertIn(str(second), gap)


class NormalizationTest(unittest.TestCase):
    def test_six_digit_codes_map_to_exchanges(self):
        cases = {'000001': '000001.SZ', '300007': '300007.SZ', '301583': '301583.SZ',
                 '600519': '600519.SH', '688655': '688655.SH', '002931': '002931.SZ',
                 '830799': '830799.BJ', '430047': '430047.BJ', '920157': '920157.BJ'}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(universe.normalize(raw), (expected, raw[:6]))

    def test_existing_thscode_is_kept_verbatim(self):
        self.assertEqual(universe.normalize('601595.SH'), ('601595.SH', '601595'))
        self.assertEqual(universe.normalize(' 920157.BJ '), ('920157.BJ', '920157'))

    def test_unrecognisable_code_becomes_a_gap_not_a_code(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-10',
                            {'target_trade_date': RECORDED_DAY,
                             'holdings': {'deidentified_security_ids': ['600519.SH', 'ABC123',
                                                                        '12345', 42]}})
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
            self.assertEqual([row['thscode'] for row in assembled['universe']], ['600519.SH'])
            unexplainable = [gap for gap in assembled['gaps'] if '代码无法归一' in gap]
            self.assertEqual(len(unexplainable), 3)


    def test_direction_level_entry_is_skipped_as_coverage_not_a_bad_code(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-10',
                            {'target_trade_date': RECORDED_DAY,
                             'risk': {'items': [{'code': 'sector-白酒', 'name': '白酒（方向级风险）',
                                                 'role': '资金流出+宽度坍缩'},
                                                {'code': '600519.SH', 'name': '贵州茅台'}]}})
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
        self.assertEqual([row['thscode'] for row in assembled['universe']], ['600519.SH'])
        self.assertFalse([gap for gap in assembled['gaps'] if '代码无法归一' in gap])
        note = next(gap for gap in assembled['gaps'] if '方向级条目' in gap)
        self.assertIn('白酒', note)


class DegradationTest(unittest.TestCase):
    def test_missing_watchlist_returns_no_universe_and_an_explicit_gap(self):
        with tempfile.TemporaryDirectory() as root:
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
            self.assertEqual(assembled['universe'], [])
            self.assertEqual(assembled['source']['matched'], False)
            self.assertTrue(any(gap.startswith('watchlist 缺失') for gap in assembled['gaps']))

    def test_stale_watchlist_reports_its_own_target_date(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-10',
                            {'target_trade_date': '2026-11-10',
                             'core_candidates': {'items': [{'code': '600519.SH'}]}})
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
            self.assertEqual(assembled['universe'], [], '过期名单不得装配标的')
            self.assertEqual(assembled['source']['matched'], False)
            gap = next(gap for gap in assembled['gaps'] if gap.startswith('watchlist 未匹配'))
            self.assertIn('2026-11-10', gap)
            self.assertIn(RECORDED_DAY, gap)

    def test_schema_conflict_degrades_only_the_broken_purpose(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-10', {
                'target_trade_date': RECORDED_DAY,
                'holdings': {'deidentified_security_ids': ['000001']},
                'core_candidates': {'items': [{'code': '600519.SH'}, {'name': '缺 code'}]},
                'bellwether': {'items': 'not-a-list'},
                'risk': 'not-an-object',
            })
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
            self.assertEqual([row['thscode'] for row in assembled['universe']],
                             ['000001.SZ', '600519.SH'])
            conflicts = [gap for gap in assembled['gaps'] if 'schema 冲突' in gap]
            self.assertEqual(len(conflicts), 3)

    def test_missing_holdings_block_degrades_and_never_reads_private_fields(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-10', {
                'target_trade_date': RECORDED_DAY,
                'holdings': {'account_id': 'SECRET-ACCOUNT', 'quantity': 900,
                             'cost': 12.5, 'broker': 'SECRET-BROKER'},
                'core_candidates': {'items': [{'code': '600519.SH', 'name': '贵州茅台'}]},
            })
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
            self.assertEqual([row['thscode'] for row in assembled['universe']], ['600519.SH'])
            self.assertTrue(any('持仓腿缺失' in gap for gap in assembled['gaps']))
            dumped = json.dumps(assembled, ensure_ascii=False)
            self.assertNotIn('SECRET', dumped)
            self.assertNotIn('account_id', dumped)

    def test_newest_matching_directory_wins(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-09',
                            {'target_trade_date': RECORDED_DAY,
                             'core_candidates': {'items': [{'code': '600519.SH'}]}})
            write_watchlist(root, '2026-11-10',
                            {'target_trade_date': RECORDED_DAY,
                             'core_candidates': {'items': [{'code': '002931.SZ'}]}})
            write_watchlist(root, '2026-11-11',
                            {'target_trade_date': '2026-11-12',
                             'core_candidates': {'items': [{'code': '601188.SH'}]}})
            assembled = universe.from_watchlist(RECORDED_DAY, base=root)
            self.assertEqual([row['thscode'] for row in assembled['universe']], ['002931.SZ'])
            self.assertTrue(str(assembled['source']['path']).endswith('2026-11-10/watchlist.json'))

    def test_root_defaults_to_investrag_root_env(self):
        with tempfile.TemporaryDirectory() as root:
            write_watchlist(root, '2026-11-10',
                            {'target_trade_date': RECORDED_DAY,
                             'core_candidates': {'items': [{'code': '600519.SH'}]}})
            with investrag_root(root):
                assembled = universe.from_watchlist(RECORDED_DAY)
            self.assertEqual([row['thscode'] for row in assembled['universe']], ['600519.SH'])


class EngineUniverseTest(unittest.TestCase):
    def test_today_without_codes_assembles_the_watchlist_universe(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result, elapsed = run_engine(
                '--today', '--fixture', str(FIXTURES / 'trading_day'),
                '--out-dir', str(out), root=WATCHLIST)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertLess(elapsed, 2.0)

            payload = json.loads((out / 'auction.json').read_text())
            self.assertEqual(payload['request']['codes'],
                             ['000001.SZ', '300007.SZ', '688655.SH', '920157.BJ',
                              '600519.SH', '002931.SZ', '600408.SH', '601188.SH'])
            self.assertEqual(payload['universe_source']['kind'], 'watchlist')
            self.assertEqual(payload['universe_source']['matched'], True)
            self.assertEqual(payload['universe_source']['counts'],
                             {'holdings': 4, 'core_candidates': 3, 'bellwether': 2, 'risk': 2})
            self.assertEqual(payload['universe_source']['unique'], 8)
            self.assertEqual(payload['universe_source']['truncated'], 0)

            roles = {row['thscode']: row['source_roles'] for row in payload['universe']}
            self.assertEqual(roles['000001.SZ'], ['holdings', 'core_candidates'])
            names = {row['thscode']: row['name'] for row in payload['universe']}
            # holdings items carry no name -> the snapshot name fills the row
            self.assertEqual(names['000001.SZ'], '平安银行')
            self.assertEqual(names['600519.SH'], '贵州茅台')
            # quotes keep the upstream order; the universe stays the ordering authority
            self.assertEqual(sorted(row['thscode'] for row in payload['quotes']),
                             ['000001.SZ', '600519.SH'])
            # a code without auction data stays in the universe and is reported as a gap
            self.assertIn('300007.SZ 未返回竞价数据', payload['gaps'])
            self.assertIn('600519', (out / 'auction.md').read_text())

    def test_universe_artifacts_carry_no_private_holding_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result, _ = run_engine(
                '--today', '--fixture', str(FIXTURES / 'trading_day'),
                '--out-dir', str(out), root=WATCHLIST)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads((out / 'auction.json').read_text())
            for key in keys_of(payload):
                for private in PRIVATE_KEYS:
                    self.assertNotIn(private, key.lower())
            for row in payload['universe']:
                # 2.3 起新增冻结条件与结构化阈值；私有字段仍不得出现。
                self.assertEqual(sorted(row),
                                 ['condition_text', 'declared_role', 'direction',
                                  'invalidation_text', 'name', 'source_roles', 'threshold',
                                  'thscode', 'ticker'])

    def test_no_usable_universe_exits_three_with_the_gap_reason(self):
        with tempfile.TemporaryDirectory() as directory:
            empty_root = Path(directory) / 'empty'
            empty_root.mkdir()
            out = Path(directory) / 'out'
            result, _ = run_engine(
                '--today', '--fixture', str(FIXTURES / 'trading_day'),
                '--out-dir', str(out), root=empty_root)
            self.assertEqual(result.returncode, 3, result.stderr + result.stdout)
            failure = json.loads(result.stdout)
            self.assertEqual(failure['ok'], False)
            self.assertEqual(failure['code'], 'universe-unavailable')
            self.assertIn('watchlist 缺失', failure['message'])
            self.assertIn('watchlist 缺失', '；'.join(failure['gaps']))
            self.assertFalse((out / 'auction.json').exists(), 'no report may be invented')
            diagnostic = json.loads((out / 'diagnostic.json').read_text())
            self.assertEqual(diagnostic['code'], 'universe-unavailable')
            self.assertEqual(diagnostic['delivery'], 'disabled', 'diagnostics are never sent')
            self.assertTrue(any('watchlist 缺失' in gap for gap in diagnostic['gaps']))


if __name__ == '__main__':
    unittest.main()
