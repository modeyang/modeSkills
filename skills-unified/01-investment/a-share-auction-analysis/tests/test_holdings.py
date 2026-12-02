"""T3 offline tests: masked holdings leg + proof that no private field escapes."""
import contextlib
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
ENGINE = SKILL / 'scripts/auction_engine.py'
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
HOLDINGS = FIXTURES / 'holdings'
TRADING_DAY = FIXTURES / 'trading_day'
RECORDED_DAY = '2026-11-11'
DAILY = Path('01_sources/research/daily')
NOTE_KEYS = ['source', 'coverage', 'codes', 'freshness', 'distribution',
             'missing_quotes', 'items', 'gaps']

sys.path.insert(0, str(SKILL / 'scripts'))
datasource: Any = importlib.import_module('datasource')
engine: Any = importlib.import_module('auction_engine')
holdings: Any = importlib.import_module('holdings')
render: Any = importlib.import_module('render')
universe: Any = importlib.import_module('universe')

# Any of these appearing in an artifact means a private field reached the output.
FORBIDDEN_KEY_TOKENS = ('account', 'quantity', 'qty', 'cost', 'market_value', 'pnl',
                        'profit', 'liability', 'broker', 'position_id', 'raw',
                        'cash', 'asset', 'hold_rate', 'hold_profit', 'value')
# Values that exist only in the dirty payloads (plus any SECRET-* marker).
SECRET_MARKERS = ('SECRET', '98765432', '87654321', '76543210', '111111.11',
                  '121212.12', '131313.13', '2222.22', '3333.33', '4444.44',
                  '333333333.33', '444444444.44', '555555555.55', '555555.55',
                  '444444.44', '-555555.55', '88888888.88', '777777777.77',
                  '666666666.66', '999999.99', '666666.66')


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
    return subprocess.run([sys.executable, str(ENGINE), *args], text=True,
                          capture_output=True, env=env)


def fake_run(stdout, returncode=0, stderr=''):
    def runner(command):
        return subprocess.CompletedProcess(command, returncode, stdout, stderr)
    return runner


def dirty_journal():
    return (HOLDINGS / 'portfolio-sync-snapshots.json').read_text(encoding='utf-8')


def assert_no_private_data(case, payload, *texts):
    """Recursive key scan plus a marker scan of everything that can be delivered."""
    for key in keys_of(payload):
        lowered = key.lower()
        for token in FORBIDDEN_KEY_TOKENS:
            case.assertNotIn(token, lowered, f'forbidden key {key!r} in artifact')
    for text in texts:
        for marker in SECRET_MARKERS:
            case.assertNotIn(marker, text, f'private value {marker!r} in artifact')


def watchlist_only_root(directory):
    """A root with the dirty watchlist and no latest_holdings.json."""
    target = Path(directory) / DAILY / '2026-11-10' / 'watchlist.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HOLDINGS / DAILY / '2026-11-10' / 'watchlist.json', target)
    return Path(directory)


def core_only_root(directory):
    """A root whose watchlist carries no holdings block at all."""
    root = watchlist_only_root(directory)
    path = root / DAILY / '2026-11-10' / 'watchlist.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    data.pop('holdings')
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return root


