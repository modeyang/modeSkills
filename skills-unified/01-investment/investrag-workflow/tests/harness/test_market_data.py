"""共享行情层：完整 bar、交易日、动态 n 和互不混用的三种量比口径。"""

import importlib
import json
import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
sys.path.insert(0, str(ADAPTERS))
md = importlib.import_module("market_data")
pg = importlib.import_module("push_gate")


def bars(last="2026-12-02", close=10.0, volume=1000, count=30):
    result = []
    day, days = date.fromisoformat(last), []
    while len(days) < count - 1:
        if day.weekday() < 5:
            days.append(day.isoformat())
        if day.isoformat() == "2026-10-01":
            break
        day -= timedelta(days=1)
    result = [[d, "10", "10", "10", "10", "1000"] for d in reversed(days)]
    result[-1] = [last, "10", str(close), str(close), "10", str(volume)]
    return result[-count:]


class ClosedBarTests(unittest.TestCase):
    def setUp(self):
        self.now = md.market_time(datetime(2026, 12, 2, 15, 5))
        config = pg.default_config()
        self.provider = md.MarketDataProvider(config["market_data"])

    def test_dynamic_count_and_cache(self):
        payload = {"data": {"sz300843": {"qfqday": bars()}}}
        urls = []

        def read(url):
            urls.append(url)
            return json.dumps(payload).encode()

        with patch.object(self.provider, "_read", side_effect=read):
            self.provider.get_kline("300843", "SZ", "2026-01-01", self.now)
            self.provider.get_kline("300843", "SZ", "2026-01-01", self.now)
        self.assertIn(",day,,,265,qfq", urls[0])
        self.assertEqual(len(urls), 1)
        with patch.object(self.provider, "_read", side_effect=read):
            self.provider.get_kline("300843", "SZ", "2020-01-01", self.now)
        self.assertIn(",day,,,500,qfq", urls[-1])
        with patch.object(self.provider, "_read", side_effect=read):
            self.provider.get_kline("300843", "SZ", "2026-12-02", self.now)
        self.assertIn(",day,,,30,qfq", urls[-1])

    def test_archive_boundary_and_invalid_order(self):
        rows = bars()
        self.assertFalse(any(r[0] == "2026-12-02" for r in md.closed_bars(rows, self.now.replace(hour=15, minute=4))))
        self.assertEqual(md.closed_bars(rows, self.now)[-1][0], "2026-12-02")
        self.assertEqual(md.closed_bars(rows[::-1], self.now), [])
        self.assertEqual(md.closed_bars(rows + [rows[-1]], self.now), [])
        self.assertEqual(md.closed_bars([["bad", "10", "10", "10", "10", "1"]], self.now), [])

    def test_three_measures_are_distinct(self):
        rows = bars("2026-12-01", volume=500) + [["2026-12-02", "10", "10.6", "10.6", "10", "2500"]]
        rows[1][5] = "0"  # 与 v1.2 一致：脏前序行跳过，不参与均量。
        snapshot = md.closed_snapshot("300843", "SZ", rows, len(rows) - 1)
        self.assertEqual(snapshot.vol_metric_kind, "closed_v_pv")
        self.assertAlmostEqual(snapshot.chg_pct, 6.0)
        self.assertEqual(snapshot.vol_ratio, 5.0)
        self.assertAlmostEqual(snapshot.v20, 2500 / ((19 * 1000 + 500) / 20))
        self.assertFalse(snapshot.sealed)
        self.assertEqual(snapshot.sealed_method, "approx_none")

    def test_bad_bars_do_not_produce_metrics(self):
        for rows in ([], [bars()[-1]], [["2026-12-01", "10", "0", "10", "10", "1"], bars()[-1]]):
            self.assertIsNone(md.closed_snapshot("300843", "SZ", rows, len(rows) - 1))

    def test_historical_and_same_day_after_close(self):
        payload = json.dumps({"data": {"sz300843": {"qfqday": bars()}}}).encode()
        with patch.object(self.provider, "_read", return_value=payload):
            same_day = self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now)
            historical = self.provider.get_t0_snapshot("300843", "SZ", "2026-11-30", self.now.replace(hour=10))
        self.assertEqual(same_day.bar_date, "2026-12-02")
        self.assertEqual(historical.bar_date, "2026-11-30")
        self.assertFalse(historical.is_intraday)

    def test_missing_current_archive_stays_gray(self):
        payload = json.dumps({"data": {"sz300843": {"qfqday": bars("2026-12-01")}}}).encode()
        with patch.object(self.provider, "_read", return_value=payload), patch.object(
                self.provider, "_tencent_quote", side_effect=AssertionError("收盘模式不得调快照")):
            self.assertIsNone(self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now))


