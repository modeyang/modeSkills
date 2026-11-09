from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.output.reports import render_intraday


class ReportRegressionTest(unittest.TestCase):
    def test_intraday_contains_objective_sections_and_overlay(self) -> None:
        with TemporaryDirectory() as td:
            report = render_intraday(
                report_dir=Path(td),
                min_score=60.0,
                signal_items=[
                    {
                        "score": 82,
                        "objective_impact_score": 82,
                        "objective_confidence": 0.88,
                        "signal_type": "alpha_candidate",
                        "sentiment": "bullish",
                        "author_username": "alpha",
                        "author": "alpha",
                        "author_reliability": 0.8,
                        "author_history_count": 20,
                        "portfolio_exposure_score": 0.78,
                        "portfolio_relevance_score": 0.78,
                        "feedback_multiplier": 1.1,
                        "created_at": "2026-03-28T08:00:00+00:00",
                        "categories": ["sectors"],
                        "tags": ["买入"],
                        "impact_regions": ["A股", "策略"],
                        "impact_sectors": ["新能源"],
                        "impact_tickers": ["300750"],
                        "impact_themes": ["业绩催化"],
                        "text": "看好光伏，建议关注",
                        "matched_positions": [{"ticker": "300750", "name": "宁德时代"}],
                        "matched_themes": ["新能源"],
                        "source_post_id": "123",
                        "action_recommendation": "机会：重点个股进入跟踪，等待确认信号",
                        "link_meta": [],
                        "image_ocr": [],
                        "video_meta": [],
                    }
                ],
            )
            content = report.read_text(encoding="utf-8")
            self.assertIn("高影响事件", content)
            self.assertIn("板块影响", content)
            self.assertIn("重点个股", content)
            self.assertIn("我的组合映射", content)
            self.assertIn("动作建议", content)


if __name__ == "__main__":
    unittest.main()
