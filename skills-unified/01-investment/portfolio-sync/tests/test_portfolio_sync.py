"""Black-box sync tests using only synthetic data and a Unix-socket PostgreSQL."""
import contextlib
import datetime as dt
import importlib.util
import hashlib
import hmac
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / 'scripts/portfolio_sync.py'


class TargetTest(unittest.TestCase):
    def test_production_target_requires_exact_host_and_tls(self):
        spec = importlib.util.spec_from_file_location('sync_target', SYNC)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        host = 'db.zedehsvacuononzgwvkk.supabase.co'
        env = {'PGHOST':host, 'PGPORT':'5432', 'PGDATABASE':'postgres', 'PGUSER':'writer', 'PGPASSWORD':'synthetic-password', 'PGSSLMODE':'verify-full'}
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(module.connection_target(), (host, '5432', 'postgres', 'writer', 'verify-full'))
            for name, value in (('PGHOST','other.example'), ('PGSSLMODE','require'), ('PGHOSTADDR','127.0.0.1'), ('PGSERVICE','other')):
                with self.subTest(name=name), patch.dict(os.environ, {name:value}), self.assertRaises(ValueError):
                    module.connection_target()
            with patch.object(module, 'TRADINGBOT_HOST', None), self.assertRaises(ValueError):
                module.connection_target()
            with self.assertRaises(ValueError):
                module.connection_target(test_socket=host)


