"""Unit tests for portfolio-sync get_latest_holdings.py."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from scripts.get_latest_holdings import get_latest_holdings


class TestGetLatestHoldings(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_portfolio.sqlite"

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE observed_snapshots ("
                "run_id INTEGER PRIMARY KEY, "
                "account TEXT NOT NULL, "
                "date TEXT NOT NULL, "
                "source_time TEXT NOT NULL, "
                "payload TEXT NOT NULL)"
            )
            sample_payload = {
                "account_id": "test_account_01",
                "date": "2026-11-10",
                "source_time": "2026-11-10T07:50:23+00:00",
                "positions": [
                    {
                        "code": "300115",
                        "name": "长盈精密",
                        "quantity": "400",
                        "price": "30.91",
                        "cost": "35.6980",
                        "value": "12364.00",
                        "market": "1",
                    },
                    {
                        "code": "300296",
                        "name": "利亚德",
                        "quantity": "5400",
                        "price": "5.93",
                        "cost": "6.0960",
                        "value": "32022.00",
                        "market": "1",
                    },
                ],
            }
            conn.execute(
                "INSERT INTO observed_snapshots (run_id, account, date, source_time, payload) VALUES (?, ?, ?, ?, ?)",
                (
                    1,
                    "test_account_01",
                    "2026-11-10",
                    "2026-11-10T07:50:23+00:00",
                    json.dumps(sample_payload),
                ),
            )
            conn.commit()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_query_existing_sqlite_snapshot(self):
        res = get_latest_holdings(account_id="test_account_01", db_path=self.db_path)
        self.assertEqual(res["status"], "observed")
        self.assertEqual(res["date"], "2026-11-10")
        self.assertEqual(res["source"], "portfolio_sync_sqlite")
        self.assertEqual(res["position_count"], 2)
        self.assertEqual(res["positions"][0]["code"], "300115")
        self.assertEqual(res["positions"][0]["quantity"], 400)
        self.assertEqual(res["positions"][1]["code"], "300296")
        self.assertEqual(res["positions"][1]["quantity"], 5400)
        self.assertAlmostEqual(res["total_market_value"], 44386.0)

    def test_query_filter_by_date(self):
        res = get_latest_holdings(db_path=self.db_path, date="2026-11-10")
        self.assertEqual(res["status"], "observed")
        self.assertEqual(res["date"], "2026-11-10")

        res_none = get_latest_holdings(db_path=self.db_path, date="2026-01-01")
        self.assertEqual(res_none["status"], "unavailable")
        self.assertEqual(res_none["position_count"], 0)

    def test_missing_db_graceful_unavailable(self):
        missing_db = Path(self.tmpdir.name) / "non_existent.sqlite"
        res = get_latest_holdings(db_path=missing_db)
        self.assertIn(res["status"], ("fallback", "unavailable"))


if __name__ == "__main__":
    unittest.main()
