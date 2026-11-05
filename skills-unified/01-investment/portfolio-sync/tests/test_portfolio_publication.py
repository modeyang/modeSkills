"""Local PostgreSQL contract tests; no network or account data."""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'scripts/portfolio_publication.sql'


class PublicationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='publication-test-')
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        cls.env.update(PGHOST=cls.tmp.name, PGPORT='55439', PGUSER=os.environ['USER'], PGDATABASE='postgres')
        subprocess.run(['initdb', '-D', cls.tmp.name + '/db', '-A', 'trust', '--no-instructions'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(['pg_ctl', '-D', cls.tmp.name + '/db', '-l', cls.tmp.name + '/server.log', '-o', f"-k {cls.tmp.name} -p 55439 -c listen_addresses=''", 'start'], check=True, stdout=subprocess.DEVNULL)
        cls.addClassCleanup(cls.stop_server)
        cls.sql('CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; CREATE ROLE service_role NOLOGIN;')
        cls.sql("ALTER DATABASE postgres SET portfolio_publication.domain = '" + 'a' * 64 + "'")
        subprocess.run(['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-f', str(MIGRATION)], env=cls.env, check=True, stdout=subprocess.DEVNULL)
        cls.sql('GRANT portfolio_reader TO authenticated; GRANT USAGE ON SCHEMA portfolio_publication TO authenticated; GRANT EXECUTE ON FUNCTION portfolio_publication.current_snapshot() TO authenticated;')
        subprocess.run(['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-f', str(MIGRATION)], env=cls.env, check=True, stdout=subprocess.DEVNULL)
        subprocess.run(['psql', '-X', '-v', 'ON_ERROR_STOP=1', '-f', str(ROOT / 'scripts/portfolio_idempotency_migration.sql')], env=cls.env, check=True, stdout=subprocess.DEVNULL)
        cls.sql("UPDATE portfolio_publication.settings SET execution_fields=ARRAY['code','quantity'], position_fields=ARRAY['code','quantity'], account_fields=ARRAY[]::text[];")

    @classmethod
    def stop_server(cls):
        subprocess.run(['pg_ctl', '-D', cls.tmp.name + '/db', '-m', 'immediate', 'stop'], stdout=subprocess.DEVNULL, check=True)
        cls.tmp.cleanup()

    @classmethod
    def sql(cls, sql, check=True):
        result = subprocess.run(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', sql], env=cls.env, text=True, capture_output=True)
        if check and result.returncode:
            raise AssertionError(result.stderr)
        return result

    def assert_rejected(self, sql, message):
        result = self.sql(sql, False)
        self.assertNotEqual(result.returncode, 0, sql)
        self.assertIn(message, result.stderr)
        return result

    def test_publication_is_readable_by_reader_but_not_anonymous(self):
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('e1', 'execution', '2026-01-02T00:00:00Z', '{\"code\":\"000001\",\"quantity\":\"10\"}');")
        result = self.sql("SET ROLE portfolio_reader; SELECT payload FROM portfolio_publication.changes(0, 100) WHERE event_id='e1';")
        self.assertEqual(json.loads(result.stdout), {'code': '000001', 'quantity': '10'})
        for role in ('anon', 'authenticated'):
            for call in ('changes(0,10)', 'executions(now(),now(),NULL,NULL,10)', 'snapshots(now(),now(),NULL,NULL,10)', 'current_snapshot()'):
                self.assert_rejected(f'SET ROLE {role}; SELECT * FROM portfolio_publication.{call};', 'permission denied')
        self.assert_rejected("SET ROLE portfolio_reader; SELECT portfolio_publication.publish('e2', 'execution', now(), '{}');", 'permission denied')

    def test_historical_corrections_are_visible_after_cursor_and_date_search_is_separate(self):
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('initial', 'execution', '2026-01-01Z', '{}');")
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('late', 'execution', '2025-01-01Z', '{\"code\":\"000002\"}');")
        changes = self.sql("SET ROLE portfolio_reader; SELECT event_id FROM portfolio_publication.changes((SELECT seq FROM portfolio_publication.changes(0,100) WHERE event_id='initial'), 100) WHERE event_id='late';").stdout.splitlines()
        self.assertEqual(changes, ['late'])
        result = self.sql("SET ROLE portfolio_reader; SELECT event_id FROM portfolio_publication.executions('2025-01-01Z','2025-01-02Z',NULL,NULL,10);")
        self.assertEqual(result.stdout.strip(), 'late')
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('late', 'execution', '2025-01-01Z', '{\"code\":\"000002\"}');")
        self.assert_rejected("SET ROLE service_role; SELECT portfolio_publication.publish('late', 'execution', '2025-01-01Z', '{}');", 'event id conflict')

    def test_execution_identity_and_quarantine_prevent_replay(self):
        payload = '{"execution_id":"synthetic-execution","code":"000001"}'
        call = f"SELECT portfolio_publication.publish('identity-event','execution','2026-01-01Z','{payload}');"
        self.sql(call)
        self.sql(call)
        self.assert_rejected(f"SELECT portfolio_publication.publish('different-event','execution','2026-01-01Z','{payload}');", 'portfolio_execution_identity_unique')
        self.sql("INSERT INTO portfolio_publication.quarantined_events (seq,event_id,kind,source_time,payload,published_at,reason) VALUES (999999,'retired-event','execution','2026-01-01Z','{\"execution_id\":\"retired-execution\"}',now(),'duplicate');")
        self.assert_rejected("SELECT portfolio_publication.publish('retired-event','execution','2026-01-01Z','{}');", 'quarantined event cannot be republished')
        self.assert_rejected("SELECT portfolio_publication.publish('other-retired','execution','2026-01-01Z','{\"execution_id\":\"retired-execution\"}');", 'quarantined event cannot be republished')
        self.assert_rejected("INSERT INTO portfolio_publication.events(event_id,kind,source_time,payload) VALUES ('other-retired','execution','2026-01-01Z','{\"execution_id\":\"retired-execution\"}');", 'quarantined event cannot be republished')

    def test_snapshot_visibility_and_provenance(self):
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('observed', 'snapshot', '2026-10-31Z', '{\"snapshot_id\":\"s1\",\"revision\":1,\"fetched_at\":\"2026-10-31T00:00:00Z\",\"provenance\":\"observed\",\"date_confirmed\":true,\"complete\":true,\"positions\":[{\"code\":\"000001\",\"quantity\":\"3\"}]}');")
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('estimate', 'snapshot', '2026-11-01Z', '{\"snapshot_id\":\"s2\",\"revision\":1,\"fetched_at\":\"2026-11-01T00:00:00Z\",\"provenance\":\"reconstructed\",\"date_confirmed\":false,\"complete\":true,\"positions\":[]}');")
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT event_id FROM portfolio_publication.current_snapshot();').stdout.strip(), 'observed')
        self.assert_rejected("SET ROLE service_role; SELECT portfolio_publication.publish('bad', 'snapshot', now(), '{\"snapshot_id\":\"s3\",\"revision\":1,\"fetched_at\":\"2026-11-01T00:00:00Z\",\"provenance\":\"observed\",\"date_confirmed\":true,\"complete\":true,\"positions\":[{\"broker\":\"hidden\"}]}');", 'unsupported position field')
        self.assert_rejected("SET ROLE service_role; SELECT portfolio_publication.publish('nested', 'execution', now(), '{\"code\":{\"secret\":\"hidden\"}}');", 'nested fields are not allowed')
        self.assert_rejected("SET ROLE service_role; SELECT portfolio_publication.publish('disabled', 'execution', now(), '{\"price\":\"1.00\"}');", 'unsupported execution field')
        self.assert_rejected("SET ROLE service_role; SELECT portfolio_publication.publish('false-confirmation', 'snapshot', now(), '{\"snapshot_id\":\"s4\",\"revision\":1,\"fetched_at\":\"2026-11-01T00:00:00Z\",\"provenance\":\"reconstructed\",\"date_confirmed\":true,\"complete\":true,\"positions\":[]}');", 'invalid snapshot')
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('correction', 'snapshot', '2026-10-31Z', '{\"snapshot_id\":\"s1\",\"revision\":2,\"fetched_at\":\"2026-11-02T00:00:00Z\",\"provenance\":\"reconstructed\",\"date_confirmed\":false,\"complete\":true,\"positions\":[]}');")
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.current_snapshot();').stdout.strip(), '0')
        self.assert_rejected("SET ROLE service_role; SELECT portfolio_publication.publish('older-duplicate', 'snapshot', '2026-10-31Z', '{\"snapshot_id\":\"s1\",\"revision\":1,\"fetched_at\":\"2026-10-31T00:00:00Z\",\"provenance\":\"observed\",\"date_confirmed\":true,\"complete\":true,\"positions\":[]}');", 'snapshot revision conflict')
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('newer-first', 'snapshot', '2026-10-30Z', '{\"snapshot_id\":\"out-of-order\",\"revision\":2,\"fetched_at\":\"2026-11-02T00:00:00Z\",\"provenance\":\"reconstructed\",\"date_confirmed\":false,\"complete\":true,\"positions\":[]}');")
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('older-later', 'snapshot', '2026-10-30Z', '{\"snapshot_id\":\"out-of-order\",\"revision\":1,\"fetched_at\":\"2026-10-30T00:00:00Z\",\"provenance\":\"observed\",\"date_confirmed\":true,\"complete\":true,\"positions\":[]}');")
        self.assertEqual(self.sql('SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.current_snapshot();').stdout.strip(), '0')

    def test_projection_and_optional_anonymous_access(self):
        self.sql("SET ROLE service_role; SELECT portfolio_publication.publish('projection','execution',now(),'{\"code\":\"000001\",\"quantity\":\"5\"}');")
        self.sql("UPDATE portfolio_publication.settings SET execution_fields=ARRAY['code'];")
        try:
            result = self.sql("SET ROLE portfolio_reader; SELECT payload FROM portfolio_publication.changes(0,100) WHERE event_id='projection';")
            self.assertEqual(json.loads(result.stdout), {'code': '000001'})
            self.sql('GRANT USAGE ON SCHEMA portfolio_publication TO anon; GRANT EXECUTE ON FUNCTION portfolio_publication.changes(bigint,integer) TO anon;')
            self.assertEqual(self.sql("SET ROLE anon; SELECT payload->>'code' FROM portfolio_publication.changes(0,100) WHERE event_id='projection';").stdout.strip(), '000001')
            self.assert_rejected("SET ROLE anon; SELECT portfolio_publication.publish('no','execution',now(),'{}');", 'permission denied')
        finally:
            self.sql("REVOKE ALL ON SCHEMA portfolio_publication FROM anon; REVOKE ALL ON FUNCTION portfolio_publication.changes(bigint,integer) FROM anon; UPDATE portfolio_publication.settings SET execution_fields=ARRAY['code','quantity'];")

    def test_concurrent_commit_order_and_rollback(self):
        slow = subprocess.Popen(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', "BEGIN; SET ROLE service_role; SELECT portfolio_publication.publish('slow','execution','2026-01-01Z','{}'); SELECT pg_sleep(2); COMMIT;"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if self.sql("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND granted;").stdout.strip() == '1':
                    break
                time.sleep(.02)
            else:
                self.fail('publisher did not acquire lock')
            fast = subprocess.Popen(['psql', '-X', '-qAt', '-v', 'ON_ERROR_STOP=1', '-c', "SET ROLE service_role; SELECT portfolio_publication.publish('fast','execution','2024-01-01Z','{}');"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(self.sql("SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0, 100) WHERE event_id IN ('slow','fast');").stdout.strip(), '0')
            self.assertEqual(slow.wait(timeout=5), 0)
            self.assertEqual(fast.wait(timeout=5), 0)
            result = self.sql("SET ROLE portfolio_reader; SELECT event_id FROM portfolio_publication.changes(0,100) WHERE event_id IN ('slow','fast') ORDER BY seq;")
            self.assertEqual(result.stdout.splitlines(), ['slow', 'fast'])
            self.sql("BEGIN; SET ROLE service_role; SELECT portfolio_publication.publish('rolled','execution',now(),'{}'); ROLLBACK;")
            self.assertEqual(self.sql("SET ROLE portfolio_reader; SELECT count(*) FROM portfolio_publication.changes(0,100) WHERE event_id='rolled';").stdout.strip(), '0')
        finally:
            if slow.poll() is None:
                slow.kill()
                slow.wait()


if __name__ == '__main__':
    unittest.main()
