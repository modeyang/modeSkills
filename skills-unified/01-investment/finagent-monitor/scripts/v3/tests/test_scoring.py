from __future__ import annotations

import sys
from pathlib import Path
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.scoring import make_fact_signal
from finagent_monitor_v3.models import NormalizedPost


class ScoringRegressionTest(unittest.TestCase):
    def _sample_post(self) -> NormalizedPost:
        return NormalizedPost(
            raw_event_id=1,
            source="bird",
            source_post_id="p1",
            created_at="2026-03-28T08:00:00+00:00",
            text="看好 光伏 板块，考虑 买入 300750",
            canonical_text="看好 光伏 板块，考虑 买入 300750",
            normalized_text_hash="abcd1234" * 8,
            links=["https://example.com/news/1"],
        )

    def test_feedback_weights_can_change_score(self) -> None:
        post = self._sample_post()
        portfolio = {
            "positions": [{"ticker": "300750", "name": "宁德时代", "aliases": [], "type": "A"}],
            "themes": {"新能源": ["光伏", "储能"]},
        }

        base = make_fact_signal(
            post,
            seen_count_before_insert=0,
            portfolio=portfolio,
            feedback_multiplier=1.0,
            author_username="alpha",
            feedback_weights={"global_multiplier": 1.0},
        )

        boosted = make_fact_signal(
            post,
            seen_count_before_insert=0,
            portfolio=portfolio,
            feedback_multiplier=1.0,
            author_username="alpha",
            feedback_weights={
                "global_multiplier": 1.05,
                "author_adjustments": {"alpha": 1.08},
                "theme_adjustments": {"sectors": 1.05, "新能源": 1.06},
                "tag_adjustments": {"买入": 1.07},
            },
        )

        self.assertGreater(boosted.score, base.score)
        self.assertGreater(boosted.evidence.get("feedback_multiplier", 1.0), 1.0)

    def test_objective_score_is_independent_from_portfolio(self) -> None:
        post = self._sample_post()
        portfolio_a = {
            "positions": [{"ticker": "300750", "name": "宁德时代", "aliases": [], "type": "A"}],
            "themes": {"新能源": ["光伏", "储能"]},
        }
        portfolio_b = {
            "positions": [{"ticker": "600519", "name": "贵州茅台", "aliases": [], "type": "A"}],
            "themes": {"消费": ["白酒", "消费"]},
        }

        signal_a = make_fact_signal(post, 0, portfolio=portfolio_a)
        signal_b = make_fact_signal(post, 0, portfolio=portfolio_b)

        self.assertEqual(signal_a.score, signal_b.score)
        self.assertNotEqual(
            signal_a.evidence["portfolio"]["portfolio_exposure_score"],
            signal_b.evidence["portfolio"]["portfolio_exposure_score"],
        )

    def test_explicit_ticker_enters_objective_impact(self) -> None:
        signal = make_fact_signal(self._sample_post(), 0, portfolio={"positions": [], "themes": {}})
        objective = signal.evidence.get("objective_impact", {})
        self.assertIn("300750", objective.get("impact_tickers", []))
        self.assertIn("新能源", objective.get("impact_sectors", []))

    def test_sector_only_text_does_not_force_ticker(self) -> None:
        post = NormalizedPost(
            raw_event_id=2,
            source="bird",
            source_post_id="p2",
            created_at="2026-03-28T08:00:00+00:00",
            text="继续观察半导体和AI板块热度扩散",
            canonical_text="继续观察半导体和AI板块热度扩散",
            normalized_text_hash="ffff1234" * 8,
            links=[],
        )

        signal = make_fact_signal(post, 0, portfolio={"positions": [], "themes": {}})
        objective = signal.evidence.get("objective_impact", {})
        self.assertIn("半导体", objective.get("impact_sectors", []))
        self.assertIn("AI", objective.get("impact_sectors", []))
        self.assertEqual(objective.get("impact_tickers", []), [])


if __name__ == "__main__":
    unittest.main()
