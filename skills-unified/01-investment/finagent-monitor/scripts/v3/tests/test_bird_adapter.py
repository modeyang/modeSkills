from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
import unittest
from unittest import mock

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.adapters.bird import (
    BirdUserTweetsAdapter,
    _extract_jsonish_string,
    _parse_bird_json_posts,
    _resolve_cookie_sources,
    _resolve_tokens,
)
from finagent_monitor_v3.adapters.x_twitter import XAuthorAdapter


class BirdAdapterJsonRecoveryTest(unittest.TestCase):
    def test_parses_with_prefix_noise(self) -> None:
        raw = """
INFO bird-cli startup
DEBUG fetching list timeline
[{"id":"100","text":"ok","createdAt":"2026-03-28T00:00:00Z","author":{"username":"u"}}]
"""
        posts = _parse_bird_json_posts(raw)
        self.assertEqual(len(posts), 1)
        self.assertEqual(str(posts[0].get("id")), "100")

    def test_recovers_newline_inside_string(self) -> None:
        raw = '[{"id":"101","text":"line1\nline2","author":{"username":"u"}}]'
        posts = _parse_bird_json_posts(raw)
        self.assertEqual(len(posts), 1)
        self.assertIn("line1", str(posts[0].get("text", "")))

    def test_recovers_first_object_from_partial_broken_array(self) -> None:
        raw = '[{"id":"102","text":"ok"},{"id":"103","text":"broken}]'
        posts = _parse_bird_json_posts(raw)
        self.assertGreaterEqual(len(posts), 1)
        self.assertEqual(str(posts[0].get("id")), "102")

    def test_returns_empty_on_garbage(self) -> None:
        posts = _parse_bird_json_posts("NOT_JSON_PAYLOAD")
        self.assertEqual(posts, [])

    def test_cookie_sources_support_csv(self) -> None:
        self.assertEqual(
            _resolve_cookie_sources("chrome, safari,chrome"),
            ["chrome", "safari"],
        )

    def test_extract_jsonish_string(self) -> None:
        txt = '{ "authToken": "abc123", "ct0": "xyz" }'
        self.assertEqual(_extract_jsonish_string(txt, "authToken"), "abc123")
        self.assertEqual(_extract_jsonish_string(txt, "ct0"), "xyz")

    @mock.patch.dict("os.environ", {"AUTH_TOKEN": "tok", "CT0": "csrf"}, clear=False)
    def test_resolve_tokens_from_env(self) -> None:
        auth, ct0 = _resolve_tokens(explicit_auth=None, explicit_ct0=None)
        self.assertEqual(auth, "tok")
        self.assertEqual(ct0, "csrf")

    @mock.patch("finagent_monitor_v3.adapters.x_runtime.resolve_bird_binary", return_value="bird")
    @mock.patch("finagent_monitor_v3.adapters.x_runtime.resolve_tokens", return_value=(None, None))
    @mock.patch("finagent_monitor_v3.adapters.x_runtime.subprocess.run")
    def test_author_timeline_recovers_posts_older_than_local_high_water(
        self,
        run: mock.Mock,
        _tokens: mock.Mock,
        _bin: mock.Mock,
    ) -> None:
        run.return_value = mock.Mock(
            returncode=0,
            stdout=(
                '[{"id":"150","text":"missed","createdAt":"'
                + datetime.now(timezone.utc).isoformat()
                + '","author":{"username":"alpha"}}]'
            ),
            stderr="",
        )
        adapter = XAuthorAdapter(
            username="alpha",
            count=50,
            max_pages=1,
            sync_lookback_hours=72,
            delay_ms=1000,
            backend="bird",
        )

        batch = adapter.fetch(cursor="200", limit=10)

        self.assertEqual(adapter.name, "x-authors:alpha")
        self.assertEqual(batch.source, "x-authors:alpha")
        self.assertEqual(batch.next_cursor, "150")
        self.assertEqual(len(batch.posts), 1)
        cmd = run.call_args.args[0]
        self.assertIn("user-tweets", cmd)
        self.assertIn("alpha", cmd)
        self.assertNotIn("--cursor", cmd)


if __name__ == "__main__":
    unittest.main()
