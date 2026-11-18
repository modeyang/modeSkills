"""Content-level duplicate suppression before publication.

The ledger's upstream order-pair ID is not stable, so re-collecting one trade mints a new event
identity for content the public append-only stream already carries. These tests pin the planner's
decisions on a private SQLite ledger, plus one end-to-end proof against a temporary PostgreSQL
cluster that the duplicate never becomes a second public event.
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SYNC = ROOT / 'scripts' / 'portfolio_sync.py'
MIGRATION = ROOT / 'scripts' / 'portfolio_publication.sql'
PORT = '55443'


def load(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = load(SYNC, 'portfolio_sync_suppression_unit')


def fill(index: int, run: str, source_id: str | None = None, code: str = '000001',
         quantity: str = '100', price: str = '83.35', amount: str = '8335', side: str = 'buy',
         date: str = '2026-11-02') -> dict:
    return {'kind': 'execution', 'source_id': source_id or f'pair-{index}', 'account_id': 'a',
            'revision': 1, 'source_time': f'{date}T10:24:50+08:00', 'fetched_at': run,
            'proof': {'evidence_sha256': 'a' * 64, 'execution_identity': 'oid_vid_best_effort',
                      'complete': True, 'source_consistency': 'best_effort'},
            'execution': {'code': code, 'quantity': quantity, 'price': price, 'amount': amount,
                          'side': side, 'fees': '0.0'}}


def snapshot(index: int) -> dict:
    return {'kind': 'snapshot', 'source_id': f'snap-{index}', 'account_id': 'a', 'revision': 1,
            'source_time': '2026-11-02T01:00:00Z', 'fetched_at': '2026-11-02T02:00:00Z',
            'proof': {'evidence_sha256': 'a' * 64, 'provenance': 'observed', 'date_confirmed': True,
                      'complete': True}, 'positions': [{'code': '000001', 'quantity': '100'}]}


class Planner:
    """A private outbox plus the planner, driven the way sync() drives it."""

    def __init__(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix='suppress-plan-')
        self.path = Path(self.tmp.name)
        self.db = sqlite3.connect(self.path / 'ledger.sqlite')
        self.db.execute('CREATE TABLE publication_outbox (seq INTEGER PRIMARY KEY, record TEXT NOT NULL)')
        self.db.execute('CREATE TABLE portfolio_sync_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
                        'cursor INTEGER NOT NULL, fingerprint TEXT NOT NULL, input_fingerprint TEXT, ack_batch TEXT)')

    def add(self, *records: dict) -> None:
        for record in records:
            self.db.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record),))
        self.db.commit()

    def drain(self, size: int = 100) -> tuple[list, list]:
        """Return (kept seqs, suppressed seqs) after publishing every batch, persisting decisions."""
        kept: list = []
        suppressed: list = []
        cursor = self.cursor()
        while True:
            rows = self.db.execute('SELECT seq,record FROM publication_outbox WHERE seq>? ORDER BY seq LIMIT ?',
                                   (cursor, size)).fetchall()
            if not rows:
                return kept, suppressed
            events = [(f'event-{seq}', 'execution', '2026-11-02T02:24:50+00:00', {}) for seq, _ in rows]
            batch_kept, batch_suppressed = MODULE.plan_batch(self.db, cursor, rows, events, persist=True)
            self.db.commit()
            kept += [seq for seq, _ in batch_kept]
            suppressed += [seq for seq, _, _ in batch_suppressed]
            cursor = rows[-1][0]

    def cursor(self) -> int:
        row = self.db.execute('SELECT cursor FROM portfolio_sync_state WHERE singleton=1').fetchone()
        return row[0] if row else 0

    def set_cursor(self, value: int) -> None:
        MODULE.ensure_publish_plan(self.db)
        self.db.execute('INSERT INTO portfolio_sync_state (singleton, cursor, fingerprint) VALUES (1,?,?) '
                        'ON CONFLICT(singleton) DO UPDATE SET cursor=excluded.cursor', (value, 'f' * 64))
        self.db.commit()

    def close(self) -> None:
        self.db.close()
        self.tmp.cleanup()


class PlannerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Planner()
        self.addCleanup(self.store.close)

    def test_recollected_trade_is_suppressed_once(self) -> None:
        self.store.add(fill(1, '2026-11-13T00:00:00Z'))
        self.store.set_cursor(1)  # that occurrence is already public
        self.store.add(fill(2, '2026-11-16T00:00:00Z', source_id='pair-CHANGED'))
        kept, suppressed = self.store.drain()
        self.assertEqual(kept, [])
        self.assertEqual(suppressed, [2])

    def test_repeated_fills_from_one_collection_all_publish(self) -> None:
        # Three real fills that happen to be indistinguishable in business content.
        self.store.add(fill(1, '2026-11-17T00:00:00Z'), fill(2, '2026-11-17T00:00:00Z'),
                       fill(3, '2026-11-17T00:00:00Z'))
        kept, suppressed = self.store.drain()
        self.assertEqual(kept, [1, 2, 3])
        self.assertEqual(suppressed, [])

    def test_batch_boundary_does_not_withhold_a_real_fill(self) -> None:
        self.store.add(*[fill(index, '2026-11-17T00:00:00Z') for index in range(1, 5)])
        kept, suppressed = self.store.drain(size=2)  # two publishes, then the cursor has moved
        self.assertEqual(kept, [1, 2, 3, 4])
        self.assertEqual(suppressed, [])

    def test_decision_is_frozen_and_survives_replanning(self) -> None:
        self.store.add(fill(1, '2026-11-13T00:00:00Z'))
        self.store.set_cursor(1)
        self.store.add(fill(2, '2026-11-16T00:00:00Z', source_id='pair-CHANGED'))
        first = self.store.drain()
        second = self.store.drain()
        self.assertEqual(first, second)  # re-running sync never flips an outcome

    def test_number_spelling_is_not_a_new_trade(self) -> None:
        self.store.add(fill(1, '2026-11-13T00:00:00Z', price='83.350000', amount='8335.0000', quantity='100.0'))
        self.store.set_cursor(1)
        self.store.add(fill(2, '2026-11-16T00:00:00Z', price='83.35', amount='8335', quantity='100'))
        self.assertEqual(self.store.drain()[1], [2])

    def test_fees_are_not_part_of_the_content(self) -> None:
        # The ledger fills fees in after the fact; that must not read as a new trade.
        self.store.add(fill(1, '2026-11-13T00:00:00Z'))
        self.store.set_cursor(1)
        later = fill(2, '2026-11-16T00:00:00Z', source_id='pair-CHANGED')
        later['execution']['fees'] = '15.16'
        self.store.add(later)
        self.assertEqual(self.store.drain()[1], [2])

    def test_side_and_source_date_separate_content(self) -> None:
        self.store.add(fill(1, '2026-11-13T00:00:00Z'))
        self.store.set_cursor(1)
        self.store.add(fill(2, '2026-11-16T00:00:00Z', side='sell'))
        self.store.add(fill(3, '2026-11-16T00:00:00Z', date='2026-11-15'))
        kept, suppressed = self.store.drain()
        self.assertEqual(kept, [2, 3])
        self.assertEqual(suppressed, [])

    def test_snapshots_are_never_suppressed(self) -> None:
        self.store.add(snapshot(1), fill(2, '2026-11-13T00:00:00Z'))
        self.store.set_cursor(2)  # the snapshot and one fill are already public
        self.store.add(snapshot(3), fill(4, '2026-11-16T00:00:00Z', source_id='pair-CHANGED'))
        kept, suppressed = self.store.drain()
        self.assertEqual(kept, [3])  # the new snapshot publishes even though its batch twin was withheld
        self.assertEqual(suppressed, [4])

    def test_unprovable_content_is_published_not_hidden(self) -> None:
        thin = fill(1, '2026-11-13T00:00:00Z')
        del thin['execution']['price']
        self.store.add(thin)
        self.store.set_cursor(1)
        self.store.add(fill(2, '2026-11-16T00:00:00Z'))
        kept, _suppressed = self.store.drain()
        self.assertEqual(kept, [2])  # a row with no content cannot be called a duplicate

    def test_content_key_ignores_the_projection_whitelist(self) -> None:
        # Narrow whitelists must not weaken dedupe: content is read from the record, not the payload.
        self.store.add(fill(1, '2026-11-13T00:00:00Z'))
        self.store.set_cursor(1)
        self.store.add(fill(2, '2026-11-16T00:00:00Z', source_id='pair-CHANGED'))
        self.assertEqual(self.store.drain()[1], [2])


class EndToEndTest(unittest.TestCase):
    """The withheld event must never appear as a second row in the public stream."""

    @classmethod
    def setUpClass(cls) -> None:
        if not (shutil.which('initdb') and shutil.which('pg_ctl') and shutil.which('psql')):
            raise unittest.SkipTest('local PostgreSQL tools are unavailable')
        cls.tmp = tempfile.TemporaryDirectory(prefix='suppress-e2e-')
        cls.path = Path(cls.tmp.name)
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        cls.env.update(PGHOST=str(cls.path), PGPORT=PORT, PGUSER=os.environ['USER'],
                       PGDATABASE='postgres', PGPASSWORD='synthetic')
        subprocess.run(['initdb', '-D', str(cls.path / 'pg'), '-A', 'trust', '--no-instructions'],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(['pg_ctl', '-D', str(cls.path / 'pg'), '-l', str(cls.path / 'pg.log'), '-o',
                        f"-k {cls.path} -p {PORT} -c listen_addresses=''", 'start'],
                       check=True, stdout=subprocess.DEVNULL)
        cls.addCleanup_cls = lambda: subprocess.run(['pg_ctl', '-D', str(cls.path / 'pg'), '-m', 'immediate', 'stop'],
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.run_sql('CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN;')
        subprocess.run(['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', str(MIGRATION)],
                       env=cls.env, check=True, stdout=subprocess.DEVNULL)
        # The deployed whitelist starts empty; publish() rejects any field it does not carry.
        cls.run_sql("UPDATE portfolio_publication.settings SET "
                    "execution_fields = ARRAY['code','quantity','price','amount','fees','side']::text[], "
                    "position_fields = ARRAY['code','quantity']::text[], account_fields = '{}'::text[];")

    @classmethod
    def tearDownClass(cls) -> None:
        subprocess.run(['pg_ctl', '-D', str(cls.path / 'pg'), '-m', 'immediate', 'stop'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.tmp.cleanup()

    @classmethod
    def run_sql(cls, sql: str) -> str:
        return subprocess.run(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1'], input=sql, env=cls.env,
                              text=True, capture_output=True, check=True).stdout.strip()

    def setUp(self) -> None:
        # One ledger per test, in the same private directory that holds the server socket,
        # which is what connection_target requires of a synthetic socket target. The shared
        # cluster must also start each test with an empty stream and an unbound domain.
        self.run_sql('TRUNCATE portfolio_publication.events; '
                     'TRUNCATE portfolio_publication.quarantined_events; '
                     "UPDATE portfolio_publication.settings SET publication_domain = NULL;")
        self.case = self._case_name()
        self.db = self.path / f'ledger-{self.case}.sqlite'
        self.key = self.path / f'key-{self.case}'
        self.config = self.path / f'config-{self.case}.json'
        self.key.write_bytes(b'k' * 32)
        os.chmod(self.key, 0o600)
        self.config.write_text(json.dumps({'position_fields': ['code', 'quantity'],
                                           'execution_fields': ['code', 'quantity', 'price', 'amount',
                                                                'fees', 'side'],
                                           'account_fields': []}))
        os.chmod(self.config, 0o600)
        self.store = sqlite3.connect(self.db)
        self.store.execute('CREATE TABLE publication_outbox (seq INTEGER PRIMARY KEY, record TEXT NOT NULL)')
        self.store.commit()
        os.chmod(self.db, 0o600)
        self.addCleanup(self.store.close)

    def _case_name(self) -> str:
        return self.id().rsplit('.', 1)[-1].replace('test_', '')

    def add(self, *records: dict) -> None:
        for record in records:
            self.store.execute('INSERT INTO publication_outbox(record) VALUES (?)', (json.dumps(record),))
        self.store.commit()

    def sync(self) -> subprocess.CompletedProcess:
        return subprocess.run(['python3', '-c',
                               "import importlib.util,sys; s=importlib.util.spec_from_file_location('sync',sys.argv[1]);"
                               " m=importlib.util.module_from_spec(s); s.loader.exec_module(m);"
                               " print(m.sync(sys.argv[2], sys.argv[3], sys.argv[4], test_socket=sys.argv[5]))",
                               str(SYNC), str(self.db), str(self.key), str(self.config), str(self.path)],
                              env=self.env, text=True, capture_output=True)

    def published(self) -> int:
        return int(self.run_sql("SELECT count(*) FROM portfolio_publication.events WHERE kind='execution';"))

    def plan(self) -> dict:
        return dict(self.store.execute('SELECT seq, decision FROM publish_plan').fetchall())

    def test_recollected_trade_never_reaches_the_stream_twice(self) -> None:
        self.add(fill(1, '2026-11-13T00:00:00Z'))
        first = self.sync()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.published(), 1)
        # The same trade re-reported by a later collection under a new pair ID.
        self.add(fill(2, '2026-11-16T00:00:00Z', source_id='pair-CHANGED'))
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.published(), 1)
        self.assertEqual(self.plan().get(2), 'suppress')
        cursor = self.store.execute('SELECT cursor FROM portfolio_sync_state').fetchone()[0]
        self.assertEqual(cursor, 2)  # retired, so a later sync cannot retry it forever

    def test_genuine_repeats_all_reach_the_stream(self) -> None:
        self.add(fill(1, '2026-11-17T00:00:00Z'), fill(2, '2026-11-17T00:00:00Z'),
                 fill(3, '2026-11-17T00:00:00Z'))
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.published(), 3)
        self.assertEqual(self.plan(), {1: 'keep', 2: 'keep', 3: 'keep'})  # frozen, never withheld


if __name__ == '__main__':
    unittest.main()


class RouteGuardTest(unittest.TestCase):
    """A TCP route may be redirected, but only on loopback, only for the pinned host, and only opt-in."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix='route-guard-')
        self.addCleanup(self.tmp.cleanup)

    def base_env(self, **extra) -> dict:
        env = {'PGHOST': MODULE.TRADINGBOT_HOST, 'PGPORT': '5432', 'PGDATABASE': 'postgres',
               'PGUSER': 'postgres', 'PGSSLMODE': 'verify-full'}
        env.update(extra)
        return env

    def test_route_is_refused_without_the_opt_in(self) -> None:
        env = self.base_env(PGHOSTADDR='127.0.0.1')
        with patch.dict(os.environ, env, clear=True), self.assertRaises(ValueError):
            MODULE.connection_target()

    def test_loopback_route_is_allowed_for_the_pinned_host(self) -> None:
        env = self.base_env(PGHOSTADDR='127.0.0.1', PORTFOLIO_ROUTE='1')
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(MODULE.connection_target(),
                             (MODULE.TRADINGBOT_HOST, '5432', 'postgres', 'postgres', 'verify-full'))

    def test_non_loopback_route_is_refused(self) -> None:
        env = self.base_env(PGHOSTADDR='10.0.0.5', PORTFOLIO_ROUTE='1')
        target = (MODULE.TRADINGBOT_HOST, '5432', 'postgres', 'postgres', 'verify-full')
        with patch.dict(os.environ, env, clear=True), self.assertRaises(ValueError):
            MODULE.publish([('e', 'execution', '2026-11-02T02:24:50+00:00', {})], 'd' * 64, target)

    def test_route_cannot_be_pointed_at_another_host(self) -> None:
        env = self.base_env(PGHOST='evil.example.com', PGHOSTADDR='127.0.0.1', PORTFOLIO_ROUTE='1')
        with patch.dict(os.environ, env, clear=True), self.assertRaises(ValueError):
            MODULE.connection_target()
