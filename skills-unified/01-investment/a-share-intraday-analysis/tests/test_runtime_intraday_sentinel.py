"""Offline unit tests for runtime_intraday_sentinel.py (pure synthetic data).

Covers all 7 anti-intuition hard red-lights plus event-2 fallback/state-transitions,
event-3 generic-sector blocklist / theme multi-author / hard-catalyst / source_ledger
red-flag / finagent_offline cap, 4-slot avoidance windows, single-stock condition
merging, limit-down cooldown upgrade, and CLI end-to-end flows.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_intraday_sentinel as ris  # noqa: E402
import runtime_private_holdings as rph  # noqa: E402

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

    def tearDown(self) -> None:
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
            {"code": "688001", "thscode": "688001.SH", "exchange": "SH", "name": "合成科创", "quantity": 100, "cost": 30.0, "price": 32.0},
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
            "000001.SZ": {"ma10": 13.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 12.6},
        })
        held = _make_holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板", "quantity": 100, "cost": 12.0, "price": 12.6},
        ])
        quotes = {
            "000001.SZ": {"name": "合成主板", "cur": 12.0, "prev": 12.6, "open": 12.5, "high": 12.5, "low": 11.95, "pct": -4.76, "turn": 2.0, "limit_up_price": 13.86, "limit_down_price": 11.34},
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

    def test_daily_quota_cap_4_ttl_expiry_hard_catalyst_verb_and_state_chain_sync(self) -> None:
        # 1) Regular daily quota cap = 4; 5th regular stock is suppressed while limit_down still passes
        codes = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ"]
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
        self.assertEqual(res["enqueued_count"], 4)
        for _ in range(4):
            _, ev = ris.claim_event(now=t0, state_dir=self.state_dir)
            assert ev is not None
            ris.ack_event(event_id=ev["event_id"], status="delivered", now=t0, state_dir=self.state_dir)

        # 5th regular stock blocked by quota=4; but if 5th hits real limit_down, emergency passes!
        quotes["000005.SZ"]["cur"] = 10.8
        quotes["000005.SZ"]["pct"] = -10.0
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


if __name__ == "__main__":
    unittest.main()
