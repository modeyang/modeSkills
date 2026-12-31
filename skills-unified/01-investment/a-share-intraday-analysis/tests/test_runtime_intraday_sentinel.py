"""Offline unit tests for runtime_intraday_sentinel.py (pure synthetic data).

Covers all 7 anti-intuition hard red-lights plus event-2 fallback/state-transitions,
event-3 generic-sector blocklist / theme multi-author / hard-catalyst / source_ledger
red-flag / finagent_offline cap, 4-slot avoidance windows, single-stock condition
merging, limit-down cooldown upgrade, and CLI end-to-end flows.
"""
from __future__ import annotations

import datetime as dt
import inspect
import json
import os
import sqlite3
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_intraday_sentinel as ris  # noqa: E402
import runtime_private_holdings as rph  # noqa: E402
import runtime_regime_context as rrc  # noqa: E402
import runtime_sector_counter_trend as rsct  # noqa: E402
import runtime_timeline_feed as rtf  # noqa: E402

SH = ris.SHANGHAI


def _seed_calendar(runtime_dir: Path, trading_dates: list[str], *, year: int = 2026) -> None:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 2,
        "year": year,
        "fetched_at": "2026-12-25T08:00:00+08:00",
        "source": "synthetic",
        "rolling_dates_iso": trading_dates,
        "rolling_dates_compact": [d.replace("-", "") for d in trading_dates],
        "rolling_count": len(trading_dates),
        "dates_iso": trading_dates,
        "dates_compact": [d.replace("-", "") for d in trading_dates],
        "count": len(trading_dates),
    }
    (runtime_dir / f"calendar_{year}.json").write_text(json.dumps(payload), encoding="utf-8")


def _write_ma_cache(state_dir: Path, trade_date: str, positions: dict[str, dict[str, Any]]) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / f"ma_cache_{trade_date}.json"
    path.write_text(
        json.dumps({
            "schema_version": 1,
            "trade_date": trade_date,
            "generated_at": f"{trade_date}T09:00:00+08:00",
            "positions": positions,
            "gaps": [],
        }),
        encoding="utf-8",
    )
    return path


def _make_holdings(positions: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "status": "observed",
        "date": "2026-12-24",
        "source_time": "2026-12-24T15:05:00+08:00",
        "positions": positions,
    }


