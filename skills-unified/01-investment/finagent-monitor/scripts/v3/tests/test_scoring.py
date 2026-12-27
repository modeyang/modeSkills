from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.scoring import (
    LEGACY_SCORE_WEIGHTS,
    OBJECTIVE_SCORE_WEIGHTS,
    _is_non_investment_content,
    classify_categories,
    make_fact_signal,
)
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

    def test_a_share_mainline_keywords_classified_into_sectors(self) -> None:
        mainline_keywords = (
            "机器人", "人形机器人", "灵巧手", "具身", "减速器", "丝杠",
            "国产算力", "算力", "光模块", "CPO", "PCB", "铜缆", "液冷",
            "半导体", "存储", "光刻", "工业母机", "商业航天", "固态电池", "核聚变",
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        for idx, kw in enumerate(mainline_keywords, start=10):
            with self.subTest(keyword=kw):
                text = f"测试公司股份：{kw}产业链核心环节验证推进，预计2026年产能释放35.5%"
                cats = classify_categories(text)
                self.assertIn("sectors", cats)
                self.assertNotEqual(cats, ["other"])
                post = NormalizedPost(
                    raw_event_id=idx,
                    source="bird",
                    source_post_id=f"mainline-{idx}",
                    created_at=now_iso,
                    text=text,
                    canonical_text=text,
                    normalized_text_hash=f"{idx:064x}",
                    links=[],
                )
                signal = make_fact_signal(post, seen_count_before_insert=0)
                self.assertGreater(signal.score, 0.0)

    def test_a_share_short_thesis_with_company_and_mainline_not_dropped(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        post = NormalizedPost(
            raw_event_id=99,
            source="bird",
            source_post_id="p-lingqiaoshou",
            created_at=now_iso,
            text="拓邦股份：灵巧手稀缺标的",
            canonical_text="拓邦股份：灵巧手稀缺标的",
            normalized_text_hash="aa" * 32,
            links=[],
        )
        signal = make_fact_signal(post, seen_count_before_insert=0)
        self.assertIn("sectors", signal.categories)
        self.assertNotEqual(signal.categories, ["other"])
        self.assertGreater(signal.score, 0.0)
        objective = signal.evidence.get("objective_impact", {})
        self.assertIn("机器人", objective.get("impact_sectors", []))

    def test_english_noise_regex_filters_rants_without_substring_false_positives(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        noisy_samples = (
            "I won't buy NVDA at this valuation even if AI revenue grows 25.0% in 2026.",
            "I don't think semiconductor earnings matter here, $NVDA looks stretched 12.5%.",
            "It's totally crazy how people chase $TSLA after a 15.0% rally.",
            "Quick rant on semiconductor stocks and $NVDA 2026 earnings guidance.",
            "$NVDA valuation is stretched imo after rising 18.5% this quarter.",
        )
        for idx, text in enumerate(noisy_samples, start=200):
            with self.subTest(sample=text):
                post = NormalizedPost(
                    raw_event_id=idx,
                    source="bird",
                    source_post_id=f"noise-{idx}",
                    created_at=now_iso,
                    text=text,
                    canonical_text=text,
                    normalized_text_hash=f"{idx:064x}",
                    links=[],
                )
                signal = make_fact_signal(post, seen_count_before_insert=0)
                self.assertEqual(signal.score, 0.0)

        # Ensure words containing "rant" (grant/warrant/guarantee) and neutral "This is ..."
        # in normal English research posts are NOT falsely filtered.
        valid_text = (
            "This is a major milestone: $NVDA secured a 5000亿 semiconductor research grant "
            "with warranty and guarantee commitments, boosting AI datacenter earnings by 18.5%."
        )
        valid_post = NormalizedPost(
            raw_event_id=299,
            source="bird",
            source_post_id="valid-grant",
            created_at=now_iso,
            text=valid_text,
            canonical_text=valid_text,
            normalized_text_hash="bb" * 32,
            links=[],
        )
        valid_signal = make_fact_signal(valid_post, seen_count_before_insert=0)
        self.assertGreater(valid_signal.score, 0.0)

        # NON_INVEST_PATTERNS should match case-insensitively and with regex patterns.
        self.assertEqual(_is_non_investment_content("去KTV聊股票")[0], True)
        self.assertEqual(_is_non_investment_content("AI荐股神预测")[0], True)
        self.assertEqual(_is_non_investment_content("今天买多了半导体")[0], True)
        self.assertEqual(_is_non_investment_content("Saw this on FOX.NEWS")[0], True)

    def test_base_score_weights_normalized_and_prevents_inflation(self) -> None:
        self.assertAlmostEqual(sum(OBJECTIVE_SCORE_WEIGHTS.values()), 1.0, places=6)
        self.assertAlmostEqual(sum(LEGACY_SCORE_WEIGHTS.values()), 1.0, places=6)

        now_iso = datetime.now(timezone.utc).isoformat()
        # High-heat low-substance post with image and sentiment hype should NOT inflate to 80+/100.
        hype_post = NormalizedPost(
            raw_event_id=301,
            source="bird",
            source_post_id="hype-1",
            created_at=now_iso,
            text="今天市场大涨3.5%，全面看好AI板块上涨突破利好机会，大家抓紧上车关注起来吧！",
            canonical_text="今天市场大涨3.5%，全面看好AI板块上涨突破利好机会，大家抓紧上车关注起来吧！",
            normalized_text_hash="cc" * 32,
            links=[],
            image_urls=["https://example.com/chart.png"],
        )
        hype_signal = make_fact_signal(hype_post, seen_count_before_insert=0)
        self.assertGreater(hype_signal.score, 0.0)
        self.assertLess(hype_signal.score, 70.0)

        # Substantive multi-evidence research post should still qualify as alpha_candidate (>=70)
        # and score substantially higher than hype posts without capping prematurely.
        research_post = NormalizedPost(
            raw_event_id=302,
            source="bird",
            source_post_id="research-1",
            created_at=now_iso,
            text=(
                "中际旭创(300308) 800G光模块与CPO出货量同比增长45.2%，"
                "A股国产算力与半导体存储链财报业绩超预期，看好毛利率提升机会，关注头部厂商扩产节奏。"
            ),
            canonical_text=(
                "中际旭创(300308) 800G光模块与CPO出货量同比增长45.2%，"
                "A股国产算力与半导体存储链财报业绩超预期，看好毛利率提升机会，关注头部厂商扩产节奏。"
            ),
            normalized_text_hash="dd" * 32,
            links=["https://example.com/report/300308"],
            image_urls=["https://example.com/table.png"],
        )
        research_enrichment = {
            "link_meta": [
                {
                    "status": "ok",
                    "title": "光模块产业链深度调研",
                    "summary": "800G/1.6T 订单能见度延伸至明年",
                }
            ],
            "longform": {
                "status": "ok",
                "body": "深度产业链调研数据与财务测算。" * 20,
            },
        }
        research_signal = make_fact_signal(
            research_post,
            seen_count_before_insert=0,
            enrichment=research_enrichment,
            author_reliability=0.85,
            author_history_count=90,
            content_genre="essay",
        )
        self.assertGreaterEqual(research_signal.score, 70.0)
        self.assertEqual(research_signal.signal_type, "alpha_candidate")
        self.assertGreater(research_signal.score, hype_signal.score + 20.0)


if __name__ == "__main__":
    unittest.main()
