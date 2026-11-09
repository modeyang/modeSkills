from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.adapters import x_runtime as xr
from finagent_monitor_v3.adapters.x_twitter import XSearchAdapter, re_slug


class XRuntimeTest(unittest.TestCase):
    def test_normalize_opencli_post(self) -> None:
        raw = {
            "id": "99",
            "author": "alpha",
            "name": "Alpha",
            "text": "hello",
            "created_at": "2026-07-25T01:00:00Z",
            "likes": 1,
            "media_urls": ["https://pbs.twimg.com/a.jpg"],
        }
        post = xr.normalize_opencli_post(raw)
        self.assertEqual(post["id"], "99")
        self.assertEqual(post["author"]["username"], "alpha")  # type: ignore[index]
        self.assertIn("media", post)

    def test_parse_bird_json_with_noise(self) -> None:
        raw = 'DEBUG x\n[{"id":"1","text":"t","author":{"username":"u"}}]'
        posts = xr.parse_bird_json_posts(raw)
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["id"], "1")

    def test_is_x_source(self) -> None:
        self.assertTrue(xr.is_x_source("bird"))
        self.assertTrue(xr.is_x_source("bird:user:a"))
        self.assertTrue(xr.is_x_source("x-list"))
        self.assertTrue(xr.is_x_source("x-search:ai"))
        self.assertFalse(xr.is_x_source("rss-feed"))

    def test_re_slug(self) -> None:
        self.assertIn("ai", re_slug("AI 算力"))
        self.assertTrue(len(re_slug("from:foo bar")) <= 40)

    def test_author_lookback_keeps_unknown_timestamps_without_claiming_coverage(self) -> None:
        now = datetime(2026, 7, 26, 12, tzinfo=timezone.utc)
        posts = [
            {"id": "new", "createdAt": "2026-07-25T13:00:00Z"},
            {"id": "old", "createdAt": "2026-07-20T12:00:00Z"},
            {"id": "unknown", "createdAt": "not-a-date"},
        ]
        kept = xr.filter_posts_within_lookback(posts, 72, now=now)
        self.assertEqual([str(item["id"]) for item in kept], ["new", "unknown"])

    @mock.patch("finagent_monitor_v3.adapters.x_runtime.subprocess.run")
    @mock.patch("finagent_monitor_v3.adapters.x_runtime.resolve_bird_binary", return_value="bird")
    @mock.patch("finagent_monitor_v3.adapters.x_runtime.resolve_tokens", return_value=(None, None))
    def test_x_search_bird_path(self, _tokens: mock.Mock, _bin: mock.Mock, run: mock.Mock) -> None:
        run.return_value = mock.Mock(
            returncode=0,
            stdout='[{"id":"7","text":"AI","author":{"username":"u"}}]',
            stderr="",
        )
        adapter = XSearchAdapter(query="AI", count=5, backend="bird")
        batch = adapter.fetch(None, 5)
        self.assertEqual(len(batch.posts), 1)
        cmd = run.call_args.args[0]
        self.assertIn("search", cmd)
        self.assertIn("AI", cmd)


if __name__ == "__main__":
    unittest.main()
