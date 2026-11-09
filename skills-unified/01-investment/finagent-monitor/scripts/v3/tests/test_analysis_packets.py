from __future__ import annotations

import sys
from pathlib import Path
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.packets import build_analysis_packet, should_queue_packet
from finagent_monitor_v3.models import ContentCompleteness, FactSignal, NormalizedPost, SourcePost


class AnalysisPacketTest(unittest.TestCase):
    def _signal(self, *, score: float = 72.0, confidence: float = 0.7) -> FactSignal:
        return FactSignal(
            raw_event_id=1,
            event_key="event:capex",
            signal_type="alpha_candidate",
            sentiment="positive",
            score=score,
            confidence=confidence,
            categories=["semis"],
            tags=["NVDA"],
            evidence={"explanation": "capex surprise", "refs": ["tweet"]},
            generated_at="2026-04-19T09:02:00+00:00",
        )

    def _post(self) -> NormalizedPost:
        return NormalizedPost(
            raw_event_id=1,
            source="bird",
            source_post_id="123",
            created_at="2026-04-19T09:00:00+00:00",
            text="NVDA capex surprise",
            canonical_text="NVDA capex surprise",
            normalized_text_hash="abcd" * 16,
            links=["https://example.com/report"],
        )

    def _source(self) -> SourcePost:
        return SourcePost(
            source="bird",
            source_post_id="123",
            created_at="2026-04-19T09:00:00+00:00",
            fetched_at="2026-04-19T09:01:00+00:00",
            author_id="u1",
            author_username="alpha",
            author_name="Alpha",
            text="NVDA capex surprise",
            raw_payload={"id": "123", "author": {"username": "alpha"}},
        )

    def test_thresholds_gate_packet_queue(self) -> None:
        complete = ContentCompleteness(
            raw_event_id=1,
            score=80.0,
            missing_reasons=[],
            coverage={"links": {"expected": 0, "covered": 0}},
        )

        self.assertTrue(should_queue_packet(self._signal(), complete))
        self.assertFalse(should_queue_packet(self._signal(score=69.9), complete))
        self.assertFalse(should_queue_packet(self._signal(confidence=0.64), complete))
        self.assertFalse(
            should_queue_packet(
                self._signal(),
                ContentCompleteness(raw_event_id=1, score=59.9, missing_reasons=[], coverage={}),
            )
        )

    def test_packet_contains_evidence_refs_and_tweet_url(self) -> None:
        complete = ContentCompleteness(
            raw_event_id=1,
            score=95.0,
            missing_reasons=[],
            coverage={"links": {"expected": 1, "covered": 1}},
        )

        packet = build_analysis_packet(
            source_post=self._source(),
            normalized_post=self._post(),
            signal=self._signal(),
            completeness=complete,
            enrichment={"link_meta": [{"url": "https://example.com/report", "summary": "summary"}]},
        )

        self.assertEqual(packet["source"]["tweet_url"], "https://x.com/alpha/status/123")
        self.assertEqual(packet["analysis"]["score"], 72.0)
        self.assertEqual(packet["completeness"]["score"], 95.0)
        self.assertIn("tweet:123", packet["evidence_refs"])


if __name__ == "__main__":
    unittest.main()
