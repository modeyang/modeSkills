from __future__ import annotations

import sys
from pathlib import Path
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.completeness import compute_content_completeness
from finagent_monitor_v3.models import NormalizedPost


class CompletenessScoringTest(unittest.TestCase):
    def _post(
        self,
        *,
        links: list[str] | None = None,
        image_urls: list[str] | None = None,
        video_urls: list[str] | None = None,
    ) -> NormalizedPost:
        return NormalizedPost(
            raw_event_id=1,
            source="bird",
            source_post_id="p1",
            created_at="2026-04-19T09:00:00+00:00",
            text="NVDA capex update",
            canonical_text="NVDA capex update",
            normalized_text_hash="abcd" * 16,
            links=links or [],
            image_urls=image_urls or [],
            video_urls=video_urls or [],
            media_meta={},
        )

    def test_no_media_or_links_is_not_penalized(self) -> None:
        completeness = compute_content_completeness(
            self._post(),
            enrichment={"link_meta": [], "image_ocr": [], "video_meta": [], "status": "success"},
        )

        self.assertEqual(completeness.score, 100.0)
        self.assertEqual(completeness.missing_reasons, [])
        self.assertEqual(completeness.coverage["links"]["expected"], 0)

    def test_failed_link_fetch_reduces_score_and_records_reason(self) -> None:
        completeness = compute_content_completeness(
            self._post(links=["https://example.com/a"]),
            enrichment={
                "link_meta": [{"url": "https://example.com/a", "status": "error"}],
                "image_ocr": [],
                "video_meta": [],
                "status": "partial",
            },
        )

        self.assertLess(completeness.score, 100.0)
        self.assertIn("link_fetch_failed", completeness.missing_reasons)
        self.assertEqual(completeness.coverage["links"]["covered"], 0)

    def test_image_ocr_unavailable_records_image_gap(self) -> None:
        completeness = compute_content_completeness(
            self._post(image_urls=["https://img.example/a.png"]),
            enrichment={
                "link_meta": [],
                "image_ocr": [{"url": "https://img.example/a.png", "status": "unavailable"}],
                "video_meta": [],
                "status": "partial",
            },
        )

        self.assertLess(completeness.score, 100.0)
        self.assertIn("image_ocr_unavailable", completeness.missing_reasons)
        self.assertEqual(completeness.coverage["images"]["expected"], 1)

    def test_video_asr_pending_records_video_gap(self) -> None:
        completeness = compute_content_completeness(
            self._post(video_urls=["https://video.example/a.mp4"]),
            enrichment={
                "link_meta": [],
                "image_ocr": [],
                "video_meta": [{"url": "https://video.example/a.mp4", "status": "pending"}],
                "status": "partial",
            },
        )

        self.assertLess(completeness.score, 100.0)
        self.assertIn("video_asr_pending", completeness.missing_reasons)
        self.assertEqual(completeness.coverage["videos"]["covered"], 0)


if __name__ == "__main__":
    unittest.main()
