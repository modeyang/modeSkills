"""bookmarks 核验证据通道：twitter-cli 主、kaze 兜底、双败才记 error。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ops import verify_signals as vs

TWITTER_PAYLOAD = {"ok": True, "data": [{
    "id": "123", "text": "高凯技术 MFC 订单爆发，国产化率不足5%",
    "author": {"screenName": "livermoerR"},
    "createdAtISO": "2026-12-02T09:10:25+00:00",
    "media": [], "entities": {"urls": [{"expandedUrl": "https://example.com/a"}]},
}], "nextCursor": None}


class _Proc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


class TwitterCliBookmarksTests(unittest.TestCase):
    def test_parses_rows_into_import_shape(self):
        with patch("subprocess.run", return_value=_Proc(stdout=json.dumps(TWITTER_PAYLOAD))):
            rows = vs.fetch_twittercli_bookmarks(limit=5, pages=1)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["id"], "123")
        self.assertEqual(r["author"], "livermoerR")
        self.assertEqual(r["created_at"], "2026-12-02T09:10:25+00:00")
        self.assertIn("https://example.com/a", r["links"])
        self.assertTrue(r["url"].startswith("https://"))

    def test_nonzero_exit_raises_for_fallback(self):
        with patch("subprocess.run", return_value=_Proc(returncode=1, stderr="auth expired")):
            with self.assertRaises(RuntimeError):
                vs.fetch_twittercli_bookmarks(limit=5, pages=1)

    def test_non_ok_payload_raises(self):
        with patch("subprocess.run", return_value=_Proc(stdout='{"ok": false}')):
            with self.assertRaises(RuntimeError):
                vs.fetch_twittercli_bookmarks(limit=5, pages=1)

    def test_missing_required_fields_skipped_not_crash(self):
        payload = {"ok": True, "data": [{"id": "", "text": "x"}, {"id": "9", "author": {}, "createdAtISO": ""}]}
        with patch("subprocess.run", return_value=_Proc(stdout=json.dumps(payload))):
            self.assertEqual(vs.fetch_twittercli_bookmarks(limit=5, pages=1), [])


if __name__ == "__main__":
    unittest.main()
