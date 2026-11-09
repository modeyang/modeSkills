from __future__ import annotations

import json
import sys
from pathlib import Path
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.clustering import EventClusterer
from finagent_monitor_v3.models import NormalizedPost


class _FakeRepo:
    def fetch_recent_event_candidates(self, hours: int, limit: int) -> list[dict[str, object]]:
        return [
            {
                "event_key": "existing_event_key",
                "canonical_text": "NVIDIA launches new AI accelerator with strong demand",
                "links_json": json.dumps(["https://news.example.com/a"]),
            }
        ]


class ClusteringRegressionTest(unittest.TestCase):
    def test_cross_source_like_text_reuses_event_key(self) -> None:
        post = NormalizedPost(
            raw_event_id=10,
            source="news-json",
            source_post_id="n-1",
            created_at="2026-03-28T08:00:00+00:00",
            text="NVIDIA launches new AI accelerator with strong demand across data centers",
            canonical_text="NVIDIA launches new AI accelerator with strong demand across data centers",
            normalized_text_hash="ff" * 32,
            links=["https://news.example.com/a"],
        )

        clusterer = EventClusterer(repo=_FakeRepo(), similarity_threshold=0.80)
        event_key = clusterer.assign_event_key(post)

        self.assertEqual(event_key, "existing_event_key")


if __name__ == "__main__":
    unittest.main()
