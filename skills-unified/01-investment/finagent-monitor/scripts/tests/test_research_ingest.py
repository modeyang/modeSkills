import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "fact_signal_invest_analyzer.py"
V3 = ROOT / "v3"
sys.path.insert(0, str(V3))
from finagent_monitor_v3.analysis import content  # noqa: E402, I001  # pyright: ignore[reportMissingImports]
SPEC = importlib.util.spec_from_file_location("finagent_analyzer_under_test", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
analyzer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analyzer)


class DurableResearchQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "isolated.sqlite"
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            CREATE TABLE fact_signals(id INTEGER PRIMARY KEY, raw_event_id INTEGER, event_key TEXT,
                signal_type TEXT, sentiment TEXT, score REAL, confidence REAL,
                categories_json TEXT, tags_json TEXT, evidence_json TEXT, generated_at TEXT);
            CREATE TABLE raw_events(id INTEGER PRIMARY KEY, author_username TEXT, author_name TEXT,
                source_post_id TEXT, source TEXT, created_at TEXT, raw_json TEXT);
            CREATE TABLE normalized_posts(raw_event_id INTEGER, canonical_text TEXT, links_json TEXT);
            CREATE TABLE content_enrichments(raw_event_id INTEGER, content_resolution_json TEXT,
                video_meta_json TEXT, link_meta_json TEXT);
            INSERT INTO fact_signals VALUES(1, 7, 'evt', 'watch', 'neutral', 1, 0.1,
                '[]', '[]', '{}', '2000-01-01');
            INSERT INTO raw_events VALUES(7, 'author', 'Author', 'post-7', 'x-list',
                '2026-10-25T10:00:00+00:00', '{}');
            INSERT INTO normalized_posts VALUES(7, '完整正文', '[]');
        """)
        conn.execute("UPDATE fact_signals SET generated_at=?", (datetime.now(timezone.utc).isoformat(),))
        conn.commit()
        conn.close()

    def tearDown(self):
        self.temp.cleanup()

    def test_only_ids_never_enqueues_or_reopens_other_events(self):
        analyzer.query_new_signals(self.db)
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO raw_events SELECT 8,author_username,author_name,'post-8',source,created_at,raw_json FROM raw_events WHERE id=7")
            conn.execute("INSERT INTO fact_signals SELECT 2,8,event_key,signal_type,sentiment,score,confidence,categories_json,tags_json,evidence_json,generated_at FROM fact_signals WHERE id=1")
        for persist in (False, True):
            self.assertEqual([7], [r['raw_event_id'] for r in analyzer.query_new_signals(self.db, persist=persist, only_ids=[7, 8])])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual([(7, 'pending')], conn.execute('SELECT raw_event_id,status FROM finagent_research_queue').fetchall())

    def test_fixed_boundary_excludes_old_queue_and_retries_new_events(self):
        state = Path(self.temp.name) / "boundary.json"
        analyzer.query_new_signals(self.db)
        analyzer.update_queue(self.db, 7, "rejected")
        with sqlite3.connect(self.db) as conn:
            content.save_assessment(conn, 7, "完整正文", {"version": 1, "policy_version": 4,
                "purpose": "research", "gate": "accepted"})
        self.assertEqual(7, analyzer.new_data_boundary(self.db, state, initialize=True))
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO raw_events SELECT 8,author_username,author_name,'post-8',source,created_at,raw_json FROM raw_events WHERE id=7")
            conn.execute("INSERT INTO fact_signals SELECT 2,8,event_key,signal_type,sentiment,score,confidence,categories_json,tags_json,evidence_json,'2000-01-01' FROM fact_signals WHERE id=1")
            conn.execute("INSERT INTO normalized_posts VALUES(8,'新研究','[]')")
        boundary = analyzer.new_data_boundary(self.db, state, initialize=True)
        self.assertEqual(7, boundary)
        self.assertEqual([8], [x['raw_event_id'] for x in analyzer.query_new_signals(self.db, boundary=boundary, persist=False)])
        self.assertEqual([8], [x['raw_event_id'] for x in analyzer.query_new_signals(self.db, boundary=boundary)])
        analyzer.update_queue(self.db, 8, 'retry')
        self.assertEqual([8], [x['raw_event_id'] for x in analyzer.query_new_signals(self.db, boundary=boundary)])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual('rejected', conn.execute('SELECT status FROM finagent_research_queue WHERE raw_event_id=7').fetchone()[0])

    def test_boundary_uuid_survives_file_rewrite_and_rejects_mismatch_and_regression(self):
        state = Path(self.temp.name) / 'boundary.json'
        self.assertEqual(7, analyzer.new_data_boundary(self.db, state, initialize=True))
        old_identity = json.loads(state.read_text())['db_uuid']
        replacement = self.db.with_suffix('.replacement')
        with sqlite3.connect(self.db) as source, sqlite3.connect(replacement) as target:
            source.backup(target)
        replacement.replace(self.db)
        self.assertEqual(7, analyzer.new_data_boundary(self.db, state, initialize=True))
        self.assertEqual(old_identity, json.loads(state.read_text())['db_uuid'])
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE finagent_research_identity SET db_uuid='different'")
        with self.assertRaisesRegex(RuntimeError, 'does not match'):
            analyzer.new_data_boundary(self.db, state, initialize=True)
        with sqlite3.connect(self.db) as conn:
            conn.execute('UPDATE finagent_research_identity SET db_uuid=?', (old_identity,))
            conn.execute('DELETE FROM raw_events')
        with self.assertRaisesRegex(RuntimeError, 'regressed'):
            analyzer.new_data_boundary(self.db, state, initialize=True)

    def test_legacy_migration_audits_actual_device_inode(self):
        state = Path(self.temp.name) / 'boundary.json'
        state.write_text(json.dumps({'raw_event_id': 7, 'db_identity': [16777231, 460909548]}))
        self.assertEqual(7, analyzer.new_data_boundary(self.db, state, initialize=True))
        saved = json.loads(state.read_text())
        self.assertNotIn('db_identity', saved)
        with sqlite3.connect(self.db) as conn:
            self.assertEqual((16777231, 460909548, 7), conn.execute('SELECT old_device,old_inode,raw_event_boundary FROM finagent_research_identity_audit').fetchone())
            self.assertEqual(saved['db_uuid'], conn.execute('SELECT db_uuid FROM finagent_research_identity').fetchone()[0])

    def test_boundary_preview_fails_closed_before_initialization(self):
        state = Path(self.temp.name) / 'missing.json'
        with self.assertRaisesRegex(RuntimeError, 'not initialized'):
            analyzer.new_data_boundary(self.db, state, initialize=False)
        self.assertFalse(state.exists())

    def test_uses_shared_body_recovery_and_completeness(self):
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE raw_events SET raw_json=? WHERE id=7", (json.dumps({"truncated": True}),))
        conn.execute("INSERT INTO content_enrichments(raw_event_id,video_meta_json) VALUES(7,?)", (
            json.dumps([{"_longform": {"status": "ok", "title": "Full", "body": "recovered full body"}}]),
        ))
        conn.commit()
        conn.close()
        row = analyzer.query_new_signals(self.db)[0]
        self.assertEqual("recovered full body", row["full_text"])
        self.assertTrue(row["complete_source"])

    def test_truncated_canonical_body_is_not_complete(self):
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE normalized_posts SET canonical_text='partial…' WHERE raw_event_id=7")
        conn.commit()
        conn.close()
        self.assertFalse(analyzer.query_new_signals(self.db)[0]["complete_source"])

    def test_low_score_old_candidate_is_queued_and_retry_survives(self):
        first = analyzer.query_new_signals(self.db)
        self.assertEqual([7], [item["raw_event_id"] for item in first])
        analyzer.update_queue(self.db, 7, "retry", error="workflow unavailable")
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE fact_signals SET generated_at='2000-01-01'")
        retry = analyzer.query_new_signals(self.db)
        self.assertEqual([7], [item["raw_event_id"] for item in retry])
        self.assertEqual("https://x.com/i/web/status/post-7", retry[0]["source_url"])
        analyzer.update_queue(self.db, 7, "complete", run_id="run-test")
        self.assertEqual([], analyzer.query_new_signals(self.db))

    def test_dry_run_does_not_create_queue(self):
        before = self.db.read_bytes()
        self.assertEqual(len(analyzer.query_new_signals(self.db, persist=False)), 1)
        self.assertEqual(before, self.db.read_bytes())
        with sqlite3.connect(self.db) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name=?", (analyzer.QUEUE_TABLE,)).fetchone())

    def test_new_pending_candidate_is_not_starved_by_retry(self):
        analyzer.query_new_signals(self.db)
        analyzer.update_queue(self.db, 7, "retry", error="missing evidence")
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO raw_events SELECT 8,author_username,author_name,'post-8',source,created_at,raw_json FROM raw_events WHERE id=7")
            conn.execute("INSERT INTO fact_signals SELECT 2,8,event_key,signal_type,sentiment,score,confidence,categories_json,tags_json,evidence_json,generated_at FROM fact_signals WHERE id=1")
            conn.execute("INSERT INTO normalized_posts VALUES(8,'新研究','[]')")
        self.assertEqual(analyzer.query_new_signals(self.db)[0]["raw_event_id"], 8)

    def test_recovered_research_reopens_a_previously_rejected_source(self):
        analyzer.query_new_signals(self.db)
        analyzer.update_queue(self.db, 7, "rejected", error="old partial content")
        self.assertEqual(analyzer.query_new_signals(self.db), [])
        conn = sqlite3.connect(self.db)
        try:
            content.save_assessment(conn, 7, "完整正文", {"version": 1, "policy_version": 4,
                "purpose": "research", "gate": "accepted"})
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(analyzer.query_new_signals(self.db)[0]["raw_event_id"], 7)

    def test_assessment_cache_uses_canonical_input_hash(self):
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO raw_events VALUES(8, 'a', 'A', 'p8', 'x', '2026-10-25T10:00:00+00:00', '{}')")
        canonical = "canonical source text"
        recovered = "recovered complete research body"
        assessment = {"version": 1, "policy_version": 4, "purpose": "research", "gate": "accepted",
                      "body_sha256": content.body_hash(recovered)}
        content.ensure_content_schema(conn)
        content.save_assessment(conn, 8, canonical, assessment)
        self.assertEqual(assessment, content.get_assessment(conn, 8, canonical))
        self.assertIsNone(content.get_assessment(conn, 8, canonical + " changed"))
        conn.close()

    def test_workflow_requires_nonempty_business_artifacts(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            steps = {}
            for name in ("ingest", "verify", "extract", "knowledge", "signal", "memory", "log"):
                artifact = root / f"{name}.md"
                artifact.write_text(f"{name} completed\n", encoding="utf-8")
                output = root / f"{name}.json"
                output.write_text(json.dumps({"mode": "external_command", "artifacts": [str(artifact)]}), encoding="utf-8")
                steps[name] = {"status": "success", "output_ref": str(output)}
            with self.assertRaisesRegex(RuntimeError, "ingest"):
                analyzer._validate_business_artifacts(steps, kb_root=root, runtime_root=root)
            steps["verify"]["output_ref"] = str(root / "missing.json")
            with self.assertRaisesRegex(RuntimeError, "verify"):
                analyzer._validate_business_artifacts(steps, kb_root=root, runtime_root=root)

    def test_json_source_contract_is_readable_by_bridge(self):
        bridge_spec = importlib.util.spec_from_file_location(
            "finagent_workflow_bridge_under_test", ROOT / "investrag_workflow_bridge.py")
        assert bridge_spec is not None and bridge_spec.loader is not None
        bridge = importlib.util.module_from_spec(bridge_spec)
        bridge_spec.loader.exec_module(bridge)
        payload = {"signal": {"signal_id": 12, "raw_event_id": 7, "full_text": "complete body"},
                   "analysis": {"tier": "A"}}
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            bridge.SOURCE_URI = source  # pyright: ignore[reportAttributeAccessIssue]
            self.assertEqual(payload, bridge.load_payload())

    def test_model_response_log_is_private_and_redacts_key(self):
        from finagent_monitor_v3.analysis.llm_client import _log_response
        with tempfile.TemporaryDirectory() as folder, patch.object(Path, 'home', return_value=Path(folder)):
            _log_response(content.LLMConfig(api_key='private-token'), 'prompt', {'content': 'private-token response'})
            path = Path(folder) / '.finagent/logs/llm-responses.jsonl'
            self.assertEqual(0o600, path.stat().st_mode & 0o777)
            self.assertNotIn('private-token', path.read_text())
            self.assertIn('[REDACTED]', path.read_text())

    def test_invalid_purpose_is_corrected_once_or_stays_pending(self):
        config = content.LLMConfig(api_key='test')
        original = {'purpose': 'explanation instead of enum', 'claims': [], 'summary': 'x', 'entities': []}
        with patch.object(content, 'chat_json', side_effect=[original, {'purpose': 'noise'}]) as call:
            result = content.assess_content('一条足够长的研究材料', config=config)
        self.assertEqual(2, call.call_count)
        self.assertNotEqual('schema_violation', result.get('error_category'))
        with patch.object(content, 'chat_json', side_effect=[original, {'purpose': 'still invalid'}]) as call:
            result = content.assess_content('一条足够长的研究材料', config=config)
        self.assertEqual(2, call.call_count)
        self.assertEqual(('pending', 'schema_violation'), (result['gate'], result['error_category']))

    def test_model_unavailable_stays_pending(self):
        config = content.LLMConfig(api_key='test')
        with patch.object(content, 'chat_json', side_effect=content.LLMCallError('failed')):
            result = content.assess_content('一条足够长的研究材料', config=config)
        self.assertEqual('pending', result['gate'])
        self.assertEqual('model_unavailable', result['error_category'])

    def test_unreadable_card_records_gap_without_hiding_valid_card(self):
        bridge_spec = importlib.util.spec_from_file_location(
            "finagent_bridge_gaps", ROOT / "investrag_workflow_bridge.py")
        assert bridge_spec is not None and bridge_spec.loader is not None
        bridge = importlib.util.module_from_spec(bridge_spec)
        bridge_spec.loader.exec_module(bridge)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            themes = root / '02_knowledge/themes'
            themes.mkdir(parents=True)
            (themes / '坏主题.md').write_text('---\ntitle: [broken\n---\n', encoding='utf-8')
            (themes / '好主题.md').write_text('---\ntype: theme\ntitle: 好主题\n---\n', encoding='utf-8')
            context = {'signal': {'raw_event_id': 42}, 'assessment': {'entities': ['坏主题', '好主题']}, 'body': '坏主题与好主题'}
            with patch.object(bridge, 'KB_ROOT', root), patch.object(bridge, 'context', return_value=context), \
                 patch.object(bridge, '_json_artifact', side_effect=lambda name, value: value):
                result = bridge.run_verify({})[0]
            self.assertEqual(['好主题'], [item['name'] for item in result['identity_matches']])
            self.assertEqual(['坏主题'], [item['name'] for item in result['unresolved']])
            self.assertEqual('引用不可读，未核实身份', result['unresolved'][0]['reason'])
            self.assertEqual('02_knowledge/themes/坏主题.md', result['gaps'][0]['path'])
            self.assertEqual('frontmatter_unreadable', result['gaps'][0]['reason'])
            self.assertEqual((42, ['坏主题']), (result['gaps'][0]['raw_event_id'], result['gaps'][0]['affected_entities']))
            self.assertIn('error', result['gaps'][0])

    def test_metadata_only_harness_output_is_not_success(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "ingest.json"
            output.write_text(json.dumps({"mode": "metadata_only", "artifacts": []}), encoding="utf-8")
            steps = {name: {"status": "success", "output_ref": str(output)}
                     for name in ("ingest", "verify", "extract", "knowledge", "signal", "memory", "log")}
            with self.assertRaisesRegex(RuntimeError, "ingest"):
                analyzer._validate_business_artifacts(steps, kb_root=Path(folder), runtime_root=Path(folder))

    def test_main_returns_complete_busy_contract_when_lock_held(self):
        import fcntl
        import io
        from contextlib import redirect_stdout

        lock_path = self.db.with_suffix(self.db.suffix + ".research.lock")
        with lock_path.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            buf = io.StringIO()
            with patch.object(analyzer, "DB_PATH", self.db), redirect_stdout(buf):
                rc = analyzer.main(["--apply", "--json"])
        self.assertEqual(rc, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["status"], "busy")
        self.assertEqual(payload["accepted_research"], 0)
        self.assertEqual(payload["completed_sources"], 0)
        self.assertEqual(payload["formal_promotions"], 0)
        self.assertEqual(payload["pending_retry"], 0)


if __name__ == "__main__":
    unittest.main()
