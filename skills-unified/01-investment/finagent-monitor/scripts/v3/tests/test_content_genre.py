from __future__ import annotations

import sys
import unittest
from pathlib import Path

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.content_genre import classify_content_genre
from finagent_monitor_v3.models import NormalizedPost


def _post(text: str, links: list[str] | None = None, is_reply: bool = False) -> NormalizedPost:
    return NormalizedPost(
        raw_event_id=1,
        source="x-list",
        source_post_id="1",
        created_at="2026-07-25T00:00:00+00:00",
        text=text,
        canonical_text=text,
        normalized_text_hash="h",
        links=links or [],
        is_reply=is_reply,
    )


class ContentGenreTest(unittest.TestCase):
    def test_flash_default(self) -> None:
        info = classify_content_genre(_post("英伟达盘前涨2%，关注AI服务器订单"))
        self.assertEqual(info["genre"], "flash")
        self.assertFalse(info["should_longform"])

    def test_essay_long_post(self) -> None:
        text = "小作文：" + ("产业链逻辑详细展开。" * 40)
        info = classify_content_genre(_post(text))
        self.assertEqual(info["genre"], "essay")
        self.assertTrue(info["should_longform"])

    def test_essay_thread_marker(self) -> None:
        info = classify_content_genre(_post("1/ 本文拆解PCB涨价链路\n\n" + ("细节。" * 30)))
        self.assertEqual(info["genre"], "essay")

    def test_essay_article_payload(self) -> None:
        info = classify_content_genre(
            _post("长文见article"),
            payload={"card": {"name": "article", "url": "https://x.com/i/article/1"}},
        )
        self.assertEqual(info["genre"], "essay")
        self.assertEqual(info["essay_kind"], "article")

    def test_news_external_link(self) -> None:
        info = classify_content_genre(
            _post("财新：半导体设备订单回暖", links=["https://www.caixin.com/a/1.html"]),
            link_meta=[
                {
                    "status": "ok",
                    "url": "https://www.caixin.com/a/1.html",
                    "title": "订单回暖",
                    "summary": "设备厂Q2订单超预期",
                }
            ],
        )
        self.assertEqual(info["genre"], "news")


if __name__ == "__main__":
    unittest.main()
