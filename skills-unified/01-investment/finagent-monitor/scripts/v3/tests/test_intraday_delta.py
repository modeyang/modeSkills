from __future__ import annotations

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.pipeline import FinAgentPipeline
from finagent_monitor_v3.utils.time import utc_now_iso


class IntradayDeltaTest(unittest.TestCase):
    def _insert_signal(self, pipeline: FinAgentPipeline, *, post_id: str, event_key: str, score: float) -> None:
        now = utc_now_iso()
        conn = pipeline.repo.conn
        cur = conn.execute(
            """
            INSERT INTO raw_events(
                source, source_post_id, source_cursor, author_id, author_username,
                author_name, created_at, fetched_at, raw_json
            ) VALUES(?, ?, NULL, NULL, ?, ?, ?, ?, ?)
            """,
            ("bird", post_id, "alpha", "Alpha", now, now, "{}"),
        )
        raw_event_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO normalized_posts(
                raw_event_id, canonical_text, normalized_text_hash, links_json,
                image_urls_json, video_urls_json, media_meta_json, is_reply,
                is_repost, referenced_post_ids_json
            ) VALUES(?, ?, ?, '[]', '[]', '[]', '{}', 0, 0, '[]')
            """,
            (raw_event_id, f"event {event_key} source {post_id}", post_id),
        )
        evidence = {
            "content_genre": "flash",
            "objective_impact": {
                "objective_impact_score": score,
                "objective_confidence": 0.8,
                "impact_regions": ["A股"],
                "impact_sectors": ["半导体"],
                "impact_tickers": ["688981"],
                "impact_themes": ["国产替代"],
            },
            "portfolio": {},
        }
        conn.execute(
            """
            INSERT INTO fact_signals(
                raw_event_id, event_key, signal_type, sentiment, score, confidence,
                categories_json, tags_json, evidence_json, generated_at
            ) VALUES(?, ?, 'alpha_candidate', 'bullish', ?, 0.8, '[]', '[]', ?, ?)
            """,
            (raw_event_id, event_key, score, json.dumps(evidence), now),
        )
        conn.commit()

    def test_delta_suppresses_reported_signal_and_marks_event_update(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            pipeline = FinAgentPipeline(
                PipelineConfig(
                    db_path=root / "monitor.db",
                    report_dir=root / "reports",
                    portfolio_path=None,
                    enable_feedback_calibration=False,
                    feedback_weights_path=root / "weights.json",
                )
            )
            try:
                self._insert_signal(pipeline, post_id="1", event_key="chip-demand", score=72)
                self._insert_signal(pipeline, post_id="1b", event_key="chip-demand", score=70)
                first, watermark, watermark_id = pipeline._build_intraday_delta()
                self.assertEqual(len(first), 1)
                self.assertEqual(first[0]["report_status"], "新增事件")
                self.assertEqual(first[0]["report_event_source_count"], 2)
                pipeline.repo.record_report_delivery("intraday", watermark, watermark_id, first)

                repeated, _, _ = pipeline._build_intraday_delta()
                self.assertEqual(repeated, [])

                self._insert_signal(pipeline, post_id="2", event_key="chip-demand", score=82)
                update, watermark, watermark_id = pipeline._build_intraday_delta()
                self.assertEqual(len(update), 1)
                self.assertEqual(update[0]["report_status"], "事件更新")
                self.assertIn("新增 1 条来源", update[0]["report_update_reason"])
                self.assertIn("客观分 72.0→82.0", update[0]["report_update_reason"])
                pipeline.repo.record_report_delivery("intraday", watermark, watermark_id, update)

                repeated_update, _, _ = pipeline._build_intraday_delta()
                self.assertEqual(repeated_update, [])
            finally:
                pipeline.close()

    def test_failed_render_does_not_advance_watermark(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            pipeline = FinAgentPipeline(
                PipelineConfig(
                    db_path=root / "monitor.db",
                    report_dir=root / "reports",
                    portfolio_path=None,
                    enable_feedback_calibration=False,
                    feedback_weights_path=root / "weights.json",
                )
            )
            try:
                self._insert_signal(pipeline, post_id="1", event_key="chip-demand", score=72)
                with patch("finagent_monitor_v3.pipeline.render_intraday", side_effect=OSError("disk full")):
                    with self.assertRaises(OSError):
                        pipeline._generate_reports("intraday")
                self.assertEqual(pipeline.repo.get_report_watermark("intraday"), (None, 0))
            finally:
                pipeline.close()


if __name__ == "__main__":
    unittest.main()
