#!/usr/bin/env python3
"""Replicate a verified producer outbox to the publication SQL contract."""
import argparse
import ctypes
import ctypes.util
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path

# TradingBot direct database host verified via Supabase MCP list_projects.
TRADINGBOT_HOST = 'db.zedehsvacuononzgwvkk.supabase.co'
TRADINGBOT_REF = TRADINGBOT_HOST.removeprefix('db.').removesuffix('.supabase.co')
MANAGEMENT_TARGET = ('supabase-management', TRADINGBOT_REF)

FIELDS = {'execution_fields': {'code', 'quantity', 'price', 'amount', 'fees', 'side'},
          'position_fields': {'code', 'quantity', 'cost', 'price', 'market_value'},
          'account_fields': {'assets', 'cash', 'liabilities', 'currency'}}


def private_location(p):
    if p.parent.is_symlink() or p.parent.stat().st_mode & 0o077:
        raise ValueError('private directory required')
    if subprocess.run(['git', '-C', str(p.parent), 'rev-parse', '--is-inside-work-tree'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise ValueError('private files must be outside Git')


def private_file(path):
    p = Path(path).expanduser().absolute()
    if p.is_symlink() or not p.is_file() or p.stat().st_mode & 0o077:
        raise ValueError('private file required')
    private_location(p)
    return p


def private_output(path):
    """The output may not exist yet; whatever exists there must still be a private regular file."""
    p = Path(path).expanduser().absolute()
    if p.is_symlink() or (p.exists() and (not p.is_file() or p.stat().st_mode & 0o077)):
        raise ValueError('private file required')
    private_location(p)
    return p


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('invalid timestamp')
    parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('timezone required')
    return parsed.astimezone(dt.UTC).isoformat()


def project(row, fields):
    if not isinstance(row, dict):
        raise ValueError('invalid record')
    result = {}
    for field in fields:
        if field not in row:
            continue
        value = row[field]
        if value is not None:
            if type(value) is not str:
                raise ValueError('invalid field')
            if field == 'code':
                valid = bool(re.fullmatch(r'[0-9]{6}', value))
            elif field == 'side':
                valid = value in ('buy', 'sell')
            elif field == 'currency':
                valid = value in ('CNY', 'HKD', 'USD')
            else:
                valid = bool(re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value))
            if not valid:
                raise ValueError('invalid field')
        result[field] = value
    return result


def event(record, key, config):
    if not isinstance(record, dict):
        raise ValueError('invalid record')
    kind, identity, account = (record.get(k) for k in ('kind', 'source_id', 'account_id'))
    rev = record.get('revision')
    if kind not in ('snapshot', 'execution') or not all(type(x) is str and x for x in (identity, account)) or type(rev) is not int or not 1 <= rev <= 999999999:
        raise ValueError('invalid identity')
    proof = record.get('proof')
    if not isinstance(proof, dict) or not isinstance(proof.get('evidence_sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', proof['evidence_sha256']):
        raise ValueError('missing proof')
    source_time = timestamp(record.get('source_time'))
    fetched = timestamp(record.get('fetched_at'))
    def pseudonym(*parts):
        return hmac.new(key, json.dumps(parts, ensure_ascii=True, separators=(',', ':')).encode(), hashlib.sha256).hexdigest()
    object_id = pseudonym('object', kind, account, identity)
    event_id = pseudonym('event', kind, account, identity, rev)
    payload = {'revision': rev, 'fetched_at': fetched, 'source': 'ledger', 'schema_version': 1}
    if 'source_consistency' in proof:
        if proof['source_consistency'] != 'best_effort':
            raise ValueError('invalid source consistency')
        payload['source_consistency'] = 'best_effort'
    if kind == 'snapshot':
        provenance = proof.get('provenance')
        historical = provenance in ('reconstructed', 'unknown') and proof.get('verification_status') == 'unconfirmed' and proof.get('date_confirmed') is False and proof.get('complete') is False
        if not historical and not (provenance == 'observed' and proof.get('date_confirmed') is True and proof.get('complete') is True):
            raise ValueError('snapshot not eligible')
        positions = record.get('positions')
        if not isinstance(positions, list) or any(not isinstance(row, dict) or not isinstance(row.get('code'), str) or not re.fullmatch(r'[0-9]{6}', row['code']) for row in positions):
            raise ValueError('positions missing or invalid')
        payload.update(snapshot_id=object_id, provenance=provenance, date_confirmed=not historical, complete=not historical,
                       positions=[project(row, config['position_fields']) for row in positions])
        if historical:
            payload['verification_status'] = 'unconfirmed'
        if 'account' in record:
            payload['account'] = project(record['account'], config['account_fields'])
        if record.get('reconciliation') in ('passed', 'failed', 'unknown'):
            payload['reconciliation'] = record['reconciliation']
    else:
        if (proof.get('stable_unique_execution_id') is not True and not (proof.get('execution_identity') in ('oid_vid_best_effort', 'history_id_best_effort') and proof.get('source_consistency') == 'best_effort')) or proof.get('complete') is not True:
            raise ValueError('execution not eligible')
        if not isinstance(record.get('execution'), dict) or not isinstance(record['execution'].get('code'), str) or not re.fullmatch(r'[0-9]{6}', record['execution']['code']):
            raise ValueError('invalid execution')
        payload.update(execution_id=object_id, completeness='complete')
        payload.update(project(record.get('execution'), config['execution_fields']))
    return event_id, kind, source_time, payload


def publication_domain(key, account, label="account"):
    """Must match the value already deployed remotely; never rewrite the remote domain."""
    return hmac.new(key, json.dumps([label, account], ensure_ascii=True, separators=(',', ':')).encode(), hashlib.sha256).hexdigest()


def config_file(path):
    config = json.loads(path.read_text())
    if not isinstance(config, dict) or set(config) != set(FIELDS):
        raise ValueError('invalid config')
    for name, allowed in FIELDS.items():
        fields = config[name]
        if not isinstance(fields, list) or any(type(x) is not str for x in fields) or len(set(fields)) != len(fields) or not set(fields) <= allowed:
            raise ValueError('invalid config')
    return config


def secret_file(path):
    """Accept a key file holding either 64 hex characters or raw bytes; both mean the same key."""
    data = path.read_bytes()
    text = data.strip()
    try:
        hex_encoded = re.fullmatch(r'[0-9a-fA-F]{64}', text.decode('ascii'))
    except UnicodeDecodeError:
        hex_encoded = None
    if not hex_encoded and len(text) == 64 and all(32 <= byte <= 126 for byte in text):
        raise ValueError('invalid key format')
    key = bytes.fromhex(text.decode('ascii')) if hex_encoded else data
    if len(key) < 32:
        raise ValueError('key too short')
    return key


def pending(db, key, config, cursor=0):
    rows = db.execute('SELECT seq,record FROM publication_outbox WHERE seq>? ORDER BY seq LIMIT 100', (cursor,)).fetchall()
    records = [json.loads(raw) for _, raw in rows]
    accounts = {r.get('account_id') for r in records}
    if len(accounts) > 1:
        raise ValueError('multiple publication accounts')
    events = [event(record, key, config) for record in records]
    return rows, events, (tuple(publication_domain(key, next(iter(accounts)), label) for label in ('publication-domain', 'account')) if rows else None)


def publish_statements(events, domains):
    def literal(value):
        if not isinstance(value, str) or '$p$' in value or '$portfolio$' in value:
            raise ValueError('invalid literal')
        return '$p$' + value + '$p$'
    if not events:
        return []
    if isinstance(domains, str):
        domains = (domains, domains)
    if len(domains) != 2 or any(not isinstance(d, str) or not re.fullmatch(r'[0-9a-f]{64}', d) for d in domains):
        raise ValueError('invalid publication domain')
    statements = ["SELECT set_config('portfolio_publication.domain', " + literal(domains[0]) + ', true);']
    for i, (event_id, kind, source_time, payload) in enumerate(events):
        body = json.dumps(payload, ensure_ascii=True, separators=(',', ':'))
        call = 'portfolio_publication.publish(' + ', '.join((literal(event_id), literal(kind), literal(source_time) + '::timestamptz', literal(body) + '::jsonb')) + ')'
        if i == 0:
            statements.append("DO $portfolio$ DECLARE retried boolean := false; BEGIN LOOP BEGIN PERFORM " + call + "; EXIT; EXCEPTION WHEN raise_exception THEN IF SQLERRM <> 'publication domain mismatch' OR retried THEN RAISE; END IF; PERFORM set_config('portfolio_publication.domain', " + literal(domains[1]) + ", true); retried := true; END; END LOOP; END $portfolio$;")
        else:
            statements.append('SELECT ' + call + ';')
    return statements


def render_sql(events, domain):
    """Render pending events as one executable transaction."""
    return '\n'.join(['BEGIN;'] + publish_statements(events, domain) + ['COMMIT;']) + '\n'


def input_fingerprint(key, config):
    return hmac.new(key, json.dumps(['portfolio-sync-input', config], sort_keys=True).encode(), hashlib.sha256).hexdigest()


def stored_cursor(db, key, config):
    """Check the input identity before exporting any post-cursor records."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='portfolio_sync_state'").fetchone():
        return 0
    columns = {row[1] for row in db.execute('PRAGMA table_info(portfolio_sync_state)')}
    if 'input_fingerprint' in columns:
        row = db.execute('SELECT cursor,fingerprint,input_fingerprint FROM portfolio_sync_state WHERE singleton=1').fetchone()
    else:
        row = db.execute('SELECT cursor,fingerprint FROM portfolio_sync_state WHERE singleton=1').fetchone()
    if not row:
        return 0
    if len(row) == 3 and row[2]:
        valid = hmac.compare_digest(row[2], input_fingerprint(key, config))
    else:
        target = connection_target()
        expected = hmac.new(key, json.dumps([config, target], sort_keys=True).encode(), hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(row[1], expected)
    if not valid:
        raise ValueError('key or configuration changed')
    return row[0]


def emit_sql(db_path, key_path, config_path, out_path):
    db_path, key_path, config_path = map(private_file, (db_path, key_path, config_path))
    out_path = private_output(out_path)
    if out_path.resolve() in {path.resolve() for path in (db_path, key_path, config_path)} or (
        out_path.exists() and any(os.path.samefile(out_path, path) for path in (db_path, key_path, config_path))
    ):
        raise ValueError('output must differ from inputs')
    key, config = secret_file(key_path), config_file(config_path)
    with closing(sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)) as db:
        _, events, domain = pending(db, key, config, stored_cursor(db, key, config))
    # Render first: a failed render must never leave an empty file that psql -f executes with exit 0.
    content = render_sql(events, domain)
    fd, temporary = tempfile.mkstemp(prefix='.portfolio-sql-', dir=out_path.parent)
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, out_path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return len(events)


def connection_target(test_socket=None):
    allowed = {'PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD', 'PGSSLMODE', 'PGSSLROOTCERT'}
    if any(name.startswith('PG') and name not in allowed for name in os.environ):
        raise ValueError('unsupported libpq environment')
    host = os.environ.get('PGHOST', '')
    port = os.environ.get('PGPORT', '5432')
    database = os.environ.get('PGDATABASE', '')
    user = os.environ.get('PGUSER', '')
    if not re.fullmatch(r'[1-9][0-9]{0,4}', port) or int(port) > 65535:
        raise ValueError('invalid port')
    if not all(re.fullmatch(r'[A-Za-z0-9_.-]+', value) for value in (database, user)):
        raise ValueError('invalid database or user')
    if test_socket is not None:
        socket = Path(test_socket)
        if not socket.is_absolute() or host != str(socket) or socket.is_symlink() or not socket.is_dir() or socket.stat().st_mode & 0o077:
            raise ValueError('invalid synthetic socket')
        mode = 'disable'
    else:
        if not TRADINGBOT_HOST or host != TRADINGBOT_HOST or os.environ.get('PGSSLMODE') != 'verify-full':
            raise ValueError('unapproved target or TLS mode')
        mode = 'verify-full'
    return host, port, database, user, mode


def publish(events, domain, target, *, verify_only=False):
    if not verify_only and not os.environ.get('PGPASSWORD'):
        raise ValueError('explicit credentials required')
    library = ctypes.util.find_library('pq')
    if not library:
        libdir = subprocess.run(['pg_config', '--libdir'], capture_output=True, text=True, check=True, timeout=5).stdout.strip()
        library = str(Path(libdir) / ('libpq.dylib' if sys.platform == 'darwin' else 'libpq.so'))
    pq = ctypes.CDLL(library)
    pq.PQstatus.argtypes, pq.PQstatus.restype = [ctypes.c_void_p], ctypes.c_int
    pq.PQfinish.argtypes = [ctypes.c_void_p]
    pq.PQexecParams.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p,
                                ctypes.POINTER(ctypes.c_char_p), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    pq.PQexecParams.restype = ctypes.c_void_p
    pq.PQresultStatus.argtypes, pq.PQresultStatus.restype = [ctypes.c_void_p], ctypes.c_int
    pq.PQclear.argtypes = [ctypes.c_void_p]
    pq.PQconnectdbParams.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_char_p), ctypes.c_int]
    pq.PQconnectdbParams.restype = ctypes.c_void_p
    host, port, database, user, mode = target
    names = (ctypes.c_char_p * 9)(b'host', b'port', b'dbname', b'user', b'sslmode', b'gssencmode', b'connect_timeout', b'password', None)
    values = (ctypes.c_char_p * 9)(host.encode(), port.encode(), database.encode(), user.encode(), mode.encode(), b'disable', b'10', os.environ.get('PGPASSWORD', '').encode() or None, None)
    conn = pq.PQconnectdbParams(names, values, 0)
    if not conn:
        raise ValueError('connection failed')
    try:
        if pq.PQstatus(conn) != 0:
            raise ValueError('connection failed')
        def execute(sql, values=()):
            params = (ctypes.c_char_p * len(values))(*(v.encode() for v in values))
            result = pq.PQexecParams(conn, sql.encode(), len(values), None, params, None, None, 0)
            if not result:
                raise ValueError('transaction failed')
            try:
                if pq.PQresultStatus(result) not in (1, 2):
                    raise ValueError('transaction failed')
            finally:
                pq.PQclear(result)
        execute('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY' if verify_only else 'BEGIN')
        execute("SET LOCAL log_parameter_max_length_on_error = 0")
        if verify_only:
            execute('SELECT 1 / CASE WHEN EXISTS (SELECT 1 FROM portfolio_publication.settings WHERE singleton AND publication_domain IN ($1, $2)) THEN 1 ELSE 0 END', domain)
            for event_id, kind, source_time, payload in events:
                execute('SELECT 1 / CASE WHEN EXISTS (SELECT 1 FROM portfolio_publication.events WHERE event_id=$1 AND kind=$2 AND source_time=$3::timestamptz AND payload=$4::jsonb) THEN 1 ELSE 0 END',
                        (event_id, kind, source_time, json.dumps(payload, ensure_ascii=True, separators=(',', ':'))))
        else:
            for statement in publish_statements(events, domain):
                execute(statement)
        execute('COMMIT')
    finally:
        pq.PQfinish(conn)


def verify_management(events, domains):
    token = os.environ.get('SUPABASE_ACCESS_TOKEN', '')
    if not token or not re.fullmatch(r'[A-Za-z0-9_.-]+', token):
        raise ValueError('management access token required')
    query = """SELECT EXISTS (
        SELECT 1 FROM portfolio_publication.settings
        WHERE singleton AND publication_domain IN ($1, $2)
    ) AND NOT EXISTS (
        SELECT 1 FROM jsonb_to_recordset($3::jsonb)
            AS expected(event_id text, kind text, source_time timestamptz, payload jsonb)
        WHERE NOT EXISTS (
            SELECT 1 FROM portfolio_publication.events e
            WHERE e.event_id=expected.event_id AND e.kind=expected.kind
              AND e.source_time=expected.source_time AND e.payload=expected.payload
        )
    ) AS verified"""
    expected = [dict(event_id=i, kind=k, source_time=t, payload=p) for i, k, t, p in events]
    body = json.dumps({'query': query, 'parameters': [*domains, json.dumps(expected)]}).encode()
    request = urllib.request.Request(
        'https://api.supabase.com/v1/projects/' + TRADINGBOT_REF + '/database/query/read-only',
        data=body, headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}, method='POST')
    # Ignore proxy and CA environment overrides; never send the token to a redirect target.
    paths = ssl.get_default_verify_paths()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cafile=paths.openssl_cafile, capath=paths.openssl_capath)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context), NoRedirect())
    with opener.open(request, timeout=30) as response:
        result = json.load(response)
        if (response.status not in (200, 201) or not isinstance(result, list) or len(result) != 1
                or not isinstance(result[0], dict) or set(result[0]) != {'verified'}
                or result[0]['verified'] is not True):
            raise ValueError('remote verification failed')


def sync(db_path, key_path, config_path, *, test_socket=None, verify_only=False, batch_path=None):
    management = verify_only and test_socket is None
    target = MANAGEMENT_TARGET if management else connection_target(test_socket)
    db_path, key_path, config_path = map(private_file, (db_path, key_path, config_path))
    key, config = secret_file(key_path), config_file(config_path)
    if test_socket is not None and key != b'k' * 32:
        raise ValueError('synthetic key required')
    fingerprint = hmac.new(key, json.dumps([config, target], sort_keys=True).encode(), hashlib.sha256).hexdigest()
    batch = private_file(batch_path).read_bytes() if verify_only else None
    batch_hash = hmac.new(key, batch, hashlib.sha256).hexdigest() if batch is not None else None
    with closing(sqlite3.connect(str(db_path), timeout=5)) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS portfolio_sync_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), cursor INTEGER NOT NULL, fingerprint TEXT NOT NULL)')
        if 'input_fingerprint' not in {row[1] for row in db.execute('PRAGMA table_info(portfolio_sync_state)')}:
            db.execute('ALTER TABLE portfolio_sync_state ADD COLUMN input_fingerprint TEXT')
        if 'ack_batch' not in {row[1] for row in db.execute('PRAGMA table_info(portfolio_sync_state)')}:
            db.execute('ALTER TABLE portfolio_sync_state ADD COLUMN ack_batch TEXT')
        state = db.execute('SELECT cursor,fingerprint,ack_batch,input_fingerprint FROM portfolio_sync_state WHERE singleton=1').fetchone()
        if state and state[1] != fingerprint:
            # Older direct states were bound to the same fixed host; preserve their fingerprint.
            if management and state[3] and hmac.compare_digest(state[3], input_fingerprint(key, config)):
                fingerprint = state[1]
            else:
                raise ValueError('key or configuration changed')
        cursor = state[0] if state else 0
        if verify_only and state and state[2] and hmac.compare_digest(state[2], batch_hash):
            return 0
        rows, events, domain = pending(db, key, config, cursor)
        if verify_only and (not rows or not hmac.compare_digest(render_sql(events, domain).encode(), batch)):
            raise ValueError('batch mismatch')
        if rows:
            if management:
                verify_management(events, domain)
            else:
                publish(events, domain, target, verify_only=verify_only)
            cursor = rows[-1][0]
        db.execute('INSERT INTO portfolio_sync_state (singleton,cursor,fingerprint,input_fingerprint,ack_batch) VALUES (1,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET cursor=excluded.cursor, input_fingerprint=excluded.input_fingerprint, ack_batch=excluded.ack_batch', (cursor, fingerprint, input_fingerprint(key, config), batch_hash))
        db.commit()
    return len(rows)


def acknowledge(db_path, key_path, config_path, batch_path, *, test_socket=None):
    return sync(db_path, key_path, config_path, test_socket=test_socket, verify_only=True, batch_path=batch_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True)
    parser.add_argument('--key', required=True)
    parser.add_argument('--config', required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--emit-sql', metavar='FILE')
    mode.add_argument('--acknowledge', metavar='FILE')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        # An empty value is a supplied-but-empty path: it must error, never fall through to publishing.
        if args.emit_sql is not None:
            emitted = emit_sql(args.db, args.key, args.config, args.emit_sql)
            print(json.dumps({'status': 'ok', 'emitted': emitted}))
            return 0
        count = (acknowledge(args.db, args.key, args.config, args.acknowledge) if args.acknowledge is not None
                 else sync(args.db, args.key, args.config))
        print(json.dumps({'status': 'ok', 'processed': count}))
        return 0
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError, urllib.error.URLError, json.JSONDecodeError):
        print(json.dumps({'status': 'error', 'reason': 'emit_failed' if args.emit_sql is not None else 'sync_failed'}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
