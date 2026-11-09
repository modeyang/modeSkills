from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.longform import apply_longform_to_post, enrich_longform
from finagent_monitor_v3.models import NormalizedPost


class LongformEnrichTest(unittest.TestCase):
    def _post(self) -> NormalizedPost:
        return NormalizedPost(
            raw_event_id=1,
            source="x-list",
            source_post_id="42",
            created_at="2026-07-25T00:00:00+00:00",
            text="原文短句",
            canonical_text="原文短句",
            normalized_text_hash="h",
        )

    @mock.patch("finagent_monitor_v3.analysis.longform._fetch_thread")
    def test_thread_ok(self, fetch_thread: mock.Mock) -> None:
        fetch_thread.return_value = (
            [
                {"id": "42", "text": "第一段论点", "author": "alpha"},
                {"id": "43", "text": "第二段证据", "author": "alpha"},
            ],
            "bird-thread",
        )
        result = enrich_longform(
            self._post(),
            genre_info={"essay_kind": "thread", "should_longform": True},
        )
        self.assertEqual(result["status"], "ok")
        self.assertIn("第一段论点", result["body"])
        self.assertEqual(result["thread_count"], 2)

    @mock.patch("finagent_monitor_v3.analysis.longform._fetch_thread", side_effect=RuntimeError("fail"))
    @mock.patch("finagent_monitor_v3.adapters.x_runtime.run_opencli_article")
    def test_partial_fallback_to_original(self, article: mock.Mock, _thread: mock.Mock) -> None:
        article.side_effect = RuntimeError("no article")
        result = enrich_longform(
            self._post(),
            genre_info={"essay_kind": "long_post", "should_longform": True},
        )
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["body"], "原文短句")

    def test_apply_longform_updates_text(self) -> None:
        post = self._post()
        updated = apply_longform_to_post(
            post,
            {"body": "展开后的小作文正文" * 5, "title": "标题", "status": "ok", "essay_kind": "thread"},
        )
        self.assertIn("标题", updated.canonical_text)
        self.assertEqual(updated.media_meta.get("content_genre"), "essay")


if __name__ == "__main__":
    unittest.main()
