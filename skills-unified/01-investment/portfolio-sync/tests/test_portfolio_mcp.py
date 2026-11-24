"""Ledger MCP channel: transport contract, normalization, and the collector's identity adoption.

Every test drives the single HTTP seam `portfolio_mcp._request` with a scripted fake plus a private
temporary auth file. No real account, no browser profile, no network.
"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MCP = ROOT / 'scripts' / 'portfolio_mcp.py'
COLLECTOR = ROOT / 'scripts' / 'portfolio_collector.py'
ACCOUNT = '173805258'
UPLOAD = '1767225600000'
TODAY = dt.date(2026, 1, 2)


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def accounts_body(sync_time: str = '2026-01-01 08:00:00') -> dict:
    return {'fund_key': [], 'rzrq_fund_key': [{'id': ACCOUNT, 'name': '股票账户', 'param': 'rzrqFundKey',
                                                'lastSyncTime': sync_time}],
            'manual_id': [], 'fund_id': [], 'cust_id': []}


def position_body() -> dict:
    return {'availableFunds': '58517.9700', 'positionRatio': '0.5827', 'totalMarketValue': '81702.00',
            'totalAsset': '140219.9700', 'totalLiability': '59313.1200',
            'holdings': [{'stockCode': '002396', 'stockName': '星网锐捷', 'holdQuantity': '3400',
                          'currentPrice': '24.03', 'costPrice': '24.8670', 'marketValue': '81702.00'},
                         {'stockCode': '301413', 'stockName': '安培龙', 'holdQuantity': '0',
                          'currentPrice': '77.75', 'costPrice': '83.0930', 'marketValue': '0.00'}]}


def fills(count: int, price: str = '24.47') -> list:
    return [{'accountType': '2', 'stockCode': '002396', 'stockName': '星网锐捷', 'entryPrice': price,
             'entryCost': '2447.0', 'entryCount': '100', 'entryMoney': '2447.0', 'entryDate': '2026-01-01',
             'opName': '买入', 'transferFee': '0.0', 'commission': '0', 'feeTotal': '0.0'} for _ in range(count)]


def history(maximum: int, rows: list, page: int = 1) -> dict:
    return {'page': str(page), 'count': '200', 'maxPage': str(maximum), 'list': rows}


def reply(payload: dict, message: dict) -> tuple:
    text = json.dumps(payload, ensure_ascii=False)
    return 200, {'Content-Type': 'text/event-stream'}, json.dumps(
        {'jsonrpc': '2.0', 'id': message['id'],
         'result': {'content': [{'type': 'text', 'text': text}], 'isError': False}}) + '\n\n'


class Fake:
    """Scripted transport for the fixed endpoints; records what the channel asked for."""

    def __init__(self, replies: dict | None = None, statuses: dict | None = None,
                 session_id: str | None = 'session-1') -> None:
        self.replies = replies or {}
        self.statuses = statuses or {}
        self.session_id = session_id
        self.calls: list = []

    def __call__(self, kind: str, body: bytes, headers: dict, timeout: int = 60) -> tuple:
        if kind == 'token':
            self.calls.append((kind, body, dict(headers)))
            return 200, {}, json.dumps({'access_token': 'fresh', 'refresh_token': 'rotated', 'expires_in': 299})
        message = json.loads(body)
        self.calls.append((kind, message, dict(headers)))
        method = message.get('method')
        if method == 'initialize':
            headers_out = {'Mcp-Session-Id': self.session_id} if self.session_id else {}
            return 200, headers_out, json.dumps({'jsonrpc': '2.0', 'id': message['id'],
                                                 'result': {'serverInfo': {'name': 'caishen-mcp'}}})
        if method == 'notifications/initialized':
            return 202, {}, ''
        name = (message.get('params') or {}).get('name')
        if name in self.statuses:
            return self.statuses[name], {}, '{}'
        if name not in self.replies:
            return 200, {}, json.dumps({'jsonrpc': '2.0', 'id': message['id'],
                                        'error': {'code': -32601, 'message': 'Unknown tool'}})
        return reply(self.replies[name], message)

    def names(self) -> list:
        return [call[1].get('params', {}).get('name') for call in self.calls
                if call[1].get('method') == 'tools/call']


class TransportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load(MCP, 'portfolio_mcp_transport')
        self.tmp = tempfile.TemporaryDirectory(prefix='portfolio-mcp-')
        self.addCleanup(self.tmp.cleanup)
        self.auth = Path(self.tmp.name) / 'mcp-auth.json'

    def write_auth(self, expires_in: int = 3600, refresh: str = 'old') -> None:
        self.auth.write_text(json.dumps({'k': {'serverUrl': self.module.MCP_URL,
                                                'tokens': {'access_token': 'live', 'refresh_token': refresh},
                                                'clientInformation': {'client_id': 'cid'},
                                                'tokensExpireAt': int(dt.datetime.now(dt.UTC).timestamp() * 1000)
                                                + expires_in * 1000}}))
        self.auth.chmod(0o600)

    def session(self) -> Any:
        return self.module.McpSession(auth_path=str(self.auth))

    def test_handshake_sends_bare_tool_names_and_reuses_the_session_id(self) -> None:
        self.write_auth()
        fake = Fake({'promptAccountSelection': accounts_body()})
        with patch.object(self.module, '_request', fake):
            session = self.session().start()
            payload, text = session.tool('promptAccountSelection', {'scope': 'all'})
        self.assertIn('promptAccountSelection', fake.names())  # never the server-prefixed form
        self.assertEqual(payload['rzrq_fund_key'][0]['id'], ACCOUNT)
        self.assertIn('lastSyncTime', text)
        self.assertTrue(all(call[2].get('Mcp-Session-Id') == 'session-1' for call in fake.calls[1:]))

    def test_stateless_server_is_supported_and_a_offered_session_id_is_reused(self) -> None:
        """The ledger answers without a session header; a session id must still be honoured if sent."""
        self.write_auth()
        stateless = Fake({'promptAccountSelection': accounts_body()}, session_id=None)
        with patch.object(self.module, '_request', stateless):
            session = self.session().start()
            payload, _ = session.tool('promptAccountSelection', {'scope': 'all'})
        self.assertIsNone(session.session)
        self.assertEqual(payload['rzrq_fund_key'][0]['id'], ACCOUNT)
        self.assertTrue(all('Mcp-Session-Id' not in call[2] for call in stateless.calls))

        sticky = Fake({'promptAccountSelection': accounts_body()})
        with patch.object(self.module, '_request', sticky):
            session = self.session().start()
            session.tool('promptAccountSelection', {'scope': 'all'})
        self.assertEqual(session.session, 'session-1')
        self.assertTrue(all(call[2].get('Mcp-Session-Id') == 'session-1' for call in sticky.calls[1:]))

    def test_http_401_is_auth_required_not_an_empty_answer(self) -> None:
        self.write_auth()
        fake = Fake({'promptAccountSelection': accounts_body()})
        with patch.object(self.module, '_request', fake):
            session = self.session().start()
        blocked = Fake({}, {'promptAccountSelection': 401})
        with patch.object(self.module, '_request', blocked), self.assertRaises(ValueError) as caught:
            session.tool('promptAccountSelection', {'scope': 'all'})
        self.assertEqual(str(caught.exception), 'mcp_auth_required')

    def test_business_error_inside_http_200_is_upstream_error(self) -> None:
        self.write_auth()
        fake = Fake({'promptAccountSelection': accounts_body()})
        with patch.object(self.module, '_request', fake):
            session = self.session().start()
        busy = Fake({'promptAccountSelection': {'error_code': '-2', 'error_msg': '服务器繁忙'}})
        with patch.object(self.module, '_request', busy), self.assertRaises(ValueError) as caught:
            session.tool('promptAccountSelection', {'scope': 'all'})
        self.assertEqual(str(caught.exception), 'mcp_upstream_error')

    def test_expired_token_stops_and_never_touches_the_client_store(self) -> None:
        """The client owns the rotating refresh chain; the skill reads it and must not rewrite it."""
        self.write_auth(expires_in=-10)
        before = self.auth.read_bytes()
        fake = Fake({})
        with patch.object(self.module, '_request', fake), self.assertRaises(ValueError) as caught:
            self.module.access_token(str(self.auth))
        self.assertEqual(str(caught.exception), 'mcp_token_expired')
        self.assertEqual(self.auth.read_bytes(), before)
        self.assertEqual(fake.calls, [])  # no token exchange, no MCP call

    def test_live_token_is_used_without_any_credential_write(self) -> None:
        self.write_auth(expires_in=3600)
        before = self.auth.read_bytes()
        with patch.object(self.module, '_request', Fake({'promptAccountSelection': accounts_body()})):
            token = self.module.access_token(str(self.auth))
        self.assertEqual(token, 'live')
        self.assertEqual(self.auth.read_bytes(), before)

    def test_auth_file_must_be_private_and_outside_git(self) -> None:
        for label, mode, in_git in (('world readable', 0o644, False), ('inside git', 0o600, True)):
            with self.subTest(label), tempfile.TemporaryDirectory() as outer, \
                    patch.object(self.module, 'inside_git', return_value=in_git):
                path = Path(outer) / 'auth.json'
                path.write_text('{}')
                path.chmod(mode)
                with self.assertRaises(ValueError):
                    self.module.private_file(path)


class NormalizationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load(MCP, 'portfolio_mcp_normalize')
        self.tmp = tempfile.TemporaryDirectory(prefix='portfolio-mcp-norm-')
        self.addCleanup(self.tmp.cleanup)
        self.auth = Path(self.tmp.name) / 'mcp-auth.json'
        self.auth.write_text(json.dumps({'k': {'serverUrl': self.module.MCP_URL,
                                                'tokens': {'access_token': 'live', 'refresh_token': 'x'},
                                                'clientInformation': {'client_id': 'c'},
                                                'tokensExpireAt': 2 ** 62}}))
        self.auth.chmod(0o600)

    def channel(self, fake: Fake) -> Any:
        return self.module.Channel(session=self.module.McpSession(auth_path=str(self.auth)),
                                   today=TODAY), fake

    def test_shapes_match_the_browser_channel_contract(self) -> None:
        fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': position_body(),
                     'queryMoneyHistory': history(1, fills(2))})
        channel, fake = self.channel(fake)
        with patch.object(self.module, '_request', fake):
            accounts = channel.fetch('accounts')
            positions = channel.fetch('positions', 0)
            trades = channel.fetch('trades', 0, 1)
        self.assertEqual(accounts['rzrq'][0]['upload_time'], UPLOAD)
        self.assertEqual(positions['upload_time'], UPLOAD)
        self.assertEqual(positions['position'], [{'code': '002396', 'name': '星网锐捷', 'count': '3400',
                                                  'price': '24.03', 'cost': '24.8670', 'value': '81702.00'}])
        self.assertIs(positions['position_timestamp_proven'], False)
        self.assertEqual((trades['total'], trades['max_page'], trades['count'], trades['page']),
                         ('2', '1', '200', '1'))
        self.assertEqual((trades['list'][0]['op_name'], trades['list'][0]['entry_date']),
                         ('买入', '2026-01-01'))

    def test_position_totals_and_value_must_be_self_consistent(self) -> None:
        wrong_total = position_body()
        wrong_total['totalMarketValue'] = '99999.00'
        wrong_value = position_body()
        wrong_value['holdings'][0]['marketValue'] = '1.00'
        wrong_value['totalMarketValue'] = '1.00'
        for payload, expected in ((wrong_total, 'position_totals_mismatch'),
                                  (wrong_value, 'position_value_mismatch')):
            with self.subTest(expected=expected):
                fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': payload,
                             'queryMoneyHistory': history(1, [])})
                channel, fake = self.channel(fake)
                with patch.object(self.module, '_request', fake), self.assertRaises(ValueError) as caught:
                    channel.fetch('positions', 0)
                self.assertEqual(str(caught.exception), expected)

    def test_missing_sync_time_cannot_date_a_snapshot(self) -> None:
        fake = Fake({'promptAccountSelection': accounts_body(''), 'queryStockPosition': position_body(),
                     'queryMoneyHistory': history(1, [])})
        channel, fake = self.channel(fake)
        with patch.object(self.module, '_request', fake), self.assertRaises(ValueError) as caught:
            channel.fetch('positions', 0)
        self.assertEqual(str(caught.exception), 'mcp_sync_time_unproven')

    def test_pages_are_served_from_one_window_query(self) -> None:
        fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': position_body()})
        asked: list = []

        def paging(kind, body, headers, timeout=60):
            message = json.loads(body)
            if (message.get('params') or {}).get('name') != 'queryMoneyHistory':
                return fake(kind, body, headers, timeout)
            page = int(message['params']['arguments']['page'])
            asked.append(page)
            rows = fills(200) if page == 1 else fills(5)
            return reply(history(2, rows, page), message)

        channel, _ = self.channel(fake)
        with patch.object(self.module, '_request', paging):
            channel.fetch('accounts')
            first = channel.fetch('trades', 0, 1)
            second = channel.fetch('trades', 0, 2)
        self.assertEqual((first['total'], first['max_page']), ('205', '2'))
        self.assertEqual((len(first['list']), len(second['list'])), (200, 5))
        self.assertEqual(second['total'], '205')
        self.assertEqual(asked, [1, 2])  # the window is paged once, not once per requested page

    def test_max_page_drift_between_pages_is_rejected(self) -> None:
        pages = iter([history(2, fills(200), 1), history(3, fills(5), 2)])
        fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': position_body()})

        def drifting(kind, body, headers, timeout=60):
            message = json.loads(body)
            if (message.get('params') or {}).get('name') != 'queryMoneyHistory':
                return fake(kind, body, headers, timeout)
            return reply(next(pages), message)

        channel, _ = self.channel(fake)
        with patch.object(self.module, '_request', drifting), self.assertRaises(ValueError) as caught:
            channel.fetch('accounts')
            channel.fetch('trades', 0, 1)
        self.assertEqual(str(caught.exception), 'mcp_invalid_response')

    def test_empty_holdings_allow_null_or_zero_total_but_not_missing_holdings(self) -> None:
        for total in (None, 0):
            fake = Fake({'promptAccountSelection': accounts_body(),
                         'queryStockPosition': {'error_code': 0, 'holdings': [], 'totalMarketValue': total}})
            channel, _ = self.channel(fake)
            with self.subTest(total=total), patch.object(self.module, '_request', fake):
                self.assertEqual(channel.fetch('positions', 0)['position'], [])
        fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': {'totalMarketValue': 0}})
        channel, _ = self.channel(fake)
        with patch.object(self.module, '_request', fake), self.assertRaisesRegex(ValueError, 'mcp_invalid_response'):
            channel.fetch('positions', 0)

    def test_fund_accounts_are_declared_unsupported(self) -> None:
        payload = accounts_body()
        payload['fund_id'] = [{'id': 'F1', 'name': '基金', 'param': 'fundId'}]
        fake = Fake({'promptAccountSelection': payload, 'queryStockPosition': position_body(),
                     'queryMoneyHistory': history(1, [])})
        channel, fake = self.channel(fake)
        with patch.object(self.module, '_request', fake):
            accounts = channel.fetch('accounts')
            self.assertEqual(accounts['fund'][0]['fundid'], 'F1')
            with self.assertRaises(ValueError) as caught:
                channel.fetch('positions', 1)  # the fund account follows the rzrq one in the flat index
        self.assertEqual(str(caught.exception), 'mcp_account_unsupported')


class AdoptionTest(unittest.TestCase):
    """MCP carries no execution ID; a fill the browser already queued must never be queued twice."""

    def setUp(self) -> None:
        self.collector = load(COLLECTOR, 'portfolio_collector_adoption')
        self.mcp = load(MCP, 'portfolio_mcp_adoption')
        self.collector.FETCH_SOURCE = 'mcp'
        self.tmp = tempfile.TemporaryDirectory(prefix='portfolio-adoption-')
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / 'portfolio.sqlite'
        self.db = self.collector.connect(self.db_path)
        self.addCleanup(self.db.close)
        auth = Path(self.tmp.name) / 'mcp-auth.json'
        auth.write_text(json.dumps({'k': {'serverUrl': self.mcp.MCP_URL,
                                          'tokens': {'access_token': 'live', 'refresh_token': 'x'},
                                          'clientInformation': {'client_id': 'c'},
                                          'tokensExpireAt': 2 ** 62}}))
        auth.chmod(0o600)

    def collect(self, fake: Fake, account: str = ACCOUNT) -> tuple:
        channel = self.mcp.Channel(session=self.mcp.McpSession(auth_path=str(Path(self.tmp.name) / 'mcp-auth.json')),
                                   today=TODAY)
        with patch.object(self.collector, '_mcp_channel', return_value=channel), \
                patch.object(self.mcp, '_request', fake), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = self.collector.collect(self.db, account)
        return code, json.loads(out.getvalue())

    def standard(self) -> Fake:
        return Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': position_body(),
                     'queryMoneyHistory': history(1, fills(1))})

    def executions(self) -> list:
        return [json.loads(row[0]) for row in self.db.execute(
            "SELECT record FROM publication_outbox WHERE json_extract(record,'$.kind')='execution'")]

    def seed_browser_trade(self, ident: str = 'browser-1') -> None:
        item = {'code': '002396', 'date': '2026-01-01', 'side': '买入', 'quantity': '100',
                'price': '24.47', 'amount': '2447.0', 'fee_total': '0.0'}
        self.db.execute('INSERT INTO observed_trades VALUES (?,?,?,?,?)',
                        (ACCOUNT, ident, '2026-01-01', json.dumps(item, ensure_ascii=False, sort_keys=True),
                         '2026-01-01T00:00:00+00:00'))
        self.db.execute('INSERT INTO trade_publication VALUES (?,?)', (ACCOUNT, ident))
        self.db.execute('INSERT INTO publication_outbox(record) VALUES (?)',
                        (json.dumps({'kind': 'execution', 'account_id': ACCOUNT, 'source_id': ident}),))
        self.db.commit()

    def test_complete_run_labels_the_channel_and_flags_the_unproven_timestamp(self) -> None:
        code, result = self.collect(self.standard())
        self.assertEqual(code, 0, result)
        self.assertEqual(result['channel'], 'mcp')
        snapshot = json.loads(self.db.execute('SELECT payload FROM observed_snapshots').fetchone()[0])
        self.assertIs(snapshot['position_timestamp_proven'], False)
        self.assertEqual((snapshot['provenance'], snapshot['completeness'], snapshot['reconciliation']),
                         ('observed', 'unverified', 'unknown'))
        self.assertEqual(len(self.executions()), 1)
        self.assertEqual(self.executions()[0]['proof']['execution_identity'], 'history_id_best_effort')
        self.assertEqual(self.db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record,'$.kind')='snapshot'").fetchone()[0], 0)

    def test_same_day_trade_quantity_must_reconcile_before_snapshot_promotion(self) -> None:
        prior = {'account_id': ACCOUNT, 'date': '2025-12-31', 'source_time': '2025-12-31T08:00:00+00:00',
                 'fetched_at': '2025-12-31T08:01:00+00:00', 'provenance': 'observed',
                 'verification_status': 'observed', 'date_confirmed': True, 'completeness': 'complete',
                 'positions': [{'code': '002396', 'quantity': '3300'}]}
        self.db.execute('INSERT INTO observed_snapshots VALUES (?,?,?,?,?)',
                        (0, ACCOUNT, prior['date'], prior['source_time'], json.dumps(prior)))
        self.db.commit()
        code, result = self.collect(self.standard())
        self.assertEqual(code, 0, result)
        current = json.loads(self.db.execute(
            "SELECT payload FROM observed_snapshots WHERE date='2026-01-01' ORDER BY run_id DESC LIMIT 1").fetchone()[0])
        self.assertEqual((current['reconciliation'], current['completeness']), ('passed', 'complete'))
        self.assertEqual(self.db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record,'$.kind')='snapshot'").fetchone()[0], 1)

        self.db.execute('DELETE FROM observed_snapshots WHERE date=?', ('2026-01-01',))
        self.db.execute("UPDATE observed_snapshots SET payload=json_set(payload,'$.positions[0].quantity','3400') WHERE date='2025-12-31'")
        self.db.commit()
        code, result = self.collect(self.standard())
        self.assertEqual(code, 0, result)
        current = json.loads(self.db.execute(
            "SELECT payload FROM observed_snapshots WHERE date='2026-01-01' ORDER BY run_id DESC LIMIT 1").fetchone()[0])
        self.assertEqual((current['reconciliation'], current['completeness']), ('failed', 'unverified'))
        self.assertEqual(self.db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record,'$.kind')='snapshot'").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM staged WHERE kind='snapshot_unreconciled'").fetchone()[0], 1)
        result = json.loads(subprocess.run([sys.executable, str(COLLECTOR), '--db', str(self.db_path), 'latest', '--account', ACCOUNT], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((result['status'], result['snapshots']), ('unverified', []))

    def test_empty_position_baseline_and_liquidation(self) -> None:
        today = dt.datetime.now(self.collector.SHANGHAI).date()
        prior_day = today - dt.timedelta(days=1)
        prior = {'account_id': ACCOUNT, 'date': prior_day.isoformat(), 'source_time': prior_day.isoformat() + 'T00:00:00+08:00',
                 'provenance': 'observed', 'date_confirmed': True, 'completeness': 'complete',
                 'positions': [{'code': '000001', 'quantity': '100'}]}
        self.db.execute('INSERT INTO observed_snapshots VALUES (?,?,?,?,?)',
                        (0, ACCOUNT, prior['date'], prior['source_time'], json.dumps(prior)))
        self.db.commit()
        account = accounts_body(today.isoformat() + ' 00:00:00')
        empty = {'error_code': 0, 'holdings': [], 'totalMarketValue': None}
        def fake(rows):
            return Fake({'promptAccountSelection': account, 'queryStockPosition': empty,
                         'queryMoneyHistory': history(1, rows)})
        code, result = self.collect(fake([]))
        self.assertEqual((code, result['reason']), (1, 'mcp_upstream_inconsistent'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 0)
        diagnostic = json.loads(self.db.execute("SELECT payload FROM staged WHERE kind='empty_position_diagnostic'").fetchone()[0])
        self.assertEqual(diagnostic['differences'][0]['expected_quantity'], '100')
        sale = {'stockCode': '000001', 'entryPrice': '1', 'entryCount': '100', 'entryMoney': '100',
                'entryDate': today.isoformat(), 'opName': '卖出'}
        code, result = self.collect(fake([sale]))
        self.assertEqual(code, 0, result)
        self.assertEqual(self.db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record,'$.kind')='snapshot'").fetchone()[0], 1)
        snapshot = json.loads(self.db.execute('SELECT payload FROM observed_snapshots ORDER BY run_id DESC LIMIT 1').fetchone()[0])
        self.assertEqual((snapshot['positions'], snapshot['baseline_check']), ([], 'available'))
        self.assertEqual(snapshot['last_sync_time'], today.isoformat() + ' 00:00:00')

    def test_first_empty_snapshot_has_no_baseline(self) -> None:
        fake = Fake({'promptAccountSelection': accounts_body(),
                     'queryStockPosition': {'holdings': [], 'totalMarketValue': 0},
                     'queryMoneyHistory': history(1, [])})
        code, result = self.collect(fake)
        self.assertEqual(code, 0, result)
        snapshot = json.loads(self.db.execute('SELECT payload FROM observed_snapshots').fetchone()[0])
        self.assertEqual(snapshot['baseline_check'], 'unavailable')
        self.assertIn('stale_upstream_cache', result['warnings'])

    def test_stale_cache_weekday_and_weekend_boundary(self) -> None:
        tz = self.collector.SHANGHAI
        monday = dt.datetime(2026, 1, 5, 10, tzinfo=tz)
        friday = dt.datetime(2026, 1, 2, 15, tzinfo=tz)
        self.assertTrue(self.collector.stale_upstream_cache(friday, monday))
        self.assertFalse(self.collector.stale_upstream_cache(friday, monday.replace(hour=9, minute=0)))
        self.assertFalse(self.collector.stale_upstream_cache(friday, monday - dt.timedelta(days=1)))

    def test_browser_identity_is_adopted_and_never_requeued(self) -> None:
        self.seed_browser_trade()
        code, result = self.collect(self.standard())
        self.assertEqual(code, 0, result)
        stored = [row[0] for row in self.db.execute('SELECT history_id FROM observed_trades')]
        self.assertEqual(stored, ['browser-1'])
        self.assertEqual(len(self.executions()), 1)  # only the seeded one
        self.assertEqual(self.db.execute('SELECT count(*) FROM trade_conflicts').fetchone()[0], 0)
        self.assertEqual(self.db.execute('SELECT identity FROM mcp_identity_map').fetchone()[0], 'browser-1')

    def test_identical_fills_stay_distinct_and_recollecting_queues_nothing_new(self) -> None:
        fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': position_body(),
                     'queryMoneyHistory': history(1, fills(3))})
        code, _ = self.collect(fake)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.executions()), 3)
        self.assertEqual(len({row['source_id'] for row in self.executions()}), 3)
        code, _ = self.collect(Fake({'promptAccountSelection': accounts_body(),
                                     'queryStockPosition': position_body(),
                                     'queryMoneyHistory': history(1, fills(3))}))
        self.assertEqual(code, 0)
        self.assertEqual(len(self.executions()), 3)  # same three fills, same three identities

    def test_channel_switch_is_visible_and_mcp_stops_mid_run(self) -> None:
        fake = Fake({'promptAccountSelection': accounts_body(), 'queryStockPosition': position_body()},
                    {'queryMoneyHistory': 401})
        with patch.object(self.collector, 'fetch_raw_opencli') as fallback:
            code, result = self.collect(fake)
        self.assertNotEqual(code, 0)
        self.assertEqual(result['channel'], 'mcp')
        self.assertEqual(result['reason'], 'mcp_auth_required')
        fallback.assert_not_called()  # a mid-run failure never mixes channels

    def test_fund_only_account_selection_is_reported_not_published(self) -> None:
        payload = accounts_body()
        payload['fund_id'] = [{'id': 'F1', 'name': '基金', 'param': 'fundId'}]
        fake = Fake({'promptAccountSelection': payload, 'queryStockPosition': position_body(),
                     'queryMoneyHistory': history(1, fills(1))})
        code, result = self.collect(fake, 'F1')
        self.assertNotEqual(code, 0)
        self.assertEqual(result['reason'], 'mcp_account_unsupported')
        self.assertEqual(self.db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
