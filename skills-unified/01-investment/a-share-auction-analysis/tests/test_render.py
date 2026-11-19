"""T5 offline tests: output contract, provenance/degraded gates, Markdown and message text."""
import contextlib
import copy
import datetime as dt
import importlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
ENGINE = SKILL / 'scripts/auction_engine.py'
RENDER = SKILL / 'scripts/render.py'
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
TRADING_DAY = FIXTURES / 'trading_day'
METRICS_DAY = FIXTURES / 'metrics_day'
WATCHLIST_METRICS = FIXTURES / 'watchlist_metrics'
HOLDINGS = FIXTURES / 'holdings'
RECORDED_DAY = '2026-11-11'
CODES = ['600519.SH', '000001.SZ', '300750.SZ', '601318.SH']
# 2026-11-11 09:26:00 +08:00, the scheduled run time.
PRE_OPEN_MS = 1794360360000
PRE_OPEN = dt.datetime(2026, 11, 11, 9, 26, 0,
                       tzinfo=dt.timezone(dt.timedelta(hours=8)))

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')
holdings: Any = importlib.import_module('holdings')
render = importlib.import_module('render')


def run_engine(*args, root=None):
    env = dict(os.environ)
    if root is not None:
        env['INVESTRAG_ROOT'] = str(root)
    return subprocess.run([sys.executable, str(ENGINE), *args], text=True,
                          capture_output=True, env=env)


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


def replay_fixture(directory, timestamp_ms, name_by_index=None):
    """A recorded trading day restamped to `timestamp_ms`, optionally renamed."""
    target = Path(directory) / 'fixture'
    target.mkdir(parents=True, exist_ok=True)
    for name in ('auction-snapshot.json', 'calendar.json', 'auction-benchmark.json'):
        (target / name).write_text((TRADING_DAY / name).read_text(encoding='utf-8'))
    path = target / 'auction-snapshot.json'
    envelope = json.loads(path.read_text(encoding='utf-8'))
    envelope['data']['timestamp'] = timestamp_ms
    for index, name in (name_by_index or {}).items():
        envelope['data']['item'][index]['name'] = name
    path.write_text(json.dumps(envelope, ensure_ascii=False), encoding='utf-8')
    return target


def artifact(out):
    return (json.loads((out / 'auction.json').read_text(encoding='utf-8')),
            (out / 'auction.md').read_text(encoding='utf-8'))


def snapshot(**overrides):
    base = {'timestamp': PRE_OPEN_MS, 'data_status': 'final',
            'auction_phase': 'closed', 'items': []}
    base.update(overrides)
    return base


class ContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        out = Path(cls._tmp.name) / 'out'
        result = run_engine('--today', '--fixture', str(METRICS_DAY), '--out-dir', str(out),
                            root=WATCHLIST_METRICS)
        assert result.returncode == 0, result.stdout + result.stderr
        cls.payload, cls.markdown = artifact(out)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def violations(self, *mutations):
        payload = copy.deepcopy(self.payload)
        for mutate in mutations:
            mutate(payload)
        return ' '.join(render.validate_auction(payload))

    def test_emitted_artifact_satisfies_the_contract(self):
        self.assertEqual(render.validate_auction(self.payload), [])
        self.assertEqual(self.payload['schema_version'], render.SCHEMA_VERSION)
        self.assertEqual(render.CONTRACT_VERSION, '2.1')
        self.assertEqual(render.CONTRACT_VERSION.split('.')[0],
                         str(self.payload['schema_version']))

    def test_validator_rejects_structural_violations(self):
        cases = (
            (lambda row: row.pop('gaps'), 'gaps'),
            (lambda row: row.pop('benchmark'), 'benchmark'),
            (lambda row: row.__setitem__('schema_version', 1), 'schema_version'),
            (lambda row: row.__setitem__('degraded', 'true'), 'degraded'),
            (lambda row: row.__setitem__('assembled_at', '2026-11-11T09:26:00'), 'assembled_at'),
            (lambda row: row.__setitem__('assembled_at', '2026-11-10T09:26:00+08:00'), 'assembled_at'),
            # degraded and report_kind are derived from the recorded clocks, so a hand-written flag is a violation.
            (lambda row: row.__setitem__('degraded', not row['degraded']), 'degraded'),
            (lambda row: row.__setitem__('degraded', False), 'degraded'),
            (lambda row: row.__setitem__('degraded_cause', 'run'), 'degraded_cause'),
            (lambda row: row.__setitem__('report_kind', 'first_report'), 'report_kind'),
            (lambda row: row.__setitem__('run_started_at', '09:26'), 'run_started_at'),
            (lambda row: row.__setitem__('stage', 'preliminary'), 'stage'),
            (lambda row: row.__setitem__('data_status', 'preliminary'), 'data_status'),
            (lambda row: row['gaps'].append(7), 'gaps'),
            (lambda row: row['quotes'][0].pop('derived'), 'derived'),
            (lambda row: row['sentiment']['thresholds'].__setitem__('calibration', 'fitted'),
             'calibration'),
            (lambda row: row['recheck_anchors'].__setitem__(slice(None), [{'kind': 'only'}]),
             'recheck_anchors'),
            (lambda row: row['holdings_note'].__setitem__('coverage', 'complete'), 'coverage'),
            (lambda row: row['holdings_note'].__setitem__('quantity', 100), 'quantity'),
            (lambda row: row['universe'][0].pop('source_roles'), 'source_roles'),
        )
        for mutate, token in cases:
            with self.subTest(token=token):
                self.assertIn(token, self.violations(mutate))

    def test_validator_rejects_continuous_and_private_fields(self):
        for field, value in (('last_price', 1411.03), ('open_price', 1445),
                             ('prev_close', 1445)):
            with self.subTest(field=field):
                self.assertIn(field, self.violations(
                    lambda row, f=field, v=value: row['quotes'][0].__setitem__(f, v)))
        self.assertIn('cost', self.violations(
            lambda row: row['holdings_note']['freshness'].__setitem__('cost', 1.5)))

    def test_validator_cli_is_reusable_from_ci(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'auction.json'
            path.write_text(json.dumps(self.payload, ensure_ascii=False), encoding='utf-8')
            passed = subprocess.run([sys.executable, str(RENDER), '--validate', str(path)],
                                    text=True, capture_output=True)
            self.assertEqual(passed.returncode, 0, passed.stderr)
            self.assertEqual(json.loads(passed.stdout)['contract_version'],
                             render.CONTRACT_VERSION)

            broken = copy.deepcopy(self.payload)
            broken.pop('gaps')
            path.write_text(json.dumps(broken, ensure_ascii=False), encoding='utf-8')
            failed = subprocess.run([sys.executable, str(RENDER), '--validate', str(path)],
                                    text=True, capture_output=True)
        self.assertEqual(failed.returncode, 1)
        self.assertIn('gaps', failed.stderr)

    def test_validator_rejects_a_malformed_delivery_block(self):
        cases = (
            (lambda row: row['delivery'].pop('verified'), 'verified'),
            (lambda row: row['delivery'].__setitem__('status', 'delivered'), 'status'),
            (lambda row: row['delivery'].__setitem__('reason', 'send-failed'), 'reason'),
            (lambda row: row['delivery'].__setitem__('idempotency_key', 'nope'),
             'idempotency_key'),
            (lambda row: row['delivery'].__setitem__('contract_version', '1.0'),
             'contract_version'),
            (lambda row: row['delivery'].__setitem__('verified', True), 'verified'),
            (lambda row: row['delivery'].__setitem__('status', 'sent'), 'verified'),
            (lambda row: row['delivery'].__setitem__('extra', 1), 'delivery'),
        )
        for mutate, token in cases:
            with self.subTest(token=token):
                self.assertIn(token, self.violations(mutate))

    def test_documented_delivery_reasons_match_the_emitted_codes(self):
        contract = (SKILL / 'OUTPUT_CONTRACT.md').read_text(encoding='utf-8')
        for reason in render.DELIVERY_REASONS:
            with self.subTest(reason=reason):
                self.assertIn(reason, contract)
        self.assertIn(render.CONTRACT_VERSION, contract)

    def test_validator_rejects_a_malformed_timing_block(self):
        cases = (
            (lambda row: row['timing'].pop('budget_status'), 'budget_status'),
            (lambda row: row['timing'].__setitem__('budget_status', 'fast'), 'budget_status'),
            (lambda row: row['timing'].__setitem__('elapsed_ms', '12'), 'elapsed_ms'),
            # elapsed over budget must be reported as over, not as met.
            (lambda row: row['timing'].__setitem__('elapsed_ms', 5000), 'budget_status'),
        )
        for mutate, token in cases:
            with self.subTest(token=token):
                self.assertIn(token, self.violations(mutate))

    def test_validator_rejects_a_malformed_ladder_baseline(self):
        cases = (
            (lambda row: row['benchmark'].pop('ladder'), 'ladder'),
            (lambda row: row['benchmark']['ladder'].__setitem__('calibration', 'fitted'),
             'calibration'),
            (lambda row: row['benchmark']['ladder'].__setitem__('max_board_num', '7板'),
             'max_board_num'),
            (lambda row: row['benchmark']['ladder'].__setitem__('tier_counts', []),
             'tier_counts'),
            (lambda row: row['benchmark']['ladder']['continuation'].__setitem__(
                'rate', '0.35'), 'rate'),
            (lambda row: row['benchmark']['ladder'].__setitem__('entry_count', '20'),
             'entry_count'),
        )
        for mutate, token in cases:
            with self.subTest(token=token):
                self.assertIn(token, self.violations(mutate))

    def test_engine_refuses_rather_than_writing_a_violating_artifact(self):
        original = holdings.analyze
        holdings.analyze = lambda *args, **kwargs: {'source': 'watchlist',
                                                    'coverage': 'complete'}
        try:
            with tempfile.TemporaryDirectory() as directory:
                out = Path(directory) / 'out'
                args = engine.argparse.Namespace(
                    today=True, codes=None, codes_file=None, out_dir=str(out),
                    fixture=str(TRADING_DAY), json=False, deliver=False)
                stdout = io.StringIO()
                with investrag_root(WATCHLIST_METRICS), contextlib.redirect_stdout(stdout):
                    status = engine.run(args, datasource.FixtureSource(TRADING_DAY),
                                    started_at=PRE_OPEN, ready_at=PRE_OPEN)
        finally:
            holdings.analyze = original
        self.assertEqual(status, engine.EXIT_CONTRACT)
        failure = json.loads(stdout.getvalue())
        self.assertEqual(failure['code'], 'contract-invalid')
        self.assertIn('coverage', failure['message'])
        self.assertFalse(out.exists(), 'a refused run must not create the output directory')


class TimingGateTest(unittest.TestCase):
    def replay(self, directory, started_at, fixture_ms=PRE_OPEN_MS):
        """In-process run so the run clock is injectable instead of the wall clock."""
        fixture = replay_fixture(directory, fixture_ms)
        out = Path(directory) / 'out'
        args = engine.argparse.Namespace(
            today=True, codes=CODES, codes_file=None, out_dir=str(out),
            fixture=str(fixture), json=False, deliver=False)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            status = engine.run(args, datasource.FixtureSource(fixture),
                                started_at=started_at, ready_at=started_at)
        self.assertEqual(status, 0, stdout.getvalue())
        return artifact(out)

    def test_assembly_time_comes_from_the_snapshot_observation_stays_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            payload, markdown = self.replay(
                directory, dt.datetime(2026, 11, 11, 9, 26, 3,
                                       tzinfo=datasource.SHANGHAI))
        self.assertEqual(payload['assembled_at'], f'{RECORDED_DAY}T09:26:00+08:00')
        self.assertIsNone(payload['observed_at'], '组装时间不得冒充市场观测时间')
        self.assertEqual(payload['run_started_at'], f'{RECORDED_DAY}T09:26:03+08:00')
        self.assertFalse(payload['degraded'])
        self.assertEqual(payload['report_kind'], 'first_report')
        self.assertIn('时点标记：竞价 final（degraded=false）', markdown)
        self.assertIn('观测时间（observed_at）：未知', markdown)
        self.assertNotIn('诊断', markdown)

    def test_degraded_follows_the_run_start_as_well_as_the_snapshot(self):
        """Ticket #89: 09:30 之后启动的运行标记 degraded, even over a 09:25 snapshot."""
        late = dt.datetime(2026, 11, 11, 9, 33, tzinfo=datasource.SHANGHAI)
        self.assertTrue(render.is_degraded(dt.datetime.fromisoformat(
            f'{RECORDED_DAY}T09:25:00+08:00'), late))
        self.assertFalse(render.is_degraded(dt.datetime.fromisoformat(
            f'{RECORDED_DAY}T09:25:00+08:00'),
            dt.datetime(2026, 11, 11, 9, 26, tzinfo=datasource.SHANGHAI)))
        self.assertEqual(render.degraded_cause(
            None, dt.datetime.fromisoformat(f'{RECORDED_DAY}T09:25:00+08:00'), late), 'run')

        with tempfile.TemporaryDirectory() as directory:
            payload, markdown = self.replay(directory, late)
        self.assertEqual(payload['assembled_at'], f'{RECORDED_DAY}T09:26:00+08:00')
        self.assertTrue(payload['degraded'], 'a late run is a diagnostic even with a 09:25 stamp')
        self.assertEqual(payload['report_kind'], 'diagnostic')
        message = render.render_message(payload)
        for text in (markdown, message):
            self.assertIn('本次运行不早于 09:30 启动', text)
            self.assertIn('诊断（degraded=true）', text)
            for phrase in ('实时', '盘中', '即时'):
                self.assertNotIn(phrase, text)
            self.assertNotIn('09:26 实时', text)

        # A hand-written flag that ignores the run clock is a contract violation.
        payload['degraded'] = False
        self.assertIn('degraded', ' '.join(render.validate_auction(payload)))

    def test_over_budget_is_reported_not_hidden(self):
        with mock.patch.object(engine, 'BUDGET_MS', 0):
            with tempfile.TemporaryDirectory() as directory:
                payload, markdown = self.replay(
                    directory, dt.datetime(2026, 11, 11, 9, 26, 3,
                                           tzinfo=datasource.SHANGHAI))
        self.assertEqual(payload['timing']['budget_status'], 'over')
        self.assertEqual(payload['timing']['budget_ms'], 0)
        self.assertGreaterEqual(payload['timing']['elapsed_ms'], 0)
        self.assertTrue([gap for gap in payload['gaps'] if gap.startswith('时延超预算')])
        self.assertIn('时延超预算', markdown)
        self.assertEqual(render.validate_auction(payload), [])

    def test_snapshot_timestamp_on_another_day_is_refused(self):
        with self.assertRaises(render.ContractError) as caught:
            render.gate_timing(snapshot(), dt.date(2026, 11, 10))
        self.assertEqual(caught.exception.code, 'timing-mismatch')
        self.assertIn('2026-11-11', caught.exception.message)

        class SkewedDaySource(datasource.FixtureSource):
            def today(self):
                return dt.date(2026, 11, 10)

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            args = engine.argparse.Namespace(
                today=True, codes=['600519.SH'], codes_file=None, out_dir=str(out),
                fixture=str(TRADING_DAY), json=False, deliver=False)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                status = engine.run(args, SkewedDaySource(TRADING_DAY))
        self.assertEqual(status, engine.EXIT_CONTRACT)
        self.assertEqual(json.loads(stdout.getvalue())['code'], 'timing-mismatch')
        self.assertFalse(out.exists())

    def test_non_final_or_open_phase_snapshot_is_refused(self):
        with self.assertRaises(render.ContractError) as caught:
            render.gate_timing(snapshot(data_status='preliminary'), dt.date(2026, 11, 11))
        self.assertEqual(caught.exception.code, 'timing-mismatch')
        with self.assertRaises(render.ContractError) as caught:
            render.gate_timing(snapshot(auction_phase='continuous'), dt.date(2026, 11, 11))
        self.assertIn('continuous', caught.exception.message)

    def test_matched_phase_is_final(self):
        # 上游 09:25 撮合完成后报 'matched'，09:30 才转 'closed'。
        as_of = render.gate_timing(snapshot(auction_phase='matched'), dt.date(2026, 11, 11))
        self.assertEqual(as_of.date(), dt.date(2026, 11, 11))

    def test_missing_timestamp_is_refused(self):
        with self.assertRaises(render.ContractError) as caught:
            render.gate_timing({'data_status': 'final'}, dt.date(2026, 11, 11))
        self.assertEqual(caught.exception.code, 'timing-unavailable')

    def test_post_open_run_is_labelled_a_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result = run_engine('--today', '--codes', ','.join(CODES),
                                '--fixture', str(TRADING_DAY), '--out-dir', str(out))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload, markdown = artifact(out)
        self.assertTrue(payload['degraded'])
        self.assertIn('时点标记：诊断（degraded=true）', markdown)
        message = render.render_message(payload)
        for text in (markdown, message):
            for phrase in render.TIMING_CLAIMS:
                self.assertNotIn(phrase, text)
            self.assertNotIn('09:26', text)

    def test_forbidden_timing_phrase_cannot_be_produced(self):
        for phrase in ('09:26 实时', '09:26实时竞价', '盘中实时快照', '盘中即时快照',
                       '竞价 09:26 快照已生成'):
            with self.subTest(phrase=phrase):
                with self.assertRaises(render.ContractError) as caught:
                    render.gate_wording(f'A 股集合竞价快照 {RECORDED_DAY}\n- 时点：{phrase}\n')
                self.assertEqual(caught.exception.code, 'forbidden-wording')
        # A degraded report whose own data carries the phrase is not rendered at all.
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            run_engine('--today', '--codes', ','.join(CODES),
                       '--fixture', str(TRADING_DAY), '--out-dir', str(out))
            payload, _ = artifact(out)
        payload['gaps'].append('09:26 实时快照已生成')
        self.assertTrue(payload['degraded'])
        with self.assertRaises(render.ContractError) as caught:
            render.render_markdown(payload)
        self.assertEqual(caught.exception.code, 'forbidden-wording')

    def test_continuous_session_field_is_refused_at_render_time(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            run_engine('--today', '--codes', ','.join(CODES),
                       '--fixture', str(TRADING_DAY), '--out-dir', str(out))
            payload, _ = artifact(out)
        payload['quotes'][0]['last_price'] = 1411.03
        with self.assertRaises(render.ContractError) as caught:
            render.render_markdown(payload)
        self.assertEqual(caught.exception.code, 'continuous-session-field')
        with self.assertRaises(render.ContractError):
            render.artifacts(payload)

    def test_leaky_datasource_cannot_reach_the_artifacts(self):
        class LeakySource(datasource.FixtureSource):
            def auction_final(self, codes):
                snapshot_ = super().auction_final(codes)
                for item in snapshot_['items']:
                    item['last_price'] = 1411.03
                return snapshot_

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            args = engine.argparse.Namespace(
                today=True, codes=None, codes_file=None, out_dir=str(out),
                fixture=str(TRADING_DAY), json=False, deliver=False)
            stdout = io.StringIO()
            with investrag_root(WATCHLIST_METRICS), contextlib.redirect_stdout(stdout):
                status = engine.run(args, LeakySource(TRADING_DAY))
        self.assertEqual(status, engine.EXIT_CONTRACT)
        self.assertEqual(json.loads(stdout.getvalue())['code'],
                         'continuous-session-field')
        self.assertFalse(out.exists())

    def test_no_calibrated_claim_wording_is_produced(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(METRICS_DAY),
                                '--out-dir', str(out), root=WATCHLIST_METRICS)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload, markdown = artifact(out)
        message = render.render_message(payload)
        for text in (markdown, message):
            for phrase in render.JUDGEMENT_CLAIMS:
                self.assertNotIn(phrase, text)
        self.assertEqual(payload['sentiment']['thresholds']['calibration'], 'none')
        self.assertIn('人工核验', markdown)
        self.assertIn('未校准', markdown)

        # Judgement wording injected as data is refused, not softened.
        payload['recheck_anchors'].append({'kind': 'note', 'text': '该股超预期，建议买入'})
        self.assertEqual(render.validate_auction(payload), [])
        with self.assertRaises(render.ContractError) as caught:
            render.render_markdown(payload)
        self.assertEqual(caught.exception.code, 'forbidden-wording')

    def test_data_carrying_judgement_wording_is_not_written(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = replay_fixture(directory, PRE_OPEN_MS, {0: '超预期科技'})
            out = Path(directory) / 'out'
            result = run_engine('--today', '--codes', ','.join(CODES),
                                '--fixture', str(fixture), '--out-dir', str(out))
        self.assertEqual(result.returncode, engine.EXIT_CONTRACT)
        self.assertEqual(json.loads(result.stdout)['code'], 'forbidden-wording')
        self.assertFalse(out.exists())


class RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name) / 'out'
        result = run_engine('--today', '--fixture', str(METRICS_DAY),
                            '--out-dir', str(cls.out), root=WATCHLIST_METRICS)
        assert result.returncode == 0, result.stdout + result.stderr
        cls.payload, cls.markdown = artifact(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_markdown_renders_every_result_block(self):
        payload, markdown = self.payload, self.markdown
        for section in render.SECTIONS:
            self.assertIn(f'## {section}', markdown)
        self.assertIn(f"目标交易日：{payload['target_date']}", markdown)
        self.assertIn(f"响应组装（assembled_at）：{payload['assembled_at']}", markdown)
        self.assertIn('market.auction-snapshot --stage final', markdown)
        self.assertIn(payload['quotes'][0]['thscode'], markdown)
        for group in payload['sector_groups']:
            self.assertIn(group['label'], markdown)
        self.assertIn('量比分档', markdown)
        self.assertIn('请求日 / 返回日', markdown)
        for anchor in payload['recheck_anchors']:
            self.assertIn(anchor['text'], markdown)
        self.assertIn('coverage=unknown', markdown)
        for gap in payload['gaps']:
            self.assertIn(gap, markdown)
        self.assertIn('仅供理论学习和理论练习使用，不构成投资建议', markdown)

    def test_holdings_section_carries_masked_codes_only(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(TRADING_DAY),
                                '--out-dir', str(out), root=HOLDINGS)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload, markdown = artifact(out)
        note = payload['holdings_note']
        self.assertEqual(note['coverage'], 'unknown')
        self.assertIn(f"来源：{note['source']}；coverage=unknown", markdown)
        self.assertIn(f"脱敏代码：{note['codes']} 只", markdown)
        for code in note['missing_quotes']:
            self.assertIn(code, markdown)
        message = render.render_message(payload)
        self.assertIn('coverage=unknown', message)
        for text in (markdown, message):
            for token in ('quantity', 'cost', 'market_value', 'pnl', 'account'):
                self.assertNotIn(token, text)

    def test_message_is_plain_text_with_the_same_blocks(self):
        message = render.render_message(self.payload)
        self.assertNotIn('|', message)
        self.assertNotIn('`', message)
        self.assertIsNone(re.search(r'[\U0001F000-\U0001FAFF\u2600-\u27BF]', message))
        for section in render.MESSAGE_SECTIONS:
            self.assertIn(section, message)
        self.assertIn(self.payload['assembled_at'], message)
        self.assertIn(RECORDED_DAY, message)


if __name__ == '__main__':
    unittest.main()
