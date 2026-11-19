"""#140 acceptance: five separate clocks, strict 09:30 deadline, diagnostics never sent.

The recorded fixtures are assembled at 11:56 (post-open). These tests restamp the
recording so a first-report clock and a late clock can be compared directly.
"""
import datetime as dt
import importlib
import json
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
TRADING_DAY = FIXTURES / 'trading_day'
CODES = ['600519.SH', '000001.SZ']
SHANGHAI = dt.timezone(dt.timedelta(hours=8))
DAY = dt.date(2026, 11, 11)

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')
render = importlib.import_module('render')
deliver = importlib.import_module('deliver')


def restamped(directory, clock):
    """A recording whose response assembly time is `clock`."""
    target = Path(directory) / 'fixture'
    target.mkdir(parents=True, exist_ok=True)
    for name in ('auction-snapshot.json', 'calendar.json', 'auction-benchmark.json'):
        (target / name).write_text((TRADING_DAY / name).read_text(encoding='utf-8'),
                                   encoding='utf-8')
    path = target / 'auction-snapshot.json'
    envelope = json.loads(path.read_text(encoding='utf-8'))
    envelope['data']['timestamp'] = int(clock.timestamp() * 1000)
    path.write_text(json.dumps(envelope, ensure_ascii=False), encoding='utf-8')
    return target


class SilentLark:
    """Any CLI call would be a bug here: the ticket forbids sending a diagnostic."""

    def __init__(self):
        self.calls = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        raise AssertionError(f'unexpected lark-cli call: {argv}')


class ClockTest(unittest.TestCase):
    def run_engine(self, directory, assembled, started, ready, deliver_flag=False, runner=None):
        fixture = restamped(directory, assembled)
        out = Path(directory) / 'out'
        args = engine.argparse.Namespace(
            today=True, codes=[','.join(CODES)], codes_file=None, out_dir=str(out),
            fixture=str(fixture), json=False, deliver=deliver_flag)
        status = engine.run(args, datasource.FixtureSource(fixture), runner=runner,
                            receipt_dir=str(Path(directory) / 'receipts'),
                            started_at=started, ready_at=ready)
        return status, out

    def test_late_assembly_is_a_diagnostic_and_never_sent(self):
        """11-19 replay: the response was assembled at 09:30:53, past the deadline."""
        with tempfile.TemporaryDirectory() as directory:
            lark = SilentLark()
            status, out = self.run_engine(
                directory,
                assembled=dt.datetime(2026, 11, 11, 9, 30, 53, tzinfo=SHANGHAI),
                started=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                ready=dt.datetime(2026, 11, 11, 9, 26, 4, tzinfo=SHANGHAI),
                deliver_flag=True, runner=lark)
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(status, 0)
        self.assertTrue(payload['degraded'])
        self.assertEqual(payload['degraded_cause'], 'assembly')
        self.assertEqual(payload['report_kind'], 'diagnostic')
        self.assertEqual(payload['delivery']['status'], 'skipped')
        self.assertEqual(payload['delivery']['reason'], 'past-deadline')
        self.assertEqual(lark.calls, [], 'a diagnostic must not reach lark-cli')

    def test_observation_time_is_never_backfilled_from_assembly(self):
        with tempfile.TemporaryDirectory() as directory:
            status, out = self.run_engine(
                directory,
                assembled=dt.datetime(2026, 11, 11, 9, 26, 0, tzinfo=SHANGHAI),
                started=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                ready=dt.datetime(2026, 11, 11, 9, 26, 4, tzinfo=SHANGHAI))
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
            markdown = (out / 'auction.md').read_text(encoding='utf-8')
        self.assertEqual(status, 0)
        self.assertIsNone(payload['observed_at'])
        self.assertEqual(payload['report_kind'], 'first_report')
        self.assertIn('观测时间（observed_at）：未知', markdown)

    def test_exactly_0930_is_already_past_the_deadline(self):
        for hour, minute, second, expected in (
                (9, 29, 59, 'first_report'), (9, 30, 0, 'diagnostic'),
                (9, 30, 1, 'diagnostic')):
            clock = dt.datetime(2026, 11, 11, hour, minute, second, tzinfo=SHANGHAI)
            with self.subTest(clock=clock.isoformat()):
                with tempfile.TemporaryDirectory() as directory:
                    status, out = self.run_engine(
                        directory, assembled=clock, started=clock, ready=clock)
                    payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
                self.assertEqual(status, 0)
                self.assertEqual(payload['report_kind'], expected)

    def test_late_readiness_blocks_sending_a_timely_snapshot(self):
        """Started and assembled in time, but only readable after 09:30: no send."""
        with tempfile.TemporaryDirectory() as directory:
            lark = SilentLark()
            status, out = self.run_engine(
                directory,
                assembled=dt.datetime(2026, 11, 11, 9, 26, 0, tzinfo=SHANGHAI),
                started=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                ready=dt.datetime(2026, 11, 11, 9, 30, 2, tzinfo=SHANGHAI),
                deliver_flag=True, runner=lark)
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(status, 0)
        self.assertEqual(payload['degraded_cause'], 'ready')
        self.assertEqual(payload['delivery']['status'], 'skipped')
        self.assertEqual(lark.calls, [])

    def test_validator_rederives_the_deadline_from_all_four_clocks(self):
        with tempfile.TemporaryDirectory() as directory:
            self.run_engine(
                directory,
                assembled=dt.datetime(2026, 11, 11, 9, 26, 0, tzinfo=SHANGHAI),
                started=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                ready=dt.datetime(2026, 11, 11, 9, 26, 4, tzinfo=SHANGHAI))
            payload = json.loads((Path(directory) / 'out' / 'auction.json')
                                 .read_text(encoding='utf-8'))
        self.assertEqual(render.validate_auction(payload), [])
        payload['artifact_ready_at'] = '2026-11-11T09:31:00+08:00'
        self.assertIn('degraded_cause', ' '.join(render.validate_auction(payload)))


