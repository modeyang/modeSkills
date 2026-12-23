"""Unit tests for portfolio-sync get_latest_holdings.py (synthetic SQLite only)."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from scripts.get_latest_holdings import get_latest_holdings, infer_exchange  # noqa: E402


class TestGetLatestHoldings(unittest.TestCase):
    def setUp(self) -> None:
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
                "account_id": "synth_acct_01",
                "date": "2026-11-10",
                "source_time": "2026-11-10T07:50:23+00:00",
                "provenance": "observed",
                "date_confirmed": True,
                "completeness": "complete",
                "positions": [
                    {
                        "code": "300115",
                        "name": "样本电子",
                        "quantity": "400.0",
                        "price": "30.91",
                        "cost": "35.6980",
                        "value": "12364.00",
                    },
                    {
                        "code": "600519",
                        "name": "样本消费",
                        "quantity": "100",
                        "price": "1500.00",
                        "cost": None,
                        "value": "150000.00",
                    },
                    {
                        "code": "920001",
                        "name": "样本北交",
                        "quantity": None,
                        "price": "",
                        "cost": "10.5",
                        "value": "0",
                    },
                ],
            }
            conn.execute(
                "INSERT INTO observed_snapshots (run_id, account, date, source_time, payload) VALUES (?, ?, ?, ?, ?)",
                (
                    1,
                    "synth_acct_01",
                    "2026-11-10",
                    "2026-11-10T07:50:23+00:00",
                    json.dumps(sample_payload),
                ),
            )
            conn.commit()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_infer_exchange_covers_sh_sz_bj_including_92_prefix(self) -> None:
        self.assertEqual(infer_exchange("600519"), ("600519", "SH", "600519.SH"))
        self.assertEqual(infer_exchange("900901"), ("900901", "SH", "900901.SH"))
        self.assertEqual(infer_exchange("000001"), ("000001", "SZ", "000001.SZ"))
        self.assertEqual(infer_exchange("200002"), ("200002", "SZ", "200002.SZ"))
        self.assertEqual(infer_exchange("300115"), ("300115", "SZ", "300115.SZ"))
        self.assertEqual(infer_exchange("430047"), ("430047", "BJ", "430047.BJ"))
        self.assertEqual(infer_exchange("830799"), ("830799", "BJ", "830799.BJ"))
        self.assertEqual(infer_exchange("920001"), ("920001", "BJ", "920001.BJ"))

    def test_query_verified_snapshot_strips_account_id_and_parses_decimal(self) -> None:
        res = get_latest_holdings(account_id="synth_acct_01", db_path=self.db_path)
        self.assertEqual(res["status"], "observed")
        self.assertNotIn("account_id", res, "account_id must be stripped by default")
        self.assertEqual(res["date"], "2026-11-10")
        self.assertEqual(res["source"], "portfolio_sync_sqlite")
        self.assertEqual(res["position_count"], 3)
        self.assertEqual(res["positions"][0]["quantity"], 400)
        self.assertEqual(res["positions"][0]["exchange"], "SZ")
        self.assertEqual(res["positions"][0]["thscode"], "300115.SZ")
        self.assertEqual(res["positions"][1]["exchange"], "SH")
        self.assertEqual(res["positions"][1]["cost"], 0.0)
        self.assertEqual(res["positions"][2]["exchange"], "BJ")
        self.assertEqual(res["positions"][2]["quantity"], 0)
        self.assertAlmostEqual(res["total_market_value"], 162364.0)

        with_acct = get_latest_holdings(
            account_id="synth_acct_01", db_path=self.db_path, include_account_id=True
        )
        self.assertEqual(with_acct["account_id"], "synth_acct_01")

    def test_dirty_latest_snapshot_returns_unverified_and_respects_allow_last_complete(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            dirty_payload = {
                "account_id": "synth_acct_01",
                "date": "2026-11-11",
                "source_time": "2026-11-11T07:50:23+00:00",
                "provenance": "observed",
                "date_confirmed": False,
                "completeness": "partial",
                "positions": [{"code": "300115", "name": "样本电子", "quantity": "400", "price": "31", "cost": "35", "value": "12400"}],
            }
            conn.execute(
                "INSERT INTO observed_snapshots (run_id, account, date, source_time, payload) VALUES (?, ?, ?, ?, ?)",
                (2, "synth_acct_01", "2026-11-11", "2026-11-11T07:50:23+00:00", json.dumps(dirty_payload)),
            )
            conn.commit()

        res = get_latest_holdings(account_id="synth_acct_01", db_path=self.db_path)
        self.assertEqual(res["status"], "unverified")
        self.assertEqual(res["positions"], [])
        self.assertIn("date_confirmed=False", res["reason"])
        self.assertIn("completeness='partial'", res["reason"])

        fallback = get_latest_holdings(
            account_id="synth_acct_01",
            db_path=self.db_path,
            allow_last_complete=True,
        )
        self.assertEqual(fallback["status"], "observed")
        self.assertTrue(fallback["stale_newer_unverified"])
        self.assertEqual(fallback["date"], "2026-11-10")
        self.assertEqual(fallback["position_count"], 3)

    def test_query_filter_by_date(self) -> None:
        res = get_latest_holdings(db_path=self.db_path, date="2026-11-10")
        self.assertEqual(res["status"], "observed")
        self.assertEqual(res["date"], "2026-11-10")

        res_none = get_latest_holdings(db_path=self.db_path, date="2026-01-01")
        self.assertEqual(res_none["status"], "unavailable")
        self.assertEqual(res_none["position_count"], 0)

    def test_missing_db_does_not_silently_fallback_to_cwd_legacy_file(self) -> None:
        missing_db = Path(self.tmpdir.name) / "non_existent.sqlite"
        cwd_backup = os.getcwd()
        try:
            os.chdir(self.tmpdir.name)
            legacy = Path("01_sources/research/daily/latest_holdings.json")
            legacy.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_text(json.dumps({"date": "2025-01-01", "positions": [{"code": "000001", "value": 100}]}), encoding="utf-8")

            res = get_latest_holdings(db_path=missing_db)
            self.assertEqual(res["status"], "unavailable")
            self.assertEqual(res["source"], "none")
        finally:
            os.chdir(cwd_backup)


if __name__ == "__main__":
    unittest.main()