class PortfolioSyncReaderTest(unittest.TestCase):
    def test_dirty_documented_json_is_masked_to_codes_at_the_boundary(self):
        original = holdings._run
        holdings._run = fake_run(dirty_journal())
        try:
            entries, evidence = holdings.from_portfolio_sync(RECORDED_DAY)
        finally:
            holdings._run = original
        self.assertEqual([row['thscode'] for row in entries],
                         ['600519.SH', '000001.SZ', '300007.SZ'])
        self.assertEqual([row['ticker'] for row in entries],
                         ['600519', '000001', '300007'])
        self.assertEqual(sorted(evidence), ['completeness', 'date', 'date_confirmed',
                                            'fetched_at', 'provenance', 'snapshots',
                                            'source_time', 'status',
                                            'verification_status'])
        self.assertEqual(evidence['status'], 'observed')
        self.assertEqual(evidence['date'], RECORDED_DAY)
        dumped = json.dumps([entries, evidence], ensure_ascii=False)
        for marker in SECRET_MARKERS:
            self.assertNotIn(marker, dumped)

    def test_failed_collector_never_echoes_its_output(self):
        original = holdings._run
        holdings._run = fake_run('SECRET-STDOUT', returncode=1,
                                 stderr='SECRET-STDERR')
        try:
            with self.assertRaises(holdings.HoldingsError) as caught:
                holdings.from_portfolio_sync(RECORDED_DAY)
        finally:
            holdings._run = original
        self.assertNotIn('SECRET', str(caught.exception))
        self.assertIn('1', str(caught.exception))

    def test_reader_only_touches_code_and_name(self):
        class Spy(dict):
            accessed = set()

            def get(self, key, default=None):
                self.accessed.add(key)
                return super().get(key, default)

        item = Spy(code='600519', name='贵州茅台', quantity=98765432,
                   cost=111111.11, account_id='SECRET-ACCOUNT')
        entries = holdings.mask_positions([item])
        self.assertEqual(item.accessed, {'code', 'name'})
        self.assertEqual(entries, [{'thscode': '600519.SH', 'ticker': '600519',
                                    'name': '贵州茅台'}])

    def test_multiple_snapshots_are_deduped(self):
        payload = json.loads(dirty_journal())
        payload['snapshots'].append(payload['snapshots'][0])
        original = holdings._run
        holdings._run = fake_run(json.dumps(payload))
        try:
            entries, evidence = holdings.from_portfolio_sync(RECORDED_DAY)
        finally:
            holdings._run = original
        self.assertEqual(len(entries), 3)
        self.assertEqual(evidence['snapshots'], 2)

    def test_different_date_snapshot_is_not_reused(self):
        payload = json.loads(dirty_journal())
        payload['snapshots'][0]['date'] = '2026-11-10'
        original = holdings._run
        holdings._run = fake_run(json.dumps(payload))
        try:
            with self.assertRaises(holdings.HoldingsError):
                holdings.from_portfolio_sync(RECORDED_DAY)
        finally:
            holdings._run = original


