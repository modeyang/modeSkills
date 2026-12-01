"""Offline tests for the T1 tracer bullet: gate, snapshot, artifacts."""
import contextlib
import importlib
import io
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
RECORDED_DAY = '2026-11-11'
CODES = ['600519.SH', '000001.SZ', '300750.SZ', '601318.SH']

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')


def run_engine(*args, cwd=None, env=None):
    started = time.monotonic()
    result = subprocess.run([sys.executable, str(ENGINE), *args],
                             text=True, capture_output=True, cwd=cwd,
                             env={**os.environ, **(env or {})})
    return result, time.monotonic() - started


def keys_of(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from keys_of(child)
    elif isinstance(value, list):
        for child in value:
            yield from keys_of(child)


class TracerBulletTest(unittest.TestCase):
    def test_offline_run_writes_both_artifacts_within_the_engine_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result, elapsed = run_engine(
                '--today', '--codes', ','.join(CODES),
                '--fixture', str(FIXTURES / 'trading_day'), '--out-dir', str(out))
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertLess(elapsed, 1.5, 'engine CLI budget is 1.5s')
            self.assertTrue(result.stdout.startswith('✅'), result.stdout)
            self.assertEqual(result.stderr, '')

            payload = json.loads((out / 'auction.json').read_text())
            text = (out / 'auction.md').read_text()
            self.assertTrue((out / 'auction.md').is_file())

            self.assertEqual(payload['schema_version'], 3)
            self.assertEqual(payload['target_date'], RECORDED_DAY)
            self.assertEqual(payload['stage'], 'final')
            self.assertEqual(payload['data_status'], 'final')
            self.assertTrue(payload['assembled_at'].startswith('2026-11-11T11:56:12'))
            self.assertTrue(payload['degraded'], 'run after 09:30 must be marked degraded')
            self.assertEqual(payload['request']['command'], 'market.auction-snapshot')
            self.assertEqual(payload['request']['stage'], 'final')
            self.assertEqual(payload['request']['codes'], CODES)

            self.assertEqual([row['thscode'] for row in payload['universe']], CODES)
            self.assertEqual(payload['universe'][0]['source_roles'], ['explicit'])
            self.assertEqual(len(payload['quotes']), len(CODES))
            self.assertEqual(payload['quotes'][0]['auction_price'], 1445)
            self.assertEqual(payload['quotes'][0]['name'], '贵州茅台')

            timing = payload['timing']
            self.assertEqual(timing['budget_ms'], engine.BUDGET_MS)
            self.assertEqual(timing['budget_status'], 'ok')
            self.assertIsInstance(timing['elapsed_ms'], int)
            self.assertLess(timing['elapsed_ms'], engine.BUDGET_MS)

            self.assertIn(RECORDED_DAY, text)
            self.assertIn('600519', text)
            self.assertIn('09:30', text)

    def test_result_never_carries_continuous_session_prices(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result, _ = run_engine(
                '--today', '--codes', ','.join(CODES),
                '--fixture', str(FIXTURES / 'trading_day'), '--out-dir', str(out))
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads((out / 'auction.json').read_text())
            self.assertNotIn('last_price', set(keys_of(payload)))
            self.assertNotIn('open_price', set(keys_of(payload)))

    def test_codes_file_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            codes_file = Path(directory) / 'codes.txt'
            codes_file.write_text('600519.SH\n000001.SZ\n')
            out = Path(directory) / 'out'
            result, _ = run_engine(
                '--today', '--codes-file', str(codes_file),
                '--fixture', str(FIXTURES / 'trading_day'), '--out-dir', str(out))
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads((out / 'auction.json').read_text())
            self.assertEqual([row['thscode'] for row in payload['universe']],
                             ['600519.SH', '000001.SZ'])

    def test_non_trading_day_exits_two_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / 'fixture'
            fixture.mkdir()
            recorded = FIXTURES / 'trading_day'
            (fixture / 'auction-snapshot.json').write_text(
                (recorded / 'auction-snapshot.json').read_text())
            calendar = json.loads((recorded / 'calendar.json').read_text())
            calendar['data']['item'] = [item for item in calendar['data']['item']
                                        if item['date'] != '20261111']
            (fixture / 'calendar.json').write_text(json.dumps(calendar))

            out = Path(directory) / 'out'
            result, _ = run_engine(
                '--today', '--codes', ','.join(CODES),
                '--fixture', str(fixture), '--out-dir', str(out))
            self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
            failure = json.loads(result.stdout)
            self.assertFalse(failure['ok'])
            self.assertEqual(failure['code'], 'not-a-trading-day')
            self.assertIn(RECORDED_DAY, failure['message'])
            self.assertFalse(out.exists(), 'refusal must not create the output dir')

    def test_existing_artifact_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            out.mkdir()
            kept = out / 'auction.json'
            kept.write_text('{"kept": true}')
            result, _ = run_engine(
                '--today', '--codes', ','.join(CODES),
                '--fixture', str(FIXTURES / 'trading_day'), '--out-dir', str(out))
            self.assertEqual(result.returncode, 5, result.stderr + result.stdout)
            self.assertEqual(kept.read_text(), '{"kept": true}')
            self.assertFalse((out / 'auction.md').exists())
            failure = json.loads(result.stdout)
            self.assertEqual(failure['code'], 'artifact-exists')

    def test_missing_codes_exits_three(self):
        with tempfile.TemporaryDirectory() as directory:
            empty_root = Path(directory) / 'empty'
            empty_root.mkdir()
            result, _ = run_engine(
                '--today', '--fixture', str(FIXTURES / 'trading_day'),
                '--out-dir', str(Path(directory) / 'out'),
                env={'INVESTRAG_ROOT': str(empty_root)})
            self.assertEqual(result.returncode, 3, result.stderr + result.stdout)
            self.assertEqual(json.loads(result.stdout)['code'], 'universe-unavailable')


    def test_empty_snapshot_reports_the_missing_codes_not_a_silent_exit(self):
        """Zero items is still an upstream failure, but the envelope names what was missing."""
        base = datasource.FixtureSource(FIXTURES / 'trading_day')

        class EmptySource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                snapshot = base.auction_final(codes)
                snapshot['items'] = []
                return snapshot

            def auction_benchmark(self, date=None):
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            args = engine.argparse.Namespace(
                today=True, codes=[','.join(CODES)], codes_file=None, out_dir=str(out),
                fixture=None, json=False, deliver=False)
            old_xdg = os.environ.get('XDG_CACHE_HOME')
            os.environ['XDG_CACHE_HOME'] = str(Path(directory) / 'cache')
            stdout = io.StringIO()
            try:
                with contextlib.redirect_stdout(stdout):
                    status = engine.run(args, EmptySource())
            finally:
                if old_xdg is not None:
                    os.environ['XDG_CACHE_HOME'] = old_xdg
                else:
                    os.environ.pop('XDG_CACHE_HOME', None)
            failure = json.loads(stdout.getvalue())
            self.assertEqual(status, engine.EXIT_UPSTREAM)
            self.assertEqual(failure['code'], 'upstream-unavailable')
            self.assertTrue(any('未返回竞价数据' in gap for gap in failure['gaps']), failure)
            self.assertFalse((out / 'auction.json').exists(), 'no report may be invented')
            diagnostic = json.loads((out / 'diagnostic.json').read_text(encoding='utf-8'))
            self.assertEqual(diagnostic['code'], 'upstream-unavailable')
            self.assertEqual(diagnostic['delivery'], 'disabled', 'diagnostics are never sent')
            self.assertTrue(any('未返回竞价数据' in gap for gap in diagnostic['gaps']), diagnostic)


class SourceBoundaryTest(unittest.TestCase):
    def test_upstream_timeout_is_a_source_error_not_a_hang(self):
        original = datasource.subprocess.run

        def fake_run(*args, **kwargs):
            self.assertIn('timeout', kwargs, 'a subprocess must always be bounded')
            raise subprocess.TimeoutExpired(args[0], kwargs['timeout'])

        datasource.subprocess.run = fake_run
        try:
            with self.assertRaises(datasource.SourceError) as caught:
                datasource.HithinkSource().auction_final(['600519'])
        finally:
            datasource.subprocess.run = original
        self.assertIn('未返回', str(caught.exception))

    def test_failure_envelope_stays_machine_readable_with_a_human_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            out.mkdir()
            (out / 'auction.json').write_text('{"kept": true}')
            result, _ = run_engine(
                '--today', '--codes', ','.join(CODES),
                '--fixture', str(FIXTURES / 'trading_day'), '--out-dir', str(out))
        self.assertEqual(result.returncode, 5)
        self.assertEqual(json.loads(result.stdout)['code'], 'artifact-exists')
        self.assertTrue(result.stderr.startswith('❌'), result.stderr)

    def test_cli_validation_error_on_stderr_is_an_input_error(self):
        envelope = {'ok': False, 'error': {'code': 'CLI_BAD_ARGUMENT', 'category': 'validation',
                                           'message': 'thscodes must be comma-separated'}}
        original = datasource.subprocess.run

        def fake_run(*args, **kwargs):
            # The CLI writes rejected arguments to stderr, not stdout.
            return subprocess.CompletedProcess(args, 1, '', json.dumps(envelope))

        datasource.subprocess.run = fake_run
        try:
            with self.assertRaises(datasource.InputError):
                datasource.HithinkSource().auction_final(['600519'])
        finally:
            datasource.subprocess.run = original

    def test_bad_thscode_exits_three(self):
        class BadInputSource:
            def today(self):
                return engine.dt.date(2026, 11, 11)

            def trading_calendar(self):
                return {'20261111'}

            def auction_final(self, codes):
                raise datasource.InputError('thscodes must be comma-separated A-share codes')

        args = engine.argparse.Namespace(today=True, codes=['600519'], codes_file=None,
                                         out_dir=tempfile.mkdtemp(), fixture=None,
                                         json=False, deliver=False)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            status = engine.run(args, BadInputSource())
        self.assertEqual(status, 3)
        self.assertEqual(json.loads(stdout.getvalue())['code'], 'universe-unavailable')

    def test_fixture_source_drops_continuous_session_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            envelope = json.loads((FIXTURES / 'trading_day/auction-snapshot.json').read_text())
            envelope['data']['item'][0]['last_price'] = 1411.03
            envelope['data']['item'][0]['open_price'] = 1445
            (root / 'auction-snapshot.json').write_text(json.dumps(envelope))
            (root / 'calendar.json').write_text(
                (FIXTURES / 'trading_day/calendar.json').read_text())

            snapshot = datasource.FixtureSource(root).auction_final(['600519.SH'])
            self.assertNotIn('last_price', set(keys_of(snapshot)))
            self.assertNotIn('open_price', set(keys_of(snapshot)))
            self.assertEqual(snapshot['items'][0]['auction_price'], 1445)

    def test_hithink_source_drops_continuous_session_fields(self):
        envelope = json.loads((FIXTURES / 'trading_day/auction-snapshot.json').read_text())
        envelope['data']['item'][0]['last_price'] = 1411.03
        envelope['data']['item'][0]['open_price'] = 1445
        original = datasource.subprocess.run

        def fake_run(*args, **kwargs):
            return subprocess.CompletedProcess(args, 0, json.dumps(envelope), '')

        datasource.subprocess.run = fake_run
        try:
            snapshot = datasource.HithinkSource().auction_final(['600519.SH'])
        finally:
            datasource.subprocess.run = original
        self.assertNotIn('last_price', set(keys_of(snapshot)))
        self.assertNotIn('open_price', set(keys_of(snapshot)))


if __name__ == '__main__':
    unittest.main()