def _create_finagent_db(db_path: Path, *, wal_mode: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    if wal_mode:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA wal_autocheckpoint=0;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS ingestion_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            status TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS raw_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            source_post_id TEXT NOT NULL,
            author_username TEXT,
            author_name TEXT,
            created_at TEXT,
            fetched_at TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS fact_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_event_id INTEGER NOT NULL,
            event_key TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            sentiment TEXT NOT NULL,
            score REAL NOT NULL,
            confidence REAL NOT NULL,
            tags_json TEXT,
            evidence_json TEXT,
            generated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_signal_raw_event ON fact_signals(raw_event_id);
        """
    )
    conn.commit()
    return conn


class RuntimeIntradaySentinelTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime_dir = self.root / "runtime"
        self.state_dir = self.runtime_dir / "sentinel"
        self.trade_date = "2026-12-25"
        _seed_calendar(self.runtime_dir, ["2026-12-23", "2026-12-24", "2026-12-25"])
        # Keep the suite offline without injecting false degraded errors into legacy tests.
        self._orig_eval_surge = ris._evaluate_sector_surge_events

        def _offline_surge_guard(**kwargs: Any) -> tuple[list[dict[str, Any]], int, int]:
            if kwargs.get("concept_rotation_fetcher") is None and kwargs.get("industry_rotation_fetcher") is None:
                return [], 0, 0
            return self._orig_eval_surge(**kwargs)

        self._surge_block = mock.patch.object(
            ris,
            "_evaluate_sector_surge_events",
            side_effect=_offline_surge_guard,
        )
        self._industry_http_guard = mock.patch.object(
            ris,
            "_fetch_industry_rotation_summary",
            side_effect=AssertionError("unexpected real :18975 industry HTTP call"),
        )
        self._leaders_http_guard = mock.patch.object(
            ris,
            "fetch_board_top_leaders",
            return_value=[],
        )
        self._rtf_leaders_guard = mock.patch.object(rtf, "fetch_board_top_leaders", return_value=[])
        self._rtf_names_guard = mock.patch.object(rtf, "fetch_batch_quote_names", return_value={})
        self._rrc_loopback_guard = mock.patch.object(
            rrc, "fetch_loopback_json", side_effect=AssertionError("unexpected real loopback HTTP call (rrc)"),
        )
        self._rsct_loopback_guard = mock.patch.object(
            rsct, "fetch_loopback_json", side_effect=AssertionError("unexpected real loopback HTTP call (rsct)"),
        )
        self._rtf_loopback_guard = mock.patch.object(
            rtf, "fetch_loopback_json", side_effect=AssertionError("unexpected real loopback HTTP call (rtf)"),
        )
        self._cache_dir_env = mock.patch.dict(
            os.environ,
            {"HEATMAP_STOCK_BOARD_CACHE_DIR": str(self.root / "empty_stock_board_cache")},
            clear=False,
        )
        self._cache_dir_env.start()
        self._rrc_loopback_guard.start()
        self._rsct_loopback_guard.start()
        self._rtf_loopback_guard.start()
        self._surge_block.start()
        self._industry_http_guard.start()
        self._leaders_http_guard.start()
        self._rtf_leaders_guard.start()
        self._rtf_names_guard.start()

    def tearDown(self) -> None:
        self._rtf_names_guard.stop()
        self._rtf_leaders_guard.stop()
        self._leaders_http_guard.stop()
        self._industry_http_guard.stop()
        self._surge_block.stop()
        self._rtf_loopback_guard.stop()
        self._rsct_loopback_guard.stop()
        self._rrc_loopback_guard.stop()
        self._cache_dir_env.stop()
        self._tmp.cleanup()

    # ------------------------------------------------------------------ Hard Red-Light #1
    def test_red_light_1_ma_cache_missing_fails_loud_and_refreshes_strictly_before_trade_date(self) -> None:
        """Hard Red-Light #1: missing ma_cache file or missing held code MUST emit ma_cache_missing."""
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板A", "quantity": 1000, "cost": 12.0, "price": 12.2},
            {"code": "300001", "thscode": "300001.SZ", "exchange": "SZ", "name": "合成双创B", "quantity": 500, "cost": 25.0, "price": 26.0},
        ])
        quotes = {
            "000001.SZ": {"name": "合成主板A", "cur": 12.2, "prev": 12.2, "open": 12.2, "high": 12.3, "low": 12.1, "pct": 0.0, "turn": 1.5},
            "300001.SZ": {"name": "合成双创B", "cur": 26.0, "prev": 26.0, "open": 26.0, "high": 26.2, "low": 25.8, "pct": 0.0, "turn": 2.0},
        }
        # Even inside avoidance window (10:30), ma_cache_missing is emergency and MUST NOT be suppressed.
        now = dt.datetime(2026, 12, 25, 10, 30, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 1)
        c_code, ev = ris.claim_event(now=now, state_dir=self.state_dir)
        self.assertEqual(c_code, 0)
        assert ev is not None
        self.assertEqual(ev["event_type"], "ma_cache_missing")
        self.assertTrue(ev["is_emergency"])
        self.assertEqual(ev["payload"]["missing_codes"], ["000001.SZ", "300001.SZ"])
        ris.ack_event(event_id=ev["event_id"], status="delivered", now=now, state_dir=self.state_dir)

        # Now refresh_ma_cache using REAL v_daily_qfq columns (no fake turnover_rate!) + Tencent float_mkt_cap_yi
        # plus 1 contaminated same-day bar (MUST be excluded).
        state_dir2 = self.root / "sentinel_partial"
        captured_sql: list[str] = []

        def mock_duckdb(sql: str) -> list[dict[str, Any]]:
            captured_sql.append(sql)
            # 10 trading days ending on prev_trade_date=2026-12-24
            prior_days = [
                "2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17",
                "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24",
            ]
            rows = [
                {
                    "thscode": "000001.SZ",
                    "bar_date": day,
                    "close": 10.0,
                    "volume": 12_000_000.0,
                    "amount": 120_000_000.0,  # 1.2e8 / 40e8 = 3.0%
                }
                for day in prior_days
            ]
            # Contaminated intraday bar on trade_date=2026-12-25 MUST be filtered out
            rows.append({
                "thscode": "000001.SZ",
                "bar_date": self.trade_date,
                "close": 999.0,
                "volume": 999_000_000.0,
                "amount": 9_999_000_000.0,
            })
            return rows

        ma_res = ris.refresh_ma_cache(
            trade_date=self.trade_date,
            codes=["000001.SZ"],
            state_dir=state_dir2,
            runtime_dir=self.runtime_dir,
            duckdb_query_fn=mock_duckdb,
            quote_fetcher=lambda syms: {"000001.SZ": {"cur": 10.0, "prev": 10.0, "float_mkt_cap_yi": 40.0}},
            now=now,
        )
        self.assertIn(f"date < DATE '{self.trade_date}'", captured_sql[0])
        self.assertAlmostEqual(ma_res["positions"]["000001.SZ"]["ma10"], 10.0)
        self.assertAlmostEqual(ma_res["positions"]["000001.SZ"]["avg_turn_5d"], 3.0)
        self.assertEqual(ma_res["positions"]["000001.SZ"]["track"], "trend")
        self.assertEqual(ma_res["positions"]["000001.SZ"]["ma10_status"], "ok")
        self.assertEqual(stat.S_IMODE(Path(ma_res["cache_path"]).stat().st_mode), 0o600)

        # Partial cache (missing 300001.SZ) still fails loud with missing_codes=["300001.SZ"]
        code2, _ = ris.run_precheck(
            now=dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH),
            trade_date=self.trade_date,
            state_dir=state_dir2,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code2, 0)
        _, ev2 = ris.claim_event(now=dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH), state_dir=state_dir2)
        assert ev2 is not None
        self.assertEqual(ev2["event_type"], "ma_cache_missing")
        self.assertEqual(ev2["payload"]["missing_codes"], ["300001.SZ"])
        ris.ack_event(event_id=ev2["event_id"], status="delivered", now=dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH), state_dir=state_dir2)

        # Adding a new stock via merge_existing=True preserves 000001.SZ; stale DuckDB (<prev_trade_date) is refused!
        stale_res = ris.refresh_ma_cache(
            trade_date=self.trade_date,
            codes=["688001.SH"],
            state_dir=state_dir2,
            runtime_dir=self.runtime_dir,
            merge_existing=True,
            duckdb_query_fn=lambda sql: [
                {"thscode": "688001.SH", "bar_date": f"2026-12-{10 + i:02d}", "close": 30.0, "volume": 1_000_000.0, "amount": 30_000_000.0}
                for i in range(10)  # ends 2026-12-19 < prev_trade_date 2026-12-24 -> STALE!
            ],
            quote_fetcher=lambda syms: {"688001.SH": {"cur": 30.0, "prev": 30.0, "float_mkt_cap_yi": 10.0}},
            now=now,
        )
        self.assertIn("000001.SZ", stale_res["positions"])
        self.assertNotIn("688001.SH", stale_res["positions"])
        self.assertTrue(any("ma_cache_stale_duckdb:688001.SH" in g for g in stale_res["gaps"]))

        # Newly added missing stock 688001.SH is NOT silenced by earlier 300001.SZ ma_cache_missing cooldown
        held_plus = _make_holdings([
            *held["positions"],
            {"code": "688001", "thscode": "688001.SH", "exchange": "SH", "name": "合成科创新", "quantity": 100, "cost": 30.0, "price": 30.0},
        ])
        code3, _ = ris.run_precheck(
            now=dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH),
            trade_date=self.trade_date,
            state_dir=state_dir2,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held_plus,
            quote_fetcher=lambda syms: {**quotes, "688001.SH": {"name": "合成科创新", "cur": 30.0, "prev": 30.0, "pct": 0.0, "turn": 1.0}},
        )
        self.assertEqual(code3, 0)
        _, ev3 = ris.claim_event(now=dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH), state_dir=state_dir2)
        assert ev3 is not None
        self.assertEqual(ev3["payload"]["missing_codes"], ["300001.SZ", "688001.SH"])

    # ------------------------------------------------------------------ Hard Red-Light #2
    def test_red_light_2_ex_dividend_gap_never_false_triggers_below_cost_or_unadjusted_ma10(self) -> None:
        """Hard Red-Light #2: ex-dividend gap sets cost_unadjusted_ex_dividend=True and never false-alerts."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {
                "ma10": 98.0,
                "avg_turn_5d": 2.2,
                "track": "trend",
                "prev_close_for_ex_div": 100.0,
            },
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成除权股", "quantity": 1000, "cost": 96.0, "price": 100.0},
        ])
        # Ex-dividend day: prev dropped from 100.0 -> 50.0, cur=50.5 (+1.0% on the day)
        quotes = {
            "000001.SZ": {
                "name": "XR合成除权股",
                "cur": 50.5,
                "prev": 50.0,
                "open": 50.0,
                "high": 50.8,
                "low": 49.9,
                "pct": 1.0,
                "turn": 1.5,
                "limit_up_price": 55.0,
                "limit_down_price": 45.0,
            }
        }
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )
        # Normal +1% day after ex-dividend must NOT trigger false MA10/cost alert
        self.assertEqual(code, 1)
        self.assertEqual(res["enqueued_count"], 0)

        # If same ex-div stock ALSO drops -5% (board_rapid_move), payload still marks cost_unadjusted_ex_dividend=True & below_cost_alert=False
        quotes["000001.SZ"]["cur"] = 47.5
        quotes["000001.SZ"]["pct"] = -5.0
        code2, _ = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code2, 0)
        _, ev = ris.claim_event(now=now, state_dir=self.state_dir)
        assert ev is not None
        self.assertTrue(ev["payload"]["cost_unadjusted_ex_dividend"])
        self.assertFalse(ev["payload"]["below_cost_alert"])
        self.assertTrue(ev["payload"]["below_cost_suppressed_ex_dividend"])
        self.assertTrue(ev["payload"]["ma10_unadjusted_ex_dividend"])
        cond_types = {c["type"] for c in ev["payload"]["conditions"]}
        self.assertEqual(cond_types, {"board_rapid_move"})

    # ------------------------------------------------------------------ Hard Red-Light #3
    def test_red_light_3_board_tiers_and_no_u_shape_linear_turnover_extrapolation(self) -> None:
        """Hard Red-Light #3: 20cm ±4% silent; early-morning U-shape turnover <8% never promotes trend->active."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "300001.SZ": {"ma10": 24.0, "avg_turn_5d": 3.2, "track": "trend", "prev_close_for_ex_div": 27.0},
            "688001.SH": {"ma10": 28.0, "avg_turn_5d": 2.8, "track": "trend", "prev_close_for_ex_div": 32.0},
            "430001.BJ": {"ma10": 7.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 8.0},
        })
        held = _make_holdings([
            {"code": "300001", "thscode": "300001.SZ", "exchange": "SZ", "name": "合成创业", "quantity": 100, "cost": 25.0, "price": 27.0},
            {"code": "688001", "thscode": "688001.SH", "exchange": "SH", "name": "合成科创", "quantity": 100, "cost": 33.4, "price": 32.0},
            {"code": "430001", "thscode": "430001.BJ", "exchange": "BJ", "name": "合成北交", "quantity": 100, "cost": 7.5, "price": 8.0},
        ])
        # At 09:45 (first 15m of trading):
        # - 300001.SZ moves -4.2% (20cm threshold is 6%), drawdown from high 3.5%, actual cum turn=3.8% (<8%)
        #   Linear extrapolation would be 3.8% * 16 = 60.8% -> MUST NOT promote to active!
        # - 688001.SH moves +4.5% (<6%), above MA10, actual cum turn=4.0% (<8%) -> silent
        # - 430001.BJ moves -6.5% (BJ threshold is 8%), above MA10 -> silent
        early_quotes = {
            "300001.SZ": {"name": "合成创业", "cur": 25.87, "prev": 27.0, "open": 26.8, "high": 26.85, "low": 25.8, "pct": -4.19, "turn": 3.8, "limit_up_price": 32.4, "limit_down_price": 21.6},
            "688001.SH": {"name": "合成科创", "cur": 33.44, "prev": 32.0, "open": 32.1, "high": 33.5, "low": 32.0, "pct": 4.5, "turn": 4.0, "limit_up_price": 38.4, "limit_down_price": 25.6},
            "430001.BJ": {"name": "合成北交", "cur": 7.48, "prev": 8.0, "open": 7.9, "high": 7.95, "low": 7.45, "pct": -6.5, "turn": 2.5, "limit_up_price": None, "limit_down_price": None},
        }
        now_early = dt.datetime(2026, 12, 25, 9, 45, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now_early,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: early_quotes,
        )
        self.assertEqual(code, 1)
        self.assertEqual(res["enqueued_count"], 0)

        # Now actual cumulative turnover genuinely breaks >= 8.0% (8.2%) on 300001.SZ -> promotes to active & fires drawdown!
        promoted_quotes = dict(early_quotes)
        promoted_quotes["300001.SZ"] = {**early_quotes["300001.SZ"], "turn": 8.2}
        code2, _ = ris.run_precheck(
            now=dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH),
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: promoted_quotes,
        )
        self.assertEqual(code2, 0)
        _, ev = ris.claim_event(now=dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH), state_dir=self.state_dir)
        assert ev is not None
        self.assertEqual(ev["payload"]["thscode"], "300001.SZ")
        self.assertEqual(ev["payload"]["static_track"], "trend")
        self.assertEqual(ev["payload"]["effective_track"], "active")
        self.assertTrue(ev["payload"]["intraday_promoted_to_active"])
        self.assertIn("active_drawdown_from_high", [c["type"] for c in ev["payload"]["conditions"]])

    # ------------------------------------------------------------------ Hard Red-Light #4
    def test_red_light_4_mixed_events_privacy_lock_and_zero_leak_heartbeat(self) -> None:
        """Hard Red-Light #4: mixed events all force local_chat_only & allow_feishu=False; heartbeat zero-privacy."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 12.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.6},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成平安", "quantity": 1000, "cost": 12.0, "price": 12.6},
        ])
        quotes = {
            "000001.SZ": {"name": "合成平安", "cur": 12.0, "prev": 12.6, "open": 12.5, "high": 12.5, "low": 11.95, "pct": -4.76, "turn": 3.0, "limit_up_price": 13.86, "limit_down_price": 11.34},
        }
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)

        # Seed FinAgent DB with cursor already initialized & 1 fresh matching post
        fa_db = self.root / "finagent_mixed.db"
        conn = _create_finagent_db(fa_db)
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            ((now - dt.timedelta(minutes=5)).isoformat(), (now - dt.timedelta(minutes=3)).isoformat()),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p0', 'seed_user', ?, ?, ?)",
            ((now - dt.timedelta(minutes=10)).isoformat(), (now - dt.timedelta(minutes=10)).isoformat(), json.dumps({"text": "old"})),
        )
        conn.commit()
        # Pre-seed cursor=1 so next insert id=2 is read immediately
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / f"sentinel_state_{self.trade_date}.json").write_text(
            json.dumps({**ris._default_sentinel_state(self.trade_date), "finagent_cursor_id": 1}),
            encoding="utf-8",
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p2', '@CatalystBot', ?, ?, ?)",
            ((now - dt.timedelta(minutes=2)).isoformat(), (now - dt.timedelta(minutes=1)).isoformat(), json.dumps({"text": "突发 000001 签约大单"})),
        )
        conn.commit()
        conn.close()

        # P90 breadth triggers Event 2 in the same round
        def mock_heatmap(url: str, timeout: float) -> dict[str, Any]:
            return {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 85.0,
                    "median_daily_return_pct": -2.4,
                    "coverage_pct": 99.8,
                    "sampled_at": (now - dt.timedelta(seconds=20)).isoformat(),
                    "membership_partial": True,
                },
            }

        code, res = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=fa_db,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
            heatmap_fetcher=mock_heatmap,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 3)

        seen_types: set[str] = set()
        for _ in range(3):
            c_code, ev = ris.claim_event(now=now, state_dir=self.state_dir)
            self.assertEqual(c_code, 0)
            assert ev is not None
            self.assertEqual(ev["delivery_channel"], "local_chat_only")
            self.assertIs(ev["allow_feishu"], False)
            seen_types.add(ev["event_type"])
        self.assertEqual(seen_types, {"position_defense", "market_light_shift", "catalyst_alert"})

        # Verify stats file & heartbeat output contain ZERO stock codes, names, or holdings terms
        stats_file = self.state_dir / f"sentinel_stats_{self.trade_date}.json"
        stats_raw = stats_file.read_text(encoding="utf-8")
        hb = ris.get_heartbeat(trade_date=self.trade_date, state_dir=self.state_dir, now=now)
        for text in (stats_raw, hb["line"]):
            self.assertNotIn("000001", text)
            self.assertNotIn("合成平安", text)
            for forbidden in ("持仓", "成本", "盈亏", "positions", "holdings"):
                self.assertNotIn(forbidden, text)
        self.assertIn("哨兵心跳：运行 1 轮｜触发 1｜跳过 0", hb["line"])

    # ------------------------------------------------------------------ Hard Red-Light #5
    def test_red_light_5_crash_lease_no_double_consume_retry_once_and_late_cooldown(self) -> None:
        """Hard Red-Light #5: claim without ack blocks double-consume for 10m, retries once after lease, no early cooldown."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 13.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 13.4},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板", "quantity": 100, "cost": 13.4, "price": 13.4},
        ])
        # Right-trend break: cost 13.4 >= MA10 13, price 12.8 is below MA10 and above the -6% stop (12.596).
        quotes = {
            "000001.SZ": {"name": "合成主板", "cur": 12.8, "prev": 13.4, "open": 13.2, "high": 13.2, "low": 12.7, "pct": -4.48, "turn": 2.0, "limit_up_price": 14.74, "limit_down_price": 12.06},
        }
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)

        code, res = ris.run_precheck(
            now=t0,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 1)

        # Precheck MUST NOT pre-write cooldown or daily quota
        st_after_precheck = json.loads((self.state_dir / f"sentinel_state_{self.trade_date}.json").read_text(encoding="utf-8"))
        self.assertEqual(st_after_precheck["daily_quota_used"], 0)
        self.assertEqual(st_after_precheck["cooldowns"], {})

        # First claim at t0 (simulate worker crash -> NO ack)
        c1, ev1 = ris.claim_event(now=t0, state_dir=self.state_dir)
        self.assertEqual(c1, 0)
        assert ev1 is not None
        self.assertEqual(ev1["status"], "in_flight")
        self.assertEqual(ev1["retry_count"], 0)

        # At t0+5m (before 10m lease expires): cannot double-consume
        c2, ev2 = ris.claim_event(now=t0 + dt.timedelta(minutes=5), state_dir=self.state_dir)
        self.assertEqual(c2, 1)
        self.assertIsNone(ev2)

        # At t0+11m (after 10m lease expires, before 15m TTL): allowed to retry ONCE
        t_retry = t0 + dt.timedelta(minutes=11)
        c3, ev3 = ris.claim_event(now=t_retry, state_dir=self.state_dir)
        self.assertEqual(c3, 0)
        assert ev3 is not None
        self.assertEqual(ev3["event_id"], ev1["event_id"])
        self.assertEqual(ev3["retry_count"], 1)

        # Still no 120m cooldown before delivered ack
        st_before_ack = json.loads((self.state_dir / f"sentinel_state_{self.trade_date}.json").read_text(encoding="utf-8"))
        self.assertEqual(st_before_ack["daily_quota_used"], 0)
        self.assertEqual(st_before_ack["cooldowns"], {})

        # Delivered ack writes 120m cooldown & consumes 1 quota (even though 2 conditions merged: rapid move + below MA10!)
        self.assertGreaterEqual(len(ev3["payload"]["conditions"]), 2)
        a_code, a_res = ris.ack_event(event_id=ev3["event_id"], status="delivered", now=t_retry, state_dir=self.state_dir)
        self.assertEqual(a_code, 0)
        self.assertEqual(a_res["daily_quota_used"], 1)

        # Within 120m cooldown: normal alert suppressed
        code_cd, res_cd = ris.run_precheck(
            now=t_retry + dt.timedelta(minutes=30),
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code_cd, 1)
        self.assertEqual(res_cd["enqueued_count"], 0)

        # Upgrade event: hitting real limit_down breaks normal 120m cooldown!
        ld_quotes = {
            "000001.SZ": {**quotes["000001.SZ"], "cur": 11.34, "pct": -10.0},
        }
        code_up, res_up = ris.run_precheck(
            now=t_retry + dt.timedelta(minutes=35),
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: ld_quotes,
        )
        self.assertEqual(code_up, 0)
        self.assertEqual(res_up["enqueued_count"], 1)
        _, ev_up = ris.claim_event(now=t_retry + dt.timedelta(minutes=35), state_dir=self.state_dir)
        assert ev_up is not None
        self.assertTrue(ev_up["is_emergency"])
        self.assertIn("limit_down", [c["type"] for c in ev_up["payload"]["conditions"]])

    def test_ack_failed_does_not_lock_cooldown_and_dead_letters_after_retry_limit(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 13.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.6},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板", "quantity": 100, "cost": 12.0, "price": 12.6},
        ])
        quotes = {
            "000001.SZ": {"name": "合成主板", "cur": 12.0, "prev": 12.6, "open": 12.5, "high": 12.5, "low": 11.95, "pct": -4.76, "turn": 2.0},
        }
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        _, ev = ris.claim_event(now=t0, state_dir=self.state_dir)
        assert ev is not None
        _, r1 = ris.ack_event(event_id=ev["event_id"], status="failed", now=t0 + dt.timedelta(minutes=1), state_dir=self.state_dir)
        self.assertEqual(r1["status"], "requeued")
        self.assertFalse(r1["cooldown_locked"])

        _, ev_retry = ris.claim_event(now=t0 + dt.timedelta(minutes=2), state_dir=self.state_dir)
        assert ev_retry is not None
        _, r2 = ris.ack_event(event_id=ev_retry["event_id"], status="failed", now=t0 + dt.timedelta(minutes=3), state_dir=self.state_dir)
        self.assertEqual(r2["status"], "dead_letter")
        self.assertFalse(r2["cooldown_locked"])
        st = json.loads((self.state_dir / f"sentinel_state_{self.trade_date}.json").read_text(encoding="utf-8"))
        self.assertEqual(st["cooldowns"], {})
        self.assertEqual(st["daily_quota_used"], 0)
        hb = ris.get_heartbeat(trade_date=self.trade_date, state_dir=self.state_dir, now=t0)
        self.assertEqual(hb["stats"]["errors"], 1)

    # ------------------------------------------------------------------ Hard Red-Light #6
    def test_red_light_6_wal_uncheckpointed_sqlite_immediate_read_under_50ms(self) -> None:
        """Hard Red-Light #6: real WAL SQLite without checkpoint is immediately readable in <50ms."""
        fa_db = self.root / "wal_live.db"
        writer = _create_finagent_db(fa_db, wal_mode=True)
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        writer.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            ((now - dt.timedelta(minutes=5)).isoformat(), (now - dt.timedelta(minutes=2)).isoformat()),
        )
        writer.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'init_1', 'seed', ?, ?, ?)",
            ((now - dt.timedelta(minutes=15)).isoformat(), (now - dt.timedelta(minutes=15)).isoformat(), json.dumps({"text": "init"})),
        )
        writer.commit()

        # First run initializes cursor to MAX(id)=1 without replaying history
        code_init, _ = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=fa_db,
            skip_positions=True,
            skip_market_light=True,
        )
        self.assertEqual(code_init, 1)

        # Write new WAL row WITHOUT checkpointing (keep writer open, wal_autocheckpoint=0)
        writer.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'wal_live_2', '@WalReporter', ?, ?, ?)",
            ((now - dt.timedelta(minutes=1)).isoformat(), now.isoformat(), json.dumps({"text": "快讯 300001 获批新产品"})),
        )
        writer.execute(
            "INSERT INTO fact_signals(raw_event_id, event_key, signal_type, sentiment, score, confidence, tags_json, evidence_json, generated_at) "
            "VALUES (2, 'ev_2', 'flash', 'positive', 88.0, 0.9, '[\"300001\"]', '[]', ?)",
            (now.isoformat(),),
        )
        writer.commit()
        wal_file = Path(f"{fa_db}-wal")
        self.assertTrue(wal_file.is_file() and wal_file.stat().st_size > 0)

        wl_path = self.state_dir / "sentinel_watchlist.json"
        wl_path.write_text(json.dumps({"symbols": [{"code": "300001", "aliases": ["合成特锐"]}]}), encoding="utf-8")

        try:
            state = ris._load_state_unlocked(self.state_dir, self.trade_date)
            t_start = time.perf_counter()
            events, err_d, deg_d = ris._evaluate_finagent_events(
                trade_date=self.trade_date,
                now=now + dt.timedelta(seconds=5),
                state=state,
                finagent_db=fa_db,
                watchlist_path=wl_path,
                source_ledger_path=None,
                held_codes6=set(),
                deadline=time.monotonic() + 5.0,
            )
            elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        finally:
            writer.close()

        self.assertEqual(err_d, 0)
        self.assertEqual(deg_d, 0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "catalyst_alert")
        self.assertEqual(events[0]["payload"]["raw_event_id"], 2)
        self.assertLess(elapsed_ms, 50.0, f"WAL cursor query took {elapsed_ms:.2f}ms (>= 50ms)")

    # ------------------------------------------------------------------ Hard Red-Light #7
    def test_red_light_7_zero_network_outside_session_and_non_trading_day(self) -> None:
        """Hard Red-Light #7: non-trading day, lunch break, pre-market, post-market -> 0 network, 0 events, exit 1."""
        def _must_not_call(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("network/data fetcher MUST NOT be called outside session or on non-trading day")

        cases = [
            ("non_trading_day", "2026-12-26", dt.datetime(2026, 12, 26, 10, 0, tzinfo=SH)),
            ("pre_market", "2026-12-25", dt.datetime(2026, 12, 25, 9, 20, tzinfo=SH)),
            ("lunch_break", "2026-12-25", dt.datetime(2026, 12, 25, 12, 0, tzinfo=SH)),
            ("post_market", "2026-12-25", dt.datetime(2026, 12, 25, 15, 5, tzinfo=SH)),
        ]
        for label, td, ts in cases:
            with self.subTest(case=label):
                sdir = self.root / f"sentinel_{label}"
                code, res = ris.run_precheck(
                    now=ts,
                    trade_date=td,
                    state_dir=sdir,
                    runtime_dir=self.runtime_dir,
                    finagent_db=None,
                    holdings_loader=_must_not_call,
                    quote_fetcher=_must_not_call,
                    heatmap_fetcher=_must_not_call,
                    hithink_breadth_fetcher=_must_not_call,
                    concept_rotation_fetcher=_must_not_call,
                    industry_rotation_fetcher=_must_not_call,
                )
                self.assertEqual(code, 1)
                self.assertEqual(res["enqueued_count"], 0)
                self.assertEqual(res["stats"]["errors"], 0)
                self.assertEqual(res["stats"]["skipped"], 1)
                self.assertFalse((sdir / "events").exists() and list((sdir / "events").glob("*.json")))

    # ------------------------------------------------------------------ Event 2: Market light & fallback
    def test_event_2_heatmap_priority_membership_partial_no_fallback_and_transitions(self) -> None:
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        fallback_calls = 0

        def mock_fallback(timeout: float) -> dict[str, Any]:
            nonlocal fallback_calls
            fallback_calls += 1
            return {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "source": "hithink_market_snapshot"}

        # 1) membership_partial=True with valid decliner_share_pct & coverage>=95 MUST NOT trigger fallback
        def hm_partial_ok(url: str, timeout: float) -> dict[str, Any]:
            return {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 72.0,
                    "median_daily_return_pct": -1.2,
                    "coverage_pct": 99.5,
                    "sampled_at": (now - dt.timedelta(seconds=30)).isoformat(),
                    "membership_partial": True,
                },
            }

        # Round 1 yellow->red (streak=1, not yet triggered)
        c1, _ = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_positions=True, heatmap_fetcher=hm_partial_ok, hithink_breadth_fetcher=mock_fallback,
        )
        self.assertEqual(c1, 1)
        self.assertEqual(fallback_calls, 0)

        # Round 2 yellow->red (consecutive 2 rounds -> triggers!)
        t2 = now + dt.timedelta(minutes=5)
        c2, _ = ris.run_precheck(
            now=t2, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_positions=True,
            heatmap_fetcher=lambda u, t: {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 74.0,
                    "median_daily_return_pct": -1.3,
                    "coverage_pct": 99.2,
                    "sampled_at": (t2 - dt.timedelta(seconds=20)).isoformat(),
                    "membership_partial": True,
                },
            },
            hithink_breadth_fetcher=mock_fallback,
        )
        self.assertEqual(c2, 0)
        self.assertEqual(fallback_calls, 0)
        _, ev_red = ris.claim_event(now=t2, state_dir=self.state_dir)
        assert ev_red is not None
        self.assertEqual(ev_red["payload"]["from_light"], "yellow")
        self.assertEqual(ev_red["payload"]["to_light"], "red")
        ris.ack_event(event_id=ev_red["event_id"], status="delivered", now=t2, state_dir=self.state_dir)

        # 2) Repair: red -> yellow_intraday_repair after 2 consecutive rounds (NEVER official 'green')
        for step in (1, 2):
            ts = t2 + dt.timedelta(minutes=5 * step)
            rc, _ = ris.run_precheck(
                now=ts, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
                finagent_db=None, skip_positions=True,
                heatmap_fetcher=lambda u, t, _ts=ts: {
                    "stale": False,
                    "market_breadth": {
                        "decliner_share_pct": 45.0,
                        "median_daily_return_pct": 0.6,
                        "coverage_pct": 99.0,
                        "sampled_at": (_ts - dt.timedelta(seconds=10)).isoformat(),
                    },
                },
                hithink_breadth_fetcher=mock_fallback,
            )
            self.assertEqual(rc, 1 if step == 1 else 0)
        _, ev_rep = ris.claim_event(now=t2 + dt.timedelta(minutes=10), state_dir=self.state_dir)
        assert ev_rep is not None
        self.assertEqual(ev_rep["payload"]["to_light"], "yellow_intraday_repair")
        self.assertNotEqual(ev_rep["payload"]["to_light"], "green")
        self.assertTrue(ev_rep["payload"]["not_official_green_light"])

        # 3) All 4 fallback gates trigger hithink fallback: missing decliner, coverage<95, stale=True/"true", lag>360s, HTTP 503, future sampled_at
        bad_payloads = [
            {"stale": False, "market_breadth": {"advancer_share_pct": 20.0, "median_daily_return_pct": -1.5, "coverage_pct": 99.0, "sampled_at": now.isoformat()}},
            {"stale": False, "market_breadth": {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "coverage_pct": 90.0, "sampled_at": now.isoformat()}},
            {"stale": True, "market_breadth": {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "coverage_pct": 99.0, "sampled_at": now.isoformat()}},
            {"stale": "true", "market_breadth": {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "coverage_pct": 99.0, "sampled_at": now.isoformat()}},
            {"http_status": 503, "error_category": "warming", "market_breadth": {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "coverage_pct": 99.0, "sampled_at": now.isoformat()}},
            {"stale": False, "market_breadth": {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "coverage_pct": 99.0, "sampled_at": (now - dt.timedelta(seconds=370)).isoformat()}},
            {"stale": False, "market_breadth": {"decliner_share_pct": 75.0, "median_daily_return_pct": -1.5, "coverage_pct": 99.0, "sampled_at": (now + dt.timedelta(seconds=120)).isoformat()}},
        ]
        for idx, bad in enumerate(bad_payloads):
            fb_before = fallback_calls
            breadth, degraded, reason = ris._fetch_intraday_market_breadth(
                trade_date=self.trade_date,
                now=now,
                deadline=time.monotonic() + 5.0,
                sector_heatmap_url=None,
                heatmap_fetcher=lambda u, t, _b=bad: _b,
                hithink_breadth_fetcher=mock_fallback,
            )
            self.assertIsNotNone(breadth, f"case {idx} should fall back")
            self.assertTrue(degraded)
            self.assertIsNotNone(reason)
            self.assertEqual(fallback_calls, fb_before + 1)

    def test_heatmap_stale_age_threshold_360s_boundary(self) -> None:
        now = dt.datetime(2026, 12, 25, 11, 15, tzinfo=SH)
        fallback_calls = 0

        def mock_fallback(_timeout: float) -> dict[str, Any]:
            nonlocal fallback_calls
            fallback_calls += 1
            return {"decliner_share_pct": 55.0, "median_daily_return_pct": -0.3, "source": "hithink_market_snapshot"}

        def make_payload(age_sec: int) -> dict[str, Any]:
            return {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 52.0,
                    "median_daily_return_pct": -0.2,
                    "coverage_pct": 99.5,
                    "sampled_at": (now - dt.timedelta(seconds=age_sec)).isoformat(),
                },
            }

        self.assertEqual(ris.HEATMAP_MAX_STALE_AGE_SEC, 360.0)

        # age_sec = 290s (within :18975 5m refresh window) and exact 360s boundary MUST NOT degrade
        for fresh_age in (290, 360):
            breadth, degraded, reason = ris._fetch_intraday_market_breadth(
                trade_date=self.trade_date,
                now=now,
                deadline=time.monotonic() + 5.0,
                sector_heatmap_url=None,
                heatmap_fetcher=lambda u, t, _a=fresh_age: make_payload(_a),
                hithink_breadth_fetcher=mock_fallback,
            )
            self.assertIsNotNone(breadth, f"age={fresh_age}s should stay on heatmap")
            assert breadth is not None
            self.assertFalse(degraded)
            self.assertIsNone(reason)
            self.assertEqual(breadth["source"], "sector_heatmap_summary")
            self.assertEqual(fallback_calls, 0)

        # age_sec = 370s (> 360s) MUST degrade to hithink with dynamic sampled_at_lag_gt_360s reason
        breadth_stale, degraded_stale, reason_stale = ris._fetch_intraday_market_breadth(
            trade_date=self.trade_date,
            now=now,
            deadline=time.monotonic() + 5.0,
            sector_heatmap_url=None,
            heatmap_fetcher=lambda u, t: make_payload(370),
            hithink_breadth_fetcher=mock_fallback,
        )
        self.assertIsNotNone(breadth_stale)
        self.assertTrue(degraded_stale)
        self.assertEqual(reason_stale, "sampled_at_lag_gt_360s(370.0)")
        self.assertEqual(fallback_calls, 1)

    # ------------------------------------------------------------------ Event 3: Generic filter, theme, ledger, offline
    def test_event_3_generic_blocklist_theme_rules_red_flag_and_offline_daily_cap(self) -> None:
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        fa_db = self.root / "finagent_rules.db"
        conn = _create_finagent_db(fa_db)
        # Last success run was 60 minutes ago -> triggers finagent_offline (>45m)
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            ((now - dt.timedelta(minutes=65)).isoformat(), (now - dt.timedelta(minutes=60)).isoformat()),
        )
        conn.commit()

        # Pre-seed cursor=0, watchlist with generic sector aliases (must be blocked) + valid theme
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / f"sentinel_state_{self.trade_date}.json").write_text(
            json.dumps({**ris._default_sentinel_state(self.trade_date), "finagent_cursor_id": 0}),
            encoding="utf-8",
        )
        wl_path = self.state_dir / "sentinel_watchlist.json"
        wl_path.write_text(
            json.dumps({
                "symbols": [
                    {"code": "000002", "aliases": ["机器人", "AI", "算力", "芯片", "合成万科"]},
                ],
                "themes": ["固态电池"],
            }),
            encoding="utf-8",
        )
        # Seed source_ledger.jsonl with red flag on @shill_user
        ledger_path = self.runtime_dir / "source_ledger.jsonl"
        ledger_path.write_text(
            json.dumps({
                "author_handle": "@Shill_User",
                "author_key": "shill_user",
                "verdict": "falsified",
                "error_tags": ["UNVERIFIED_RUMOR"],
            }) + "\n",
            encoding="utf-8",
        )

        # Insert posts:
        # 1) Only generic sector words -> MUST be blocked
        # 2) Backfilled old post (created 10h ago) -> MUST be filtered out
        # 3) Single theme mention without hard verb -> MUST NOT fire alone
        # 4) Second distinct author mentions same theme within 30m -> FIRES with red_flag!
        posts = [
            ("p1", "author_a", now - dt.timedelta(minutes=5), now - dt.timedelta(minutes=2), "今天机器人、AI、算力、芯片都很热闹"),
            ("p2", "author_b", now - dt.timedelta(hours=10), now - dt.timedelta(minutes=2), "合成万科 重大新闻（旧贴补采）"),
            ("p3", "author_c", now - dt.timedelta(minutes=4), now - dt.timedelta(minutes=2), "固态电池板块讨论升温"),
            ("p4", "@shill_user", now - dt.timedelta(minutes=3), now - dt.timedelta(minutes=1), "固态电池关注度上升"),
        ]
        for pid, author, c_dt, f_dt, txt in posts:
            conn.execute(
                "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
                "VALUES ('x', ?, ?, ?, ?, ?)",
                (pid, author, c_dt.isoformat(), f_dt.isoformat(), json.dumps({"text": txt})),
            )
        conn.commit()
        conn.close()

        code, res = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=fa_db,
            watchlist_path=wl_path,
            source_ledger_path=ledger_path,
            skip_positions=True,
            skip_market_light=True,
        )
        self.assertEqual(code, 0)
        # Expect exactly 2 events: finagent_offline + theme multi-author catalyst_alert
        self.assertEqual(res["enqueued_count"], 2)

        claimed = []
        for _ in range(2):
            _, ev = ris.claim_event(now=now, state_dir=self.state_dir)
            assert ev is not None
            claimed.append(ev)
            ris.ack_event(event_id=ev["event_id"], status="delivered", now=now, state_dir=self.state_dir)

        by_type = {e["event_type"]: e for e in claimed}
        self.assertIn("finagent_offline", by_type)
        self.assertIn("catalyst_alert", by_type)
        cat = by_type["catalyst_alert"]
        self.assertEqual(cat["payload"]["theme"], "固态电池")
        self.assertEqual(cat["payload"]["trigger_mode"], "multi_author_30m")
        self.assertEqual(cat["payload"]["source_flag"], "red_flag")
        self.assertIn("UNVERIFIED_RUMOR", cat["payload"]["author_red_flags"])

        # finagent_offline MUST NOT fire a second time on the same day (daily cap = 1)
        code_again, res_again = ris.run_precheck(
            now=now + dt.timedelta(minutes=10),
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=fa_db,
            watchlist_path=wl_path,
            source_ledger_path=ledger_path,
            skip_positions=True,
            skip_market_light=True,
        )
        self.assertEqual(code_again, 1)
        self.assertEqual(res_again["enqueued_count"], 0)

    # ------------------------------------------------------------------ 4-slot avoidance & P90 exemption
    def test_avoidance_window_suppresses_normal_and_exempts_p90_and_limit_down(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 13.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.6},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板", "quantity": 100, "cost": 12.0, "price": 12.6},
        ])
        # Inside avoidance window 14:40: normal -4.5% drop suppressed; P90 ice point exempt!
        now_avoid = dt.datetime(2026, 12, 25, 14, 40, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now_avoid,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "合成主板", "cur": 12.03, "prev": 12.6, "open": 12.5, "high": 12.5, "low": 12.0, "pct": -4.52, "turn": 2.0, "limit_up_price": 13.86, "limit_down_price": 11.34},
            },
            heatmap_fetcher=lambda u, t: {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 84.5,
                    "median_daily_return_pct": -2.3,
                    "coverage_pct": 99.5,
                    "sampled_at": (now_avoid - dt.timedelta(seconds=10)).isoformat(),
                },
            },
        )
        self.assertEqual(code, 0)
        self.assertTrue(res["in_avoidance_window"])
        self.assertEqual(res["enqueued_count"], 1)
        _, ev = ris.claim_event(now=now_avoid, state_dir=self.state_dir)
        assert ev is not None
        self.assertEqual(ev["event_type"], "market_light_shift")
        self.assertEqual(ev["payload"]["trigger_reason"], "p90_ice_point")
        self.assertTrue(ev["is_emergency"])

    def test_daily_quota_cap_8_ttl_expiry_hard_catalyst_verb_and_state_chain_sync(self) -> None:
        # 1) Position regular cap is 6 (2 slots reserved for non-position regulars; total still 8).
        # Nine position_defense plunges share the position pool, so only 6 enqueue; limit_down still passes.
        codes = [f"00000{i}.SZ" for i in range(1, 10)]
        _write_ma_cache(self.state_dir, self.trade_date, {
            c: {"ma10": 15.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.0}
            for c in codes
        })
        held = _make_holdings([
            {"code": c[:6], "thscode": c, "exchange": "SZ", "name": f"合成{i}", "quantity": 100, "cost": 10.0, "price": 12.0}
            for i, c in enumerate(codes)
        ])
        quotes = {
            c: {"name": f"合成{i}", "cur": 11.4, "prev": 12.0, "open": 11.9, "high": 11.9, "low": 11.3, "pct": -5.0, "turn": 2.0, "limit_up_price": 13.2, "limit_down_price": 10.8}
            for i, c in enumerate(codes)
        }
        t0 = dt.datetime(2026, 12, 25, 9, 45, tzinfo=SH)
        code, res = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 6)
        for _ in range(6):
            _, ev = ris.claim_event(now=t0, state_dir=self.state_dir)
            assert ev is not None
            self.assertEqual(ev["event_type"], "position_defense")
            ack = ris.ack_event(event_id=ev["event_id"], status="delivered", now=t0, state_dir=self.state_dir)
            self.assertEqual(ack[1]["position_quota_used"], ack[1]["daily_quota_used"])
        self.assertEqual(ack[1]["daily_quota_used"], 6)
        self.assertEqual(ack[1]["position_quota_used"], 6)

        # 7th-9th regular position_defense blocked by the position cap of 6.
        # If 000009 hits a real limit_down, the emergency still passes.
        quotes["000009.SZ"]["cur"] = 10.8
        quotes["000009.SZ"]["pct"] = -10.0
        code_em, res_em = ris.run_precheck(
            now=t0 + dt.timedelta(minutes=5), trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code_em, 0)
        self.assertEqual(res_em["enqueued_count"], 1)

        # 2) TTL 15m expiration cleans up unclaimed event & increments expired counter
        c_exp, ev_exp = ris.claim_event(now=t0 + dt.timedelta(minutes=25), state_dir=self.state_dir)
        self.assertEqual(c_exp, 1)
        self.assertIsNone(ev_exp)
        hb = ris.get_heartbeat(trade_date=self.trade_date, state_dir=self.state_dir, now=t0 + dt.timedelta(minutes=25))
        self.assertEqual(hb["stats"]["expired"], 1)

        # 3) Single theme post WITH hard catalyst verb fires immediately
        sdir_verb = self.root / "sentinel_verb"
        fa_db = self.root / "finagent_verb.db"
        conn = _create_finagent_db(fa_db)
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            ((t0 - dt.timedelta(minutes=3)).isoformat(), (t0 - dt.timedelta(minutes=1)).isoformat()),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'v1', 'reporter1', ?, ?, ?)",
            ((t0 - dt.timedelta(minutes=2)).isoformat(), t0.isoformat(), json.dumps({"text": "可控核聚变 重大中标公告发布"})),
        )
        conn.commit()
        conn.close()
        sdir_verb.mkdir(parents=True, exist_ok=True)
        (sdir_verb / f"sentinel_state_{self.trade_date}.json").write_text(
            json.dumps({**ris._default_sentinel_state(self.trade_date), "finagent_cursor_id": 0}),
            encoding="utf-8",
        )
        wl_verb = sdir_verb / "sentinel_watchlist.json"
        wl_verb.write_text(json.dumps({"themes": ["可控核聚变"]}), encoding="utf-8")
        c_v, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir_verb, runtime_dir=self.runtime_dir,
            finagent_db=fa_db, watchlist_path=wl_verb, skip_positions=True, skip_market_light=True,
        )
        self.assertEqual(c_v, 0)
        _, ev_v = ris.claim_event(now=t0, state_dir=sdir_verb)
        assert ev_v is not None
        self.assertEqual(ev_v["payload"]["trigger_mode"], "hard_catalyst_verb")
        self.assertIn("中标", ev_v["payload"]["hard_catalyst_verbs"])

        # 4) State chain facts: YYYY-MM-DD.jsonl with market_light="red" drives red -> yellow_intraday_repair
        sdir_chain = self.root / "sentinel_chain"
        (self.runtime_dir / f"{self.trade_date}.jsonl").write_text(
            json.dumps({
                "trade_date": self.trade_date,
                "captured_at": f"{self.trade_date}T10:30:00+08:00",
                "slot": "10:30",
                "mode": "breadth",
                "flags": {"market_light": "red"},
            }) + "\n",
            encoding="utf-8",
        )
        for step in (1, 2):
            ts = dt.datetime(2026, 12, 25, 13, 10 + 5 * step, tzinfo=SH)
            rc, _ = ris.run_precheck(
                now=ts, trade_date=self.trade_date, state_dir=sdir_chain, runtime_dir=self.runtime_dir,
                finagent_db=None, skip_positions=True,
                heatmap_fetcher=lambda u, t, _ts=ts: {
                    "stale": False,
                    "market_breadth": {
                        "decliner_share_pct": 42.0,
                        "median_daily_return_pct": 0.8,
                        "coverage_pct": 99.0,
                        "sampled_at": (_ts - dt.timedelta(seconds=10)).isoformat(),
                    },
                },
            )
            self.assertEqual(rc, 1 if step == 1 else 0)
        _, ev_chain = ris.claim_event(now=dt.datetime(2026, 12, 25, 13, 20, tzinfo=SH), state_dir=sdir_chain)
        assert ev_chain is not None
        self.assertEqual(ev_chain["payload"]["from_light"], "red")
        self.assertEqual(ev_chain["payload"]["to_light"], "yellow_intraday_repair")

    def test_cli_entrypoints_heartbeat_and_override(self) -> None:
        ov_path = self.runtime_dir / "cli_overrides.json"
        rc_list = rph.main(["override", "--action", "list", "--trade-date", self.trade_date, "--overrides-path", str(ov_path)])
        self.assertEqual(rc_list, 0)
        rc_hb = ris.main(["heartbeat", "--trade-date", self.trade_date, "--state-dir", str(self.state_dir)])
        self.assertEqual(rc_hb, 0)

    def test_egm_regressions_suspended_zero_naive_utc_avoidance_cursor_and_dedupe(self) -> None:
        """EGM blind-review regressions: suspended cur=0, small XD dividend, naive UTC WAL, 11:28 emergency, lease_token & catalyst dedupe."""
        # 1) Suspended stock cur=0.0 MUST NOT fire emergency limit_down or below_MA10!
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 12.5, "avg_turn_5d": 2.0, "track": "trend", "ma10_status": "ok", "prev_close_for_ex_div": 12.6},
            "300001.SZ": {"ma10": 20.0, "avg_turn_5d": 2.0, "track": "trend", "ma10_status": "ok", "prev_close_for_ex_div": 20.0},
            "688001.SH": {"ma10": 25.0, "avg_turn_5d": 2.5, "track": "trend", "ma10_status": "ok", "prev_close_for_ex_div": 25.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "停牌合成", "quantity": 100, "cost": 12.0, "price": 12.6},
            {"code": "300001", "thscode": "300001.SZ", "exchange": "SZ", "name": "小额除息", "quantity": 100, "cost": 20.0, "price": 20.0},
            {"code": "688001", "thscode": "688001.SH", "exchange": "SH", "name": "放量破线", "quantity": 100, "cost": 25.0, "price": 25.0},
        ])
        t_open = dt.datetime(2026, 12, 25, 9, 55, tzinfo=SH)
        quotes = {
            # Suspended: cur=0.0, limit_down=11.34 -> MUST be silent!
            "000001.SZ": {"name": "停牌合成", "cur": 0.0, "prev": 12.6, "open": 0.0, "high": 0.0, "low": 0.0, "pct": 0.0, "turn": 0.0, "limit_up_price": 13.86, "limit_down_price": 11.34},
            # Small XD cash dividend (<1%): XD prefix, prev dropped 0.5% (20.0->19.9), cur=19.95 -> MA10 unadjusted, MUST NOT fire trend_below_ma10!
            "300001.SZ": {"name": "XD小额除息", "cur": 19.95, "prev": 19.9, "open": 19.9, "high": 20.0, "low": 19.9, "pct": 0.25, "turn": 1.2, "limit_up_price": 23.88, "limit_down_price": 15.92},
            # Trend stock promoted to active (turn=8.5%) gapping below MA10 (24.5 < 25.0) with <2.5% drawdown -> MUST still fire trend_below_ma10!
            "688001.SH": {"name": "放量破线", "cur": 24.5, "prev": 25.0, "open": 24.6, "high": 24.7, "low": 24.4, "pct": -2.0, "turn": 8.5, "limit_up_price": 30.0, "limit_down_price": 20.0},
        }
        code, res = ris.run_precheck(
            now=t_open, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 1)
        _, ev = ris.claim_event(now=t_open, state_dir=self.state_dir)
        assert ev is not None
        self.assertEqual(ev["payload"]["thscode"], "688001.SH")
        self.assertTrue(ev["payload"]["intraday_promoted_to_active"])
        self.assertIn("trend_below_ma10", [c["type"] for c in ev["payload"]["conditions"]])

        # 2) ack rejects wrong lease_token and rejects pending events
        bad_rc, bad_ack = ris.ack_event(event_id=ev["event_id"], status="delivered", lease_token="wrong_tok", now=t_open, state_dir=self.state_dir)
        self.assertEqual(bad_rc, 1)
        self.assertEqual(bad_ack["status"], "conflict_lease_token_mismatch")
        ok_rc, _ = ris.ack_event(event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"], now=t_open, state_dir=self.state_dir)
        self.assertEqual(ok_rc, 0)

        # 3) Naive UTC timestamps in FinAgent DB + 'completed' ingestion_run + same-symbol multi-post dedupe + avoidance cursor safety
        sdir_fa = self.root / "sentinel_utc"
        fa_db = self.root / "finagent_utc.db"
        conn = _create_finagent_db(fa_db)
        # CST 10:28 = UTC 02:28 (naive UTC string!)
        t_avoid = dt.datetime(2026, 12, 25, 10, 28, tzinfo=SH)
        t_after = dt.datetime(2026, 12, 25, 10, 36, tzinfo=SH)
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'completed')",
            ("2026-12-25T02:20:00", "2026-12-25T02:25:00"),
        )
        for idx in range(5):
            conn.execute(
                "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
                "VALUES ('x', ?, ?, ?, ?, ?)",
                (f"utc_{idx}", f"u{idx}", "2026-12-25T02:24:00", "2026-12-25T02:26:00", json.dumps({"text": f"突发 000001 签约 #{idx}"})),
            )
        conn.commit()
        conn.close()
        sdir_fa.mkdir(parents=True, exist_ok=True)
        (sdir_fa / f"sentinel_state_{self.trade_date}.json").write_text(
            json.dumps({**ris._default_sentinel_state(self.trade_date), "finagent_cursor_id": 0}),
            encoding="utf-8",
        )
        wl = sdir_fa / "sentinel_watchlist.json"
        wl.write_text(json.dumps({"symbols": [{"code": "000001", "aliases": []}]}), encoding="utf-8")

        # Inside avoidance window (10:28): Event 3 skipped so cursor stays 0 (not swallowed!)
        c_av, r_av = ris.run_precheck(
            now=t_avoid, trade_date=self.trade_date, state_dir=sdir_fa, runtime_dir=self.runtime_dir,
            finagent_db=fa_db, watchlist_path=wl, skip_positions=True, skip_market_light=True,
        )
        self.assertEqual(c_av, 1)
        st_av = json.loads((sdir_fa / f"sentinel_state_{self.trade_date}.json").read_text(encoding="utf-8"))
        self.assertEqual(st_av["finagent_cursor_id"], 0)

        # After avoidance window (10:36): 5 posts for same symbol 000001 dedupe to EXACTLY 1 event, and NO false finagent_offline!
        c_af, r_af = ris.run_precheck(
            now=t_after, trade_date=self.trade_date, state_dir=sdir_fa, runtime_dir=self.runtime_dir,
            finagent_db=fa_db, watchlist_path=wl, skip_positions=True, skip_market_light=True,
        )
        self.assertEqual(c_af, 0)
        self.assertEqual(r_af["enqueued_count"], 1)
        _, ev_cat = ris.claim_event(now=t_after, state_dir=sdir_fa)
        assert ev_cat is not None
        self.assertEqual(ev_cat["event_type"], "catalyst_alert")

        # 4) 11:25-11:30 avoidance window (e.g. 11:28): emergency P90 still bypasses, regular stays silent
        sdir_1128 = self.root / "sentinel_1128"
        t_1128 = dt.datetime(2026, 12, 25, 11, 28, tzinfo=SH)
        c_1128, r_1128 = ris.run_precheck(
            now=t_1128, trade_date=self.trade_date, state_dir=sdir_1128, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_positions=True,
            heatmap_fetcher=lambda u, t: {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 85.0,
                    "median_daily_return_pct": -2.4,
                    "coverage_pct": 99.5,
                    "sampled_at": (t_1128 - dt.timedelta(seconds=15)).isoformat(),
                },
            },
        )
        self.assertEqual(c_1128, 0)
        self.assertTrue(r_1128["in_avoidance_window"])

    # ------------------------------------------------------------------ Action Card & Drawdown-Reduction Hard Red-Lights
    def test_action_card_ex_dividend_blocks_profit_protection_deep_loss_and_unadjusted_levels(self) -> None:
        """Hard Red-Light #1 (Action Card): ex-dividend MUST NEVER trigger profit_protection or deep_loss_alert or use unadjusted cost."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 98.0, "ma20": 95.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 100.0},
            "000002.SZ": {"ma10": 50.0, "ma20": 49.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 50.0},
        })
        held = _make_holdings([
            # Ex-dividend 10-for-10: cost=96.0, prev drops 100->50; cur=47.5 (-5% today, naive vs cost would be -50.5%!)
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成除权深跌", "quantity": 1000, "cost": 96.0, "price": 100.0},
            # Small XD dividend: cost=49.5, prev drops 50->49.6, cur=49.8 (+0.6% above naive cost, high=51.5 -> dd=3.3%)
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成小除息", "quantity": 500, "cost": 49.5, "price": 50.0},
        ])
        quotes = {
            "000001.SZ": {
                "name": "XR合成除权深跌", "cur": 47.5, "prev": 50.0, "open": 49.5,
                "high": 49.8, "low": 47.2, "pct": -5.0, "turn": 2.0,
                "limit_up_price": 55.0, "limit_down_price": 45.0,
            },
            "000002.SZ": {
                "name": "XD合成小除息", "cur": 49.8, "prev": 49.6, "open": 50.0,
                "high": 51.5, "low": 49.5, "pct": 0.4, "turn": 1.5,
                "limit_up_price": 54.56, "limit_down_price": 44.64,
            },
            "000300.SH": {"name": "沪深300", "cur": 3880.0, "prev": 4000.0, "pct": -3.0},
        }
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        # Only 000001.SZ (board_rapid_move -5%) fires; 000002.SZ stays silent (no false profit_protection!)
        self.assertEqual(res["enqueued_count"], 1)
        _, ev = ris.claim_event(now=now, state_dir=self.state_dir)
        assert ev is not None
        self.assertEqual(ev["event_type"], "position_defense")
        self.assertFalse(ev["is_emergency"])
        p = ev["payload"]
        cond_types = {c["type"] for c in p["conditions"]}
        self.assertEqual(cond_types, {"board_rapid_move"})
        self.assertNotIn("deep_loss_alert", cond_types)
        self.assertNotIn("profit_protection", cond_types)
        self.assertIsNone(p["unrealized_pnl"])
        self.assertIsNone(p["unrealized_pnl_pct"])
        self.assertIsNone(p["vs_ma10_pct"])
        self.assertIsNone(p["vs_ma20_pct"])
        # Day PnL uses exchange ex-div prev (50.0), so (47.5 - 50.0) * 1000 = -2500.0
        self.assertAlmostEqual(p["day_pnl"], -2500.0)
        dl = p["defense_levels"]
        self.assertTrue(dl["reference_only"])
        self.assertTrue(dl["ex_dividend_cost_excluded"])
        # Unadjusted cost (96.0) / -8% (88.32) / unadjusted MA10 (98.0) MUST NEVER appear in defense levels
        for val in (dl["defense_line"], dl["invalidation_line"]):
            if val is not None:
                self.assertLess(val, 60.0)
        if dl["rebound_trim_zone"] is not None:
            for val in dl["rebound_trim_zone"]:
                self.assertLess(val, 60.0)

    def test_action_card_suspended_or_missing_hs300_never_fakes_alpha_or_portfolio_neg_alpha(self) -> None:
        """Hard Red-Light #2: suspended stock or missing/zero HS300 MUST NOT emit fake alpha or portfolio_negative_alpha."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 20.0, "ma20": 19.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 20.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成跌股", "quantity": 1000, "cost": 10.0, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成停牌", "quantity": 1000, "cost": 20.0, "price": 20.0},
        ])
        seen_symbols: list[list[str]] = []

        def mock_fetch_missing_hs300(syms: list[str]) -> dict[str, dict[str, Any]]:
            seen_symbols.append(list(syms))
            return {
                "000001.SZ": {"name": "合成跌股", "cur": 9.55, "prev": 10.0, "open": 9.9, "high": 9.95, "low": 9.5, "pct": -4.5, "turn": 2.0},
                "000002.SZ": {"name": "合成停牌", "cur": 0.0, "prev": 20.0, "open": 0.0, "high": 0.0, "low": 0.0, "pct": 0.0, "turn": 0.0},
                # HS300 present with cur=0.0 (invalid/unopened)
                "000300.SH": {"name": "沪深300", "cur": 0.0, "prev": 4000.0, "pct": 0.0},
            }

        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=mock_fetch_missing_hs300,
        )
        # Single batch Tencent request includes sh000300 (zero extra RTT)
        self.assertEqual(len(seen_symbols), 1)
        self.assertIn("sh000300", seen_symbols[0])
        self.assertEqual(code, 0)
        # Only 000001.SZ position_defense fires; NO portfolio_negative_alpha when HS300 invalid!
        self.assertEqual(res["enqueued_count"], 1)
        _, ev = ris.claim_event(now=now, state_dir=self.state_dir)
        assert ev is not None
        self.assertEqual(ev["event_type"], "position_defense")
        self.assertIsNone(ev["payload"]["alpha_vs_hs300_pp"])
        self.assertIsNone(ev["payload"]["hs300_pct"])
        ris.ack_event(event_id=ev["event_id"], status="delivered", now=now, state_dir=self.state_dir)

        # Case 2: All positions suspended (cur=0.0) even with valid HS300 -> NO portfolio_negative_alpha!
        sdir2 = self.root / "sentinel_all_susp"
        _write_ma_cache(sdir2, self.trade_date, {
            "000002.SZ": {"ma10": 20.0, "ma20": 19.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 20.0},
        })
        held_susp = _make_holdings([
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成停牌", "quantity": 1000, "cost": 20.0, "price": 20.0},
        ])
        code_s, res_s = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=sdir2, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_susp,
            quote_fetcher=lambda syms: {
                "000002.SZ": {"name": "合成停牌", "cur": 0.0, "prev": 20.0, "pct": 0.0, "turn": 0.0},
                "000300.SH": {"name": "沪深300", "cur": 4100.0, "prev": 4000.0, "pct": 2.5},
            },
        )
        self.assertEqual(code_s, 1)
        self.assertEqual(res_s["enqueued_count"], 0)

    def test_action_card_overweight_fields_and_portfolio_negative_alpha_cooldown_and_upgrade(self) -> None:
        """Hard Red-Light #3 & Rule C: weight_pct > 50% overweight_alert, holdings_mv_only, and portfolio_negative_alpha 180m + single -3pp upgrade."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.5, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        # ever_above_ma10 keeps this name on the right-trend path after MA10 rises above cost.
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 9.5, "entry_date": "2026-12-18",
                    "peak_price": 9.9, "peak_pnl_pct": 4.2, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": None,
                    "ever_above_ma10": True,
                },
            },
        }), encoding="utf-8")
        held = _make_holdings([
            # ~75% of holdings MV -> overweight_alert=True
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成重仓", "quantity": 3000, "cost": 9.5, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成轻仓", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        # Portfolio prev MV = 30k + 10k = 40k; day pct = (30k*(-3%) + 10k*(-1%))/40k = -2.5%; HS300 = 0.0% -> alpha = -2.5pp (<= -2.0 warning)
        quotes_warn = {
            # high stays under the seeded peak 9.9 so a cross-day bar cannot arm trailing at +5%.
            "000001.SZ": {"name": "合成重仓", "cur": 9.7, "prev": 10.0, "open": 9.85, "high": 9.85, "low": 9.65, "pct": -3.0, "turn": 2.0},
            "000002.SZ": {"name": "合成轻仓", "cur": 9.9, "prev": 10.0, "open": 10.0, "high": 10.05, "low": 9.88, "pct": -1.0, "turn": 1.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        code, res = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_warn,
        )
        self.assertEqual(code, 0)
        # Expect portfolio_negative_alpha (warning) + position_defense for 000001.SZ (below MA10 + profit_protection) + 000002.SZ (below MA10)
        self.assertEqual(res["enqueued_count"], 3)

        # Priority: portfolio_negative_alpha first!
        _, ev_port = ris.claim_event(now=t0, state_dir=self.state_dir)
        assert ev_port is not None
        self.assertEqual(ev_port["event_type"], "portfolio_negative_alpha")
        self.assertEqual(ev_port["delivery_channel"], "local_chat_only")
        self.assertIs(ev_port["allow_feishu"], False)
        self.assertEqual(ev_port["payload"]["severity"], "warning")
        self.assertEqual(ev_port["payload"]["weight_basis"], "holdings_mv_only")
        self.assertAlmostEqual(ev_port["payload"]["portfolio_day_pct"], -2.5)
        self.assertAlmostEqual(ev_port["payload"]["portfolio_alpha_vs_hs300_pp"], -2.5)
        self.assertIn("组合负 Alpha 失血预警", ris.render_position_action_card(ev_port))
        ris.ack_event(event_id=ev_port["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # Next claim: 000001.SZ (larger loss impact than 000002.SZ) with full action card payload
        _, ev_pos = ris.claim_event(now=t0, state_dir=self.state_dir)
        assert ev_pos is not None
        self.assertEqual(ev_pos["event_type"], "position_defense")
        p = ev_pos["payload"]
        self.assertEqual(p["thscode"], "000001.SZ")
        self.assertEqual(p["weight_basis"], "holdings_mv_only")
        self.assertNotIn("total_asset", p)
        self.assertNotIn("cash", p)
        self.assertAlmostEqual(p["position_market_value"], 29100.0)
        self.assertGreater(p["weight_pct"], 50.0)
        self.assertTrue(p["overweight_alert"])
        self.assertAlmostEqual(p["unrealized_pnl"], 600.0)
        self.assertAlmostEqual(p["unrealized_pnl_pct"], round((9.7 / 9.5 - 1.0) * 100.0, 4))
        self.assertAlmostEqual(p["day_pnl"], -900.0)
        self.assertAlmostEqual(p["alpha_vs_hs300_pp"], -3.0)
        self.assertAlmostEqual(p["vs_ma10_pct"], round((9.7 / 10.5 - 1.0) * 100.0, 4))
        self.assertAlmostEqual(p["vs_ma20_pct"], round((9.7 / 10.0 - 1.0) * 100.0, 4))
        self.assertTrue(p["defense_levels"]["reference_only"])
        self.assertIn("profit_protection", [c["type"] for c in p["conditions"]])
        card_text = ris.render_position_action_card(ev_pos)
        self.assertIn("超重>50%", card_text)
        self.assertIn("reference_only", card_text)
        ris.ack_event(event_id=ev_pos["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # Ack 3rd event (000002.SZ) so queue is clean
        _, ev_pos2 = ris.claim_event(now=t0, state_dir=self.state_dir)
        assert ev_pos2 is not None
        self.assertFalse(ev_pos2["payload"]["overweight_alert"])
        ris.ack_event(event_id=ev_pos2["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # 60m later (within 180m cooldown): still -2.5pp -> suppressed!
        t_cd = t0 + dt.timedelta(minutes=60)
        code_cd, res_cd = ris.run_precheck(
            now=t_cd, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_warn,
        )
        self.assertEqual(code_cd, 1)
        self.assertEqual(res_cd["enqueued_count"], 0)

        # 70m later (still within 180m cooldown): portfolio drops to -3.5pp (<= -3.0) -> allowed ONE severe upgrade!
        t_sev = t0 + dt.timedelta(minutes=70)
        quotes_sev = {
            "000001.SZ": {**quotes_warn["000001.SZ"], "cur": 9.6, "pct": -4.0},
            "000002.SZ": {**quotes_warn["000002.SZ"], "cur": 9.8, "pct": -2.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        code_sev, res_sev = ris.run_precheck(
            now=t_sev, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_sev,
        )
        self.assertEqual(code_sev, 0)
        self.assertEqual(res_sev["enqueued_count"], 1)
        _, ev_sev = ris.claim_event(now=t_sev, state_dir=self.state_dir)
        assert ev_sev is not None
        self.assertEqual(ev_sev["event_type"], "portfolio_negative_alpha")
        self.assertEqual(ev_sev["payload"]["severity"], "severe")
        ris.ack_event(event_id=ev_sev["event_id"], status="delivered", now=t_sev, state_dir=self.state_dir)

        # Subsequent severe check on same day (even 200m later): portfolio_negative_alpha severe upgrade already used once -> blocked!
        # (Individual position_defense cooldowns expired after 120m and may re-trigger under quota=8, but portfolio_negative_alpha MUST NOT.)
        t_sev2 = dt.datetime(2026, 12, 25, 14, 10, tzinfo=SH)
        code_sev2, res_sev2 = ris.run_precheck(
            now=t_sev2, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_sev,
        )
        self.assertFalse(
            any("portfolio_negative_alpha" in eid for eid in res_sev2["enqueued_ids"]),
            f"portfolio_negative_alpha severe upgrade should only fire once per day, got {res_sev2['enqueued_ids']}",
        )
        # Verify by claiming all queued events at t_sev2: none is portfolio_negative_alpha
        if code_sev2 == 0:
            for _ in range(res_sev2["enqueued_count"]):
                _, ev_after = ris.claim_event(now=t_sev2, state_dir=self.state_dir)
                assert ev_after is not None
                self.assertNotEqual(ev_after["event_type"], "portfolio_negative_alpha")

    def test_deep_loss_8pct_warning_10pct_emergency_and_cooldown_anti_spam(self) -> None:
        """Hard Red-Light #4: -8% fires regular deep_loss_alert; -10% upgrades to is_emergency=True and respects upgrade cooldown."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 8.0, "ma20": 7.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 9.3},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成深亏", "quantity": 1000, "cost": 10.0, "price": 9.3},
        ])
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        # -8.5% unrealized loss (cur=9.15, cost=10.0), daily move only -1.6% (above MA10=8.0) -> ONLY deep_loss_alert warning
        q_8 = {
            "000001.SZ": {"name": "合成深亏", "cur": 9.15, "prev": 9.3, "open": 9.3, "high": 9.3, "low": 9.1, "pct": -1.61, "turn": 1.5, "limit_up_price": 10.23, "limit_down_price": 8.37},
            "000300.SH": {"name": "沪深300", "cur": 3880.0, "prev": 4000.0, "pct": -3.0},
        }
        code8, res8 = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: q_8,
        )
        self.assertEqual(code8, 0)
        self.assertEqual(res8["enqueued_count"], 1)
        _, ev8 = ris.claim_event(now=t0, state_dir=self.state_dir)
        assert ev8 is not None
        # Main-board static hard stop is -6%, so -8.5% is already hard_stop_immediate (emergency, no quota).
        self.assertTrue(ev8["is_emergency"])
        self.assertFalse(ev8["consumes_quota"])
        dl_conds = [c for c in ev8["payload"]["conditions"] if c["type"] == "deep_loss_alert"]
        self.assertEqual(len(dl_conds), 1)
        self.assertEqual(dl_conds[0]["severity"], "warning")
        hard_conds = [c for c in ev8["payload"]["conditions"] if c["type"] == "hard_stop"]
        self.assertEqual(hard_conds[0]["stop_stage"], "hard_stop_immediate")
        ris.ack_event(event_id=ev8["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # Within 120m cooldown at -8.8%: suppressed!
        q_88 = {**q_8, "000001.SZ": {**q_8["000001.SZ"], "cur": 9.12, "pct": -1.94}}
        c_sup, r_sup = ris.run_precheck(
            now=t0 + dt.timedelta(minutes=15), trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: q_88,
        )
        self.assertEqual(c_sup, 1)
        self.assertEqual(r_sup["enqueued_count"], 0)

        # Drops to -10.5% (cur=8.95) even inside avoidance window (10:30) and inside 120m normal cooldown -> EMERGENCY upgrade!
        t_em = dt.datetime(2026, 12, 25, 10, 30, tzinfo=SH)
        q_10 = {**q_8, "000001.SZ": {**q_8["000001.SZ"], "cur": 8.95, "pct": -3.76}}
        c_em, r_em = ris.run_precheck(
            now=t_em, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: q_10,
        )
        self.assertEqual(c_em, 0)
        self.assertEqual(r_em["enqueued_count"], 1)
        _, ev10 = ris.claim_event(now=t_em, state_dir=self.state_dir)
        assert ev10 is not None
        self.assertTrue(ev10["is_emergency"])
        self.assertFalse(ev10["consumes_quota"])
        dl_em = [c for c in ev10["payload"]["conditions"] if c["type"] == "deep_loss_alert"]
        self.assertEqual(dl_em[0]["severity"], "emergency")
        ris.ack_event(event_id=ev10["event_id"], status="delivered", now=t_em, state_dir=self.state_dir)

        # Repeated -10.8% 10m later MUST be suppressed by upgrade_cooldown (anti-spam)!
        q_108 = {**q_8, "000001.SZ": {**q_8["000001.SZ"], "cur": 8.92, "pct": -4.09}}
        c_spam, r_spam = ris.run_precheck(
            now=t_em + dt.timedelta(minutes=10), trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: q_108,
        )
        self.assertEqual(c_spam, 1)
        self.assertEqual(r_spam["enqueued_count"], 0)

    def test_multi_position_hit_sorted_by_severity_and_loss_impact_protects_quota(self) -> None:
        """Hard Red-Light #5: severity + loss sort so a low-risk surge never steals the non-board cap of 6."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 8.0, "ma20": 7.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 9.3},
            "000003.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000004.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000005.SZ": {"ma10": 8.0, "ma20": 7.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 9.3},
            "000006.SZ": {"ma10": 8.0, "ma20": 7.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 9.0},
            "000007.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000008.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000009.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000010.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000011.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000012.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _make_holdings([
            # 000001: low-risk surge +5% (rank 4) — dropped once the non-board cap of 6 is full.
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成低危涨", "quantity": 5000, "cost": 10.0, "price": 10.0},
            # 000002: deep_loss warning -8.5%, small loss (-850 yuan) (rank 2)
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成深亏小", "quantity": 1000, "cost": 10.0, "price": 9.3},
            # 000003: plunge -5%, loss (-500 yuan) (rank 3)
            {"code": "000003", "thscode": "000003.SZ", "exchange": "SZ", "name": "合成普跌小", "quantity": 1000, "cost": 10.0, "price": 10.0},
            # 000004: plunge -5%, HUGE day loss (-5000 yuan) (rank 3)
            {"code": "000004", "thscode": "000004.SZ", "exchange": "SZ", "name": "合成普跌大", "quantity": 10000, "cost": 10.0, "price": 10.0},
            # 000005: deep_loss warning -8.5%, HUGE unrealized loss (-8500 yuan) (rank 2)
            {"code": "000005", "thscode": "000005.SZ", "exchange": "SZ", "name": "合成深亏大", "quantity": 10000, "cost": 10.0, "price": 9.3},
            # 000006: emergency deep_loss -11% (rank 1, is_emergency=True, exempt from regular quota)
            {"code": "000006", "thscode": "000006.SZ", "exchange": "SZ", "name": "合成紧急亏", "quantity": 1000, "cost": 10.0, "price": 9.0},
            # 000007..000010: plunge -5% with graduated losses (-4000, -3000, -2000, -1000) (rank 3)
            {"code": "000007", "thscode": "000007.SZ", "exchange": "SZ", "name": "合成普跌7", "quantity": 8000, "cost": 10.0, "price": 10.0},
            {"code": "000008", "thscode": "000008.SZ", "exchange": "SZ", "name": "合成普跌8", "quantity": 6000, "cost": 10.0, "price": 10.0},
            {"code": "000009", "thscode": "000009.SZ", "exchange": "SZ", "name": "合成普跌9", "quantity": 4000, "cost": 10.0, "price": 10.0},
            {"code": "000010", "thscode": "000010.SZ", "exchange": "SZ", "name": "合成普跌10", "quantity": 2000, "cost": 10.0, "price": 10.0},
            {"code": "000011", "thscode": "000011.SZ", "exchange": "SZ", "name": "合成普跌11", "quantity": 9000, "cost": 10.0, "price": 10.0},
            {"code": "000012", "thscode": "000012.SZ", "exchange": "SZ", "name": "合成普跌12", "quantity": 7000, "cost": 10.0, "price": 10.0},
        ])
        quotes = {
            "000001.SZ": {"name": "合成低危涨", "cur": 10.5, "prev": 10.0, "open": 10.1, "high": 10.5, "low": 10.1, "pct": 5.0, "turn": 2.0},
            "000002.SZ": {"name": "合成深亏小", "cur": 9.15, "prev": 9.3, "open": 9.3, "high": 9.3, "low": 9.1, "pct": -1.61, "turn": 1.5},
            "000003.SZ": {"name": "合成普跌小", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000004.SZ": {"name": "合成普跌大", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000005.SZ": {"name": "合成深亏大", "cur": 9.15, "prev": 9.3, "open": 9.3, "high": 9.3, "low": 9.1, "pct": -1.61, "turn": 1.5},
            "000006.SZ": {"name": "合成紧急亏", "cur": 8.9, "prev": 9.0, "open": 9.0, "high": 9.0, "low": 8.88, "pct": -1.11, "turn": 1.5},
            "000007.SZ": {"name": "合成普跌7", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000008.SZ": {"name": "合成普跌8", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000009.SZ": {"name": "合成普跌9", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000010.SZ": {"name": "合成普跌10", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000011.SZ": {"name": "合成普跌11", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            "000012.SZ": {"name": "合成普跌12", "cur": 9.5, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.45, "pct": -5.0, "turn": 2.0},
            # HS300 down -3% so portfolio_negative_alpha doesn't trigger here
            "000300.SH": {"name": "沪深300", "cur": 3880.0, "prev": 4000.0, "pct": -3.0},
        }
        now = dt.datetime(2026, 12, 25, 9, 55, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        # 3 emergencies do not consume the cap.
        # Position regular cap is 6, so the two smallest plunges and the rank-4 surge are dropped.
        self.assertEqual(res["enqueued_count"], 9)
        claimed_codes: list[str] = []
        for _ in range(9):
            rc, ev = ris.claim_event(now=now, state_dir=self.state_dir)
            self.assertEqual(rc, 0)
            assert ev is not None
            claimed_codes.append(ev["payload"]["thscode"])
        self.assertNotIn("000001.SZ", claimed_codes)
        self.assertNotIn("000003.SZ", claimed_codes)
        self.assertNotIn("000010.SZ", claimed_codes)
        self.assertEqual(claimed_codes[0], "000006.SZ")
        self.assertEqual(
            claimed_codes[1:3],
            ["000005.SZ", "000002.SZ"],
        )
        self.assertEqual(len(claimed_codes[3:]), 6)

    def test_position_quota_reserves_non_position_ack_failed_and_legacy_state(self) -> None:
        """6 delivered position_defense alerts leave 2 slots for real catalyst_alert and market_light_shift."""
        codes = [f"00000{i}.SZ" for i in range(1, 8)]
        _write_ma_cache(self.state_dir, self.trade_date, {
            c: {"ma10": 15.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.0}
            for c in codes
        })
        held = _make_holdings([
            {"code": c[:6], "thscode": c, "exchange": "SZ", "name": f"合成{i}", "quantity": 100, "cost": 10.0, "price": 12.0}
            for i, c in enumerate(codes, start=1)
        ])

        def quotes_for(limit_down_code: str | None = None) -> dict[str, dict[str, Any]]:
            out = {
                c: {
                    "name": f"合成{i}", "cur": 11.4, "prev": 12.0, "open": 11.9, "high": 11.9,
                    "low": 11.3, "pct": -5.0, "turn": 2.0, "limit_up_price": 13.2, "limit_down_price": 10.8,
                }
                for i, c in enumerate(codes, start=1)
            }
            if limit_down_code:
                out[limit_down_code]["cur"] = 10.8
                out[limit_down_code]["pct"] = -10.0
            return out

        t0 = dt.datetime(2026, 12, 25, 9, 45, tzinfo=SH)
        first_held = _make_holdings(held["positions"][:6])
        code, res = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: first_held,
            quote_fetcher=lambda syms: quotes_for(),
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 6)
        for _ in range(6):
            rc, ev = ris.claim_event(now=t0, state_dir=self.state_dir)
            self.assertEqual(rc, 0)
            assert ev is not None
            self.assertEqual(ev["event_type"], "position_defense")
            ack_rc, _ack = ris.ack_event(
                event_id=ev["event_id"], status="delivered", now=t0, state_dir=self.state_dir,
            )
            self.assertEqual(ack_rc, 0)

        # 7th position regular is blocked even while the reserved slots are still empty.
        code_7, res_7 = ris.run_precheck(
            now=t0 + dt.timedelta(minutes=4), trade_date=self.trade_date, state_dir=self.state_dir,
            runtime_dir=self.runtime_dir, finagent_db=None, skip_market_light=True,
            holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_for(),
        )
        self.assertEqual(res_7["enqueued_count"], 0)

        t1 = t0 + dt.timedelta(minutes=6)
        fa_db = self.root / "finagent_reserve.db"
        conn = _create_finagent_db(fa_db)
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            ((t1 - dt.timedelta(minutes=4)).isoformat(), (t1 - dt.timedelta(minutes=2)).isoformat()),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'seed', 'seed_user', ?, ?, ?)",
            ((t1 - dt.timedelta(minutes=20)).isoformat(), (t1 - dt.timedelta(minutes=20)).isoformat(), json.dumps({"text": "old"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'cat1', '@CatalystBot', ?, ?, ?)",
            ((t1 - dt.timedelta(minutes=3)).isoformat(), (t1 - dt.timedelta(minutes=1)).isoformat(), json.dumps({"text": "突发 600519 签约"})),
        )
        conn.commit()
        conn.close()
        watchlist = self.root / "watchlist.json"
        watchlist.write_text(
            json.dumps({"symbols": [{"code": "600519", "exchange": "SH"}, {"code": "600036", "exchange": "SH"}]}),
            encoding="utf-8",
        )
        state_path = self.state_dir / f"sentinel_state_{self.trade_date}.json"
        seeded = json.loads(state_path.read_text(encoding="utf-8"))
        seeded["finagent_cursor_id"] = 1
        seeded["red_streak"] = 1
        seeded["current_market_light"] = "yellow"
        state_path.write_text(json.dumps(seeded), encoding="utf-8")

        def quota_light(_url: str, _timeout: float) -> dict[str, Any]:
            return {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 75.0,
                    "median_daily_return_pct": -1.5,
                    "coverage_pct": 99.0,
                    "sampled_at": (t1 - dt.timedelta(seconds=20)).isoformat(),
                },
            }

        code_np, res_np = ris.run_precheck(
            now=t1, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=fa_db, watchlist_path=watchlist, skip_positions=True,
            heatmap_fetcher=quota_light,
        )
        self.assertEqual(code_np, 0)
        self.assertEqual(res_np["enqueued_count"], 2)
        kinds: list[str] = []
        last_ack: dict[str, Any] = {}
        for _ in range(2):
            rc, ev = ris.claim_event(now=t1, state_dir=self.state_dir)
            self.assertEqual(rc, 0)
            assert ev is not None
            kinds.append(ev["event_type"])
            self.assertFalse(ev["is_emergency"])
            ack_rc, last_ack = ris.ack_event(
                event_id=ev["event_id"], status="delivered", now=t1, state_dir=self.state_dir,
            )
            self.assertEqual(ack_rc, 0)
        self.assertEqual(set(kinds), {"catalyst_alert", "market_light_shift"})
        self.assertEqual(last_ack["position_quota_used"], 6)
        self.assertEqual(last_ack["daily_quota_used"], 8)

        t2 = t0 + dt.timedelta(minutes=10)
        conn = sqlite3.connect(fa_db)
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'cat2', '@CatalystBot', ?, ?, ?)",
            ((t2 - dt.timedelta(minutes=2)).isoformat(), (t2 - dt.timedelta(minutes=1)).isoformat(), json.dumps({"text": "突发 600036 中标"})),
        )
        conn.commit()
        conn.close()
        _code_9, res_9 = ris.run_precheck(
            now=t2, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=fa_db, watchlist_path=watchlist, skip_positions=True, skip_market_light=True,
        )
        self.assertEqual(res_9["enqueued_count"], 0)

        code_em, res_em = ris.run_precheck(
            now=t0 + dt.timedelta(minutes=12), trade_date=self.trade_date, state_dir=self.state_dir,
            runtime_dir=self.runtime_dir, finagent_db=None, skip_market_light=True,
            holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_for("000007.SZ"),
        )
        self.assertEqual(code_em, 0)
        self.assertEqual(res_em["enqueued_count"], 1)
        _, ev_em = ris.claim_event(now=t0 + dt.timedelta(minutes=12), state_dir=self.state_dir)
        assert ev_em is not None
        self.assertTrue(ev_em["is_emergency"])

        fail_dir = self.root / "fail_ack"
        _write_ma_cache(fail_dir, self.trade_date, {
            "000001.SZ": {"ma10": 15.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.0},
        })
        one = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成失败", "quantity": 100, "cost": 10.0, "price": 12.0},
        ])
        t_fail = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        ris.run_precheck(
            now=t_fail, trade_date=self.trade_date, state_dir=fail_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: one,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "合成失败", "cur": 11.4, "prev": 12.0, "pct": -5.0, "turn": 2.0, "open": 11.9, "high": 11.9, "low": 11.3},
            },
        )
        _, ev_fail = ris.claim_event(now=t_fail, state_dir=fail_dir)
        assert ev_fail is not None
        fail_rc, fail_ack = ris.ack_event(event_id=ev_fail["event_id"], status="failed", now=t_fail, state_dir=fail_dir)
        self.assertEqual(fail_rc, 0)
        self.assertEqual(fail_ack["status"], "requeued")
        state_after_fail = ris._load_state_unlocked(fail_dir, self.trade_date)
        self.assertEqual(int(state_after_fail["daily_quota_used"]), 0)
        self.assertEqual(int(state_after_fail["position_quota_used"]), 0)

        legacy_dir = self.root / "legacy"
        legacy_dir.mkdir()
        legacy = ris._default_sentinel_state(self.trade_date)
        legacy.pop("position_quota_used")
        legacy["daily_quota_used"] = 3
        (legacy_dir / f"sentinel_state_{self.trade_date}.json").write_text(json.dumps(legacy), encoding="utf-8")
        loaded = ris._load_state_unlocked(legacy_dir, self.trade_date)
        self.assertEqual(loaded["position_quota_used"], 3)
        self.assertEqual(loaded["daily_quota_used"], 3)
        clamped_dir = self.root / "legacy_clamp"
        clamped_dir.mkdir()
        clamped = ris._default_sentinel_state(self.trade_date)
        clamped.pop("position_quota_used")
        clamped["daily_quota_used"] = 8
        (clamped_dir / f"sentinel_state_{self.trade_date}.json").write_text(json.dumps(clamped), encoding="utf-8")
        loaded_clamp = ris._load_state_unlocked(clamped_dir, self.trade_date)
        self.assertEqual(loaded_clamp["position_quota_used"], 6)
        hb = ris.get_heartbeat(trade_date=self.trade_date, state_dir=legacy_dir, now=t0)
        self.assertEqual(hb["stats"]["position_quota_used"], 3)
        self.assertEqual(hb["stats"]["non_position_reserved_quota"], 2)
        self.assertEqual(hb["stats"]["daily_quota_used"], 3)
        self.assertEqual(ris.scan_privacy(hb["stats"]), [])

    def test_action_card_privacy_zero_leak_heartbeat_and_feishu_gate(self) -> None:
        """Hard Red-Light #6: action card fields stay strictly local_chat_only; heartbeat zero-leak; scan_privacy catches payload and rendered_card."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成隐私测试", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        quotes = {
            "000001.SZ": {"name": "合成隐私测试", "cur": 9.1, "prev": 10.0, "open": 9.8, "high": 9.8, "low": 9.0, "pct": -9.0, "turn": 2.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 2)  # portfolio_negative_alpha + position_defense
        for _ in range(2):
            _, ev = ris.claim_event(now=now, state_dir=self.state_dir)
            assert ev is not None
            self.assertEqual(ev["delivery_channel"], "local_chat_only")
            self.assertIs(ev["allow_feishu"], False)
            # P0-3: claim_event attaches rendered_card for both position_defense & portfolio_negative_alpha
            self.assertIn("rendered_card", ev)
            self.assertIsInstance(ev["rendered_card"], str)
            self.assertTrue(ev["rendered_card"].strip())
            # P0-2: Feishu privacy gate MUST detect both structured event payload and rendered_card text!
            self.assertTrue(ris.scan_privacy(ev["payload"]))
            self.assertTrue(ris.scan_privacy({"content": ev["rendered_card"]}))

        hb = ris.get_heartbeat(trade_date=self.trade_date, state_dir=self.state_dir, now=now)
        self.assertEqual(ris.scan_privacy(hb["stats"]), [])
        self.assertEqual(ris.scan_privacy({"line": hb["line"]}), [])
        self.assertNotIn("000001", hb["line"])
        self.assertNotIn("合成隐私测试", hb["line"])

    def test_p0_1_defense_levels_no_inversion_and_no_zero_width_rebound_zone(self) -> None:
        """P0-1 regression: verify 4 defense_levels boundary invariants (no price inversions, no [cur, cur])."""
        # 1) cur >= valid_cost AND valid_ma10 > cur -> defense_line must fall back to valid_cost (<= cur), NOT ma10 (> cur)
        dl1 = ris._compute_defense_levels(
            cur=10.2, cost=10.0, ma10=10.5, ma20=9.8, prev=10.1,
            day_high=10.3, day_low=10.0, limit_down=9.09,
            is_ex_div=False, ma_unadjusted=False,
        )
        self.assertEqual(dl1["defense_line"], 10.0)
        self.assertEqual(dl1["defense_basis"], "breakeven_cost")
        self.assertLessEqual(dl1["defense_line"], 10.2)
        self.assertIsNotNone(dl1["invalidation_line"])
        self.assertLessEqual(dl1["invalidation_line"], dl1["defense_line"])

        # 2) Deep loss > -10% (cur <= cost * 0.90) with no lower anchor -> invalidation_line MUST be None (never stop10 >= cur)
        dl2_none = ris._compute_defense_levels(
            cur=8.8, cost=10.0, ma10=9.5, ma20=9.2, prev=9.2,
            day_high=9.2, day_low=8.8, limit_down=8.8,
            is_ex_div=False, ma_unadjusted=False,
        )
        self.assertEqual(dl2_none["defense_line"], 8.8)
        self.assertIsNone(dl2_none["invalidation_line"])
        self.assertEqual(dl2_none["invalidation_basis"], "unavailable")

        # Deep loss > -10% with strictly lower limit_down -> invalidation_line < cur and <= defense_line
        dl2_ld = ris._compute_defense_levels(
            cur=8.8, cost=10.0, ma10=9.5, ma20=9.2, prev=9.2,
            day_high=9.2, day_low=8.7, limit_down=8.28,
            is_ex_div=False, ma_unadjusted=False,
        )
        self.assertEqual(dl2_ld["defense_line"], 8.7)
        self.assertEqual(dl2_ld["invalidation_line"], 8.28)
        self.assertLess(dl2_ld["invalidation_line"], 8.8)
        self.assertLessEqual(dl2_ld["invalidation_line"], dl2_ld["defense_line"])

        # 3) Global invariant: invalidation_line < defense_line <= cur even when day_low < cost * 0.92 (no same-price duplication)
        dl3 = ris._compute_defense_levels(
            cur=9.3, cost=10.0, ma10=10.5, ma20=10.2, prev=9.8,
            day_high=9.8, day_low=9.1, limit_down=None,
            is_ex_div=False, ma_unadjusted=False,
        )
        self.assertEqual(dl3["defense_line"], 9.1)
        self.assertIsNone(dl3["invalidation_line"])
        self.assertEqual(dl3["invalidation_basis"], "unavailable")

        # 4) rebound_trim_zone strictly > cur; at intraday high with no overhead anchor -> None (never [cur, cur])
        dl4 = ris._compute_defense_levels(
            cur=11.0, cost=10.0, ma10=10.4, ma20=9.9, prev=10.0,
            day_high=11.0, day_low=10.1, limit_down=9.0, limit_up=11.0,
            is_ex_div=False, ma_unadjusted=False,
        )
        self.assertIsNone(dl4["rebound_trim_zone"])
        self.assertEqual(dl4["rebound_trim_basis"], "unavailable")
        self.assertLessEqual(dl4["defense_line"], 11.0)
        self.assertLess(dl4["invalidation_line"], dl4["defense_line"])

        # rebound_trim_zone upper edge capped at limit_up when valid
        dl5 = ris._compute_defense_levels(
            cur=10.5, cost=10.0, ma10=10.2, ma20=9.8, prev=10.0,
            day_high=10.95, day_low=10.1, limit_down=9.0, limit_up=11.0,
            is_ex_div=False, ma_unadjusted=False,
        )
        self.assertEqual(dl5["rebound_trim_zone"], [10.95, 11.0])

        # With valid overhead anchor -> strictly cur < low_z < high_z
        self.assertIsNotNone(dl1["rebound_trim_zone"])
        self.assertGreater(dl1["rebound_trim_zone"][0], 10.2)
        self.assertGreater(dl1["rebound_trim_zone"][1], dl1["rebound_trim_zone"][0])

    def test_p0_3_claim_cli_attaches_rendered_card_and_omits_for_non_position_events(self) -> None:
        """P0-3 regression: claim CLI outputs rendered_card for position/portfolio events and keeps non-position events unchanged."""
        import io
        from contextlib import redirect_stdout

        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成渲染测试", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        quotes = {
            "000001.SZ": {"name": "合成渲染测试", "cur": 9.1, "prev": 10.0, "open": 9.8, "high": 9.8, "low": 9.0, "pct": -9.0, "turn": 2.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        now = dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 2)

        # -9% is already through the main-board -6% hard stop, so the position card is emergency and claims first.
        buf1 = io.StringIO()
        with redirect_stdout(buf1):
            rc1 = ris.main(["claim", "--now", now.isoformat(), "--state-dir", str(self.state_dir)])
        self.assertEqual(rc1, 0)
        ev1 = json.loads(buf1.getvalue())
        self.assertEqual(ev1["event_type"], "position_defense")
        self.assertIn("【持仓行动卡片】合成渲染测试 (000001.SZ)", ev1["rendered_card"])
        self.assertNotIn("持仓防守位 None", ev1["rendered_card"])
        self.assertIn("hard_stop_immediate", ev1["rendered_card"])

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = ris.main(["claim", "--now", now.isoformat(), "--state-dir", str(self.state_dir)])
        self.assertEqual(rc2, 0)
        ev2 = json.loads(buf2.getvalue())
        self.assertEqual(ev2["event_type"], "portfolio_negative_alpha")
        self.assertIn("组合负 Alpha 失血", ev2["rendered_card"])

        # Non-position event (market_light_shift) MUST NOT have rendered_card attached
        sdir_mkt = self.root / "sentinel_mkt_no_card"
        c_m, _ = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=sdir_mkt, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_positions=True,
            heatmap_fetcher=lambda u, t: {
                "stale": False,
                "market_breadth": {
                    "decliner_share_pct": 85.0,
                    "median_daily_return_pct": -2.4,
                    "coverage_pct": 99.5,
                    "sampled_at": (now - dt.timedelta(seconds=10)).isoformat(),
                },
            },
        )
        self.assertEqual(c_m, 0)
        _, ev_mkt = ris.claim_event(now=now, state_dir=sdir_mkt)
        assert ev_mkt is not None
        self.assertEqual(ev_mkt["event_type"], "market_light_shift")
        self.assertNotIn("rendered_card", ev_mkt)

    def test_p1_1_profit_protection_requires_prior_profit_recorded_counterexample(self) -> None:
        """P1-1 regression: newly opened or barely-green (+0.3%) pullback MUST NOT fire profit_protection; intraday cache peak >= 2.5% DOES fire."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 6.0, "track": "active", "prev_close_for_ex_div": 10.0},
        })
        # 1) Counterexample: newly opened at cost=10.0 (prev=10.0, no prior >=2.5% peak), cur=10.03 (+0.3%), high=10.35 (dd=3.09%), below MA10
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "刚建仓趋势", "quantity": 1000, "cost": 10.0, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "刚建仓活跃", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        quotes_new = {
            "000001.SZ": {"name": "刚建仓趋势", "cur": 10.03, "prev": 10.0, "open": 10.1, "high": 10.35, "low": 10.0, "pct": 0.3, "turn": 2.0},
            "000002.SZ": {"name": "刚建仓活跃", "cur": 10.03, "prev": 10.0, "open": 10.1, "high": 10.35, "low": 10.0, "pct": 0.3, "turn": 6.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        code0, res0 = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes_new,
        )
        self.assertEqual(code0, 0)
        for _ in range(res0["enqueued_count"]):
            _, ev = ris.claim_event(now=t0, state_dir=self.state_dir)
            assert ev is not None
            cond_types = {c["type"] for c in ev["payload"]["conditions"]}
            self.assertNotIn("profit_protection", cond_types)
            ris.ack_event(event_id=ev["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # 2) Positive path via intraday cache peak: first observe +3.5% (writes intraday peak), then pull back to +0.8% -> fires profit_protection!
        sdir2 = self.root / "sentinel_pp_pos"
        _write_ma_cache(sdir2, self.trade_date, {
            "000001.SZ": {"ma10": 10.2, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held_one = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "日内峰值回落", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        # Step A: +3.5% (no alert fired, only caches intraday peak = 3.5%)
        rc_a, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir2, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_one,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "日内峰值回落", "cur": 10.35, "prev": 10.0, "open": 10.1, "high": 10.35, "low": 10.05, "pct": 3.5, "turn": 2.0},
                "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
            },
        )
        self.assertEqual(rc_a, 1)
        # Step B: pulls back to +0.8% (below MA10=10.2 & dd=2.61%) -> cached peak 3.5 >= 2.5 satisfies prior_profit_recorded!
        t1 = t0 + dt.timedelta(minutes=10)
        rc_b, _ = ris.run_precheck(
            now=t1, trade_date=self.trade_date, state_dir=sdir2, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_one,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "日内峰值回落", "cur": 10.08, "prev": 10.0, "open": 10.1, "high": 10.35, "low": 10.05, "pct": 0.8, "turn": 2.0},
                "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
            },
        )
        self.assertEqual(rc_b, 0)
        _, ev_pp = ris.claim_event(now=t1, state_dir=sdir2)
        assert ev_pp is not None
        pp_conds = [c for c in ev_pp["payload"]["conditions"] if c["type"] == "profit_protection"]
        self.assertEqual(len(pp_conds), 1)
        self.assertTrue(pp_conds[0]["prior_profit_recorded"])
        self.assertEqual(pp_conds[0]["peak_pnl_scope"], "intraday_cache_only")
        self.assertAlmostEqual(pp_conds[0]["intraday_cache_peak_pnl_pct"], 3.5)

    def test_p1_2_portfolio_negative_alpha_upgrade_and_position_defense_coexist_without_swallowing(self) -> None:
        """P1-2 regression: portfolio_negative_alpha severe upgrade & position_defense (emergency + regular) coexist in priority order."""
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成暴跌", "quantity": 2000, "cost": 10.0, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成小跌", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        # Round 1: portfolio alpha = -2.33pp (warning), 000001=-3% (below MA10), 000002=-1% (below MA10)
        q_r1 = {
            "000001.SZ": {"name": "合成暴跌", "cur": 9.7, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.65, "pct": -3.0, "turn": 2.0},
            "000002.SZ": {"name": "合成小跌", "cur": 9.9, "prev": 10.0, "open": 10.0, "high": 10.0, "low": 9.88, "pct": -1.0, "turn": 1.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        rc1, res1 = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: q_r1,
        )
        self.assertEqual(rc1, 0)
        self.assertEqual(res1["enqueued_count"], 3)
        for _ in range(3):
            _, ev = ris.claim_event(now=t0, state_dir=self.state_dir)
            assert ev is not None
            ris.ack_event(event_id=ev["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # Round 2 (within 120m/180m cooldown): 000001 plunges to -10.5% (emergency deep_loss_10) AND portfolio alpha hits -7.33pp (severe upgrade)
        t1 = t0 + dt.timedelta(minutes=20)
        q_r2 = {
            "000001.SZ": {"name": "合成暴跌", "cur": 8.95, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 8.95, "pct": -10.5, "turn": 3.0},
            "000002.SZ": {"name": "合成小跌", "cur": 9.9, "prev": 10.0, "open": 10.0, "high": 10.0, "low": 9.88, "pct": -1.0, "turn": 1.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        rc2, res2 = ris.run_precheck(
            now=t1, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: q_r2,
        )
        self.assertEqual(rc2, 0)
        # Neither swallows the other: emergency position_defense (000001) + severe portfolio_negative_alpha BOTH enqueue!
        self.assertEqual(res2["enqueued_count"], 2)
        _, ev_first = ris.claim_event(now=t1, state_dir=self.state_dir)
        _, ev_second = ris.claim_event(now=t1, state_dir=self.state_dir)
        assert ev_first is not None and ev_second is not None
        self.assertEqual(ev_first["event_type"], "position_defense")
        self.assertTrue(ev_first["is_emergency"])
        self.assertEqual(ev_second["event_type"], "portfolio_negative_alpha")
        self.assertEqual(ev_second["payload"]["severity"], "severe")

    def test_p1_5_cleared_position_purges_cooldown_upgrade_cooldown_peak_and_pending_events(self) -> None:
        """P1-5 regression: clearing a position purges pos:<code> cooldowns, intraday peak PnL, and pending alerts so same-day re-entry is never swallowed."""
        ov_path = self.runtime_dir / "intraday_position_overrides.json"
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 6.0, "track": "active", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 10.0, "ma20": 9.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成清仓再买", "quantity": 1000, "cost": 10.0, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成留守", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        # Trigger & ack 000001.SZ -> writes cooldowns["pos:000001.SZ"] and position_peak_pnl_pct
        q_hit = {
            "000001.SZ": {"name": "合成清仓再买", "cur": 10.05, "prev": 10.0, "open": 10.2, "high": 10.4, "low": 10.0, "pct": 0.5, "turn": 2.0},
            "000002.SZ": {"name": "合成留守", "cur": 10.2, "prev": 10.0, "open": 10.0, "high": 10.2, "low": 10.0, "pct": 2.0, "turn": 1.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        rc0, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            overrides_path=ov_path, finagent_db=None, skip_market_light=True,
            holdings_loader=lambda: held, quote_fetcher=lambda syms: q_hit,
        )
        self.assertEqual(rc0, 0)
        _, ev0 = ris.claim_event(now=t0, state_dir=self.state_dir)
        assert ev0 is not None
        ris.ack_event(event_id=ev0["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        st_before = json.loads((self.state_dir / f"sentinel_state_{self.trade_date}.json").read_text(encoding="utf-8"))
        self.assertIn("pos:000001.SZ", st_before["cooldowns"])
        self.assertIn("000001.SZ", st_before["position_peak_pnl_pct"])

        # Clear 000001.SZ via override CLI -> immediately purges sentinel cooldown & peak for 000001.SZ!
        t_clr = t0 + dt.timedelta(minutes=10)
        clr_res = rph.manage_position_override(
            action="clear",
            code="000001.SZ",
            trade_date=self.trade_date,
            overrides_path=ov_path,
            runtime_dir=self.runtime_dir,
            state_dir=self.state_dir,
            now=t_clr,
        )
        self.assertEqual(clr_res["sentinel_state_clear"]["cooldowns_removed"], 1)
        self.assertEqual(clr_res["sentinel_state_clear"]["peaks_removed"], 1)

        st_after_clr = json.loads((self.state_dir / f"sentinel_state_{self.trade_date}.json").read_text(encoding="utf-8"))
        self.assertNotIn("pos:000001.SZ", st_after_clr["cooldowns"])
        self.assertNotIn("000001.SZ", st_after_clr["position_peak_pnl_pct"])

        # Re-enter 000001.SZ same day via override add -> new defense alert MUST fire (not swallowed by old 120m cooldown)!
        t_re = t0 + dt.timedelta(minutes=20)
        rph.manage_position_override(
            action="add",
            code="000001.SZ",
            qty=500,
            cost=10.5,
            trade_date=self.trade_date,
            overrides_path=ov_path,
            runtime_dir=self.runtime_dir,
            state_dir=self.state_dir,
            now=t_re,
            ma_refresher=lambda c, d: {"status": "ok", "gaps": []},
        )
        rc_re, res_re = ris.run_precheck(
            now=t_re, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            overrides_path=ov_path, finagent_db=None, skip_market_light=True,
            holdings_loader=lambda: held, quote_fetcher=lambda syms: q_hit,
        )
        self.assertEqual(rc_re, 0)
        self.assertEqual(res_re["enqueued_count"], 1)
        _, ev_re = ris.claim_event(now=t_re, state_dir=self.state_dir)
        assert ev_re is not None
        self.assertEqual(ev_re["payload"]["thscode"], "000001.SZ")
        self.assertTrue(ev_re["payload"]["override_applied"])

    def test_egm_r2_fixes_ex_div_override_ma_guard_dual_lock_rebound_and_orphan_purge(self) -> None:
        """EGM R2 blind-review regressions: ex-div cost override MA guard, limit_down+deep_loss dual lock, severe rebound silence, no-mkdir clear & orphan pending purge."""
        # 1) Ex-div day with manual override --cost 48.0 MUST still detect unadjusted ma_cache (ma10=98.0 vs prev=50.0)
        sdir_ex = self.root / "sentinel_ex_ov"
        ov_ex = self.runtime_dir / "ov_ex.json"
        _write_ma_cache(sdir_ex, self.trade_date, {
            "000001.SZ": {"ma10": 98.0, "ma20": 95.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 100.0},
        })
        held_ex = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成除权复权成本", "quantity": 1000, "cost": 96.0, "price": 100.0},
        ])
        t0 = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        rph.manage_position_override(
            action="update", code="000001.SZ", cost=48.0,
            trade_date=self.trade_date, overrides_path=ov_ex, runtime_dir=self.runtime_dir, state_dir=sdir_ex, now=t0,
        )
        rc_ex, res_ex = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir_ex, runtime_dir=self.runtime_dir,
            overrides_path=ov_ex, finagent_db=None, skip_market_light=True,
            holdings_loader=lambda: held_ex,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "XR合成除权复权成本", "cur": 51.0, "prev": 50.0, "open": 50.2, "high": 51.2, "low": 50.0, "pct": 2.0, "turn": 1.5},
                "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
            },
        )
        # No false trend_below_ma10 despite cost_overridden=True!
        self.assertEqual(rc_ex, 1)
        self.assertEqual(res_ex["enqueued_count"], 0)

        # 2) limit_down + deep_loss_10 fired together -> ack locks BOTH upgrade keys so 1-cent bounce does NOT re-fire deep_loss_10!
        sdir_dl = self.root / "sentinel_dual_lock"
        _write_ma_cache(sdir_dl, self.trade_date, {
            "300001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 9.5},
        })
        held_dl = _make_holdings([
            {"code": "300001", "thscode": "300001.SZ", "exchange": "SZ", "name": "合成跌停深亏", "quantity": 1000, "cost": 10.0, "price": 9.5},
        ])
        rc_ld, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir_dl, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_dl,
            quote_fetcher=lambda syms: {
                "300001.SZ": {"name": "合成跌停深亏", "cur": 7.60, "prev": 9.50, "open": 8.0, "high": 8.0, "low": 7.60, "pct": -20.0, "turn": 3.0, "limit_down_price": 7.60, "limit_up_price": 11.40},
                "000300.SH": {"name": "沪深300", "cur": 3200.0, "prev": 4000.0, "pct": -20.0},
            },
        )
        self.assertEqual(rc_ld, 0)
        _, ev_ld = ris.claim_event(now=t0, state_dir=sdir_dl)
        assert ev_ld is not None
        self.assertEqual(ev_ld["upgrade_cooldown_key"], "pos:300001.SZ:limit_down")
        self.assertIn("pos:300001.SZ:deep_loss_10", ev_ld.get("extra_upgrade_cooldown_keys") or [])
        ris.ack_event(event_id=ev_ld["event_id"], status="delivered", now=t0, state_dir=sdir_dl)
        # 5m later: 1-cent bounce off limit-down (7.61, still -23.9% deep loss) -> MUST NOT spam another emergency alert!
        rc_bounce, res_bounce = ris.run_precheck(
            now=t0 + dt.timedelta(minutes=5), trade_date=self.trade_date, state_dir=sdir_dl, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_dl,
            quote_fetcher=lambda syms: {
                "300001.SZ": {"name": "合成跌停深亏", "cur": 7.61, "prev": 9.50, "open": 8.0, "high": 8.0, "low": 7.60, "pct": -19.89, "turn": 3.1, "limit_down_price": 7.60, "limit_up_price": 11.40},
                "000300.SH": {"name": "沪深300", "cur": 3200.0, "prev": 4000.0, "pct": -20.0},
            },
        )
        self.assertEqual(rc_bounce, 1)
        self.assertEqual(res_bounce["enqueued_count"], 0)

        # 3) portfolio_negative_alpha severe (-3.5pp) delivered -> renders top_draggers AND does NOT re-fire warning on bounce to -2.2pp after 180m!
        sdir_pa = self.root / "sentinel_pa_rebound"
        _write_ma_cache(sdir_pa, self.trade_date, {
            "000001.SZ": {"ma10": 9.0, "ma20": 8.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held_pa = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成拖累股", "quantity": 1000, "cost": 9.5, "price": 10.0},
        ])
        rc_pa1, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir_pa, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_pa,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "合成拖累股", "cur": 9.65, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.6, "pct": -3.5, "turn": 1.5},
                "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
            },
        )
        self.assertEqual(rc_pa1, 0)
        _, ev_pa = ris.claim_event(now=t0, state_dir=sdir_pa)
        assert ev_pa is not None
        self.assertEqual(ev_pa["event_type"], "portfolio_negative_alpha")
        self.assertIn("主要拖累：合成拖累股", ev_pa["rendered_card"])
        ris.ack_event(event_id=ev_pa["event_id"], status="delivered", now=t0, state_dir=sdir_pa)
        # 200m later (13:10): rebounds to -2.2pp -> MUST stay silent (base cooldown aligned to 24h on severe)!
        t_reb = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        rc_pa2, _ = ris.run_precheck(
            now=t_reb, trade_date=self.trade_date, state_dir=sdir_pa, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_pa,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "合成拖累股", "cur": 9.78, "prev": 10.0, "open": 9.9, "high": 9.9, "low": 9.6, "pct": -2.2, "turn": 1.5},
                "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
            },
        )
        self.assertEqual(rc_pa2, 1)

        # 4) clear_position_state on non-existent state_dir MUST NOT create directories, and run_precheck purges orphan pending events!
        nonexistent_sdir = self.root / "never_created_sentinel"
        noop_res = ris.clear_position_state("000001.SZ", trade_date=self.trade_date, state_dir=nonexistent_sdir, now=t0)
        self.assertEqual(noop_res["status"], "noop")
        self.assertFalse(nonexistent_sdir.exists())

        sdir_orp = self.root / "sentinel_orphan"
        _write_ma_cache(sdir_orp, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 9.0, "ma20": 8.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held_both = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "亏损孤儿", "quantity": 1000, "cost": 10.5, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "留守股", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        # Enqueue pending event for losing stock 000001.SZ (no peak, not acked -> no cooldowns!)
        rc_o1, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir_orp, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_both,
            quote_fetcher=lambda syms: {
                "000001.SZ": {"name": "亏损孤儿", "cur": 9.8, "prev": 10.0, "open": 9.9, "high": 9.95, "low": 9.75, "pct": -2.0, "turn": 1.5},
                "000002.SZ": {"name": "留守股", "cur": 10.1, "prev": 10.0, "open": 10.0, "high": 10.1, "low": 10.0, "pct": 1.0, "turn": 1.0},
                "000300.SH": {"name": "沪深300", "cur": 3950.0, "prev": 4000.0, "pct": -1.25},
            },
        )
        self.assertEqual(rc_o1, 0)
        # Next round: 000001.SZ disappeared from holdings -> run_precheck MUST purge its orphan pending event!
        held_only_2 = _make_holdings([
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "留守股", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        rc_o2, _ = ris.run_precheck(
            now=t0 + dt.timedelta(minutes=5), trade_date=self.trade_date, state_dir=sdir_orp, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_only_2,
            quote_fetcher=lambda syms: {
                "000002.SZ": {"name": "留守股", "cur": 10.1, "prev": 10.0, "open": 10.0, "high": 10.1, "low": 10.0, "pct": 1.0, "turn": 1.0},
                "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
            },
        )
        self.assertEqual(rc_o2, 1)
        rc_cl, ev_cl = ris.claim_event(now=t0 + dt.timedelta(minutes=5), state_dir=sdir_orp)
        self.assertEqual(rc_cl, 1)
        self.assertIsNone(ev_cl)

        # 5) Same-day clear -> add on T-1 stock OR update --cost MUST NOT false-trigger profit_protection!
        sdir_re = self.root / "sentinel_re_add_pp"
        ov_re = self.runtime_dir / "ov_re_pp.json"
        _write_ma_cache(sdir_re, self.trade_date, {
            "000001.SZ": {"ma10": 10.5, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.5},
        })
        held_t1 = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成再买", "quantity": 1000, "cost": 9.5, "price": 10.5},
        ])
        rph.manage_position_override(
            action="clear", code="000001.SZ", trade_date=self.trade_date,
            overrides_path=ov_re, runtime_dir=self.runtime_dir, state_dir=sdir_re, now=t0,
        )
        rph.manage_position_override(
            action="add", code="000001.SZ", qty=500, cost=10.0, trade_date=self.trade_date,
            overrides_path=ov_re, runtime_dir=self.runtime_dir, state_dir=sdir_re, now=t0,
            ma_refresher=lambda c, d: {"status": "ok", "gaps": []},
        )
        rc_pp_re, _ = ris.run_precheck(
            now=t0, trade_date=self.trade_date, state_dir=sdir_re, runtime_dir=self.runtime_dir,
            overrides_path=ov_re, finagent_db=None, skip_market_light=True, holdings_loader=lambda: held_t1,
            quote_fetcher=lambda syms: {
                # cur=10.05 (+0.5% vs new cost 10.0, below MA10=10.5); prev=10.5 MUST NOT trigger profit_protection!
                "000001.SZ": {"name": "合成再买", "cur": 10.05, "prev": 10.5, "open": 10.2, "high": 10.4, "low": 10.0, "pct": -4.29, "turn": 2.0},
                "000300.SH": {"name": "沪深300", "cur": 3840.0, "prev": 4000.0, "pct": -4.0},
            },
        )
        self.assertEqual(rc_pp_re, 0)
        _, ev_pp_re = ris.claim_event(now=t0, state_dir=sdir_re)
        assert ev_pp_re is not None
        self.assertNotIn("profit_protection", {c["type"] for c in ev_pp_re["payload"]["conditions"]})

    def test_pr2_claim_attaches_readonly_lifecycle_overlay_and_degrades_gracefully(self) -> None:
        """PR-2: claim attaches read-only contract/t-ban/cooldown overlay without adding quota-consuming events."""
        import runtime_trade_lifecycle as rtl

        _seed_calendar(self.runtime_dir, [
            "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-28", "2026-12-29", "2026-12-30",
        ])
        lc_path = self.runtime_dir / "trade_lifecycle.jsonl"
        rtl.plan_add(
            code="000001.SZ",
            track="trend",
            entry_zone="9.5,10.0",
            invalidation_price=9.5,
            max_weight_pct=20.0,
            target_hold_days=10,
            effective_date="2026-12-24",
            lifecycle_path=lc_path,
            runtime_dir=self.runtime_dir,
        )
        rtl.cooldown_add(
            code="000001.SZ",
            exit_date="2026-12-24",
            exit_price=8.8,
            reason="loss_sell",
            lifecycle_path=lc_path,
            runtime_dir=self.runtime_dir,
        )
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "生命期合成", "quantity": 1000, "cost": 10.0, "price": 10.0},
        ])
        quotes = {
            "000001.SZ": {"name": "生命期合成", "cur": 9.1, "prev": 10.0, "open": 9.8, "high": 9.8, "low": 9.0, "pct": -9.0, "turn": 2.0},
            "000300.SH": {"name": "沪深300", "cur": 4000.0, "prev": 4000.0, "pct": 0.0},
        }
        now = dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH)
        code, res = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, holdings_loader=lambda: held, quote_fetcher=lambda syms: quotes,
        )
        self.assertEqual(code, 0)
        # Same event count as before: no new quota-consuming event types introduced.
        # Hard stop makes the position card emergency, so it claims ahead of portfolio alpha.
        self.assertEqual(res["enqueued_count"], 2)

        rc1, ev1 = ris.claim_event(now=now, state_dir=self.state_dir, runtime_dir=self.runtime_dir, lifecycle_path=lc_path)
        self.assertEqual(rc1, 0)
        self.assertEqual(ev1["event_type"], "position_defense")
        ov = ev1["lifecycle_overlay"]
        self.assertEqual(ov["contract_status"], "open_below_invalidation")
        self.assertTrue(ov["cooldown_hit"])
        self.assertIn("已破契约失效位", ev1["rendered_card"])
        self.assertIn("全轨道默认禁做日内倒 T", ev1["rendered_card"])
        self.assertIn("冷静期提示：现价高于上次退出价 8.8", ev1["rendered_card"])

        rc2, ev2 = ris.claim_event(now=now, state_dir=self.state_dir, runtime_dir=self.runtime_dir, lifecycle_path=lc_path)
        self.assertEqual(rc2, 0)
        self.assertEqual(ev2["event_type"], "portfolio_negative_alpha")
        self.assertNotIn("lifecycle_overlay", ev2)

        # cur <= exit_price MUST NOT emit cooldown_hit hint
        below_ov = rtl.load_lifecycle_overlay(
            code="000001.SZ", cur_price=8.5, as_of="2026-12-25", lifecycle_path=lc_path, runtime_dir=self.runtime_dir,
        )
        self.assertFalse(below_ov["cooldown_hit"])

        # Missing or corrupt lifecycle file degrades gracefully without failing claim
        corrupt_lc = self.root / "corrupt_lifecycle.jsonl"
        corrupt_lc.write_text("{not valid json\n", encoding="utf-8")
        card_corrupt = ris.render_position_action_card(
            ev1,
            lifecycle_overlay=ris._load_position_lifecycle_overlay(
                ev1, state_dir=self.state_dir, runtime_dir=self.runtime_dir, lifecycle_path=corrupt_lc,
            ),
        )
        self.assertIn("全轨道默认禁做日内倒 T", card_corrupt)
        self.assertIn("账本部分损坏", card_corrupt)
        self.assertNotIn("冷静期提示：", card_corrupt)

    def _surge_row(
        self,
        code: str = "885343.TI",
        name: str = "稀土永磁",
        *,
        amount: float = 27_023_885_000.0,
        abs_ret: float = 1.8,
        rel: float = 1.2,
        daily: float = 2.4,
        status: str = "strengthening",
    ) -> dict[str, Any]:
        return {
            "code": code,
            "name": name,
            "status": status,
            "amount": amount,
            "absolute_return_pct": abs_ret,
            "relative_strength_pct": rel,
            "daily_change_pct": daily,
            "elapsed_minutes": 15.0,
            "missing_reason": None,
            "relative_strength_missing_reason": None,
            "breadth": None,
        }

    def _surge_payload(self, now: dt.datetime, rows: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "snapshot_id": "snap-15m",
            "snapshot_time": (now - dt.timedelta(seconds=30)).isoformat(),
            "stale": False,
            "collection_error": None,
            "collection_state": "ready",
            "universe": "ths_concept",
            "window": {"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"},
            "summary": {"strengthening": rows},
        }
        payload.update(overrides)
        return payload

    def _industry_payload(
        self,
        now: dt.datetime,
        rows: list[dict[str, Any]],
        *,
        benchmark_change_pct: float = -2.44,
        market_decliner_pct: float = 83.88,
        **overrides: Any,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "snapshot_id": "snap-ind-15m",
            "snapshot_time": (now - dt.timedelta(seconds=30)).isoformat(),
            "stale": False,
            "collection_error": None,
            "collection_state": "ready",
            "universe": "ths_industry",
            "window": {"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"},
            "benchmark": {
                "code": "883957.TI",
                "name": "同花顺全A(沪深京)",
                "change_pct": benchmark_change_pct,
                "status": "available",
                "missing_reason": None,
            },
            "market_breadth": {
                "decliner_share_pct": market_decliner_pct,
                "coverage_pct": 99.9,
                "status": "supported",
                "missing_reason": None,
            },
            "rows": rows,
        }
        payload.update(overrides)
        return payload

    def _industry_row(
        self,
        code: str = "884310.TI",
        name: str = "电池化学品",
        *,
        daily: float = 3.20,
        amount: float = 15_630_000_000.0,
        decliner: float = 20.93,
        valid_quote_count: int = 43,
        status: str = "strengthening",
        abs_ret: float = 0.13,
        rel: float = 0.72,
        breadth: Any = "__default__",
    ) -> dict[str, Any]:
        br = (
            {
                "decliner_share_pct": decliner,
                "valid_quote_count": valid_quote_count,
                "status": "supported",
                "missing_reason": None,
            }
            if breadth == "__default__"
            else breadth
        )
        return {
            "code": code,
            "name": name,
            "status": status,
            "daily_change_pct": daily,
            "absolute_return_pct": abs_ret,
            "relative_strength_pct": rel,
            "amount": amount,
            "elapsed_minutes": 15.0,
            "missing_reason": None,
            "relative_strength_missing_reason": None,
            "breadth": br,
        }

    def _run_surge(
        self,
        now: dt.datetime,
        payload: dict[str, Any],
        *,
        state_dir: Path | None = None,
        finagent_db: Path | None = None,
        skip_finagent: bool = True,
        skip_sector_surge: bool = False,
        industry_payload: dict[str, Any] | None = None,
        **extra: Any,
    ) -> tuple[int, dict[str, Any], list[tuple[str, float]]]:
        calls: list[tuple[str, float]] = []

        def _fetch(base_url: str, timeout: float) -> dict[str, Any]:
            calls.append((base_url, timeout))
            return payload

        def _fetch_ind(base_url: str, timeout: float) -> dict[str, Any]:
            if industry_payload is not None:
                return industry_payload
            return self._industry_payload(
                now,
                [],
                benchmark_change_pct=0.5,
                market_decliner_pct=40.0,
                snapshot_id="snap-ind-healthy-nonweak",
            )

        code, res = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=state_dir or self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=finagent_db,
            skip_positions=True,
            skip_market_light=True,
            skip_finagent=skip_finagent,
            skip_sector_surge=skip_sector_surge,
            concept_rotation_fetcher=None if skip_sector_surge else _fetch,
            industry_rotation_fetcher=None if skip_sector_surge else _fetch_ind,
            **extra,
        )
        return code, res, calls

    def test_sector_mainline_surge_gates_quota_cooldown_and_finagent_count(self) -> None:
        self.assertEqual(ris.EVENT_TYPE_PRIORITY["catalyst_alert"], 4)
        self.assertEqual(ris.EVENT_TYPE_PRIORITY["sector_mainline_surge"], 5)
        self.assertEqual(ris.SECTOR_SURGE_DAILY_CAP, 2)
        self.assertEqual(ris.SECTOR_SURGE_TOP_N, 1)
        self.assertEqual(ris.SECTOR_SURGE_GLOBAL_COOLDOWN_SEC, 45 * 60)
        self.assertEqual(len(ris.SECTOR_SURGE_NOISE_SUBSTRINGS), 71)
        # Cross-skill parity check against quant-stock-selection/scripts/sync_concept_constituents.py.
        import importlib.util
        sync_path = SKILL_DIR.parent / "quant-stock-selection" / "scripts" / "sync_concept_constituents.py"
        spec = importlib.util.spec_from_file_location("sync_concept_constituents_check", sync_path)
        assert spec and spec.loader
        sync_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sync_mod)
        self.assertEqual(sync_mod.NOISE_NAME_SUBSTRINGS, ris.SECTOR_SURGE_NOISE_SUBSTRINGS)
        self.assertFalse(hasattr(ris, "_catalyst_sample_note"))
        self.assertNotIn("sector_mainline_surge", ris.POSITION_QUOTA_EVENT_TYPES)
        for allowed in ("网络安全", "数据安全", "稀土永磁", "后量子密码", "Starlink", "EAST", "商业航天", "固态电池", "人形机器人", "人工智能", "军工", "芯片概念", "共封装光学(CPO)", "DeepSeek概念"):
            self.assertFalse(ris._is_sector_surge_noise(allowed), allowed)
        for blocked in (
            "ST板块", "*ST概念", "融资融券", "国企改革", "QFII重仓", "概念",
            "中国AI50", "海峡两岸", "横琴新区", "新疆振兴", "共同富裕", "自由贸易港",
        ):
            self.assertTrue(ris._is_sector_surge_noise(blocked), blocked)
        source = inspect.getsource(ris._open_readonly_sqlite)
        self.assertIn('uri = f"file:{encoded}?mode=ro"', source)
        self.assertNotIn("immutable=", source.split("uri =", 1)[1])

        # Default now=10:00 (30e8 threshold); verify afternoon 13:15 uses 100e8.
        now = dt.datetime(2026, 12, 25, 10, 0, tzinfo=SH)
        positive_dir = self.root / "surge_positive"
        code, res, calls = self._run_surge(now, self._surge_payload(now, [self._surge_row()]), state_dir=positive_dir)
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertLess(calls[0][1], ris.SECTOR_SURGE_TIMEOUT_SEC + 0.01)
        self.assertLess(res["elapsed_ms"], 10_000)
        state = ris._load_state_unlocked(positive_dir, self.trade_date)
        self.assertEqual(state["cooldowns"], {})
        self.assertEqual(state["daily_quota_used"], 0)
        self.assertEqual(state["sector_surge_quota_used"], 0)
        _, ev = ris.claim_event(now=now, state_dir=positive_dir)
        assert ev is not None
        self.assertEqual(ev["event_type"], "sector_mainline_surge")
        self.assertFalse(ev["is_emergency"])
        self.assertTrue(ev["consumes_quota"])
        self.assertEqual(ev["delivery_channel"], "local_chat_only")
        self.assertFalse(ev["allow_feishu"])
        self.assertEqual(ev["cooldown_sec"], 10800)
        self.assertEqual(ev["cooldown_key"], "sector_surge:885343.TI")
        self.assertEqual(ev["payload"]["amount_yi"], 270.24)
        self.assertEqual(ev["payload"]["min_amount_threshold_yi"], 30.0)
        self.assertIsNone(ev["payload"]["finagent_catalyst_count"])
        self.assertNotIn("catalyst_sample_note", ev["payload"])
        self.assertEqual(ev["payload"]["window_minutes"], 15)
        ack1 = ris.ack_event(event_id=ev["event_id"], status="delivered", now=now, state_dir=positive_dir)
        self.assertEqual(ack1[1]["sector_surge_quota_used"], 1)
        cooled = ris._load_state_unlocked(positive_dir, self.trade_date)
        self.assertIn("sector_surge:885343.TI", cooled["cooldowns"])
        self.assertIn(ris.SECTOR_SURGE_GLOBAL_COOLDOWN_KEY, cooled["cooldowns"])
        self.assertEqual(cooled["daily_quota_used"], 1)
        self.assertEqual(cooled["position_quota_used"], 0)
        self.assertEqual(cooled["sector_surge_quota_used"], 1)
        self.assertEqual(
            ris.get_heartbeat(trade_date=self.trade_date, state_dir=positive_dir)["stats"]["sector_surge_quota_used"],
            1,
        )

        # Global 45m cooldown blocks a different concept at +30m (even zero network fetch).
        g30 = now + dt.timedelta(minutes=30)
        g30_code, g30_res, g30_calls = self._run_surge(
            g30,
            self._surge_payload(g30, [self._surge_row("885975.TI", "商业航天", amount=12_000_000_000.0, rel=1.8)]),
            state_dir=positive_dir,
        )
        self.assertEqual(g30_code, 1)
        self.assertEqual(g30_res["enqueued_count"], 0)
        self.assertEqual(g30_calls, [])

        # At +46m with 4A hard cap=1 already used, a 2nd 4A is blocked while 4B still gets its reserved slot.
        dup_now = now + dt.timedelta(minutes=46)
        both = self._surge_payload(dup_now, [
            self._surge_row("885343.TI", "稀土永磁", rel=2.0),
            self._surge_row("885975.TI", "商业航天", amount=12_000_000_000.0, rel=1.3),
        ], snapshot_id="snap-later")
        code_4a_cap, res_4a_cap, _ = self._run_surge(dup_now, both, state_dir=positive_dir)
        self.assertEqual(code_4a_cap, 1)
        self.assertEqual(res_4a_cap["enqueued_count"], 0)
        # Separate state where 885343.TI is cooled but 4A cap is unused: skips rank #1 and picks rank #2!
        skip_cd_dir = self.root / "surge_skip_cooled_rank1"
        ris._save_state_unlocked(skip_cd_dir, self.trade_date, {
            **ris._default_sentinel_state(self.trade_date),
            "cooldowns": {"sector_surge:885343.TI": (dup_now + dt.timedelta(hours=2)).isoformat()},
        })
        code_cd, res_cd, _ = self._run_surge(dup_now, both, state_dir=skip_cd_dir)
        self.assertEqual(code_cd, 0)
        self.assertEqual(res_cd["enqueued_count"], 1)
        # Re-running while pending deduplicates AND in-flight surge blocks another surge.
        _, res_pending, pending_calls = self._run_surge(
            dup_now + dt.timedelta(minutes=1),
            self._surge_payload(dup_now + dt.timedelta(minutes=1), [
                self._surge_row("885728.TI", "人工智能", amount=15_000_000_000.0, rel=2.5),
            ], snapshot_id="snap-inflight-3"),
            state_dir=skip_cd_dir,
        )
        self.assertEqual(res_pending["enqueued_count"], 0)
        self.assertEqual(pending_calls, [])
        self.assertTrue(ris._regular_quota_blocked(
            {"event_type": "sector_mainline_surge", "consumes_quota": True, "is_emergency": False},
            quota_used=1, position_used=0, in_flight_total=1, in_flight_position=0,
            sector_surge_used=1, in_flight_sector_surge=1,
        ))
        _, ev_other = ris.claim_event(now=dup_now, state_dir=skip_cd_dir)
        assert ev_other is not None
        self.assertEqual(ev_other["payload"]["code"], "885975.TI")
        self.assertIn("4A 15m概念加速", ev_other["rendered_card"])
        # Now let 4B take slot 2 in positive_dir (extreme fallback since finagent skipped).
        code_4b_slot2, res_4b_slot2, _ = self._run_surge(
            dup_now,
            self._surge_payload(dup_now, []),
            state_dir=positive_dir,
            industry_payload=self._industry_payload(
                dup_now,
                [self._industry_row("884218.TI", "机器人", daily=2.5, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=20)],
                benchmark_change_pct=-2.2,
                market_decliner_pct=75.0,
            ),
        )
        self.assertEqual(code_4b_slot2, 0)
        self.assertEqual(res_4b_slot2["enqueued_count"], 1)
        _, ev_4b_slot2 = ris.claim_event(now=dup_now, state_dir=positive_dir)
        assert ev_4b_slot2 is not None
        self.assertEqual(ev_4b_slot2["payload"]["trigger_channel"], "counter_trend_alpha")
        self.assertIn("4B 弱势抗压穿越", ev_4b_slot2["rendered_card"])
        ack2 = ris.ack_event(event_id=ev_4b_slot2["event_id"], status="delivered", now=dup_now, state_dir=positive_dir)
        self.assertEqual(ack2[1]["sector_surge_quota_used"], 2)
        self.assertEqual(ack2[1]["sector_surge_4a_quota_used"], 1)
        self.assertEqual(ack2[1]["sector_surge_4b_quota_used"], 1)

        # Independent daily cap SECTOR_SURGE_DAILY_CAP = 2 short-circuits with 0 HTTP calls.
        cap_now = dt.datetime(2026, 12, 25, 13, 20, tzinfo=SH)
        code_cap, res_cap, cap_calls = self._run_surge(
            cap_now,
            self._surge_payload(cap_now, [self._surge_row("885728.TI", "人工智能", amount=15_000_000_000.0)], snapshot_id="snap-cap3"),
            state_dir=positive_dir,
        )
        self.assertEqual(code_cap, 1)
        self.assertEqual(res_cap["enqueued_count"], 0)
        self.assertEqual(cap_calls, [])

        # Cooldown expiry recovery (>180m later, isolating cooldown from the 4A daily hard cap of 1).
        exp_dir = self.root / "surge_cd_expire"
        self._run_surge(now, self._surge_payload(now, [self._surge_row()]), state_dir=exp_dir)
        _, ev_e1 = ris.claim_event(now=now, state_dir=exp_dir)
        assert ev_e1 is not None
        ris.ack_event(event_id=ev_e1["event_id"], status="delivered", now=now, state_dir=exp_dir)
        exp_state = ris._load_state_unlocked(exp_dir, self.trade_date)
        exp_state["sector_surge_quota_used"] = 0
        exp_state["sector_surge_4a_quota_used"] = 0
        ris._save_state_unlocked(exp_dir, self.trade_date, exp_state)
        after_cd = now + dt.timedelta(minutes=195)
        rc_exp, res_exp, _ = self._run_surge(
            after_cd,
            self._surge_payload(after_cd, [self._surge_row()], snapshot_id="snap-after-cd"),
            state_dir=exp_dir,
        )
        self.assertEqual(rc_exp, 0)
        self.assertEqual(res_exp["enqueued_count"], 1)

        failed_dir = self.root / "surge_failed_ack"
        fail_now = dt.datetime(2026, 12, 25, 10, 5, tzinfo=SH)
        self._run_surge(fail_now, self._surge_payload(fail_now, [self._surge_row()]), state_dir=failed_dir)
        _, ev_fail = ris.claim_event(now=fail_now, state_dir=failed_dir)
        assert ev_fail is not None
        ris.ack_event(event_id=ev_fail["event_id"], status="failed", now=fail_now, state_dir=failed_dir)
        self.assertEqual(ris._load_state_unlocked(failed_dir, self.trade_date)["cooldowns"], {})
        _, ev_retry = ris.claim_event(now=fail_now + dt.timedelta(minutes=1), state_dir=failed_dir)
        assert ev_retry is not None
        ris.ack_event(
            event_id=ev_retry["event_id"],
            status="failed",
            now=fail_now + dt.timedelta(minutes=2),
            state_dir=failed_dir,
        )
        self.assertEqual(ris._load_state_unlocked(failed_dir, self.trade_date)["daily_quota_used"], 0)
        self.assertEqual(ris._load_state_unlocked(failed_dir, self.trade_date)["sector_surge_quota_used"], 0)
        self.assertEqual(ris._load_state_unlocked(failed_dir, self.trade_date)["cooldowns"], {})
        again, again_res, _ = self._run_surge(
            fail_now + dt.timedelta(minutes=3),
            self._surge_payload(fail_now, [self._surge_row()], snapshot_id="snap-after-fail"),
            state_dir=failed_dir,
        )
        self.assertEqual(again, 0)
        self.assertEqual(again_res["enqueued_count"], 1)

        # Position regulars fill 6 slots; surge fills slots 7 and 8, then total cap 8 blocks.
        codes = [f"60000{i}.SH" for i in range(1, 7)]
        _write_ma_cache(self.state_dir, self.trade_date, {
            c: {"ma10": 15.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.0}
            for c in codes
        })
        held = _make_holdings([
            {"code": c[:6], "thscode": c, "exchange": "SH", "name": f"合成{i}", "quantity": 100, "cost": 10.0, "price": 12.0}
            for i, c in enumerate(codes)
        ])
        quotes = {
            c: {"name": "合成", "cur": 11.4, "prev": 12.0, "open": 11.9, "high": 11.9, "low": 11.3, "pct": -5.0, "turn": 2.0, "limit_up_price": 13.2, "limit_down_price": 10.8}
            for c in codes
        }
        quota_now = dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH)
        q_code, q_res = ris.run_precheck(
            now=quota_now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda _syms: quotes,
        )
        self.assertEqual(q_code, 0)
        self.assertEqual(q_res["enqueued_count"], 6)
        for _ in range(6):
            _, claimed = ris.claim_event(now=quota_now, state_dir=self.state_dir)
            assert claimed is not None
            self.assertEqual(claimed["event_type"], "position_defense")
            ris.ack_event(event_id=claimed["event_id"], status="delivered", now=quota_now, state_dir=self.state_dir)
        # Old state file compatibility: missing sector_surge_quota_used defaults to 0.
        st_path = ris.sentinel_state_path(self.trade_date, self.state_dir)
        st_obj = json.loads(st_path.read_text(encoding="utf-8"))
        st_obj.pop("sector_surge_quota_used", None)
        st_path.write_text(json.dumps(st_obj), encoding="utf-8")
        surge_now = quota_now + dt.timedelta(minutes=10)
        s_code, s_res, _ = self._run_surge(
            surge_now,
            self._surge_payload(surge_now, [self._surge_row()], snapshot_id="snap-quota-7"),
            state_dir=self.state_dir,
        )
        self.assertEqual(s_code, 0)
        self.assertEqual(s_res["enqueued_count"], 1)
        _, surge_ev = ris.claim_event(now=surge_now, state_dir=self.state_dir)
        assert surge_ev is not None
        ack = ris.ack_event(event_id=surge_ev["event_id"], status="delivered", now=surge_now, state_dir=self.state_dir)
        self.assertEqual(ack[1]["daily_quota_used"], 7)
        self.assertEqual(ack[1]["position_quota_used"], 6)
        self.assertEqual(ack[1]["sector_surge_quota_used"], 1)
        s2_now = surge_now + dt.timedelta(minutes=46)
        s2_code, _, _ = self._run_surge(
            s2_now,
            self._surge_payload(s2_now, []),
            state_dir=self.state_dir,
            industry_payload=self._industry_payload(
                s2_now,
                [self._industry_row("884218.TI", "机器人", daily=2.5, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=20)],
                benchmark_change_pct=-2.2,
                market_decliner_pct=75.0,
            ),
        )
        self.assertEqual(s2_code, 0)
        _, surge_ev2 = ris.claim_event(now=s2_now, state_dir=self.state_dir)
        assert surge_ev2 is not None
        self.assertEqual(surge_ev2["payload"]["trigger_channel"], "counter_trend_alpha")
        ack_full = ris.ack_event(event_id=surge_ev2["event_id"], status="delivered", now=s2_now, state_dir=self.state_dir)
        self.assertEqual(ack_full[1]["daily_quota_used"], 8)
        self.assertTrue(ris._regular_quota_blocked(
            {"event_type": "catalyst_alert", "consumes_quota": True, "is_emergency": False},
            quota_used=8, position_used=6, in_flight_total=0, in_flight_position=0,
        ))
        # Surge cap never eats position budget when positions still have room.
        self.assertFalse(ris._regular_quota_blocked(
            {"event_type": "position_defense", "consumes_quota": True, "is_emergency": False},
            quota_used=2, position_used=0, in_flight_total=0, in_flight_position=0,
            sector_surge_used=2, in_flight_sector_surge=0,
        ))

        early = dt.datetime(2026, 12, 25, 9, 40, tzinfo=SH)
        avoid = dt.datetime(2026, 12, 25, 10, 30, tzinfo=SH)
        for label, stamp in (("early", early), ("avoid", avoid)):
            _code, _res, seen = self._run_surge(
                stamp,
                self._surge_payload(stamp, [self._surge_row()]),
                state_dir=self.root / f"surge_{label}",
            )
            self.assertEqual(seen, [], label)
            self.assertEqual(_res["enqueued_count"], 0, label)

        # Time-tiered amount thresholds: 09:50=30yi, 10:40=60yi, 13:15=100yi.
        for label, stamp, ok_amt, bad_amt, expected_yi in (
            ("early_tier", dt.datetime(2026, 12, 25, 9, 50, tzinfo=SH), 3_000_000_000.0, 2_990_000_000.0, 30.0),
            ("mid_tier", dt.datetime(2026, 12, 25, 10, 40, tzinfo=SH), 6_000_000_000.0, 5_990_000_000.0, 60.0),
            ("pm_tier", dt.datetime(2026, 12, 25, 13, 15, tzinfo=SH), 10_000_000_000.0, 9_990_000_000.0, 100.0),
        ):
            bad_code, _, _ = self._run_surge(stamp, self._surge_payload(stamp, [self._surge_row(amount=bad_amt)]), state_dir=self.root / f"{label}_bad")
            self.assertEqual(bad_code, 1, label)
            ok_dir = self.root / f"{label}_ok"
            ok_code, _, _ = self._run_surge(stamp, self._surge_payload(stamp, [self._surge_row(amount=ok_amt)]), state_dir=ok_dir)
            self.assertEqual(ok_code, 0, label)
            _, ok_ev = ris.claim_event(now=stamp, state_dir=ok_dir)
            assert ok_ev is not None
            self.assertEqual(ok_ev["payload"]["min_amount_threshold_yi"], expected_yi, label)

        # rows takes precedence over truncated summary.strengthening and picks rank #4 over weak top 3.
        rank4_dir = self.root / "surge_rank4"
        rank4_payload = {
            **self._surge_payload(now, [self._surge_row("885001.TI", "截断弱概念", rel=1.1, abs_ret=1.5, amount=10_000_000_000.0)]),
            "rows": [
                self._surge_row("885001.TI", "噪声一", abs_ret=0.1),
                self._surge_row("885002.TI", "噪声二", rel=0.1),
                self._surge_row("885003.TI", "噪声三", daily=0.1),
                self._surge_row("885728.ti", "人工智能", rel=1.4, abs_ret=1.9, amount=12_000_000_000.0),
                self._surge_row("885700.TI", "军工", rel=1.6, abs_ret=1.7, amount=11_000_000_000.0),
            ],
        }
        r4_code, r4_res, _ = self._run_surge(now, rank4_payload, state_dir=rank4_dir)
        self.assertEqual(r4_code, 0)
        self.assertEqual(r4_res["enqueued_count"], 1)
        _, r4_ev = ris.claim_event(now=now, state_dir=rank4_dir)
        assert r4_ev is not None
        self.assertEqual(r4_ev["payload"]["code"], "885700.TI")
        self.assertLess(
            ris._event_priority_key({"event_type": "sector_mainline_surge", "is_emergency": False, "payload": {"relative_strength_pct": 1.6, "absolute_return_pct": 1.7, "amount_yuan": 1e10, "code": "885700.TI"}}),
            ris._event_priority_key({"event_type": "sector_mainline_surge", "is_emergency": False, "payload": {"relative_strength_pct": 1.4, "absolute_return_pct": 1.9, "amount_yuan": 2e10, "code": "885728.TI"}}),
        )

        # Provisional/known waiting statuses wait quietly (degraded=0); invalid/empty statuses degrade (degraded>=1).
        for label, payload in (
            ("provisional", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": True, "status": "confirmed"})),
            ("partial", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "partial"})),
            ("warming_up", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "warming_up"})),
            ("pending", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "pending"})),
        ):
            w_code, w_res, _ = self._run_surge(now, payload, state_dir=self.root / f"surge_wait_{label}")
            self.assertEqual(w_code, 1, label)
            self.assertEqual(w_res["stats"]["degraded"], 0, label)

        negatives: list[tuple[str, dict[str, Any]]] = [
            ("stale", self._surge_payload(now, [self._surge_row()], stale=True)),
            ("state", self._surge_payload(now, [self._surge_row()], collection_state="partial")),
            ("error", self._surge_payload(now, [self._surge_row()], collection_error="upstream")),
            ("error_cat", self._surge_payload(now, [self._surge_row()], error_category="timeout")),
            ("http_500", self._surge_payload(now, [self._surge_row()], http_status=500)),
            ("http_bool", self._surge_payload(now, [self._surge_row()], http_status=True)),
            ("wrong_universe", self._surge_payload(now, [self._surge_row()], universe="ths_industry")),
            ("minutes", self._surge_payload(now, [self._surge_row()], window={"minutes": 5, "elapsed_minutes": 5.0, "provisional": False, "status": "confirmed"})),
            ("minutes_bool", self._surge_payload(now, [self._surge_row()], window={"minutes": True, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"})),
            ("win_empty", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": ""})),
            ("win_error", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "error"})),
            ("win_invalid", self._surge_payload(now, [self._surge_row()], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "invalid"})),
            ("aged", self._surge_payload(now, [self._surge_row()], snapshot_time=(now - dt.timedelta(seconds=361)).isoformat())),
            ("cross_day", self._surge_payload(now, [self._surge_row()], snapshot_time=(now - dt.timedelta(days=1)).isoformat())),
            ("future_skew", self._surge_payload(now, [self._surge_row()], snapshot_time=(now + dt.timedelta(seconds=61)).isoformat())),
            ("noise", self._surge_payload(now, [self._surge_row(name="融资融券")])),
            ("abs", self._surge_payload(now, [self._surge_row(abs_ret=1.49)])),
            ("rel", self._surge_payload(now, [self._surge_row(rel=0.99)])),
            ("daily", self._surge_payload(now, [self._surge_row(daily=1.99)])),
            ("nan_amt", self._surge_payload(now, [self._surge_row(amount=float("nan"))])),
            ("inf_rel", self._surge_payload(now, [self._surge_row(rel=float("inf"))])),
            ("bool_daily", self._surge_payload(now, [self._surge_row(daily=True)])),
            ("non_str_code", self._surge_payload(now, [{**self._surge_row(), "code": 885343}])),
            ("wrong_status", self._surge_payload(now, [self._surge_row(status="weakening")])),
            ("missing_reason", self._surge_payload(now, [{**self._surge_row(), "missing_reason": "gap"}])),
            ("rs_missing_reason", self._surge_payload(now, [{**self._surge_row(), "relative_strength_missing_reason": "gap"}])),
        ]
        for label, payload in negatives:
            neg_dir = self.root / f"surge_neg_{label}"
            neg_code, neg_res, neg_calls = self._run_surge(now, payload, state_dir=neg_dir)
            self.assertEqual(neg_calls and 1, 1, label)
            self.assertEqual(neg_res["enqueued_count"], 0, label)
            self.assertEqual(neg_code, 1, label)
            if label in {"stale", "state", "error", "error_cat", "http_500", "http_bool", "wrong_universe", "minutes", "minutes_bool", "win_empty", "win_error", "win_invalid", "aged", "cross_day", "future_skew"}:
                self.assertGreaterEqual(neg_res["stats"]["degraded"], 1, label)

        # Budget exhausted yields degraded=1.
        _evs, _err, deg_budget = self._orig_eval_surge(
            trade_date=self.trade_date,
            now=now,
            deadline=time.monotonic() - 1.0,
            in_avoidance=False,
            sector_heatmap_url=None,
            concept_rotation_fetcher=lambda *_a: (_ for _ in ()).throw(AssertionError("should not fetch")),
            finagent_db=None,
        )
        self.assertEqual(deg_budget, 1)

        # Event 3 runs before Event 4, and skip_finagent=True never queries finagent_db.
        order: list[str] = []
        orig_ev3 = ris._evaluate_finagent_events
        orig_ev4 = ris._evaluate_sector_surge_events
        fa_db = self.root / "surge_finagent.db"
        conn = _create_finagent_db(fa_db, wal_mode=True)
        conn.execute(
            "CREATE TABLE normalized_posts (raw_event_id INTEGER, canonical_text TEXT)"
        )
        created = (now - dt.timedelta(hours=2)).isoformat()
        rfc_ts = dt.datetime(2026, 12, 25, 0, 30, tzinfo=dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
        old = (now - dt.timedelta(hours=30)).isoformat()
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'a', 'author_a', '甲', ?, ?, ?)",
            (created, created, json.dumps({"text": "稀土永磁与CPO订单"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'b', 'author_b', '乙', ?, ?, '{}')",
            (created, created),
        )
        conn.execute(
            "INSERT INTO normalized_posts(raw_event_id, canonical_text) VALUES (2, ?)",
            ("DeepSeek独立观点",),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'c', '', '', ?, ?, ?)",
            (rfc_ts, created, json.dumps({"text": "CPO RFC2822 匿名作者"})),
        )
        # Missing created_at falls back to fetched_at; uncommitted-to-main-file WAL visibility check!
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'd', 'author_wal', '丙', NULL, ?, ?)",
            (created, json.dumps({"text": "算力租赁 催化"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'e', 'author_old', '旧', ?, ?, ?)",
            (old, old, json.dumps({"text": "CPO 过期"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'f', 'author_fp', '假', ?, ?, ?)",
            (created, created, json.dumps({"text": "macro across $mrna perplexity 16gb etc. https://t.co/gmRAK"})),
        )
        conn.commit()
        # Keep WAL writer open without checkpointing to verify live WAL read-only visibility.
        try:
            self.assertEqual(ris._concept_search_terms("共封装光学(CPO)"), ["共封装光学", "CPO"])
            self.assertEqual(ris._concept_search_terms("东数西算(算力)"), ["东数西算", "算力"])
            self.assertEqual(ris._concept_search_terms("DeepSeek概念"), ["DeepSeek"])
            self.assertEqual(ris._concept_search_terms("MR(混合现实)"), ["混合现实"])
            self.assertEqual(ris._concept_search_terms("ETC概念"), [])
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "共封装光学(CPO)", now, 1.0), 2)
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "东数西算(算力)", now, 1.0), 1)
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "DeepSeek概念", now, 1.0), 1)
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "CRO概念", now, 1.0), 0)
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "MR(混合现实)", now, 1.0), 0)
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "ERP概念", now, 1.0), 0)
            self.assertEqual(ris._finagent_concept_author_count(fa_db, "6G概念", now, 1.0), 0)
            self.assertIsNone(ris._finagent_concept_author_count(fa_db, "ETC概念", now, 1.0))

            with mock.patch.object(ris, "_evaluate_finagent_events", side_effect=lambda **kw: (order.append("ev3"), orig_ev3(**kw))[1]), \
                 mock.patch.object(ris, "_evaluate_sector_surge_events", side_effect=lambda **kw: (order.append("ev4"), orig_ev4(**kw))[1]):
                fa_code, _fa_res, _ = self._run_surge(
                    now,
                    self._surge_payload(now, [self._surge_row("886033.TI", "共封装光学(CPO)")], snapshot_id="snap-fa"),
                    state_dir=self.root / "surge_fa",
                    finagent_db=fa_db,
                    skip_finagent=False,
                )
            self.assertEqual(fa_code, 0)
            self.assertEqual(order, ["ev3", "ev4"])
            _, fa_ev = ris.claim_event(now=now, state_dir=self.root / "surge_fa")
            assert fa_ev is not None
            self.assertEqual(fa_ev["payload"]["finagent_catalyst_count"], 2)
            self.assertNotIn("catalyst_sample_note", fa_ev["payload"])

            with mock.patch.object(ris, "_finagent_concept_author_count", side_effect=AssertionError("must not read when skip_finagent=True")):
                skip_fa_code, _, _ = self._run_surge(
                    now,
                    self._surge_payload(now, [self._surge_row("886033.TI", "共封装光学(CPO)")], snapshot_id="snap-skip-fa"),
                    state_dir=self.root / "surge_skip_fa",
                    finagent_db=fa_db,
                    skip_finagent=True,
                )
            self.assertEqual(skip_fa_code, 0)
        finally:
            conn.close()
        self.assertIsNone(ris._finagent_concept_author_count(self.root / "missing.db", "稀土永磁", now, 1.0))

        skip_calls: list[str] = []
        skip_code, skip_res = ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.root / "surge_skip",
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_positions=True,
            skip_market_light=True,
            skip_finagent=True,
            skip_sector_surge=True,
            concept_rotation_fetcher=lambda _base, _timeout: skip_calls.append("called") or {},
        )
        self.assertEqual(skip_calls, [])
        self.assertEqual(skip_code, 1)
        self.assertLess(skip_res["elapsed_ms"], 10_000)

        self._surge_block.stop()
        try:
            with mock.patch.object(ris, "fetch_loopback_json", return_value={"ok": True}) as fetched:
                body = ris._fetch_concept_rotation_summary(" http://127.0.0.1:18975/extra?foo=bar#frag ", 9)
            self.assertEqual(body, {"ok": True})
            requested = fetched.call_args.args[0]
            self.assertEqual(
                requested,
                "http://127.0.0.1:18975/api/rotation/summary?window=15&universe=concept&view=matrix&limit=400",
            )
            self.assertEqual(fetched.call_args.kwargs["timeout"], ris.SECTOR_SURGE_TIMEOUT_SEC)
            with self.assertRaises(RuntimeError):
                ris._fetch_concept_rotation_summary("https://example.com:443", 3)
        finally:
            self._surge_block.start()

        with mock.patch.object(ris, "run_precheck", return_value=(1, {"status": "idle"})) as pre:
            rc = ris.main([
                "precheck",
                "--skip-sector-surge",
                "--now", now.isoformat(),
                "--trade-date", self.trade_date,
                "--state-dir", str(self.root / "cli-surge"),
                "--runtime-dir", str(self.runtime_dir),
                "--skip-positions",
                "--skip-market-light",
                "--skip-finagent",
            ])
        self.assertEqual(rc, 1)
        self.assertTrue(pre.call_args.kwargs["skip_sector_surge"])

    def test_counter_trend_4b_gates_synonyms_quota_red_light_and_url(self) -> None:
        # 1) Exact defensive exclusion (including newly added names) vs protected growth/cyclical tracks.
        blocked_defensive = (
            "国有大型银行", "股份制银行", "城商行", "农商行", "银行",
            "保险", "通信服务", "电信运营商", "铁路运输", "高速公路", "港口", "航运", "港口航运",
            "电力", "火电", "水电", "热力", "新能源发电", "水务及水治理", "燃气",
            "煤炭开采", "煤炭开采加工", "油气开采", "石油加工贸易", "贵金属", "黄金",
            "种植业与林业", "粮食种植", "农业综合", "农产品加工",
            "养殖业", "生猪养殖", "白酒", "啤酒", "餐饮",
            "食品加工制造", "调味发酵品", "肉制品", "饮料乳品", "饮料制造", "乳品", "白色家电",
            "冰洗", "空调", "果蔬加工", "电能综合服务", "航空运输", "焦炭加工", "油服工程",
        )
        for name in blocked_defensive:
            self.assertTrue(ris.is_counter_trend_defensive_name(name), f"should block {name}")

        protected_tracks = (
            "电力设备", "电力自动化", "AI电力", "电网设备",
            "电池化学品", "电池", "锂电池", "稀土", "小金属", "能源金属", "工业金属",
            "通信设备", "半导体", "光伏设备", "风电设备", "机器人", "军工装备", "化学制药",
        )
        for name in protected_tracks:
            self.assertFalse(ris.is_counter_trend_defensive_name(name), f"must protect {name}")

        # Exact time-tiered amount boundaries (10:00/10:29/10:30/12:59/13:00).
        self.assertEqual(ris._counter_trend_min_amount_yuan(dt.time(10, 0)), 3_000_000_000.0)
        self.assertEqual(ris._counter_trend_min_amount_yuan(dt.time(10, 29)), 3_000_000_000.0)
        self.assertEqual(ris._counter_trend_min_amount_yuan(dt.time(10, 30)), 5_000_000_000.0)
        self.assertEqual(ris._counter_trend_min_amount_yuan(dt.time(12, 59)), 5_000_000_000.0)
        self.assertEqual(ris._counter_trend_min_amount_yuan(dt.time(13, 0)), 8_000_000_000.0)

        # Mixed ASCII/CJK word boundaries (prevent BD交易->CBD交易中心 and 医疗IT->医疗item).
        self.assertFalse(ris._concept_term_matches("BD交易", "CBD交易中心今日开业"))
        self.assertTrue(ris._concept_term_matches("BD交易", "创新药出海BD交易达成"))
        self.assertFalse(ris._concept_term_matches("医疗IT", "某医疗item列表更新"))
        self.assertTrue(ris._concept_term_matches("医疗IT", "医疗IT中标大单"))

        # P1-2: Overbroad base sector names MUST NOT leak back into 4B search terms.
        self.assertNotIn("半导体", ris._counter_trend_search_terms("半导体"))
        self.assertNotIn("机器人", ris._counter_trend_search_terms("机器人"))
        self.assertIn("电池化学品", ris._counter_trend_search_terms("电池化学品"))
        self.assertIn("稀土", ris._counter_trend_search_terms("稀土"))
        broad_posts = [
            ("半导体行业点评发布", "broad_a", "bh1"),
            ("机器人热点追踪发布", "broad_b", "bh2"),
        ]
        self.assertEqual(
            ris._match_finagent_24h_posts(broad_posts, ris._counter_trend_search_terms("半导体"), hard_verbs=ris.COUNTER_TREND_HARD_CATALYST_VERBS)[0],
            0,
        )
        self.assertEqual(
            ris._match_finagent_24h_posts(broad_posts, ris._counter_trend_search_terms("机器人"), hard_verbs=ris.COUNTER_TREND_HARD_CATALYST_VERBS)[0],
            0,
        )

        # 2) Window & avoidance gating: <10:00 never calls industry fetcher; lunch/avoidance skip.
        ind_calls: list[tuple[str, float]] = []

        def _count_ind(base: str, to: float) -> dict[str, Any]:
            ind_calls.append((base, to))
            return self._industry_payload(dt.datetime(2026, 12, 25, 10, 15, tzinfo=SH), [self._industry_row()])

        for label, stamp in (
            ("before_10", dt.datetime(2026, 12, 25, 9, 59, tzinfo=SH)),
            ("avoid_1030", dt.datetime(2026, 12, 25, 10, 30, tzinfo=SH)),
            ("avoid_1126", dt.datetime(2026, 12, 25, 11, 26, tzinfo=SH)),
            ("lunch_1130", dt.datetime(2026, 12, 25, 11, 30, tzinfo=SH)),
            ("lunch_1200", dt.datetime(2026, 12, 25, 12, 0, tzinfo=SH)),
            ("avoid_1440", dt.datetime(2026, 12, 25, 14, 40, tzinfo=SH)),
        ):
            code, res = ris.run_precheck(
                now=stamp,
                trade_date=self.trade_date,
                state_dir=self.root / f"ct_win_{label}",
                runtime_dir=self.runtime_dir,
                finagent_db=None,
                skip_positions=True,
                skip_market_light=True,
                skip_finagent=True,
                concept_rotation_fetcher=lambda _b, _t: self._surge_payload(stamp, []),
                industry_rotation_fetcher=_count_ind,
            )
            self.assertEqual(code, 1, label)
            self.assertEqual(res["enqueued_count"], 0, label)
        self.assertEqual(ind_calls, [])

        # 3) Weak-market activation gate + snapshot health checks.
        t_mid = dt.datetime(2026, 12, 25, 10, 45, tzinfo=SH)
        strong_row = self._industry_row(daily=3.5, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=20)
        # Non-weak -> skipped.
        c_up, r_up, _ = self._run_surge(
            t_mid,
            self._surge_payload(t_mid, []),
            state_dir=self.root / "ct_strong_mkt",
            industry_payload=self._industry_payload(t_mid, [strong_row], benchmark_change_pct=0.8, market_decliner_pct=38.0),
        )
        self.assertEqual(c_up, 1)
        self.assertEqual(r_up["enqueued_count"], 0)
        # Benchmark alone <= -0.5 -> activates (extreme fallback requires alpha>=4.5, daily>=2.0, dec<=30).
        ext_bm_row = self._industry_row(daily=4.0, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=20)
        c_bm, _, _ = self._run_surge(
            t_mid,
            self._surge_payload(t_mid, []),
            state_dir=self.root / "ct_weak_bm",
            industry_payload=self._industry_payload(t_mid, [ext_bm_row], benchmark_change_pct=-0.5, market_decliner_pct=55.0),
        )
        self.assertEqual(c_bm, 0)
        # Decliner alone >= 60.0 -> activates when paired with strict 24h catalyst (hard verb or >=2 independent authors).
        fa_db = self.root / "ct_finagent.db"
        conn = _create_finagent_db(fa_db, wal_mode=True)
        conn.execute(
            "CREATE TABLE normalized_posts (raw_event_id INTEGER, canonical_text TEXT, "
            "normalized_text_hash TEXT, is_reply INTEGER DEFAULT 0, is_repost INTEGER DEFAULT 0)"
        )
        ts_16h_ago = (t_mid - dt.timedelta(hours=16)).isoformat()
        ts_26h_ago = (t_mid - dt.timedelta(hours=26)).isoformat()
        # Single hard-catalyst post (contains 发布) for 电池化学品.
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p1', 'alice', 'A', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "2027新能源车国补政策发布，动力电池与电解液需求超预期"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p2', 'bob', 'B', ?, ?, ?)",
            (ts_26h_ago, ts_26h_ago, json.dumps({"text": "2027新能源车国补发布 旧闻 电解液"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p3', 'carol', 'C', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "政策补贴科技设备材料新能源AI组件芯片GPU泛词发布"})),
        )
        # Single chatter post (no hard catalyst verb) & single negative post (暴雷/立案) MUST be rejected for 通信设备 & 半导体.
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p4', 'dave', 'D', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "光模块今天情绪挺不错的，随便聊聊"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p5', 'eve', 'E', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "晶圆代工某厂暴雷被立案调查"})),
        )
        # Two accounts copy-pasting identical text -> counts as 1 independent source only (must NOT pass 2-author gate).
        dup_txt = "光伏组件排产观察"
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p6', 'copy1', 'C1', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": dup_txt})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p7', 'copy2', 'C2', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": dup_txt})),
        )
        # Reply / repost / RT filtered out even when containing hard verb.
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p8', 'rep1', 'R1', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "风电招标发布"})),
        )
        conn.execute("INSERT INTO normalized_posts(raw_event_id, canonical_text, is_reply, is_repost) VALUES (8, '风电招标发布', 1, 0)")
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p9', 'rt1', 'RT1', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "RT @someone 风电招标发布"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p10', 'inrep', 'IR', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "风电招标发布", "inReplyToStatusId": "12345"})),
        )
        # Two independent authors with distinct wording -> passes >=2 author gate for 稀土.
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p11', 'metal1', 'M1', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "稀土配额收紧跟踪一"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'p12', 'metal2', 'M2', ?, ?, ?)",
            (ts_16h_ago, ts_16h_ago, json.dumps({"text": "氧化镨钕现货报价抬头"})),
        )
        fresh_run_ts = dt.datetime(2026, 12, 25, 13, 15, tzinfo=SH).isoformat()
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            (fresh_run_ts, fresh_run_ts),
        )
        conn.commit()
        try:
            dec_dir = self.root / "ct_weak_dec"
            c_dec, _, _ = self._run_surge(
                t_mid,
                self._surge_payload(t_mid, []),
                state_dir=dec_dir,
                finagent_db=fa_db,
                skip_finagent=False,
                industry_payload=self._industry_payload(t_mid, [strong_row], benchmark_change_pct=-0.2, market_decliner_pct=60.0),
            )
            self.assertEqual(c_dec, 0)
            _, ev_dec = ris.claim_event(now=t_mid, state_dir=dec_dir)
            assert ev_dec is not None
            self.assertEqual(ev_dec["payload"]["catalyst_gate"], "finagent_24h_matched")
            self.assertEqual(ev_dec["payload"]["finagent_catalyst_count"], 1)
            self.assertIn("发布", ev_dec["payload"]["matched_hard_verbs"])
            self.assertTrue(any(k in ev_dec["payload"]["matched_keywords"] for k in ("动力电池", "电解液", "新能源车国补")))
            self.assertIn("trigger_channel=counter_trend_alpha", ev_dec["rendered_card"])
            self.assertIn("finagent_24h_matched", ev_dec["rendered_card"])

            # Verify strict catalyst gates: single chatter, negative verb, copy-paste, reply/RT all blocked; 2 distinct authors pass.
            cached_posts = ris._load_finagent_24h_posts(fa_db, t_mid, 1.0)
            for lbl, ind_name, ind_code in (
                ("single_chatter", "通信设备", "881129.TI"),
                ("negative_only", "半导体", "881121.TI"),
                ("copy_paste_dup", "光伏设备", "881279.TI"),
                ("reply_rt_only", "风电设备", "881280.TI"),
            ):
                rc_g, _, _ = self._run_surge(
                    t_mid, self._surge_payload(t_mid, []),
                    state_dir=self.root / f"ct_catgate_{lbl}",
                    finagent_db=fa_db, skip_finagent=False,
                    industry_payload=self._industry_payload(
                        t_mid,
                        [self._industry_row(ind_code, ind_name, daily=1.5, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=15)],
                        benchmark_change_pct=-1.5, market_decliner_pct=65.0,
                    ),
                )
                self.assertEqual(rc_g, 1, lbl)

            self.assertEqual(ris._match_finagent_24h_posts(cached_posts, ris._counter_trend_search_terms("电池化学品"))[0], 1)
            self.assertEqual(ris._match_finagent_24h_posts(cached_posts, ris._counter_trend_search_terms("稀土"))[0], 2)

            # Degraded / stale / freshness=expired / NaN / provisional / missing benchmark never pass silently.
            for lbl, ind_pl in (
                ("stale", self._industry_payload(t_mid, [strong_row], stale=True)),
                ("expired", self._industry_payload(t_mid, [strong_row], freshness="expired")),
                ("nan_bm", self._industry_payload(t_mid, [strong_row], benchmark={"code": "883957.TI", "change_pct": float("nan"), "status": "available"})),
                ("partial", self._industry_payload(t_mid, [strong_row], collection_state="partial")),
                ("missing_bm", self._industry_payload(t_mid, [strong_row], benchmark=None)),
                ("provisional", self._industry_payload(t_mid, [strong_row], window={"minutes": 15, "elapsed_minutes": 15.0, "provisional": True, "status": "confirmed"})),
            ):
                b_code, b_res, _ = self._run_surge(
                    t_mid,
                    self._surge_payload(t_mid, []),
                    state_dir=self.root / f"ct_bad_{lbl}",
                    finagent_db=fa_db,
                    skip_finagent=False,
                    industry_payload=ind_pl,
                )
                self.assertEqual(b_code, 1, lbl)
                self.assertEqual(b_res["enqueued_count"], 0, lbl)
                if lbl == "provisional":
                    self.assertEqual(b_res["stats"]["degraded"], 0)
                elif lbl in ("stale", "expired", "partial"):
                    self.assertGreaterEqual(b_res["stats"]["degraded"], 1)

            # 4) Alpha >= 2.0 & absolute >= 0.5 boundaries (exclude benchmark -2.4%, daily -0.3%).
            for lbl, bm, dc, expected in (
                ("neg_abs", -2.4, -0.3, 1),
                ("below_05", -1.5, 0.49, 1),
                ("exact_pass", -1.5, 0.5, 0),
                ("alpha_199", -1.49, 0.5, 1),
            ):
                row_b = self._industry_row(daily=dc, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=10)
                bc, _, _ = self._run_surge(
                    t_mid,
                    self._surge_payload(t_mid, []),
                    state_dir=self.root / f"ct_alpha_{lbl}",
                    finagent_db=fa_db,
                    skip_finagent=False,
                    industry_payload=self._industry_payload(t_mid, [row_b], benchmark_change_pct=bm, market_decliner_pct=70.0),
                )
                self.assertEqual(bc, expected, lbl)

            # 5) Time-tiered amount thresholds: 10:15=30yi, 10:45=50yi, 13:20=80yi.
            for lbl, stamp, bad_amt, ok_amt, exp_yi in (
                ("t1015", dt.datetime(2026, 12, 25, 10, 15, tzinfo=SH), 2_990_000_000.0, 3_000_000_000.0, 30.0),
                ("t1045", dt.datetime(2026, 12, 25, 10, 45, tzinfo=SH), 4_990_000_000.0, 5_000_000_000.0, 50.0),
                ("t1320", dt.datetime(2026, 12, 25, 13, 20, tzinfo=SH), 7_990_000_000.0, 8_000_000_000.0, 80.0),
            ):
                bad_c, _, _ = self._run_surge(
                    stamp,
                    self._surge_payload(stamp, []),
                    state_dir=self.root / f"ct_amt_{lbl}_bad",
                    finagent_db=fa_db,
                    skip_finagent=False,
                    industry_payload=self._industry_payload(stamp, [self._industry_row(amount=bad_amt)]),
                )
                self.assertEqual(bad_c, 1, lbl)
                ok_d = self.root / f"ct_amt_{lbl}_ok"
                ok_c, _, _ = self._run_surge(
                    stamp,
                    self._surge_payload(stamp, []),
                    state_dir=ok_d,
                    finagent_db=fa_db,
                    skip_finagent=False,
                    industry_payload=self._industry_payload(stamp, [self._industry_row(amount=ok_amt)]),
                )
                self.assertEqual(ok_c, 0, lbl)
                _, ok_ev = ris.claim_event(now=stamp, state_dir=ok_d)
                assert ok_ev is not None
                self.assertEqual(ok_ev["payload"]["min_amount_threshold_yi"], exp_yi, lbl)

            # 6) Mandatory valid non-stale breadth for BOTH industry AND concept in 4B!
            for lbl, br, expected in (
                ("ind_ok_edge", {"decliner_share_pct": 35.0, "valid_quote_count": 5, "status": "supported"}, 0),
                ("ind_dec_3501", {"decliner_share_pct": 35.01, "valid_quote_count": 5, "status": "supported"}, 1),
                ("ind_vq_4", {"decliner_share_pct": 10.0, "valid_quote_count": 4, "status": "supported"}, 1),
                ("ind_vq_bool", {"decliner_share_pct": 10.0, "valid_quote_count": True, "status": "supported"}, 1),
                ("ind_br_none", None, 1),
                ("ind_br_stale", {"decliner_share_pct": 10.0, "valid_quote_count": 20, "stale": True}, 1),
                ("ind_dec_none", {"decliner_share_pct": None, "valid_quote_count": 10, "status": "supported"}, 1),
            ):
                rc_b, _, _ = self._run_surge(
                    t_mid,
                    self._surge_payload(t_mid, []),
                    state_dir=self.root / f"ct_br_{lbl}",
                    finagent_db=fa_db,
                    skip_finagent=False,
                    industry_payload=self._industry_payload(t_mid, [self._industry_row(breadth=br)]),
                )
                self.assertEqual(rc_b, expected, lbl)

            con_bm_kw = {"benchmark": {"code": "883957.TI", "change_pct": -2.4, "status": "available", "missing_reason": None}}
            for lbl, row_override, expected in (
                ("con_no_br", {}, 1),
                ("con_no_vq", {"breadth": {"decliner_share_pct": 15.0, "status": "supported"}}, 1),
                ("con_stale_br", {"breadth": {"decliner_share_pct": 15.0, "valid_quote_count": 10, "stale": True}}, 1),
                ("con_bad_br", {"breadth": {"decliner_share_pct": 40.0, "valid_quote_count": 10, "status": "supported"}}, 1),
                ("con_good_br", {"breadth": {"decliner_share_pct": 20.0, "valid_quote_count": 10, "status": "supported"}}, 0),
            ):
                con_pl_test = self._surge_payload(
                    t_mid,
                    [{**self._surge_row("886102.TI", "电池化学品", amount=8_000_000_000.0, abs_ret=0.1, rel=0.1, daily=2.5, status="weakening"), **row_override}],
                    **con_bm_kw,
                )
                self.assertEqual(
                    self._run_surge(t_mid, con_pl_test, state_dir=self.root / f"ct_{lbl}", finagent_db=fa_db, skip_finagent=False)[0],
                    expected,
                    lbl,
                )

            # 4A poor-breadth concept (decliner=85%) MUST NOT outrank 4B true-breadth industry!
            rank_dir = self.root / "ct_ind_over_poor_4a"
            ind_ok = self._industry_payload(t_mid, [self._industry_row("884310.TI", "电池化学品", daily=2.5, amount=6_000_000_000.0)])
            con_poor_4a = self._surge_payload(
                t_mid,
                [{
                    **self._surge_row("886109.TI", "电池化学品", amount=50_000_000_000.0, abs_ret=2.5, rel=2.0, daily=5.0, status="strengthening"),
                    "breadth": {"decliner_share_pct": 85.0, "valid_quote_count": 30, "status": "supported"},
                }],
                **con_bm_kw,
            )
            self.assertEqual(
                self._run_surge(t_mid, con_poor_4a, state_dir=rank_dir, finagent_db=fa_db, skip_finagent=False, industry_payload=ind_ok)[0],
                0,
            )
            _, chosen_ev = ris.claim_event(now=t_mid, state_dir=rank_dir)
            assert chosen_ev is not None
            self.assertEqual(chosen_ev["payload"]["trigger_channel"], "counter_trend_alpha")
            self.assertEqual(chosen_ev["payload"]["universe"], "industry")

            # _event_priority_key ranks 4B by alpha_pct, NOT 15m relative_strength_pct.
            ev_hi_alpha = {"event_type": "sector_mainline_surge", "is_emergency": False, "payload": {"trigger_channel": "counter_trend_alpha", "alpha_pct": 5.0, "relative_strength_pct": 0.1, "daily_change_pct": 2.5, "amount_yuan": 6e9, "code": "884310.TI"}}
            ev_lo_alpha = {"event_type": "sector_mainline_surge", "is_emergency": False, "payload": {"trigger_channel": "counter_trend_alpha", "alpha_pct": 2.5, "relative_strength_pct": 9.9, "daily_change_pct": 2.5, "amount_yuan": 9e9, "code": "884215.TI"}}
            self.assertLess(ris._event_priority_key(ev_hi_alpha), ris._event_priority_key(ev_lo_alpha))

            # 7) Tightened extreme fallback: alpha>=4.5, daily>=2.0, decliner<=30.0.
            for lbl, bm, dc, dec, expected in (
                ("alpha_449", -2.49, 2.0, 20.0, 1),
                ("daily_199", -3.0, 1.99, 20.0, 1),
                ("dec_301", -2.5, 2.0, 30.1, 1),
                ("exact_ext", -2.5, 2.0, 30.0, 0),
            ):
                ext_row = self._industry_row("884218.TI", "机器人", daily=dc, amount=8_000_000_000.0, decliner=dec, valid_quote_count=20)
                ext_d = self.root / f"ct_ext_{lbl}"
                rc_ext, _, _ = self._run_surge(
                    t_mid, self._surge_payload(t_mid, []),
                    state_dir=ext_d, finagent_db=fa_db, skip_finagent=False,
                    industry_payload=self._industry_payload(t_mid, [ext_row], benchmark_change_pct=bm),
                )
                self.assertEqual(rc_ext, expected, lbl)
                if expected == 0:
                    _, ext_ev = ris.claim_event(now=t_mid, state_dir=ext_d)
                    assert ext_ev is not None
                    self.assertEqual(ext_ev["payload"]["catalyst_gate"], "extreme_alpha_fallback_requires_live_x")

            # skip_finagent=True never opens DB; extreme industry still falls back.
            with mock.patch.object(ris, "_load_finagent_24h_posts", side_effect=AssertionError("must not read DB")):
                self.assertEqual(
                    self._run_surge(
                        t_mid, self._surge_payload(t_mid, []),
                        state_dir=self.root / "ct_skip_fa_ext",
                        finagent_db=fa_db, skip_finagent=True,
                        industry_payload=self._industry_payload(
                            t_mid,
                            [self._industry_row("884218.TI", "机器人", daily=2.5, amount=8_000_000_000.0, decliner=20.0, valid_quote_count=20)],
                            benchmark_change_pct=-2.5,
                        ),
                    )[0],
                    0,
                )

            # 8) 4A/4B guaranteed 1 slot each + same-chain 881/884 cooldown + full-quota short-circuit.
            share_dir = self.root / "ct_shared_pool"
            both_code, both_res, both_calls = self._run_surge(
                t_mid,
                self._surge_payload(t_mid, [self._surge_row("885975.TI", "商业航天", amount=12_000_000_000.0, abs_ret=2.0, rel=1.5, daily=3.0)]),
                state_dir=share_dir, finagent_db=fa_db, skip_finagent=False,
                industry_payload=self._industry_payload(t_mid, [self._industry_row("884310.TI", "电池化学品")]),
            )
            self.assertEqual(both_code, 0)
            self.assertEqual(both_res["enqueued_count"], 1)
            self.assertEqual(len(both_calls), 1)
            _, ev_4b = ris.claim_event(now=t_mid, state_dir=share_dir)
            assert ev_4b is not None
            self.assertEqual(ev_4b["payload"]["trigger_channel"], "counter_trend_alpha")
            self.assertEqual(ev_4b["payload"]["code"], "884310.TI")
            ack_4b = ris.ack_event(event_id=ev_4b["event_id"], status="delivered", now=t_mid, state_dir=share_dir)
            self.assertEqual(ack_4b[1]["sector_surge_quota_used"], 1)
            self.assertEqual(ack_4b[1]["sector_surge_4b_quota_used"], 1)
            self.assertIn("sector_chain:battery_lithium", ris._load_state_unlocked(share_dir, self.trade_date)["cooldowns"])

            # Same-chain 881281.TI 电池 is blocked by sector_chain:battery_lithium, unrelated 884215.TI 稀土 passes!
            cooled_chain = ris._load_state_unlocked(share_dir, self.trade_date)["cooldowns"]
            evs_chain_blk, _, _ = self._orig_eval_surge(
                trade_date=self.trade_date, now=dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH),
                deadline=time.monotonic() + 5.0, in_avoidance=False, sector_heatmap_url=None,
                concept_rotation_fetcher=lambda _b, _t: self._surge_payload(dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH), []),
                industry_rotation_fetcher=lambda _b, _t: self._industry_payload(
                    dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH),
                    [self._industry_row("881281.TI", "电池", daily=3.0, amount=15_000_000_000.0, decliner=20.0, valid_quote_count=50)],
                ),
                finagent_db=fa_db, cooldowns=cooled_chain,
            )
            self.assertEqual(evs_chain_blk, [])

            # +30m blocked by shared 45m global cooldown (0 network calls).
            t_30 = t_mid + dt.timedelta(minutes=30)
            c30, _, calls30 = self._run_surge(
                t_30,
                self._surge_payload(t_30, [self._surge_row("885975.TI", "商业航天", amount=12_000_000_000.0)]),
                state_dir=share_dir, finagent_db=fa_db, skip_finagent=False,
                industry_payload=self._industry_payload(t_30, [self._industry_row("884215.TI", "稀土", daily=2.5, amount=6_000_000_000.0)]),
            )
            self.assertEqual(c30, 1)
            self.assertEqual(calls30, [])

            # After 45m cooldown (13:10): 2nd 4B is blocked by 4B cap=1, while 4A still claims its reserved slot!
            t_46 = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
            c46, _, _ = self._run_surge(
                t_46,
                self._surge_payload(t_46, [self._surge_row("885975.TI", "商业航天", amount=12_000_000_000.0)], snapshot_id="snap-4a-2"),
                state_dir=share_dir, finagent_db=fa_db, skip_finagent=False,
                industry_payload=self._industry_payload(t_46, [self._industry_row("884215.TI", "稀土", daily=3.0, amount=10_000_000_000.0, decliner=15.0, valid_quote_count=10)]),
            )
            self.assertEqual(c46, 0)
            _, ev_4a2 = ris.claim_event(now=t_46, state_dir=share_dir)
            assert ev_4a2 is not None
            self.assertEqual(ev_4a2["payload"]["trigger_channel"], "15m_concept_surge")
            ack_4a2 = ris.ack_event(event_id=ev_4a2["event_id"], status="delivered", now=t_46, state_dir=share_dir)
            self.assertEqual(ack_4a2[1]["sector_surge_quota_used"], 2)

            # Full quota (2/2) short-circuits with 0 HTTP, 0 SQLite, 0 degraded!
            t_95 = dt.datetime(2026, 12, 25, 14, 0, tzinfo=SH)
            with mock.patch.object(ris, "_load_finagent_24h_posts", side_effect=AssertionError("must not touch SQLite when full")):
                c95, r95, calls95 = self._run_surge(
                    t_95, self._surge_payload(t_95, []),
                    state_dir=share_dir, finagent_db=fa_db, skip_finagent=False,
                    industry_payload=self._industry_payload(t_95, [self._industry_row("884218.TI", "机器人", daily=2.5, amount=9_000_000_000.0)], benchmark_change_pct=-2.5),
                )
            self.assertEqual(c95, 1)
            self.assertEqual(r95["enqueued_count"], 0)
            self.assertEqual(calls95, [])
            self.assertEqual(r95["stats"]["degraded"], 0)

            # 9) Red-light guard: state chain, T-1 regime, first-round decliner=78%, in-flight red, and yellow baseline.
            rt_chain = self.root / "rt_red_chain"
            _seed_calendar(rt_chain, ["2026-12-23", "2026-12-24", "2026-12-25"])
            (rt_chain / f"{self.trade_date}.jsonl").write_text(
                json.dumps({"trade_date": self.trade_date, "captured_at": t_mid.isoformat(), "usable_as_baseline": True, "flags": {"market_light": "red"}}) + "\n",
                encoding="utf-8",
            )
            st_red = self.root / "ct_red_chain"
            ris.run_precheck(
                now=t_mid, trade_date=self.trade_date, state_dir=st_red, runtime_dir=rt_chain,
                finagent_db=fa_db, skip_positions=True, skip_market_light=True, skip_finagent=False,
                concept_rotation_fetcher=lambda _b, _t: self._surge_payload(t_mid, []),
                industry_rotation_fetcher=lambda _b, _t: self._industry_payload(t_mid, [self._industry_row()]),
            )
            _, red_ev = ris.claim_event(now=t_mid, state_dir=st_red)
            assert red_ev is not None
            self.assertEqual(red_ev["payload"]["market_light"], "red")
            self.assertTrue(red_ev["payload"]["red_light_guard"])
            self.assertEqual(red_ev["payload"]["guard_note"], "红灯防守期·仅作观察池锚定，禁追高开仓")
            self.assertIn("红灯防守期·仅作观察池锚定，禁追高开仓", red_ev["rendered_card"])

            rt_regime = self.root / "rt_red_regime"
            _seed_calendar(rt_regime, ["2026-12-23", "2026-12-24", "2026-12-25"])
            (rt_regime / "regime_context_2026-12-24.json").write_text(
                json.dumps({"applicable_session": "close_only", "as_of_trade_date": "2026-12-24", "market_light": "red"}),
                encoding="utf-8",
            )
            st_reg = self.root / "ct_red_regime"
            ris.run_precheck(
                now=t_mid, trade_date=self.trade_date, state_dir=st_reg, runtime_dir=rt_regime,
                finagent_db=fa_db, skip_positions=True, skip_market_light=True, skip_finagent=False,
                concept_rotation_fetcher=lambda _b, _t: self._surge_payload(t_mid, []),
                industry_rotation_fetcher=lambda _b, _t: self._industry_payload(t_mid, [self._industry_row()]),
            )
            _, reg_ev = ris.claim_event(now=t_mid, state_dir=st_reg)
            assert reg_ev is not None
            self.assertTrue(reg_ev["payload"]["red_light_guard"])

            # First-round plunge (market_light=yellow, market_decliner=78%) MUST trigger red_light_guard=True!
            st_first_plunge = self.root / "ct_first_plunge"
            self._run_surge(
                t_mid, self._surge_payload(t_mid, []),
                state_dir=st_first_plunge, finagent_db=fa_db, skip_finagent=False,
                industry_payload=self._industry_payload(t_mid, [self._industry_row()], market_decliner_pct=78.0),
            )
            _, fp_ev = ris.claim_event(now=t_mid, state_dir=st_first_plunge)
            assert fp_ev is not None
            self.assertEqual(fp_ev["payload"]["market_light"], "yellow")
            self.assertTrue(fp_ev["payload"]["red_light_guard"])
            self.assertEqual(fp_ev["payload"]["guard_note"], "红灯防守期·仅作观察池锚定，禁追高开仓")

            # In-flight unacked market_light_shift(red) & same-round yellow_intraday_repair honored by _read_effective_market_light.
            self.assertEqual(
                ris._read_effective_market_light(
                    self.trade_date, None, {"current_market_light": "red"},
                    round_light_events=[{"event_type": "market_light_shift", "payload": {"to_light": "yellow_intraday_repair"}}],
                ),
                "yellow_intraday_repair",
            )
            self.assertEqual(
                ris._read_effective_market_light(self.trade_date, None, {"current_market_light": "yellow"}, in_flight_light="red"),
                "red",
            )

            # Yellow baseline with decliner=65% (<70%) -> red_light_guard=False, guard_note=None.
            st_yel = self.root / "ct_yellow"
            self._run_surge(
                t_mid, self._surge_payload(t_mid, []),
                state_dir=st_yel, finagent_db=fa_db, skip_finagent=False,
                industry_payload=self._industry_payload(t_mid, [self._industry_row()], market_decliner_pct=65.0),
            )
            _, yel_ev = ris.claim_event(now=t_mid, state_dir=st_yel)
            assert yel_ev is not None
            self.assertEqual(yel_ev["payload"]["market_light"], "yellow")
            self.assertFalse(yel_ev["payload"]["red_light_guard"])
            self.assertIsNone(yel_ev["payload"]["guard_note"])

            # P1-3: Event 2 first-round hithink fallback (76% decliner, red_streak=1 -> returns []) still passes decliner to 4B!
            st_e2_fb = self.root / "ct_e2_hithink_decliner"
            rc_e2, res_e2 = ris.run_precheck(
                now=t_mid, trade_date=self.trade_date, state_dir=st_e2_fb, runtime_dir=self.runtime_dir,
                finagent_db=fa_db, skip_positions=True, skip_market_light=False, skip_finagent=False,
                heatmap_fetcher=lambda _u, _t: {"stale": True},
                hithink_breadth_fetcher=lambda _t: {"decliner_share_pct": 76.0, "median_daily_return_pct": -1.5, "source": "hithink_market_snapshot"},
                concept_rotation_fetcher=lambda _b, _t: self._surge_payload(t_mid, []),
                industry_rotation_fetcher=lambda _b, _t: self._industry_payload(t_mid, [self._industry_row()], benchmark_change_pct=-1.5, market_breadth=None),
            )
            self.assertEqual(rc_e2, 0)
            self.assertEqual(res_e2["enqueued_count"], 1)
            _, e2_fb_ev = ris.claim_event(now=t_mid, state_dir=st_e2_fb)
            assert e2_fb_ev is not None
            self.assertEqual(e2_fb_ev["payload"]["market_decliner_share_pct"], 76.0)
            self.assertTrue(e2_fb_ev["payload"]["red_light_guard"])
            self.assertEqual(e2_fb_ev["payload"]["guard_note"], "红灯防守期·仅作观察池锚定，禁追高开仓")

            # P2-2: _collect_active_cooldown_keys preserves extra_cooldown_keys on supersede rebuild.
            dummy_events = [
                (Path("a.json"), {"cooldown_key": "sector_surge:884310.TI", "extra_cooldown_keys": ["sector_chain:battery_lithium"]}),
                (Path("b.json"), {"cooldown_key": "pos:000001.SZ"}),
            ]
            self.assertEqual(
                ris._collect_active_cooldown_keys(dummy_events),
                {"sector_surge:884310.TI", "sector_chain:battery_lithium", "pos:000001.SZ"},
            )
        finally:
            conn.close()

        # 10) SQL UTC naive 24h pushdown survives >2000 older rows (no silent truncation).
        push_db = self.root / "ct_sql_pushdown.db"
        pconn = _create_finagent_db(push_db, wal_mode=True)
        pconn.execute(
            "CREATE TABLE normalized_posts (raw_event_id INTEGER, canonical_text TEXT, "
            "normalized_text_hash TEXT, is_reply INTEGER DEFAULT 0, is_repost INTEGER DEFAULT 0)"
        )
        t_ref = dt.datetime(2026, 12, 25, 11, 0, tzinfo=SH)
        target_utc = (t_ref - dt.timedelta(hours=16)).astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        old_utc = (t_ref - dt.timedelta(hours=48)).astimezone(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        pconn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'target1', 'early_src', 'E', ?, ?, ?)",
            (target_utc, target_utc, json.dumps({"text": "2027新能源车国补发布，电解液需求改善"})),
        )
        # P1-1: SQL passthrough keeps space-separated offset ISO formats (+08:00, +00:00, Z, -05:00) within 24h.
        space_tz_rows = [
            ("tz_plus8", "2026-12-25 10:20:00+08:00", "u_p8", "新能源车国补发布 甲"),
            ("tz_plus0", "2026-12-25 02:31:00+00:00", "u_p0", "电解液扩产公告 乙"),
            ("tz_z", "2026-12-25 02:31:00Z", "u_z", "碳酸锂涨价通知 丙"),
            ("tz_minus5", "2026-12-24 21:31:00-05:00", "u_m5", "动力电池签约订单 丁"),
        ]
        for pid, ts_str, uname, txt in space_tz_rows:
            pconn.execute(
                "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
                "VALUES ('x', ?, ?, 'U', ?, ?, ?)",
                (pid, uname, ts_str, ts_str, json.dumps({"text": txt})),
            )
        pconn.executemany(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', ?, 'spam', 'S', ?, ?, '{}')",
            [(f"old-{i}", old_utc, old_utc) for i in range(3000)],
        )
        pconn.commit()
        try:
            pushed = ris._load_finagent_24h_posts(push_db, t_ref, 2.0)
            assert pushed is not None
            self.assertEqual(len(pushed), 5)
            cnt, kws, verbs = ris._match_finagent_24h_posts(
                pushed, ris._counter_trend_search_terms("电池化学品"), hard_verbs=ris.COUNTER_TREND_HARD_CATALYST_VERBS,
            )
            self.assertEqual(cnt, 5)
            self.assertIn("发布", verbs)
            self.assertTrue(kws)
        finally:
            pconn.close()

        # 11) Industry fetcher URL & loopback enforcement.
        self._industry_http_guard.stop()
        try:
            with mock.patch.object(ris, "fetch_loopback_json", return_value={"ok": True}) as fetched:
                body = ris._fetch_industry_rotation_summary(" http://127.0.0.1:18975/x?a=1#b ", 9)
            self.assertEqual(body, {"ok": True})
            self.assertEqual(
                fetched.call_args.args[0],
                "http://127.0.0.1:18975/api/rotation/summary?window=15&universe=industry&view=matrix&limit=400",
            )
            with self.assertRaises(RuntimeError):
                ris._fetch_industry_rotation_summary("https://example.com:443", 3)
        finally:
            self._industry_http_guard.start()

    def test_counter_trend_4b_replay_2026_12_30_structure(self) -> None:
        """Synthetic replay of 2026-12-30 weak tape (38 excess industries)."""
        trade_date = "2026-12-30"
        rt_dir = self.root / "rt_replay_1230"
        _seed_calendar(rt_dir, ["2026-12-28", "2026-12-29", trade_date])
        now_1120 = dt.datetime(2026, 12, 30, 11, 20, tzinfo=SH)
        (rt_dir / "regime_context_2026-12-29.json").write_text(
            json.dumps({"applicable_session": "close_only", "as_of_trade_date": "2026-12-29", "market_light": "red"}),
            encoding="utf-8",
        )
        rows_38 = [
            self._industry_row("884283.TI", "钼", daily=4.75, amount=1_310_000_000.0, decliner=0.0, valid_quote_count=3, status="weakening"),
            self._industry_row("884310.TI", "电池化学品", daily=3.20, amount=15_630_000_000.0, decliner=20.93, valid_quote_count=43, status="strengthening"),
            self._industry_row("884045.TI", "氨纶", daily=3.02, amount=260_000_000.0, decliner=0.0, valid_quote_count=2, status="weakening"),
            self._industry_row("884168.TI", "餐饮", daily=2.99, amount=1_390_000_000.0, decliner=50.0, valid_quote_count=4),
            self._industry_row("884002.TI", "粮食种植", daily=1.91, amount=400_000_000.0, decliner=50.0, valid_quote_count=2),
            self._industry_row("884313.TI", "电信运营商", daily=1.62, amount=1_510_000_000.0, decliner=0.0, valid_quote_count=3),
            self._industry_row("884215.TI", "稀土", daily=1.51, amount=5_410_000_000.0, decliner=25.0, valid_quote_count=6, status="weakening"),
            self._industry_row("884191.TI", "航运", daily=1.13, amount=4_870_000_000.0, decliner=21.05, valid_quote_count=19),
            self._industry_row("881156.TI", "保险", daily=1.11, amount=3_440_000_000.0, decliner=0.0, valid_quote_count=5),
            self._industry_row("884012.TI", "农业综合", daily=1.08, amount=40_000_000.0, decliner=33.33, valid_quote_count=3),
            self._industry_row("881281.TI", "电池", daily=1.05, amount=38_100_000_000.0, decliner=45.79, valid_quote_count=107),
            self._industry_row("881273.TI", "白酒", daily=1.02, amount=7_700_000_000.0, decliner=26.32, valid_quote_count=19),
            self._industry_row("884249.TI", "国有大型银行", daily=1.00, amount=5_270_000_000.0, decliner=0.0, valid_quote_count=6),
            self._industry_row("884155.TI", "铁路运输", daily=0.98, amount=1_240_000_000.0, decliner=16.67, valid_quote_count=6),
            self._industry_row("884066.TI", "房屋建设", daily=0.97, amount=2_050_000_000.0, decliner=50.0, valid_quote_count=8),
            self._industry_row("884250.TI", "股份制银行", daily=0.94, amount=6_570_000_000.0, decliner=0.0, valid_quote_count=9),
            self._industry_row("884100.TI", "商用载货车", daily=0.83, amount=1_220_000_000.0, decliner=25.0, valid_quote_count=8),
            self._industry_row("884189.TI", "啤酒", daily=0.76, amount=460_000_000.0, decliner=14.29, valid_quote_count=7),
            self._industry_row("881148.TI", "港口航运", daily=0.74, amount=6_450_000_000.0, decliner=27.78, valid_quote_count=36),
            self._industry_row("884286.TI", "锂", daily=0.38, amount=2_340_000_000.0, decliner=12.5, valid_quote_count=8),
            self._industry_row("884153.TI", "港口", daily=0.32, amount=1_590_000_000.0, decliner=35.29, valid_quote_count=17),
            self._industry_row("884031.TI", "钾肥", daily=0.26, amount=1_650_000_000.0, decliner=50.0, valid_quote_count=4),
            self._industry_row("881155.TI", "银行", daily=0.14, amount=17_400_000_000.0, decliner=47.62, valid_quote_count=42),
            self._industry_row("884052.TI", "普钢", daily=0.10, amount=2_110_000_000.0, decliner=45.45, valid_quote_count=22),
            self._industry_row("884254.TI", "旅游零售", daily=0.07, amount=480_000_000.0, decliner=50.0, valid_quote_count=2),
            self._industry_row("884309.TI", "锂电池", daily=0.03, amount=18_050_000_000.0, decliner=53.12, valid_quote_count=32),
            self._industry_row("884154.TI", "高速公路", daily=-0.16, amount=950_000_000.0, decliner=35.0, valid_quote_count=20),
            self._industry_row("884251.TI", "城商行", daily=-0.20, amount=4_120_000_000.0, decliner=70.59, valid_quote_count=17),
            self._industry_row("884247.TI", "商业地产", daily=-0.24, amount=580_000_000.0, decliner=42.86, valid_quote_count=7),
            self._industry_row("881112.TI", "钢铁", daily=-0.25, amount=3_460_000_000.0, decliner=54.55, valid_quote_count=44),
            self._industry_row("881125.TI", "汽车整车", daily=-0.29, amount=6_790_000_000.0, decliner=43.48, valid_quote_count=23),
            self._industry_row("884156.TI", "机场", daily=-0.30, amount=310_000_000.0, decliner=40.0, valid_quote_count=5),
            self._industry_row("881170.TI", "小金属", daily=-0.35, amount=11_230_000_000.0, decliner=63.33, valid_quote_count=30, status="weakening"),
            self._industry_row("881174.TI", "厨卫电器", daily=-0.36, amount=830_000_000.0, decliner=66.67, valid_quote_count=9),
            self._industry_row("881151.TI", "机场航运", daily=-0.40, amount=1_720_000_000.0, decliner=53.85, valid_quote_count=13),
            self._industry_row("884147.TI", "水电", daily=-0.40, amount=2_950_000_000.0, decliner=36.36, valid_quote_count=11),
            self._industry_row("884014.TI", "煤炭开采", daily=-0.41, amount=4_680_000_000.0, decliner=48.28, valid_quote_count=29),
            self._industry_row("884146.TI", "火电", daily=-0.42, amount=3_330_000_000.0, decliner=35.48, valid_quote_count=31),
        ]
        self.assertEqual(len(rows_38), 38)
        ind_pl = self._industry_payload(now_1120, rows_38, benchmark_change_pct=-2.44, market_decliner_pct=83.88)
        con_pl = self._surge_payload(now_1120, [])

        fa_db = self.root / "replay_1230.db"
        conn = _create_finagent_db(fa_db, wal_mode=True)
        ts_overnight = (now_1120 - dt.timedelta(hours=14)).isoformat()
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'r1', 'policy_watch', 'P', ?, ?, ?)",
            (ts_overnight, ts_overnight, json.dumps({"text": "2027新能源车国补红头文件发布，动力电池与电解液迎来景气拐点"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'r2', 'metal_watch', 'M', ?, ?, ?)",
            (ts_overnight, ts_overnight, json.dumps({"text": "新一轮稀土配额减产通知发布，氧化镨钕价格上行"})),
        )
        conn.execute(
            "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
            "VALUES ('x', 'r3', 'metal_watch_2', 'M2', ?, ?, ?)",
            (ts_overnight, ts_overnight, json.dumps({"text": "稀土永磁下游招标升温"})),
        )
        fresh_1230 = (now_1120 - dt.timedelta(minutes=5)).isoformat()
        conn.execute(
            "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')",
            (fresh_1230, fresh_1230),
        )
        conn.commit()
        try:
            st_dir = self.root / "st_replay_1230"
            rc1, res1 = ris.run_precheck(
                now=now_1120, trade_date=trade_date, state_dir=st_dir, runtime_dir=rt_dir,
                finagent_db=fa_db, skip_positions=True, skip_market_light=True, skip_finagent=False,
                concept_rotation_fetcher=lambda _b, _t: con_pl,
                industry_rotation_fetcher=lambda _b, _t: ind_pl,
            )
            self.assertEqual(rc1, 0)
            self.assertEqual(res1["enqueued_count"], 1)
            _, ev1 = ris.claim_event(now=now_1120, state_dir=st_dir)
            assert ev1 is not None
            pl1 = ev1["payload"]
            self.assertEqual(pl1["trigger_channel"], "counter_trend_alpha")
            self.assertEqual(pl1["universe"], "industry")
            self.assertEqual(pl1["code"], "884310.TI")
            self.assertEqual(pl1["name"], "电池化学品")
            self.assertAlmostEqual(pl1["alpha_pct"], 5.64, places=2)
            self.assertEqual(pl1["catalyst_gate"], "finagent_24h_matched")
            self.assertTrue(pl1["red_light_guard"])
            self.assertEqual(pl1["guard_note"], "红灯防守期·仅作观察池锚定，禁追高开仓")
            ris.ack_event(event_id=ev1["event_id"], status="delivered", now=now_1120, state_dir=st_dir)

            # With 884310.TI cooled & global 45m expired (in afternoon 13:10 -> wait, use 54.1yi < 80yi, so test directly via eval with 11:20 & 884310.TI cooled).
            evs2, _e2, _d2 = self._orig_eval_surge(
                trade_date=trade_date,
                now=now_1120,
                deadline=time.monotonic() + 5.0,
                in_avoidance=False,
                sector_heatmap_url=None,
                concept_rotation_fetcher=lambda _b, _t: con_pl,
                industry_rotation_fetcher=lambda _b, _t: ind_pl,
                finagent_db=fa_db,
                cooldowns={"sector_surge:884310.TI": (now_1120 + dt.timedelta(hours=2)).isoformat()},
                market_light="red",
            )
            self.assertEqual(len(evs2), 1)
            self.assertEqual(evs2[0]["payload"]["code"], "884215.TI")
            self.assertEqual(evs2[0]["payload"]["name"], "稀土")
            self.assertEqual(evs2[0]["payload"]["catalyst_gate"], "finagent_24h_matched")

            # With both 884310.TI and 884215.TI cooled, zero false positives from banks/insurance/dining/agri/mini industries!
            evs3, _e3, _d3 = self._orig_eval_surge(
                trade_date=trade_date,
                now=now_1120,
                deadline=time.monotonic() + 5.0,
                in_avoidance=False,
                sector_heatmap_url=None,
                concept_rotation_fetcher=lambda _b, _t: con_pl,
                industry_rotation_fetcher=lambda _b, _t: ind_pl,
                finagent_db=fa_db,
                cooldowns={
                    "sector_surge:884310.TI": (now_1120 + dt.timedelta(hours=2)).isoformat(),
                    "sector_surge:884215.TI": (now_1120 + dt.timedelta(hours=2)).isoformat(),
                },
                market_light="red",
            )
            self.assertEqual(evs3, [])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
