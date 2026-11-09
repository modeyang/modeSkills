from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finagent_monitor_v3.analysis.content import (
    assess_content, classify_purpose, get_assessment, save_assessment, safe_source_url,
)
from finagent_monitor_v3.analysis.content_review import content_input
from finagent_monitor_v3.analysis.llm_client import LLMConfig

TEXT = "公司研究：甲公司产能扩张与供需变化。财报披露公司年营收增长百分之二十。由于新增订单覆盖新增产能，预计单位成本下降。假设需求保持增长，若客户砍单则上述判断失效。"
ANSWER = {"purpose": "research", "summary": "作者认为甲公司新增订单可能支持扩产，但依赖需求持续增长。", "claims": [{"claim": "订单支持扩产", "quote": "由于新增订单覆盖新增产能，预计单位成本下降"}], "entities": ["甲公司"], "criteria": {"question": "甲公司产能扩张与供需变化", "evidence": "财报披露公司年营收增长百分之二十", "reasoning": "由于新增订单覆盖新增产能，预计单位成本下降", "conditions": "假设需求保持增长，若客户砍单则上述判断失效"}, "report_date": None}
CFG = LLMConfig(api_key="test-only")


class ContentTests(unittest.TestCase):
    def assess(self, answer=ANSWER, **kwargs):
        with patch("finagent_monitor_v3.analysis.content.chat_json", return_value=answer):
            return assess_content(TEXT, source_url="https://x.com/a/status/1", published_at="2026-10-25T08:00:00+00:00", complete=True, config=CFG, **kwargs)

    def test_original_x_research_can_be_candidate_without_institution(self):
        result = self.assess()
        self.assertEqual(result["gate"], "accepted")
        self.assertEqual(result["verification_status"], "unverified")

    def test_passage_ids_resolve_to_exact_original_not_model_retyped_quotes(self):
        answer = {**ANSWER, "claims": [{"claim": "订单支持扩产", "passage_id": 3}],
                  "criteria": {"question": 1, "evidence": 2, "reasoning": 3, "conditions": 4}}
        result = self.assess(answer)
        self.assertEqual(result["gate"], "accepted")
        self.assertEqual(result["claims"][0]["quote"], "由于新增订单覆盖新增产能，预计单位成本下降。")
        self.assertTrue(result["source_complete"])
        repeated = {**answer, "criteria": {key: 1 for key in ("question", "evidence", "reasoning", "conditions")}}
        self.assertEqual(self.assess(repeated)["gate"], "pending")
        arrays = {**answer, "criteria": {"question": [1], "evidence": [2, 3], "reasoning": [3], "conditions": [4]}}
        self.assertEqual(self.assess(arrays)["gate"], "accepted")
        answer["claims"][0]["passage_id"] = 999
        self.assertEqual(self.assess(answer)["gate"], "pending")

    def test_invented_quote_never_grants_eligibility(self):
        answer = {**ANSWER, "claims": [{"claim": "利润翻倍", "quote": "不存在的利润翻倍原始证据"}]}
        self.assertEqual(self.assess(answer)["gate"], "pending")
        self.assertEqual(self.assess(answer)["summary_kind"], "excerpt")

    def test_missing_conditions_block_research(self):
        answer = {**ANSWER, "criteria": {**ANSWER["criteria"], "conditions": ""}}
        self.assertEqual(self.assess(answer)["gate"], "pending")

    def test_optimistic_sales_assumption_is_not_a_risk_boundary(self):
        text = TEXT + "假设明年销量增长百分之三十，按十倍市销率给出目标价。"
        answer = {**ANSWER, "criteria": {**ANSWER["criteria"], "conditions": "假设明年销量增长百分之三十，按十倍市销率给出目标价。"}}
        with patch("finagent_monitor_v3.analysis.content.chat_json", return_value=answer):
            result = assess_content(text, source_url="https://x.com/a/status/1", published_at="2026-10-25T08:00:00Z", complete=True, config=CFG)
        self.assertEqual(result["gate"], "pending")

    def test_market_view_is_readable_but_not_eligible(self):
        result = self.assess({**ANSWER, "purpose": "market_view"})
        self.assertEqual(result["gate"], "rejected")
        self.assertEqual(result["summary_kind"], "synthesized")

    def test_incomplete_body_never_passes(self):
        with patch("finagent_monitor_v3.analysis.content.chat_json", return_value=ANSWER):
            result = assess_content(TEXT, source_url="https://x.com/a/status/1", published_at="2026-10-25T08:00:00Z", complete=False, config=CFG)
        self.assertEqual(result["gate"], "pending")

    def test_no_model_or_failed_model_remains_pending(self):
        self.assertEqual(assess_content(TEXT, config=LLMConfig(api_key=None))["gate"], "pending")
        with patch("finagent_monitor_v3.analysis.content.chat_json", side_effect=RuntimeError("endpoint down")):
            self.assertEqual(assess_content(TEXT, config=CFG)["gate"], "pending")

    def test_bad_reply_does_not_crash(self):
        for answer in (None, [], {**ANSWER, "entities": 1}, {**ANSWER, "claims": "bad"}):
            with self.subTest(answer=answer):
                self.assertEqual(self.assess(answer)["gate"], "pending")

    def test_report_date_needs_explicit_source_quote(self):
        result = self.assess({**ANSWER, "report_date": "2026-10-01", "report_date_quote": "随便编的日期句子2026-10-01"})
        self.assertIsNone(result["report_date"])

    def test_read_cache_does_not_create_schema_and_text_change_invalidates(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.execute("CREATE TABLE raw_events(id INTEGER PRIMARY KEY)")
            conn.execute("INSERT INTO raw_events VALUES(1)")
            self.assertIsNone(get_assessment(conn, 1, TEXT))
            self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master WHERE name='content_assessments'").fetchone()[0], 0)
            save_assessment(conn, 1, TEXT, self.assess())
            save_assessment(conn, 1, TEXT, self.assess())
            self.assertEqual(conn.execute("SELECT count(*) FROM content_assessments").fetchone()[0], 1)
            self.assertEqual(get_assessment(conn, 1, TEXT)["gate"], "accepted")
            self.assertIsNone(get_assessment(conn, 1, TEXT + "修订"))

    def test_purposes_separate_quotes_from_market_views(self):
        self.assertEqual(classify_purpose("上证指数收盘涨幅1.5%，成交12000亿"), "market_data")
        self.assertEqual(classify_purpose("认为大盘有风险，关注板块轮动"), "market_view")
        self.assertEqual(classify_purpose("创新药公司订单和利润可能增长"), "industry_view")

    def test_urls_reject_scripts_credentials_and_controls(self):
        for value in ("javascript:alert(1)", "https://a:b@example.com", "https://example.com/\n<script>", "https://bad host/test"):
            self.assertFalse(safe_source_url(value))
        self.assertTrue(safe_source_url("https://example.com/research?id=3"))

    def test_fragments_do_not_certify_full_report(self):
        row = {"canonical_text": "研报摘要，详见链接", "link_meta_json": json.dumps([{"status": "ok", "content_excerpt": TEXT}])}
        self.assertFalse(content_input(row)["complete"])
        row["link_meta_json"] = json.dumps([{"status": "ok", "research_body": TEXT, "body_complete": True, "url": "https://example.com/report"}])
        self.assertTrue(content_input(row)["complete"])
        self.assertEqual(content_input(row)["text"], TEXT)

    def test_partial_longform_not_complete(self):
        row = {"canonical_text": "研报", "video_meta_json": json.dumps([{"_longform": {"body": TEXT, "status": "partial"}}])}
        self.assertFalse(content_input(row)["complete"])


if __name__ == "__main__":
    unittest.main()
