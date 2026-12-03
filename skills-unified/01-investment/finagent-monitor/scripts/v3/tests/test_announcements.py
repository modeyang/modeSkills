"""巨潮公告核验源：解析/导入/失败上报（网络mock，不碰生产）。"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finagent_monitor_v3.analysis import announcements as ann

STOCK_MAP = {"stockList": [{"code": "688685", "orgId": "nssc1000499", "zwjc": "迈信林"}]}
QUERY_RESP = {"announcements": [{
    "announcementId": "1225702004", "secCode": "688685", "secName": "迈信林",
    "announcementTitle": "关于采购合同之补充协议进展暨<em>合同解除</em>的公告",
    "adjunctUrl": "finalpage/2026-12-02/1225702004.PDF",
    "announcementTime": 1796140800000,
}]}


class _Resp:
    def __init__(self, payload): self._p = json.dumps(payload).encode()
    def read(self): return self._p


class AnnouncementsTests(unittest.TestCase):
    def setUp(self):
        ann._stock_map_cache = None

    def tearDown(self):
        ann._stock_map_cache = None

    def test_fetch_parses_and_strips_em_and_https(self):
        with patch("urllib.request.urlopen", side_effect=[_Resp(STOCK_MAP), _Resp(QUERY_RESP)]):
            rows = ann.fetch_announcements("688685", days=14)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertNotIn("<em>", r["title"])
        self.assertTrue(r["url"].startswith("https://static.cninfo.com.cn/"))
        self.assertTrue(r["published_at"])

    def test_unknown_code_returns_empty_without_query(self):
        with patch("urllib.request.urlopen", return_value=_Resp(STOCK_MAP)) as u:
            self.assertEqual(ann.fetch_announcements("999999"), [])
        self.assertEqual(u.call_count, 1)  # 只取了映射，未发查询

    def test_import_marks_primary_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            conn = sqlite3.connect(Path(td) / "t.sqlite")
            with patch("urllib.request.urlopen", side_effect=[_Resp(STOCK_MAP), _Resp(QUERY_RESP)]):
                n = ann.import_announcements(conn, ["688685"], sleep_s=0)
            conn.commit()
            self.assertEqual(n, 1)
            row = conn.execute("SELECT evidence_type, source, source_url FROM signal_evidence").fetchone()
            self.assertEqual(row[0], "primary")
            self.assertEqual(row[1], "cninfo_announcement")
            self.assertIn("cninfo.com.cn", row[2])

    def test_network_failure_raises_runtime_error_not_crash(self):
        with patch("urllib.request.urlopen", side_effect=OSError("timeout")):
            with self.assertRaises(RuntimeError):
                ann.load_stock_map()

    def test_idempotent_upsert(self):
        with tempfile.TemporaryDirectory() as td:
            conn = sqlite3.connect(Path(td) / "t.sqlite")
            for _ in range(2):
                ann._stock_map_cache = None
                with patch("urllib.request.urlopen", side_effect=[_Resp(STOCK_MAP), _Resp(QUERY_RESP)]):
                    ann.import_announcements(conn, ["688685"], sleep_s=0)
            conn.commit()
            self.assertEqual(conn.execute("SELECT count(*) FROM signal_evidence").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
