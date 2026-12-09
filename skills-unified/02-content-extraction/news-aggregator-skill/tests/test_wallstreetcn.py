import contextlib
import importlib
import io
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

    def test_cli_propagates_network_failure(self):
        with (
            patch.object(sys, "argv", ["fetch_news.py", "--source", "wallstreetcn"]),
            patch.object(fetch_news.requests, "get", side_effect=requests.exceptions.Timeout("timeout")),
            self.assertRaises(fetch_news.FetchError),
        ):
            fetch_news.main()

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
