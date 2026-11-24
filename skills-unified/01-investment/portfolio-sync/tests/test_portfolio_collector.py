import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'portfolio_collector.py'
# The default collection channel must never reach the real Kaze browser during tests.
os.environ['PORTFOLIO_KAZE_MCP'] = '/nonexistent-kaze-mcp-for-tests'
# Nor the real ledger MCP: an unreadable auth file makes the MCP channel unavailable by construction.
os.environ['PORTFOLIO_MCP_AUTH'] = '/nonexistent-mcp-auth-for-tests'
# Nor the real Magpie hub: an unreachable loopback port makes the hub channel unavailable by construction.
os.environ['PORTFOLIO_HUB_URL'] = 'http://127.0.0.1:9/mcp/magpie/hub/pi'

# Raw upstream bodies (as strings, so numeric lexemes survive unchanged).
KAZE_FIXTURES = {
    'accounts': '{"error_code":0,"ex_data":{"manual":[{"manual_id":"synthetic","upload_time":"1767225600"}],"common":[],"rzrq":[],"fund":[]}}',
    'positions': '{"error_code":0,"ex_data":{"upload_time":"1767225600","position":[{"code":"000001","count":"1","price":3.1400}]}}',
    'trades': '{"error_code":0,"ex_data":{"total":"1","page":"1","max_page":"1","count":"200","list":[{"history_id":"k1","oid":"o","vid":"v","entry_date":"2026-01-01","code":"000001","entry_price":2.00}]}}',
}

# Minimal MCP stdio server: answers initialize, opens a REPL session, and returns
# {status, bytes, sha} for each js call while writing the raw body to the private file.
FAKE_KAZE_MCP = r'''#!/usr/bin/env python3
import hashlib, json, os, re, sys

mode = os.environ.get('FAKE_KAZE_MODE', 'ok')
fixtures = json.loads(os.environ['FAKE_KAZE_FIXTURES'])

def reply(message, payload):
    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': payload}) + '\n')
    sys.stdout.flush()

fetches = 0
for line in sys.stdin:
    try:
        message = json.loads(line)
    except ValueError:
        continue
    method = message.get('method')
    if method == 'initialize':
        reply(message, {'protocolVersion': '2025-06-18', 'capabilities': {},
                        'serverInfo': {'name': 'fake-kaze', 'version': '0'}})
    elif method == 'notifications/initialized':
        continue
    elif method == 'tools/call':
        params = message['params']
        if params['name'] == 'session_finish':
            reply(message, {'content': [{'type': 'text', 'text': json.dumps({'ok': True, 'value': {'finished': True}})}], 'isError': False})
            continue
        code = params['arguments']['code']
        if 'tabs.new' in code:
            if mode == 'die_at_setup':
                sys.exit(0)
            value = {'opened': True}
        else:
            fetches += 1
            if mode == 'die_after_first' and fetches > 1:
                sys.exit(0)
            kind = re.search(r'"kind": "(\w+)"', code).group(1)
            directory = re.search(r'"dir": "([^"]+)"', code).group(1)
            body = fixtures[kind].encode()
            with open(directory + '/body.json', 'wb') as handle:
                handle.write(body)
            os.chmod(directory + '/body.json', 0o600)
            sha = hashlib.sha256(body).hexdigest()
            status = 200
            if mode == 'bad_sha' and fetches >= 2:
                sha = '0' * 64
            if mode == 'forbidden' and fetches >= 2:
                status = 403
            if mode == 'waf_forever' or (mode == 'waf_then_ok' and fetches == 1):
                status = 403
            value = {'status': status, 'bytes': len(body), 'sha': sha}
        reply(message, {'content': [{'type': 'text', 'text': json.dumps({'ok': True, 'value': value})}], 'isError': False})
'''


