from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.adapters import kaze  # noqa: E402
from finagent_monitor_v3.adapters import twittercli as tc  # noqa: E402
from finagent_monitor_v3.adapters.x_twitter import _capability_order, _collect  # noqa: E402
from finagent_monitor_v3.analysis import longform  # noqa: E402
from finagent_monitor_v3.analysis.extractors import extract_links, extract_media  # noqa: E402
from finagent_monitor_v3.models import NormalizedPost  # noqa: E402
from finagent_monitor_v3.utils import backend_health  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "twittercli"


def _rows(name: str) -> list[dict[str, object]]:
    payload = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    assert payload["ok"] is True
    return payload["data"]


class TwitterCliNormalizeTest(unittest.TestCase):
    def test_list_sample_maps_to_bird_contract(self) -> None:
        row = _rows("list")[0]
        post = tc.normalize_post(row)

        self.assertEqual(post["id"], row["id"])
        self.assertEqual(post["author"]["username"], row["author"]["screenName"])  # type: ignore[index]
        self.assertEqual(post["author"]["name"], row["author"]["name"])  # type: ignore[index]
        # ISO timestamps, never the local-time display string.
        self.assertEqual(post["createdAt"], row["createdAtISO"])
        self.assertTrue(str(post["createdAt"]).endswith("+00:00"))
        self.assertEqual(post["likeCount"], row["metrics"]["likes"])  # type: ignore[index]
        self.assertEqual(post["viewCount"], row["metrics"]["views"])  # type: ignore[index]
        self.assertEqual(post["via"], "twittercli")
        self.assertEqual(str(row["id"]), post["id"])

    def test_search_sample_media_and_links(self) -> None:
        row = next(item for item in _rows("search") if item["media"])
        post = tc.normalize_post(row)

        media_url = post["media"][0]["media_url"]
        self.assertEqual(media_url, row["media"][0]["url"])  # type: ignore[index]
        images, videos, meta = extract_media(post)
        self.assertEqual(images, [media_url])
        self.assertEqual(videos, [])
        self.assertEqual(meta["image_count"], 1)

        linked = tc.normalize_post({**row, "urls": ["https://example.com/a?b=1"]})
        self.assertIn("https://example.com/a?b=1", extract_links(linked, str(linked["text"])))

    def test_created_at_rfc822_fallback(self) -> None:
        post = tc.normalize_post(
            {"id": "1", "text": "t", "createdAt": "Wed Dec 02 06:47:18 +0000 2026", "author": {}}
        )
        self.assertEqual(post["createdAt"], "2026-12-02T06:47:18+00:00")


