#!/usr/bin/env python3
"""Official investment-ledger MCP channel: OAuth client, JSON-RPC over SSE, and
normalization into the collector's existing accounts/positions/trades shapes.

The MCP server is the only channel that needs no browser profile. It is a weaker
evidence source in three proven ways (see references/data-contract.md): the position
timestamp is not independently observed, executions carry no upstream ID or time, and
pagination has no total. Those gaps stay explicit in the normalized output.
"""
import datetime as dt
import json
import os
import re
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path

LEADER = 'https://tzzb.10jqka.com.cn'
MCP_URL = LEADER + '/mcp'
PROTOCOL_VERSION = '2024-11-05'
CLIENT_NAME = 'portfolio-sync'
AUTH_FILE_DEFAULT = str(Path.home() / '.pi/agent/mcp-auth.json')
SHANGHAI = dt.timezone(dt.timedelta(hours=8))
DEFAULT_WINDOW_DAYS = 30
MAX_TRADE_PAGES = 500  # shortcut: page ceiling shared with the collector; raise after validating upstream scale.
REFRESH_SKEW_MS = 60_000


class McpError(ValueError):
    """Fail-closed channel error: auth, transport, protocol, or upstream business error.

    A ValueError subclass so the collector's existing reason mapping covers it verbatim.
    """

def inside_git(directory):
    probe = subprocess.run(['git', '-C', str(directory), 'rev-parse', '--is-inside-work-tree'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return probe.returncode == 0


def private_file(path):
    """Accept a 0600 credential file in a directory group/other cannot write.

    The ledger credentials live in the client's shared agent directory (0755 by design), so demanding a
    private 0700 directory would reject them. Only writability by others is a real tamper risk here.
    """
    p = Path(path).expanduser().absolute()
    if p.is_symlink() or not p.is_file() or p.stat().st_mode & 0o077:
        raise McpError('mcp_auth_required')
    if p.parent.is_symlink() or p.parent.stat().st_mode & 0o022:
        raise McpError('mcp_auth_required')
    if inside_git(p.parent):
        raise McpError('mcp_auth_required')
    return p


def _opener():
    """Direct TLS with system trust: proxy and CA environment overrides are ignored, redirects refused."""
    paths = ssl.get_default_verify_paths()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=paths.openssl_cafile, capath=paths.openssl_capath)

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    return urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                       urllib.request.HTTPSHandler(context=context), NoRedirect())


