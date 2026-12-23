"""T6 offline tests: idempotent Feishu delivery through an injected fake lark-cli.

No test reaches the network: every call goes through a FakeLark runner that records
argv and returns canned JSON for both `+chat-messages-list` and `+messages-send`.
"""
import contextlib
import datetime as dt
import importlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
TRADING_DAY = FIXTURES / 'trading_day'
WATCHLIST_METRICS = FIXTURES / 'watchlist_metrics'
CODES = ['600519.SH', '000001.SZ', '300750.SZ', '601318.SH']
SEND_MESSAGE_ID = 'om_t6_test_message'

sys.path.insert(0, str(SKILL / 'scripts'))
datasource: Any = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')
holdings: Any = importlib.import_module('holdings')
render = importlib.import_module('render')
deliver = importlib.import_module('deliver')


def _pre_open_fixture():
    """The recorded day restamped to 09:26:00 so delivery tests exercise the send path.

    The raw recording was assembled at 11:56, which is now a diagnostic; delivery
    tests need a first-report clock to cover sending at all.
    """
    directory = Path(tempfile.mkdtemp(prefix='auction-preopen-')) / 'fixture'
    directory.mkdir(parents=True)
    for name in ('auction-snapshot.json', 'calendar.json', 'auction-benchmark.json'):
        (directory / name).write_text((TRADING_DAY / name).read_text(encoding='utf-8'),
                                      encoding='utf-8')
    path = directory / 'auction-snapshot.json'
    envelope = json.loads(path.read_text(encoding='utf-8'))
    shanghai = dt.timezone(dt.timedelta(hours=8))
    envelope['data']['timestamp'] = int(
        dt.datetime(2026, 11, 11, 9, 26, 0, tzinfo=shanghai).timestamp() * 1000)
    path.write_text(json.dumps(envelope, ensure_ascii=False), encoding='utf-8')
    return directory


PRE_OPEN = _pre_open_fixture()


def completed(argv, payload, code=0):
    return subprocess.CompletedProcess(argv, code, json.dumps(payload), '')


class FakeLark:
    """Records argv and answers like lark-cli for a known chat.

    ``chat`` is the server-side message list; pass the same list object to two fakes to
    simulate two processes talking to one group.
    """

    def __init__(self, existing=(), chat=None, send_ok=True, list_ok=True, echo=True,
                 message_id=SEND_MESSAGE_ID, no_message_id=False):
        self.calls: list[list[str]] = []
        self.chat = chat if chat is not None else [dict(message) for message in existing]
        self.send_ok = send_ok
        self.list_ok = list_ok
        self.echo = echo
        self.message_id = message_id
        self.no_message_id = no_message_id

    @property
    def sends(self):
        return [call for call in self.calls if call[2] == '+messages-send']

    @property
    def lists(self):
        return [call for call in self.calls if call[2] == '+chat-messages-list']

    def __call__(self, argv):
        self.calls.append(list(argv))
        if argv[2] == '+chat-messages-list':
            if not self.list_ok:
                return completed(argv, {'ok': False, 'msg': 'permission denied'}, 1)
            messages = self.chat if self.echo else []
            return completed(argv, {'ok': True,
                                    'data': {'messages': list(messages), 'has_more': False}})
        if argv[2] == '+messages-send':
            if not self.send_ok:
                return completed(argv, {'ok': False, 'msg': 'send rejected'}, 1)
            self.chat.append({'message_id': self.message_id,
                              'content': argv[argv.index('--content') + 1],
                              'msg_type': argv[argv.index('--msg-type') + 1],
                              'create_time': '1794360360'})
            if self.no_message_id:
                return completed(argv, {'ok': True, 'data': {}})
            return completed(argv, {'ok': True, 'data': {'message_id': self.message_id}})
        raise AssertionError(f'unexpected lark-cli argv: {argv}')


def sample_result():
    source = datasource.FixtureSource(PRE_OPEN)
    today = source.today()
    snapshot = source.auction_final(CODES)
    return engine.build_result(today, snapshot, CODES,
                               {'command': 'market.auction-snapshot', 'stage': 'final',
                                'codes': CODES, 'source': 'fixture'})


