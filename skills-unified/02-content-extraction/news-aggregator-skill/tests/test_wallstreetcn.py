import contextlib
import importlib
import io
import json
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import requests

fetch_news = importlib.import_module("fetch_news")
daily_briefing = importlib.import_module("daily_briefing")


class WallstreetcnTests(unittest.TestCase):
    def setUp(self):
        self.network_guard = patch("socket.socket.connect", side_effect=AssertionError("外网被禁止"))
        self.network_guard.start()
        self.addCleanup(self.network_guard.stop)

    def test_network_errors_are_distinct_from_empty(self):
        errors = [
            requests.exceptions.ConnectionError("connection failed"),
            requests.exceptions.ConnectionError(socket.gaierror(-2, "DNS failed")),
            requests.exceptions.Timeout("timeout"),
            requests.exceptions.RequestException("request failed"),
        ]
        for error in errors:
            with self.subTest(error=error), patch.object(fetch_news.requests, "get", side_effect=error):
                with self.assertRaises(fetch_news.FetchError) as caught:
                    fetch_news.fetch_wallstreetcn()
                self.assertIs(caught.exception.__cause__, error)
                self.assertEqual(caught.exception.source, "wallstreetcn")
                self.assertIn(type(error).__name__, str(caught.exception))

        for payload in ({"data": {"items": []}}, {"data": {"items": [{"resource": {}}]}}):
            with self.subTest(payload=payload), patch.object(fetch_news.requests, "get", return_value=Mock(json=Mock(return_value=payload))):
                self.assertEqual(fetch_news.fetch_wallstreetcn(), [])

    def test_http_and_payload_errors_do_not_become_empty(self):
        http_error = requests.exceptions.HTTPError("503")
        invalid_json = ValueError("invalid JSON")
        cases = [
            (Mock(raise_for_status=Mock(side_effect=http_error)), http_error),
            (Mock(json=Mock(side_effect=invalid_json)), invalid_json),
            (Mock(json=Mock(return_value={})), KeyError),
            (Mock(json=Mock(return_value={"data": {"items": None}})), TypeError),
        ]
        for response, original in cases:
            with self.subTest(original=original), patch.object(fetch_news.requests, "get", return_value=response):
                with self.assertRaises(fetch_news.FetchError) as caught:
                    fetch_news.fetch_wallstreetcn()
                if isinstance(original, type):
                    self.assertIsInstance(caught.exception.__cause__, original)
                else:
                    self.assertIs(caught.exception.__cause__, original)

    def test_cli_single_and_multiple_source_failures(self):
        item = {"source": "mock", "title": "ok", "url": "https://example.test"}
        for sources, expected in (("wallstreetcn", []), ("wallstreetcn,hackernews,weibo", [item])):
            with self.subTest(sources=sources):
                stdout, stderr = io.StringIO(), io.StringIO()
                with (
                    patch.object(sys, "argv", ["fetch_news.py", "--source", sources, "--no-save"]),
                    patch.object(fetch_news.requests, "get", side_effect=requests.exceptions.Timeout("timeout")),
                    patch.object(fetch_news, "fetch_hackernews", return_value=[item]) as success,
                    patch.object(fetch_news, "fetch_weibo", return_value=[]) as empty,
                    contextlib.redirect_stdout(stdout),
                    contextlib.redirect_stderr(stderr),
                    self.assertRaises(SystemExit) as exit_status,
                ):
                    fetch_news.main()
                self.assertEqual(exit_status.exception.code, 1)
                self.assertEqual(json.loads(stdout.getvalue()), expected)
                statuses = json.loads(stderr.getvalue())["sources"]
                self.assertEqual(statuses[0]["source"], "wallstreetcn")
                self.assertEqual(statuses[0]["status"], "failed")
                self.assertIn("Timeout", statuses[0]["error"])
                if expected:
                    self.assertEqual([s["status"] for s in statuses], ["failed", "ok", "empty"])
                    success.assert_called_once()
                    empty.assert_called_once()

    def test_cli_empty_is_success(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        response = Mock(json=Mock(return_value={"data": {"items": []}}))
        with (
            patch.object(sys, "argv", ["fetch_news.py", "--source", "wallstreetcn", "--no-save"]),
            patch.object(fetch_news.requests, "get", return_value=response),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            self.assertIsNone(fetch_news.main())
        self.assertEqual(json.loads(stdout.getvalue()), [])
        self.assertEqual(stderr.getvalue(), "")

    def test_cli_response_errors_are_visible(self):
        for response in (
            Mock(raise_for_status=Mock(side_effect=requests.exceptions.HTTPError("503"))),
            Mock(json=Mock(side_effect=ValueError("invalid JSON"))),
            Mock(json=Mock(return_value={})),
        ):
            with self.subTest(response=response):
                stdout, stderr = io.StringIO(), io.StringIO()
                with (
                    patch.object(sys, "argv", ["fetch_news.py", "--source", "wallstreetcn", "--no-save"]),
                    patch.object(fetch_news.requests, "get", return_value=response),
                    contextlib.redirect_stdout(stdout),
                    contextlib.redirect_stderr(stderr),
                    self.assertRaises(SystemExit) as exit_status,
                ):
                    fetch_news.main()
                self.assertEqual(exit_status.exception.code, 1)
                self.assertEqual(json.loads(stderr.getvalue())["sources"][0]["status"], "failed")

    def test_caller_logs_failure_instead_of_zero_items(self):
        with patch.object(fetch_news.requests, "get", side_effect=requests.exceptions.Timeout("timeout")):
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                result = daily_briefing.fetch_section("test", {"sources": [(fetch_news.fetch_wallstreetcn, 5, None)], "enrich": False})
        self.assertEqual(result, [])
        self.assertIn("fetch_wallstreetcn failed: wallstreetcn: Timeout", stderr.getvalue())
        self.assertNotIn("returned 0 items", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
