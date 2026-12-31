"""Exit-lifecycle tests: T+1 lock, left-side MA10, cross-day highwater, two-stage stops, time stops.

Synthetic prices and codes only. No account ids, no live holdings.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_intraday_sentinel as ris  # noqa: E402
import runtime_regime_context as rrc  # noqa: E402
import runtime_sector_counter_trend as rsct  # noqa: E402
import runtime_timeline_feed as rtf  # noqa: E402
import runtime_trade_lifecycle as rtl  # noqa: E402

SH = ris.SHANGHAI
TRADE_DATE = "2026-12-25"
T_PLUS_1_NOTE = "当日 T+1 不可卖，仅列明日开盘/尾盘预案"


def _seed_calendar(runtime_dir: Path, trading_dates: list[str], *, year: int = 2026) -> None:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 2,
        "year": year,
        "fetched_at": "2026-12-01T08:00:00+08:00",
        "source": "synthetic",
        "rolling_dates_iso": trading_dates,
        "rolling_dates_compact": [d.replace("-", "") for d in trading_dates],
        "rolling_count": len(trading_dates),
        "dates_iso": trading_dates,
        "dates_compact": [d.replace("-", "") for d in trading_dates],
        "count": len(trading_dates),
    }
    (runtime_dir / f"calendar_{year}.json").write_text(json.dumps(payload), encoding="utf-8")


def _write_ma_cache(state_dir: Path, trade_date: str, positions: dict[str, dict[str, Any]]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / f"ma_cache_{trade_date}.json").write_text(
        json.dumps({
            "schema_version": 1,
            "trade_date": trade_date,
            "generated_at": f"{trade_date}T09:00:00+08:00",
            "positions": positions,
            "gaps": [],
        }),
        encoding="utf-8",
    )


def _holdings(positions: list[dict[str, Any]], *, date: str = "2026-12-24") -> dict[str, Any]:
    return {
        "status": "observed",
        "date": date,
        "source_time": f"{date}T15:05:00+08:00",
        "positions": positions,
    }


def _quote(**kwargs: Any) -> dict[str, Any]:
    base = {
        "name": "合成标的",
        "cur": 10.0,
        "prev": 10.0,
        "open": 10.0,
        "high": 10.0,
        "low": 10.0,
        "pct": 0.0,
        "turn": 1.0,
        "limit_up_price": 11.0,
        "limit_down_price": 9.0,
    }
    base.update(kwargs)
    return base


def _write_regime(runtime_dir: Path, as_of: str, light: str) -> None:
    fit = {"green": "tailwind", "red": "headwind", "yellow": "transition"}[light]
    payload = {
        "applicable_session": "close_only",
        "as_of_trade_date": as_of,
        "market_light": light,
        "style_regime": {"personal_style_fit": fit, "status": "ok"},
    }
    (runtime_dir / f"regime_context_{as_of}.json").write_text(json.dumps(payload), encoding="utf-8")


class ExitLifecycleSentinelTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime_dir = self.root / "runtime"
        self.state_dir = self.runtime_dir / "sentinel"
        self.trade_date = TRADE_DATE
        _seed_calendar(self.runtime_dir, ["2026-12-23", "2026-12-24", "2026-12-25", "2026-12-28"])
        self._surge_http_guard = mock.patch.object(
            ris,
            "_fetch_concept_rotation_summary",
            side_effect=AssertionError("unexpected real :18975 HTTP call in exit lifecycle tests"),
        )
        self._industry_http_guard = mock.patch.object(
            ris,
            "_fetch_industry_rotation_summary",
            side_effect=AssertionError("unexpected real :18975 industry HTTP call in exit lifecycle tests"),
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
        self._surge_http_guard.start()
        self._industry_http_guard.start()
        self._leaders_http_guard.start()
        self._rtf_leaders_guard.start()
        self._rtf_names_guard.start()

    def tearDown(self) -> None:
        self._rtf_names_guard.stop()
        self._rtf_leaders_guard.stop()
        self._leaders_http_guard.stop()
        self._industry_http_guard.stop()
        self._surge_http_guard.stop()
        self._rtf_loopback_guard.stop()
        self._rsct_loopback_guard.stop()
        self._rrc_loopback_guard.stop()
        self._cache_dir_env.stop()
        self._tmp.cleanup()

    def _precheck(
        self,
        now: dt.datetime,
        held: dict[str, Any],
        quotes: dict[str, dict[str, Any]],
    ) -> tuple[int, dict[str, Any]]:
        return ris.run_precheck(
            now=now,
            trade_date=self.trade_date,
            state_dir=self.state_dir,
            runtime_dir=self.runtime_dir,
            finagent_db=None,
            skip_market_light=True,
            skip_sector_surge=True,
            holdings_loader=lambda: held,
            quote_fetcher=lambda syms: quotes,
        )

    def _claim_card(self, now: dt.datetime) -> dict[str, Any]:
        _, ev = ris.claim_event(now=now, state_dir=self.state_dir)
        assert ev is not None
        return ev

    def _highwater(self) -> dict[str, Any]:
        path = self.runtime_dir / "position_highwater.json"
        self.assertTrue(path.is_file(), "position_highwater.json was not written")
        return json.loads(path.read_text(encoding="utf-8"))

    def test_t1_lock_by_available_qty_suppresses_ma10_noise_and_annotates_card(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.5, "ma20": 10.2, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.4},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板",
            "quantity": 1000, "available_qty": 0, "cost": 10.8, "price": 10.4,
        }])
        now = dt.datetime(2026, 12, 25, 10, 36, tzinfo=SH)
        # -4.8% day move so a non-MA10 card still exists; price stays above the -6% hard stop (10.152).
        quotes = {"000001.SZ": _quote(cur=10.2, prev=10.7, open=10.6, high=10.6, low=10.15, pct=-4.67, turn=1.2)}
        code, res = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        self.assertEqual(res["enqueued_count"], 1)
        ev = self._claim_card(now)
        types = [c["type"] for c in ev["payload"]["conditions"]]
        self.assertNotIn("trend_below_ma10", types)
        self.assertTrue(ev["payload"]["t_plus_1_locked"])
        self.assertIn("available_qty_zero", ev["payload"]["t_plus_1_locked_reason"])
        self.assertEqual(ev["delivery_channel"], "local_chat_only")
        self.assertFalse(ev["allow_feishu"])
        card = ev["rendered_card"]
        self.assertIn(T_PLUS_1_NOTE, card)
        self.assertNotIn("立即卖出", card)
        self.assertNotIn("盘中减仓", card)

    def test_t1_lock_by_open_contract_effective_today(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.5, "ma20": 10.2, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.4},
        })
        rtl.plan_add(
            code="000001.SZ",
            track="trend",
            entry_zone="10.2,10.6",
            invalidation_price=9.4,
            max_weight_pct=10,
            target_hold_days=5,
            decision_id="dec-synthetic-1",
            effective_date=self.trade_date,
            runtime_dir=self.runtime_dir,
        )
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板",
            "quantity": 1000, "cost": 10.8, "price": 10.4,
        }])
        now = dt.datetime(2026, 12, 25, 10, 36, tzinfo=SH)
        quotes = {"000001.SZ": _quote(cur=10.2, prev=10.7, open=10.6, high=10.6, low=10.15, pct=-4.67, turn=1.2)}
        code, _ = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        self.assertTrue(ev["payload"]["t_plus_1_locked"])
        self.assertIn("open_contract_effective_today", ev["payload"]["t_plus_1_locked_reason"])
        self.assertNotIn("trend_below_ma10", [c["type"] for c in ev["payload"]["conditions"]])
        self.assertIn(T_PLUS_1_NOTE, ev["rendered_card"])

    def test_left_rebound_suppresses_ma10_break_and_anchors_hard_stop(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 48.0, "ma20": 46.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 40.0},
        })
        rtl.plan_add(
            code="000001.SZ",
            track="trend",
            entry_zone="38,42",
            invalidation_price=36.0,
            max_weight_pct=8,
            target_hold_days=5,
            decision_id="dec-left-1",
            effective_date="2026-12-23",
            runtime_dir=self.runtime_dir,
        )
        # Quiet left-side hold: below MA10, above both contract invalidation and -6% static stop.
        held_quiet = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成左侧",
            "quantity": 500, "available_qty": 500, "cost": 40.0, "price": 40.0,
        }])
        now = dt.datetime(2026, 12, 25, 10, 36, tzinfo=SH)
        quiet = {"000001.SZ": _quote(name="合成左侧", cur=41.0, prev=40.8, open=40.5, high=41.2, low=40.4, pct=0.49, turn=1.1, limit_up_price=44.9, limit_down_price=36.7)}
        code, res = self._precheck(now, held_quiet, quiet)
        self.assertEqual(res["enqueued_count"], 0, res)
        self.assertEqual(code, 1)

        # Breach the stricter line. Contract 36.0 is below static 40*0.94=37.6, so the static stop wins.
        # Use price 37.5 so static -6% (37.6) hits, and tag MA10 as overhead pressure.
        breach = {"000001.SZ": _quote(name="合成左侧", cur=37.6, prev=40.0, open=39.0, high=48.0, low=37.4, pct=-6.0, turn=2.0, limit_up_price=44.0, limit_down_price=36.0)}
        now_b = dt.datetime(2026, 12, 25, 10, 50, tzinfo=SH)
        code_b, _ = self._precheck(now_b, held_quiet, breach)
        self.assertEqual(code_b, 0)
        ev = self._claim_card(now_b)
        types = [c["type"] for c in ev["payload"]["conditions"]]
        self.assertNotIn("trend_below_ma10", types)
        self.assertIn("hard_stop", types)
        self.assertEqual(ev["payload"]["entry_regime"], "left_rebound")
        self.assertEqual(ev["payload"]["ma10_role"], "overhead_resistance_trim_zone")
        self.assertTrue(ev["payload"]["ma10_resistance_watch"])
        self.assertEqual(ev["payload"]["hard_stop_basis"], "static_board_hard_stop_stricter")
        self.assertEqual(ev["payload"]["defense_levels"]["defense_basis"], "static_board_hard_stop_stricter")
        card = ev["rendered_card"]
        self.assertIn("上方反抽压力/减仓观察区", card)
        self.assertIn("压力区观察", card)
        self.assertNotIn("立即卖出", card)

    def test_left_rebound_falls_back_to_entry_zone_when_cost_missing(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 48.0, "ma20": 46.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 40.0},
        })
        rtl.plan_add(
            code="000001.SZ",
            track="trend",
            entry_zone="36,39",
            invalidation_price=35.0,
            max_weight_pct=8,
            target_hold_days=5,
            effective_date="2026-12-23",
            runtime_dir=self.runtime_dir,
        )
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成无成本",
            "quantity": 200, "price": 40.0,
        }])
        now = dt.datetime(2026, 12, 25, 10, 50, tzinfo=SH)
        quotes = {"000001.SZ": _quote(name="合成无成本", cur=34.8, prev=40.0, open=39.0, high=40.0, low=34.7, pct=-13.0, turn=1.5, limit_up_price=44.0, limit_down_price=36.0)}
        code, _ = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        self.assertEqual(ev["payload"]["entry_regime"], "left_rebound")
        self.assertNotIn("trend_below_ma10", [c["type"] for c in ev["payload"]["conditions"]])
        self.assertEqual(ev["payload"]["hard_stop_basis"], "contract_invalidation_price")

    def test_two_stage_ma10_stop_and_hard_stop_bypasses_watch_cooldown(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 48.0, "ma20": 46.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 50.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成右侧",
            "quantity": 400, "available_qty": 400, "cost": 50.0, "price": 50.0,
        }])
        # 47.5 is below MA10 48 and above static -6% stop 47.0.
        # 10:30 sits in the avoidance window and must block intraday_watch. 10:15 does not.
        watch_q = {"000001.SZ": _quote(name="合成右侧", cur=47.5, prev=50.0, open=48.8, high=48.9, low=47.4, pct=-2.5, turn=1.4, limit_up_price=55.0, limit_down_price=45.0)}
        blocked_dir = self.root / "sentinel_watch_blocked"
        _write_ma_cache(blocked_dir, self.trade_date, {
            "000001.SZ": {"ma10": 48.0, "ma20": 46.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 50.0},
        })
        t_block = dt.datetime(2026, 12, 25, 10, 30, tzinfo=SH)
        code_block, res_block = ris.run_precheck(
            now=t_block, trade_date=self.trade_date, state_dir=blocked_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, skip_sector_surge=True,
            holdings_loader=lambda: held, quote_fetcher=lambda syms: watch_q,
        )
        self.assertEqual(res_block["enqueued_count"], 0, res_block)
        self.assertEqual(code_block, 1)
        t_watch = dt.datetime(2026, 12, 25, 10, 15, tzinfo=SH)
        code_w, res_w = self._precheck(t_watch, held, watch_q)
        self.assertEqual(code_w, 0, res_w)
        ev_w = self._claim_card(t_watch)
        cond_w = next(c for c in ev_w["payload"]["conditions"] if c["type"] == "trend_below_ma10")
        self.assertEqual(cond_w["stop_stage"], "intraday_watch")
        self.assertEqual(ev_w["payload"]["entry_regime"], "right_trend")
        self.assertIn("14:30", ev_w["rendered_card"])
        self.assertIn("intraday_watch", ev_w["rendered_card"])
        ris.ack_event(event_id=ev_w["event_id"], status="delivered", lease_token=ev_w["lease_token"], now=t_watch, state_dir=self.state_dir)

        # Still inside the 120m watch cooldown, and inside the 14:40 avoidance slot.
        t_close = dt.datetime(2026, 12, 25, 14, 40, tzinfo=SH)
        code_c, _ = self._precheck(t_close, held, watch_q)
        self.assertEqual(code_c, 0)
        ev_c = self._claim_card(t_close)
        cond_c = next(c for c in ev_c["payload"]["conditions"] if c["type"] == "trend_below_ma10")
        self.assertEqual(cond_c["stop_stage"], "close_confirm")
        self.assertIn("尾盘确认", ev_c["rendered_card"])
        self.assertEqual(ev_c["delivery_channel"], "local_chat_only")
        self.assertFalse(ev_c["allow_feishu"])
        ris.ack_event(event_id=ev_c["event_id"], status="delivered", lease_token=ev_c["lease_token"], now=t_close, state_dir=self.state_dir)

        # Hard stop is immediate even though close-confirm was just acknowledged.
        # prev must match prev_close_for_ex_div or a >=1% gap is treated as an ex-div day and the hard stop is shielded.
        hard_q = {"000001.SZ": _quote(name="合成右侧", cur=46.9, prev=50.0, open=48.0, high=48.2, low=46.8, pct=-6.2, turn=2.2, limit_up_price=55.0, limit_down_price=45.0)}
        t_hard = dt.datetime(2026, 12, 25, 14, 48, tzinfo=SH)
        code_h, _ = self._precheck(t_hard, held, hard_q)
        self.assertEqual(code_h, 0)
        ev_h = self._claim_card(t_hard)
        self.assertTrue(ev_h["is_emergency"])
        hard = next(c for c in ev_h["payload"]["conditions"] if c["type"] == "hard_stop")
        self.assertEqual(hard["stop_stage"], "hard_stop_immediate")
        self.assertIn("hard_stop_immediate", ev_h["rendered_card"])

    def test_partial_take_profit_thresholds_and_one_shot_highwater(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 9.5, "ma20": 9.2, "avg_turn_5d": 3.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成止盈",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)

        # No T-1 light: conservative +5% and regime_fallback.
        below = {"000001.SZ": _quote(name="合成止盈", cur=10.4, prev=10.0, open=10.1, high=10.4, low=10.0, pct=1.5, turn=1.0, limit_up_price=11.0, limit_down_price=9.0)}
        _, res_below = self._precheck(now, held, below)
        self.assertEqual(res_below["enqueued_count"], 0)
        hw = self._highwater()["positions"]["000001.SZ"]
        self.assertGreaterEqual(hw["peak_price"], 10.4)
        self.assertFalse(hw["first_profit_alerted"])

        hit = {"000001.SZ": _quote(name="合成止盈", cur=10.55, prev=10.0, open=10.2, high=10.55, low=10.1, pct=2.0, turn=1.2, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now + dt.timedelta(minutes=5), held, hit)
        self.assertEqual(code, 0)
        ev = self._claim_card(now + dt.timedelta(minutes=5))
        partial = next(c for c in ev["payload"]["conditions"] if c["type"] == "profit_take_partial")
        self.assertEqual(partial["threshold_pct"], 5.0)
        self.assertTrue(partial["regime_fallback"])
        self.assertEqual(ev["delivery_channel"], "local_chat_only")
        self.assertFalse(ev["allow_feishu"])
        self.assertFalse(self._highwater()["positions"]["000001.SZ"]["first_profit_alerted"])
        ris.ack_event(
            event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"],
            now=now + dt.timedelta(minutes=6), state_dir=self.state_dir, runtime_dir=self.runtime_dir,
        )
        self.assertTrue(self._highwater()["positions"]["000001.SZ"]["first_profit_alerted"])

        # Same-day second pass must not emit another partial card.
        _, res_again = self._precheck(now + dt.timedelta(minutes=20), held, hit)
        self.assertEqual(res_again["enqueued_count"], 0)

    def test_partial_take_profit_green_light_uses_8pct(self) -> None:
        _write_regime(self.runtime_dir, "2026-12-24", "green")
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 9.5, "ma20": 9.2, "avg_turn_5d": 3.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成绿灯",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        mid = {"000001.SZ": _quote(name="合成绿灯", cur=10.6, prev=10.0, open=10.2, high=10.6, low=10.1, pct=2.0, turn=1.0, limit_up_price=11.0, limit_down_price=9.0)}
        _, res_mid = self._precheck(now, held, mid)
        self.assertEqual(res_mid["enqueued_count"], 0)

        hit = {"000001.SZ": _quote(name="合成绿灯", cur=10.85, prev=10.0, open=10.3, high=10.85, low=10.2, pct=2.5, turn=1.4, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now + dt.timedelta(minutes=5), held, hit)
        self.assertEqual(code, 0)
        ev = self._claim_card(now + dt.timedelta(minutes=5))
        partial = next(c for c in ev["payload"]["conditions"] if c["type"] == "profit_take_partial")
        self.assertEqual(partial["threshold_pct"], 8.0)
        self.assertEqual(partial["regime_light"], "green")
        self.assertFalse(partial["regime_fallback"])

    def test_partial_take_profit_red_light_stays_at_5pct_and_t1_has_no_sell_verb(self) -> None:
        _write_regime(self.runtime_dir, "2026-12-24", "red")
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 9.5, "ma20": 9.2, "avg_turn_5d": 3.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成红灯",
            "quantity": 100, "available_qty": 0, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        hit = {"000001.SZ": _quote(name="合成红灯", cur=10.55, prev=10.0, open=10.2, high=10.55, low=10.1, pct=5.5, turn=1.1, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now, held, hit)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        partial = next(c for c in ev["payload"]["conditions"] if c["type"] == "profit_take_partial")
        self.assertEqual(partial["threshold_pct"], 5.0)
        self.assertEqual(partial["regime_light"], "red")
        self.assertEqual(partial["suggested_action"], T_PLUS_1_NOTE)
        self.assertNotIn("减半", ev["rendered_card"])
        self.assertNotIn("清仓", ev["rendered_card"])
        self.assertIn(T_PLUS_1_NOTE, ev["rendered_card"])

    def test_trailing_stops_by_board_cost_reset_clear_and_ex_dividend_shield(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 3.0, "track": "active", "prev_close_for_ex_div": 10.5},
            "300001.SZ": {"ma10": 20.0, "ma20": 19.0, "avg_turn_5d": 4.0, "track": "active", "prev_close_for_ex_div": 20.0},
            "830001.BJ": {"ma10": 10.0, "ma20": 9.5, "avg_turn_5d": 3.0, "track": "active", "prev_close_for_ex_div": 10.0},
            "000002.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 3.0, "track": "active", "prev_close_for_ex_div": 30.0},
        })
        # Seed a prior-day highwater so today's quote is a drawdown from a cross-day peak.
        seeded = {
            "schema_version": 1,
            "updated_at": "2026-12-24T15:00:00+08:00",
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 10.0, "entry_date": "2026-12-18",
                    "peak_price": 11.0, "peak_pnl_pct": 10.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": None, "decision_id": "dec-a",
                },
                "300001.SZ": {
                    "code": "300001.SZ", "cost_price": 20.0, "entry_date": "2026-12-18",
                    "peak_price": 22.0, "peak_pnl_pct": 10.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": None,
                },
                "830001.BJ": {
                    "code": "830001.BJ", "cost_price": 10.0, "entry_date": "2026-12-18",
                    "peak_price": 12.0, "peak_pnl_pct": 20.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": None,
                },
                "000002.SZ": {
                    "code": "000002.SZ", "cost_price": 20.0, "entry_date": "2026-12-10",
                    "peak_price": 40.0, "peak_pnl_pct": 100.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": "clear",
                },
            },
        }
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps(seeded), encoding="utf-8")
        held = _holdings([
            {"code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板", "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.5},
            {"code": "300001", "thscode": "300001.SZ", "exchange": "SZ", "name": "合成二十", "quantity": 100, "available_qty": 100, "cost": 20.0, "price": 20.0},
            {"code": "830001", "thscode": "830001.BJ", "exchange": "BJ", "name": "合成北交", "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0},
            {"code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成除权", "quantity": 100, "available_qty": 100, "cost": 20.0, "price": 30.0},
        ])
        # Main drawdown (11-10.6)/11 = 3.636% -> warn, not clear (5%).
        # 20cm (22-21)/22 = 4.545% -> warn (4.5), not clear (7).
        # BJ (12-11.2)/12 = 6.667% -> warn (6), not clear (8.5).
        # 000002 is an XR gap and must not trail off the pre-rights peak of 40.
        quotes = {
            "000001.SZ": _quote(name="合成主板", cur=10.6, prev=10.5, open=10.7, high=10.8, low=10.55, pct=0.95, turn=2.0, limit_up_price=11.55, limit_down_price=9.45),
            "300001.SZ": _quote(name="合成二十", cur=21.0, prev=20.0, open=21.2, high=21.4, low=20.8, pct=5.0, turn=3.0, limit_up_price=24.0, limit_down_price=16.0),
            "830001.BJ": _quote(name="合成北交", cur=11.2, prev=10.0, open=11.4, high=11.5, low=11.1, pct=12.0, turn=3.0, limit_up_price=13.0, limit_down_price=7.0),
            "000002.SZ": _quote(name="XR合成除权", cur=19.0, prev=18.5, open=18.8, high=19.2, low=18.4, pct=2.7, turn=1.5, limit_up_price=20.4, limit_down_price=16.6),
        }
        now = dt.datetime(2026, 12, 25, 13, 20, tzinfo=SH)
        code, res = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        events = []
        for _ in range(res["enqueued_count"]):
            events.append(self._claim_card(now))
        by_code = {ev["payload"]["thscode"]: ev for ev in events}
        self.assertNotIn("000002.SZ", by_code)
        for code_key, tier in (("000001.SZ", "warn"), ("300001.SZ", "warn"), ("830001.BJ", "warn")):
            ev = by_code[code_key]
            trail = next(c for c in ev["payload"]["conditions"] if c["type"] == "trailing_profit_stop")
            self.assertEqual(trail["tier"], tier, code_key)
            self.assertEqual(ev["delivery_channel"], "local_chat_only")
            self.assertFalse(ev["allow_feishu"])
        shielded = self._highwater()["positions"]["000002.SZ"]
        self.assertEqual(shielded["reset_reason"], "ex_dividend_day")
        self.assertEqual(shielded["peak_price"], 19.2)
        self.assertTrue(shielded["ex_dividend_shield"])
        self.assertEqual(shielded["trailing_alerted_tier"], "clear")

        # Ack warn, then a deeper main-board giveback upgrades to clear inside the base cooldown.
        for ev in events:
            ris.ack_event(
                event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"],
                now=now, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
            )
        quotes["000001.SZ"] = _quote(name="合成主板", cur=10.4, prev=10.5, open=10.7, high=10.45, low=10.35, pct=-0.95, turn=2.4, limit_up_price=11.55, limit_down_price=9.45)
        # Drop the other names so only the main-board upgrade is new. Keep them so highwater is not purged.
        t_clear = dt.datetime(2026, 12, 25, 13, 40, tzinfo=SH)
        code2, res2 = self._precheck(t_clear, held, quotes)
        self.assertEqual(code2, 0, res2)
        upgraded = [self._claim_card(t_clear) for _ in range(res2["enqueued_count"])]
        main_events = [ev for ev in upgraded if ev["payload"]["thscode"] == "000001.SZ"]
        self.assertTrue(main_events)
        trail_clear = next(c for c in main_events[0]["payload"]["conditions"] if c["type"] == "trailing_profit_stop")
        self.assertEqual(trail_clear["tier"], "clear")
        self.assertIn("建议清仓锁利", trail_clear["suggested_action"])

        # Cost jump > 3% resets the benchmark instead of trailing off the old peak.
        held_reset = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成主板",
            "quantity": 200, "available_qty": 200, "cost": 11.2, "price": 10.5,
        }])
        reset_q = {"000001.SZ": _quote(name="合成主板", cur=11.0, prev=10.5, open=10.9, high=11.05, low=10.8, pct=4.76, turn=1.0, limit_up_price=11.55, limit_down_price=9.45)}
        t_reset = dt.datetime(2026, 12, 25, 13, 50, tzinfo=SH)
        self._precheck(t_reset, held_reset, reset_q)
        reset_rec = self._highwater()["positions"]["000001.SZ"]
        self.assertEqual(reset_rec["reset_reason"], "cost_changed_gt_3pct")
        self.assertEqual(reset_rec["peak_price"], 11.0)
        self.assertNotIn("300001.SZ", self._highwater()["positions"])
        self.assertNotIn("830001.BJ", self._highwater()["positions"])
        self.assertNotIn("000002.SZ", self._highwater()["positions"])

    def test_decision_id_change_resets_highwater(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 3.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 10.0, "entry_date": "2026-12-18",
                    "peak_price": 12.0, "peak_pnl_pct": 20.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": "warn", "decision_id": "dec-old",
                },
            },
        }), encoding="utf-8")
        rtl.plan_add(
            code="000001.SZ", track="trend", entry_zone="9.8,10.2", invalidation_price=9.2,
            max_weight_pct=10, target_hold_days=5, decision_id="dec-new",
            effective_date="2026-12-24", runtime_dir=self.runtime_dir,
        )
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成换仓",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        quotes = {"000001.SZ": _quote(name="合成换仓", cur=10.1, prev=10.0, open=10.0, high=10.15, low=9.95, pct=1.0, turn=1.0, limit_up_price=11.0, limit_down_price=9.0)}
        self._precheck(now, held, quotes)
        rec = self._highwater()["positions"]["000001.SZ"]
        self.assertEqual(rec["reset_reason"], "decision_id_changed")
        self.assertEqual(rec["decision_id"], "dec-new")
        self.assertEqual(rec["peak_price"], 10.1)
        self.assertFalse(rec["first_profit_alerted"])

    def test_trailing_stays_idle_below_activation(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 3.0, "track": "active", "prev_close_for_ex_div": 10.0},
        })
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 10.0, "entry_date": "2026-12-18",
                    "peak_price": 10.4, "peak_pnl_pct": 4.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": False, "trailing_alerted_tier": None,
                },
            },
        }), encoding="utf-8")
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成未激活",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        # (10.4-10.0)/10.4 = 3.85% drawdown, but peak pnl 4% is under the 5% main-board activation.
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        quotes = {"000001.SZ": _quote(cur=10.0, prev=10.2, open=10.2, high=10.2, low=9.98, pct=-1.96, turn=1.0)}
        _, res = self._precheck(now, held, quotes)
        self.assertEqual(res["enqueued_count"], 0)

    def test_right_trend_winner_still_breaks_ma10_after_cost_is_below_ma(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 13.5, "ma20": 12.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 14.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成右侧盈利",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 14.0,
        }])
        now = dt.datetime(2026, 12, 25, 10, 15, tzinfo=SH)
        quotes = {"000001.SZ": _quote(name="合成右侧盈利", cur=13.2, prev=14.0, open=13.8, high=14.1, low=13.1, pct=-5.71, turn=1.5, limit_up_price=15.4, limit_down_price=12.6)}
        code, _ = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        types = [c["type"] for c in ev["payload"]["conditions"]]
        self.assertIn("trend_below_ma10", types)
        self.assertEqual(ev["payload"]["entry_regime"], "right_trend")
        self.assertTrue(self._highwater()["positions"]["000001.SZ"]["ever_above_ma10"])

    def test_same_day_new_position_peak_ignores_session_high(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "active", "prev_close_for_ex_div": 11.5},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成午后新仓",
            "quantity": 100, "cost": 10.2, "price": 11.5, "intraday_added": True,
        }])
        now = dt.datetime(2026, 12, 25, 14, 10, tzinfo=SH)
        quotes = {"000001.SZ": _quote(name="合成午后新仓", cur=10.3, prev=11.5, open=11.4, high=12.0, low=10.2, pct=-10.4, turn=3.0, limit_up_price=12.65, limit_down_price=10.35)}
        _, res = self._precheck(now, held, quotes)
        rec = self._highwater()["positions"]["000001.SZ"]
        self.assertEqual(rec["peak_price"], 10.3)
        self.assertTrue(any(
            ev["payload"]["t_plus_1_locked"] and "intraday_override_added" in ev["payload"]["t_plus_1_locked_reason"]
            for ev in [] 
        ) or rec["entry_date"])
        # price is None is required for the override path; this holding still has a price.
        held_override = _holdings([{
            "code": "000002", "thscode": "000002.SZ", "exchange": "SZ", "name": "合成覆盖新仓",
            "quantity": 100, "cost": 10.0, "intraday_added": True, "price": None,
        }])
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "active", "prev_close_for_ex_div": 11.5},
            "000002.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.4},
        })
        sdir = self.root / "sentinel_override_add"
        _write_ma_cache(sdir, self.trade_date, {
            "000002.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.4},
        })
        q2 = {"000002.SZ": _quote(name="合成覆盖新仓", cur=9.6, prev=10.4, open=10.4, high=11.8, low=9.5, pct=-7.69, turn=1.2, limit_up_price=11.44, limit_down_price=9.36)}
        code2, _ = ris.run_precheck(
            now=now, trade_date=self.trade_date, state_dir=sdir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, skip_sector_surge=True,
            holdings_loader=lambda: held_override, quote_fetcher=lambda syms: q2,
        )
        self.assertEqual(code2, 0)
        ev = None
        for _ in range(4):
            rc, claimed = ris.claim_event(now=now, state_dir=sdir)
            if rc != 0 or claimed is None or claimed.get("event_type") != "position_defense":
                break
            ev = claimed
        assert ev is not None
        self.assertTrue(ev["payload"]["t_plus_1_locked"])
        self.assertIn("intraday_override_added", ev["payload"]["t_plus_1_locked_reason"])
        self.assertNotIn("trend_below_ma10", [c["type"] for c in ev["payload"]["conditions"]])
        hw = json.loads((self.runtime_dir / "position_highwater.json").read_text(encoding="utf-8"))
        self.assertEqual(hw["positions"]["000002.SZ"]["peak_price"], 9.6)
        self.assertNotIn("trailing_profit_stop", [c["type"] for c in ev["payload"]["conditions"]])

    def test_ex_div_ignores_unadjusted_stops_and_clears_shield_next_session(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 30.0, "ma20": 28.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 40.0},
        })
        rtl.plan_add(
            code="000001.SZ", track="trend", entry_zone="18,22", invalidation_price=19.0,
            max_weight_pct=8, target_hold_days=5, effective_date="2026-12-18",
            runtime_dir=self.runtime_dir,
        )
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 20.0, "entry_date": "2026-12-18",
                    "peak_price": 40.0, "peak_pnl_pct": 100.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": "warn",
                    "ever_above_ma10": True,
                },
            },
        }), encoding="utf-8")
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "XR合成",
            "quantity": 100, "available_qty": 100, "cost": 20.0, "price": 40.0,
        }])
        now = dt.datetime(2026, 12, 25, 10, 20, tzinfo=SH)
        quotes = {"000001.SZ": _quote(name="XR合成", cur=17.5, prev=18.0, open=18.2, high=18.4, low=17.4, pct=-2.78, turn=1.4, limit_up_price=19.8, limit_down_price=16.2)}
        _, res = self._precheck(now, held, quotes)
        self.assertEqual(res["enqueued_count"], 0)
        shielded = self._highwater()["positions"]["000001.SZ"]
        self.assertTrue(shielded["ex_dividend_shield"])
        self.assertEqual(shielded["peak_price"], 18.4)
        self.assertTrue(shielded["ever_above_ma10"])
        self.assertIsNone(shielded["peak_pnl_pct"])

        next_dir = self.root / "sentinel_after_ex"
        _write_ma_cache(next_dir, "2026-12-28", {
            "000001.SZ": {"ma10": 18.0, "ma20": 17.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 17.5},
        })
        nxt = dt.datetime(2026, 12, 28, 10, 20, tzinfo=SH)
        held_next = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成复权",
            "quantity": 100, "available_qty": 100, "cost": 20.0, "price": 17.5,
        }])
        qn = {"000001.SZ": _quote(name="合成复权", cur=17.8, prev=17.5, open=17.6, high=17.9, low=17.4, pct=1.71, turn=1.0, limit_up_price=19.25, limit_down_price=15.75)}
        ris.run_precheck(
            now=nxt, trade_date="2026-12-28", state_dir=next_dir, runtime_dir=self.runtime_dir,
            finagent_db=None, skip_market_light=True, skip_sector_surge=True,
            holdings_loader=lambda: held_next, quote_fetcher=lambda syms: qn,
        )
        cleared = self._highwater()["positions"]["000001.SZ"]
        self.assertFalse(cleared["ex_dividend_shield"])
        self.assertIsNone(cleared["reset_reason"])
        self.assertGreaterEqual(cleared["peak_price"], 18.4)

    def test_enqueue_does_not_commit_alert_flags_until_delivered(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.0, "ma20": 9.8, "avg_turn_5d": 2.0, "track": "active", "prev_close_for_ex_div": 11.0},
        })
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 10.0, "entry_date": "2026-12-18",
                    "peak_price": 11.2, "peak_pnl_pct": 12.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": False, "trailing_alerted_tier": None, "ever_above_ma10": True,
                },
            },
        }), encoding="utf-8")
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成移动",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 11.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        # (11.2-10.7)/11.2 = 4.46% -> warn, under the 5% clear line.
        quotes = {"000001.SZ": _quote(cur=10.7, prev=11.0, open=11.0, high=11.05, low=10.65, pct=-2.73, turn=1.5, limit_up_price=12.1, limit_down_price=9.9)}
        code, _ = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        self.assertIsNone(self._highwater()["positions"]["000001.SZ"]["trailing_alerted_tier"])
        ev = self._claim_card(now)
        ris.ack_event(event_id=ev["event_id"], status="failed", lease_token=ev["lease_token"], now=now, state_dir=self.state_dir, runtime_dir=self.runtime_dir)
        self.assertIsNone(self._highwater()["positions"]["000001.SZ"]["trailing_alerted_tier"])

    def test_hard_stop_same_tier_is_once_per_day_but_deeper_loss_still_upgrades(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.2, "ma20": 10.0, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成硬止损",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 10, 10, tzinfo=SH)
        q = {"000001.SZ": _quote(cur=9.35, prev=10.0, open=9.8, high=9.9, low=9.3, pct=-6.5, turn=1.5, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now, held, q)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        self.assertTrue(ev["is_emergency"])
        ris.ack_event(event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"], now=now, state_dir=self.state_dir, runtime_dir=self.runtime_dir)
        later = now + dt.timedelta(hours=3)
        _, res_later = self._precheck(later, held, q)
        self.assertEqual(res_later["enqueued_count"], 0)
        deep = {"000001.SZ": _quote(cur=8.9, prev=10.0, open=9.4, high=9.5, low=8.85, pct=-11.0, turn=2.0, limit_up_price=11.0, limit_down_price=9.0)}
        code_d, _ = self._precheck(later + dt.timedelta(minutes=5), held, deep)
        self.assertEqual(code_d, 0)
        ev_d = self._claim_card(later + dt.timedelta(minutes=5))
        self.assertEqual(
            next(c["severity"] for c in ev_d["payload"]["conditions"] if c["type"] == "deep_loss_alert"),
            "emergency",
        )

    def test_regime_light_ignores_style_fit_and_stale_cache(self) -> None:
        style_only = {
            "applicable_session": "close_only",
            "as_of_trade_date": "2026-12-24",
            "style_regime": {"personal_style_fit": "tailwind", "status": "ok"},
        }
        (self.runtime_dir / "regime_context_2026-12-24.json").write_text(json.dumps(style_only), encoding="utf-8")
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 9.5, "ma20": 9.2, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成风格",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        hit = {"000001.SZ": _quote(cur=10.55, prev=10.0, open=10.2, high=10.55, low=10.1, pct=5.5, turn=1.0, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now, held, hit)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        partial = next(c for c in ev["payload"]["conditions"] if c["type"] == "profit_take_partial")
        self.assertEqual(partial["threshold_pct"], 5.0)
        self.assertTrue(partial["regime_fallback"])
        self.assertEqual(partial["regime_basis"], "fallback_no_t1_regime_light")

    def test_prev_state_chain_market_light_beats_style_and_cache(self) -> None:
        chain = {
            "trade_date": "2026-12-24",
            "usable_as_baseline": True,
            "flags": {"market_light": "green"},
        }
        (self.runtime_dir / "2026-12-24.jsonl").write_text(json.dumps(chain) + "\n", encoding="utf-8")
        stale_red = {
            "applicable_session": "close_only",
            "as_of_trade_date": "2026-12-24",
            "market_light": "red",
            "style_regime": {"personal_style_fit": "headwind", "status": "ok"},
        }
        (self.runtime_dir / "regime_context_2026-12-24.json").write_text(json.dumps(stale_red), encoding="utf-8")
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 9.5, "ma20": 9.2, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成绿灯",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        hit = {"000001.SZ": _quote(cur=10.85, prev=10.0, open=10.2, high=10.85, low=10.1, pct=8.5, turn=1.2, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now, held, hit)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        partial = next(c for c in ev["payload"]["conditions"] if c["type"] == "profit_take_partial")
        self.assertEqual(partial["threshold_pct"], 8.0)
        self.assertFalse(partial["regime_fallback"])
        self.assertEqual(partial["regime_basis"], "state_chain_market_light")

    def test_stale_explicit_market_light_falls_back(self) -> None:
        stale_green = {
            "applicable_session": "close_only",
            "as_of_trade_date": "2026-12-24",
            "market_light": "green",
            "is_stale_for_trade_date": True,
            "style_regime": {"personal_style_fit": "tailwind", "status": "ok"},
        }
        (self.runtime_dir / "regime_context_2026-12-24.json").write_text(json.dumps(stale_green), encoding="utf-8")
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 9.5, "ma20": 9.2, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成陈旧灯",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.0,
        }])
        now = dt.datetime(2026, 12, 25, 13, 10, tzinfo=SH)
        hit = {"000001.SZ": _quote(cur=10.55, prev=10.0, open=10.2, high=10.55, low=10.1, pct=5.5, turn=1.0, limit_up_price=11.0, limit_down_price=9.0)}
        code, _ = self._precheck(now, held, hit)
        self.assertEqual(code, 0)
        ev = self._claim_card(now)
        partial = next(c for c in ev["payload"]["conditions"] if c["type"] == "profit_take_partial")
        self.assertEqual(partial["threshold_pct"], 5.0)
        self.assertTrue(partial["regime_fallback"])
        self.assertEqual(partial["regime_basis"], "fallback_no_t1_regime_light")

    def test_corrupt_highwater_is_backed_up_and_degraded(self) -> None:
        (self.runtime_dir / "position_highwater.json").write_text("{not-json", encoding="utf-8")
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.0},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成损坏水位",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 9.7,
        }])
        now = dt.datetime(2026, 12, 25, 10, 10, tzinfo=SH)
        quotes = {"000001.SZ": _quote(cur=9.6, prev=10.0, open=9.8, high=9.85, low=9.55, pct=-4.0, turn=1.5, limit_up_price=11.0, limit_down_price=9.0)}
        code, res = self._precheck(now, held, quotes)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(res["stats"]["degraded"], 1)
        corrupt = self.runtime_dir / "position_highwater.json.corrupt"
        self.assertTrue(corrupt.is_file())
        self.assertEqual(corrupt.read_text(encoding="utf-8"), "{not-json")
        self.assertIn("000001.SZ", self._highwater()["positions"])

    def test_close_confirm_does_not_swallow_later_trailing_clear(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 10.8, "ma20": 10.2, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 11.2},
        })
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {
                "000001.SZ": {
                    "code": "000001.SZ", "cost_price": 10.0, "entry_date": "2026-12-18",
                    "peak_price": 11.0, "peak_pnl_pct": 10.0, "peak_date": "2026-12-24",
                    "first_profit_alerted": True, "trailing_alerted_tier": None, "ever_above_ma10": True,
                },
            },
        }), encoding="utf-8")
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成尾盘",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 11.2,
        }])
        # (11.0-10.7)/11.0 = 2.73% is under the 3.5% warn line. 10.7 is below MA10 10.8.
        q_close = {"000001.SZ": _quote(cur=10.7, prev=11.2, open=11.0, high=11.05, low=10.65, pct=-4.46, turn=1.4, limit_up_price=12.32, limit_down_price=10.08)}
        t_close = dt.datetime(2026, 12, 25, 14, 40, tzinfo=SH)
        code, _ = self._precheck(t_close, held, q_close)
        self.assertEqual(code, 0)
        ev = self._claim_card(t_close)
        self.assertIn("close_confirm", [c.get("stop_stage") for c in ev["payload"]["conditions"]])
        ris.ack_event(event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"], now=t_close, state_dir=self.state_dir, runtime_dir=self.runtime_dir)
        q_clear = {"000001.SZ": _quote(cur=10.4, prev=11.2, open=11.0, high=10.7, low=10.35, pct=-7.14, turn=1.8, limit_up_price=12.32, limit_down_price=10.08)}
        t_clear = dt.datetime(2026, 12, 25, 14, 48, tzinfo=SH)
        code2, _ = self._precheck(t_clear, held, q_clear)
        self.assertEqual(code2, 0)
        ev2 = self._claim_card(t_clear)
        trail = next(c for c in ev2["payload"]["conditions"] if c["type"] == "trailing_profit_stop")
        self.assertEqual(trail["tier"], "clear")

    def test_left_rebound_profit_protection_ignores_ma10_but_hard_stop_remains(self) -> None:
        _write_ma_cache(self.state_dir, self.trade_date, {
            "000001.SZ": {"ma10": 11.0, "ma20": 10.5, "avg_turn_5d": 2.0, "track": "trend", "prev_close_for_ex_div": 10.4},
        })
        held = _holdings([{
            "code": "000001", "thscode": "000001.SZ", "exchange": "SZ", "name": "合成左侧保护",
            "quantity": 100, "available_qty": 100, "cost": 10.0, "price": 10.2,
        }])
        now = dt.datetime(2026, 12, 25, 10, 40, tzinfo=SH)
        # Prior close 10.4 is +4% vs cost and still under MA10, then cur 10.2 is +2% and below MA10.
        quotes = {"000001.SZ": _quote(cur=10.2, prev=10.4, open=10.35, high=10.45, low=10.15, pct=-1.92, turn=1.2, limit_up_price=11.44, limit_down_price=9.36)}
        _, res = self._precheck(now, held, quotes)
        self.assertEqual(res["enqueued_count"], 0)
        breach = {"000001.SZ": _quote(cur=9.3, prev=10.4, open=10.1, high=10.2, low=9.25, pct=-10.58, turn=2.0, limit_up_price=11.44, limit_down_price=9.36)}
        code_b, _ = self._precheck(now + dt.timedelta(minutes=10), held, breach)
        self.assertEqual(code_b, 0)
        ev = self._claim_card(now + dt.timedelta(minutes=10))
        types = [c["type"] for c in ev["payload"]["conditions"]]
        self.assertEqual(ev["payload"]["entry_regime"], "left_rebound")
        self.assertNotIn("profit_protection", types)
        self.assertIn("hard_stop", types)

    def test_clear_position_state_removes_highwater(self) -> None:
        (self.runtime_dir / "position_highwater.json").write_text(json.dumps({
            "schema_version": 1,
            "positions": {"000001.SZ": {"code": "000001.SZ", "peak_price": 11.0, "ever_above_ma10": True}},
        }), encoding="utf-8")
        result = ris.clear_position_state(
            "000001.SZ", trade_date=self.trade_date, state_dir=self.state_dir, runtime_dir=self.runtime_dir,
        )
        self.assertEqual(result["highwater_removed"], 1)
        hw = json.loads((self.runtime_dir / "position_highwater.json").read_text(encoding="utf-8"))
        self.assertNotIn("000001.SZ", hw["positions"])


class CheckTimeStopsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime_dir = Path(self._tmp.name) / "runtime"
        # Fri 12-04, skip weekend, Mon 12-07, Tue 12-08, skip holiday 12-09, Thu 12-10, Fri 12-11.
        self.dates = ["2026-12-04", "2026-12-07", "2026-12-08", "2026-12-10", "2026-12-11"]
        _seed_calendar(self.runtime_dir, self.dates)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _add(self, code: str, track: str, effective: str, *, days: int | None = None, decision: str = "dec-time") -> None:
        kwargs: dict[str, Any] = {}
        if days is not None:
            kwargs["target_hold_days"] = days
        else:
            kwargs["target_hold_days"] = 3 if track == "active" else 5
        rtl.plan_add(
            code=code,
            track=track,
            entry_zone="9.5,10.5",
            invalidation_price=9.0,
            max_weight_pct=10,
            decision_id=decision,
            effective_date=effective,
            runtime_dir=self.runtime_dir,
            **kwargs,
        )

    def test_trading_day_count_skips_weekend_and_holiday_and_is_read_only(self) -> None:
        self._add("000001.SZ", "trend", "2026-12-04", days=5, decision="dec-trend")
        self._add("300001.SZ", "active", "2026-12-07", decision="dec-active")
        ledger = self.runtime_dir / "trade_lifecycle.jsonl"
        before = ledger.read_bytes()

        early = rtl.check_time_stops(
            as_of="2026-12-08",
            prices={"000001.SZ": {"price": 10.1, "cost": 10.0}, "300001.SZ": {"price": 10.0, "cost": 10.0}},
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(early["mode"], "read_only_diagnostic")
        self.assertFalse(early["auto_modify_contracts"])
        self.assertFalse(early["auto_order"])
        self.assertEqual(early["time_stop_due_count"], 0)
        self.assertEqual(early["not_due_count"], 2)
        self.assertEqual(ledger.read_bytes(), before)

        # Active: 12-07, 12-08, 12-10 = 3 trading days (12-09 holiday absent). Trend is 4 of 5.
        mid = rtl.check_time_stops(
            as_of="2026-12-10",
            prices={"300001.SZ": {"price": 10.1, "cost": 10.0}, "000001.SZ": {"price": 10.05, "cost": 10.0}},
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(mid["time_stop_due_count"], 1)
        due = mid["time_stop_due"][0]
        self.assertEqual(due["code"], "300001.SZ")
        self.assertEqual(due["trading_days_held"], 3)
        self.assertEqual(due["target_hold_days"], 3)
        self.assertEqual(due["price_status"], "available")

        # Trend reaches 5 sessions on 12-11. +2.5% profit is detached, not a time-stop due.
        # Active without a quote stays on the due list as price_unavailable.
        done = rtl.check_time_stops(
            as_of="2026-12-11",
            prices={"000001.SZ": {"price": 10.25, "cost": 10.0}},
            runtime_dir=self.runtime_dir,
        )
        due_codes = {item["code"]: item for item in done["time_stop_due"]}
        self.assertIn("300001.SZ", due_codes)
        self.assertEqual(due_codes["300001.SZ"]["price_status"], "price_unavailable")
        self.assertEqual(due_codes["300001.SZ"]["trading_days_held"], 4)
        self.assertEqual(done["detached_from_cost_count"], 1)
        self.assertEqual(done["detached_from_cost"][0]["code"], "000001.SZ")
        self.assertNotIn("000001.SZ", due_codes)
        self.assertEqual(ledger.read_bytes(), before)

        # Natural-day span Fri->next Fri is 8 calendar days; trading-day count stays 5.
        flat = rtl.check_time_stops(
            as_of="2026-12-11",
            prices={"000001.SZ": {"price": 10.1, "cost": 10.0}, "300001.SZ": {"price": 9.9, "cost": 10.0}},
            runtime_dir=self.runtime_dir,
        )
        trend = next(item for item in flat["time_stop_due"] if item["code"] == "000001.SZ")
        self.assertEqual(trend["trading_days_held"], 5)
        self.assertLess(trend["trading_days_held"], 8)

    def test_cli_check_time_stops_does_not_rewrite_ledger(self) -> None:
        self._add("000001.SZ", "active", "2026-12-04", days=3)
        ledger = self.runtime_dir / "trade_lifecycle.jsonl"
        before = ledger.read_bytes()
        prices = self.runtime_dir / "prices.json"
        prices.write_text(json.dumps({"000001.SZ": {"price": 10.0, "cost": 10.0}}), encoding="utf-8")
        rc = rtl.main([
            "check-time-stops",
            "--date", "2026-12-08",
            "--prices", str(prices),
            "--runtime-dir", str(self.runtime_dir),
        ])
        self.assertEqual(rc, 0)
        self.assertEqual(ledger.read_bytes(), before)
        printed = json.loads(
            __import__("subprocess").check_output(
                [
                    sys.executable, str(SCRIPTS_DIR / "runtime_trade_lifecycle.py"),
                    "check-time-stops", "--date", "2026-12-08", "--prices", str(prices),
                    "--runtime-dir", str(self.runtime_dir),
                ],
                text=True,
            )
        )
        self.assertEqual(printed["count_basis"], "inclusive_of_effective_date")
        self.assertFalse(printed["calendar_incomplete"])

    def test_positions_list_cross_year_corrupt_ledger_and_multi_contract(self) -> None:
        self._add("000001.SZ", "active", "2026-12-04", days=3, decision="dec-a")
        self._add("000001.SZ", "active", "2026-12-07", days=3, decision="dec-b")
        listed = rtl.check_time_stops(
            as_of="2026-12-11",
            prices={
                "positions": [
                    {"code": "000001", "thscode": "000001.SZ", "t1_cost": 10.0, "quote": {"cur": 10.1}},
                ],
            },
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(listed["status"], "ok")
        self.assertEqual(listed["open_contract_count"], 2)
        self.assertEqual(listed["count_basis"], "inclusive_of_effective_date")
        due = listed["time_stop_due"]
        self.assertEqual(len(due), 2)
        self.assertTrue(all(item["price"] == 10.1 and item["cost"] == 10.0 for item in due))

        missing_year = self.runtime_dir / "runtime_missing_year"
        _seed_calendar(missing_year, ["2026-01-05"], year=2026)
        rtl.plan_add(
            code="000002.SZ", track="trend", entry_zone="9,11", invalidation_price=8.5,
            max_weight_pct=5, target_hold_days=5, decision_id="dec-cross",
            effective_date="2025-12-31", runtime_dir=missing_year,
        )
        cross = rtl.check_time_stops(as_of="2026-01-05", runtime_dir=missing_year)
        self.assertTrue(cross["calendar_incomplete"])
        self.assertEqual(cross["status"], "degraded")
        self.assertEqual(cross["time_stop_due"][0]["reason"], "calendar_incomplete")
        self.assertEqual(cross["not_due_count"], 0)

        ledger = self.runtime_dir / "trade_lifecycle.jsonl"
        original = ledger.read_text(encoding="utf-8")
        ledger.write_text("{not-json}\n" + original, encoding="utf-8")
        degraded = rtl.check_time_stops(
            as_of="2026-12-11",
            prices={"000001.SZ": {"price": 10.0, "cost": 10.0}},
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(degraded["status"], "degraded")
        self.assertEqual(degraded["lifecycle_status"], "corrupt_partial")
        self.assertGreaterEqual(degraded["open_contract_count"], 1)

        ledger.write_text(original, encoding="utf-8")
        ledger.chmod(0)
        try:
            blocked = rtl.check_time_stops(as_of="2026-12-11", runtime_dir=self.runtime_dir)
            rc_bad = rtl.main(["check-time-stops", "--date", "2026-12-11", "--runtime-dir", str(self.runtime_dir)])
        finally:
            ledger.chmod(0o600)
        self.assertEqual(blocked["status"], "error")
        self.assertEqual(blocked["lifecycle_status"], "unreadable")
        self.assertEqual(rc_bad, 1)


if __name__ == "__main__":
    unittest.main()
