"""价值优先队列 + 量化闸门清单 的新增测试（隔离临时库，不碰生产数据）。"""
import importlib.util
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "fact_signal_invest_analyzer.py"
sys.path.insert(0, str(ROOT / "v3"))
from finagent_monitor_v3.analysis import content
from finagent_monitor_v3.analysis.llm_client import LLMConfig

SPEC = importlib.util.spec_from_file_location("analyzer_value_queue_test", SCRIPT)
analyzer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analyzer)


def _now_iso(hours_ago=0):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()


class ValuePriorityQueueTests(unittest.TestCase):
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
        """)
        conn.commit()
        conn.close()

    def tearDown(self):
        self.temp.cleanup()

    def add(self, raw_id, *, event_key, author, text, hours_ago):
        with sqlite3.connect(self.db) as conn:
            conn.execute("INSERT INTO raw_events VALUES(?,?,?,?,?,?,?)",
                         (raw_id, author, author, f"post-{raw_id}", "bird", _now_iso(hours_ago), "{}"))
            conn.execute("INSERT INTO fact_signals VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (raw_id, raw_id, event_key, "watch", "neutral", 1, 0.1, "[]", "[]", "{}", _now_iso(hours_ago)))
            conn.execute("INSERT INTO normalized_posts VALUES(?,?,?)", (raw_id, text, "[]"))

    def test_fresh_resonant_event_beats_stale_plain_commentary(self):
        # 旧且无事件词（先入队，FIFO 会先选它）；8 天前仍在默认 12h lookback 外，用 boundary 入队
        self.add(1, event_key="old", author="a1", text="今天心情不错，随便聊聊市场", hours_ago=200)
        # 新鲜 + 3 作者共振 + 硬事件词 + 标的
        for i, author in enumerate(("b1", "b2", "b3"), start=2):
            self.add(i, event_key="hot", author=author, text="甲公司300308公告：新增订单覆盖扩产产能", hours_ago=2)
        rows = analyzer.query_new_signals(self.db, boundary=0)
        self.assertEqual(len(rows), 4)
        self.assertIn(rows[0]["raw_event_id"], (2, 3, 4))
        self.assertEqual(rows[-1]["raw_event_id"], 1)

    def test_resonance_outranks_single_author_same_freshness(self):
        self.add(1, event_key="solo", author="a1", text="乙公司600001公告订单", hours_ago=2)
        for i, author in enumerate(("b1", "b2"), start=2):
            self.add(i, event_key="duo", author=author, text="丙公司产能扩张", hours_ago=2)
        rows = analyzer.query_new_signals(self.db)
        self.assertIn(rows[0]["raw_event_id"], (2, 3))

    def test_pending_still_precedes_retry_even_if_retry_higher_value(self):
        self.add(1, event_key="hot", author="a1", text="公告订单产能300308", hours_ago=1)
        self.add(2, event_key="cold", author="a2", text="闲聊", hours_ago=100)
        analyzer.query_new_signals(self.db, boundary=0)  # enqueue both pending
        analyzer.update_queue(self.db, 1, "retry", error="x")
        rows = analyzer.query_new_signals(self.db, boundary=0)
        self.assertEqual(rows[0]["raw_event_id"], 2)

    def test_dry_run_remains_read_only_with_value_order(self):
        self.add(1, event_key="e", author="a", text="公告", hours_ago=1)
        before = self.db.read_bytes()
        analyzer.query_new_signals(self.db, persist=False)
        self.assertEqual(before, self.db.read_bytes())


TEXT = "公司研究：甲公司产能扩张与供需变化。财报披露公司年营收增长百分之二十。由于新增订单覆盖新增产能，预计单位成本下降。假设需求保持增长，若客户砍单则上述判断失效。"
ANSWER = {"purpose": "research", "summary": "作者认为甲公司新增订单可能支持扩产，但依赖需求持续增长。",
          "claims": [{"claim": "订单支持扩产", "passage_id": 3}], "entities": ["甲公司"],
          "criteria": {"question": 1, "evidence": 2, "reasoning": 3, "conditions": 4}, "report_date": None}
CFG = LLMConfig(api_key="test-only")


class GateChecklistTests(unittest.TestCase):
    def assess(self, answer=ANSWER, text=TEXT, **kwargs):
        with patch("finagent_monitor_v3.analysis.content.chat_json", return_value=answer):
            return content.assess_content(text, source_url="https://x.com/a/status/1",
                                          published_at="2026-10-25T08:00:00+00:00", complete=True, config=CFG, **kwargs)

    def test_accepted_checklist_all_pass_and_persisted(self):
        result = self.assess()
        self.assertEqual(result["gate"], "accepted")
        cl = result["gate_checklist"]
        for key in ("purpose_research", "source_complete", "traceable_source", "published_tz",
                    "has_entities", "criteria_complete", "criteria_distinct_ok", "risk_boundary", "method_cue"):
            self.assertTrue(cl[key], key)
        self.assertEqual(cl["criteria_count"], 4)
        self.assertEqual(result["gate_policy_version"], content.GATE_POLICY_VERSION)
        self.assertEqual(result["criteria_refs"]["evidence"], [2])
        with tempfile.TemporaryDirectory() as td:
            conn = sqlite3.connect(Path(td) / "t.sqlite")
            conn.execute("CREATE TABLE raw_events(id INTEGER PRIMARY KEY)")
            content.save_assessment(conn, 1, TEXT, result)
            loaded = content.get_assessment(conn, 1, TEXT)
            self.assertEqual(loaded["gate_checklist"], cl)

    def test_missing_risk_boundary_shows_exact_failing_criterion(self):
        answer = {**ANSWER, "criteria": {**ANSWER["criteria"], "conditions": None}}
        result = self.assess(answer)
        self.assertEqual(result["gate"], "pending")
        cl = result["gate_checklist"]
        self.assertFalse(cl["risk_boundary"])
        self.assertTrue(cl["criteria_complete"] is False or cl["criteria_count"] < 4)
        self.assertTrue(cl["purpose_research"])

    def test_checklist_never_grants_gate_on_its_own(self):
        # 非 research 即使其余全过也 rejected
        result = self.assess({**ANSWER, "purpose": "market_view"})
        self.assertEqual(result["gate"], "rejected")
        self.assertFalse(result["gate_checklist"]["purpose_research"])


if __name__ == "__main__":
    unittest.main()
