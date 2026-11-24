#!/usr/bin/env python3
"""Private, fail-closed collection from the THS investment ledger.

Raw responses come from Kaze's browser MCP REPL (preferred) or the OpenCLI
browser bridge (fallback); only channel setup may fall back, never a run mid-way.
"""
import argparse
import atexit
import contextlib
import datetime as dt
import hashlib
import importlib.util
import json
import os
import queue
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

if sys.version_info < (3, 11):  # noqa: UP036
    # Unattended runs resolve /usr/bin/python3 (3.9) unless the caller pins an absolute path; say so once.
    raise SystemExit(f'portfolio-sync requires Python 3.11+ (got {sys.version_info.major}.{sys.version_info.minor}); '
                     'pin the interpreter path in cron.')

ACCOUNT_FIELDS = {'account_id', 'name', 'type', 'broker', 'broker_type', 'merge', 'updated_at'}
SUMMARY_FIELDS = {'account_id', 'account_name', 'account_type', 'total_asset', 'total_value', 'cash', 'position_rate', 'profit', 'profit_rate', 'day_profit', 'day_rate', 'position_count'}
POSITION_FIELDS = {'account_id', 'account_name', 'account_type', 'code', 'name', 'market', 'quantity', 'price', 'cost', 'value', 'hold_days', 'hold_profit', 'hold_rate', 'day_profit', 'day_rate', 'week_profit', 'month_profit', 'year_profit', 'fee'}
TRADE_FIELDS = {'account_id', 'account_name', 'account_type', 'history_id', 'trans_no', 'code', 'name', 'market', 'side', 'date', 'price', 'cost', 'quantity', 'amount', 'transfer_fee', 'commission', 'fee_total'}
HISTORICAL_POSITION_FIELDS = POSITION_FIELDS | {'account_price', 'close_public', 'quantity_source', 'close', 'cost_basis', 'approx_hold_profit'}
HISTORICAL_ACCOUNT_FIELDS = (SUMMARY_FIELDS - {'account_id', 'account_name', 'account_type'}) | {'fund_in', 'fund_out', 'total_liability', 'total_asset_source', 'zczs', 'cash_field'}
MAX_TRADE_PAGES = 500  # shortcut: 100,000 trades maximum; raise after validating upstream scale.
SHANGHAI = dt.timezone(dt.timedelta(hours=8))
# opencli reports machine-readable codes in its failure envelope; exit codes are the fallback.
OPENCLI_REASONS = {'ADAPTER_LOAD': 'adapter_missing', 'unknown_command': 'adapter_missing',
                   'AUTH_REQUIRED': 'auth_required', 'BROWSER_CONNECT': 'browser_unavailable',
                   'TIMEOUT': 'upstream_timeout'}
EXIT_REASONS = {2: 'adapter_missing', 69: 'browser_unavailable', 75: 'upstream_timeout',
                77: 'auth_required', 78: 'adapter_missing'}
# Kaze browser channel: MCP stdio to Kaze's browser REPL, same endpoints as the OpenCLI adapter.
# Override the bridge with PORTFOLIO_KAZE_MCP; a missing bridge path forces the OpenCLI fallback.
KAZE_MCP_DEFAULT = str(Path.home() / 'Library' / 'Application Support' / 'Kite' / 'bin' / 'kaze-mcp')
KAZE_INIT_DEADLINE = 90.0
KAZE_FETCH_DEADLINE = 120.0
# Channel order: the local hub (it owns the ledger sign-in), then the ledger MCP using this machine's
# own credential file, then the browser bridges. PORTFOLIO_CHANNEL forces one of them.
FETCH_SOURCE = os.environ.get('PORTFOLIO_CHANNEL', 'auto') or 'auto'
CHANNELS = ('auto', 'hub', 'mcp', 'kaze', 'opencli')
FETCH_CHANNEL = None
_KAZE_STATE = None
# The ledger channels are constructed from dynamically loaded modules, so their type is only known at runtime.
_MCP_STATE: Any = None
_HUB_STATE: Any = None
MCP_IDENTITY = 'mcp:'
# Channels that deliver fills without an upstream ID, so identity must be adopted from the stored ledger.
IDLESS_CHANNELS = ('mcp', 'hub')


def _load_module(name):
    # Imported lazily so a machine without OAuth material still collects over the browser.
    path = Path(__file__).resolve().parent / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError('adapter_missing')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_mcp():
    return _load_module('portfolio_mcp')


class ChannelUnavailable(Exception):
    """The Kaze channel cannot be established or died; only setup failure may fall back."""


# Mirrors scripts/opencli/tzzb_raw.mjs: same endpoints, parameters and account resolution.
KAZE_OPEN_JS = "let t = await browser.tabs.new('https://tzzb.10jqka.com.cn/robots.txt'); ({opened: true});"
KAZE_FETCH_JS = """
let p = __ARG__;
let r = await t.evaluate(async (payload) => {
  const prefix = 'https://tzzb.10jqka.com.cn/caishen_httpserver/tzzb';
  const cookie = document.cookie.split('; ').find(x => x.startsWith('userid='));
  const userid = cookie ? decodeURIComponent(cookie.slice(7)) : '';
  const request = async (path, params) => {
    const form = new URLSearchParams({terminal:'1', version:'0.0.0', ...params});
    if (userid) { form.set('userid', userid); form.set('user_id', userid); }
    const response = await fetch(prefix + path, {method:'POST', credentials:'include',
      headers:{'content-type':'application/x-www-form-urlencoded;charset=UTF-8'}, body:form});
    return {status: response.status, body: await response.text()};
  };
  if (payload.kind === 'accounts') return request('/caishen_fund/pc/account/v1/account_list', {});
  const accounts = await request('/caishen_fund/pc/account/v1/account_list', {});
  // Surface a WAF block on the inner account-list call as an upstream status, not a JS error.
  if (accounts.status !== 200) return {status: accounts.status, body: accounts.body};
  const root = JSON.parse(accounts.body);
  if (String(root.error_code ?? root.code) !== '0' || !root.ex_data) throw Error('account response invalid');
  const data = root.ex_data, rows = [];
  for (const type of ['manual','common','rzrq','fund']) {
    if (!Array.isArray(data[type])) throw Error('account list incomplete');
    for (const item of data[type]) rows.push({type, item});
  }
  const selected = rows[payload.account];
  if (!selected) throw Error('account unavailable');
  const item = selected.item, type = selected.type;
  const fields = ['manual_id','manualid','fund_key','fundid','custid'];
  for (const k of fields) {
    const value = item[k];
    if (value == null) continue;
    if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0) item[k] = String(value);
    else if (typeof value !== 'string' || !/^[A-Za-z0-9_.-]+$/.test(value)) throw Error('unsafe account identifier');
  }
  const params = {manual_id:item.manual_id || item.manualid || '',
    fund_key:type === 'common' ? item.fund_key || '' : '',
    rzrq_fund_key:type === 'rzrq' ? item.fund_key || '' : '',
    fundid:type === 'fund' ? item.fundid || '' : '', custid:type === 'rzrq' ? item.custid || '' : ''};
  if (payload.kind === 'positions') params.is_merge = '0';
  else Object.assign(params, {start_date:'', end_date:'', page:String(payload.page), count:'200', sort_type:'', sort_order:'', h5id:''});
  return request(payload.kind === 'positions' ? '/caishen_fund/pc/asset/v1/stock_position' : '/caishen_fund/pc/account/v2/get_money_history', params);
}, {arg: p, timeoutMs: 90000});
let fsp = await import('node:fs/promises');
let crypto = await import('node:crypto');
await fsp.writeFile(p.dir + '/body.json', r.body, {mode: 0o600});
({status: r.status, bytes: Buffer.byteLength(r.body, 'utf8'), sha: crypto.createHash('sha256').update(r.body, 'utf8').digest('hex')});
"""