class LatestHoldingsReaderTest(unittest.TestCase):
    def test_dirty_snapshot_file_is_masked_and_freshness_recorded(self):
        with investrag_root(HOLDINGS):
            entries, evidence = holdings.from_latest_holdings(RECORDED_DAY)
        self.assertEqual([row['thscode'] for row in entries],
                         ['600519.SH', '000001.SZ', '300007.SZ'])
        self.assertEqual(evidence['date'], RECORDED_DAY)
        self.assertTrue(evidence['matches_target'])
        self.assertEqual(evidence['source'], 'tzzb-ledger')
        self.assertTrue(evidence['snapshot_date_confirmed'])
        dumped = json.dumps([entries, evidence], ensure_ascii=False)
        for marker in SECRET_MARKERS:
            self.assertNotIn(marker, dumped)

    def test_stale_date_is_recorded_not_hidden(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / DAILY
            root.mkdir(parents=True)
            data = json.loads((HOLDINGS / DAILY / 'latest_holdings.json').read_text())
            data['date'] = '2026-11-10'
            (root / 'latest_holdings.json').write_text(json.dumps(data))
            with investrag_root(directory):
                entries, evidence = holdings.from_latest_holdings(RECORDED_DAY)
        self.assertEqual(len(entries), 3)
        self.assertFalse(evidence['matches_target'])
        self.assertEqual(evidence['date'], '2026-11-10')


class PortfolioLatestReaderTest(unittest.TestCase):
    """盘前用的是上一交易日收盘快照，不能要求快照日等于目标日。"""

    PAYLOAD = {'status': 'observed', 'date': '2026-11-10',
               'source_time': '2026-11-10T07:46:24+00:00',
               'source': 'portfolio_sync_sqlite',
               'positions': [{'code': '600519', 'name': '贵州茅台',
                              'quantity': 100, 'cost': 1234.5}]}

    def read_with(self, payload, target=RECORDED_DAY):
        original = holdings._run
        holdings._run = fake_run(json.dumps(payload))
        try:
            return holdings.from_portfolio_latest(target)
        finally:
            holdings._run = original

    def test_previous_close_snapshot_is_used_and_dated(self):
        entries, evidence = self.read_with(self.PAYLOAD)
        self.assertEqual([row['thscode'] for row in entries], ['600519.SH'])
        self.assertEqual(evidence['date'], '2026-11-10')
        self.assertFalse(evidence['matches_target'])
        self.assertNotIn('quantity', json.dumps([entries, evidence]))

    def test_snapshot_after_target_day_is_refused(self):
        payload = dict(self.PAYLOAD, date='2026-11-12')
        with self.assertRaises(holdings.HoldingsError):
            self.read_with(payload)

    def test_missing_date_is_refused(self):
        payload = {key: value for key, value in self.PAYLOAD.items() if key != 'date'}
        with self.assertRaises(holdings.HoldingsError):
            self.read_with(payload)


class WatchlistReaderTest(unittest.TestCase):
    def test_assembled_holdings_ids_mask_the_dirty_watchlist_fields(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=HOLDINGS)
        entries, evidence = holdings.from_watchlist(RECORDED_DAY, assembled)
        self.assertEqual([row['thscode'] for row in entries],
                         ['600519.SH', '000001.SZ', '300007.SZ'])
        self.assertEqual(evidence['target_trade_date'], RECORDED_DAY)
        self.assertTrue(evidence['path'].endswith('watchlist.json'))
        dumped = json.dumps([entries, evidence], ensure_ascii=False)
        for marker in SECRET_MARKERS:
            self.assertNotIn(marker, dumped)


class ReaderOrderTest(unittest.TestCase):
    def test_portfolio_sync_answers_first(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=HOLDINGS)
        original = holdings._run
        holdings._run = fake_run(dirty_journal())
        try:
            with investrag_root(HOLDINGS):
                entries, evidence, kind, gaps = holdings.read(RECORDED_DAY, assembled)
        finally:
            holdings._run = original
        self.assertEqual(kind, 'portfolio-sync')
        self.assertEqual(len(entries), 3)
        self.assertEqual(gaps, [])

    def test_collector_failure_falls_back_to_latest_holdings(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=HOLDINGS)
        original = holdings._run
        holdings._run = fake_run('SECRET-STDOUT', returncode=1)
        try:
            with investrag_root(HOLDINGS):
                entries, evidence, kind, gaps = holdings.read(RECORDED_DAY, assembled)
        finally:
            holdings._run = original
        self.assertEqual(kind, 'latest_holdings')
        self.assertEqual(len(entries), 3)
        self.assertEqual(len(gaps), 2)
        self.assertIn('portfolio-sync', gaps[0])
        self.assertNotIn('SECRET', gaps[0])

    def test_offline_mode_never_shells_out(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=HOLDINGS)

        def forbidden(command):
            raise AssertionError('offline run must not shell out')

        original = holdings._run
        holdings._run = forbidden
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = watchlist_only_root(directory)
                with investrag_root(root):
                    entries, evidence, kind, gaps = holdings.read(
                        RECORDED_DAY, assembled, allow_subprocess=False)
        finally:
            holdings._run = original
        self.assertEqual(kind, 'watchlist')
        self.assertEqual(len(entries), 3)
        self.assertTrue(all('portfolio-sync' not in gap for gap in gaps))

    def test_every_reader_failing_is_a_gap_not_an_exception(self):
        with tempfile.TemporaryDirectory() as directory, investrag_root(directory):
            note = holdings.analyze(RECORDED_DAY, [], None, allow_subprocess=False)
        self.assertIsNone(note['source'])
        self.assertEqual(note['coverage'], 'unknown')
        self.assertEqual(note['codes'], 0)
        self.assertTrue(note['gaps'])
        self.assertIn('持仓腿无可用来源', note['gaps'][-1])


class DistributionTest(unittest.TestCase):
    def test_distribution_covers_holdings_codes_and_lists_missing_quotes(self):
        assembled = universe.from_watchlist(RECORDED_DAY, base=HOLDINGS)
        quotes = json.loads((TRADING_DAY / 'auction-snapshot.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            root = watchlist_only_root(directory)
            with investrag_root(root):
                note = holdings.analyze(RECORDED_DAY, quotes['data']['item'],
                                        assembled, allow_subprocess=False)
        self.assertEqual(note['source'], 'watchlist')
        self.assertEqual(note['coverage'], 'unknown')
        self.assertEqual(note['codes'], 3)
        self.assertEqual(note['missing_quotes'], ['300007.SZ'])
        pct = note['distribution']['auction_pct']
        self.assertEqual(pct['n'], 2)
        self.assertEqual(pct['min'], -0.253)
        self.assertEqual(pct['max'], 0.417)
        self.assertAlmostEqual(pct['median'], 0.082)
        self.assertEqual(note['distribution']['auction_volume_ratio']['n'], 2)
        self.assertAlmostEqual(note['distribution']['auction_volume_ratio']['median'],
                               0.71605)


class EnginePrivacyTest(unittest.TestCase):
    def assert_artifacts_are_clean(self, out, status):
        self.assertEqual(status, 0)
        raw_json = (out / 'auction.json').read_text(encoding='utf-8')
        raw_md = (out / 'auction.md').read_text(encoding='utf-8')
        payload = json.loads(raw_json)
        # What T6 delivers is render.render_message(result); both texts are scanned.
        message = render.render_message(payload)
        self.assertIn('集合竞价速报', message)
        self.assertEqual(list(payload['holdings_note']), NOTE_KEYS)
        self.assertEqual(payload['holdings_note']['coverage'], 'unknown')
        assert_no_private_data(self, payload, raw_json, raw_md, message)
        return payload

    def test_dirty_portfolio_sync_payload_never_reaches_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            original = holdings._run
            holdings._run = fake_run(dirty_journal())
            try:
                with investrag_root(HOLDINGS):
                    args = engine.argparse.Namespace(
                        today=True, codes=None, codes_file=None, out_dir=str(out),
                        fixture=None, json=False, deliver=False)
                    frozen = universe.from_watchlist(RECORDED_DAY, base=HOLDINGS)
                    with patch.object(engine.premarket, 'load', return_value={'watchlist': frozen, 'gaps': []}):
                        status = engine.run(args, datasource.FixtureSource(TRADING_DAY))
            finally:
                holdings._run = original
            payload = self.assert_artifacts_are_clean(out, status)
        self.assertEqual(payload['holdings_note']['source'], 'watchlist')
        self.assertEqual(payload['holdings_note']['codes'], 3)
        self.assertEqual(payload['holdings_note']['missing_quotes'], ['300007.SZ'])

    def test_dirty_latest_holdings_payload_never_reaches_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(TRADING_DAY),
                                '--out-dir', str(out), root=HOLDINGS)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = self.assert_artifacts_are_clean(out, result.returncode)
        # --fixture is offline, so the documented portfolio-sync reader is skipped.
        self.assertEqual(payload['holdings_note']['source'], 'latest_holdings')

    def test_dirty_watchlist_payload_never_reaches_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = watchlist_only_root(directory)
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(TRADING_DAY),
                                '--out-dir', str(out), root=root)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = self.assert_artifacts_are_clean(out, result.returncode)
        self.assertEqual(payload['holdings_note']['source'], 'watchlist')

    def test_degraded_holdings_does_not_fail_the_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = core_only_root(directory)
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(TRADING_DAY),
                                '--out-dir', str(out), root=root)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        note = payload['holdings_note']
        self.assertIsNone(note['source'])
        self.assertEqual(note['coverage'], 'unknown')
        self.assertTrue(any('持仓腿' in gap for gap in note['gaps']))
        self.assertTrue(any('持仓腿' in gap for gap in payload['gaps']))

    def test_explicit_codes_never_touch_a_holdings_reader(self):
        def forbidden(command):
            raise AssertionError('explicit universe must not read holdings')

        original = holdings._run
        holdings._run = forbidden
        try:
            with tempfile.TemporaryDirectory() as directory:
                args = engine.argparse.Namespace(
                    today=True, codes=['600519.SH'], codes_file=None,
                    out_dir=str(Path(directory) / 'out'), fixture=None,
                    json=False, deliver=False)
                status = engine.run(args, datasource.FixtureSource(TRADING_DAY))
                payload = json.loads(
                    (Path(directory) / 'out' / 'auction.json').read_text())
        finally:
            holdings._run = original
        self.assertEqual(status, 0)
        self.assertEqual(payload['holdings_note'], {})


if __name__ == '__main__':
    unittest.main()