class IntradayProviderTests(unittest.TestCase):
    def setUp(self):
        config = pg.default_config()
        config["market_data"]["volume_source"] = "intraday_snapshot"
        self.config = config["market_data"]
        self.provider = md.MarketDataProvider(self.config)
        self.now = md.market_time(md.datetime(2026, 12, 2, 10, 30))
        self.quote = (self.now, 10.6, 10, 6.0, 2.5, 12.0)

    def test_primary_and_backup_only_use_five_day_thresholds(self):
        with patch.object(self.provider, "_tencent_quote", return_value=self.quote):
            snapshot = self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now)
        self.assertEqual(snapshot.data_source, "tencent_qt")
        self.assertEqual(snapshot.vol_metric_kind, "intraday_5d_vr")
        self.assertIsNone(snapshot.v20)
        self.assertFalse(snapshot.sealed)
        self.assertFalse(snapshot.fallback_used)
        with patch.object(self.provider, "_tencent_quote", side_effect=ConnectionResetError()), patch.object(
                self.provider, "_eastmoney_quote", return_value=self.quote):
            snapshot = self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now)
        self.assertEqual(snapshot.data_source, "eastmoney_f50")
        self.assertTrue(snapshot.fallback_used)
        self.assertEqual(snapshot.vol_ratio, 2.5)

    def test_exact_limit_up_not_inferred(self):
        quote = (*self.quote[:5], 10.6)
        with patch.object(self.provider, "_tencent_quote", return_value=quote):
            self.assertTrue(self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now).sealed)
        with patch.object(self.provider, "_tencent_quote", return_value=self.quote):
            self.assertFalse(self.provider.get_t0_snapshot("600186", "SH", "2026-12-02", self.now).sealed)

    def test_time_windows(self):
        with patch.object(self.provider, "_tencent_quote", side_effect=AssertionError("不得取快照")), patch.object(
                self.provider, "get_kline", side_effect=AssertionError("保护窗不得取日K")):
            for now in (self.now.replace(hour=9, minute=29), self.now.replace(hour=9, minute=45)):
                self.assertIsNone(self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", now))
            self.assertIsNone(self.provider.get_t0_snapshot("300843", "SZ", "2026-12-05", self.now.replace(day=5)))
        with patch.object(self.provider, "_tencent_quote", side_effect=OSError()), patch.object(
                self.provider, "_eastmoney_quote", side_effect=OSError()), patch.object(
                self.provider, "get_kline", return_value=[]):
            self.assertIsNone(self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now.replace(hour=15, minute=6)))

    def test_stale_or_future_snapshot_rejected(self):
        for quote in ((self.now.replace(day=1), *self.quote[1:]), (self.now.replace(hour=16), *self.quote[1:])):
            with patch.object(self.provider, "_tencent_quote", return_value=quote), patch.object(
                    self.provider, "_eastmoney_quote", side_effect=OSError()):
                self.assertIsNone(self.provider.get_t0_snapshot("300843", "SZ", "2026-12-02", self.now))

    def test_tencent_field_positions(self):
        fields = [""] * 50
        for index, value in ((3, "10.6"), (4, "10"), (30, "20261202103000"), (32, "6.0"), (49, "2.5"), (47, "12.0")):
            fields[index] = value
        with patch.object(self.provider, "_read", return_value=("~".join(fields)).encode("gbk")):
            quote = self.provider._tencent_quote("300843", "SZ")
        self.assertEqual(quote[0], self.now)
        self.assertEqual(tuple(map(float, quote[1:])), self.quote[1:])

    def test_eastmoney_flt2_and_integer_normalization(self):
        data = {"f43": 10.6, "f50": 2.5, "f51": 12.0, "f59": 2, "f60": 10,
                "f86": int(self.now.timestamp()), "f170": 6.0}
        with patch.object(self.provider, "_read", return_value=json.dumps({"data": data}).encode()) as read:
            self.assertEqual(self.provider._eastmoney_quote("300843", "SZ"), self.quote)
        self.assertIn("fltt=2", read.call_args.args[0])
        data = {key: (int(value * 100) if key in ("f43", "f50", "f51", "f60", "f170") else value)
                for key, value in data.items()}
        with patch.object(self.provider, "_read", return_value=json.dumps({"data": data}).encode()):
            quote = self.provider._eastmoney_quote("300843", "SZ")
        self.assertEqual(quote[0], self.now)
        self.assertEqual(tuple(map(float, quote[1:])), self.quote[1:])

    def test_timezone_normalization(self):
        self.assertEqual(md.market_time(datetime(2026, 12, 2, 2, 30, tzinfo=UTC)).hour, 10)
        self.assertEqual(md.market_time(datetime(2026, 12, 2, 10, 30)).tzinfo, md.SHANGHAI)


if __name__ == "__main__":
    unittest.main()
