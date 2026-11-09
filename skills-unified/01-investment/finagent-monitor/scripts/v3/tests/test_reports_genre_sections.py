from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.output.reports import render_intraday


class ReportGenreSectionsTest(unittest.TestCase):
    def test_intraday_contains_genre_sections(self) -> None:
        items = [
            {
                "score": 80,
                "objective_impact_score": 80,
                "confidence": 0.8,
                "sentiment": "bullish",
                "signal_type": "alpha_candidate",
                "author_username": "flash_user",
                "author": "Flash",
                "text": "消息：某某涨价",
                "content_genre": "flash",
                "impact_sectors": ["AI"],
                "impact_tickers": [],
                "impact_regions": [],
                "impact_themes": [],
                "matched_positions": [],
                "matched_themes": [],
                "source_post_id": "1",
            },
            {
                "score": 75,
                "objective_impact_score": 75,
                "confidence": 0.7,
                "sentiment": "neutral",
                "signal_type": "watchlist",
                "author_username": "essay_user",
                "author": "Essay",
                "text": "长文开头",
                "content_genre": "essay",
                "longform": {
                    "essay_kind": "thread",
                    "body": "完整小作文正文论述产业链",
                    "status": "ok",
                    "thread_count": 3,
                    "backend": "bird-thread",
                },
                "impact_sectors": ["半导体"],
                "impact_tickers": ["NVDA"],
                "impact_regions": [],
                "impact_themes": [],
                "matched_positions": [],
                "matched_themes": [],
                "source_post_id": "2",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = render_intraday(Path(tmp), items, min_score=60)
            text = path.read_text(encoding="utf-8")
            self.assertIn("## 及时消息 (flash)", text)
            self.assertIn("## 新闻 (news)", text)
            self.assertIn("## 小作文 (essay)", text)
            self.assertIn("完整小作文正文", text)

    def test_intraday_renders_each_signal_detail_once(self) -> None:
        unique_detail = "唯一详情正文，不应在摘要区重复。"
        item = {
            "score": 80,
            "objective_impact_score": 80,
            "confidence": 0.8,
            "sentiment": "bullish",
            "signal_type": "alpha_candidate",
            "author_username": "essay_user",
            "author": "Essay",
            "text": unique_detail,
            "content_genre": "essay",
            "impact_sectors": ["半导体"],
            "impact_tickers": ["NVDA"],
            "impact_regions": [],
            "impact_themes": [],
            "matched_positions": [{"ticker": "NVDA", "name": "Nvidia"}],
            "matched_themes": [],
            "source_post_id": "42",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = render_intraday(Path(tmp), [item], min_score=60)
            text = path.read_text(encoding="utf-8")

        self.assertEqual(text.count(unique_detail), 1)


if __name__ == "__main__":
    unittest.main()