class TwitterCliRunTest(unittest.TestCase):
    def _proc(self, stdout: str, returncode: int = 0) -> mock.Mock:
        return mock.Mock(returncode=returncode, stdout=stdout, stderr="")

    def test_fetch_list_pages_with_next_cursor(self) -> None:
        calls: list[list[str]] = []
        pages = [
            {"ok": True, "data": [{"id": "2"}], "pagination": {"nextCursor": "tok"}},
            {"ok": True, "data": [{"id": "1"}], "pagination": {}},
        ]

        def fake_run(args, *, timeout=tc.DEFAULT_TIMEOUT):
            calls.append(args)
            return pages[len(calls) - 1]

        with mock.patch.object(tc, "run", side_effect=fake_run):
            rows = tc.fetch_list("42", 2)
        self.assertEqual([row["id"] for row in rows], ["2", "1"])
        self.assertIn("--cursor", calls[1])
        self.assertIn("tok", calls[1])

    @mock.patch.dict(os.environ, {"FINAGENT_TWITTERCLI_BIN": "/bin/echo"})
    def test_error_kinds(self) -> None:
        failed = self._proc('{"ok": false, "error": {"code": "not_found", "message": "x"}}', 1)
        with (
            mock.patch.object(tc.subprocess, "run", return_value=failed) as run,
            self.assertRaises(tc.TwitterCliError) as ctx,
        ):
            tc.run(["search", "ai"])
        self.assertEqual(ctx.exception.kind, "unavailable")
        self.assertIn("not_found", str(ctx.exception))
        self.assertIn("--json", run.call_args.args[0])

        with (
            mock.patch.object(tc.subprocess, "run", side_effect=tc.subprocess.TimeoutExpired("twitter", 90)),
            self.assertRaises(tc.TwitterCliError) as timeout_ctx,
        ):
            tc.run(["search", "ai"])
        self.assertEqual(timeout_ctx.exception.kind, "timeout")

        with (
            mock.patch.object(tc.subprocess, "run", return_value=self._proc("not json")),
            self.assertRaises(tc.TwitterCliError) as payload_ctx,
        ):
            tc.run(["search", "ai"])
        self.assertEqual(payload_ctx.exception.kind, "bad_payload")

    def test_missing_binary_reports_path(self) -> None:
        with (
            mock.patch.dict(os.environ, {"FINAGENT_TWITTERCLI_BIN": "/nonexistent/twitter"}),
            self.assertRaises(tc.TwitterCliError) as ctx,
        ):
            tc.resolve_binary()
        self.assertEqual(ctx.exception.kind, "unavailable")
        self.assertIn("/nonexistent/twitter", str(ctx.exception))

class TwitterCliRoutingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.state = Path(self.tmpdir.name) / "health.json"
        self.env = mock.patch.dict(os.environ, {"FINAGENT_BACKEND_HEALTH_PATH": str(self.state)})
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmpdir.cleanup()

    def test_order_is_capability_first(self) -> None:
        self.assertEqual(_capability_order("twittercli", "search"), ["twittercli", "bird", "opencli"])
        self.assertEqual(_capability_order("auto", "authors"), ["twittercli", "bird", "opencli"])
        self.assertEqual(_capability_order("auto", "timeline"), ["opencli"])
        self.assertEqual(_capability_order("opencli", "search"), ["opencli"])

    @mock.patch("finagent_monitor_v3.adapters.twittercli.run", side_effect=tc.TwitterCliError("timeout", "slow"))
    def test_falls_back_and_stamps_via(self, _run: mock.Mock) -> None:
        def bird() -> list[dict[str, object]]:
            return [{"id": "1"}, {"id": "2"}]

        posts = _collect(
            {
                "twittercli": lambda: [tc.normalize_post(row) for row in tc.fetch_search("ai", 3)],
                "bird": bird,
            },
            capability="search",
            backend="twittercli",
            label="t",
        )
        self.assertEqual([post["via"] for post in posts], ["bird", "bird"])

    def test_all_backends_down_raises(self) -> None:
        def boom() -> list[dict[str, object]]:
            raise RuntimeError("nope")

        with self.assertRaises(RuntimeError) as ctx:
            _collect({"twittercli": boom, "bird": boom}, capability="list", backend="twittercli", label="t")
        self.assertIn("all backends failed", str(ctx.exception))


class BackendHealthDampeningTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "health.json"
        self.now = datetime(2026, 12, 2, 7, 0, tzinfo=UTC)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_three_failures_write_one_line(self) -> None:
        emitted = [
            backend_health.note("bird", False, detail="x", path=self.path, now=self.now),
            backend_health.note("bird", False, detail="x", path=self.path, now=self.now),
            backend_health.note("bird", False, detail="x", path=self.path, now=self.now),
        ]
        self.assertEqual(emitted, [True, False, False])
        record = json.loads(self.path.read_text(encoding="utf-8"))["bird"]
        self.assertEqual(record["streak"], 3)

    def test_state_flip_always_logs(self) -> None:
        backend_health.note("bird", True, path=self.path, now=self.now)
        self.assertTrue(backend_health.note("bird", False, path=self.path, now=self.now))
        # Down→up inside the same hour must still be visible.
        self.assertTrue(
            backend_health.note("bird", True, path=self.path, now=self.now + timedelta(minutes=5))
        )

    def test_new_hour_reopens_the_log(self) -> None:
        backend_health.note("bird", False, path=self.path, now=self.now)
        later = self.now + timedelta(hours=1, minutes=1)
        self.assertTrue(backend_health.note("bird", False, path=self.path, now=later))