class KeyShapeTest(unittest.TestCase):
    """A 64-hex-character key file must decode to the 32 bytes it represents; raw bytes stay raw."""

    RECORD = {'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[]}
    # Derived from key b'k'*32 with the deployed ["account", "a"] label.
    DOMAIN = '3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='sync-key-')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.db = self.path / 'ledger.sqlite'
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE publication_outbox (seq INTEGER PRIMARY KEY, record TEXT NOT NULL)')
            db.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(self.RECORD),))
        os.chmod(self.db, 0o600)
        self.key = self.path / 'key'
        self.config = self.path / 'config.json'
        self.config.write_text(json.dumps({'position_fields':['code','quantity'], 'execution_fields':['code','quantity'], 'account_fields':[]}))
        os.chmod(self.config, 0o600)

    def emit(self):
        out = self.path / 'out.sql'
        result = subprocess.run(['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config), '--emit-sql', str(out)], capture_output=True, text=True)
        return result, (out.read_text() if result.returncode == 0 else None)

    def test_hex_key_file_decodes_to_the_same_domain_as_its_raw_bytes(self):
        raw = b'k' * 32
        self.key.write_bytes(raw)
        os.chmod(self.key, 0o600)
        result, sql = self.emit()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('$p$' + self.DOMAIN + '$p$', sql)
        raw_sql = sql
        for shape in (raw.hex().encode(), raw.hex().encode() + b'\n', b'  ' + raw.hex().upper().encode() + b' \r\n'):
            with self.subTest(shape=shape):
                self.key.write_bytes(shape)
                os.chmod(self.key, 0o600)
                result, sql = self.emit()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('$p$' + self.DOMAIN + '$p$', sql)
                self.assertEqual(sql, raw_sql)
                self.assertNotIn(raw.hex(), result.stdout + result.stderr)

    def test_ambiguous_printable_key_is_rejected_but_binary_64_bytes_is_accepted(self):
        for data, accepted in ((b'g' * 64, False), (bytes(range(64)), True)):
            self.key.write_bytes(data)
            os.chmod(self.key, 0o600)
            result, _ = self.emit()
            self.assertEqual(result.returncode == 0, accepted)
            self.assertNotIn(data.decode('ascii', errors='replace'), result.stdout + result.stderr)

    def test_raw_binary_key_file_is_used_as_is(self):
        self.key.write_bytes(bytes(range(32)))
        os.chmod(self.key, 0o600)
        result, sql = self.emit()
        self.assertEqual(result.returncode, 0, result.stderr)
        # Literal derived once from the raw 32 bytes, not recomputed here.
        self.assertIn('$p$685b71f56d1dc37f4c0cc63ebed8c572c74e7bffdc00d6fa2369c51ff026c088$p$', sql)

    def test_key_shorter_than_32_bytes_is_refused_without_leaking_it(self):
        self.key.write_bytes(b'0123456789abcdef0123456789abcde')
        os.chmod(self.key, 0o600)
        result, sql = self.emit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(sql)
        self.assertNotIn('0123456789abcdef', result.stdout + result.stderr)


class EmitTest(unittest.TestCase):
    """--emit-sql is offline, but must respect the stored cursor and leave no executably-empty file."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='sync-emit-')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.db = self.path / 'ledger.sqlite'
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE publication_outbox (seq INTEGER PRIMARY KEY AUTOINCREMENT, record TEXT NOT NULL)')
        os.chmod(self.db, 0o600)
        self.key = self.path / 'key'
        self.key.write_bytes(b'k' * 32)
        os.chmod(self.key, 0o600)
        self.config = self.path / 'config.json'
        self.config.write_text(json.dumps({'position_fields':['code','quantity'], 'execution_fields':['code'], 'account_fields':[]}))
        os.chmod(self.config, 0o600)
        self.out = self.path / 'out.sql'

    def record(self, index):
        return {'kind':'execution', 'source_id':'t%d' % index, 'account_id':'a', 'revision':1,
                'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z',
                'proof':{'evidence_sha256':'a' * 64, 'stable_unique_execution_id':True, 'complete':True},
                'execution':{'code':'%06d' % index}}

    def fill(self, count):
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.executemany('INSERT INTO publication_outbox(record) VALUES (?)', [(json.dumps(self.record(i)),) for i in range(1, count + 1)])

    def emit(self, out):
        return subprocess.run(['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key),
                               '--config', str(self.config), '--emit-sql', str(out)], capture_output=True, text=True)

    def test_emit_sql_resumes_after_the_stored_cursor(self):
        self.fill(150)
        first = self.emit(self.out)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(first.stdout)['emitted'], 100)
        self.assertIn('"code":"000001"', self.out.read_text())
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE portfolio_sync_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), cursor INTEGER NOT NULL, fingerprint TEXT NOT NULL)')
            fingerprint = hmac.new(b'k' * 32, json.dumps([json.loads(self.config.read_text()), ['supabase-management', 'zedehsvacuononzgwvkk']], sort_keys=True).encode(), hashlib.sha256).hexdigest()
            db.execute('INSERT INTO portfolio_sync_state VALUES (1,100,?)', (fingerprint,))
        second = self.emit(self.out)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)['emitted'], 50)
        sql = self.out.read_text()
        self.assertNotIn('"code":"000001"', sql)
        self.assertIn('"code":"000101"', sql)
        self.assertIn('"code":"000150"', sql)
        self.assertEqual(sql.count('portfolio_publication.publish('), 50)

    def test_export_refuses_changed_fingerprint_before_writing(self):
        self.fill(1)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE portfolio_sync_state (singleton INTEGER PRIMARY KEY, cursor INTEGER NOT NULL, fingerprint TEXT NOT NULL)')
            db.execute('INSERT INTO portfolio_sync_state VALUES (1, 0, ?)', ('f' * 64,))
        result = self.emit(self.out)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.out.exists())

    def test_direct_states_are_rejected_before_export_or_management_verification(self):
        spec = importlib.util.spec_from_file_location('sync_direct_state', SYNC)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.fill(2)
        config = json.loads(self.config.read_text())
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            _, events, domain = module.pending(db, b'k' * 32, config, 1)
        batch = module.render_sql(events, domain)
        self.out.write_text(batch)
        os.chmod(self.out, 0o600)
        env = {'PGHOST': module.TRADINGBOT_HOST, 'PGPORT': '5432', 'PGUSER': 'writer',
               'PGDATABASE': 'alternate', 'PGSSLMODE': 'verify-full'}
        with patch.dict(os.environ, env, clear=True):
            target = module.connection_target()
            fingerprint = hmac.new(b'k' * 32, json.dumps([config, target], sort_keys=True).encode(), hashlib.sha256).hexdigest()
            for legacy in (False, True):
                with self.subTest(legacy=legacy), contextlib.closing(sqlite3.connect(self.db)) as db, db:
                    db.execute('DROP TABLE IF EXISTS portfolio_sync_state')
                    db.execute('CREATE TABLE portfolio_sync_state (singleton INTEGER PRIMARY KEY, cursor INTEGER NOT NULL, fingerprint TEXT NOT NULL' + ('' if legacy else ', input_fingerprint TEXT') + ')')
                    if legacy:
                        db.execute('INSERT INTO portfolio_sync_state VALUES (1,1,?)', (fingerprint,))
                    else:
                        db.execute('INSERT INTO portfolio_sync_state VALUES (1,1,?,?)', (fingerprint, module.input_fingerprint(b'k' * 32, config)))
                    db.commit()
                    with self.assertRaises(ValueError):
                        module.emit_sql(self.db, self.key, self.config, self.out)
                    with patch.object(module, 'verify_management') as verify, self.assertRaises(ValueError):
                        module.acknowledge(self.db, self.key, self.config, self.out)
                    verify.assert_not_called()
                    self.assertEqual(self.out.read_text(), batch)
                    self.assertEqual(db.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0], 1)

    def test_management_two_batches_and_retry(self):
        spec = importlib.util.spec_from_file_location('sync_management_batches', SYNC)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.fill(101)
        with patch.object(module, 'verify_management') as verify:
            self.assertEqual(module.emit_sql(self.db, self.key, self.config, self.out), 100)
            self.assertEqual(module.acknowledge(self.db, self.key, self.config, self.out), 100)
            self.assertEqual(module.acknowledge(self.db, self.key, self.config, self.out), 0)
            self.assertEqual(module.emit_sql(self.db, self.key, self.config, self.out), 1)
            self.assertIn('000101', self.out.read_text())
            self.assertEqual(module.acknowledge(self.db, self.key, self.config, self.out), 1)
            self.assertEqual(module.acknowledge(self.db, self.key, self.config, self.out), 0)
            self.assertEqual([len(call.args[0]) for call in verify.call_args_list], [100, 1])
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0], 101)

    def test_render_failure_does_not_truncate_the_output_file(self):
        spec = importlib.util.spec_from_file_location('sync_emit', SYNC)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.fill(1)
        self.out.write_text('-- previous render\n')
        os.chmod(self.out, 0o600)
        missing = self.path / 'missing.sql'
        with patch.object(module, 'render_sql', side_effect=ValueError('synthetic render failure')):
            with self.assertRaises(ValueError):
                module.emit_sql(self.db, self.key, self.config, self.out)
            with self.assertRaises(ValueError):
                module.emit_sql(self.db, self.key, self.config, missing)
        self.assertEqual(self.out.read_text(), '-- previous render\n')
        self.assertFalse(missing.exists())

    def test_output_hardlinks_cannot_destroy_inputs(self):
        self.fill(1)
        for source in (self.db, self.key, self.config):
            with self.subTest(source=source.name):
                before = source.read_bytes()
                link = self.path / ('hardlink-' + source.name)
                os.link(source, link)
                self.assertNotEqual(self.emit(link).returncode, 0)
                self.assertEqual(source.read_bytes(), before)

    def test_write_failure_preserves_previous_output(self):
        spec = importlib.util.spec_from_file_location('sync_write', SYNC)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.fill(1)
        self.out.write_text('-- previous\n')
        os.chmod(self.out, 0o600)
        for operation in ('fsync', 'replace'):
            with self.subTest(operation=operation), patch.object(module.os, operation, side_effect=OSError('write failed')):
                with self.assertRaises(OSError):
                    module.emit_sql(self.db, self.key, self.config, self.out)
                self.assertEqual(self.out.read_text(), '-- previous\n')
                self.assertEqual(list(self.path.glob('.portfolio-sql-*')), [])

    def test_emit_output_path_must_be_private_outside_git_and_distinct(self):
        self.fill(1)
        in_git = ROOT / 'emitted-should-not-exist.sql'
        self.addCleanup(lambda: in_git.unlink(missing_ok=True))
        result = self.emit(in_git)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stderr)['reason'], 'emit_failed')
        self.assertFalse(in_git.exists())
        target = self.path / 'target.sql'
        target.write_text('-- keep\n')
        os.chmod(target, 0o600)
        link = self.path / 'link.sql'
        link.symlink_to(target)
        self.assertNotEqual(self.emit(link).returncode, 0)
        self.assertEqual(target.read_text(), '-- keep\n')
        public = self.path / 'public'
        public.mkdir()
        os.chmod(public, 0o755)
        self.assertNotEqual(self.emit(public / 'out.sql').returncode, 0)
        self.assertFalse((public / 'out.sql').exists())
        loose = self.path / 'loose.sql'
        loose.write_text('-- keep\n')
        os.chmod(loose, 0o644)
        self.assertNotEqual(self.emit(loose).returncode, 0)
        self.assertEqual(loose.read_text(), '-- keep\n')
        self.assertNotEqual(self.emit(self.db).returncode, 0)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 1)


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='sync-test-')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        self.env.update(PGHOST=str(self.path), PGPORT='55440', PGUSER=os.environ['USER'], PGDATABASE='postgres', PGPASSWORD='synthetic-password')
        subprocess.run(['initdb', '-D', str(self.path / 'pg'), '-A', 'trust', '--no-instructions'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(['pg_ctl', '-D', str(self.path / 'pg'), '-l', str(self.path / 'pg.log'), '-o', f"-k {self.path} -p 55440 -c listen_addresses=''", 'start'], check=True, stdout=subprocess.DEVNULL)
        self.addCleanup(lambda: subprocess.run(['pg_ctl', '-D', str(self.path / 'pg'), '-m', 'immediate', 'stop'], check=True, stdout=subprocess.DEVNULL))
        self.sql('CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE service_role;')
        subprocess.run(['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', str(ROOT / 'scripts/portfolio_publication.sql')], env=self.env, check=True, stdout=subprocess.DEVNULL)
        self.sql("UPDATE portfolio_publication.settings SET position_fields=ARRAY['code','quantity'], execution_fields=ARRAY['code','quantity'];")
        self.db = self.path / 'ledger.sqlite'
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE publication_outbox (seq INTEGER PRIMARY KEY, record TEXT NOT NULL)')
        os.chmod(self.db, 0o600)
        self.key = self.path / 'key'
        self.key.write_bytes(b'k' * 32)
        os.chmod(self.key, 0o600)
        self.config = self.path / 'config.json'
        self.config.write_text(json.dumps({'position_fields':['code','quantity'], 'execution_fields':['code','quantity'], 'account_fields':[]}))
        os.chmod(self.config, 0o600)

    def sql(self, sql):
        return subprocess.run(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1'], input=sql, env=self.env, text=True, capture_output=True, check=True).stdout.strip()

    def run_sync(self):
        return subprocess.run(['python3', '-c', "import importlib.util,sys; s=importlib.util.spec_from_file_location('sync',sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.sync(*sys.argv[2:5], test_socket=sys.argv[5])", str(SYNC), str(self.db), str(self.key), str(self.config), str(self.path)], env=self.env, text=True, capture_output=True)

    def insert(self, record):
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record),))

    def test_verified_acknowledgement_and_retry_without_password(self):
        for i in range(101):
            self.insert(EmitTest.record(self, i + 1))
        output = self.path / 'batch.sql'
        command = ['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config), '--emit-sql', str(output)]
        ack = ['python3', '-c', "import importlib.util,sys; s=importlib.util.spec_from_file_location('sync',sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); m.acknowledge(*sys.argv[2:6], test_socket=sys.argv[6])", str(SYNC), str(self.db), str(self.key), str(self.config), str(output), str(self.path)]
        env = dict(self.env)
        env.pop('PGPASSWORD')
        self.assertEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run(ack, env=env, capture_output=True).returncode, 0)
        original = output.read_text()
        output.write_text(original + '-- forged acknowledgement\n')
        self.assertNotEqual(subprocess.run(ack, env=env, capture_output=True).returncode, 0)
        output.write_text(original)
        self.assertEqual(subprocess.run(['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-f', str(output)], env=env, capture_output=True).returncode, 0)
        self.sql("UPDATE portfolio_publication.events SET payload = payload || '{\"code\":\"999999\"}'::jsonb WHERE seq=1")
        self.assertNotEqual(subprocess.run(ack, env=env, capture_output=True).returncode, 0)
        self.sql("UPDATE portfolio_publication.events SET payload = payload || '{\"code\":\"000001\"}'::jsonb WHERE seq=1")
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE portfolio_sync_state (singleton INTEGER PRIMARY KEY, cursor INTEGER NOT NULL, fingerprint TEXT NOT NULL, input_fingerprint TEXT, ack_batch TEXT)')
            db.execute("CREATE TRIGGER reject_ack BEFORE INSERT ON portfolio_sync_state BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
        self.assertNotEqual(subprocess.run(ack, env=env, capture_output=True).returncode, 0)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute('SELECT count(*) FROM portfolio_sync_state').fetchone()[0], 0)
            db.execute('DROP TRIGGER reject_ack')
        self.assertEqual(subprocess.run(ack, env=env, capture_output=True).returncode, 0)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0], 100)
        self.assertEqual(subprocess.run(ack, env=env, capture_output=True).returncode, 0)
        wrong_target = dict(env, PGUSER='other')
        self.assertNotEqual(subprocess.run(ack, env=wrong_target, capture_output=True).returncode, 0)
        self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0], 100)

    def test_management_acknowledgement_verifies_fixed_target_and_remote_contents(self):
        spec = importlib.util.spec_from_file_location('sync_management', SYNC)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.insert(EmitTest.record(self, 1))
        output = self.path / 'batch.sql'
        module.emit_sql(self.db, self.key, self.config, output)
        self.sql(output.read_text())
        calls = []

        class Response(io.BytesIO):
            status = 201

        class Opener:
            def open(inner, request, timeout):
                calls.append(request.full_url)
                self.assertEqual(request.get_header('Authorization'), 'Bearer synthetic-token')
                self.assertEqual(timeout, 30)
                data = json.loads(request.data)
                sql = data['query']
                for index in (3, 2, 1):
                    literal = "'" + data['parameters'][index - 1].replace("'", "''") + "'"
                    sql = sql.replace('$' + str(index), literal)
                return Response(json.dumps([{'verified': self.sql(sql) == 't'}]).encode())

        env = {'SUPABASE_ACCESS_TOKEN': 'synthetic-token', 'SUPABASE_PROJECT_REF': 'wrong',
               'HTTPS_PROXY': 'http://wrong.invalid', 'SSL_CERT_FILE': '/wrong', 'PGHOST': 'wrong'}
        with patch.dict(os.environ, env, clear=True), patch.object(module.urllib.request, 'build_opener', return_value=Opener()) as build:
            self.sql("UPDATE portfolio_publication.settings SET publication_domain='wrong'")
            with self.assertRaises(ValueError):
                module.acknowledge(self.db, self.key, self.config, output)
            self.sql("UPDATE portfolio_publication.settings SET publication_domain='" + module.publication_domain(b'k' * 32, 'a', 'publication-domain') + "'")
            self.sql("UPDATE portfolio_publication.events SET payload = payload || '{\"code\":\"999999\"}'::jsonb")
            with self.assertRaises(ValueError):
                module.acknowledge(self.db, self.key, self.config, output)
            self.sql("UPDATE portfolio_publication.events SET payload = payload || '{\"code\":\"000001\"}'::jsonb")
            self.sql("UPDATE portfolio_publication.events SET source_time = '2020-01-01Z'")
            with self.assertRaises(ValueError):
                module.acknowledge(self.db, self.key, self.config, output)
            self.sql("UPDATE portfolio_publication.events SET source_time = '2026-11-02T01:00:00Z'")
            for result in (b'[]', b'[{"verified":1}]', b'not json'):
                class BadOpener:
                    def open(inner, request, timeout):
                        return Response(result)
                with patch.object(module.urllib.request, 'build_opener', return_value=BadOpener()):
                    with self.assertRaises(ValueError):
                        module.acknowledge(self.db, self.key, self.config, output)
            with contextlib.closing(sqlite3.connect(self.db)) as db:
                self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='portfolio_sync_state'").fetchone())
            with patch.object(module.urllib.request, 'build_opener', side_effect=OSError('failure')):
                with self.assertRaises(OSError):
                    module.acknowledge(self.db, self.key, self.config, output)
            self.assertEqual(module.acknowledge(self.db, self.key, self.config, output), 1)
            self.assertTrue(all(url == 'https://api.supabase.com/v1/projects/zedehsvacuononzgwvkk/database/query/read-only' for url in calls))
            handlers = build.call_args.args
            self.assertEqual(handlers[0].proxies, {})
            self.assertIsNone(handlers[2].redirect_request(None, None, 302, '', {}, 'https://wrong.invalid'))
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0], 1)

    def test_target_and_cursor_are_fail_closed(self):
        self.assertEqual(self.run_sync().returncode, 0)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            before = db.execute('SELECT * FROM portfolio_sync_state').fetchone()
        self.env['PGPORT'] = '55441'
        self.assertNotEqual(self.run_sync().returncode, 0)
        self.env['PGPORT'] = '55440'
        self.env['PGHOSTADDR'] = '127.0.0.1'
        self.assertNotEqual(self.run_sync().returncode, 0)
        del self.env['PGHOSTADDR']
        self.env['PGHOST'] = 'example.invalid'
        self.assertNotEqual(self.run_sync().returncode, 0)
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute('SELECT * FROM portfolio_sync_state').fetchone(), before)
        self.env['PGHOST'] = str(self.path)
        self.key.write_bytes(b'x' * 32)
        self.assertNotEqual(self.run_sync().returncode, 0)
        self.key.write_bytes(b'k' * 32)
        cli = subprocess.run(['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config)], env=self.env, capture_output=True)
        self.assertNotEqual(cli.returncode, 0)

    def test_collection_to_publication_and_retry(self):
        spec = importlib.util.spec_from_file_location('collector', ROOT / 'scripts/portfolio_collector.py')
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        db = collector.connect(self.db)
        self.addCleanup(db.close)
        self.sql("UPDATE portfolio_publication.settings SET position_fields=ARRAY['code','quantity','market_value'], execution_fields=ARRAY['code','quantity','amount','fees','side'];")
        self.config.write_text(json.dumps({'position_fields':['code','quantity','market_value'], 'execution_fields':['code','quantity','amount','fees','side'], 'account_fields':[]}))
        account = {'manual':[{'manual_id':'synthetic', 'upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
        positions = {'upload_time':'1767225600', 'position':[{'code':'000001', 'count':'10', 'value':'25'}]}
        trades = {'total':'1', 'page':'1', 'max_page':'1', 'count':'200', 'list':[{'history_id':'t1', 'entry_date':'2026-01-01', 'code':'000001', 'entry_count':'10', 'entry_money':'25', 'fee_total':'1', 'op_name':'买入'}]}
        def collect():
            with patch.object(collector, 'fetch_raw', side_effect=lambda kind, *args: {'accounts':account, 'positions':positions, 'trades':trades}[kind]), contextlib.redirect_stdout(io.StringIO()):
                return collector.collect(db)
        db.execute("CREATE TRIGGER fail_outbox BEFORE INSERT ON publication_outbox BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
        db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            collect()
        self.assertEqual(db.execute('SELECT count(*) FROM observed_snapshots').fetchone()[0], 0)
        self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 0)
        db.execute('DROP TRIGGER fail_outbox')
        db.commit()
        self.assertEqual(collect(), 0)
        self.assertEqual(collect(), 0)
        historical = collector.import_snapshot('synthetic', b'{"date":"2026-10-29","account_id":"synthetic","positions":[]}')
        with db:
            db.execute('INSERT INTO imported VALUES (?,?,?,?,?)', (historical['source_sha256'], 'synthetic', historical['date'], historical['account_id'], json.dumps(historical)))
        self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 1)
        self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 2)
        records = [json.loads(row[0]) for row in db.execute('SELECT record FROM publication_outbox ORDER BY seq')]
        self.assertEqual(records[0]['positions'][0]['market_value'], '25')
        self.assertEqual(records[1]['execution'], {'code':'000001', 'quantity':'10', 'amount':'25', 'fees':'1', 'side':'buy'})
        self.assertEqual(records[1]['proof']['source_consistency'], 'best_effort')
        missing = dict(self.env)
        missing.pop('PGPASSWORD')
        missing.pop('PGPASSFILE', None)
        result = subprocess.run(['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config)], env=missing, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '0')
        self.assertEqual(self.run_sync().returncode, 0)
        db.execute('DELETE FROM portfolio_sync_state')
        db.commit()
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')
        published = json.loads(self.sql("SELECT payload FROM portfolio_publication.events WHERE kind='snapshot'"))
        self.assertEqual(published['positions'], [{'code':'000001', 'quantity':'10', 'market_value':'25'}])
        execution = json.loads(self.sql("SELECT payload FROM portfolio_publication.events WHERE kind='execution'"))
        self.assertEqual({k: execution[k] for k in ('code','quantity','amount','fees','side')}, {'code':'000001', 'quantity':'10', 'amount':'25', 'fees':'1', 'side':'buy'})
        self.assertEqual(execution['source_consistency'], 'best_effort')
        self.assertEqual(published['source_consistency'], 'best_effort')
        trades['list'][0]['code'] = '000002'
        self.assertEqual(collect(), 0)
        self.assertEqual(db.execute('SELECT count(*) FROM trade_conflicts').fetchone()[0], 1)
        self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 2)
        trades['list'][0].pop('history_id')
        self.assertEqual(collect(), 1)
        self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], 2)

    def test_history_numbers_conflict_and_account_domain_end_to_end(self):
        spec = importlib.util.spec_from_file_location('collector_e2e', ROOT / 'scripts/portfolio_collector.py')
        assert spec is not None and spec.loader is not None
        collector = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(collector)
        db = collector.connect(self.db)
        self.addCleanup(db.close)
        account = {'manual':[{'manual_id':'a', 'upload_time':'1767225600'}], 'common':[], 'rzrq':[], 'fund':[]}
        positions = {'upload_time':'1767225600', 'position':[{'code':'000001', 'count':'1e2'}]}
        trades = {'total':'1', 'page':'1', 'max_page':'1', 'count':'200', 'list':[{'history_id':'t1', 'entry_date':'2026-01-01', 'code':'000001', 'entry_count':'1e1'}]}
        def collect():
            with patch.object(collector, 'fetch_raw', side_effect=lambda kind, *args: {'accounts':account, 'positions':positions, 'trades':trades}[kind]), contextlib.redirect_stdout(io.StringIO()) as out:
                result = collector.collect(db)
            return result, json.loads(out.getvalue())
        self.assertEqual(collect()[0], 0)
        self.assertEqual(self.run_sync().returncode, 0)
        original = self.sql('SET ROLE portfolio_reader; SELECT event_id FROM portfolio_publication.current_snapshot()')
        source = self.path / 'history.json'
        source.write_text(json.dumps({'date':'2026-01-02', 'account_id':'a', 'positions_are_calculated':True, 'positions':[{'code':'000001','quantity':'2e1'}]}))
        command = ['python3', str(ROOT / 'scripts/portfolio_collector.py'), '--db', str(self.db), 'import-holdings', str(source), '--enqueue']
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT event_id FROM portfolio_publication.current_snapshot()'), original)
        history = json.loads(self.sql("SET ROLE portfolio_reader; SELECT payload FROM portfolio_publication.snapshots('2026-01-01T16:00:00Z','2026-01-02T16:00:00Z',NULL,NULL,10)"))
        self.assertEqual((history['provenance'], history['verification_status'], history['complete']), ('reconstructed','unconfirmed',False))
        self.assertEqual(history['positions'][0]['quantity'], '20')
        unknown_source = self.path / 'unknown.json'
        unknown_source.write_text(json.dumps({'date':'2026-01-03','account_id':'a','positions':[]}))
        unknown_command = command.copy()
        unknown_command[-2] = str(unknown_source)
        self.assertEqual(subprocess.run(unknown_command, capture_output=True).returncode, 0)
        self.assertEqual(self.run_sync().returncode, 0)
        unknown = json.loads(self.sql("SET ROLE portfolio_reader; SELECT payload FROM portfolio_publication.snapshots('2026-01-02T16:00:00Z','2026-01-03T16:00:00Z',NULL,NULL,10)"))
        self.assertEqual((unknown['provenance'], unknown['verification_status']), ('unknown', 'unconfirmed'))
        before = db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0]
        positions['position'][0]['count'] = 'NaN'
        self.assertEqual(collect()[0], 1)
        self.assertEqual(db.execute('SELECT count(*) FROM publication_outbox').fetchone()[0], before)
        positions['position'][0]['count'] = '1e2'
        trades['list'][0]['entry_count'] = '11'
        trades['list'].append({'history_id':'t2','entry_date':'2026-01-01','code':'000002','entry_count':'3e1'})
        trades['total'] = '2'
        positions['position'][0]['count'] = '101'
        result, status = collect()
        self.assertEqual((result, status['trade_conflicts']), (0, 1))
        self.assertEqual(db.execute('SELECT count(*) FROM observed_trades').fetchone()[0], 2)
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='execution'"), '2')
        self.assertEqual(self.sql("SELECT payload->'positions'->0->>'quantity' FROM portfolio_publication.current_snapshot()"), '101')
        account['manual'][0]['manual_id'] = 'b'
        self.assertEqual(collect()[1]['reason'], 'publication_account_mismatch')
        other_db = self.path / 'other.sqlite'
        with contextlib.closing(sqlite3.connect(other_db)) as other, other:
            other.execute('CREATE TABLE publication_outbox (seq INTEGER PRIMARY KEY, record TEXT NOT NULL)')
            record = {'kind':'snapshot','source_id':'s','account_id':'b','revision':1,'source_time':'2026-01-01T00:00:00Z','fetched_at':'2026-01-01T00:00:00Z','proof':{'evidence_sha256':'a'*64,'provenance':'observed','date_confirmed':True,'complete':True},'positions':[]}
            other.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record),))
        os.chmod(other_db, 0o600)
        original_db, self.db = self.db, other_db
        result = self.run_sync()
        self.db = original_db
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.sql("SELECT payload->'positions'->0->>'quantity' FROM portfolio_publication.current_snapshot()"), '101')

    def test_published_domain_matches_the_deployed_account_label(self):
        self.sql("UPDATE portfolio_publication.settings SET publication_domain='3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e'")
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[]})
        self.assertEqual(self.run_sync().returncode, 0)
        # Deployed remote settings.publication_domain derives from ["account", <account_id>].
        self.assertEqual(self.sql('SELECT publication_domain FROM portfolio_publication.settings'), '3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e')

    def test_hex_key_file_syncs_to_the_deployed_domain(self):
        self.sql("UPDATE portfolio_publication.settings SET publication_domain='3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e'")
        self.key.write_bytes((b'k' * 32).hex().encode() + b'\n')
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[{'code':'000001','quantity':'10'}]})
        first = self.run_sync()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.sql('SELECT publication_domain FROM portfolio_publication.settings'), '3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e')
        # Same key material written as raw bytes keeps the cursor fingerprint; only the file shape changes.
        self.key.write_bytes(b'k' * 32)
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '1')

    def test_export_checks_fingerprint_after_successful_sync(self):
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[]})
        self.assertEqual(self.run_sync().returncode, 0)
        output = self.path / 'batch.sql'
        env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        command = ['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config), '--emit-sql', str(output)]
        self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        self.assertFalse(output.exists())
        self.key.write_bytes(b'x' * 32)
        self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
        self.assertFalse(output.exists())
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0], 1)

    def test_emit_sql_is_offline_deterministic_and_executable(self):
        out = self.path / 'emit.sql'
        offline = {k: v for k, v in self.env.items() if not k.startswith('PG')}
        def emit():
            return subprocess.run(['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config), '--emit-sql', str(out)], env=offline, text=True, capture_output=True)
        self.assertEqual(emit().returncode, 0)
        self.assertNotIn('CREATE TABLE', out.read_text())
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[{'code':'000001','quantity':'10'}]})
        self.insert({'kind':'execution', 'source_id':'t1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'stable_unique_execution_id':True,'complete':True}, 'execution':{'code':'000001','quantity':'10'}})
        self.assertEqual(emit().returncode, 0)
        first = out.read_text()
        self.assertEqual(emit().returncode, 0)
        self.assertEqual(out.read_text(), first)
        self.assertTrue(first.startswith('BEGIN;\n') and first.endswith('COMMIT;\n'))
        self.assertEqual(first.count('portfolio_publication.publish('), 2)
        self.assertIn("$p$3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e$p$", first)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '0')
        for _ in range(2):
            subprocess.run(['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', str(out)], env=self.env, check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(self.sql('SELECT count(*) FROM portfolio_publication.events'), '2')

    def test_empty_emit_path_is_rejected_instead_of_publishing(self):
        self.insert({'kind':'execution', 'source_id':'t1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'stable_unique_execution_id':True,'complete':True}, 'execution':{'code':'000001','quantity':'10'}})
        result = subprocess.run(['python3', str(SYNC), '--db', str(self.db), '--key', str(self.key), '--config', str(self.config), '--emit-sql', ''], env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stderr), {'status':'error', 'reason':'emit_failed'})
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '0')

    def test_render_rejects_dollar_quote_collision(self):
        spec = importlib.util.spec_from_file_location('sync_render', SYNC)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        events = [('e' * 64, 'execution', '2026-11-02T01:00:00+00:00', {'code':'000001', 'quantity':'$p$'})]
        with self.assertRaises(ValueError):
            module.render_sql(events, 'a' * 64)

    def test_confirmed_snapshot_is_published_once_and_private_fields_do_not_escape(self):
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'raw-account-secret', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[{'code':'000001','quantity':'10','broker':'secret'}]})
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.run_sync().returncode, 0)
        result = self.sql('SET ROLE portfolio_reader; SELECT row_to_json(x) FROM portfolio_publication.current_snapshot() x;')
        self.assertNotIn('raw-account-secret', result)
        self.assertNotIn('secret', result)
        self.assertEqual(json.loads(result)['payload']['positions'], [{'code':'000001','quantity':'10'}])
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '1')

    def test_unproven_records_block_the_batch_without_publishing(self):
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[]})
        self.insert({'kind':'execution', 'source_id':'t1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'complete':True}, 'execution':{'code':'000001'}})
        result = self.run_sync()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '0')
        self.assertNotIn('000001', result.stderr)

    def test_transaction_failure_preserves_cursor_for_retry(self):
        self.insert({'kind':'snapshot', 'source_id':'s1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[]})
        self.insert({'kind':'execution', 'source_id':'t1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'stable_unique_execution_id':True,'complete':True}, 'execution':{'code':'000001'}})
        self.sql("UPDATE portfolio_publication.settings SET execution_fields=ARRAY[]::text[];")
        self.assertNotEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '0')
        self.sql("UPDATE portfolio_publication.settings SET execution_fields=ARRAY['code','quantity'];")
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '2')

    def test_commit_without_acknowledgement_is_safe_to_replay(self):
        self.insert({'kind':'execution', 'source_id':'t1', 'account_id':'a', 'revision':1, 'source_time':'2026-11-02T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a' * 64,'stable_unique_execution_id':True,'complete':True}, 'execution':{'code':'000001'}})
        self.assertEqual(self.run_sync().returncode, 0)
        # Model a crash after PostgreSQL commit and before the SQLite acknowledgement.
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.execute('DELETE FROM portfolio_sync_state')
        self.assertEqual(self.run_sync().returncode, 0)
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '1')

    def test_reconstructed_and_partial_snapshots_are_never_published(self):
        for proof in ({'provenance':'reconstructed','date_confirmed':True,'complete':True},
                      {'provenance':'observed','date_confirmed':True,'complete':False}):
            proof['evidence_sha256'] = 'a' * 64
            self.insert({'kind':'snapshot', 'source_id':'s', 'account_id':'a', 'revision':1, 'source_time':'2026-10-29T01:00:00Z', 'fetched_at':'2026-11-02T02:00:00Z', 'proof':proof, 'positions':[]})
            self.assertNotEqual(self.run_sync().returncode, 0)
            with contextlib.closing(sqlite3.connect(self.db)) as db, db:
                db.execute('DELETE FROM publication_outbox')
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100);'), '0')

    def test_older_snapshot_cannot_displace_newer_and_empty_is_valid(self):
        for ident, source in [('new','2026-11-02T01:00:00Z'), ('old','2026-11-01T01:00:00Z')]:
            self.insert({'kind':'snapshot', 'source_id':ident, 'account_id':'a', 'revision':1, 'source_time':source, 'fetched_at':'2026-11-02T02:00:00Z', 'proof':{'evidence_sha256':'a'*64,'provenance':'observed','date_confirmed':True,'complete':True}, 'positions':[], 'reconciliation':'failed'})
        self.assertEqual(self.run_sync().returncode, 0)
        result = json.loads(self.sql('SET ROLE portfolio_reader; SELECT row_to_json(x) FROM portfolio_publication.current_snapshot() x;'))
        self.assertEqual(dt.datetime.fromisoformat(result['source_time']), dt.datetime.fromisoformat('2026-11-02T01:00:00+00:00'))
        self.assertEqual(result['payload']['positions'], [])
        self.assertEqual(result['payload']['reconciliation'], 'failed')