def arguments(**overrides):
    base = {'today': True, 'codes': [','.join(CODES)], 'codes_file': None,
            'out_dir': None, 'fixture': str(PRE_OPEN), 'json': False,
            'deliver': False}
    base.update(overrides)
    return engine.argparse.Namespace(**base)


def run_engine(args, fake, receipt_dir, ready_at=None):
    """In-process run with an injectable clock: the wall clock is always post-open."""
    clock = dt.datetime(2026, 11, 11, 9, 26, 5, tzinfo=dt.timezone(dt.timedelta(hours=8)))
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        status = engine.run(args, datasource.FixtureSource(args.fixture),
                            runner=fake, receipt_dir=receipt_dir,
                            started_at=clock, ready_at=ready_at or clock,
                            delivery_clock=clock)
    return status, stdout.getvalue()


def receipts(directory):
    path = Path(directory) / deliver.RECEIPT_FILE
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]


def key_of(result):
    return deliver.idempotency_key(result['target_date'],
                                   deliver.artifact_digest(result))


class GroupIdTest(unittest.TestCase):
    def test_group_id_is_35_chars_with_oc_prefix(self):
        self.assertEqual(len(deliver.GROUP_ID), 35)
        self.assertTrue(deliver.GROUP_ID.startswith('oc_'))
        self.assertRegex(deliver.GROUP_ID, r'^oc_[0-9a-f]{32}$')

    def test_group_id_literal_lives_in_one_file_only(self):
        hits = []
        for path in sorted(SKILL.rglob('*')):
            parts = path.parts
            if (not path.is_file() or '__pycache__' in parts or 'user-data' in parts
                    or path.suffix not in {'.py', '.md', '.json', '.txt', '.toml'}):
                continue
            if deliver.GROUP_ID in path.read_text(encoding='utf-8', errors='ignore'):
                hits.append(str(path.relative_to(SKILL)))
        self.assertEqual(hits, ['scripts/deliver.py'])

    def test_receipts_go_to_an_ignored_private_runtime_path(self):
        expected = Path.home() / '.local' / 'share' / 'modebot-intraday' / 'auction-delivery'
        self.assertEqual(deliver.RECEIPT_DIR, expected)
        self.assertNotIn('outputs', deliver.RECEIPT_DIR.parts)
        self.assertNotIn(SKILL, deliver.RECEIPT_DIR.parents)

        with patch.dict(os.environ, {'INTRADAY_RECEIPT_DIR': '/tmp/custom-intraday-receipts'}):
            self.assertEqual(deliver.resolve_receipt_dir(), Path('/tmp/custom-intraday-receipts'))


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.receipts = Path(self._tmp.name)
        self.result = sample_result()
        self.in_window = dt.datetime.fromisoformat(
            self.result['target_date'] + 'T09:26:00+08:00')

    def tearDown(self):
        self._tmp.cleanup()

    def test_fresh_send_carries_key_verifies_and_appends_receipt(self):
        fake = FakeLark()
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)

        self.assertEqual(record['status'], 'sent', record)
        self.assertTrue(record['verified'])
        self.assertIsNone(record['reason'])
        self.assertEqual(len(fake.sends), 1, fake.calls)

        send = fake.sends[0]
        self.assertEqual(send[:3], ['lark-cli', 'im', '+messages-send'])
        self.assertEqual(send[send.index('--as') + 1], 'bot')
        self.assertEqual(send[send.index('--chat-id') + 1], deliver.GROUP_ID)
        self.assertEqual(send[send.index('--msg-type') + 1], 'interactive')
        self.assertNotIn('--text', send, 'the plain-text send path is gone')
        card = json.loads(send[send.index('--content') + 1])
        self.assertEqual(card['header']['title']['content'],
                         render.render_message(self.result).splitlines()[0])
        texts = list(deliver.card_texts(card))
        self.assertTrue(any(record['idempotency_key'] in text for text in texts))
        self.assertIn(f'{deliver.MARKER}{record["idempotency_key"]}', texts[-1],
                      'the marker stays in the last card element')
        self.assertEqual(card['elements'][-1]['text']['tag'], 'lark_md')

        listing = fake.lists[0]
        self.assertEqual(listing[:3], ['lark-cli', 'im', '+chat-messages-list'])
        self.assertEqual(listing[listing.index('--chat-id') + 1], deliver.GROUP_ID)
        self.assertEqual(listing[listing.index('--sort') + 1], 'desc')
        self.assertEqual(len(fake.lists), 2, 'one list before sending, one to verify')

        stored = receipts(self.receipts)
        self.assertEqual(len(stored), 2)
        self.assertFalse(stored[0]['verified'])
        self.assertEqual(stored[1]['message_id'], SEND_MESSAGE_ID)
        self.assertEqual(stored[1]['idempotency_key'], record['idempotency_key'])
        self.assertTrue(stored[1]['verified'])

    def test_second_run_is_skipped_from_the_receipt_log_without_calling_cli(self):
        deliver.deliver(self.result, receipt_dir=self.receipts, runner=FakeLark(), now=self.in_window)
        offline = FakeLark(list_ok=False)
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=offline, now=self.in_window)

        self.assertEqual(record['status'], 'skipped', record)
        self.assertEqual(record['reason'], 'already-delivered')
        self.assertEqual(offline.calls, [], 'a receipt hit must not touch lark-cli')

    def test_server_list_hit_is_skipped_without_sending_again(self):
        key = key_of(self.result)
        fake = FakeLark(existing=[{'message_id': 'om_older',
                                   'content': f'旧报告\n\n投递幂等键：{key}',
                                   'msg_type': 'text'}])
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)

        self.assertEqual(record['status'], 'skipped', record)
        self.assertEqual(record['reason'], 'already-delivered')
        self.assertEqual(fake.sends, [])
        self.assertEqual(len(fake.lists), 1)
        self.assertEqual(receipts(self.receipts), [])

    def test_changed_report_and_uncertain_send_do_not_send_again(self):
        fake = FakeLark(no_message_id=True, echo=False)
        first = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)
        self.assertEqual(first['reason'], 'send-unverified')
        changed = sample_result()
        changed['quotes'][0]['auction_price'] = 1446
        second = deliver.deliver(changed, receipt_dir=self.receipts, runner=fake, now=self.in_window)
        self.assertEqual(second['reason'], 'send-unverified')
        self.assertEqual(len(fake.sends), 1)

    def test_send_failure_is_failed_and_never_retried(self):
        fake = FakeLark(send_ok=False)
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)

        self.assertEqual(record['status'], 'failed', record)
        self.assertEqual(record['reason'], 'send-failed')
        self.assertFalse(record['verified'])
        self.assertEqual(len(fake.sends), 1, 'no automatic retry')
        self.assertFalse(receipts(self.receipts)[0]['verified'])

    def test_verification_failure_is_failed_and_not_recorded(self):
        fake = FakeLark(echo=False)
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)

        self.assertEqual(record['status'], 'failed', record)
        self.assertEqual(record['reason'], 'verify-failed')
        self.assertFalse(record['verified'])
        self.assertEqual(len(fake.sends), 1)
        self.assertFalse(receipts(self.receipts)[0]['verified'])
        self.assertNotIn(SEND_MESSAGE_ID, json.dumps(record, ensure_ascii=False))

    def test_unreadable_server_list_fails_before_sending(self):
        fake = FakeLark(list_ok=False)
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)

        self.assertEqual(record['status'], 'failed', record)
        self.assertEqual(record['reason'], 'list-unverifiable')
        self.assertEqual(fake.sends, [], 'an unverifiable list must not be a blind send')

    def test_private_field_in_the_body_is_refused_before_sending(self):
        result = sample_result()
        result['quotes'][0]['name'] = 'account'
        result['universe'][0]['name'] = 'account'
        fake = FakeLark()
        record = deliver.deliver(result, receipt_dir=self.receipts, runner=fake, now=self.in_window)

        self.assertEqual(record['status'], 'failed', record)
        self.assertEqual(record['reason'], 'privacy-refused')
        self.assertEqual(fake.calls, [])
        self.assertEqual(receipts(self.receipts), [])

    def test_forbidden_wording_in_the_card_is_refused(self):
        card = deliver.build_card(sample_result())
        card['elements'][0]['text']['content'] = '该股超预期，建议买入'
        with self.assertRaises(deliver.DeliveryError) as caught:
            deliver.guard_card(card)
        self.assertEqual(caught.exception.code, 'privacy-refused')

    def test_card_length_boundary_uses_the_documented_limit(self):
        self.assertEqual(deliver.MAX_TEXT_BYTES, 30 * 1024)
        card = deliver.build_card(sample_result())
        deliver.guard_card(card)
        padded = deliver.build_card(sample_result())
        padded['elements'][0]['text']['content'] += 'a' * deliver.MAX_TEXT_BYTES
        with self.assertRaises(deliver.DeliveryError) as caught:
            deliver.guard_card(padded)
        self.assertEqual(caught.exception.code, 'message-too-long')

    def test_idempotency_key_is_stable_and_ignores_the_delivery_block(self):
        first = sample_result()
        second = sample_result()
        second['delivery'] = {'status': 'sent'}
        self.assertEqual(deliver.artifact_digest(first), deliver.artifact_digest(second))
        self.assertEqual(key_of(first), key_of(second))

        changed = sample_result()
        changed['quotes'][0]['auction_price'] = 1446
        self.assertEqual(key_of(changed), key_of(first))

    def test_idempotency_key_ignores_the_run_clock_and_timing(self):
        """A later run of the same day must map to the same key, not re-send."""
        first = sample_result()
        second = sample_result()
        second['run_started_at'] = '2026-11-11T14:33:00+08:00'
        second['timing'] = {'elapsed_ms': 4321, 'budget_ms': 1500, 'budget_status': 'over'}
        self.assertEqual(key_of(first), key_of(second))

    def test_disabled_record_has_the_seven_documented_keys(self):
        record = deliver.disabled_record()
        self.assertEqual(sorted(record), sorted(render.DELIVERY_KEYS))
        self.assertEqual(record['status'], 'disabled')
        self.assertIsNone(record['reason'])
        self.assertIsNone(record['idempotency_key'])
        self.assertIsNone(record['artifact_digest'])
        self.assertFalse(record['verified'])
        payload = sample_result()
        payload['delivery'] = record
        payload['timing'] = {'elapsed_ms': 12, 'budget_ms': 1500, 'budget_status': 'ok'}
        self.assertEqual(render.validate_auction(payload), [])