class KazeArticleTest(unittest.TestCase):
    """`site_run twitter article` returns {ok, value:{title, content, url}} in content[0].text."""

    def _mcp_result(self, payload: dict[str, object]) -> dict[str, object]:
        return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}

    def test_parses_article_envelope(self) -> None:
        payload = {
            "ok": True,
            "value": {
                "title": "长文标题",
                "author": "alpha",
                "content": "正文第一段\n\n正文第二段",
                "url": "https://x.com/alpha/status/42",
            },
        }

        async def fake_call(command: str, args: dict[str, object]) -> dict[str, object]:
            self.assertEqual(command, "article")
            self.assertEqual(args, {"tweet_id": "42"})
            return self._mcp_result(payload)

        with mock.patch.object(kaze, "_call_mcp", fake_call):
            article = kaze.fetch_article("42")
        self.assertEqual(article["title"], "长文标题")
        self.assertIn("正文第一段", str(article["content"]))
        self.assertEqual(article["url"], "https://x.com/alpha/status/42")

    def test_note_tweet_drops_placeholder_title(self) -> None:
        payload = {"ok": True, "value": {"title": "(Note Tweet)", "content": "长注正文", "url": "u"}}

        async def fake_call(_command: str, _args: dict[str, object]) -> dict[str, object]:
            return self._mcp_result(payload)

        with mock.patch.object(kaze, "_call_mcp", fake_call):
            article = kaze.fetch_article("42")
        self.assertEqual(article["title"], "")

    def test_empty_result_raises(self) -> None:
        payload = {"ok": False, "error": {"code": "empty_result", "message": "Article not found"}}

        async def fake_call(_command: str, _args: dict[str, object]) -> dict[str, object]:
            return self._mcp_result(payload)

        with (
            mock.patch.object(kaze, "_call_mcp", fake_call),
            self.assertRaises(RuntimeError) as ctx,
        ):
            kaze.fetch_article("42")
        self.assertIn("empty_result", str(ctx.exception))


class ArticleChainTest(unittest.TestCase):
    def _post(self) -> NormalizedPost:
        return NormalizedPost(
            raw_event_id=1,
            source="x-list",
            source_post_id="42",
            created_at="2026-12-02T00:00:00+00:00",
            text="原文短句",
            canonical_text="原文短句",
            normalized_text_hash="h",
        )

    def test_kaze_article_is_used_when_twittercli_fails(self) -> None:
        body = {"title": "T", "content": "kaze 长文正文" * 3, "url": "u"}
        with (
            mock.patch.object(longform.tc, "fetch_article", side_effect=RuntimeError("no article")),
            mock.patch.object(longform, "fetch_kaze_article", return_value=body),
        ):
            result = longform.enrich_longform(
                self._post(),
                genre_info={"essay_kind": "article", "should_longform": True},
            )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["backend"], "kaze-article")

    def test_opencli_article_is_last_resort(self) -> None:
        body = {"title": "T", "content": "opencli 长文正文" * 3, "url": "u"}
        with (
            mock.patch.object(longform.tc, "fetch_article", side_effect=RuntimeError("no article")),
            mock.patch.object(longform, "fetch_kaze_article", side_effect=RuntimeError("empty_result")),
            mock.patch.object(longform.xr, "run_opencli_article", return_value=body),
        ):
            result = longform.enrich_longform(
                self._post(),
                genre_info={"essay_kind": "article", "should_longform": True},
            )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["backend"], "opencli-article")


if __name__ == "__main__":
    unittest.main()