class CollectorTest(unittest.TestCase):
    def test_empty_diagnostic_reports_each_unexplained_position(self):
        spec = importlib.util.spec_from_file_location('collector_diagnostic', SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as root, contextlib.closing(module.connect(Path(root) / 'ledger.sqlite')) as db:
            prior = {'date': '2026-01-01', 'provenance': 'observed', 'date_confirmed': True,
                     'completeness': 'complete', 'positions': [{'code': '000001', 'quantity': '100'}]}
            db.execute('INSERT INTO observed_snapshots VALUES (?,?,?,?,?)',
                       (1, 'synthetic', prior['date'], '2026-01-01T00:00:00+08:00', json.dumps(prior)))
            result = module.empty_position_diagnostic(db, 'synthetic', '2026-01-02', {})
            self.assertEqual(result['differences'], [{'code': '000001', 'expected_quantity': '100', 'sold_today': False}])

    def kaze_env(self, root, mode='ok'):
        bridge = root / 'fake-kaze-mcp'
        bridge.write_text(FAKE_KAZE_MCP)
        bridge.chmod(0o700)
        return dict(os.environ, PORTFOLIO_KAZE_MCP=str(bridge), FAKE_KAZE_MODE=mode,
                    FAKE_KAZE_FIXTURES=json.dumps(KAZE_FIXTURES))

    def test_kaze_channel_collects_complete_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / 'private' / 'portfolio.sqlite'
            run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect'],
                                 env=self.kaze_env(root), capture_output=True, text=True)
            result = json.loads(run.stdout)
            self.assertEqual(result['status'], 'complete', run.stdout + run.stderr)
            self.assertEqual(result['channel'], 'kaze')
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 1)
                self.assertEqual(conn.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 2)
                snapshot = json.loads(conn.execute('SELECT payload FROM observed_snapshots').fetchone()[0])
                self.assertEqual(snapshot['positions'][0]['price'], '3.1400')
                trade = json.loads(conn.execute('SELECT payload FROM observed_trades').fetchone()[0])
                self.assertEqual(trade['price'], '2.00')

    def test_kaze_channel_fails_closed_on_corrupt_blocked_or_dead_channel(self):
        for mode, expected in [('bad_sha', 'invalid_upstream_response'),
                               ('forbidden', 'upstream_blocked'),
                               ('die_after_first', 'browser_unavailable')]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                db = root / 'private' / 'portfolio.sqlite'
                run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect'],
                                     env=self.kaze_env(root, mode), capture_output=True, text=True)
                self.assertNotEqual(run.returncode, 0)
                result = json.loads(run.stdout)
                self.assertEqual(result['reason'], expected)
                self.assertEqual(result['status'], 'incomplete')
                self.assertEqual(result['channel'], 'kaze')

    def test_kaze_channel_retries_transient_waf_block(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / 'private' / 'portfolio.sqlite'
            run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect'],
                                 env=self.kaze_env(root, 'waf_then_ok'), capture_output=True, text=True)
            result = json.loads(run.stdout)
            self.assertEqual(result['status'], 'complete', run.stdout + run.stderr)
            self.assertEqual(result['channel'], 'kaze')

    def test_first_failure_switches_channels_without_mixing_a_run(self):
        for mode in ('waf_forever', 'die_at_setup'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                fake = root / 'opencli'
                fake.write_text('''#!/usr/bin/env python3
import json, sys
args = sys.argv
kind = args[args.index('--kind') + 1]
fixtures = {
    'accounts': '{"error_code":0,"ex_data":{"manual":[{"manual_id":"synthetic","upload_time":"1767225600"}],"common":[],"rzrq":[],"fund":[]}}',
    'positions': '{"error_code":0,"ex_data":{"upload_time":"1767225600","position":[{"code":"000001","count":"1"}]}}',
    'trades': '{"error_code":0,"ex_data":{"total":"0","page":"1","max_page":"1","count":"200","list":[]}}',
}
print(json.dumps({'ok': True, 'data': {'status': 200, 'body': fixtures[kind]}}))
''')
                fake.chmod(0o700)
                db = root / 'private' / 'portfolio.sqlite'
                env = dict(self.kaze_env(root, mode), PATH=f'{root}:' + os.environ['PATH'])
                run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect'],
                                     env=env, capture_output=True, text=True)
                result = json.loads(run.stdout)
                self.assertEqual(result['status'], 'complete', run.stdout + run.stderr)
                self.assertEqual(result['channel'], 'opencli')

    def test_missing_kaze_bridge_falls_back_to_opencli(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = root / 'opencli'
            fake.write_text('''#!/usr/bin/env python3
import json, sys
args = sys.argv
kind = args[args.index('--kind') + 1]
fixtures = json.loads(os.environ['FAKE_KAZE_FIXTURES']) if False else {
    'accounts': '{"error_code":0,"ex_data":{"manual":[{"manual_id":"synthetic","upload_time":"1767225600"}],"common":[],"rzrq":[],"fund":[]}}',
    'positions': '{"error_code":0,"ex_data":{"upload_time":"1767225600","position":[{"code":"000001","count":"1"}]}}',
    'trades': '{"error_code":0,"ex_data":{"total":"0","page":"1","max_page":"1","count":"200","list":[]}}',
}
print(json.dumps({'ok': True, 'data': {'status': 200, 'body': fixtures[kind]}}))
''')
            fake.chmod(0o700)
            db = root / 'private' / 'portfolio.sqlite'
            env = dict(os.environ, PORTFOLIO_KAZE_MCP=str(root / 'missing-kaze-mcp'),
                       PATH=f'{root}:' + os.environ['PATH'])
            run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect'],
                                 env=env, capture_output=True, text=True)
            result = json.loads(run.stdout)
            self.assertEqual(result['status'], 'complete', run.stdout + run.stderr)
            self.assertEqual(result['channel'], 'opencli')
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 1)
    def test_unproven_pagination_cannot_promote_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = root / 'opencli'
            fake.write_text('''#!/usr/bin/env python3
import json, sys
cmd = sys.argv[2]
rows = {
 "accounts": [{"account_id":"synthetic", "updated_at":"2026-01-01"}],
 "summary": [{"account_id":"synthetic", "position_count":1}],
 "positions": [{"account_id":"synthetic", "code":"000001", "quantity":"1.00"}],
 "trades": [{"account_id":"synthetic", "trans_no":"order", "code":"000001", "price":"2.00", "date":"2026-01-01"}, {"account_id":"synthetic", "trans_no":"order", "code":"000001", "price":"2.01", "date":"2026-01-01"}],
}
print(json.dumps(rows[cmd]))
''')
            fake.chmod(0o700)
            db = root / 'private' / 'portfolio.sqlite'
            env = dict(os.environ, PATH=f'{root}:' + os.environ['PATH'])
            run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect'], env=env, capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertNotIn('synthetic', run.stdout + run.stderr)
            query = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'latest'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(query.stdout)['snapshots'], [])
            self.assertEqual(db.stat().st_mode & 0o777, 0o600)
            status = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'status'], env=env, capture_output=True, text=True, check=True)
            self.assertIn('adapter_failed', status.stdout)
            trades = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'trades', '--account', 'synthetic', '--start', '2026-01-01', '--end', '2026-01-01'], env=env, capture_output=True, text=True, check=True)
            result = json.loads(trades.stdout)
            self.assertEqual(result['trades'], [])
            empty = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'snapshots', '--date', '2026-01-01'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(empty.stdout)['status'], 'no_confirmed_or_imported_snapshot')

    def test_raw_pagination_and_empty_positions_remain_quarantined(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = root / 'opencli'
            fake.write_text('''#!/usr/bin/env python3
import json, sys
args = sys.argv
assert args[1:3] == ['tzzb-raw', 'read']
kind = args[args.index('--kind') + 1]
page = int(args[args.index('--page') + 1])
if kind == 'accounts':
    data = {'manual':[{'manual_id':'synthetic'}], 'common':[], 'rzrq':[], 'fund':[]}
elif kind == 'positions':
    data = {'position':[]}
else:
    data = {'list':[{'history_id':str(i), 'entry_date':'2026-01-01', 'code':'000001', 'entry_price':'2.00'} for i in range(200)] if page == 1 else []}
body = json.dumps({'error_code':0, 'ex_data':data})
print(json.dumps({'ok':True, 'data':{'status':200, 'body':body}}))
''')
            fake.chmod(0o700)
            db = root / 'private' / 'portfolio.sqlite'
            env = dict(os.environ, PATH=f'{root}:' + os.environ['PATH'])
            base = [sys.executable, str(SCRIPT), '--db', str(db)]
            run = subprocess.run(base + ['collect'], env=env, capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(json.loads(run.stdout)['reason'], 'position_upload_time_invalid_or_mismatch')
            self.assertNotIn('synthetic', run.stdout + run.stderr)
            latest = subprocess.run(base + ['latest'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(latest.stdout)['snapshots'], [])
            trades = subprocess.run(base + ['trades', '--account', 'synthetic', '--start', '2026-01-01', '--end', '2026-01-01'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(trades.stdout)['trades'], [])

    def test_empty_account_list_does_not_create_latest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = root / 'opencli'
            fake.write_text('''#!/usr/bin/env python3
import json
body = json.dumps({'error_code': 0, 'ex_data': {'manual':[], 'common':[], 'rzrq':[], 'fund':[]}})
print(json.dumps({'ok':True, 'data':{'status':200, 'body':body}}))
''')
            fake.chmod(0o700)
            env = dict(os.environ, PATH=f'{root}:' + os.environ['PATH'])
            base = [sys.executable, str(SCRIPT), '--db', str(root / 'private' / 'portfolio.sqlite')]
            run = subprocess.run(base + ['collect'], env=env, capture_output=True, text=True)
            self.assertEqual(json.loads(run.stdout)['reason'], 'account_list_empty_unconfirmed')
            self.assertNotEqual(run.returncode, 0)
            latest = subprocess.run(base + ['latest'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(latest.stdout)['snapshots'], [])

    def test_browser_adapter_numeric_and_unsafe_identifiers(self):
        subprocess.run(['node', str(Path(__file__).with_name('test_adapter.mjs'))], check=True)

    def test_numeric_manual_account_can_be_selected(self):
        spec = importlib.util.spec_from_file_location('collector_numeric', SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            db = module.connect(Path(tmp) / 'ledger.sqlite')
            self.addCleanup(db.close)
            accounts = {'manual': [{'manualid': 42, 'upload_time': '1767225600'}], 'common': [{'fund_key': 'equity', 'upload_time': '1767225600'}], 'rzrq': [], 'fund': []}
            def fetch(kind, account=0, page=1):
                return {'accounts': accounts, 'positions': {'upload_time': '1767225600', 'position': [{'code':'000001','count':'1'}]}, 'trades': {'total':'0','page':'1','max_page':'1','count':'200','list':[]}}[kind]
            with patch.object(module, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as output:
                result = module.collect(db, selected_account='42')
            self.assertEqual(result, 0, output.getvalue())

    def test_raw_browser_numeric_account_selected_through_cli(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = root / 'opencli'
            adapter = (SCRIPT.parent / 'opencli/tzzb_raw.mjs').as_uri()
            fake.write_text("""#!/usr/bin/env node
(async () => {
const {read} = await import(ADAPTER);
const args = process.argv;
const kind = args[args.indexOf('--kind') + 1];
const account = Number(args[args.indexOf('--account') + 1]);
const page = Number(args[args.indexOf('--page') + 1]);
const accounts = {manual: [{manualid: 42, upload_time: '1767225600'}], common: [], rzrq: [], fund: []};
globalThis.document = {cookie: ''};
globalThis.fetch = async (url, options) => {
  let data;
  if (url.endsWith('account_list')) data = accounts;
  else {
    if (options.body.get('manual_id') !== '42') throw Error('wrong account');
    data = kind === 'positions' ? {upload_time: '1767225600', position: [{code:'000001', count:'1'}]} :
      {total:'0', page:'1', max_page:'1', count:'200', list:[]};
  }
  return {status: 200, text: async () => JSON.stringify({error_code: 0, ex_data: data})};
};
const browser = {goto: async () => {}, evaluate: code => eval(code)};
console.log(JSON.stringify({ok: true, data: await read(browser, {kind, account, page})}));
})().catch(() => process.exit(1));
""".replace('ADAPTER', json.dumps(adapter)))
            fake.chmod(0o700)
            env = dict(os.environ, PATH=f'{root}:' + os.environ['PATH'])
            db = root / 'private' / 'ledger.sqlite'
            run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(db), 'collect', '--account', '42'], env=env, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            with contextlib.closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute('SELECT account FROM observed_snapshots').fetchone()[0], '42')

    def test_json_numeric_account_identifiers_are_validated(self):
        spec = importlib.util.spec_from_file_location('collector_json_numbers', SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for raw, expected in [('42', '42'), ('0', '0'), ('1.0', None), ('1e2', None),
                              ('-1', None), ('9007199254740992', None), ('true', None),
                              (json.dumps("x';alert(1)//"), None), ('"safe-1"', 'safe-1')]:
            with self.subTest(raw=raw):
                row = json.loads('{"manualid":' + raw + '}', parse_int=module.JsonNumber, parse_float=module.JsonNumber)
                self.assertEqual(module.account_identity('manual', row), expected)

    def test_selected_account_milliseconds_and_zero_positions(self):
        spec = importlib.util.spec_from_file_location('portfolio_collector', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            accounts = {'manual':[{'manual_id':'unrelated'}], 'common':[{'fund_key':'selected', 'upload_time':'1767225600123'}], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600123', 'position':[{'code':'000001','count':'0.00'}, {'code':'000002','count':'2'}]}
            trades = {'total':'0', 'page':'1', 'max_page':'1', 'count':'200', 'list':[]}
            calls = []
            def fetch(kind, index=0, page=1):
                calls.append((kind, index))
                return {'accounts':accounts, 'positions':positions, 'trades':trades}[kind]
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()):
                    return collector.collect(db, 'selected')
            self.assertEqual(run(), 0)
            self.assertIn(('positions', 1), calls)
            snapshot = json.loads(db.execute('SELECT payload FROM observed_snapshots').fetchone()[0])
            self.assertEqual(snapshot['source_time'], '2026-01-01T00:00:00.123000+00:00')
            self.assertEqual([p['code'] for p in snapshot['positions']], ['000002'])
            positions['position'] = [{'code':'000001','count':'0'}]
            self.assertEqual(run(), 0)
            self.assertEqual(json.loads(db.execute('SELECT record FROM publication_outbox ORDER BY seq DESC').fetchone()[0])['positions'], [])
            positions['position'][0]['count'] = '-1'
            self.assertEqual(run(), 1)
            self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 2)
            accounts['common'][0]['upload_time'] = positions['upload_time'] = '17672256001'
            self.assertEqual(run(), 1)

    def test_promotion_validation_idempotency_and_order(self):
        spec = importlib.util.spec_from_file_location('portfolio_collector', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            dbpath = Path(d) / 'private' / 'portfolio.sqlite'
            db = collector.connect(dbpath)
            account = {'manual': [{'manual_id': 'synthetic', 'upload_time': '1767225600'}], 'common': [], 'rzrq': [], 'fund': []}
            position = {'upload_time': '1767225600', 'position': [{'code': '000001', 'count': '1'}]}
            def page(number, total=201):
                start = (number - 1) * 200
                return {'total': str(total), 'page': str(number), 'max_page': str(max(1, (total + 199) // 200)), 'count': '200',
                        'list': [{'history_id': str(i), 'entry_date': '2026-01-01', 'code': '000001', 'entry_price': '2.00'} for i in range(start, min(start + 200, total))]}
            pages = [page(1), page(2)]
            def run():
                def fetch(kind, index=0, page=1):
                    return account if kind == 'accounts' else position if kind == 'positions' else pages[page - 1]
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as out:
                    result = collector.collect(db)
                return result, json.loads(out.getvalue())
            self.assertEqual(run()[0], 0)
            self.assertEqual(run()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 201)
            self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 2)
            first = json.loads(db.execute('SELECT payload FROM observed_snapshots LIMIT 1').fetchone()[0])
            self.assertEqual((first['date'], first['source_consistency'], first['source_atomicity']), ('2026-01-01', 'best_effort', 'unknown'))
            base = [sys.executable, str(SCRIPT), '--db', str(dbpath)]
            result = json.loads(subprocess.run(base + ['trades', '--account', 'synthetic', '--start', '2026-01-01', '--end', '2026-01-01'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(len(result['trades']), 201)
            self.assertEqual(result['trades'][0]['trade']['price'], '2.00')
            latest = json.loads(subprocess.run(base + ['latest'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(latest['snapshots'][0]['date'], '2026-01-01')
            account['manual'][0]['upload_time'] = '1767139200'
            position['upload_time'] = '1767139200'
            self.assertEqual(run()[0], 0)
            latest = json.loads(subprocess.run(base + ['latest'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(latest['snapshots'][0]['date'], '2026-01-01')
            account['manual'][0]['upload_time'] = '1767225600'
            position['upload_time'] = '1767225600'
            pages[0]['list'][0]['entry_price'] = '3.00'
            self.assertEqual(run()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM trade_conflicts').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 4)
            pages[0]['list'][0]['entry_price'] = '2.00'
            pages[1]['total'] = '202'
            self.assertEqual(run()[1]['reason'], 'trade_pagination_invalid')
            self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 4)
            pages[:] = [page(1, 0)]
            self.assertEqual(run()[0], 0)
            position['position'] = []
            self.assertEqual(run()[1]['reason'], 'position_list_empty_or_unproven')
            position['position'] = [{'code': '000001', 'count': '1'}]
            position.pop('upload_time')
            self.assertEqual(run()[1]['reason'], 'position_upload_time_invalid_or_mismatch')
            position['upload_time'] = '1767225600'
            pages[:] = [page(1, 1)]
            pages[0]['list'][0]['entry_date'] = '2026-02-30'
            self.assertEqual(run()[1]['reason'], 'trade_date_invalid')
            pages[:] = [page(1, 2)]
            pages[0]['list'][1]['history_id'] = '0'
            self.assertEqual(run()[1]['reason'], 'trade_id_duplicate')
            pages[:] = [{'list': []}]
            self.assertEqual(run()[1]['reason'], 'trade_pagination_invalid')
            pages[:] = [page(1, 1)]
            pages[0]['list'][0].pop('history_id')
            self.assertEqual(run()[1]['reason'], 'trade_id_invalid')
            pages[:] = [page(1, 1)]
            account['manual'].append({'manual_id': 'second', 'upload_time': '1'})
            count = db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0]
            self.assertEqual(run()[1]['reason'], 'position_upload_time_invalid_or_mismatch')
            self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], count)
            db.close()

    def test_oid_vid_trade_identity_preserves_history_and_is_idempotent(self):
        spec = importlib.util.spec_from_file_location('collector_identity', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            dbpath = Path(d) / 'private' / 'portfolio.sqlite'
            db = collector.connect(dbpath)
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'synthetic-account', 'upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600', 'position':[{'code':'000001','count':'1'}]}
            rows = [{'history_id':'same', 'oid':'order', 'vid':str(i), 'entry_date':'2026-01-01', 'code':'000001'} for i in range(2)]
            def fetch(kind, index=0, page=1):
                return account if kind == 'accounts' else positions if kind == 'positions' else {'total':str(len(rows)), 'page':'1', 'max_page':'1', 'count':'200', 'list':rows}
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()):
                    return collector.collect(db)
            self.assertEqual(run(), 0)
            self.assertEqual(run(), 0)
            result = subprocess.run([sys.executable, str(SCRIPT), '--db', str(dbpath), 'trades', '--account', 'synthetic-account', '--start', '2026-01-01', '--end', '2026-01-01'], capture_output=True, text=True, check=True)
            trades = [record['trade'] for record in json.loads(result.stdout)['trades']]
            self.assertEqual(len(trades), 2)
            self.assertEqual([trade['history_id'] for trade in trades], ['same', 'same'])
            records = [json.loads(row[0]) for row in db.execute('SELECT record FROM publication_outbox')]
            executions = [r for r in records if r['kind'] == 'execution']
            self.assertEqual(len(executions), 2)
            self.assertEqual(len({r['source_id'] for r in executions}), 2)
            self.assertTrue(all('synthetic-account' not in r['source_id'] for r in executions))
            self.assertTrue(all(r['proof'].get('execution_identity') == 'oid_vid_best_effort' and 'stable_unique_execution_id' not in r['proof'] for r in executions))

    def test_oid_vid_conflicts_and_missing_fields_are_not_promoted(self):
        spec = importlib.util.spec_from_file_location('collector_conflict', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'synthetic','upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600','position':[{'code':'000001','count':'1'}]}
            rows = [{'history_id':'same','oid':'o','vid':'v','entry_date':'2026-01-01','code':'000001'}]
            def fetch(kind, index=0, page=1):
                return account if kind == 'accounts' else positions if kind == 'positions' else {'total':str(len(rows)),'page':'1','max_page':'1','count':'200','list':rows}
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as output:
                    result = collector.collect(db)
                return result, json.loads(output.getvalue())
            rows.append(dict(rows[0], code='000002'))
            self.assertEqual(run()[1]['reason'], 'trade_id_duplicate')
            self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 0)
            rows[1].pop('oid')
            rows[1].pop('vid')
            self.assertEqual(run()[1]['reason'], 'trade_identity_mixed')
            rows.pop()
            for field, value in [('vid', None), ('vid', ''), ('oid', None)]:
                original = rows[0].pop(field)
                if value is not None:
                    rows[0][field] = value
                self.assertEqual(run()[1]['reason'], 'trade_id_invalid')
                rows[0][field] = original
            self.assertEqual(run()[0], 0)
            rows[0]['code'] = '000002'
            self.assertEqual(run()[1]['trade_conflicts'], 1)
            self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT count(*) FROM trade_conflicts').fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record, '$.kind')='execution'").fetchone()[0], 1)

    def test_trade_entry_time_sets_publication_source_time(self):
        spec = importlib.util.spec_from_file_location('collector_trade_time', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'synthetic','upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600','position':[{'code':'000001','count':'1'}]}
            rows = [{'history_id':'timed','entry_date':'2026-01-05','entry_time':'09:31:25','code':'000001'},
                    {'history_id':'dateonly','entry_date':'2026-01-05','code':'000001'},
                    {'history_id':'blank','entry_date':'2026-01-05','entry_time':'','code':'000001'}]
            def fetch(kind, index=0, page=1):
                return account if kind == 'accounts' else positions if kind == 'positions' else {'total':str(len(rows)),'page':'1','max_page':'1','count':'200','list':rows}
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as output:
                    result = collector.collect(db)
                return result, json.loads(output.getvalue())
            def execution_times():
                records = [json.loads(row[0]) for row in db.execute('SELECT record FROM publication_outbox')]
                return sorted(record['source_time'] for record in records if record['kind'] == 'execution')
            self.assertEqual(run()[0], 0)
            self.assertEqual(execution_times(), ['2026-01-05T00:00:00+08:00', '2026-01-05T00:00:00+08:00', '2026-01-05T09:31:25+08:00'])
            def observed_trades():
                result = subprocess.run([sys.executable, str(SCRIPT), '--db', str(Path(d) / 'private' / 'portfolio.sqlite'), 'trades', '--account', 'synthetic', '--start', '2026-01-05', '--end', '2026-01-05'], capture_output=True, text=True, check=True)
                return {record['trade']['history_id']: record['trade'] for record in json.loads(result.stdout)['trades']}
            trades = observed_trades()
            self.assertEqual(trades['timed']['entry_time'], '09:31:25')
            self.assertNotIn('entry_time', trades['dateonly'])
            self.assertNotIn('entry_time', trades['blank'])
            for bad in ['9:31:25', '24:00:00', '09:61:00', '09:31', '09:31:25.500', ' 09:31:25', 93125]:
                rows[0]['entry_time'] = bad
                self.assertEqual(run()[1]['reason'], 'trade_time_invalid')
            self.assertEqual(sorted(observed_trades()), ['blank', 'dateonly', 'timed'])
            self.assertEqual(len(execution_times()), 3)

    def test_collection_failure_reasons_are_classified(self):
        envelope = 'import json, sys\n'
        scenarios = [
            ('missing adapter', None, 'adapter_missing'),
            ('unknown command', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'unknown_command', 'exitCode': 2}})); sys.exit(2)", 'adapter_missing'),
            ('adapter load failure', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'ADAPTER_LOAD', 'exitCode': 69}})); sys.exit(69)", 'adapter_missing'),
            ('logged out', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'AUTH_REQUIRED', 'exitCode': 77}})); sys.exit(77)", 'auth_required'),
            ('browser bridge down', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'BROWSER_CONNECT', 'exitCode': 69}})); sys.exit(69)", 'browser_unavailable'),
            ('upstream timeout', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'TIMEOUT', 'exitCode': 75}})); sys.exit(75)", 'upstream_timeout'),
            ('upstream block', envelope + "print(json.dumps({'ok': True, 'data': {'status': 403, 'body': 'UPSTREAM_BLOCK'}}))", 'upstream_blocked'),
            ('blocked without http status', envelope + "print(json.dumps({'ok': True, 'data': {'status': 200, 'body': '<html>UPSTREAM_BLOCK</html>'}}))", 'upstream_blocked'),
            ('malformed body', envelope + "print(json.dumps({'ok': True, 'data': {'status': 200, 'body': 'not json'}}))", 'invalid_upstream_response'),
            ('missing envelope', envelope + "print('plain text')", 'invalid_upstream_response'),
            ('unclassified failure', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'SOMETHING_ELSE', 'exitCode': 1}})); sys.exit(1)", 'adapter_failed'),
        ]
        for name, script, expected in scenarios:
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                if script is not None:
                    fake = root / 'opencli'
                    fake.write_text(f'#!{sys.executable}\n' + script)
                    fake.chmod(0o700)
                db = root / 'private' / 'portfolio.sqlite'
                env = dict(os.environ, PATH=f'{root}:/usr/bin:/bin:/usr/sbin:/sbin')
                base = [sys.executable, str(SCRIPT), '--db', str(db)]
                run = subprocess.run(base + ['collect'], env=env, capture_output=True, text=True)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(json.loads(run.stdout)['reason'], expected)
                self.assertNotIn('adapter_unavailable_or_upstream_error', run.stdout + run.stderr)
                status = json.loads(subprocess.run(base + ['status'], env=env, capture_output=True, text=True, check=True).stdout)
                self.assertEqual(status['last_run']['status'], expected)
                latest = json.loads(subprocess.run(base + ['latest'], env=env, capture_output=True, text=True, check=True).stdout)
                self.assertEqual(latest['snapshots'], [])

    def test_entry_time_upgrade_keeps_the_superseded_payload_as_evidence(self):
        spec = importlib.util.spec_from_file_location('collector_time_upgrade', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'synthetic','upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600','position':[{'code':'000001','count':'1'}]}
            rows = [{'history_id':'legacy','entry_date':'2026-01-05','code':'000001','entry_price':'2.00'}]
            def fetch(kind, index=0, page=1):
                return account if kind == 'accounts' else positions if kind == 'positions' else {'total':str(len(rows)),'page':'1','max_page':'1','count':'200','list':rows}
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as output:
                    result = collector.collect(db)
                return result, json.loads(output.getvalue())
            def executions():
                return db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record,'$.kind')='execution'").fetchone()[0]
            self.assertEqual(run()[0], 0)
            queued = db.execute("SELECT record FROM publication_outbox WHERE json_extract(record,'$.kind')='execution'").fetchone()[0]
            before_payload, before_fetched = db.execute('SELECT payload, fetched_at FROM observed_trades').fetchone()
            # The already-queued event commits to this payload, so the upgrade must keep it readable.
            self.assertEqual(json.loads(queued)['proof']['evidence_sha256'], hashlib.sha256(before_payload.encode()).hexdigest())
            rows[0]['entry_time'] = '09:31:25'
            self.assertEqual(run(), (0, {'status': 'complete', 'source_consistency': 'best_effort', 'source_atomicity': 'unknown', 'trade_conflicts': 1}))
            self.assertEqual(db.execute('SELECT payload,fetched_at FROM trade_conflicts').fetchall(), [(before_payload, before_fetched)])
            self.assertEqual([row['entry_time'] for row in (json.loads(payload) for (payload,) in db.execute('SELECT payload FROM observed_trades'))], ['09:31:25'])
            self.assertEqual(executions(), 1)
            # A transient omission of entry_time is not a new conflict and must not erase the stored time.
            rows[0].pop('entry_time')
            self.assertEqual(run(), (0, {'status': 'complete', 'source_consistency': 'best_effort', 'source_atomicity': 'unknown', 'trade_conflicts': 0}))
            self.assertEqual(db.execute('SELECT count(*) FROM trade_conflicts').fetchone()[0], 1)
            self.assertEqual(json.loads(db.execute('SELECT payload FROM observed_trades').fetchone()[0])['entry_time'], '09:31:25')
            rows[0]['entry_price'] = '2.01'
            self.assertEqual(run()[1]['trade_conflicts'], 1)
            self.assertEqual(db.execute('SELECT count(*) FROM trade_conflicts').fetchone()[0], 2)

    def test_legacy_history_identity_requires_review_before_pair_promotion(self):
        spec = importlib.util.spec_from_file_location('collector_legacy_identity', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'synthetic','upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600','position':[{'code':'000001','count':'1'}]}
            row = {'history_id':'old','entry_date':'2026-01-01','code':'000001'}
            def fetch(kind, index=0, page=1):
                return account if kind == 'accounts' else positions if kind == 'positions' else {'total':'1','page':'1','max_page':'1','count':'200','list':[row]}
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as output:
                    result = collector.collect(db)
                return result, json.loads(output.getvalue())
            self.assertEqual(run()[0], 0)
            row.update(oid='o', vid='v')
            self.assertEqual(run()[1]['reason'], 'trade_identity_migration_required')
            self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record, '$.kind')='execution'").fetchone()[0], 1)

    def test_history_identity_after_pair_identity_requires_review(self):
        spec = importlib.util.spec_from_file_location('collector_reverse_identity', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'synthetic','upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600','position':[{'code':'000001','count':'1'}]}
            rows = [{'history_id':'same','oid':'o','vid':'v','entry_date':'2026-01-01','code':'000001'}]
            def fetch(kind, index=0, page=1):
                return account if kind == 'accounts' else positions if kind == 'positions' else {'total':'1','page':'1','max_page':'1','count':'200','list':rows}
            def run():
                with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as output:
                    result = collector.collect(db)
                return result, json.loads(output.getvalue())
            def executions():
                return db.execute("SELECT count(*) FROM publication_outbox WHERE json_extract(record,'$.kind')='execution'").fetchone()[0]
            self.assertEqual(run()[0], 0)
            self.assertEqual(executions(), 1)
            rows[:] = [{'history_id':'same','entry_date':'2026-01-01','code':'000001'}]
            self.assertEqual(run()[1]['reason'], 'trade_identity_migration_required')
            self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 1)
            self.assertEqual(executions(), 1)

    def test_best_effort_execution_proof_is_accepted_by_sync(self):
        spec = importlib.util.spec_from_file_location('sync_identity', SCRIPT.parent / 'portfolio_sync.py')
        assert spec is not None and spec.loader is not None
        sync = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sync)
        record = {'kind':'execution', 'account_id':'synthetic', 'source_id':'oid_vid:abc', 'revision':1,
                  'source_time':'2026-01-01T00:00:00Z', 'fetched_at':'2026-01-01T01:00:00Z',
                  'proof':{'evidence_sha256':'a'*64, 'execution_identity':'oid_vid_best_effort', 'source_consistency':'best_effort', 'complete':True},
                  'execution':{'code':'000001'}}
        config = {'execution_fields':['code'], 'position_fields':[], 'account_fields':[]}
        self.assertEqual(sync.event(record, b'x'*32, config)[3]['source_consistency'], 'best_effort')
        del record['proof']['source_consistency']
        with self.assertRaises(ValueError):
            sync.event(record, b'x'*32, config)

    def test_large_pagination_and_explicit_limit(self):
        spec = importlib.util.spec_from_file_location('collector_pages', SCRIPT)
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        with tempfile.TemporaryDirectory() as d:
            db = collector.connect(Path(d) / 'private' / 'portfolio.sqlite')
            self.addCleanup(db.close)
            account = {'manual':[{'manual_id':'a','upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
            positions = {'upload_time':'1767225600','position':[{'code':'000001','count':'1'}]}
            total = 4001
            def fetch(kind, index=0, page=1):
                if kind == 'accounts':
                    return account
                if kind == 'positions':
                    return positions
                start = (page-1)*200
                return {'total':str(total),'page':str(page),'max_page':str((total+199)//200),'count':'200',
                        'list':[{'history_id':str(i),'entry_date':'2026-01-01','code':'000001'} for i in range(start,min(start+200,total))]}
            with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(collector.collect(db), 0)
            self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 4001)
            total = collector.MAX_TRADE_PAGES * 200 + 1
            with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(collector.collect(db), 1)
            self.assertEqual(json.loads(out.getvalue())['reason'], 'page_limit_exceeded')
            self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 1)

    def test_raw_adapter_retains_response_text_and_rejects_untrusted_endpoint(self):
        adapter = SCRIPT.parent / 'opencli' / 'tzzb_raw.mjs'
        harness = r"""
const {read} = await import(process.argv[1]);
const body = '{"error_code":0,"ex_data":{"position":[{"price":3.1400}]}}';
const page = {goto: async () => {}, evaluate: async (script) => {
  if (!script.includes('stock_position')) throw Error('wrong endpoint');
  return {status: 200, body};
}};
const result = await read(page, {kind:'positions', account:0, page:1});
if (result.body !== body) throw Error('response was transformed');
try { await read(page, {kind:'delete', account:0, page:1}); throw Error('unsafe endpoint'); }
catch (e) { if (e.message === 'unsafe endpoint') throw e; }
"""
        run = subprocess.run(['node', '--input-type=module', '-e', harness, adapter.as_uri()], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_adapter_runs_only_read_endpoints_with_synthetic_browser(self):
        adapter = SCRIPT.parent / 'opencli' / 'tzzb_raw.mjs'
        harness = r"""
import vm from 'node:vm';
const {read} = await import(process.argv[1]);
const calls = [];
const fixture = {error_code:0, ex_data:{manual:[{manual_id:'synthetic'}], common:[], rzrq:[], fund:[]}};
const context = {document:{cookie:'userid=synthetic'}, URLSearchParams, fetch:async (url, options) => {
  calls.push({url, options});
  return {status:200, text:async () => url.endsWith('account_list') ? JSON.stringify(fixture) : '{"error_code":0,"ex_data":{"list":[],"total":0}}'};
}};
const page = {goto:async () => {}, evaluate:async script => vm.runInNewContext(script, context)};
const result = await read(page, {kind:'trades', account:0, page:2});
if (!result.body.includes('"total":0')) throw Error('metadata lost');
if (calls.length !== 2 || !calls[1].url.endsWith('/get_money_history')) throw Error('unexpected endpoint');
const form = calls[1].options.body;
if (form.get('page') !== '2' || form.get('count') !== '200' || form.get('manual_id') !== 'synthetic') throw Error('incorrect parameters');
"""
        run = subprocess.run(['node', '--input-type=module', '-e', harness, adapter.as_uri()], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_import_preview_and_reconstructed_history(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / 'private' / 'portfolio.sqlite'
            source = root / 'holdings.json'
            source.write_text(json.dumps({
                'date': '2026-09-18',
                'positions_are_calculated': True,
                'snapshot_date_confirmed': True,
                'source': 'synthetic source',
                'query_time': 'synthetic query time',
                'account_updated_at': 'synthetic update time',
                'account': {'account_id': 'synthetic-account'},
                'positions': [{'code': '000001', 'quantity': '12.50'}],
            }))
            base = [sys.executable, str(SCRIPT), '--db', str(db)]
            preview = subprocess.run(base + ['import-holdings', str(source), '--preview'], capture_output=True, text=True, check=True)
            preview_data = json.loads(preview.stdout)
            self.assertEqual(preview_data['provenance'], 'reconstructed')
            self.assertEqual(preview_data['verification_status'], 'unconfirmed')
            self.assertNotIn('synthetic-account', preview.stdout)
            subprocess.run(base + ['import-holdings', str(source)], capture_output=True, text=True, check=True)
            subprocess.run(base + ['import-holdings', str(source)], capture_output=True, text=True, check=True)
            result = subprocess.run(base + ['snapshots', '--date', '2026-09-18', '--account', 'synthetic-account'], capture_output=True, text=True, check=True)
            snapshots = json.loads(result.stdout)['snapshots']
            self.assertEqual(len(snapshots), 1)
            self.assertEqual(snapshots[0]['provenance'], 'reconstructed')
            self.assertFalse(snapshots[0]['date_confirmed'])
            self.assertEqual(snapshots[0]['positions'][0]['code'], '000001')
            latest = subprocess.run(base + ['latest'], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(latest.stdout)['snapshots'], [])

    def test_import_keeps_numeric_lexemes_without_trusting_source_claim(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / 'private' / 'portfolio.sqlite'
            source = root / 'holdings.json'
            source.write_text('''{
              "date":"2026-10-28",
              "snapshot_date_confirmed":true,
              "provenance":"observed",
              "source":"synthetic observed capture",
              "query_time":"2026-10-28T12:00:00+08:00",
              "account_updated_at_raw":"1793152800123",
              "account":{"account_id":"synthetic-private-account","total_asset":"synthetic-private-total"},
              "positions":[{"code":"999999","quantity":"12.500","cost":"99.9900","price":3.1400}]
            }''')
            base = [sys.executable, str(SCRIPT), '--db', str(db)]
            preview = subprocess.run(base + ['import-holdings', str(source), '--preview'], capture_output=True, text=True, check=True)
            preview_data = json.loads(preview.stdout)
            self.assertEqual(preview_data['provenance'], 'unknown')
            self.assertFalse(preview_data['date_confirmed'])
            self.assertNotIn('synthetic-private-account', preview.stdout)
            self.assertNotIn('999999', preview.stdout)
            self.assertNotIn('synthetic-private-total', preview.stdout)
            self.assertEqual(json.loads(subprocess.run(base + ['latest'], capture_output=True, text=True, check=True).stdout)['snapshots'], [])

            subprocess.run(base + ['import-holdings', str(source)], capture_output=True, text=True, check=True)
            latest = json.loads(subprocess.run(base + ['latest', '--account', 'synthetic-private-account'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(latest['status'], 'unverified')
            history = json.loads(subprocess.run(base + ['snapshots', '--date', '2026-10-28'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(history['status'], 'imported_unverified')
            snapshot = history['snapshots'][0]
            self.assertEqual(snapshot['completeness'], 'unverified')
            self.assertEqual(snapshot['positions'][0]['quantity'], '12.500')
            self.assertEqual(snapshot['positions'][0]['cost'], '99.9900')
            self.assertEqual(snapshot['positions'][0]['price'], '3.1400')
            self.assertEqual(len(history['snapshots']), 1)

    def test_missing_source_evidence_is_unconfirmed_and_excluded_from_latest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / 'private' / 'portfolio.sqlite'
            source = root / 'holdings.json'
            source.write_text(json.dumps({'snapshot_date': '2026-10-31', 'account_id': 'synthetic', 'positions': [{'code': '000001'}]}))
            base = [sys.executable, str(SCRIPT), '--db', str(db)]
            preview = subprocess.run(base + ['import-holdings', str(source), '--preview'], capture_output=True, text=True, check=True)
            data = json.loads(preview.stdout)
            self.assertEqual(data['provenance'], 'unknown')
            self.assertFalse(data['date_confirmed'])
            subprocess.run(base + ['import-holdings', str(source)], capture_output=True, text=True, check=True)
            latest = json.loads(subprocess.run(base + ['latest'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(latest['status'], 'no_observed_snapshot')
            history = json.loads(subprocess.run(base + ['snapshots', '--date', '2026-10-31'], capture_output=True, text=True, check=True).stdout)
            self.assertEqual(history['snapshots'][0]['verification_status'], 'unconfirmed')

    def test_import_evidence_and_latest_time_order_black_box(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            db = root / 'private' / 'portfolio.sqlite'
            source = root / 'holdings.json'
            base = [sys.executable, str(SCRIPT), '--db', str(db)]
            def command(*args):
                return json.loads(subprocess.run(base + list(args), capture_output=True, text=True, check=True).stdout)
            data = {'date':'2026-01-01', 'account_id':'synthetic', 'positions':[{'code':'000001'}],
                    'provenance':'observed', 'source':'synthetic', 'snapshot_date_confirmed':True,
                    'query_time':'2026-01-01T09:00:00+08:00', 'account_updated_at_raw':'1767225600123'}
            def preview():
                source.write_text(json.dumps(data))
                return command('import-holdings', str(source), '--preview')
            self.assertEqual(preview()['provenance'], 'unknown')
            self.assertTrue(preview()['source_evidence']['account_updated_at'])
            for field, value in [('positions_are_calculated', True), ('snapshot_date_status', 'reconstructed_from_trades')]:
                data[field] = value
                self.assertEqual(preview()['provenance'], 'reconstructed')
                del data[field]
            data['positions'][0]['quantity_source'] = 'reconstructed'
            self.assertEqual(preview()['provenance'], 'reconstructed')
            del data['positions'][0]['quantity_source']
            data['date'] = '2025-12-31'
            self.assertFalse(preview()['source_evidence']['account_updated_at'])
            data['date'] = '2026-01-01'
            data['account_updated_at'] = '2026-01-01T08:00:00+08:00'
            self.assertEqual(preview()['provenance'], 'unknown')
            del data['account_updated_at']
            del data['provenance']
            self.assertEqual(preview()['provenance'], 'unknown')
            command('import-holdings', str(source))
            self.assertEqual(command('latest')['snapshots'], [])
            # Simulate previously stored snapshots, including a legacy misclassification.
            with contextlib.closing(sqlite3.connect(db)) as conn, conn:
                def insert(table, item, index):
                    payload = json.dumps(item)
                    if table == 'imported':
                        conn.execute('INSERT INTO imported VALUES (?,?,?,?,?)', (str(index), 'synthetic', item['date'], 'synthetic', payload))
                    else:
                        conn.execute('INSERT INTO observed_snapshots VALUES (?,?,?,?,?)', (index, 'synthetic', item['date'], item.get('source_time', ''), payload))
                common = {'account_id':'synthetic', 'date':'2026-01-01', 'provenance':'observed', 'date_confirmed':True, 'completeness':'complete'}
                insert('imported', dict(common, source_time='2026-01-01T23:00:00+08:00'), 1)
                insert('observed', dict(common, source_time='2026-01-01T08:00:00.123+08:00', marker='earlier'), 2)
                insert('observed', dict(common, source_time='2026-01-01T00:00:00.124Z', marker='later'), 3)
                insert('observed', dict(common, source_time='2026-01-01T20:00:00+08:00', completeness='unverified'), 4)
                insert('observed', dict(common, source_time='2026-01-02T01:00:00+08:00'), 5)
                insert('observed', dict(common, source_time='not-a-time'), 6)
                insert('imported', dict(common, import_version=2, observation_time='1767225600125', marker='imported-later'), 7)
            latest = command('latest')
            self.assertEqual((latest['status'], latest['snapshots']), ('unverified', []))
            history = command('snapshots', '--date', '2026-01-01')['snapshots']
            self.assertTrue(any(item.get('source_time') == '2026-01-01T23:00:00+08:00' and item['provenance'] == 'unknown' for item in history))

    def test_numeric_security_code_is_not_coerced_to_string(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source = root / 'holdings.json'
            source.write_text('{"date":"2026-10-31","account":{"account_id":"synthetic"},"positions":[{"code":1}]}')
            run = subprocess.run([sys.executable, str(SCRIPT), '--db', str(root / 'private' / 'portfolio.sqlite'), 'import-holdings', str(source), '--preview'], capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertNotIn('synthetic', run.stdout + run.stderr)

if __name__ == '__main__':
    unittest.main()