class KazeChannel:
    """One MCP session against Kaze's browser REPL; raw bodies move through a private 0600 file."""

    def __init__(self, command):
        self.command = command
        self.proc = None
        self.replies = queue.Queue()
        self.next_id = 1
        self.workdir = None
        self.served = False

    def _send(self, message):
        proc = self.proc
        stream = proc.stdin if proc is not None else None
        if stream is None:
            raise ChannelUnavailable() from None
        try:
            stream.write(json.dumps(message) + '\n')
            stream.flush()
        except (OSError, ValueError):
            raise ChannelUnavailable() from None

    def _call(self, method, params=None, deadline=30.0):
        message = {'jsonrpc': '2.0', 'id': self.next_id, 'method': method}
        self.next_id += 1
        if params is not None:
            message['params'] = params
        self._send(message)
        end = time.monotonic() + deadline
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(method)
            try:
                item = self.replies.get(timeout=min(remaining, 0.5))
            except queue.Empty:
                continue
            if item is None:
                raise ChannelUnavailable()
            if item.get('id') == message['id']:
                return item

    def _notify(self, method):
        self._send({'jsonrpc': '2.0', 'method': method})

    def _read(self):
        proc = self.proc
        stream = proc.stdout if proc is not None else None
        try:
            if stream is not None:
                for line in stream:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        self.replies.put(json.loads(line))
                    except ValueError:
                        continue
        finally:
            self.replies.put(None)

    def _js(self, code, deadline):
        reply = self._call('tools/call', {'name': 'js', 'arguments': {'code': code, 'timeoutMs': int(deadline * 1000)}},
                           deadline=deadline + 30)
        result = reply.get('result')
        if not isinstance(result, dict) or reply.get('error') is not None:
            raise ChannelUnavailable()
        if result.get('isError') is True:
            raise ValueError('invalid_upstream_response')
        content = result.get('content') or []
        text = content[0].get('text') if content and isinstance(content[0], dict) else None
        if not isinstance(text, str):
            raise ValueError('invalid_upstream_response')
        try:
            payload = json.loads(text)
        except (TypeError, ValueError, UnicodeDecodeError):
            raise ValueError('invalid_upstream_response') from None
        if not isinstance(payload, dict) or payload.get('ok') is not True or not isinstance(payload.get('value'), dict):
            raise ValueError('invalid_upstream_response')
        return payload['value']

    def start(self):
        try:
            self.proc = subprocess.Popen([self.command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except OSError:
            raise ChannelUnavailable() from None
        threading.Thread(target=self._read, daemon=True).start()
        try:
            reply = self._call('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                              'clientInfo': {'name': 'portfolio-sync', 'version': '1'}},
                               deadline=KAZE_INIT_DEADLINE)
            if not isinstance(reply.get('result'), dict):
                raise ChannelUnavailable()
            self._notify('notifications/initialized')
            self._js(KAZE_OPEN_JS, deadline=KAZE_INIT_DEADLINE)
        except (TimeoutError, ValueError, ChannelUnavailable):
            self.close()
            raise ChannelUnavailable() from None
        self.workdir = Path(tempfile.mkdtemp(prefix='portfolio-kaze-'))
        return self

    def _fetch_once(self, code):
        value = self._js(code, deadline=KAZE_FETCH_DEADLINE)
        status, sha, size = value.get('status'), value.get('sha'), value.get('bytes')
        if not isinstance(status, int) or not isinstance(sha, str) or not isinstance(size, int):
            raise ValueError('invalid_upstream_response')
        if self.workdir is None:
            raise ChannelUnavailable()
        body_path = self.workdir / 'body.json'
        try:
            body = body_path.read_bytes()
        except OSError:
            raise ValueError('invalid_upstream_response') from None
        body_path.unlink(missing_ok=True)
        if len(body) != size or hashlib.sha256(body).hexdigest() != sha:
            raise ValueError('invalid_upstream_response')
        try:
            return status, body.decode('utf-8')
        except UnicodeDecodeError:
            raise ValueError('invalid_upstream_response') from None

    def fetch(self, kind, account, page):
        # Site pitfall: WAF 403 and inner account-list failures are transient; short bounded backoff.
        argument = json.dumps({'kind': kind, 'account': int(account), 'page': int(page), 'dir': str(self.workdir)})
        code = KAZE_FETCH_JS.replace('__ARG__', argument)
        for attempt in range(3):
            if attempt:
                time.sleep(2 * attempt)
            try:
                status, body = self._fetch_once(code)
            except ValueError:
                if attempt == 2:
                    raise
                continue
            except TimeoutError:
                self.close()
                raise ValueError('upstream_timeout') from None
            if attempt < 2 and (status == 403 or 'Nginx forbidden' in body or '请求失败，请稍后重试' in body):
                continue
            return status, body
        raise ValueError('invalid_upstream_response')

    def close(self):
        proc = self.proc
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(ChannelUnavailable, TimeoutError, ValueError):
                self._call('tools/call', {'name': 'session_finish', 'arguments': {}}, deadline=15.0)
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self.workdir is not None:
            try:
                shutil.rmtree(self.workdir, ignore_errors=True)
            except OSError:
                self.workdir = None
                return
            self.workdir = None


def _shutdown_kaze_channel():
    global _KAZE_STATE
    if isinstance(_KAZE_STATE, KazeChannel):
        _KAZE_STATE.close()
    _KAZE_STATE = False


def _shutdown_mcp_channel():
    global _MCP_STATE
    channel = _MCP_STATE
    if channel is not None and channel is not False:
        channel.close()
    _MCP_STATE = False


def _shutdown_hub_channel():
    global _HUB_STATE
    channel = _HUB_STATE
    if channel is not None and channel is not False:
        channel.close()
    _HUB_STATE = False


def _hub_channel():
    global _HUB_STATE
    if _HUB_STATE is None:
        try:
            _HUB_STATE = _load_module('portfolio_hub').Channel(page_size=200)
        except (ImportError, AttributeError, OSError, ValueError):
            _HUB_STATE = False
    channel = _HUB_STATE
    return channel if channel is not False else None


def _mcp_channel():
    global _MCP_STATE
    if _MCP_STATE is None:
        try:
            module = _load_mcp()
            _MCP_STATE = module.Channel(page_size=200)
        except (ImportError, AttributeError, OSError, ValueError):
            # An unavailable ledger MCP module is a missing channel, never a run-ending error.
            _MCP_STATE = False
    channel = _MCP_STATE
    return channel if channel is not False else None


def _kaze_channel():
    global _KAZE_STATE
    if _KAZE_STATE is None:
        command = os.environ.get('PORTFOLIO_KAZE_MCP') or KAZE_MCP_DEFAULT
        try:
            _KAZE_STATE = KazeChannel(command).start()
            atexit.register(_shutdown_kaze_channel)
        except (ChannelUnavailable, OSError):
            _KAZE_STATE = False
    return _KAZE_STATE or None


class JsonNumber(str):
    """Keep a JSON number's original text distinct from a source string."""


def connect(path):
    path = Path(path).expanduser().absolute()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or stat.S_IMODE(path.parent.stat().st_mode) & 0o077:
        raise ValueError('database directory must be private (0700)')
    git = subprocess.run(['git', '-C', str(path.parent), 'rev-parse', '--is-inside-work-tree'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if git.returncode == 0:
        raise ValueError('database must be outside Git worktrees')
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode) or os.fstat(fd).st_mode & 0o077:
            raise ValueError('database file must be private (0600)')
    finally:
        os.close(fd)
    db = sqlite3.connect(path)
    try:
        db.executescript('''
    CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, fetched_at TEXT NOT NULL, status TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS staged(run_id INTEGER NOT NULL, kind TEXT NOT NULL, account TEXT, payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS imported(hash TEXT PRIMARY KEY, source TEXT NOT NULL, date TEXT NOT NULL, account TEXT NOT NULL, payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS observed_snapshots(run_id INTEGER NOT NULL, account TEXT NOT NULL, date TEXT NOT NULL, source_time TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(run_id, account));
    CREATE TABLE IF NOT EXISTS observed_trades(account TEXT NOT NULL, history_id TEXT NOT NULL, date TEXT NOT NULL, payload TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY(account, history_id));
    CREATE TABLE IF NOT EXISTS trade_conflicts(account TEXT NOT NULL, history_id TEXT NOT NULL, date TEXT NOT NULL, payload TEXT NOT NULL, fetched_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS publication_outbox(seq INTEGER PRIMARY KEY AUTOINCREMENT, record TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS snapshot_publication(account TEXT NOT NULL, source_time TEXT NOT NULL, revision INTEGER NOT NULL, content_hash TEXT NOT NULL, PRIMARY KEY(account, source_time));
    CREATE TABLE IF NOT EXISTS trade_publication(account TEXT NOT NULL, history_id TEXT NOT NULL, PRIMARY KEY(account, history_id));
    CREATE TABLE IF NOT EXISTS mcp_identity_map(account TEXT NOT NULL, identity TEXT NOT NULL, signature TEXT NOT NULL, fetched_at TEXT NOT NULL, PRIMARY KEY(account, identity));
    ''')
    except sqlite3.Error:
        db.close()
        raise
    return db


def opencli_failure(proc):
    try:
        code = json.loads(proc.stdout)['error']['code']
    except (ValueError, KeyError, TypeError):
        code = None
    return (OPENCLI_REASONS.get(code) if isinstance(code, str) else None) or EXIT_REASONS.get(proc.returncode, 'adapter_failed')


def _ledger_ex_data(status, body):
    """Validate one raw ledger response; numeric text stays intact for evidence hashes."""
    if status == 403 or 'UPSTREAM_BLOCK' in body:
        raise ValueError('upstream_blocked')
    if status != 200:
        raise ValueError('invalid_upstream_response')
    try:
        parsed = json.loads(body, parse_float=JsonNumber, parse_int=JsonNumber)
        if not isinstance(parsed, dict) or str(parsed.get('error_code', parsed.get('code', ''))) != '0':
            raise ValueError
        data = parsed['ex_data']
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise ValueError('invalid_upstream_response') from None


def fetch_raw_opencli(kind, account=0, page=1):
    try:
        proc = subprocess.run(['opencli', 'tzzb-raw', 'read', '--kind', kind,
                               '--account', str(account), '--page', str(page), '--format', 'json'],
                              capture_output=True, timeout=90)
    except FileNotFoundError:
        raise ValueError('adapter_missing') from None
    except subprocess.TimeoutExpired:
        raise ValueError('upstream_timeout') from None
    if proc.returncode:
        raise ValueError(opencli_failure(proc))
    try:
        envelope = json.loads(proc.stdout)
        result = envelope['data']
        if envelope.get('ok') is not True or not isinstance(result['status'], int) or not isinstance(result['body'], str):
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise ValueError('invalid_upstream_response') from None
    return _ledger_ex_data(result['status'], result['body'])


def fetch_raw(kind, account=0, page=1):
    global FETCH_CHANNEL
    if FETCH_SOURCE in ('auto', 'hub'):
        channel = _hub_channel()
        if channel is not None:
            FETCH_CHANNEL = 'hub'
            try:
                data = channel.fetch(kind, account, page)
            except ValueError:
                # A dead hub before it served anything is a missing channel, never a half-run.
                if channel.served:
                    raise
                _shutdown_hub_channel()
            else:
                channel.served = True
                return data
        elif FETCH_SOURCE == 'hub':
            raise ValueError('hub_unavailable')
    if FETCH_SOURCE in ('auto', 'mcp'):
        channel = _mcp_channel()
        if channel is not None:
            FETCH_CHANNEL = 'mcp'
            try:
                data = channel.fetch(kind, account, page)
            except ValueError:
                # Only a first-fetch failure may leave MCP; a mid-run failure stays fail-closed.
                if channel.served:
                    raise
                _shutdown_mcp_channel()
            else:
                channel.served = True
                return data
        elif FETCH_SOURCE == 'mcp':
            raise ValueError('mcp_unavailable')
    if FETCH_SOURCE in ('auto', 'kaze'):
        channel = _kaze_channel()
        if channel is not None:
            FETCH_CHANNEL = 'kaze'
            try:
                status, body = channel.fetch(kind, account, page)
                data = _ledger_ex_data(status, body)
            except ChannelUnavailable:
                if channel.served:
                    raise ValueError('browser_unavailable') from None
                data = None
            except ValueError:
                if channel.served:
                    raise
                data = None
            else:
                channel.served = True
                return data
            # Only a first-fetch failure may switch channels: no run mixes two browser profiles.
            _shutdown_kaze_channel()
    if FETCH_SOURCE == 'opencli':
        FETCH_CHANNEL = 'opencli'
        return fetch_raw_opencli(kind, account=account, page=page)
    FETCH_CHANNEL = 'opencli'
    return fetch_raw_opencli(kind, account=account, page=page)


def scalar_fields(row, mapping):
    if not isinstance(row, dict):
        raise ValueError('invalid_upstream_response')
    return {target: row[source] for source, target in mapping.items()
            if source in row and (row[source] is None or isinstance(row[source], str))}


def parse_time(value):
    try:
        if not isinstance(value, str):
            return None
        if value.isascii() and value.isdigit() and len(value) in (10, 13):
            number = int(value)
            milliseconds = number if len(value) == 13 else number * 1000
            return dt.datetime.fromtimestamp(milliseconds // 1000, dt.UTC) + dt.timedelta(milliseconds=milliseconds % 1000)
        parsed = dt.datetime.fromisoformat(value)
        return parsed.astimezone(dt.UTC) if parsed.utcoffset() is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def imported_payload(payload):
    try:
        item = json.loads(payload)
    except (TypeError, ValueError):
        raise ValueError('stored snapshot invalid') from None
    if not isinstance(item, dict):
        raise ValueError('stored snapshot invalid')
    if item.get('import_version') != 2 and item.get('provenance') == 'observed':
        item.update(provenance='unknown', verification_status='unconfirmed', date_confirmed=False, completeness='unverified')
    return item


def import_snapshot(source, content):
    try:
        raw = json.loads(content, parse_float=JsonNumber, parse_int=JsonNumber)
    except (TypeError, ValueError):
        raise ValueError('unsupported holdings format') from None
    if not isinstance(raw, dict):
        raise ValueError('unsupported holdings format')
    date_value = raw.get('date', raw.get('snapshot_date'))
    if type(date_value) is not str:
        raise ValueError('unsupported holdings format')
    date = dt.date.fromisoformat(date_value).isoformat()
    account = raw.get('account')
    account = account if isinstance(account, dict) else {}
    account_id = account.get('account_id', raw.get('account_id'))
    positions = raw.get('positions', raw.get('holdings'))
    if type(account_id) is not str or not account_id or not isinstance(positions, list):
        raise ValueError('unsupported holdings format')
    if any(not isinstance(row, dict) or type(row.get('code')) is not str or not row['code'] for row in positions):
        raise ValueError('unsupported holdings format')
    account_summary = account.get('summary')
    if not isinstance(account_summary, dict):
        account_summary = account
    update_values = [raw[key] for key in ('account_updated_at', 'account_updated_at_raw') if raw.get(key) is not None]
    update_times = [parse_time(value) for value in update_values]
    query_time = parse_time(raw.get('query_time'))
    update_time = update_times[0] if update_times and all(t is not None and t == update_times[0] for t in update_times) else None
    evidence = {
        'source': type(raw.get('source')) is str and bool(raw['source'].strip()),
        'query_time': query_time is not None,
        'account_updated_at': update_time is not None and update_time.astimezone(SHANGHAI).date().isoformat() == date,
        'snapshot_date_confirmed': raw.get('snapshot_date_confirmed') is True,
        'explicit_observed': raw.get('provenance') == 'observed',
    }
    markers = [raw.get('provenance'), raw.get('snapshot_date_status')]
    markers.extend(row.get('quantity_source') for row in positions)
    reconstructed = raw.get('positions_are_calculated') is True or any(
        isinstance(value, str) and ('reconstruct' in value.lower() or 'calculat' in value.lower() or '重建' in value or '推算' in value)
        for value in markers)
    # A historical export cannot independently prove that its positions are raw observations.
    provenance = 'reconstructed' if reconstructed else 'unknown'
    snapshot = {
        'date': date,
        'import_version': 2,
        'source_time': update_time.isoformat() if update_time else None,
        'account_id': account_id,
        'provenance': provenance,
        'verification_status': 'unconfirmed',
        'date_confirmed': False,
        'completeness': 'unverified',
        'source_evidence': evidence,
        'account': {k: v for k, v in account_summary.items() if k in HISTORICAL_ACCOUNT_FIELDS and (v is None or isinstance(v, str))},
        'positions': [{k: v for k, v in row.items() if k in HISTORICAL_POSITION_FIELDS and k not in {'account_id', 'account_name', 'account_type'} and (v is None or isinstance(v, str))} for row in positions],
        'source_sha256': hashlib.sha256(content).hexdigest(),
        'source_path': str(source),
    }
    return snapshot


def unsigned_integer(value):
    if not isinstance(value, str) or not value.isascii() or not value.isdigit():
        raise ValueError('invalid_upstream_metadata')
    return int(value)


def publication_numbers(row, fields):
    result = dict(row)
    for field in fields:
        value = result.get(field)
        if value is None:
            continue
        try:
            number = Decimal(value)
            if not number.is_finite() or number.adjusted() > 100 or number.adjusted() < -100:
                raise ValueError
            result[field] = format(number, 'f')
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError('publication_numeric_invalid') from None
    return result


def without_entry_time(payload):
    """entry_time is collected separately, so its presence must not decide equality."""
    return {key: value for key, value in payload.items() if key != 'entry_time'}


def bind_account(db, accounts):
    db.execute('CREATE TABLE IF NOT EXISTS publication_account (singleton INTEGER PRIMARY KEY CHECK(singleton=1), account TEXT NOT NULL)')
    existing = {row[0] for row in db.execute("SELECT DISTINCT json_extract(record, '$.account_id') FROM publication_outbox")}
    bound = db.execute('SELECT account FROM publication_account WHERE singleton=1').fetchone()
    if bound:
        existing.add(bound[0])
    if len(existing | set(accounts)) != 1 or None in existing:
        raise ValueError('publication_account_mismatch')
    db.execute('INSERT OR IGNORE INTO publication_account VALUES (1,?)', (next(iter(accounts)),))


def account_identity(kind, row):
    fields = ('manual_id', 'manualid') if kind == 'manual' else ('fund_key', 'fundid', 'custid', 'manual_id')
    value = next((row[k] for k in fields if row.get(k) is not None and row[k] != ''), None)
    if type(value) is JsonNumber:
        value = str(value) if re.fullmatch(r'(?:0|[1-9][0-9]{0,15})', value) and int(value) <= 9007199254740991 else None
    elif type(value) is int and 0 <= value <= 9007199254740991:
        value = str(value)
    return value if type(value) is str and re.fullmatch(r'[A-Za-z0-9_.-]+', value) else None


def canonical_number(value):
    """Channel-independent numeric identity: 83.35 and 83.3500 are the same fill."""
    if not isinstance(value, str):
        return None
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        return None
    return str(number.normalize()) if number.is_finite() else None


def execution_content_key(item):
    """The business content that identifies one fill across collection channels."""
    if not isinstance(item, dict):
        return None
    labels = [item.get(field) for field in ('date', 'code', 'side')]
    if any(not isinstance(value, str) or not value for value in labels):
        return None
    numbers = [canonical_number(item.get(field)) for field in ('quantity', 'price', 'amount')]
    if any(value is None for value in numbers):
        return None
    return json.dumps([*labels, *numbers], ensure_ascii=False, separators=(',', ':'))


def execution_groups(db, account, date, cache):
    """Stored identities per business content for one account-day, in a stable order.

    Legacy (upstream-ID) identities sort first, then MCP-minted ones by their ordinal, so a fill's
    position in its content group decides its identity and re-collecting never re-publishes it.
    """
    if (account, date) not in cache:
        rows = db.execute('SELECT history_id,payload FROM observed_trades WHERE account=? AND date=?',
                          (account, date)).fetchall()
        grouped = {}
        for history_id, payload in rows:
            try:
                key = execution_content_key(json.loads(payload))
            except (ValueError, TypeError):
                continue
            if key is not None:
                grouped.setdefault(key, []).append(history_id)
        for key, members in grouped.items():
            legacy = sorted(value for value in members if not value.startswith(MCP_IDENTITY))
            minted = sorted((value for value in members if value.startswith(MCP_IDENTITY)), key=mcp_ordinal)
            grouped[key] = [*legacy, *minted]
        cache[(account, date)] = grouped
    return cache[(account, date)]


def mcp_ordinal(identity):
    parts = identity.split(':')
    return int(parts[1]) if len(parts) > 2 and parts[1].isdigit() else 0


def adopt_identity(db, account, item, cache, seen):
    """Give an ID-less MCP fill the identity its content group already holds, or mint the next one."""
    key = execution_content_key(item)
    if key is None:
        raise ValueError('invalid_upstream_response')
    members = execution_groups(db, account, item['date'], cache).get(key, [])
    position = seen.get((account, key), 0)
    seen[(account, key)] = position + 1
    if position < len(members):
        return members[position], key
    return MCP_IDENTITY + str(position) + ':' + hashlib.sha256(
        json.dumps([account, key, position]).encode()).hexdigest(), key


def prior_complete_snapshot(db, account, date):
    try:
        rows = db.execute(
            'SELECT payload FROM observed_snapshots WHERE account=? AND date<? ORDER BY date DESC, run_id DESC',
            (account, date)).fetchall()
    except sqlite3.Error:
        return None
    for (payload,) in rows:
        try:
            item = json.loads(payload)
            if (isinstance(item, dict) and item.get('provenance') == 'observed'
                    and item.get('date_confirmed') is True and item.get('completeness') == 'complete'
                    and item.get('reconciliation') not in ('failed', 'unknown')):
                return item
        except (ValueError, TypeError, AttributeError):
            continue
    return None


def rolled_forward_quantities(positions, fills):
    try:
        expected = {row['code']: Decimal(row['quantity']) for row in positions}
        for item in fills:
            code, quantity, side = item.get('code'), canonical_number(item.get('quantity')), item.get('side')
            if not isinstance(code, str) or quantity is None or side not in ('买入', '卖出', 'buy', 'sell'):
                return None
            delta = Decimal(quantity)
            expected[code] = expected.get(code, Decimal(0)) + (delta if side in ('买入', 'buy') else -delta)
        return expected
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return None


def reconcile_same_day_trades(db, account, snapshot, trades):
    """Check weak-timestamp holdings against the prior snapshot plus intervening fills."""
    daily = [item for (owner, _), (item, _) in trades.items()
             if owner == account and item.get('date') == snapshot['date']]
    if not daily:
        return None
    prior = prior_complete_snapshot(db, account, snapshot['date'])
    if prior is None or not isinstance(prior.get('date'), str):
        return 'unknown'
    try:
        if (dt.date.fromisoformat(snapshot['date']) - dt.date.fromisoformat(prior['date'])).days > 30:
            return 'unknown'
    except ValueError:
        return 'unknown'
    fills = [item for (owner, _), (item, _) in trades.items()
             if owner == account and prior['date'] < item.get('date', '') <= snapshot['date']]
    expected = rolled_forward_quantities(prior.get('positions'), fills)
    try:
        observed = {row['code']: Decimal(row['quantity']) for row in snapshot['positions']}
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return 'unknown'
    if expected is None:
        return 'unknown'
    return 'passed' if all(expected.get(code, Decimal(0)) == observed.get(code, Decimal(0))
                           for code in expected.keys() | observed.keys()) else 'failed'


def stage_pending_unreconciled_snapshots(db, run, snapshot):
    has_sync_state = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='portfolio_sync_state'").fetchone()
    cursor_row = db.execute('SELECT cursor FROM portfolio_sync_state WHERE singleton=1').fetchone() if has_sync_state else None
    cursor = cursor_row[0] if cursor_row else 0
    rows = db.execute('SELECT seq,record FROM publication_outbox WHERE seq>? ORDER BY seq', (cursor,)).fetchall()
    for seq, raw in rows:
        try:
            record = json.loads(raw)
            source_time = parse_time(record.get('source_time')) if isinstance(record, dict) else None
            same_day = source_time is not None and source_time.astimezone(SHANGHAI).date().isoformat() == snapshot['date']
            if (not isinstance(record, dict) or record.get('kind') != 'snapshot'
                    or record.get('account_id') != snapshot['account_id'] or not same_day):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        db.execute('INSERT INTO staged VALUES (?,?,?,?)',
                   (run, 'snapshot_unreconciled', snapshot['account_id'], raw))
        db.execute('DELETE FROM publication_outbox WHERE seq=?', (seq,))
        db.execute('DELETE FROM snapshot_publication WHERE account=? AND source_time=?',
                   (snapshot['account_id'], record['source_time']))


def empty_position_diagnostic(db, account, today, trades):
    """Return private per-code differences for an empty MCP snapshot."""
    prior = prior_complete_snapshot(db, account, today)
    if prior is None:
        return {'baseline': 'unavailable', 'differences': []}
    if (dt.date.fromisoformat(today) - dt.date.fromisoformat(prior['date'])).days > 30:
        return {'baseline': 'available', 'baseline_date': prior['date'],
                'differences': [{'reason': 'baseline_outside_trade_window'}]}
    positions = prior.get('positions', [])
    fills = [item for (owner, _), (item, _) in trades.items()
             if owner == account and prior['date'] < item.get('date', '') <= today]
    expected = rolled_forward_quantities(positions, fills)
    if expected is None:
        return {'baseline': 'available', 'differences': [{'reason': 'unusable_trade_data'}]}
    sold_today = {item.get('code') for item in fills
                  if item.get('date') == today and item.get('side') in ('卖出', 'sell')
                  and Decimal(item['quantity']) > 0}
    differences = [{'code': code, 'expected_quantity': str(quantity),
                    'sold_today': code in sold_today}
                   for code, quantity in sorted(expected.items())
                   if quantity != 0 or (any(row.get('code') == code and Decimal(row['quantity']) > 0
                                            for row in positions) and code not in sold_today)]
    return {'baseline': 'available', 'baseline_date': prior['date'], 'differences': differences}


# Weekday 09:30 Shanghai opens the new expected snapshot day; holidays are not modelled.
STALE_DAY_START = dt.time(9, 30)


def stale_upstream_cache(source_time, now):
    local = now.astimezone(SHANGHAI)
    expected = local.date()
    if local.time() < STALE_DAY_START:
        expected -= dt.timedelta(days=1)
    while expected.weekday() >= 5:
        expected -= dt.timedelta(days=1)
    return source_time.astimezone(SHANGHAI).date() < expected


def collect(db, selected_account=None):  # pyright: ignore[reportGeneralTypeIssues]
    global FETCH_CHANNEL
    FETCH_CHANNEL = None
    fetched = dt.datetime.now(dt.UTC).isoformat()
    staged = []
    reason = 'upstream_completeness_unproven'
    snapshots = []
    trades = {}
    conflicts = 0
    unreconciled_snapshots = 0
    warnings = set()
    adoption = {}
    groups = {}
    seen_fills = {}
    try:
        account_data = fetch_raw('accounts')
        accounts = []
        account_index = 0
        for kind in ('manual', 'common', 'rzrq', 'fund'):
            rows = account_data.get(kind)
            if not isinstance(rows, list):
                raise ValueError('account_list_unproven')
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError('invalid_upstream_response')
                ident = account_identity(kind, row)
                index = account_index
                account_index += 1
                if selected_account is not None and ident != selected_account:
                    continue
                if type(ident) is not str or not ident.strip() or ident != ident.strip():
                    raise ValueError('ambiguous_accounts')
                accounts.append((index, ident, row.get('upload_time'), row))
        if not accounts:
            raise ValueError('account_not_found' if selected_account is not None else 'account_list_empty_unconfirmed')
        if len({account for _, account, _, _ in accounts}) != len(accounts):
            raise ValueError('ambiguous_accounts')
        position_map = {'code':'code', 'name':'name', 'market':'market', 'count':'quantity', 'price':'price', 'cost':'cost', 'value':'value'}
        trade_map = {'history_id':'history_id', 'trans_no':'trans_no', 'oid':'oid', 'vid':'vid', 'code':'code', 'name':'name', 'market_code':'market', 'op_name':'side', 'entry_date':'date', 'entry_time':'entry_time', 'entry_price':'price', 'entry_cost':'cost', 'entry_count':'quantity', 'entry_money':'amount', 'transfer_fee':'transfer_fee', 'commission':'commission', 'fee_total':'fee_total'}
        for index, account, account_upload, account_row in accounts:
            position_data = fetch_raw('positions', index)
            position_upload = position_data.get('upload_time')
            try:
                timestamp = unsigned_integer(account_upload)
                if len(account_upload) not in (10, 13) or timestamp != unsigned_integer(position_upload):
                    raise ValueError
                milliseconds = timestamp if len(account_upload) == 13 else timestamp * 1000
                source_time = dt.datetime.fromtimestamp(milliseconds // 1000, dt.UTC) + dt.timedelta(milliseconds=milliseconds % 1000)
                if source_time > dt.datetime.now(dt.UTC):
                    raise ValueError
            except (ValueError, OverflowError, OSError):
                raise ValueError('position_upload_time_invalid_or_mismatch') from None
            positions = position_data.get('position')
            if not isinstance(positions, list) or (not positions and FETCH_CHANNEL not in IDLESS_CHANNELS):
                raise ValueError('position_list_empty_or_unproven')
            normalized_positions = []
            codes = set()
            for row in positions:
                if not isinstance(row, dict) or type(row.get('code')) is not str or not re.fullmatch(r'[0-9]{6}', row['code']) or row['code'] in codes:
                    raise ValueError('invalid_or_duplicate_position_code')
                quantity = row.get('count')
                try:
                    if not isinstance(quantity, str) or not Decimal(quantity).is_finite() or Decimal(quantity) < 0:
                        raise ValueError
                except (InvalidOperation, ValueError):
                    raise ValueError('position_quantity_invalid') from None
                codes.add(row['code'])
                if Decimal(quantity) == 0:
                    continue
                normalized_positions.append(publication_numbers(scalar_fields(row, position_map), ('quantity', 'price', 'cost', 'value')))
                staged.append(('positions', account, normalized_positions[-1]))
            snapshots.append({'account_id': account, 'date': source_time.astimezone(dt.timezone(dt.timedelta(hours=8))).date().isoformat(),
                              'source_time': source_time.isoformat(), 'fetched_at': fetched,
                              'provenance': 'observed', 'verification_status': 'observed', 'date_confirmed': True,
                              'completeness': 'complete', 'source_consistency': 'best_effort', 'source_atomicity': 'unknown',
                              'account': scalar_fields(account_row, {'name': 'name', 'type': 'type'}),
                              'positions': normalized_positions})
            snapshot = snapshots[-1]
            staged.append(('snapshot', account, snapshot))
            if position_data.get('position_timestamp_proven') is False:
                # MCP carries no independent position timestamp; keep that local, never published.
                snapshot['position_timestamp_proven'] = False
                snapshot['last_sync_time'] = account_row.get('last_sync_time')
                if stale_upstream_cache(source_time, dt.datetime.now(dt.UTC)):
                    snapshot['warnings'] = ['stale_upstream_cache']
                    warnings.add('stale_upstream_cache')
            pagination = None
            identity_mode = None
            metadata_present = None
            for page in range(1, MAX_TRADE_PAGES + 1):
                trade_data = fetch_raw('trades', index, page)
                rows = trade_data.get('list')
                if not isinstance(rows, list) or len(rows) > 200:
                    raise ValueError('trade_list_unproven')
                fields = ('total', 'page', 'max_page', 'count')
                has_metadata = any(key in trade_data for key in fields)
                if metadata_present is not None and has_metadata != metadata_present:
                    raise ValueError('trade_pagination_invalid')
                metadata_present = has_metadata
                if not has_metadata:
                    raise ValueError('trade_pagination_invalid')
                if has_metadata:
                    if not all(key in trade_data for key in fields):
                        raise ValueError('trade_pagination_invalid')
                    total, reported_page, max_page, count = (unsigned_integer(trade_data[key]) for key in fields)
                    expected_pages = max(1, (total + count - 1) // count) if count else 0
                    if (count != 200 or reported_page != page or max_page != expected_pages
                            or page > max_page or len(rows) != min(count, max(0, total - (page - 1) * count))
                            or (pagination is not None and pagination != (total, max_page, count))):
                        raise ValueError('trade_pagination_invalid')
                    pagination = (total, max_page, count)
                    if max_page > MAX_TRADE_PAGES:
                        raise ValueError('page_limit_exceeded')
                for row in rows:
                    item = publication_numbers(scalar_fields(row, trade_map), ('quantity', 'price', 'cost', 'amount', 'transfer_fee', 'commission', 'fee_total'))
                    def valid_id(value):
                        return (type(value) is str or (type(value) is JsonNumber and value.isascii() and value.isdigit())) and bool(value.strip()) and value == value.strip()
                    if FETCH_CHANNEL in IDLESS_CHANNELS:
                        # MCP fills arrive without an upstream ID: adopt the stored identity for this position.
                        ident, content_key = adopt_identity(db, account, item, groups, seen_fills)
                        adoption[(account, ident)] = not ident.startswith(MCP_IDENTITY)
                    else:
                        pair_mode = 'oid' in row or 'vid' in row
                        if identity_mode is not None and pair_mode != identity_mode:
                            raise ValueError('trade_identity_mixed')
                        identity_mode = pair_mode
                        if pair_mode:
                            if not valid_id(item.get('oid')) or not valid_id(item.get('vid')):
                                raise ValueError('trade_id_invalid')
                            # shortcut: source pair stability is unproven; upgrade when the provider guarantees an execution ID.
                            ident = 'oid_vid:' + hashlib.sha256(json.dumps([item['oid'], item['vid']], ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()
                        else:
                            ident = item.get('history_id')
                            if not valid_id(ident):
                                raise ValueError('trade_id_invalid')
                    date = item.get('date')
                    if type(date) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
                        raise ValueError('trade_date_invalid')
                    try:
                        if dt.date.fromisoformat(date) > dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date():
                            raise ValueError
                    except ValueError:
                        raise ValueError('trade_date_invalid') from None
                    if type(item.get('code')) is not str or not re.fullmatch(r'[0-9]{6}', item['code']):
                        raise ValueError('trade_code_invalid')
                    entry_time = row.get('entry_time')
                    if entry_time is not None and (type(entry_time) is not str or not (entry_time == '' or re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]', entry_time))):
                        raise ValueError('trade_time_invalid')
                    if not entry_time:
                        # No 时分秒 upstream: publish Beijing midnight and keep the trade payload free of entry_time.
                        item.pop('entry_time', None)
                    source_time = date + 'T' + (entry_time or '00:00:00') + '+08:00'
                    key = (account, ident)
                    if key in trades:
                        raise ValueError('trade_id_duplicate')
                    trades[key] = (item, source_time)
                    staged.append(('trades', account, item))
                if (pagination is not None and page == pagination[1]) or (pagination is None and len(rows) < 200):
                    break
            else:
                raise ValueError('page_limit_exceeded')
            if snapshot.get('position_timestamp_proven') is False:
                if not normalized_positions:
                    today = dt.datetime.now(SHANGHAI).date().isoformat()
                    diagnostic = empty_position_diagnostic(db, account, today, trades)
                    snapshot['baseline_check'] = diagnostic['baseline']
                    staged.append(('empty_position_diagnostic', account, diagnostic))
                    if diagnostic['differences']:
                        raise ValueError('mcp_upstream_inconsistent')
                reconciliation = (None if not normalized_positions and snapshot.get('baseline_check') == 'unavailable'
                                  else reconcile_same_day_trades(db, account, snapshot, trades))
                if reconciliation is not None:
                    snapshot['reconciliation'] = reconciliation
                    if reconciliation != 'passed':
                        snapshot['completeness'] = 'unverified'
                        unreconciled_snapshots += 1
        final_accounts = fetch_raw('accounts')
        if selected_account is None:
            unchanged = final_accounts == account_data
        else:
            def flattened(data):
                if not isinstance(data, dict) or any(not isinstance(data.get(k), list) for k in ('manual', 'common', 'rzrq', 'fund')):
                    raise ValueError('account_list_changed')
                return [(kind, row) for kind in ('manual', 'common', 'rzrq', 'fund') for row in data[kind]]
            before, after = flattened(account_data), flattened(final_accounts)
            index = accounts[0][0]
            unchanged = len(after) > index and before[index] == after[index]
            # Duplicate selected identities or a changed selected index make the adapter ambiguous.
            def identity(kind, row):
                if not isinstance(row, dict):
                    return None
                return account_identity(kind, row)
            unchanged = unchanged and sum(identity(kind, row) == selected_account for kind, row in after) == 1
        if not unchanged:
            raise ValueError('account_list_changed')
    except subprocess.TimeoutExpired:
        reason = 'upstream_timeout'
    except OSError:
        reason = 'adapter_failed'
    except ValueError as exc:
        reason = str(exc)
    if reason == 'upstream_completeness_unproven':
        try:
            db.execute('BEGIN IMMEDIATE')
            with db:
                bind_account(db, [snapshot['account_id'] for snapshot in snapshots])
                for (account, _), (item, _) in trades.items():
                    history = item.get('history_id')
                    if 'oid' in item:
                        if history is None:
                            legacy = db.execute("SELECT 1 FROM observed_trades WHERE account=? AND json_type(payload, '$.oid') IS NULL LIMIT 1", (account,)).fetchone()
                        else:
                            legacy = db.execute('SELECT 1 FROM observed_trades WHERE account=? AND history_id=?', (account, history)).fetchone()
                        if legacy:
                            raise ValueError('trade_identity_migration_required')
                    elif db.execute("SELECT 1 FROM observed_trades WHERE account=? AND json_type(payload, '$.oid') IS NOT NULL AND (json_extract(payload, '$.history_id')=? OR json_extract(payload, '$.history_id') IS NULL)", (account, history)).fetchone():
                        # Upstream dropped the order pair for a trade already stored under oid_vid; never publish it twice.
                        raise ValueError('trade_identity_migration_required')
                run = db.execute('INSERT INTO runs(fetched_at,status) VALUES (?,?)', (fetched, 'complete')).lastrowid
                for snapshot in snapshots:
                    payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
                    db.execute('INSERT INTO observed_snapshots VALUES (?,?,?,?,?)', (run, snapshot['account_id'], snapshot['date'], snapshot['source_time'], payload))
                    if snapshot['completeness'] != 'complete':
                        stage_pending_unreconciled_snapshots(db, run, snapshot)
                        continue
                    positions = [{('market_value' if k == 'value' else k): v for k, v in row.items()
                                  if k in ('code', 'quantity', 'cost', 'price', 'value')} for row in snapshot['positions']]
                    content = json.dumps(positions, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                    digest = hashlib.sha256(content.encode()).hexdigest()
                    old = db.execute('SELECT revision,content_hash FROM snapshot_publication WHERE account=? AND source_time=?', (snapshot['account_id'], snapshot['source_time'])).fetchone()
                    if old is None or old[1] != digest:
                        revision = old[0] + 1 if old else 1
                        record = {'kind': 'snapshot', 'account_id': snapshot['account_id'], 'source_id': snapshot['source_time'],
                                  'revision': revision, 'source_time': snapshot['source_time'], 'fetched_at': fetched,
                                  'proof': {'evidence_sha256': hashlib.sha256(payload.encode()).hexdigest(), 'provenance': 'observed',
                                            'date_confirmed': True, 'complete': True,
                                            'source_consistency': 'best_effort'}, 'positions': positions,
                                  **({'reconciliation': snapshot['reconciliation']} if 'reconciliation' in snapshot else {})}
                        db.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record, ensure_ascii=False, sort_keys=True),))
                        db.execute('INSERT INTO snapshot_publication VALUES (?,?,?,?) ON CONFLICT(account,source_time) DO UPDATE SET revision=excluded.revision,content_hash=excluded.content_hash', (snapshot['account_id'], snapshot['source_time'], revision, digest))
                for (account, ident), (item, source_time) in trades.items():
                    payload = json.dumps(item, ensure_ascii=False, sort_keys=True)
                    if adoption.get((account, ident)):
                        # Adopted: the browser-era row and the event already queued under it stand as the record.
                        db.execute('INSERT OR REPLACE INTO mcp_identity_map VALUES (?,?,?,?)',
                                   (account, ident, execution_content_key(item) or '', fetched))
                        continue
                    if (account, ident) in adoption:
                        db.execute('INSERT OR REPLACE INTO mcp_identity_map VALUES (?,?,?,?)',
                                   (account, ident, execution_content_key(item) or '', fetched))
                    old = db.execute('SELECT payload, fetched_at FROM observed_trades WHERE account=? AND history_id=?', (account, ident)).fetchone()
                    if old is not None and old[0] != payload:
                        previous = json.loads(old[0])
                        if without_entry_time(previous) == without_entry_time(item):
                            # shortcut: refresh rows stored before entry_time was collected; drop once no stored payload lacks it.
                            if 'entry_time' in item:
                                # The queued event's evidence hash covers the old payload; keep that payload as evidence.
                                db.execute('INSERT INTO trade_conflicts VALUES (?,?,?,?,?)', (account, ident, previous['date'], old[0], old[1]))
                                conflicts += 1
                                db.execute('UPDATE observed_trades SET payload=?, fetched_at=? WHERE account=? AND history_id=?', (payload, fetched, account, ident))
                            # else: a transient omission must not erase the stored time or raise a conflict.
                        else:
                            db.execute('INSERT INTO trade_conflicts VALUES (?,?,?,?,?)', (account, ident, item['date'], payload, fetched))
                            conflicts += 1
                            continue
                    db.execute('INSERT OR IGNORE INTO observed_trades VALUES (?,?,?,?,?)', (account, ident, item['date'], payload, fetched))
                    inserted = db.execute('INSERT OR IGNORE INTO trade_publication VALUES (?,?)', (account, ident)).rowcount
                    if inserted:
                        execution = {('fees' if k == 'fee_total' else k): v for k, v in item.items()
                                     if k in ('code', 'quantity', 'price', 'amount', 'fee_total')}
                        side = {'买入': 'buy', '卖出': 'sell', 'buy': 'buy', 'sell': 'sell'}.get(item.get('side'))
                        if side:
                            execution['side'] = side
                        record = {'kind': 'execution', 'account_id': account, 'source_id': ident if ident.startswith('oid_vid:') and 'oid' in item else 'history:' + hashlib.sha256(ident.encode()).hexdigest(), 'revision': 1,
                                  'source_time': source_time, 'fetched_at': fetched,
                                  'proof': {'evidence_sha256': hashlib.sha256(payload.encode()).hexdigest(),
                                            'execution_identity': 'oid_vid_best_effort' if 'oid' in item else 'history_id_best_effort', 'complete': True,
                                            'source_consistency': 'best_effort'}, 'execution': execution}
                        db.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record, ensure_ascii=False, sort_keys=True),))
            result = {'status': 'complete', 'source_consistency': 'best_effort', 'source_atomicity': 'unknown', 'trade_conflicts': conflicts}
            if unreconciled_snapshots:
                result['unreconciled_snapshots'] = unreconciled_snapshots
            if FETCH_CHANNEL:
                result['channel'] = FETCH_CHANNEL
            if warnings:
                result['warnings'] = sorted(warnings)
            print(json.dumps(result))
            return 0
        except ValueError as exc:
            reason = str(exc)
    with db:
        run = db.execute('INSERT INTO runs(fetched_at,status) VALUES (?,?)', (fetched, reason)).lastrowid
        db.executemany('INSERT INTO staged VALUES (?,?,?,?)', [(run, kind, account, json.dumps(row, ensure_ascii=False)) for kind, account, row in staged])
    result = {'status': 'incomplete', 'reason': reason}
    if FETCH_CHANNEL:
        result['channel'] = FETCH_CHANNEL
    if warnings:
        result['warnings'] = sorted(warnings)
    print(json.dumps(result))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default=str(Path.home() / '.local/share/investrag-portfolio/portfolio.sqlite'))
    sub = parser.add_subparsers(dest='cmd', required=True)
    collector = sub.add_parser('collect')
    collector.add_argument('--account', help='select one account ID')
    collector.add_argument('--channel', choices=CHANNELS,
                           help='force one collection channel for this run')
    sub.add_parser('status')
    trades = sub.add_parser('trades')
    trades.add_argument('--account', required=True)
    trades.add_argument('--start', required=True, type=dt.date.fromisoformat)
    trades.add_argument('--end', required=True, type=dt.date.fromisoformat)
    latest = sub.add_parser('latest')
    latest.add_argument('--account')
    snapshots = sub.add_parser('snapshots')
    snapshots.add_argument('--date', required=True, type=dt.date.fromisoformat)
    snapshots.add_argument('--account')
    importer = sub.add_parser('import-holdings')
    importer.add_argument('source')
    importer.add_argument('--preview', action='store_true')
    importer.add_argument('--enqueue', action='store_true', help='explicitly enqueue unconfirmed history')
    args = parser.parse_args()
    if args.cmd == 'import-holdings' and args.preview and args.enqueue:
        parser.error('--preview and --enqueue are mutually exclusive')
    if args.cmd == 'trades' and args.start > args.end:
        parser.error('start must not be later than end')
    db = None
    try:
        os.umask(0o077)
        if getattr(args, 'channel', None) is not None:
            global FETCH_SOURCE
            FETCH_SOURCE = args.channel
        db = connect(args.db)
        if args.cmd == 'collect':
            return collect(db, args.account)
        if args.cmd == 'import-holdings':
            source = Path(args.source).expanduser().resolve(strict=True)
            content = source.read_bytes()
            snapshot = import_snapshot(source, content)
            if not args.preview:
                with db:
                    db.execute('INSERT OR IGNORE INTO imported VALUES (?,?,?,?,?)', (snapshot['source_sha256'], str(source), snapshot['date'], snapshot['account_id'], json.dumps(snapshot, ensure_ascii=False)))
                    if args.enqueue:
                        bind_account(db, [snapshot['account_id']])
                        positions = []
                        for row in snapshot['positions']:
                            if not re.fullmatch(r'[0-9]{6}', row['code']):
                                raise ValueError('invalid historical code')
                            projected = {('market_value' if k == 'value' else k): v for k, v in row.items() if k in ('code', 'quantity', 'cost', 'price', 'value')}
                            positions.append(publication_numbers(projected, ('quantity', 'cost', 'price', 'market_value')))
                        db.execute('CREATE TABLE IF NOT EXISTS imported_publication(hash TEXT PRIMARY KEY)')
                        if db.execute('INSERT OR IGNORE INTO imported_publication VALUES (?)', (snapshot['source_sha256'],)).rowcount:
                            record = {'kind': 'snapshot', 'account_id': snapshot['account_id'], 'source_id': 'import:' + snapshot['source_sha256'], 'revision': 1,
                                      'source_time': snapshot['date'] + 'T00:00:00+08:00', 'fetched_at': dt.datetime.now(dt.UTC).isoformat(),
                                      'proof': {'evidence_sha256': snapshot['source_sha256'], 'provenance': snapshot['provenance'], 'verification_status': 'unconfirmed', 'date_confirmed': False, 'complete': False}, 'positions': positions}
                            db.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record, ensure_ascii=False, sort_keys=True),))
            print(json.dumps({'status': 'preview' if args.preview else 'imported', 'date': snapshot['date'], 'provenance': snapshot['provenance'], 'verification_status': snapshot['verification_status'], 'date_confirmed': snapshot['date_confirmed'], 'completeness': snapshot['completeness'], 'source_evidence': snapshot['source_evidence'], 'position_count': len(snapshot['positions'])}))
            return 0
        if args.cmd == 'status':
            rows = db.execute('SELECT fetched_at,status FROM runs ORDER BY id DESC LIMIT 1').fetchall()
            result = {'last_run': dict(zip(('fetched_at', 'status'), rows[0], strict=True)) if rows else None}
        elif args.cmd == 'latest':
            rows = [(payload, True) for (payload,) in db.execute('SELECT payload FROM imported')]
            rows += [(payload, False) for (payload,) in db.execute('SELECT payload FROM observed_snapshots')]
            latest_by_account = {}
            for payload, imported in rows:
                item = imported_payload(payload) if imported else json.loads(payload)
                source_time = parse_time(item.get('source_time', item.get('observation_time')))
                if source_time is None or source_time.astimezone(SHANGHAI).date().isoformat() != item.get('date'):
                    continue
                if args.account is None or item['account_id'] == args.account:
                    fetched = parse_time(item.get('fetched_at')) or dt.datetime.min.replace(tzinfo=dt.UTC)
                    key = (source_time, fetched)
                    current = latest_by_account.get(item['account_id'])
                    if current is None or key > current[0]:
                        latest_by_account[item['account_id']] = (key, item)
            candidates = [item for _, item in latest_by_account.values()]
            items = [item for item in candidates if item.get('provenance') == 'observed'
                     and item.get('date_confirmed') is True and item.get('completeness') == 'complete']
            status = 'observed' if items else 'unverified' if candidates else 'no_observed_snapshot'
            result = {'snapshots': items, 'status': status}
        elif args.cmd == 'snapshots':
            rows = db.execute('SELECT payload FROM imported WHERE date=? AND (? IS NULL OR account=?) ORDER BY rowid', (args.date.isoformat(), args.account, args.account))
            items = [imported_payload(row[0]) for row in rows]
            rows = db.execute('SELECT payload FROM observed_snapshots WHERE date=? AND (? IS NULL OR account=?) ORDER BY source_time, run_id', (args.date.isoformat(), args.account, args.account))
            items.extend(json.loads(row[0]) for row in rows)
            states = {item.get('verification_status', 'unconfirmed') for item in items}
            status = ('unreconciled' if any(item.get('reconciliation') in ('failed', 'unknown') for item in items)
                      else 'observed' if states == {'observed'} else 'imported_unverified' if items
                      else 'no_confirmed_or_imported_snapshot')
            result = {'snapshots': items, 'status': status}
        else:
            rows = db.execute('SELECT fetched_at,payload FROM observed_trades WHERE account=? AND date BETWEEN ? AND ? ORDER BY date, history_id', (args.account, args.start.isoformat(), args.end.isoformat()))
            records = [{'fetched_at': fetched, 'verification': 'observed', 'source_consistency': 'best_effort', 'trade': json.loads(payload)} for fetched, payload in rows]
            conflicts = db.execute('SELECT COUNT(*) FROM trade_conflicts WHERE account=? AND date BETWEEN ? AND ?', (args.account, args.start.isoformat(), args.end.isoformat())).fetchone()[0]
            # Pagination is checked during collection, but date coverage is not persisted.
            result = {'trades': records, 'status': 'observed' if records else 'no_confirmed_or_imported_trades', 'coverage': 'unproven', 'conflicts': conflicts}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        print('collector error: check private database path and permissions', file=sys.stderr)
        return 1
    finally:
        if db is not None:
            db.close()


if __name__ == '__main__':
    sys.exit(main())