def _request(kind, body, headers, timeout=60):
    """One POST to the fixed ledger endpoint. The URL is built from literals only."""
    if kind == 'mcp':
        request = urllib.request.Request('https://tzzb.10jqka.com.cn' + '/mcp', data=body,
                                          headers=headers, method='POST')
    else:
        raise McpError('mcp_unavailable')
    try:
        with _opener().open(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read().decode('utf-8', 'replace')
    except (urllib.error.URLError, OSError, TimeoutError):
        raise McpError('mcp_unavailable') from None


def _find_entry(auth_path):
    try:
        store = json.loads(private_file(auth_path).read_text())
    except (OSError, ValueError):
        raise McpError('mcp_auth_required') from None
    if not isinstance(store, dict):
        raise McpError('mcp_auth_required')
    for key, entry in store.items():
        if isinstance(entry, dict) and entry.get('serverUrl') == MCP_URL and isinstance(entry.get('tokens'), dict) \
                and entry['tokens'].get('access_token') and isinstance(entry.get('clientInformation'), dict):
            return key, entry
    raise McpError('mcp_auth_required')


def access_token(auth_path):
    """Return a live access token from the client's credential store, without rewriting it.

    Refresh tokens rotate on use, and the interactive MCP client owns this store: refreshing here would
    invalidate the client's copy. So a stale token is a stop condition, not a silent re-auth.
    """
    _, entry = _find_entry(auth_path)
    tokens = entry['tokens']
    expires = entry.get('tokensExpireAt')
    if not isinstance(expires, (int, float)) or expires - int(time.time() * 1000) < REFRESH_SKEW_MS:
        raise McpError('mcp_token_expired')
    return tokens['access_token']


def _sse_payload(body, expected_id):
    """Pick the JSON-RPC reply for expected_id out of an SSE or plain-JSON body."""
    messages = []
    for line in body.splitlines():
        if line.startswith('data:'):
            try:
                messages.append(json.loads(line[5:].strip()))
            except ValueError:
                continue
    if not messages:
        try:
            direct = json.loads(body)
        except ValueError:
            raise McpError('mcp_invalid_response') from None
        messages = [direct] if isinstance(direct, dict) else []
    for message in messages:
        if isinstance(message, dict) and message.get('id') == expected_id:
            if 'error' in message:
                raise McpError('mcp_invalid_response')
            return message.get('result')
    raise McpError('mcp_invalid_response')


class McpSession:
    """One MCP streamable-HTTP session. Tool names are sent bare, never server-prefixed."""

    def __init__(self, auth_path=None):
        self.auth_path = auth_path or os.environ.get('PORTFOLIO_MCP_AUTH') or AUTH_FILE_DEFAULT
        self.session = None
        self.token = None
        self._next_id = 0

    def _post(self, body, with_session=True):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if self.session and with_session:
            headers['Mcp-Session-Id'] = self.session
        status, response_headers, text = _request('mcp', json.dumps(body).encode(), headers)
        if status == 401:
            raise McpError('mcp_auth_required')
        if status not in (200, 202, 204):
            raise McpError('mcp_unavailable')
        return status, response_headers, text

    def _request_result(self, method, params, ident):
        _, headers, text = self._post({'jsonrpc': '2.0', 'id': ident, 'method': method, 'params': params})
        return _sse_payload(text, ident), headers

    def start(self):
        self.token = access_token(self.auth_path)
        self._next_id += 1
        result, headers = self._request_result('initialize', {
            'protocolVersion': PROTOCOL_VERSION, 'capabilities': {},
            'clientInfo': {'name': CLIENT_NAME, 'version': '1'}}, self._next_id)
        if not isinstance(result, dict) or not isinstance(result.get('serverInfo'), dict):
            raise McpError('mcp_invalid_response')
        session = headers.get('Mcp-Session-Id') or headers.get('mcp-session-id')
        # The ledger server may answer statelessly: a session id is honoured when offered, never required.
        self.session = session if isinstance(session, str) and session else None
        self._next_id += 1
        self._post({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        return self

    def tool(self, name, arguments):
        self._next_id += 1
        result, _ = self._request_result('tools/call', {'name': name, 'arguments': arguments}, self._next_id)
        content = (result or {}).get('content')
        if (result or {}).get('isError') is not False or not isinstance(content, list) or not content \
                or not isinstance(content[0], dict) or not isinstance(content[0].get('text'), str):
            raise McpError('mcp_invalid_response')
        text = content[0]['text']
        try:
            payload = json.loads(text)
        except ValueError:
            raise McpError('mcp_invalid_response') from None
        if not isinstance(payload, dict):
            raise McpError('mcp_invalid_response')
        if str(payload.get('error_code', '0')) != '0' or payload.get('error_msg'):
            raise McpError('mcp_upstream_error')
        return payload, text


def normalized_time(value):
    """`yyyy-MM-dd HH:mm:ss` in Beijing time to epoch milliseconds as text."""
    if not isinstance(value, str):
        return None
    try:
        parsed = dt.datetime.strptime(value.strip(), '%Y-%m-%d %H:%M:%S').replace(tzinfo=SHANGHAI)
    except ValueError:
        return None
    return str(int(parsed.timestamp() * 1000))


def decimal_text(value):
    """Canonical numeric text: MCP sends JSON numbers and 1.14E+3 style lexemes."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return format(number, 'f')


SIDES = {'买入': 'buy', '卖出': 'sell', 'buy': 'buy', 'sell': 'sell'}


def side(value):
    return SIDES.get(value) if isinstance(value, str) else None


class Channel:
    """MCP collection channel: account discovery, positions, and a windowed trade query."""

    def __init__(self, session=None, today=None, window_days=DEFAULT_WINDOW_DAYS, page_size=200):
        self.session = session
        self.today = today or dt.datetime.now(SHANGHAI).date()
        self.window_days = window_days
        self.page_size = page_size
        self.accounts = None
        self.cache = None
        self.served = False

    def close(self):
        # The ledger MCP is stateless per call; drop the session so the next run re-handshakes.
        self.session = None
        self.accounts = None
        self.cache = None

    def _tools(self):
        if self.session is None:
            self.session = McpSession().start()
        return self.session

    def account_rows(self):
        payload, _ = self._tools().tool('promptAccountSelection', {'scope': 'all'})
        return payload

    def fetch(self, kind, account=0, page=1):
        if kind == 'accounts':
            return self._accounts(self.account_rows())
        if kind == 'positions':
            return self._positions(int(account))
        if kind == 'trades':
            return self._trades(int(account), int(page))
        raise McpError('mcp_invalid_response')

    @staticmethod
    def _accounts(payload):
        groups = {'fund_key': 'common', 'rzrq_fund_key': 'rzrq', 'manual_id': 'manual', 'fund_id': 'fund', 'cust_id': 'fund'}
        data = {kind: [] for kind in ('manual', 'common', 'rzrq', 'fund')}
        for group, kind in groups.items():
            rows = payload.get(group)
            if not isinstance(rows, list):
                raise McpError('mcp_invalid_response')
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id']:
                    raise McpError('mcp_invalid_response')
                upload = normalized_time(row.get('lastSyncTime'))
                entry = {'upload_time': upload, 'last_sync_time': row.get('lastSyncTime'), 'name': row.get('name'), 'account_id': row['id']}
                entry['fund_key' if kind in ('common', 'rzrq') else 'manual_id'] = row['id']
                if kind == 'fund':
                    entry['fundid'] = row['id']
                data[kind].append(entry)
        return data

    def _account(self, index):
        if self.accounts is None:
            self.accounts = self._accounts(self.account_rows())
        flat = [(kind, row) for kind in ('manual', 'common', 'rzrq', 'fund') for row in self.accounts[kind]]
        if index >= len(flat):
            raise McpError('mcp_invalid_response')
        kind, row = flat[index]
        if kind not in ('manual', 'common', 'rzrq'):
            # Fund accounts use a different MCP tool family; collecting them is out of scope here.
            raise McpError('mcp_account_unsupported')
        return kind, row

    def _params(self, kind, row):
        identifier = row.get('account_id', '')
        return {'fundKey': identifier if kind == 'common' else '',
                'rzrqFundKey': identifier if kind == 'rzrq' else '',
                'manualId': identifier if kind == 'manual' else ''}

    def _positions(self, index):
        kind, row = self._account(index)
        params = self._params(kind, row)  # unsupported groups fail before any weaker proof is considered
        if row.get('upload_time') is None:
            # No lastSyncTime means the ledger cannot date this position set at all.
            raise McpError('mcp_sync_time_unproven')
        payload, text = self._tools().tool('queryStockPosition', params)
        positions = []
        if not isinstance(payload.get('holdings'), list):
            raise McpError('mcp_invalid_response')
        for holding in payload['holdings']:
            if not isinstance(holding, dict):
                raise McpError('mcp_invalid_response')
            quantity = decimal_text(holding.get('holdQuantity'))
            if quantity is None:
                raise McpError('mcp_invalid_response')
            if Decimal(quantity) == 0:
                continue  # cleared rows stay in the ledger's trade history, not in the snapshot.
            positions.append({'code': holding.get('stockCode'), 'name': holding.get('stockName'),
                              'count': quantity, 'price': decimal_text(holding.get('currentPrice')),
                              'cost': decimal_text(holding.get('costPrice')),
                              'value': decimal_text(holding.get('marketValue'))})
        self.cache = None
        return self._verified(payload, positions, row.get('upload_time'), text)

    def _verified(self, payload, positions, upload_time, text):
        """Prove the position set is internally consistent before the ledger may trust it."""
        reported = decimal_text(payload.get('totalMarketValue'))
        if reported is None and not positions and payload.get('totalMarketValue') is None:
            reported = '0'
        if reported is None or any(row['value'] is None for row in positions):
            raise McpError('mcp_invalid_response')
        total = sum((Decimal(row['value']) for row in positions), Decimal(0))
        if abs(total - Decimal(reported)) > Decimal('0.01'):
            raise McpError('position_totals_mismatch')
        for row in positions:
            if row['price'] is None or row['value'] is None:
                raise McpError('mcp_invalid_response')
            expected = Decimal(row['count']) * Decimal(row['price'])
            if expected != 0 and abs(expected - Decimal(row['value'])) / expected > Decimal('0.000001'):
                raise McpError('position_value_mismatch')
        return {'upload_time': upload_time, 'position': positions,
                'position_totals': {'total_market_value': reported,
                                    'total_asset': decimal_text(payload.get('totalAsset')),
                                    'available_funds': decimal_text(payload.get('availableFunds')),
                                    'total_liability': decimal_text(payload.get('totalLiability'))},
                # MCP never reports an independent position timestamp, so this stays explicit.
                'position_timestamp_proven': False, 'raw': text}

    def _trades(self, index, page):
        # MCP has no total, so the whole window is paged once here and then served as stable
        # fixed-size pages; the collector's existing pagination proof stays unchanged.
        kind, row = self._account(index)
        start = self.today - dt.timedelta(days=self.window_days)
        window = (index, start.isoformat(), self.today.isoformat())
        if self.cache is None or self.cache[0] != window:
            self.cache = (window,) + self._collect_window(kind, row, start)
        _, rows, raws, reported_max = self.cache
        if page > len(raws):
            raise McpError('mcp_invalid_response')
        total = len(rows)
        expected_pages = max(1, (total + self.page_size - 1) // self.page_size)
        if reported_max is not None and reported_max != expected_pages:
            raise McpError('mcp_invalid_response')
        slice_rows = rows[(page - 1) * self.page_size: page * self.page_size]
        return {'page': str(page), 'count': str(self.page_size), 'max_page': str(expected_pages),
                'total': str(total), 'total_proven': False, 'server_max_page': reported_max,
                'window': [start.isoformat(), self.today.isoformat()],
                'list': [self._legacy(item) for item in slice_rows], 'raw': raws[page - 1]}

    def _collect_window(self, kind, row, start):
        params = self._params(kind, row)
        params.update({'page': '1', 'count': str(self.page_size),
                       'startDate': start.strftime('%Y%m%d'), 'endDate': self.today.strftime('%Y%m%d')})
        rows, raws, server_max = [], [], None
        page = 1
        while True:
            params['page'] = str(page)
            payload, text = self._tools().tool('queryMoneyHistory', dict(params))
            items = payload.get('list')
            reported_page, reported_max = payload.get('page'), payload.get('maxPage')
            if not isinstance(items, list) or not isinstance(reported_page, str) or not isinstance(reported_max, str):
                raise McpError('mcp_invalid_response')
            if reported_page != str(page) or not reported_max.isdigit():
                raise McpError('mcp_invalid_response')
            if len(items) > self.page_size:
                raise McpError('mcp_invalid_response')
            maximum = int(reported_max)
            if server_max is None:
                server_max = maximum
            elif server_max != maximum:
                raise McpError('mcp_invalid_response')
            if page > MAX_TRADE_PAGES:
                raise McpError('mcp_invalid_response')
            rows.extend([self._normalize(item, row) for item in items])
            raws.append(text)
            if page >= maximum:
                return rows, raws, server_max
            page += 1

    def _normalize(self, item, account_row):
        if not isinstance(item, dict):
            raise McpError('mcp_invalid_response')
        direction = side(item.get('opName'))
        code = item.get('stockCode')
        quantity = decimal_text(item.get('entryCount'))
        price = decimal_text(item.get('entryPrice'))
        amount = decimal_text(item.get('entryMoney'))
        date = item.get('entryDate')
        if direction is None or not isinstance(code, str) or quantity is None or price is None \
                or amount is None or not isinstance(date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
            raise McpError('mcp_invalid_response')
        normalized = {'entry_date': date, 'code': code, 'name': item.get('stockName'),
                      'op_name': item.get('opName'), 'side': direction, 'quantity': quantity, 'price': price,
                      'amount': amount, 'cost': decimal_text(item.get('entryCost')),
                      'fee_total': decimal_text(item.get('feeTotal')),
                      'transfer_fee': decimal_text(item.get('transferFee')),
                      'commission': decimal_text(item.get('commission')),
                      'account_id': account_row.get('account_id') or account_row.get('id')}
        return normalized

    @staticmethod
    def _legacy(row):
        """The collector's existing trade shape, so one validation path serves both channels."""
        return {'code': row['code'], 'name': row['name'],
                'op_name': row.get('op_name') or row['side'], 'entry_date': row['entry_date'], 'entry_count': row['quantity'],
                'entry_price': row['price'], 'entry_money': row['amount'], 'entry_cost': row['cost'],
                'fee_total': row['fee_total'], 'transfer_fee': row['transfer_fee'],
                'commission': row['commission']}