class StageTimingTest(unittest.TestCase):
    def test_fetch_ms_measures_the_fetch_not_the_time_before_it(self):
        """A slow terminal read must land in fetch_ms, not be folded into render_ms."""
        class SlowSnapshotSource(datasource.FixtureSource):
            def auction_final(self, codes):
                time.sleep(0.06)
                return super().auction_final(codes)

        with tempfile.TemporaryDirectory() as directory:
            fixture = restamped(directory, dt.datetime(2026, 11, 11, 9, 26, 0,
                                                       tzinfo=SHANGHAI))
            out = Path(directory) / 'out'
            args = engine.argparse.Namespace(
                today=True, codes=[','.join(CODES)], codes_file=None, out_dir=str(out),
                fixture=str(fixture), json=False, deliver=False)
            engine.run(args, SlowSnapshotSource(fixture),
                       started_at=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                       ready_at=dt.datetime(2026, 11, 11, 9, 26, 4, tzinfo=SHANGHAI))
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        timing = payload['timing']
        self.assertGreaterEqual(timing['stages']['fetch_ms'], 60)
        self.assertLess(timing['stages']['render_ms'], 60)
        self.assertLessEqual(timing['stages']['fetch_ms'] + timing['stages']['render_ms'],
                             timing['elapsed_ms'])

    def test_artifact_records_each_stage(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = restamped(directory, dt.datetime(2026, 11, 11, 9, 26, 0,
                                                       tzinfo=SHANGHAI))
            out = Path(directory) / 'out'
            args = engine.argparse.Namespace(
                today=True, codes=[','.join(CODES)], codes_file=None, out_dir=str(out),
                fixture=str(fixture), json=False, deliver=False)
            engine.run(args, datasource.FixtureSource(fixture),
                       started_at=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                       ready_at=dt.datetime(2026, 11, 11, 9, 26, 4, tzinfo=SHANGHAI))
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        stages = payload['timing']['stages']
        self.assertIsInstance(stages['fetch_ms'], int)
        self.assertIsInstance(stages['render_ms'], int)
        self.assertIsNone(stages['delivery_ms'], '未投递时该段为 null，不补 0')
        self.assertEqual(render.validate_auction(payload), [])

    def test_over_budget_names_the_stage_split(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = restamped(directory, dt.datetime(2026, 11, 11, 9, 26, 0,
                                                       tzinfo=SHANGHAI))
            out = Path(directory) / 'out'
            args = engine.argparse.Namespace(
                today=True, codes=[','.join(CODES)], codes_file=None, out_dir=str(out),
                fixture=str(fixture), json=False, deliver=False)
            with unittest.mock.patch.object(engine, 'BUDGET_MS', 0):
                engine.run(args, datasource.FixtureSource(fixture),
                           started_at=dt.datetime(2026, 11, 11, 9, 26, 3, tzinfo=SHANGHAI),
                           ready_at=dt.datetime(2026, 11, 11, 9, 26, 4, tzinfo=SHANGHAI))
            payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(payload['timing']['budget_status'], 'over')
        self.assertTrue(any('时延超预算' in gap for gap in payload['gaps']))


class DeliveryGateTest(unittest.TestCase):
    def test_deliver_refuses_a_diagnostic_before_touching_the_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = restamped(directory, dt.datetime(2026, 11, 11, 9, 30, 53,
                                                       tzinfo=SHANGHAI))
            source = datasource.FixtureSource(fixture)
            snapshot = source.auction_final(CODES)
            result = engine.build_result(
                source.today(), snapshot, CODES,
                {'command': 'market.auction-snapshot', 'stage': 'final',
                 'codes': CODES, 'source': 'fixture'})
            result['delivery'] = deliver.disabled_record()
            result['timing'] = {'elapsed_ms': 1, 'budget_ms': 1500, 'budget_status': 'ok'}
            render.stamp_ready(result, dt.datetime(2026, 11, 11, 9, 31,
                                                   tzinfo=SHANGHAI))
            lark = SilentLark()
            record = deliver.deliver(result, receipt_dir=str(Path(directory) / 'r'),
                                     runner=lark)
        self.assertEqual(record['status'], 'skipped')
        self.assertEqual(record['reason'], 'past-deadline')
        self.assertEqual(lark.calls, [])
        self.assertIsNone(result['send_requested_at'])


if __name__ == '__main__':
    unittest.main()