class CardTest(unittest.TestCase):
    """The Feishu card is the only format: no plain-text path, no fallback on refusal."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.receipts = Path(self._tmp.name)
        self.result = sample_result()
        self.in_window = dt.datetime.fromisoformat(
            self.result['target_date'] + 'T09:26:00+08:00')

    def tearDown(self):
        self._tmp.cleanup()

    def sent_card(self, fake):
        send = fake.sends[0]
        self.assertNotIn('--text', send, 'the plain-text send path is gone')
        self.assertEqual(send[send.index('--msg-type') + 1], 'interactive')
        return json.loads(send[send.index('--content') + 1])

    def test_message_id_comes_back_and_the_server_list_matches_the_key(self):
        fake = FakeLark()
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)
        self.assertEqual(record['status'], 'sent', record)
        card = self.sent_card(fake)
        self.assertEqual(card['elements'][-1]['tag'], 'div')
        self.assertEqual(fake.chat[-1]['msg_type'], 'interactive')
        self.assertIn(record['idempotency_key'], fake.chat[-1]['content'])

    def test_card_is_a_2_0_card_with_lark_md_elements(self):
        card = deliver.build_card(self.result)
        self.assertEqual(sorted(card), ['config', 'elements', 'header'])
        self.assertEqual(card['header']['title']['tag'], 'plain_text')
        for element in card['elements']:
            self.assertIn(element['tag'], ('div', 'hr'))
            if element['tag'] == 'div':
                self.assertEqual(element['text']['tag'], 'lark_md')
                self.assertTrue(element['text']['content'].strip())

    def test_card_sections_are_ordered_and_carry_the_whole_message(self):
        card = deliver.build_card(self.result)
        labels = [element['text']['content'].splitlines()[0]
                  for element in card['elements'] if element['tag'] == 'div']
        self.assertEqual(labels[:-1], [f'**{label}**' for label in render.CARD_SECTIONS])
        texts = '\n'.join(deliver.card_texts(card))
        for line in render.render_message(self.result).splitlines():
            if line.strip() and line not in render.MESSAGE_SECTIONS:
                self.assertIn(line, texts)

    def test_malformed_card_is_refused_and_never_degraded_to_text(self):
        broken = ({'elements': []},
                  {'config': {}, 'header': {},
                   'elements': 'not-a-list'},
                  {'config': {}, 'header': {'title': {'tag': 'plain_text', 'content': ''}},
                   'elements': [{'tag': 'div'}]},
                  {'config': {}, 'header': {'title': {'tag': 'plain_text', 'content': 'x'}},
                   'elements': [{'tag': 'div', 'text': {'tag': 'plain_text', 'content': 'x'}}]})
        for card in broken:
            with self.subTest(card=card):
                with self.assertRaises(deliver.DeliveryError) as caught:
                    deliver.guard_card(card)
                self.assertEqual(caught.exception.code, 'privacy-refused')

        fake = FakeLark()
        with patch.object(deliver, 'build_card', lambda *args, **kwargs: {'elements': []}):
            record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake, now=self.in_window)
        self.assertEqual(record['status'], 'failed', record)
        self.assertEqual(record['reason'], 'privacy-refused')
        self.assertFalse(record['verified'])
        self.assertEqual(fake.calls, [], 'a refused card is not sent, and not as text either')
        self.assertEqual(receipts(self.receipts), [])

    def test_gates_scan_the_text_fields_not_the_json_around_them(self):
        card = deliver.build_card(self.result)
        card['header']['template'] = '盘中'
        deliver.guard_card(card)
        card['elements'][0]['text']['content'] = '盘中实时快照'
        with self.assertRaises(deliver.DeliveryError) as caught:
            deliver.guard_card(card)
        self.assertEqual(caught.exception.code, 'privacy-refused')

    def test_card_json_stays_under_the_size_limit_and_carries_no_private_field(self):
        card = deliver.build_card(self.result)
        size = len(deliver.card_json(card).encode('utf-8'))
        self.assertLess(size, deliver.MAX_TEXT_BYTES)
        self.assertGreater(size, 500)
        for text in deliver.card_texts(card):
            self.assertIsNone(deliver._FIELD_PATTERN.search(text))

    def test_send_at_exact_deadline_is_skipped_before_cli_send(self):
        deadline = dt.datetime.fromisoformat(self.result['target_date'] + 'T09:30:00+08:00')
        fake = FakeLark()
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake,
                                 now=deadline)
        self.assertEqual(record['status'], 'skipped', record)
        self.assertEqual(record['reason'], 'past-deadline')
        self.assertEqual(fake.sends, [])
        self.assertEqual(len(fake.lists), 1, 'late send is checked after read-only lookup')
        self.assertEqual(receipts(self.receipts), [])

    def test_report_for_another_day_is_never_sent_even_inside_the_window(self):
        other_day = dt.datetime.fromisoformat(
            (dt.date.fromisoformat(self.result['target_date']) + dt.timedelta(days=1))
            .isoformat() + 'T09:20:00+08:00')
        fake = FakeLark()
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake,
                                 now=other_day)
        self.assertEqual(record['status'], 'skipped', record)
        self.assertEqual(record['reason'], 'past-deadline')
        self.assertIn('目标日不是发送当日', record['detail'])
        self.assertEqual(fake.sends, [])

    def test_send_one_second_before_deadline_is_allowed(self):
        deadline = dt.datetime.fromisoformat(self.result['target_date'] + 'T09:29:59+08:00')
        fake = FakeLark()
        record = deliver.deliver(self.result, receipt_dir=self.receipts, runner=fake,
                                 now=deadline)
        self.assertEqual(record['status'], 'sent', record)
        self.assertEqual(len(fake.sends), 1)

    def test_two_processes_without_receipts_send_one_card(self):
        chat: list = []
        first = FakeLark(chat=chat)
        record = deliver.deliver(self.result, receipt_dir=self.receipts / 'a', runner=first,
                                 now=self.in_window)
        self.assertEqual(record['status'], 'sent', record)
        second = FakeLark(chat=chat)
        record = deliver.deliver(self.result, receipt_dir=self.receipts / 'b', runner=second,
                                 now=self.in_window)
        self.assertEqual(record['status'], 'skipped', record)
        self.assertEqual(record['reason'], 'already-delivered')
        self.assertEqual(second.sends, [])
        self.assertEqual(len(chat), 1, 'the same report must land in the group once')

    def test_concurrent_same_key_deliveries_are_serialized(self):
        chat: list = []
        receipt_dir = self.receipts / 'shared'
        start = threading.Barrier(2)

        window = dt.datetime.fromisoformat(
            sample_result()['target_date'] + 'T09:26:00+08:00')

        def run(fake):
            start.wait()
            return deliver.deliver(sample_result(), receipt_dir=receipt_dir, runner=fake,
                                   now=window)

        fakes = [FakeLark(chat=chat), FakeLark(chat=chat)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            records = list(pool.map(run, fakes))

        self.assertCountEqual([record['status'] for record in records], ['sent', 'skipped'])
        self.assertEqual(sum(len(fake.sends) for fake in fakes), 1)
        self.assertEqual(len(chat), 1)
        self.assertEqual(len(receipts(receipt_dir)), 2)

    def test_unknown_delivery_does_not_send_again(self):
        chat: list = []
        record = deliver.deliver(self.result, receipt_dir=self.receipts / 'a',
                                 runner=FakeLark(chat=chat, no_message_id=True),
                                 now=self.in_window)
        self.assertEqual(record['status'], 'failed', record)
        self.assertEqual(record['reason'], 'send-unverified')
        self.assertEqual(len(chat), 1, 'exactly one send, no automatic retry')
        self.assertFalse(receipts(self.receipts / 'a')[0]['verified'])

        again = FakeLark(chat=chat)
        record = deliver.deliver(self.result, receipt_dir=self.receipts / 'b', runner=again,
                                 now=self.in_window)
        self.assertEqual(record['status'], 'skipped', record)
        self.assertEqual(record['reason'], 'already-delivered')
        self.assertEqual(again.sends, [])
        self.assertEqual(len(chat), 1)


class EngineDeliveryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.receipts = self.root / 'delivery'

    def tearDown(self):
        self._tmp.cleanup()

    def test_delivery_is_off_by_default(self):
        fake = FakeLark()
        out = self.root / 'out'
        status, output = run_engine(arguments(out_dir=str(out)), fake, self.receipts)

        self.assertEqual(status, 0, output)
        self.assertEqual(fake.calls, [])
        payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(payload['delivery']['status'], 'disabled')
        self.assertFalse(self.receipts.exists())

    def test_deliver_is_the_only_switch(self):
        with self.assertRaises(SystemExit) as caught:
            engine.main(['--today', '--no-deliver'])
        self.assertEqual(caught.exception.code, 2)

    def test_invalid_result_is_never_sent(self):
        """Gates and contract validation run before delivery, so nothing reaches Feishu."""
        original = holdings.analyze
        holdings.analyze = lambda *args, **kwargs: {'source': 'watchlist',
                                                    'coverage': 'complete'}
        previous = os.environ.get('INVESTRAG_ROOT')
        os.environ['INVESTRAG_ROOT'] = str(WATCHLIST_METRICS)
        fake = FakeLark()
        out = self.root / 'out'
        try:
            status, output = run_engine(arguments(out_dir=str(out), deliver=True, codes=None),
                                        fake, self.receipts)
        finally:
            holdings.analyze = original
            if previous is None:
                os.environ.pop('INVESTRAG_ROOT', None)
            else:
                os.environ['INVESTRAG_ROOT'] = previous
        self.assertEqual(status, engine.EXIT_CONTRACT, output)
        self.assertEqual(json.loads(output)['code'], 'contract-invalid')
        self.assertEqual(fake.calls, [], 'an invalid report must not be sent')
        self.assertFalse(out.exists(), 'a refused run must not create the output directory')
        self.assertFalse(self.receipts.exists())

    def test_engine_sends_once_then_skips_the_same_key(self):
        fake = FakeLark()
        first_status, first_output = run_engine(
            arguments(out_dir=str(self.root / 'first'), deliver=True), fake, self.receipts)
        self.assertEqual(first_status, 0, first_output)
        first = json.loads((self.root / 'first/auction.json').read_text(encoding='utf-8'))
        self.assertEqual(first['delivery']['status'], 'sent')
        self.assertTrue(first['delivery']['verified'])
        self.assertEqual(len(fake.sends), 1)

        second_status, second_output = run_engine(
            arguments(out_dir=str(self.root / 'second'), deliver=True,
                      json=True), fake, self.receipts)
        self.assertEqual(second_status, 0, second_output)
        second = json.loads((self.root / 'second/auction.json').read_text(encoding='utf-8'))
        self.assertEqual(second['delivery']['status'], 'skipped')
        self.assertEqual(second['delivery']['reason'], 'already-delivered')
        self.assertEqual(len(fake.sends), 1, 'the same digest must not be sent twice')
        self.assertEqual(json.loads(second_output)['data']['delivery'], 'skipped')

    def test_empty_snapshot_sends_one_gap_notice_and_never_after_deadline(self):
        class EmptySource(datasource.FixtureSource):
            def auction_final(self, codes):
                snapshot = super().auction_final(codes)
                snapshot['items'] = []
                return snapshot

        clock = dt.datetime.fromisoformat('2026-11-11T09:26:05+08:00')
        fake = FakeLark()
        for name in ('first-gap', 'second-gap'):
            out = self.root / name
            args = arguments(out_dir=str(out), deliver=True)
            with contextlib.redirect_stdout(io.StringIO()):
                status = engine.run(args, EmptySource(PRE_OPEN), runner=fake,
                                    receipt_dir=self.receipts, started_at=clock,
                                    ready_at=clock, delivery_clock=clock)
            self.assertEqual(status, engine.EXIT_UPSTREAM)
            self.assertTrue((out / 'diagnostic.json').exists())
            self.assertFalse((out / 'auction.json').exists())
        self.assertEqual(len(fake.sends), 1)
        self.assertIn('终态竞价未返回任何样本', fake.sends[0][-1])
        report_status, _ = run_engine(arguments(out_dir=str(self.root / 'report'), deliver=True),
                                      fake, self.receipts)
        self.assertEqual(report_status, 0)
        self.assertEqual(len(fake.sends), 1, 'gap and first report share a daily identity')
        late = dt.datetime.fromisoformat('2026-11-11T09:30:00+08:00')
        with contextlib.redirect_stdout(io.StringIO()):
            engine.run(arguments(out_dir=str(self.root / 'late'), deliver=True),
                       EmptySource(PRE_OPEN), runner=fake, receipt_dir=self.root / 'late-receipt',
                       started_at=clock, ready_at=late, delivery_clock=late)
        self.assertEqual(len(fake.sends), 1)

    def test_delivery_failure_exits_six_and_is_recorded_in_the_artifact(self):
        fake = FakeLark(send_ok=False)
        out = self.root / 'out'
        status, output = run_engine(arguments(out_dir=str(out), deliver=True),
                                    fake, self.receipts)

        self.assertEqual(status, 6, output)
        failure = json.loads(output)
        self.assertFalse(failure['ok'])
        self.assertEqual(failure['code'], 'delivery-failed')
        self.assertIn('send-failed', failure['message'])
        self.assertNotIn(SEND_MESSAGE_ID, output)
        payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(payload['delivery']['status'], 'failed')
        self.assertEqual(payload['delivery']['reason'], 'send-failed')
        markdown = (out / 'auction.md').read_text(encoding='utf-8')
        self.assertEqual(render.validate_auction(payload), [])
        self.assertNotIn('om_', markdown)
        self.assertIsNone(re.search(r'\bom_[0-9a-z]+', output))


if __name__ == '__main__':
    unittest.main()
