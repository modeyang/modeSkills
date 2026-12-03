"""簇代表评估：同件转发继承结论，不重复深评、不重复入库、不伪造引用。"""
import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "v3"))
from finagent_monitor_v3.analysis import content

SPEC = importlib.util.spec_from_file_location("analyzer_cluster_rep_test", ROOT / "fact_signal_invest_analyzer.py")
analyzer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analyzer)

REP_TEXT = "❗【天风电新】机器人：中美管控相继落地，重视T链全球化与国产本体自主大脑价值-1130。商务部公告细则落地，出口管制清单调整，产能与订单影响测算如下。"
FWD_TEXT = "🌞【天风电新】机器人：中美管控相继落地，重视t链全球化与国产本体自主大脑价值-1130。商务部公告细则落地，出口管制清单调整，产能与订单影响测算如下。"
OTHER_TEXT = "【天风电新】光伏供给侧出清深度：硅料价格拐点判断，颗粒硅成本曲线与石英砂供给瓶颈测算，与机器人无关。"

REP_ASSESS = {"version": 1, "policy_version": 4, "purpose": "research", "gate": "accepted",
              "summary": "s", "summary_kind": "synthesized", "claims": [{"claim": "c", "quote": "q"}],
              "criteria": {"question": "q1"}, "entities": ["e"], "verification_status": "unverified"}


class ClusterRepresentativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "iso.sqlite"
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            CREATE TABLE raw_events(id INTEGER PRIMARY KEY, author_username TEXT, author_name TEXT,
                source_post_id TEXT, source TEXT, created_at TEXT, raw_json TEXT);
            CREATE TABLE fact_signals(id INTEGER PRIMARY KEY, raw_event_id INTEGER, event_key TEXT,
                signal_type TEXT, sentiment TEXT, score REAL, confidence REAL,
                categories_json TEXT, tags_json TEXT, evidence_json TEXT, generated_at TEXT);
            CREATE TABLE normalized_posts(raw_event_id INTEGER, canonical_text TEXT, links_json TEXT);
        """)
        now = datetime.now(timezone.utc).isoformat()
        for rid, text in ((1, REP_TEXT), (2, FWD_TEXT), (3, OTHER_TEXT)):
            conn.execute("INSERT INTO raw_events VALUES(?,?,?,?,?,?,?)", (rid, f"a{rid}", f"a{rid}", f"p{rid}", "bird", now, "{}"))
            conn.execute("INSERT INTO fact_signals VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (rid, rid, "evt_same", "watch", "neutral", 1, .1, "[]", "[]", "{}", now))
            conn.execute("INSERT INTO normalized_posts VALUES(?,?,?)", (rid, text, "[]"))
        content.save_assessment(conn, 1, REP_TEXT, {**REP_ASSESS, "body_sha256": content.body_hash(REP_TEXT)})
        conn.commit(); conn.close()
        self._patch = patch.object(analyzer, "DB_PATH", self.db)
        self._patch.start()

    def tearDown(self):
        self._patch.stop(); self.temp.cleanup()

    def _sig(self, rid, text):
        return {"raw_event_id": rid, "event_key": "evt_same", "canonical_text": text,
                "full_text": text, "complete_source": True,
                "source_url": f"https://x.com/a{rid}/status/p{rid}",
                "post_created_at": "2026-12-03T01:00:00+00:00"}

    def test_forward_inherits_without_llm_call(self):
        with patch.object(content, "assess_content", side_effect=AssertionError("不得重复深评")):
            r = analyzer.assess_research_candidate(self._sig(2, FWD_TEXT), persist=True)
        self.assertEqual(r["gate"], "accepted")
        self.assertEqual(r["summary_kind"], "cluster_inherited")
        self.assertEqual(r["cluster_inherited_from"], 1)
        self.assertEqual(r["claims"], [])
        self.assertEqual(r["criteria"], {})

    def test_different_report_same_cluster_key_still_deep_evals(self):
        # event_key 相同但正文是另一份报告（防误继承）：必须走深评
        called = {}
        def fake_assess(text, **kw):
            called["yes"] = True
            return {**REP_ASSESS, "gate": "pending", "summary_kind": "excerpt", "claims": [], "criteria": {}}
        with patch.object(content, "assess_content", side_effect=fake_assess):
            analyzer.assess_research_candidate(self._sig(3, OTHER_TEXT), persist=True)
        self.assertIn("yes", called)

    def test_inherited_cache_hit_on_second_run(self):
        with patch.object(content, "assess_content", side_effect=AssertionError("不得深评")):
            analyzer.assess_research_candidate(self._sig(2, FWD_TEXT), persist=True)
            r2 = analyzer.assess_research_candidate(self._sig(2, FWD_TEXT), persist=True)
        self.assertEqual(r2["summary_kind"], "cluster_inherited")

    def test_rejected_representative_also_inherited(self):
        conn = sqlite3.connect(self.db)
        content.save_assessment(conn, 1, REP_TEXT, {**REP_ASSESS, "gate": "rejected",
                                                   "body_sha256": content.body_hash(REP_TEXT)})
        conn.commit(); conn.close()
        with patch.object(content, "assess_content", side_effect=AssertionError("不得深评")):
            r = analyzer.assess_research_candidate(self._sig(2, FWD_TEXT), persist=True)
        self.assertEqual(r["gate"], "rejected")
        self.assertEqual(r["summary_kind"], "cluster_inherited")


if __name__ == "__main__":
    unittest.main()
