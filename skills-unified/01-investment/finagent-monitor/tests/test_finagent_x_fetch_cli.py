#!/usr/bin/env python3
"""Offline unit tests for finagent-x-fetch.py CLI backend routing (synthetic/mock only)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT_PATH = SKILL_DIR / "scripts" / "finagent-x-fetch.py"


def _load_cli_module():
    spec = importlib.util.spec_from_file_location("finagent_x_fetch_cli", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cli = _load_cli_module()


class FinagentXFetchCliTests(unittest.TestCase):
    def test_parse_args_accepts_twittercli_and_rejects_invalid_backend(self) -> None:
        for backend in ("auto", "twittercli", "bird", "opencli"):
            args = cli.parse_args(["--mode", "search", "--query", "AI", "--backend", backend])
            self.assertEqual(args.backend, backend)

        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            cli.parse_args(["--mode", "search", "--query", "AI", "--backend", "invalid-backend"])
        self.assertNotEqual(ctx.exception.code, 0)

    def test_list_search_user_forward_twittercli_backend(self) -> None:
        fake_batch = SimpleNamespace(posts=[{"id": "101", "text": "synthetic post", "via": "twittercli"}])

        with mock.patch.object(cli, "XListAdapter") as list_cls:
            list_cls.return_value.fetch.return_value = fake_batch
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "list", "--list-id", "999", "--backend", "twittercli", "--limit", "5"])
            self.assertEqual(rc, 0)
            list_cls.assert_called_once_with(list_id="999", backend="twittercli")
            out = json.loads(buf.getvalue().strip())
            self.assertEqual(out["meta"]["backend"], "twittercli")
            self.assertEqual(out["count"], 1)

        with mock.patch.object(cli, "XSearchAdapter") as search_cls:
            search_cls.return_value.fetch.return_value = fake_batch
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "search", "--query", "semiconductor", "--backend", "twittercli", "--limit", "7"])
            self.assertEqual(rc, 0)
            search_cls.assert_called_once_with(query="semiconductor", count=7, backend="twittercli")

        with mock.patch.object(cli, "XAuthorAdapter") as user_cls:
            user_cls.return_value.fetch.return_value = fake_batch
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "user", "--username", "demo_author", "--backend", "twittercli", "--limit", "9"])
            self.assertEqual(rc, 0)
            user_cls.assert_called_once_with(username="demo_author", count=9, backend="twittercli")

    def test_thread_prefers_twittercli_and_falls_back_in_order(self) -> None:
        tc_payload = {
            "ok": True,
            "data": [
                {
                    "id": "5001",
                    "text": "root synthetic tweet",
                    "createdAtISO": "2026-12-22T00:00:00+00:00",
                    "author": {"id": "1", "screenName": "demo", "name": "Demo"},
                    "metrics": {},
                }
            ],
        }
        with (
            mock.patch.object(cli.tc, "run", return_value=tc_payload) as tc_run,
            mock.patch.object(cli.xr, "run_subprocess_json") as bird_run,
            mock.patch.object(cli.xr, "run_opencli_json") as opencli_run,
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "thread", "--tweet-id", "5001", "--backend", "twittercli", "--limit", "10"])
            self.assertEqual(rc, 0)
            tc_run.assert_called_once_with(["tweet", "5001", "-n", "10"], timeout=60.0)
            bird_run.assert_not_called()
            opencli_run.assert_not_called()
            summary = json.loads(buf.getvalue().strip())
            self.assertEqual(summary["meta"]["backend_used"], "twittercli")
            self.assertEqual(summary["ids"], ["5001"])

        # Fallback: twittercli fails -> bird fails -> opencli succeeds
        with (
            mock.patch.object(cli.tc, "run", side_effect=RuntimeError("tc down")),
            mock.patch.object(cli.xr, "resolve_bird_binary", return_value="/fake/bird"),
            mock.patch.object(cli.xr, "run_subprocess_json", side_effect=RuntimeError("bird down")),
            mock.patch.object(cli.xr, "run_opencli_json", return_value=[{"id": "5001", "text": "fallback"}]) as opencli_run,
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                rc = cli.main(["--mode", "thread", "--tweet-id", "5001", "--backend", "auto"])
            self.assertEqual(rc, 0)
            opencli_run.assert_called_once()
            summary = json.loads(buf.getvalue().strip())
            self.assertEqual(summary["meta"]["backend_used"], "opencli")

        # Pinned opencli skips twittercli and bird
        with (
            mock.patch.object(cli.tc, "run") as tc_run,
            mock.patch.object(cli.xr, "run_subprocess_json") as bird_run,
            mock.patch.object(cli.xr, "run_opencli_json", return_value=[{"id": "5001"}]) as opencli_run,
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "thread", "--tweet-id", "5001", "--backend", "opencli"])
            self.assertEqual(rc, 0)
            tc_run.assert_not_called()
            bird_run.assert_not_called()
            opencli_run.assert_called_once()

    def test_thread_all_backends_fail_raises_redline(self) -> None:
        with (
            mock.patch.object(cli.tc, "run", side_effect=RuntimeError("tc down")),
            mock.patch.object(cli.xr, "resolve_bird_binary", return_value="/fake/bird"),
            mock.patch.object(cli.xr, "run_subprocess_json", side_effect=RuntimeError("bird down")),
            mock.patch.object(cli.xr, "run_opencli_json", side_effect=RuntimeError("opencli down")),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(RuntimeError) as ctx,
        ):
            cli.main(["--mode", "thread", "--tweet-id", "5001", "--backend", "twittercli"])
        self.assertIn("all backends failed", str(ctx.exception))

    def test_article_prefers_twittercli_and_falls_back_to_opencli(self) -> None:
        sample_article = {
            "title": "Synthetic Article",
            "content": "Synthetic article body text",
            "body": "Synthetic article body text",
            "url": "https://x.com/i/status/6001",
        }
        with (
            mock.patch.object(cli.tc, "fetch_article", return_value=sample_article) as tc_art,
            mock.patch.object(cli.xr, "run_opencli_article") as opencli_art,
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "article", "--tweet-id", "6001", "--backend", "twittercli"])
            self.assertEqual(rc, 0)
            tc_art.assert_called_once_with("6001", timeout=90.0)
            opencli_art.assert_not_called()
            summary = json.loads(buf.getvalue().strip())
            self.assertEqual(summary["meta"]["backend_used"], "twittercli-article")

        # Fallback when twittercli article fails
        with (
            mock.patch.object(cli.tc, "fetch_article", side_effect=RuntimeError("tc article fail")),
            mock.patch.object(cli.xr, "run_opencli_article", return_value=sample_article) as opencli_art,
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                rc = cli.main(["--mode", "article", "--tweet-id", "6001", "--backend", "auto"])
            self.assertEqual(rc, 0)
            opencli_art.assert_called_once_with("6001", timeout=90.0)
            summary = json.loads(buf.getvalue().strip())
            self.assertEqual(summary["meta"]["backend_used"], "opencli-article")

        # Pinned opencli skips twittercli
        with (
            mock.patch.object(cli.tc, "fetch_article") as tc_art,
            mock.patch.object(cli.xr, "run_opencli_article", return_value=sample_article) as opencli_art,
        ):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["--mode", "article", "--tweet-id", "6001", "--backend", "opencli"])
            self.assertEqual(rc, 0)
            tc_art.assert_not_called()
            opencli_art.assert_called_once()

    def test_missing_required_arguments_return_exit_2(self) -> None:
        for argv in (
            ["--mode", "search"],
            ["--mode", "user"],
            ["--mode", "thread"],
            ["--mode", "article"],
        ):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(argv), 2)


if __name__ == "__main__":
    unittest.main()
