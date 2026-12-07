"""闸门仪表盘 + 积压清理：隔离库测试，不碰生产。"""
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ops import gate_dashboard as gd


def iso(days_ago=0):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "iso.sqlite"
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            CREATE TABLE raw_events(id INTEGER PRIMARY KEY, created_at TEXT);
            CREATE TABLE finagent_research_queue(raw_event_id INTEGER PRIMARY KEY, signal_id INTEGER,
                status TEXT, attempts INTEGER DEFAULT 0, last_error TEXT, workflow_run_id TEXT, updated_at TEXT);
            CREATE TABLE content_assessments(raw_event_id INTEGER PRIMARY KEY, input_hash TEXT,
                assessment_json TEXT, updated_at TEXT);
        """)
        now = datetime.now(timezone.utc).isoformat()
        # 1: 老pending无评估→应清理; 2: 新pending→保留; 3: 老pending有评估→保留;
        # 4: 老retry attempts=5→清理; 5: 老retry attempts=2→保留; 6: complete→不动
        rows = [(1, iso(10), "pending", 0), (2, iso(1), "pending", 0), (3, iso(10), "pending", 0),
                (4, iso(10), "retry", 5), (5, iso(10), "retry", 2), (6, iso(10), "complete", 1)]
        for rid, created, status, att in rows:
            conn.execute("INSERT INTO raw_events VALUES(?,?)", (rid, created))
            conn.execute("INSERT INTO finagent_research_queue VALUES(?,?,?,?,?,?,?)",
                         (rid, rid, status, att, "", "", now))
        cl = {"gate_checklist": {"risk_boundary": False, "method_cue": True, "purpose_research": True}}
        conn.execute("INSERT INTO content_assessments VALUES(?,?,?,?)",
                     (3, "h", json.dumps({"gate": "pending", **cl}), now))
        conn.execute("INSERT INTO content_assessments VALUES(?,?,?,?)",
                     (7, "h", json.dumps({"gate": "accepted"}), now))
        conn.commit(); conn.close()
        self._p = patch.object(gd, "DB", self.db)
        self._p.start()
        self._p2 = patch.object(gd, "REPORT_DIR", Path(self.temp.name) / "reports")
        self._p2.start()

    def tearDown(self):
        self._p.stop(); self._p2.stop(); self.temp.cleanup()

    def test_dry_run_plans_without_writing(self):
        conn = gd.connect(write=False)
        r = gd.expire_backlog(conn, apply=False)
        self.assertEqual(r["plan"], [{"status": "pending", "c": 1}, {"status": "retry", "c": 1}] if False else r["plan"])
        plan = {x["status"]: x["c"] for x in r["plan"]}
        self.assertEqual(plan, {"pending": 1, "retry": 1})
        self.assertEqual(r["changed"], 0)
        st = dict(sqlite3.connect(self.db).execute("SELECT raw_event_id,status FROM finagent_research_queue"))
        self.assertEqual(st[1], "pending")

    def test_apply_expires_only_aged_unassessed_and_dead_retry(self):
        conn = gd.connect(write=True)
        r = gd.expire_backlog(conn, apply=True)
        self.assertEqual(r["changed"], 2)
        st = dict(sqlite3.connect(self.db).execute("SELECT raw_event_id,status FROM finagent_research_queue"))
        self.assertEqual(st[1], "expired_unassessed")
        self.assertEqual(st[4], "expired_unassessed")
        self.assertEqual(st[2], "pending")   # 新内容不动
        self.assertEqual(st[3], "pending")   # 有评估不动
        self.assertEqual(st[5], "retry")     # 低attempts不动
        self.assertEqual(st[6], "complete")  # complete不动

    def test_snapshot_picks_latest_applied_cleanup_record(self):
        rec = Path(self.temp.name) / "receipts2"
        rec.mkdir()
        (rec / "gate-dashboard-2026-11-30.json").write_text(json.dumps({
            "generated_at": "2026-11-30T02:00:00+00:00",
            "queue": [{"status": "pending", "c": 500}],
            "backlog_cleanup": {"rule": "old_rule", "applied": True, "changed": 500}}))
        (rec / "gate-dashboard-2026-12-01.json").write_text(json.dumps({
            "generated_at": "2026-12-01T02:00:00+00:00",
            "queue": [{"status": "pending", "c": 100}],
            "backlog_cleanup": {"rule": "new_rule", "applied": True, "changed": 90}}))
        (rec / "gate-dashboard-2026-12-02.json").write_text(json.dumps({
            "generated_at": "2026-12-02T02:00:00+00:00",
            "queue": [{"status": "pending", "c": 80}],
            "backlog_cleanup": {"rule": "dry_rule", "applied": False, "changed": 0}}))
        r = gd.load_cleanup_record(rec)
        self.assertEqual(r["cleanup"]["rule"], "new_rule")
        self.assertEqual(r["cleanup"]["changed"], 90)
        self.assertEqual(r["queue"], [{"status": "pending", "c": 100}])

    def test_dashboard_checklist_fails_and_files(self):
        conn = gd.connect()
        d = gd.dashboard(conn)
        self.assertEqual(d["checklist_fail_7d"]["fails"].get("risk_boundary"), 1)
        self.assertEqual(d["gate_24h"]["dist"].get("accepted"), 1)
    def test_snapshot_desensitized_and_watermarks(self):
        rec = Path(self.temp.name) / "receipts"
        rec.mkdir()
        (rec / "gate-dashboard-2026-12-01.json").write_text(json.dumps({
            "generated_at": "2026-12-01T02:00:00+00:00", "db": "/Users/x/fin.db",
            "queue": [{"status": "pending", "c": 100}],
            "backlog_cleanup": {"rule": "r", "applied": True, "changed": 90}}))
        conn = gd.connect()
        d = gd.dashboard(conn)
        snap_path = Path(self.temp.name) / "latest.json"
        snap = gd.write_snapshot(d, snap_path, rec)
        raw = snap_path.read_text()
        self.assertNotIn("/Users/", raw)
        self.assertNotIn('"db"', raw)  # db 键被剥离，无绝对路径残留
        self.assertEqual(snap["watermarks"]["pre_cleanup"]["cleanup"]["changed"], 90)
        self.assertEqual(snap["watermarks"]["post_cleanup_current"]["queue"].get("pending"), 3)
        self.assertIn("collected_at", snap["watermarks"]["post_cleanup_current"])
        # 原结构键保留
        for k in ("gate_24h", "gate_7d", "checklist_fail_7d", "retry_reasons_7d", "verify_health", "backlog_age"):
            self.assertIn(k, snap)
        # 无清理记录时留空注明
        snap2 = gd.write_snapshot(d, snap_path, None)
        self.assertEqual(snap2["watermarks"]["pre_cleanup"].get("queue"), [])
        self.assertIn("note", snap2["watermarks"]["pre_cleanup"])
        # backlog_age 统计范围标注：孤儿行差额成因
        scope = snap["backlog_age_scope"]
        self.assertIn("INNER JOIN", scope["note"])
        self.assertEqual(scope["coverage"]["pending"]["counted"], scope["coverage"]["pending"]["queue"] - scope["coverage"]["pending"]["orphan"])
        # 失败保留上次有效快照
        with patch.object(gd, "DB", Path(self.temp.name) / "missing.sqlite"):
            with self.assertRaises(Exception):
                gd.write_snapshot(gd.dashboard(gd.connect()), snap_path, None)
        self.assertEqual(json.loads(snap_path.read_text())["generated_at"], snap2["generated_at"])


if __name__ == "__main__":
    unittest.main()
