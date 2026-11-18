"""Synthetic end-to-end acceptance: collect -> private SQLite -> --emit-sql -> local PostgreSQL.

Reads no real account, writes no remote. The upstream adapter is stubbed, the private
files live in a temporary 0700 directory outside any Git worktree, and the emitted SQL
is executed against a temporary PostgreSQL cluster bound only to a private Unix socket.
"""
import contextlib
import datetime as dt
import hashlib
import hmac
import importlib.util
import io
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
COLLECTOR = ROOT / 'scripts/portfolio_collector.py'
SYNC = ROOT / 'scripts' / 'portfolio_sync.py'
MIGRATION = ROOT / 'scripts' / 'portfolio_publication.sql'
IDEMPOTENCY = ROOT / 'scripts' / 'portfolio_idempotency_migration.sql'
PORT = '55441'
UPLOAD = '1767225600'  # 2026-01-01T00:00:00Z; Beijing date 2026-01-01
ACCOUNT = 'synthetic'
POSITION_FIELDS = ['code', 'quantity', 'market_value']
EXECUTION_FIELDS = ['code', 'quantity', 'amount', 'fees', 'side']


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def upstream(account=ACCOUNT):
    """Synthetic tzzb-raw payloads for one account, one position and one trade."""
    accounts = {'manual': [{'manual_id': account, 'upload_time': UPLOAD}], 'common': [], 'rzrq': [], 'fund': []}
    positions = {'upload_time': UPLOAD, 'position': [{'code': '000001', 'count': '10', 'price': '2.5', 'cost': '2', 'value': '25'}]}
    trades = {'total': '1', 'page': '1', 'max_page': '1', 'count': '200',
              'list': [{'history_id': 't1', 'entry_date': '2026-01-01', 'code': '000001',
                        'entry_count': '10', 'entry_money': '25', 'fee_total': '1', 'op_name': '买入'}]}

    def fetch(kind, index=0, page=1):
        return {'accounts': accounts, 'positions': positions, 'trades': trades}[kind]
    return fetch


class AcceptanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='portfolio-acceptance-')
        cls.addClassCleanup(cls.tmp.cleanup)
        socket = Path(cls.tmp.name)
        cls.base_env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        cls.base_env.update(PGHOST=str(socket), PGPORT=PORT, PGUSER=os.environ['USER'], PGDATABASE='postgres')
        subprocess.run(['initdb', '-D', str(socket / 'pg'), '-A', 'trust', '--no-instructions'],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(['pg_ctl', '-D', str(socket / 'pg'), '-l', str(socket / 'pg.log'),
                        '-o', f"-k {socket} -p {PORT} -c listen_addresses=''", 'start'],
                       check=True, stdout=subprocess.DEVNULL)
        cls.addClassCleanup(cls.stop_server)
        cls.run_sql('postgres', 'CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN;')
        cls.run_psql('postgres', MIGRATION)

    @classmethod
    def stop_server(cls):
        subprocess.run(['pg_ctl', '-D', str(Path(cls.tmp.name) / 'pg'), '-m', 'immediate', 'stop'],
                       check=True, stdout=subprocess.DEVNULL)

    @classmethod
    def run_sql(cls, database, statement):
        env = dict(cls.base_env, PGDATABASE=database)
        return subprocess.run(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', statement],
                              env=env, text=True, capture_output=True, check=True).stdout.strip()

    @classmethod
    def run_psql(cls, database, script):
        env = dict(cls.base_env, PGDATABASE=database)
        return subprocess.run(['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', str(script)],
                              env=env, text=True, capture_output=True)

    def setUp(self):
        self.database = 'acceptance_' + self._testMethodName
        self.env = dict(self.base_env, PGDATABASE=self.database)
        self.run_sql('postgres', f'CREATE DATABASE {self.database}')
        result = self.run_psql(self.database, MIGRATION)
        self.assertEqual(result.returncode, 0, result.stderr)
        # The remote whitelist is unverified; the synthetic contract must be a subset of it.
        self.sql(f"UPDATE portfolio_publication.settings SET position_fields=ARRAY['code','quantity','market_value'],"
                 f" execution_fields=ARRAY['code','quantity','amount','fees','side'], account_fields=ARRAY[]::text[];")

    def sql(self, statement, check=True):
        result = subprocess.run(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', statement],
                                env=self.env, text=True, capture_output=True)
        if check and result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout.strip()

    def private(self):
        """A 0700 directory outside any Git worktree, as the collector and sync require."""
        directory = Path(tempfile.mkdtemp(prefix='private-', dir=self.tmp.name))
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        git = subprocess.run(['git', '-C', str(directory), 'rev-parse', '--is-inside-work-tree'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.assertNotEqual(git.returncode, 0)
        return directory

    def collect(self, directory, fetch):
        collector = load(COLLECTOR, 'collector_acceptance')
        db = collector.connect(directory / 'portfolio.sqlite')
        self.addCleanup(db.close)
        with patch.object(collector, 'fetch_raw', side_effect=fetch), contextlib.redirect_stdout(io.StringIO()) as out:
            code = collector.collect(db)
        return db, code, json.loads(out.getvalue())

    def emit(self, directory):
        """A 64-hex-byte key file, the shape `openssl rand -hex 32` writes; rendered offline."""
        key = directory / 'publication.key'
        key.write_bytes((b'k' * 32).hex().encode() + b'\n')
        os.chmod(key, 0o600)
        config = directory / 'publication.json'
        config.write_text(json.dumps({'position_fields': POSITION_FIELDS, 'execution_fields': EXECUTION_FIELDS, 'account_fields': []}))
        os.chmod(config, 0o600)
        out = directory / 'outbox.sql'
        offline = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        result = subprocess.run([sys.executable, str(SYNC), '--db', str(directory / 'portfolio.sqlite'),
                                 '--key', str(key), '--config', str(config), '--emit-sql', str(out)],
                                env=offline, capture_output=True, text=True)
        return result, out

    def execute(self, script):
        return subprocess.run(['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', str(script)],
                              env=self.env, text=True, capture_output=True)

    def test_synthetic_collection_publishes_through_emitted_sql(self):
        directory = self.private()
        db, code, status = self.collect(directory, upstream())
        self.assertEqual(code, 0, status)
        self.assertEqual((status['status'], status['trade_conflicts']), ('complete', 0))
        self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 2)
        self.assertEqual(stat.S_IMODE((directory / 'portfolio.sqlite').stat().st_mode), 0o600)

        # Local evidence (SKILL.md step 3): the snapshot is directly observed and complete.
        latest = subprocess.run([sys.executable, str(COLLECTOR), '--db', str(directory / 'portfolio.sqlite'),
                                 'latest', '--account', ACCOUNT], capture_output=True, text=True, check=True)
        observed = json.loads(latest.stdout)['snapshots']
        self.assertEqual(len(observed), 1)
        self.assertEqual((observed[0]['provenance'], observed[0]['date_confirmed'], observed[0]['completeness']), ('observed', True, 'complete'))
        source_time = observed[0]['source_time']
        self.assertTrue(source_time.startswith('2026-01-01T00:00:00'))

        emitted, out = self.emit(directory)
        self.assertEqual(emitted.returncode, 0, emitted.stderr)
        self.assertEqual(json.loads(emitted.stdout)['emitted'], 2)
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
        rendered = out.read_text()
        self.assertEqual(rendered.count('portfolio_publication.publish('), 2)
        # Documented derivation: HMAC-SHA256(key material, JSON ["account", <account_id>]),
        # where a 64-hex-character key file holds that key material in hex.
        key_material = bytes.fromhex((b'k' * 32).hex())
        expected_domain = hmac.new(key_material, json.dumps(['account', ACCOUNT], separators=(',', ':')).encode(), hashlib.sha256).hexdigest()
        self.assertIn('$p$' + expected_domain + '$p$', rendered)

        first = self.execute(out)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')
        self.assertEqual(self.sql('SELECT publication_domain FROM portfolio_publication.settings'), hmac.new(key_material, json.dumps(['publication-domain', ACCOUNT], separators=(',', ':')).encode(), hashlib.sha256).hexdigest())

        # Re-executing the same file adds no rows and does not fail.
        second = self.execute(out)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')
        self.assertEqual(self.sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='execution'"), '1')

        snapshot = json.loads(self.sql('SET ROLE portfolio_reader; SELECT row_to_json(x) FROM portfolio_publication.current_snapshot() x;'))
        self.assertEqual(snapshot['payload']['positions'], [{'code': '000001', 'quantity': '10', 'market_value': '25'}])
        self.assertEqual((snapshot['payload']['provenance'], snapshot['payload']['date_confirmed'], snapshot['payload']['complete']), ('observed', True, True))
        self.assertEqual(dt.datetime.fromisoformat(snapshot['source_time']), dt.datetime.fromisoformat(source_time))
        execution = json.loads(self.sql("SET ROLE portfolio_reader; SELECT row_to_json(x) FROM portfolio_publication.executions('2025-12-31T00:00:00Z','2026-01-02T00:00:00Z',NULL,NULL,10) x;"))
        self.assertEqual({k: execution['payload'][k] for k in EXECUTION_FIELDS},
                         {'code': '000001', 'quantity': '10', 'amount': '25', 'fees': '1', 'side': 'buy'})

    def test_both_existing_domain_conventions_accept_the_same_batch(self):
        directory = self.private()
        self.collect(directory, upstream())
        result, output = self.emit(directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        for label in ('publication-domain', 'account'):
            domain = hmac.new(b'k' * 32, json.dumps([label, ACCOUNT], separators=(',', ':')).encode(), hashlib.sha256).hexdigest()
            self.sql("UPDATE portfolio_publication.settings SET publication_domain='" + domain + "'")
            run = self.execute(output)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')

    def test_collector_failure_reasons_stop_before_any_publication(self):
        envelope = 'import json, sys\n'
        scenarios = [
            ('missing adapter', None, 'adapter_missing'),
            ('logged out', envelope + "print(json.dumps({'ok': False, 'error': {'code': 'AUTH_REQUIRED', 'exitCode': 77}})); sys.exit(77)", 'auth_required'),
            ('upstream block', envelope + "print(json.dumps({'ok': True, 'data': {'status': 403, 'body': 'UPSTREAM_BLOCK'}}))", 'upstream_blocked'),
        ]
        for name, script, expected in scenarios:
            with self.subTest(name):
                directory = self.private()
                binary = directory / 'bin'
                binary.mkdir(mode=0o700)
                if script is not None:
                    opencli = binary / 'opencli'
                    opencli.write_text(f'#!{sys.executable}\n' + script)
                    opencli.chmod(0o700)
                env = dict(os.environ, PATH=f'{binary}:/usr/bin:/bin:/usr/sbin:/sbin',
                           # Same precondition as the collector tests: neither network channel may answer
                           # here, so an adapter failure stays an adapter failure on any machine.
                           PORTFOLIO_MCP_AUTH='/nonexistent-mcp-auth-for-tests',
                           PORTFOLIO_HUB_URL='http://127.0.0.1:9/mcp/magpie/hub/pi')
                run = subprocess.run([sys.executable, str(COLLECTOR), '--db', str(directory / 'portfolio.sqlite'),
                                      'collect', '--account', ACCOUNT], env=env, capture_output=True, text=True)
                self.assertEqual(run.returncode, 1)
                self.assertEqual(json.loads(run.stdout)['reason'], expected)
                self.assertNotIn('adapter_unavailable_or_upstream_error', run.stdout + run.stderr)
                self.assertEqual(stat.S_IMODE((directory / 'portfolio.sqlite').stat().st_mode), 0o600)
                with contextlib.closing(sqlite3.connect(directory / 'portfolio.sqlite')) as db, db:
                    self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 0)
                    self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 0)
                emitted, out = self.emit(directory)
                self.assertEqual(emitted.returncode, 0, emitted.stderr)
                self.assertEqual(json.loads(emitted.stdout)['emitted'], 0)
                self.assertEqual(self.execute(out).returncode, 0)
                self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '0')

    def test_publication_domain_mismatch_stops_without_writing(self):
        first = self.private()
        db, code, _ = self.collect(first, upstream())
        self.assertEqual(code, 0)
        emitted, script = self.emit(first)
        self.assertEqual(emitted.returncode, 0, emitted.stderr)
        self.assertEqual(self.execute(script).returncode, 0)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')
        self.assertEqual(self.sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='snapshot'"), '1')
        deployed_domain = self.sql('SELECT publication_domain FROM portfolio_publication.settings')

        # A different account derives a different domain; the deployed domain must not move.
        second = self.private()
        db, code, _ = self.collect(second, upstream('other-account'))
        self.assertEqual(code, 0)
        emitted, other = self.emit(second)
        self.assertEqual(emitted.returncode, 0, emitted.stderr)
        self.assertEqual(json.loads(emitted.stdout)['emitted'], 2)
        result = self.execute(other)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('publication domain mismatch', result.stderr)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')
        self.assertEqual(self.sql('SELECT publication_domain FROM portfolio_publication.settings'), deployed_domain)

    def test_quarantined_event_cannot_be_republished(self):
        directory = self.private()
        db, code, _ = self.collect(directory, upstream())
        self.assertEqual(code, 0)
        emitted, script = self.emit(directory)
        self.assertEqual(emitted.returncode, 0, emitted.stderr)
        self.assertEqual(self.execute(script).returncode, 0)
        self.assertEqual(self.sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='execution'"), '1')
        applied = self.run_psql(self.database, IDEMPOTENCY)
        self.assertEqual(applied.returncode, 0, applied.stderr)

        # Model the incident: the withdrawn row is moved to quarantine and removed from events.
        self.sql("INSERT INTO portfolio_publication.quarantined_events(seq,event_id,kind,source_time,payload,published_at,reason)"
                 " SELECT seq,event_id,kind,source_time,payload,published_at,'duplicate' FROM portfolio_publication.events WHERE kind='execution';")
        self.sql("DELETE FROM portfolio_publication.events WHERE kind='execution';")
        retry = self.execute(script)
        self.assertNotEqual(retry.returncode, 0)
        self.assertIn('quarantined event cannot be republished', retry.stderr)
        self.assertEqual(self.sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='execution'"), '0')
        self.assertEqual(self.sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='snapshot'"), '1')
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.quarantined_events'), '1')


if __name__ == '__main__':
    unittest.main()
