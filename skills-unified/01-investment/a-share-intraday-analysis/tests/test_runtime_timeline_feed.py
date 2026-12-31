"""Offline unit & end-to-end tests for runtime_timeline_feed.py and lock-free hooks."""
from __future__ import annotations

import datetime as dt
import fcntl
import http.server
import json
import os
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_intraday_sentinel as ris  # noqa: E402
import runtime_regime_context as rrc  # noqa: E402
import runtime_sector_counter_trend as rsct  # noqa: E402
import runtime_state_chain as rsc  # noqa: E402
import runtime_timeline_feed as rtf  # noqa: E402

SHANGHAI = dt.timezone(dt.timedelta(hours=8))


def _make_base_record(**overrides: Any) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "schema_version": 1,
        "trade_date": "2026-12-30",
        "timestamp": "2026-12-30T10:30:00+08:00",
        "category": "scheduled_brief",
        "source": "runtime_state_chain",
        "market_light": "yellow",
        "tags": ["session_1030"],
        "title": "10:30 早盘盘面观察",
        "summary": "灯色黄灯，涨2600/跌2200，中位数+0.25%",
        "tickers": [
            {"code": "002268.SZ", "name": "电科网安", "trigger_price": 31.13, "ma10": 27.82, "role": "watch"}
        ],
        "boards": [{"code": "885459.TI", "name": "网络安全", "trigger_chg_pct": 1.25}],
        "artifact_url": "https://share.orca.dev/a/demo123",
        "dedupe_key": "state_chain:2026-12-30:10:30",
    }
    rec.update(overrides)
    return rec


def _make_state_obs(
    *,
    trade_date: str = "2026-12-30",
    slot: str = "11:30",
    mode: str | None = None,
    market_light: str | None = None,
    median_pct: float = -1.45,
    turnover_yuan: float = 1.35e12,
    mainline_breadth_ratio: float | None = None,
    extreme_panic: bool = False,
    red_hit: bool = False,
    artifact_url: str | None = None,
    flags_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    flags: dict[str, Any] = (
        dict(flags_override)
        if flags_override is not None
        else {"red_breadth_hit": red_hit, "red_relay_hit": False, "any_red_light_hit": red_hit}
    )
    if market_light is not None:
        flags["market_light"] = market_light
    sectors: dict[str, Any] = {
        "industry": {"top": [{"code": "881281.TI", "name": "电池", "change_pct": 2.4}], "bottom": [], "count": 90},
        "concept": {"top": [{"code": "885459.TI", "name": "网络安全", "change_pct": 1.6}], "bottom": [], "count": 300},
    }
    if mainline_breadth_ratio is not None:
        sectors["mainline_name"] = "电池化学品"
        sectors["mainline_breadth_ratio"] = mainline_breadth_ratio
    obs: dict[str, Any] = {
        "trade_date": trade_date,
        "captured_at": f"{trade_date}T{slot}:00+08:00",
        "mode": mode or ("close" if slot == "15:00" else "breadth"),
        "slot": slot,
        "source_chain": {
            "breadth": "hithink-finance",
            "indices": "hithink-finance",
            "pools": "hithink-finance",
            "sectors": "sector-heatmap",
        },
        "scope": "full_a",
        "degraded": False,
        "usable_as_baseline": True,
        "breadth": {
            "raw_count": 5100, "valid_count": 5000, "null_count": 100,
            "up": 1200, "down": 3700, "flat": 100,
            "median_pct": median_pct, "down_ratio": 0.74, "turnover_yuan": turnover_yuan,
        },
        "indices": [{"code": "000001.SH", "name": "上证指数", "change_pct": -0.82}],
        "pools": {"limit_up_count": 32, "limit_down_count": 18, "break_rate": 0.28},
        "sectors": sectors,
        "flags": flags,
        "gaps": [],
    }
    if extreme_panic:
        obs["market_tags"] = {"extreme_panic_tag": True}
    if artifact_url is not None:
        obs["artifact_url"] = artifact_url
    return obs


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _stage_in_flight_event(
    sentinel_dir: Path, *, event_id: str, event_type: str, payload: dict[str, Any],
    trade_date: str = "2026-12-30", lease_token: str = "tok_test_1",
    retry_count: int = 0, cooldown_key: str = "pos:002268.SZ",
) -> dict[str, Any]:
    now_iso = f"{trade_date}T10:16:00+08:00"
    ev = {
        "schema_version": 1, "event_id": event_id, "trade_date": trade_date, "event_type": event_type,
        "dedupe_key": f"dedupe:{event_id}", "cooldown_key": cooldown_key, "cooldown_sec": 7200,
        "is_emergency": False, "consumes_quota": True, "status": "in_flight",
        "created_at": now_iso, "claimed_at": now_iso, "lease_token": lease_token,
        "retry_count": retry_count, "payload": payload,
    }
    _write_json(sentinel_dir / "events" / f"{event_id}.json", ev)
    return ev


class RuntimeTimelineFeedTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.timeline_dir = self.root / "env_timeline"
        self.state_dir = self.root / "state"
        self.sentinel_dir = self.state_dir / "sentinel"
        self._env_patch = patch.dict(
            os.environ,
            {
                "MODEBOT_TIMELINE_DIR": str(self.timeline_dir),
                "HEATMAP_STOCK_BOARD_CACHE_DIR": str(self.root / "empty_stock_board_cache"),
            },
            clear=False,
        )
        self._env_patch.start()
        self._guard_rrc_http = patch.object(
            rrc, "fetch_loopback_json", side_effect=AssertionError("unexpected real loopback HTTP call (rrc)"),
        )
        self._guard_rsct_http = patch.object(
            rsct, "fetch_loopback_json", side_effect=AssertionError("unexpected real loopback HTTP call (rsct)"),
        )
        self._guard_rtf_http = patch.object(
            rtf, "fetch_loopback_json", side_effect=AssertionError("unexpected real loopback HTTP call (rtf)"),
        )
        self._guard_leaders = patch.object(rsct, "fetch_board_top_leaders", return_value=[])
        self._guard_tl_leaders = patch.object(rtf, "fetch_board_top_leaders", return_value=[])
        self._guard_tl_names = patch.object(rtf, "fetch_batch_quote_names", return_value={})
        self._guard_ris_leaders = patch.object(ris, "fetch_board_top_leaders", return_value=[])
        self._guard_rrc_http.start()
        self._guard_rsct_http.start()
        self._guard_rtf_http.start()
        self._guard_leaders.start()
        self._guard_tl_leaders.start()
        self._guard_tl_names.start()
        self._guard_ris_leaders.start()

    def tearDown(self) -> None:
        self._guard_ris_leaders.stop()
        self._guard_tl_names.stop()
        self._guard_tl_leaders.stop()
        self._guard_leaders.stop()
        self._guard_rtf_http.stop()
        self._guard_rsct_http.stop()
        self._guard_rrc_http.stop()
        self._env_patch.stop()
        self._tmp.cleanup()

    # ------------------------------------------------------------------ Schema & M3 normalization

    def test_schema_v1_and_five_real_categories(self) -> None:
        ev_brief = rtf.build_event_from_state_chain(
            _make_state_obs(slot="11:30", extreme_panic=True, flags_override={}), "2026-12-30"
        )
        assert ev_brief is not None
        self.assertEqual(ev_brief["category"], "scheduled_brief")
        self.assertIsNone(ev_brief["market_light"])
        self.assertIn("session_1130", ev_brief["tags"])
        self.assertIn("extreme_panic", ev_brief["tags"])
        self.assertEqual(set(ev_brief.keys()), set(rtf.SCHEMA_KEYS))

        # P0-1: T-1 regime_light="yellow" must NEVER become position_defense.market_light.
        # Also verify real upstream {"type": "hard_stop", "stop_stage": "hard_stop_immediate"} is stripped.
        ev_def = rtf.build_event_from_sentinel_event({
            "event_id": "ev_def_1",
            "trade_date": "2026-12-30",
            "event_type": "position_defense",
            "created_at": "2026-12-30T10:16:00+08:00",
            "acked_at": "2026-12-30T10:30:00+08:00",
            "payload": {
                "thscode": "002268.SZ", "name": "电科网安", "cur": 31.13, "pct": -2.35, "ma10": 27.82,
                "drawdown_from_high_pct": 3.21, "regime_light": "yellow",
                "conditions": [
                    {"type": "active_drawdown_from_high"},
                    {"type": "hard_stop", "stop_stage": "hard_stop_immediate"},
                    {"type": "profit_take_partial"},
                ],
            },
        })
        assert ev_def is not None
        self.assertEqual(ev_def["category"], "sentinel_defense")
        self.assertIsNone(ev_def["market_light"])
        self.assertEqual(ev_def["timestamp"], "2026-12-30T10:16:00+08:00")  # P1-2: created_at wins over acked_at
        self.assertEqual(ev_def["tags"], ["intraday_drawdown"])
        self.assertEqual(ev_def["tickers"][0]["role"], "watch")

        # P2-1: ex-dividend unadjusted MA10 must be cleared to None.
        ev_def_ex = rtf.build_event_from_sentinel_event({
            "event_id": "ev_def_ex",
            "trade_date": "2026-12-30",
            "event_type": "position_defense",
            "created_at": "2026-12-30T10:17:00+08:00",
            "payload": {
                "thscode": "002268.SZ", "name": "电科网安", "cur": 28.0, "ma10": 27.82,
                "ma10_unadjusted_ex_dividend": True, "market_light": "red",
            },
        })
        assert ev_def_ex is not None
        self.assertEqual(ev_def_ex["market_light"], "red")
        self.assertIsNone(ev_def_ex["tickers"][0]["ma10"])
        self.assertNotIn("MA10", ev_def_ex["summary"])

        # market_light_shift
        ev_light = rtf.build_event_from_sentinel_event({
            "event_id": "ev_light_1",
            "trade_date": "2026-12-30",
            "event_type": "market_light_shift",
            "created_at": "2026-12-30T10:20:00+08:00",
            "payload": {
                "from_light": "yellow", "to_light": "red_defense", "trigger_reason": "p90_ice_point",
                "decliner_share_pct": 85.2, "median_daily_return_pct": -2.4,
            },
        })
        assert ev_light is not None
        self.assertEqual((ev_light["category"], ev_light["market_light"]), ("sentinel_light", "red"))
        self.assertIn("extreme_panic", ev_light["tags"])

        # Real catalyst_alert shape: matched_symbols with ONLY code6/is_held/matched_by (no name).
        ev_cat = rtf.build_event_from_sentinel_event({
            "event_id": "ev_cat_1",
            "trade_date": "2026-12-30",
            "event_type": "catalyst_alert",
            "created_at": "2026-12-30T10:25:00+08:00",
            "payload": {
                "match_kind": "symbol_or_alias",
                "matched_symbols": [{"code6": "300750", "is_held": True, "matched_by": ["code:300750"]}],
                "excerpt": "碳酸锂报价 85,000元/吨，公开行业催化",
            },
        })
        assert ev_cat is not None
        self.assertEqual(ev_cat["category"], "sentinel_catalyst")
        self.assertEqual(ev_cat["title"], "盘中催化：300750.SZ")
        self.assertEqual(ev_cat["tickers"][0]["code"], "300750.SZ")
        self.assertEqual(ev_cat["tickers"][0]["role"], "watch")
        self.assertNotIn("is_held", json.dumps(ev_cat, ensure_ascii=False))

        # sector_mainline_surge 4A + 4B red_light_guard
        ev_4b = rtf.build_event_from_sentinel_event({
            "event_id": "ev_m_4b",
            "trade_date": "2026-12-30",
            "event_type": "sector_mainline_surge",
            "created_at": "2026-12-30T10:40:00+08:00",
            "payload": {
                "trigger_channel": "counter_trend_alpha", "code": "884310.TI", "name": "电池化学品",
                "daily_change_pct": 3.2, "alpha_pct": 5.64, "amount_yi": 156.3,
                "finagent_catalyst_count": 3, "market_light": "red", "red_light_guard": True,
                "tickers": [{"code": "300750", "name": "宁德时代", "price": 210.0}],
            },
        })
        assert ev_4b is not None
        self.assertEqual(ev_4b["category"], "sentinel_mainline")
        self.assertIn("counter_trend_alpha", ev_4b["tags"])
        self.assertIn("red_light_guard", ev_4b["tags"])
        self.assertIn("红灯只观察不追高", ev_4b["summary"])
        self.assertEqual(ev_4b["tickers"][0]["role"], "sector_leader")

        # Dead speculative event types removed -> ignored cleanly.
        self.assertIsNone(rtf.build_event_from_sentinel_event({"event_id": "x1", "trade_date": "2026-12-30", "event_type": "market_light_change", "payload": {}}))
        self.assertIsNone(rtf.build_event_from_sentinel_event({"event_id": "x2", "trade_date": "2026-12-30", "event_type": "catalyst_burst", "payload": {}}))

    def test_m3_code_url_timestamp_and_light_contracts(self) -> None:
        for pfx in ("60", "68", "90", "50", "51", "52", "56", "58"):
            self.assertEqual(rtf.normalize_stock_code(f"{pfx}1234"), f"{pfx}1234.SH")
        for pfx in ("00", "12", "15", "16", "18", "20", "30"):
            self.assertEqual(rtf.normalize_stock_code(f"{pfx}1234"), f"{pfx}1234.SZ")
        for pfx in ("43", "83", "87", "92"):
            self.assertEqual(rtf.normalize_stock_code(f"{pfx}1234"), f"{pfx}1234.BJ")
        for bad in ("399001", "885459", "400001", "610000", "002268.TI", ""):
            self.assertIsNone(rtf.normalize_stock_code(bad))

        self.assertEqual(rtf.sanitize_artifact_url("https://share.orca.dev/a/123"), "https://share.orca.dev/a/123")
        for bad_url in ("http://share.orca.dev/a", "https://user:pass@share.orca.dev/a", "https://tok@share.orca.dev/a", "https://:443/a", "https://share.orca.dev/a 1"):
            self.assertIsNone(rtf.sanitize_artifact_url(bad_url))

        self.assertEqual(rtf.parse_cst_timestamp("2026-12-30T02:30:00Z"), "2026-12-30T10:30:00+08:00")
        for bad_ts in ("not-a-ts", "2026-12-30", None, ""):
            with self.assertRaises(ValueError):
                rtf.append_timeline_event(_make_base_record(timestamp=bad_ts), timeline_dir=self.timeline_dir)
        self.assertEqual(rtf._normalize_timestamp("bad", "2025-01-15"), "2025-01-15T00:00:00+08:00")

        for raw, exp in (("红灯", "red"), ("red_defense", "red"), ("黄灯", "yellow"), ("黄灯修复", "yellow_intraday_repair"), ("绿灯", "green"), ("bogus", None)):
            self.assertEqual(rtf.normalize_market_light(raw), exp)

    # ------------------------------------------------------------------ P0-2 Bidirectional Privacy

    def test_privacy_gate_allows_public_market_prose(self) -> None:
        public_texts = [
            "碳酸锂报价 85,000元/吨",
            "产品涨价 500元",
            "MA10 27.82元",
            "现价 31.13元",
            "每10股派3元",
            "涨停封单 50,000手",
            "拟回购 500,000股",
            "official account release",
            "taking into account macro demand",
            "accounting standard update",
            "公募重仓AI主线",
            "外资加仓宁德时代",
            "北向持股比例抬升",
            "业绩盈亏平衡拐点",
        ]
        for idx, text in enumerate(public_texts):
            with self.subTest(text=text):
                res = rtf.append_timeline_event(
                    _make_base_record(summary=text, dedupe_key=f"pub:{idx}", timestamp=f"2026-12-30T10:{idx:02d}:00+08:00"),
                    timeline_dir=self.timeline_dir,
                )
                self.assertTrue(res["written"], res)

    def test_privacy_gate_blocks_private_shorthand_and_never_echoes_role(self) -> None:
        private_texts = [
            "关注持仓成本变化",
            "实盘成交 12,345元",
            "我的账户 1000股",
            "weight_pct=42.7%",
            "cost=26.54",
            "cost 26.54",
            "pnl=-969",
            "shares 500",
            "qty 1000",
            "成本 26.54",
            "买入成本 26.54",
            "硬止损 24.95",
            "止损位 25.0",
            "浮盈 +5.2%",
            "浮亏 -3.1%",
            "仓位 50%",
            "账户 ID: A123",
            "account_id=ACC1",
            "account no. 888",
        ]
        for idx, text in enumerate(private_texts):
            with self.subTest(text=text):
                res = rtf.append_timeline_event(
                    _make_base_record(summary=text, dedupe_key=f"priv:{idx}"),
                    timeline_dir=self.timeline_dir,
                )
                self.assertFalse(res["written"], f"expected block for {text!r}")
                self.assertTrue(res["blocked"])
                self.assertEqual(res["reason"], "privacy_blocked")
        self.assertFalse((self.timeline_dir / "2026-12-30.jsonl").exists())

        # P1-4: disallowed role (including empty string) blocked without echoing raw role value.
        for bad_role in ("my_secret_role", "position", "holding", ""):
            res = rtf.append_timeline_event(
                _make_base_record(
                    dedupe_key=f"role:{bad_role}",
                    tickers=[{"code": "002268.SZ", "name": "电科网安", "trigger_price": 30.0, "ma10": 28.0, "role": bad_role}],
                ),
                timeline_dir=self.timeline_dir,
            )
            self.assertFalse(res["written"])
            self.assertIn("timeline-private-role:disallowed", res["privacy_hits"])
            self.assertNotIn("my_secret_role", json.dumps(res, ensure_ascii=False))

    def test_filtered_events_and_position_defense_dirty_fields(self) -> None:
        for ev_type in ("portfolio_negative_alpha", "ma_cache_missing", "finagent_offline"):
            ev = {"event_id": f"f_{ev_type}", "trade_date": "2026-12-30", "event_type": ev_type, "status": "delivered", "payload": {}}
            self.assertIsNone(rtf.build_event_from_sentinel_event(ev))
            res = rtf.mirror_sentinel_delivered_event(ev, timeline_dir=self.timeline_dir)
            self.assertEqual((res["written"], res["skipped"], res["reason"]), (False, True, "filtered_event_type"))

        built = rtf.build_event_from_sentinel_event({
            "event_id": "dirty_pos", "trade_date": "2026-12-30", "event_type": "position_defense",
            "created_at": "2026-12-30T10:45:00+08:00",
            "payload": {
                "thscode": "002268", "name": "电科网安", "cur": 31.13, "pct": -1.8, "ma10": 27.82,
                "drawdown_from_high_pct": 2.9, "regime_light": "yellow",
                "cost_price": 26.5432, "shares": 1700, "qty": 1700, "position_market_value": 52921.0,
                "weight_pct": 42.7, "unrealized_pnl": 7801.56, "day_pnl": -969.11, "account_id": "ACCT_SECRET_999",
                "hard_stop_price": 24.95, "conditions": [{"type": "active_drawdown_from_high"}, {"type": "hard_stop", "stop_stage": "hard_stop_immediate"}],
            },
        })
        assert built is not None
        self.assertIsNone(built["market_light"])
        res = rtf.append_timeline_event(built, timeline_dir=self.timeline_dir)
        self.assertTrue(res["written"])
        raw = (self.timeline_dir / "2026-12-30.jsonl").read_text(encoding="utf-8")
        for secret in ("26.5432", "1700", "52921", "42.7", "7801.56", "-969.11", "ACCT_SECRET_999", "24.95"):
            self.assertNotIn(secret, raw)

    # ------------------------------------------------------------------ P0-3 Priority Isolation

    def test_custom_runtime_dir_overrides_env_timeline_dir(self) -> None:
        custom_rt = self.root / "isolated_rt"
        custom_sn = custom_rt / "sentinel"
        self.assertEqual(rtf.resolve_timeline_dir(runtime_dir=custom_rt), (custom_rt / "timeline").resolve())
        self.assertEqual(rtf.resolve_timeline_dir(), self.timeline_dir.resolve())

        rsc.append_observation(_make_state_obs(slot="10:30"), runtime_dir=custom_rt)
        _stage_in_flight_event(
            custom_sn, event_id="iso_ack", event_type="market_light_shift",
            payload={"from_light": "yellow", "to_light": "red", "trigger_reason": "p90_ice_point"},
            cooldown_key="light:yellow_to_red",
        )
        ris.ack_event(event_id="iso_ack", status="delivered", lease_token="tok_test_1", state_dir=custom_sn, runtime_dir=custom_rt)

        self.assertFalse(self.timeline_dir.exists())  # env dir untouched!
        iso_rows = _read_jsonl(custom_rt / "timeline" / "2026-12-30.jsonl")
        self.assertEqual(len(iso_rows), 2)

    # ------------------------------------------------------------------ P1-1 Sorting, caps, perms, symlinks, truncate

    def test_sorted_writes_replace_protection_perms_symlinks_and_truncate(self) -> None:
        # Out-of-order writes must be stored and inspected in chronological timestamp order.
        rtf.append_timeline_event(_make_base_record(dedupe_key="k2", timestamp="2026-12-30T11:30:00+08:00", market_light="red"), timeline_dir=self.timeline_dir)
        rtf.append_timeline_event(_make_base_record(dedupe_key="k1", timestamp="2026-12-30T09:30:00+08:00", market_light="yellow"), timeline_dir=self.timeline_dir)
        day_path = self.timeline_dir / "2026-12-30.jsonl"
        self.assertEqual([r["dedupe_key"] for r in _read_jsonl(day_path)], ["k1", "k2"])
        self.assertEqual(rtf.inspect_trade_date("2026-12-30", timeline_dir=self.timeline_dir)["light_chain"], ["yellow", "red"])
        self.assertEqual(stat.S_IMODE(self.timeline_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(day_path.stat().st_mode), 0o600)

        # replace_on_dedupe protects target record when MAX_DAILY_BYTES triggers eviction.
        cap_dir = self.root / "cap_dir"
        with patch.object(rtf, "MAX_DAILY_BYTES", 720):
            rtf.append_timeline_event(_make_base_record(dedupe_key="old", timestamp="2026-12-30T09:30:00+08:00", summary="甲" * 40), timeline_dir=cap_dir)
            rtf.append_timeline_event(_make_base_record(dedupe_key="mid", timestamp="2026-12-30T10:30:00+08:00", summary="乙" * 40), timeline_dir=cap_dir)
            rep = rtf.append_timeline_event(_make_base_record(dedupe_key="old", timestamp="2026-12-30T09:30:00+08:00", summary="更新目标" + "丙" * 35), timeline_dir=cap_dir, replace_on_dedupe=True)
            self.assertTrue(rep["written"])
            kept = [r["dedupe_key"] for r in _read_jsonl(cap_dir / "2026-12-30.jsonl")]
            self.assertIn("old", kept)
            too_big = rtf.append_timeline_event(_make_base_record(dedupe_key="huge", summary="大" * 230), timeline_dir=cap_dir)
            self.assertFalse(too_big["written"])
            self.assertEqual(too_big["reason"], "record_too_large")

        # 500 record cap.
        c500 = self.root / "c500"
        for i in range(505):
            rtf.append_timeline_event(_make_base_record(dedupe_key=f"c:{i:04d}", timestamp=f"2026-12-30T10:{(i // 60) % 60:02d}:{i % 60:02d}+08:00"), timeline_dir=c500)
        rows = _read_jsonl(c500 / "2026-12-30.jsonl")
        self.assertEqual((len(rows), rows[0]["dedupe_key"], rows[-1]["dedupe_key"]), (500, "c:0005", "c:0504"))

        # Symlink lock file refused (O_NOFOLLOW).
        sym_dir = self.root / "sym_lock"
        sym_dir.mkdir(parents=True)
        outside = self.root / "outside_lock"
        outside.write_text("", encoding="utf-8")
        (sym_dir / ".timeline.lock").symlink_to(outside)
        with self.assertRaises(OSError):
            rtf.append_timeline_event(_make_base_record(), timeline_dir=sym_dir)

        # Invalid UTF-8 existing file handled gracefully by _read_existing_records.
        bad_dir = self.root / "bad_utf8"
        bad_dir.mkdir(parents=True)
        (bad_dir / "2026-12-30.jsonl").write_bytes(b"\xff\xfe\x00invalid")
        self.assertEqual(rtf._read_existing_records(bad_dir / "2026-12-30.jsonl"), ([], 1))

        # Path traversal & Git repo refused.
        with self.assertRaises(ValueError):
            rtf.append_timeline_event(_make_base_record(trade_date="../evil"), timeline_dir=self.timeline_dir)
        with self.assertRaises(ValueError):
            rtf.append_timeline_event(_make_base_record(), timeline_dir=SKILL_DIR / "forbidden_tl")

        # P2-3: _truncate_text must NOT duplicate "红灯只观察不追高".
        suffix = "；红灯只观察不追高"
        long_text = "逆势主线电池化学品" + "说明" * 140 + "；红灯只观察不追高"
        trimmed = rtf._truncate_text(long_text, rtf.SUMMARY_MAX_LEN, preserve_suffix=suffix)
        self.assertLessEqual(len(trimmed), rtf.SUMMARY_MAX_LEN)
        self.assertEqual(trimmed.count("红灯只观察不追高"), 1)

    def test_concurrent_writes_zero_corruption(self) -> None:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(
                lambda i: rtf.append_timeline_event(_make_base_record(dedupe_key=f"conc:{i:02d}", summary=f"并发公开观察 {i:02d}"), timeline_dir=self.timeline_dir),
                range(20),
            ))
        self.assertTrue(all(r["written"] for r in results))
        self.assertEqual(len(_read_jsonl(self.timeline_dir / "2026-12-30.jsonl")), 20)

    # ------------------------------------------------------------------ P1-6 Real Sentinel E2E

    def test_real_sentinel_precheck_claim_ack_end_to_end(self) -> None:
        rt = self.root / "e2e_rt"
        sn = rt / "sentinel"
        day = "2026-12-30"
        now = dt.datetime(2026, 12, 30, 10, 45, tzinfo=SHANGHAI)
        _write_json(rt / "calendar_2026.json", {
            "schema_version": 2, "year": 2026, "fetched_at": "2026-12-29T08:00:00+08:00",
            "source": "synthetic", "rolling_dates_iso": ["2026-12-28", "2026-12-29", day],
            "rolling_dates_compact": ["20261228", "20261229", "20261230"], "rolling_count": 3,
            "dates_iso": ["2026-12-28", "2026-12-29", day], "dates_compact": ["20261228", "20261229", "20261230"], "count": 3,
        })
        _write_json(sn / f"ma_cache_{day}.json", {
            "schema_version": 1, "trade_date": day, "generated_at": f"{day}T09:00:00+08:00",
            "positions": {"002268.SZ": {"ma10": 27.82, "ma20": 26.5, "avg_turn_5d": 6.2, "bar_date": "2026-12-29"}},
            "gaps": [],
        })

        # Seed WAL SQLite finagent DB with 1 catalyst post + 2 independent 24h authors for 电池化学品 (4B).
        fa_db = self.root / "e2e_finagent.db"
        conn = sqlite3.connect(fa_db)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript("""
            CREATE TABLE ingestion_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, started_at TEXT, ended_at TEXT, status TEXT);
            CREATE TABLE raw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, source_post_id TEXT, author_username TEXT, author_name TEXT, created_at TEXT, fetched_at TEXT, raw_json TEXT);
            CREATE TABLE fact_signals (id INTEGER PRIMARY KEY AUTOINCREMENT, raw_event_id INTEGER, event_key TEXT, signal_type TEXT, sentiment TEXT, score REAL, confidence REAL, tags_json TEXT, evidence_json TEXT, generated_at TEXT);
        """)
        utc_now = now.astimezone(dt.timezone.utc)
        conn.execute("INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES ('x', ?, ?, 'success')", ((utc_now - dt.timedelta(minutes=5)).isoformat(), (utc_now - dt.timedelta(minutes=2)).isoformat()))
        conn.execute("INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) VALUES ('x', 'seed', 'seed', 'S', ?, ?, ?)", ((utc_now - dt.timedelta(minutes=30)).isoformat(), (utc_now - dt.timedelta(minutes=30)).isoformat(), json.dumps({"text": "电池化学品 产能紧张"})))
        conn.execute("INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) VALUES ('x', 'p2', 'cat_author', 'C', ?, ?, ?)", ((utc_now - dt.timedelta(minutes=2)).isoformat(), (utc_now - dt.timedelta(minutes=1)).isoformat(), json.dumps({"text": "电池化学品 订单大增 002268"})))
        conn.commit()
        conn.close()
        _write_json(sn / f"sentinel_state_{day}.json", {**ris._default_sentinel_state(day), "finagent_cursor_id": 1})

        holdings = {
            "status": "observed", "date": "2026-12-29", "source_time": "2026-12-29T15:05:00+08:00",
            "positions": [{"thscode": "002268.SZ", "name": "电科网安", "quantity": 1000, "available_qty": 1000, "cost": 26.5, "avg_cost": 26.5}],
        }
        quotes = {
            "002268.SZ": {"name": "电科网安", "cur": 24.5, "prev": 26.6, "open": 26.5, "high": 26.8, "low": 24.4, "pct": -7.89, "turn_pct": 8.5, "limit_up": 29.26, "limit_down": 23.94},
            "000300.SH": {"name": "沪深300", "cur": 3900.0, "prev": 3980.0, "pct": -2.01},
        }
        heatmap_fn = lambda _u, _t: {"stale": False, "market_breadth": {"decliner_share_pct": 85.0, "median_daily_return_pct": -2.4, "coverage_pct": 99.8, "sampled_at": (now - dt.timedelta(seconds=20)).isoformat()}}
        con_fn = lambda _u, _t: {"schema_version": 1, "snapshot_id": "s1", "snapshot_time": (now - dt.timedelta(seconds=20)).isoformat(), "stale": False, "collection_error": None, "collection_state": "ready", "universe": "ths_concept", "window": {"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"}, "summary": {"strengthening": []}}
        ind_fn = lambda _u, _t: {
            "schema_version": 1, "snapshot_id": "s2", "snapshot_time": (now - dt.timedelta(seconds=20)).isoformat(),
            "stale": False, "collection_error": None, "collection_state": "ready", "universe": "ths_industry",
            "window": {"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"},
            "benchmark": {"code": "883957.TI", "name": "同花顺全A", "change_pct": -2.44, "status": "available", "missing_reason": None},
            "market_breadth": {"decliner_share_pct": 85.0, "coverage_pct": 99.8, "status": "supported", "missing_reason": None},
            "rows": [{"code": "884310.TI", "name": "电池化学品", "status": "strengthening", "amount": 15_630_000_000.0, "absolute_return_pct": 0.4, "relative_strength_pct": 0.9, "daily_change_pct": 3.2, "elapsed_minutes": 15.0, "missing_reason": None, "relative_strength_missing_reason": None, "breadth": {"decliner_share_pct": 20.9, "valid_quote_count": 43, "status": "supported", "missing_reason": None}}],
        }

        rc, _summary = ris.run_precheck(
            now=now, trade_date=day, state_dir=sn, runtime_dir=rt, finagent_db=fa_db,
            holdings_loader=lambda: holdings, quote_fetcher=lambda _c: quotes,
            heatmap_fetcher=heatmap_fn, concept_rotation_fetcher=con_fn, industry_rotation_fetcher=ind_fn,
        )
        self.assertEqual(rc, 0)

        claimed_types: list[str] = []
        while True:
            crc, ev = ris.claim_event(now=now, state_dir=sn, runtime_dir=rt)
            if crc != 0 or not isinstance(ev, dict):
                break
            claimed_types.append(ev["event_type"])
            arc, ack = ris.ack_event(event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"], now=now, state_dir=sn, runtime_dir=rt)
            self.assertEqual((arc, ack["status"]), (0, "delivered"))

        self.assertIn("market_light_shift", claimed_types)
        self.assertIn("position_defense", claimed_types)
        self.assertIn("catalyst_alert", claimed_types)
        self.assertIn("sector_mainline_surge", claimed_types)

        self.assertFalse(self.timeline_dir.exists())  # isolated to rt/timeline!
        ins = rtf.inspect_trade_date(day, runtime_dir=rt)
        self.assertTrue(ins["privacy_ok"], ins["privacy_violations"])
        # Critical P0-1 assertion: position_defense's T-1 regime_light="yellow" did NOT wash out red light!
        self.assertEqual(ins["light_chain"], ["red"])
        rows = _read_jsonl(rt / "timeline" / f"{day}.jsonl")
        cats = {r["category"] for r in rows}
        self.assertTrue({"sentinel_light", "sentinel_defense", "sentinel_catalyst", "sentinel_mainline"}.issubset(cats))
        raw_dump = json.dumps(rows, ensure_ascii=False)
        for secret in ("26.5", "cost_price", "unrealized_pnl", "is_held", "ACCT"):
            self.assertNotIn(secret, raw_dump)

    # ------------------------------------------------------------------ Lock-free fail-open hooks

    def test_hooks_unlocked_and_fail_open(self) -> None:
        rt = self.root / "hook_rt"
        sn = rt / "sentinel"
        res = rsc.append_observation(_make_state_obs(slot="11:30", market_light="yellow_intraday_repair", extreme_panic=True), runtime_dir=rt)
        self.assertEqual(res["market_light"], "yellow")
        self.assertEqual(_read_jsonl(rt / "timeline" / "2026-12-30.jsonl")[0]["market_light"], "yellow_intraday_repair")

        with patch.object(rtf, "mirror_state_chain_observation", side_effect=RuntimeError("boom")):
            self.assertEqual(rsc.append_observation(_make_state_obs(slot="14:40"), runtime_dir=rt)["slot"], "14:40")

        _stage_in_flight_event(sn, event_id="ev_lock", event_type="market_light_shift", payload={"from_light": "yellow", "to_light": "red"}, cooldown_key="light:yellow_to_red")
        unlocked: list[bool] = []
        orig = rtf.mirror_sentinel_delivered_event

        def spy(ev: dict[str, Any], **kw: Any) -> dict[str, Any]:
            fd = os.open(sn / ".sentinel.lock", os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
                unlocked.append(True)
            finally:
                os.close(fd)
            return orig(ev, **kw)

        with patch.object(rtf, "mirror_sentinel_delivered_event", side_effect=spy):
            self.assertEqual(ris.ack_event(event_id="ev_lock", status="delivered", lease_token="tok_test_1", state_dir=sn, runtime_dir=rt)[0], 0)
        self.assertEqual(unlocked, [True])

        # failed ack does not write
        _stage_in_flight_event(sn, event_id="ev_fail", event_type="market_light_shift", payload={"from_light": "red", "to_light": "yellow_intraday_repair"}, cooldown_key="light:repair")
        self.assertEqual(ris.ack_event(event_id="ev_fail", status="failed", lease_token="tok_test_1", state_dir=sn, runtime_dir=rt)[1]["status"], "requeued")
        self.assertEqual(len(_read_jsonl(rt / "timeline" / "2026-12-30.jsonl")), 2)

    # ------------------------------------------------------------------ Backfill (3d green + sort + single atomic write) & CLI

    def test_backfill_sorts_preserves_3d_green_skips_symlinks_and_single_write(self) -> None:
        sc_dir = self.root / "bf_sc"
        sn_dir = self.root / "bf_sn"
        sc_dir.mkdir()
        # 3 consecutive qualifying close days -> Day 3 (2026-12-30) is green light!
        for d, med, turn in (("2026-12-28", 0.2, 1.0e12), ("2026-12-29", 0.7, 1.1e12), ("2026-12-30", 0.9, 1.4e12)):
            obs = _make_state_obs(trade_date=d, slot="15:00", mode="close", median_pct=med, turnover_yuan=turn, mainline_breadth_ratio=0.72)
            (sc_dir / f"{d}.jsonl").write_text(json.dumps(obs, ensure_ascii=False) + "\n", encoding="utf-8")

        arch = sn_dir / "archive"
        _write_json(arch / "01_late.json", {"event_id": "bf_late", "trade_date": "2026-12-30", "event_type": "sector_mainline_surge", "status": "delivered", "created_at": "2026-12-30T14:00:00+08:00", "payload": {"trigger_channel": "counter_trend_alpha", "code": "884310.TI", "name": "电池化学品", "daily_change_pct": 3.2, "red_light_guard": True}})
        _write_json(arch / "02_early.json", {"event_id": "bf_early", "trade_date": "2026-12-30", "event_type": "position_defense", "status": "delivered", "created_at": "2026-12-30T10:15:00+08:00", "acked_at": "2026-12-30T10:29:00+08:00", "payload": {"thscode": "002268", "name": "电科网安", "cur": 30.5, "regime_light": "yellow", "cost_price": 22.1}})
        _write_json(arch / "03_dirty.json", {"event_id": "bf_dirty", "trade_date": "2026-12-30", "event_type": "catalyst_alert", "status": "delivered", "created_at": "2026-12-30T10:20:00+08:00", "payload": {"theme": "电网", "excerpt": "账户 ID: ACCT9 浮亏 -500"}})
        _write_json(arch / "04_filt.json", {"event_id": "bf_filt", "trade_date": "2026-12-30", "event_type": "finagent_offline", "status": "delivered", "payload": {}})
        _write_json(arch / "05_fail.json", {"event_id": "bf_fail", "trade_date": "2026-12-30", "event_type": "market_light_shift", "status": "dead_letter", "payload": {}})
        outside = self.root / "outside_ev.json"
        _write_json(outside, {"event_id": "bf_sym", "trade_date": "2026-12-30", "event_type": "market_light_shift", "status": "delivered", "payload": {"to_light": "red"}})
        (arch / "06_sym.json").symlink_to(outside)

        with patch.object(rtf, "atomic_write_text", wraps=rtf.atomic_write_text) as spy_write:
            res = rtf.backfill_trade_date("2026-12-30", state_chain_dir=sc_dir, sentinel_dir=sn_dir, timeline_dir=self.timeline_dir, dry_run=False)
            self.assertEqual(spy_write.call_count, 1)  # single batched atomic write!
        self.assertEqual((res["written"], res["privacy_blocked"], res["filtered_events"], res["sentinel_skipped_status"]), (3, 1, 1, 1))
        self.assertEqual(len(res["sources_checked"]), 2)
        rows = _read_jsonl(self.timeline_dir / "2026-12-30.jsonl")
        self.assertEqual([r["dedupe_key"] for r in rows], ["sentinel:bf_early", "sentinel:bf_late", "state_chain:2026-12-30:15:00"])
        self.assertIsNone(rows[0]["market_light"])  # T-1 regime_light ignored
        self.assertEqual(rows[2]["market_light"], "green")  # P1-3: 3-day green light preserved!
        self.assertNotIn("bf_sym", json.dumps(rows, ensure_ascii=False))

    def test_cli_smoke(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        sc_dir, sn_dir = self.root / "cli_sc", self.root / "cli_sn"
        sc_dir.mkdir()
        (sc_dir / "2026-12-30.jsonl").write_text(json.dumps(_make_state_obs(slot="10:30", red_hit=True), ensure_ascii=False) + "\n", encoding="utf-8")
        self.assertEqual(subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True).returncode, 0)
        cp_dry = subprocess.run([sys.executable, script, "backfill", "--trade-date", "2026-12-30", "--state-chain-dir", str(sc_dir), "--sentinel-dir", str(sn_dir), "--timeline-dir", str(self.timeline_dir), "--dry-run"], capture_output=True, text=True)
        self.assertEqual((cp_dry.returncode, json.loads(cp_dry.stdout)["would_write"]), (0, 1))
        cp_bf = subprocess.run([sys.executable, script, "backfill", "--trade-date", "2026-12-30", "--state-chain-dir", str(sc_dir), "--sentinel-dir", str(sn_dir), "--timeline-dir", str(self.timeline_dir)], capture_output=True, text=True)
        self.assertEqual((cp_bf.returncode, json.loads(cp_bf.stdout)["written"]), (0, 1))
        cp_in = subprocess.run([sys.executable, script, "inspect", "--trade-date", "2026-12-30", "--timeline-dir", str(self.timeline_dir)], capture_output=True, text=True)
        ins = json.loads(cp_in.stdout)
        self.assertEqual((cp_in.returncode, ins["record_count"], ins["privacy_ok"], ins["light_chain"]), (0, 1, True, ["red"]))

    # ------------------------------------------------------------------ emit CLI & PR #236 P2 fixes

    def test_emit_cli_0730_and_0926_schema_perms_order_and_light_preservation(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "emit_tl"

        # Write 09:26 first (out-of-order) with market_light=none, multiple tickers/boards, invalid code/prices skipped.
        cp_0926 = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "09:26",
            "--timestamp", "2026-12-30T09:26:00+08:00",
            "--source", "auction_brief", "--market-light", "none",
            "--title", "09:26 集合竞价首报",
            "--summary", "竞价阶段强弱观察，无全市场宽度不写灯色",
            "--ticker", "002268:电科网安:31.13:27.82",
            "--ticker", "sh600519:贵州茅台:1500.5:1480.2:sector_leader",
            "--ticker", "300750:宁德时代:-10:0",
            "--ticker", "399001:深成指:10000:9900",
            "--board", "885459.TI:网络安全:+1.25%",
            "--board", "881281.TI:电池:2.4",
            "--tag", "auction_watch",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_0926.returncode, 0, cp_0926.stderr + cp_0926.stdout)
        self.assertEqual(len(cp_0926.stdout.strip().splitlines()), 1)
        out_0926 = json.loads(cp_0926.stdout)
        self.assertTrue(out_0926["written"])
        self.assertEqual(out_0926["dedupe_key"], "scheduled:2026-12-30:09:26")
        self.assertTrue(out_0926["event_id"].startswith("tl_"))
        self.assertEqual(out_0926["record_count"], 1)

        # Write 07:30 second with red market_light and valid https artifact_url.
        cp_0730 = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--timestamp", "2026-12-30T07:30:00+08:00",
            "--source", "pre_market_brief", "--market-light", "red",
            "--artifact-url", "https://share.orca.dev/a/pre0730",
            "--title", "07:30 早盘财经汇总",
            "--summary", "隔夜宏观与产业催化汇总，延续防守观察",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_0730.returncode, 0, cp_0730.stderr + cp_0730.stdout)
        out_0730 = json.loads(cp_0730.stdout)
        self.assertTrue(out_0730["written"])
        self.assertEqual(out_0730["dedupe_key"], "scheduled:2026-12-30:07:30")
        self.assertEqual(out_0730["record_count"], 2)

        day_path = tl_dir / "2026-12-30.jsonl"
        self.assertEqual(stat.S_IMODE(tl_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(day_path.stat().st_mode), 0o600)
        rows = _read_jsonl(day_path)
        self.assertEqual([r["dedupe_key"] for r in rows], ["scheduled:2026-12-30:07:30", "scheduled:2026-12-30:09:26"])
        for row in rows:
            self.assertEqual(set(row.keys()), set(rtf.SCHEMA_KEYS))
            self.assertEqual(row["schema_version"], 1)
            self.assertEqual(row["category"], "scheduled_brief")

        r0, r1 = rows
        self.assertEqual((r0["source"], r0["market_light"], r0["artifact_url"]), ("pre_market_brief", "red", "https://share.orca.dev/a/pre0730"))
        self.assertIn("slot_0730", r0["tags"])
        self.assertEqual((r1["source"], r1["market_light"]), ("auction_brief", None))
        self.assertIn("slot_0926", r1["tags"])
        self.assertIn("auction_watch", r1["tags"])
        self.assertEqual(r1["tickers"], [
            {"code": "002268.SZ", "name": "电科网安", "trigger_price": 31.13, "ma10": 27.82, "role": "watch"},
            {"code": "600519.SH", "name": "贵州茅台", "trigger_price": 1500.5, "ma10": 1480.2, "role": "sector_leader"},
            {"code": "300750.SZ", "name": "宁德时代", "trigger_price": None, "ma10": None, "role": "watch"},
        ])
        self.assertEqual(r1["boards"], [
            {"code": "885459.TI", "name": "网络安全", "trigger_chg_pct": 1.25},
            {"code": "881281.TI", "name": "电池", "trigger_chg_pct": 2.4},
        ])

        ins = rtf.inspect_trade_date("2026-12-30", timeline_dir=tl_dir)
        self.assertTrue(ins["privacy_ok"])
        self.assertEqual(ins["light_chain"], ["red"])  # 09:26 None must NOT overwrite 07:30 red

    def test_emit_cli_idempotent_replace_no_replace_and_dry_run(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "emit_idem"

        # --dry-run does not create directory or write file.
        cp_dry = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "pre_market",
            "--title", "早盘预演", "--summary", "只校验不落盘",
            "--timeline-dir", str(tl_dir), "--dry-run",
        ], capture_output=True, text=True)
        dry_res = json.loads(cp_dry.stdout)
        self.assertEqual((cp_dry.returncode, dry_res["written"], dry_res["dry_run"], dry_res["would_write"]), (0, False, True, True))
        self.assertFalse(tl_dir.exists())

        # Default replace_on_dedupe=True updates summary & artifact_url idempotently.
        cp_1 = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--timestamp", "2026-12-29T23:30:00Z",
            "--title", "07:30 首版", "--summary", "首版摘要",
            "--artifact-url", "https://share.orca.dev/a/v1",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_1.returncode, 0)
        cp_2 = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--timestamp", "2026-12-30T07:30:00+08:00",
            "--title", "07:30 修订版", "--summary", "修订摘要" + "字" * 260,
            "--artifact-url", "https://share.orca.dev/a/v2",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual((cp_2.returncode, json.loads(cp_2.stdout)["written"], json.loads(cp_2.stdout)["record_count"]), (0, True, 1))
        rows = _read_jsonl(tl_dir / "2026-12-30.jsonl")
        self.assertEqual((len(rows), rows[0]["title"], rows[0]["artifact_url"]), (1, "07:30 修订版", "https://share.orca.dev/a/v2"))
        self.assertEqual(len(rows[0]["summary"]), rtf.SUMMARY_MAX_LEN)
        self.assertEqual(rows[0]["timestamp"], "2026-12-30T07:30:00+08:00")

        # --no-replace skips existing dedupe_key with exit 0.
        cp_skip = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--title", "07:30 不覆盖", "--summary", "不应写入",
            "--no-replace", "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        skip_res = json.loads(cp_skip.stdout)
        self.assertEqual((cp_skip.returncode, skip_res["written"], skip_res["reason"]), (0, False, "duplicate_dedupe_key"))
        self.assertEqual(_read_jsonl(tl_dir / "2026-12-30.jsonl")[0]["title"], "07:30 修订版")

        # Custom --dedupe-key and default +08:00 timestamp when omitted.
        cp_custom = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "auction",
            "--dedupe-key", "custom:2026-12-30:auction_v2",
            "--title", "竞价自定义键", "--summary", "默认当前东八区时间戳",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_custom.returncode, 0)
        custom_row = [r for r in _read_jsonl(tl_dir / "2026-12-30.jsonl") if r["dedupe_key"] == "custom:2026-12-30:auction_v2"][0]
        self.assertTrue(custom_row["timestamp"].endswith("+08:00"))
        self.assertIn("slot_auction", custom_row["tags"])

        # Invalid --timestamp exits non-zero.
        cp_bad_ts = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "09:26",
            "--timestamp", "bad-ts", "--title", "坏时间", "--summary", "测试",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertNotEqual(cp_bad_ts.returncode, 0)

    def test_emit_cli_privacy_hard_block_chinese_units_and_public_allow(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "emit_priv"

        blocked_summaries = [
            ("实盘持仓 5.2万元", "5.2万元"),
            ("可卖 1.2万股", "1.2万股"),
            ("持股 3.5千手", "3.5千手"),
            ("我的本金 80千元", "80千元"),
        ]
        for idx, (text, secret) in enumerate(blocked_summaries):
            with self.subTest(blocked=text):
                cp = subprocess.run([
                    sys.executable, script, "emit",
                    "--trade-date", "2026-12-30", "--slot", "07:30",
                    "--dedupe-key", f"priv:{idx}",
                    "--title", "私域拦截测试", "--summary", text,
                    "--timeline-dir", str(tl_dir),
                ], capture_output=True, text=True)
                res = json.loads(cp.stdout)
                self.assertEqual(cp.returncode, 2, cp.stdout + cp.stderr)
                self.assertEqual((res["written"], res["blocked"], res["reason"]), (False, True, "privacy_blocked"))
                self.assertNotIn(secret, cp.stdout)
                self.assertNotIn(secret, cp.stderr)

        # Disallowed role blocked without echoing raw value.
        cp_role = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "09:26",
            "--title", "角色拦截测试", "--summary", "正常公开摘要",
            "--ticker", "002268:电科网安:31.1:28.0:holding",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        role_res = json.loads(cp_role.stdout)
        self.assertEqual(cp_role.returncode, 2)
        self.assertIn("timeline-private-role:disallowed", role_res["privacy_hits"])
        self.assertNotIn("holding", cp_role.stdout)

        # --payload-file containing private keys blocked (even with --dry-run).
        bad_payload = self.root / "bad_payload.json"
        _write_json(bad_payload, {
            "trade_date": "2026-12-30", "slot": "07:30", "title": "测试", "summary": "公开摘要",
            "cost_price": 98.765, "shares": 4321,
        })
        cp_pl = subprocess.run([
            sys.executable, script, "emit",
            "--payload-file", str(bad_payload), "--dry-run", "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        pl_res = json.loads(cp_pl.stdout)
        self.assertEqual((cp_pl.returncode, pl_res["blocked"], pl_res["dry_run"]), (2, True, True))
        self.assertNotIn("98.765", cp_pl.stdout)
        self.assertNotIn("4321", cp_pl.stdout)
        self.assertFalse((tl_dir / "2026-12-30.jsonl").exists())

        # Public catalyst prose must be 100% allowed.
        for idx, text in enumerate(("碳酸锂报价 85,000元/吨", "每10股派3元", "涨停封单 50,000手", "公募重仓AI")):
            with self.subTest(public=text):
                cp_pub = subprocess.run([
                    sys.executable, script, "emit",
                    "--trade-date", "2026-12-30", "--slot", "07:30",
                    "--dedupe-key", f"pub:{idx}",
                    "--title", "公开催化", "--summary", text,
                    "--timeline-dir", str(tl_dir),
                ], capture_output=True, text=True)
                self.assertEqual((cp_pub.returncode, json.loads(cp_pub.stdout)["written"]), (0, True), cp_pub.stdout + cp_pub.stderr)

    def test_emit_payload_file_symlink_traversal_and_invalid_artifact_url(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "emit_payload"

        # Valid payload file merged with explicit CLI override; unknown benign key dropped.
        payload_path = self.root / "emit_ok.json"
        _write_json(payload_path, {
            "trade_date": "2026-12-30", "slot": "07:30", "source": "pre_market_brief",
            "title": "文件标题", "summary": "文件摘要", "extra_benign": "ignored",
            "tickers": [{"code": "002268", "name": "电科网安", "trigger_price": 30.0}],
            "boards": [{"code": "885459.TI", "name": "网络安全", "trigger_chg_pct": 1.1}],
        })
        cp_ok = subprocess.run([
            sys.executable, script, "emit",
            "--payload-file", str(payload_path),
            "--title", "CLI 覆盖标题",
            "--artifact-url", "https://u:p@host/report",
            "--ticker", "002268:电科网安:31.5:28.1:watch",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_ok.returncode, 0, cp_ok.stderr + cp_ok.stdout)
        row = _read_jsonl(tl_dir / "2026-12-30.jsonl")[0]
        self.assertEqual((row["title"], row["summary"], row["artifact_url"]), ("CLI 覆盖标题", "文件摘要", None))
        self.assertEqual(row["tickers"][0]["trigger_price"], 31.5)
        self.assertNotIn("extra_benign", row)

        # Other invalid artifact URLs sanitized to None.
        for idx, bad_url in enumerate(("http://share.orca.dev/a", "https://share.orca.dev/a b")):
            cp_u = subprocess.run([
                sys.executable, script, "emit",
                "--trade-date", "2026-12-30", "--slot", "09:26",
                "--dedupe-key", f"url:{idx}", "--title", "URL 清洗", "--summary", "公开观察",
                "--artifact-url", bad_url, "--timeline-dir", str(tl_dir),
            ], capture_output=True, text=True)
            self.assertEqual(cp_u.returncode, 0)
        url_rows = [r for r in _read_jsonl(tl_dir / "2026-12-30.jsonl") if str(r["dedupe_key"]).startswith("url:")]
        self.assertTrue(all(r["artifact_url"] is None for r in url_rows))

        # Symlink payload file refused.
        sym_payload = self.root / "sym_payload.json"
        sym_payload.symlink_to(payload_path)
        cp_sym = subprocess.run([
            sys.executable, script, "emit",
            "--payload-file", str(sym_payload), "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertNotEqual(cp_sym.returncode, 0)

        # Invalid trade_date (traversal / calendar) and invalid slot refused.
        for bad_args in (
            ["--trade-date", "../evil", "--slot", "07:30"],
            ["--trade-date", "2026-02-30", "--slot", "07:30"],
            ["--trade-date", "2026-12-30", "--slot", "25:99"],
        ):
            cp_bad = subprocess.run([
                sys.executable, script, "emit", *bad_args,
                "--title", "非法参数", "--summary", "应拒绝",
                "--timeline-dir", str(tl_dir),
            ], capture_output=True, text=True)
            self.assertNotEqual(cp_bad.returncode, 0, bad_args)

    def test_dual_env_intraday_and_timeline_dir_consistency(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        env_rt = self.root / "dual_rt"
        env_tl = self.root / "dual_tl"
        other_rt = self.root / "other_rt"
        env_override = {
            **os.environ,
            "MODEBOT_INTRADAY_DIR": str(env_rt),
            "MODEBOT_TIMELINE_DIR": f"  {env_tl}  ",
        }
        env_override.pop("MODEBOT_SENTINEL_DIR", None)

        with patch.dict(os.environ, env_override, clear=True):
            self.assertEqual(rtf.resolve_timeline_dir(), env_tl.resolve())
            self.assertEqual(rtf.resolve_timeline_dir(runtime_dir=env_rt), env_tl.resolve())

            # state_chain hook (default runtime_dir -> env_rt)
            rsc.append_observation(_make_state_obs(slot="10:30"))
            # sentinel hook (default state_dir/runtime_dir -> env_rt/sentinel)
            _stage_in_flight_event(
                env_rt / "sentinel", event_id="dual_ack", event_type="market_light_shift",
                payload={"from_light": "yellow", "to_light": "red", "trigger_reason": "p90_ice_point"},
                cooldown_key="light:dual",
            )
            rc, _ = ris.ack_event(event_id="dual_ack", status="delivered", lease_token="tok_test_1")
            self.assertEqual(rc, 0)
            # emit CLI (inherits dual env)
            cp = subprocess.run([
                sys.executable, script, "emit",
                "--trade-date", "2026-12-30", "--slot", "07:30",
                "--timestamp", "2026-12-30T07:30:00+08:00",
                "--source", "pre_market_brief", "--title", "07:30 双环境变量",
                "--summary", "与 hook 写入同一时间轴目录",
            ], capture_output=True, text=True, env=env_override)
            self.assertEqual(cp.returncode, 0, cp.stderr + cp.stdout)

            # Custom runtime_dir distinct from MODEBOT_INTRADAY_DIR still isolates to other_rt/timeline.
            self.assertEqual(rtf.resolve_timeline_dir(runtime_dir=other_rt), (other_rt / "timeline").resolve())

        self.assertFalse((env_rt / "timeline").exists())
        rows = _read_jsonl(env_tl / "2026-12-30.jsonl")
        self.assertEqual(len(rows), 3)
        self.assertEqual(
            [r["dedupe_key"] for r in rows],
            ["scheduled:2026-12-30:07:30", "sentinel:dual_ack", "state_chain:2026-12-30:10:30"],
        )

        # Whitespace-only MODEBOT_TIMELINE_DIR falls back to MODEBOT_INTRADAY_DIR/timeline.
        with patch.dict(os.environ, {"MODEBOT_INTRADAY_DIR": str(env_rt), "MODEBOT_TIMELINE_DIR": "   "}, clear=False):
            self.assertEqual(rtf.resolve_timeline_dir(), (env_rt / "timeline").resolve())

    # ------------------------------------------------------------------ PR #237 EGM Round-1 Regressions

    def test_egm_r1_public_magnitude_prose_allow_and_private_no_bypass(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "egm_r1_prose"

        public_cases = (
            "碳酸锂成本降至5.2万元/吨",
            "硅料现金成本4.2万元/吨",
            "电池单瓦成本0.45元/W",
            "大股东减持持股500万股",
            "北向持股增加120万股",
            "拟回购1.2万股",
            "封单3.5千手",
        )
        for idx, text in enumerate(public_cases):
            with self.subTest(public=text):
                cp = subprocess.run([
                    sys.executable, script, "emit",
                    "--trade-date", "2026-12-30", "--slot", "07:30",
                    "--dedupe-key", f"r1pub:{idx}",
                    "--title", "早盘公开催化", "--summary", text,
                    "--timeline-dir", str(tl_dir),
                ], capture_output=True, text=True)
                self.assertEqual((cp.returncode, json.loads(cp.stdout)["written"]), (0, True), cp.stdout + cp.stderr)

        private_cases = (
            "实盘持仓 5.2万元",
            "可卖 1.2万股",
            "我的持仓 5000股",
            "成本 26.54",
            "公募看好我的持仓5000股",
            "大股东减持我的持仓5000股",
        )
        for idx, text in enumerate(private_cases):
            with self.subTest(private=text):
                cp = subprocess.run([
                    sys.executable, script, "emit",
                    "--trade-date", "2026-12-30", "--slot", "07:30",
                    "--dedupe-key", f"r1priv:{idx}",
                    "--title", "私域拦截回归", "--summary", text,
                    "--timeline-dir", str(tl_dir),
                ], capture_output=True, text=True)
                res = json.loads(cp.stdout)
                self.assertEqual((cp.returncode, res["written"], res["blocked"], res["reason"]), (2, False, True, "privacy_blocked"), cp.stdout + cp.stderr)
                self.assertNotIn(text, cp.stdout)
                self.assertNotIn(text, cp.stderr)

    def test_egm_r1_artifact_url_parity_no_echo_and_ticker_roles(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "egm_r1_sec"

        # CLI artifact_url carrying private query param must hard-block exit 2 (no echo, not written).
        cp_url_priv = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--title", "链接隐私测试", "--summary", "公开摘要",
            "--artifact-url", "https://share.orca.dev/r?account_id=ACC1",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        res_url_priv = json.loads(cp_url_priv.stdout)
        self.assertEqual((cp_url_priv.returncode, res_url_priv["blocked"], res_url_priv["reason"]), (2, True, "privacy_blocked"))
        self.assertNotIn("ACC1", cp_url_priv.stdout + cp_url_priv.stderr)
        self.assertFalse((tl_dir / "2026-12-30.jsonl").exists())

        # Purely malformed schemes/creds sanitize to None with exit 0.
        for idx, bad_url in enumerate(("javascript:alert(1)", "https://u:p@host/report")):
            cp_u = subprocess.run([
                sys.executable, script, "emit",
                "--trade-date", "2026-12-30", "--slot", "09:26",
                "--dedupe-key", f"r1url:{idx}",
                "--title", "链接格式清洗", "--summary", "公开观察",
                "--artifact-url", bad_url, "--timeline-dir", str(tl_dir),
            ], capture_output=True, text=True)
            self.assertEqual(cp_u.returncode, 0, cp_u.stdout + cp_u.stderr)
        rows = _read_jsonl(tl_dir / "2026-12-30.jsonl")
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["artifact_url"] is None for r in rows))

        # Invalid slot with private text: privacy gate fires FIRST (exit 2, no raw echo).
        cp_slot_priv = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "25:99 实盘持仓 5.2万元",
            "--title", "槽位隐私", "--summary", "公开摘要",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        res_slot_priv = json.loads(cp_slot_priv.stdout)
        self.assertEqual((cp_slot_priv.returncode, res_slot_priv["blocked"]), (2, True))
        self.assertNotIn("5.2万元", cp_slot_priv.stdout + cp_slot_priv.stderr)

        # Invalid slot with sentinel string: format failure exit 1, stderr must NOT echo raw input.
        cp_slot_raw = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "25:99_RAW_SECRET_9988",
            "--title", "槽位格式", "--summary", "公开摘要",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_slot_raw.returncode, 1)
        self.assertNotIn("25:99_RAW_SECRET_9988", cp_slot_raw.stdout + cp_slot_raw.stderr)

        # String ticker spec with invalid code + disallowed role blocked exit 2 without echoing role.
        cp_str_role = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "09:26",
            "--title", "字符串角色拦截", "--summary", "公开摘要",
            "--ticker", "999999:测试:1:2:holding",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        res_str_role = json.loads(cp_str_role.stdout)
        self.assertEqual((cp_str_role.returncode, res_str_role["blocked"]), (2, True))
        self.assertIn("timeline-private-role:disallowed", res_str_role["privacy_hits"])
        self.assertNotIn("holding", cp_str_role.stdout + cp_str_role.stderr)

        # Payload dict ticker with empty role="" must NOT be silently laundered to "watch".
        empty_role_pl = self.root / "empty_role.json"
        _write_json(empty_role_pl, {
            "trade_date": "2026-12-30", "slot": "09:26",
            "title": "空角色测试", "summary": "公开摘要",
            "tickers": [{"code": "002268", "name": "电科网安", "role": ""}],
        })
        cp_er = subprocess.run([
            sys.executable, script, "emit",
            "--payload-file", str(empty_role_pl), "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        res_er = json.loads(cp_er.stdout)
        self.assertEqual((cp_er.returncode, res_er["blocked"]), (2, True))
        self.assertIn("timeline-private-role:disallowed", res_er["privacy_hits"])

    def test_egm_r1_resolve_timeline_dir_fail_closed_and_dirty_env(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        isolated_rt = self.root / "valid_iso_rt"
        env_tl = self.root / "dirty_env_tl"

        # Empty/whitespace explicit timeline_dir or runtime_dir must fail-closed.
        with self.assertRaises(ValueError):
            rtf.resolve_timeline_dir("")
        with self.assertRaises(ValueError):
            rtf.resolve_timeline_dir("   ")
        with self.assertRaises(ValueError):
            rtf.resolve_timeline_dir(runtime_dir="")
        with self.assertRaises(ValueError):
            rtf.resolve_timeline_dir(runtime_dir="   ")

        cp_empty = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--title", "空路径拦截", "--summary", "不应回退生产目录",
            "--timeline-dir", "",
        ], capture_output=True, text=True)
        self.assertEqual(cp_empty.returncode, 1)

        # Dirty MODEBOT_INTRADAY_DIR (inside git repo) must NOT break explicit valid isolated runtime_dir.
        for tl_env_val in (str(env_tl), ""):
            with self.subTest(env_timeline=tl_env_val):
                with patch.dict(os.environ, {"MODEBOT_INTRADAY_DIR": str(SKILL_DIR), "MODEBOT_TIMELINE_DIR": tl_env_val}, clear=False):
                    self.assertEqual(rtf.resolve_timeline_dir(runtime_dir=isolated_rt), (isolated_rt / "timeline").resolve())
                    res = rtf.append_timeline_event(
                        _make_base_record(dedupe_key=f"dirty:{bool(tl_env_val)}"),
                        runtime_dir=isolated_rt,
                    )
                    self.assertTrue(res["written"])
        self.assertFalse(env_tl.exists())

    def test_egm_r1_dry_run_dedupe_ws_and_exit_codes(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "egm_r1_dry"

        # Multi-space dedupe_key must normalize consistently and NOT trigger truncated_by_cap.
        cp_ws = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--dedupe-key", "a  b",
            "--title", "空白归一化", "--summary", "验证连续空白键",
            "--timeline-dir", str(tl_dir), "--dry-run",
        ], capture_output=True, text=True)
        ws_res = json.loads(cp_ws.stdout)
        self.assertEqual((cp_ws.returncode, ws_res["written"], ws_res["dry_run"], ws_res["would_write"], ws_res["dedupe_key"]), (0, False, True, True, "a b"))
        self.assertIsNone(ws_res["reason"])

        # Write then --dry-run --no-replace returns exit 0, would_write=False, duplicate_dedupe_key.
        cp_w = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--dedupe-key", "a  b",
            "--title", "空白归一化", "--summary", "实际写入",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual((cp_w.returncode, json.loads(cp_w.stdout)["written"]), (0, True))
        cp_dup = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--dedupe-key", "a  b",
            "--title", "空白归一化", "--summary", "重复预演",
            "--no-replace", "--timeline-dir", str(tl_dir), "--dry-run",
        ], capture_output=True, text=True)
        dup_res = json.loads(cp_dup.stdout)
        self.assertEqual((cp_dup.returncode, dup_res["would_write"], dup_res["reason"]), (0, False, "duplicate_dedupe_key"))

        # --dry-run hitting privacy returns would_write=False, dry_run=True, blocked=True, exit 2.
        cp_priv = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "07:30",
            "--title", "隐私预演", "--summary", "实盘持仓 5.2万元",
            "--timeline-dir", str(tl_dir), "--dry-run",
        ], capture_output=True, text=True)
        priv_res = json.loads(cp_priv.stdout)
        self.assertEqual((cp_priv.returncode, priv_res["dry_run"], priv_res["would_write"], priv_res["blocked"]), (2, True, False, True))

        # --dry-run hitting record_too_large returns exit 1.
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with patch.object(rtf, "MAX_DAILY_BYTES", 50), redirect_stdout(buf):
            rc = rtf.main([
                "emit", "--trade-date", "2026-12-30", "--slot", "07:30",
                "--title", "超大记录", "--summary", "超过上限的摘要内容",
                "--timeline-dir", str(tl_dir), "--dry-run",
            ])
        big_res = json.loads(buf.getvalue())
        self.assertEqual((rc, big_res["dry_run"], big_res["would_write"], big_res["reason"]), (1, True, False, "record_too_large"))

    def test_egm_r1_payload_boundaries_ticker_nums_missing_args_and_slots(self) -> None:
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        tl_dir = self.root / "egm_r1_edge"

        # Invalid JSON (with sentinel literal not echoed), non-dict array, oversized payload file.
        bad_json = self.root / "bad.json"
        bad_json.write_text("{BAD_SENTINEL_XYZ_777", encoding="utf-8")
        cp_bj = subprocess.run([sys.executable, script, "emit", "--payload-file", str(bad_json), "--timeline-dir", str(tl_dir)], capture_output=True, text=True)
        self.assertEqual(cp_bj.returncode, 1)
        self.assertNotIn("BAD_SENTINEL_XYZ_777", cp_bj.stdout + cp_bj.stderr)

        arr_json = self.root / "arr.json"
        arr_json.write_text("[]", encoding="utf-8")
        cp_arr = subprocess.run([sys.executable, script, "emit", "--payload-file", str(arr_json), "--timeline-dir", str(tl_dir)], capture_output=True, text=True)
        self.assertEqual(cp_arr.returncode, 1)

        big_json = self.root / "big.json"
        big_json.write_text(json.dumps({"trade_date": "2026-12-30", "slot": "07:30", "title": "大", "summary": "x" * 200}), encoding="utf-8")
        import io
        from contextlib import redirect_stderr
        err_buf = io.StringIO()
        with patch.object(rtf, "MAX_DAILY_BYTES", 128), redirect_stderr(err_buf):
            rc_big = rtf.main(["emit", "--payload-file", str(big_json), "--timeline-dir", str(tl_dir)])
        self.assertEqual(rc_big, 1)

        # Ticker NaN / inf / sub-epsilon (0.00001, 0.00004) sanitize cleanly to None.
        cp_num = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "close",
            "--title", "收盘观察", "--summary", "数值边界清洗",
            "--ticker", "002268:电科网安:NaN:inf",
            "--ticker", "300750:宁德时代:0.00001:0.00004",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_num.returncode, 0, cp_num.stdout + cp_num.stderr)
        row = _read_jsonl(tl_dir / "2026-12-30.jsonl")[0]
        self.assertEqual(row["dedupe_key"], "scheduled:2026-12-30:15:00")
        self.assertIn("slot_1500", row["tags"])
        for tk in row["tickers"]:
            self.assertIsNone(tk["trigger_price"])
            self.assertIsNone(tk["ma10"])

        # Full-width digits rejected (re.ASCII).
        cp_fw = subprocess.run([
            sys.executable, script, "emit",
            "--trade-date", "2026-12-30", "--slot", "０７:３０",
            "--title", "全角槽位", "--summary", "应拒绝",
            "--timeline-dir", str(tl_dir),
        ], capture_output=True, text=True)
        self.assertEqual(cp_fw.returncode, 1)

        # Missing required fields exit 1.
        base_args = {"--trade-date": "2026-12-30", "--slot": "07:30", "--title": "标题", "--summary": "摘要"}
        for missing in base_args:
            cmd = [sys.executable, script, "emit", "--timeline-dir", str(tl_dir)]
            for k, v in base_args.items():
                if k != missing:
                    cmd.extend([k, v])
            cp_m = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(cp_m.returncode, 1, f"expected exit 1 when missing {missing}")

    # ------------------------------------------------------------------ Item 361 Part 3: Top leaders, catalyst names, P2 shorthand regex

    def _start_stub_server(self, handler_fn: Any) -> tuple[http.server.ThreadingHTTPServer, str]:
        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                status, body = handler_fn(self.path)
                if status is None:
                    return
                raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        host, port = srv.server_address
        return srv, f"http://{host}:{port}"

    def _closed_loopback_url(self) -> str:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        return f"http://127.0.0.1:{port}"

    def _write_membership_cache(self, rows: dict[str, Any]) -> Path:
        cache_dir = self.root / "stock_board_cache"
        cache_path = cache_dir / "membership-index.json"
        _write_json(cache_path, {
            "version": 1,
            "source": "hithink-finance",
            "synced_at": "2026-12-30T09:00:00+08:00",
            "partial": False,
            "warnings": [],
            "rows": rows,
        })
        return cache_path

    def test_select_board_top_leaders_filters_and_sorts(self) -> None:
        rows = [
            {"symbol": "300001.SZ", "name": "ST样本股", "price": 10.0, "change_pct": 19.9, "amount": 9e8, "status": "ok"},
            {"symbol": "300002.SZ", "name": "*ST样本股", "price": 5.0, "change_pct": 18.0, "amount": 9e8, "status": "ok"},
            {"symbol": "300003.SZ", "name": "SST样本", "price": 6.0, "change_pct": 17.0, "amount": 9e8, "status": "ok"},
            {"symbol": "300004.SZ", "name": "ＳＴ全角", "price": 7.0, "change_pct": 16.0, "amount": 9e8, "status": "ok"},
            {"symbol": "300005.SZ", "name": "样本退", "price": 1.0, "change_pct": 15.0, "amount": 9e8, "status": "ok"},
            {"symbol": "300006.SZ", "name": "PT样本", "price": 2.0, "change_pct": 14.0, "amount": 9e8, "status": "ok"},
            {"symbol": "884310.TI", "name": "板块代码误混", "price": 100.0, "change_pct": 13.0, "amount": 9e8, "status": "ok"},
            {"symbol": "999999", "name": "无效代码", "price": 10.0, "change_pct": 12.0, "amount": 9e8, "status": "ok"},
            {"symbol": "300007.SZ", "name": "缺涨幅", "price": 10.0, "change_pct": None, "amount": 9e8, "status": "ok"},
            {"symbol": "300008.SZ", "name": "布尔涨幅", "price": 10.0, "change_pct": True, "amount": 9e8, "status": "ok"},
            {"symbol": "300009.SZ", "name": "NaN涨幅", "price": 10.0, "change_pct": float("nan"), "amount": 9e8, "status": "ok"},
            {"symbol": "300010.SZ", "name": "300010", "price": 10.0, "change_pct": 11.0, "amount": 9e8, "status": "ok"},
            {"symbol": "300011.SZ", "name": "停牌零成交", "price": 10.0, "change_pct": 10.5, "amount": 0.0, "status": "ok"},
            {"symbol": "300012.SZ", "name": "停牌零价", "price": 0.0, "change_pct": 10.4, "amount": 5e8, "status": "ok"},
            {"symbol": "300013.SZ", "name": "异常跌百", "price": 1.0, "change_pct": -100.0, "amount": 5e8, "status": "ok"},
            {"symbol": "300014.SZ", "name": "状态异常", "price": 10.0, "change_pct": 10.2, "amount": 5e8, "status": "unavailable"},
            {"symbol": "300015.SZ", "name": "BEST科技", "price": 22.0, "change_pct": 9.1, "amount": 4e9, "status": "ok"},
            {"symbol": "300750.SZ", "name": "宁德时代", "price": 210.5, "change_pct": 6.2, "amount": 8e9, "status": "ok"},
            {"symbol": "002460.SZ", "name": "赣锋锂业", "price": 45.2, "change_pct": 6.2, "amount": 5e9, "status": "ok"},
            {"symbol": "603799.SH", "name": "华友钴业", "price": 38.0, "change_pct": 8.45, "amount": 3e9, "status": "ok"},
            {"symbol": "603799.SH", "name": "华友钴业", "price": 38.0, "change_pct": 8.45, "amount": 1e9, "status": "ok"},
            {"symbol": "002466.SZ", "name": "天齐锂业", "price": 40.0, "change_pct": 4.1, "amount": 2e9, "status": "ok"},
        ]
        self.assertFalse(rsct.is_st_delisting_or_pt_name("BEST科技"))
        self.assertFalse(rsct.is_st_delisting_or_pt_name("APT电子"))
        self.assertTrue(rsct.is_st_delisting_or_pt_name("XD*ST华信"))
        self.assertTrue(rsct.is_st_delisting_or_pt_name("PT水仙"))
        self.assertTrue(rsct.is_st_delisting_or_pt_name("SST前锋"))
        self.assertTrue(rsct.is_st_delisting_or_pt_name("退市海润"))
        leaders = rsct.select_board_top_leaders(rows, limit=3, allowed_statuses=frozenset({"ok"}))
        self.assertEqual([r["code"] for r in leaders], ["300015.SZ", "603799.SH", "300750.SZ"])
        self.assertEqual([r["name"] for r in leaders], ["BEST科技", "华友钴业", "宁德时代"])
        self.assertTrue(all(r["role"] == "sector_leader" for r in leaders))
        self.assertEqual(rsct.format_top_leaders_line(leaders), "BEST科技(+9.1%)、华友钴业(+8.4%)、宁德时代(+6.2%)")
        self.assertEqual(rsct.format_top_leaders_line([]), "")

    def test_fetch_board_top_leaders_cache_batch_fallback_and_ssrf_guards(self) -> None:
        # Build local membership-index.json with concept 885459.TI (120 valid non-ST + 2 ST) and industry 884999.TI.
        cache_rows: dict[str, Any] = {
            "300001.SZ": {"name": "ST过滤股", "industry": [{"code": "884999.TI", "name": "回退行业"}], "concept": [{"code": "885459.TI", "name": "网络安全"}]},
            "300002.SZ": {"name": "退市样本", "industry": [], "concept": [{"code": "885459.TI", "name": "网络安全"}]},
            "300015.SZ": {"name": "BEST科技", "industry": [{"code": "884999.TI", "name": "回退行业"}], "concept": [{"code": "885459.TI", "name": "网络安全"}]},
        }
        for i in range(119):
            c = f"00{i:04d}.SZ"
            cache_rows[c] = {"name": f"样本{i:03d}", "industry": [], "concept": [{"code": "885459.TI", "name": "网络安全"}]}
        cache_path = self._write_membership_cache(cache_rows)
        sym_cache = self.root / "sym_membership.json"
        sym_cache.symlink_to(cache_path)

        seen_paths: list[str] = []

        def _handler(path: str) -> tuple[int, Any]:
            seen_paths.append(path)
            if path.startswith("/api/rotation/boards/884310.TI"):
                return 200, {"rows": [{"symbol": "300750.SZ", "name": "宁德时代", "price": 210.0, "change_pct": 7.3, "amount": 9e9, "status": "valid"}]}
            if path.startswith("/api/rotation/boards/884999.TI"):
                return 424, {"error": "member_detail_not_retained"}
            if path.startswith("/api/rotation/boards/884998.TI"):
                return 503, {"error": "warming"}
            if path.startswith("/api/rotation/boards/884997.TI"):
                return 404, {"error": "missing"}
            if path.startswith("/api/quotes/batch?codes="):
                raw_codes = path.split("codes=", 1)[1].split(",")
                quotes: dict[str, Any] = {}
                for idx, code in enumerate(raw_codes):
                    if code == "300015.SZ":
                        quotes[code] = {"code": code, "name": "BEST科技", "price": 22.0, "change_pct": 9.8, "amount": 5e9, "status": "ok"}
                    elif code == "000118.SZ":
                        quotes[code] = {"code": code, "name": "样本118", "price": 15.0, "change_pct": 8.2, "amount": 4e9, "status": "ok"}
                    elif code == "000005.SZ":
                        quotes[code] = {"code": code, "name": "停牌零额", "price": 10.0, "change_pct": 9.9, "amount": 0.0, "status": "ok"}
                    elif code == "000006.SZ":
                        quotes[code] = {"code": code, "name": "无效状态", "price": 10.0, "change_pct": 9.7, "amount": 1e9, "status": "unavailable"}
                    else:
                        quotes[code] = {"code": code, "name": None, "price": 10.0, "change_pct": round((idx % 5) + 0.1, 2), "amount": 1e8, "status": "ok"}
                return 200, {"schema_version": 1, "quotes": quotes}
            return 404, {"error": "not found"}

        srv, base_url = self._start_stub_server(_handler)
        try:
            self._guard_leaders.stop()
            self._guard_rsct_http.stop()
            try:
                # 1) industry prefers /api/rotation/boards/{code} (status == 'valid').
                ind_ok = rsct.fetch_board_top_leaders("884310.TI", universe="industry", base_url=base_url, timeout=1.0, membership_index_path=cache_path)
                self.assertEqual([r["code"] for r in ind_ok], ["300750.SZ"])

                # 2) industry 424 falls back to membership-index.json + /api/quotes/batch (never /api/stocks!).
                ind_fb = rsct.fetch_board_top_leaders("884999.TI", universe="industry", base_url=base_url, timeout=1.0, membership_index_path=cache_path)
                self.assertEqual([r["code"] for r in ind_fb], ["300015.SZ"])

                # 3) industry 503/404 with missing cache fails open cleanly to [].
                self.assertEqual(rsct.fetch_board_top_leaders("884998.TI", universe="industry", base_url=base_url, timeout=0.5), [])
                self.assertEqual(rsct.fetch_board_top_leaders("884997.TI", universe="industry", base_url=base_url, timeout=0.5), [])

                # 4) concept reads 120 non-ST members in 3 batches (50+50+20) via /api/quotes/batch and ranks top 3.
                con_ok = rsct.fetch_board_top_leaders("885459.TI", universe="concept", base_url=base_url, timeout=1.5, membership_index_path=cache_path)
                self.assertEqual([r["code"] for r in con_ok[:2]], ["300015.SZ", "000118.SZ"])
                self.assertEqual(len(con_ok), 3)
                # Ensure ST/suspended/unavailable excluded and 0 calls to /api/stocks.
                self.assertFalse(any(p.startswith("/api/stocks") for p in seen_paths))

                # 5) symlink cache refused, closed port / non-loopback / userinfo fail-open silently.
                self.assertEqual(rsct.fetch_board_top_leaders("885459.TI", universe="concept", base_url=base_url, timeout=0.5, membership_index_path=sym_cache), [])
                self.assertEqual(rsct.fetch_board_top_leaders("885459.TI", universe="concept", base_url=self._closed_loopback_url(), timeout=0.5, membership_index_path=cache_path), [])
                self.assertEqual(rsct.fetch_board_top_leaders("885459.TI", universe="concept", base_url="https://example.com", timeout=0.5, membership_index_path=cache_path), [])
                self.assertEqual(rsct.fetch_board_top_leaders("885459.TI", universe="concept", base_url="http://user:pass@127.0.0.1:18975", timeout=0.5, membership_index_path=cache_path), [])

                # 6) Budget exhaustion stops multi-batch fetching cleanly.
                batch_calls = 0

                def _slow_batch(_url: str, _t: float) -> dict[str, Any]:
                    nonlocal batch_calls
                    batch_calls += 1
                    time.sleep(0.35)
                    return {"quotes": {}}

                rsct.fetch_board_top_leaders(
                    "885459.TI", universe="concept", base_url=base_url, timeout=0.4,
                    http_fetcher=_slow_batch, membership_index_path=cache_path,
                )
                self.assertEqual(batch_calls, 1)
            finally:
                self._guard_rsct_http.start()
                self._guard_leaders.start()
        finally:
            srv.shutdown()
            srv.server_close()

        self.assertEqual(sum(1 for p in seen_paths if p.startswith("/api/quotes/batch?codes=") and "000118.SZ" in p), 1)
        self.assertFalse(any("/api/stocks" in p for p in seen_paths))

    def test_loopback_http_blocks_redirect_userinfo_oversize_and_ignores_proxy(self) -> None:
        class _RedirectHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:9/evil")
                    self.end_headers()
                    return
                if self.path == "/big":
                    raw = b'{"data":"' + b"x" * 2048 + b'"}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                raw = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        host, port = srv.server_address
        base_url = f"http://{host}:{port}"
        try:
            with self.assertRaises(RuntimeError):
                rrc.validate_loopback_base_url("http://u:p@127.0.0.1:18975")
            with self.assertRaises(RuntimeError):
                rrc.validate_loopback_base_url("https://example.com")
            self._guard_rrc_http.stop()
            try:
                with self.assertRaises(RuntimeError):
                    rrc.fetch_loopback_json(f"{base_url}/redir", timeout=1.0)
                with self.assertRaises(RuntimeError):
                    rrc.fetch_loopback_json(f"{base_url}/big", timeout=1.0, max_bytes=256)
                with patch.dict(os.environ, {"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1"}, clear=False):
                    self.assertEqual(rrc.fetch_loopback_json(f"{base_url}/ok", timeout=1.0), {"ok": True})
            finally:
                self._guard_rrc_http.start()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mainline_leaders_card_timeline_and_unlocked_fetch(self) -> None:
        rt = self.root / "leaders_rt"
        sn = rt / "sentinel"
        day = "2026-12-30"
        now = dt.datetime(2026, 12, 30, 10, 45, tzinfo=SHANGHAI)
        _write_json(rt / "calendar_2026.json", {
            "schema_version": 2, "year": 2026, "fetched_at": "2026-12-29T08:00:00+08:00",
            "source": "synthetic", "rolling_dates_iso": ["2026-12-28", "2026-12-29", day],
            "rolling_dates_compact": ["20261228", "20261229", "20261230"], "rolling_count": 3,
            "dates_iso": ["2026-12-28", "2026-12-29", day], "dates_compact": ["20261228", "20261229", "20261230"], "count": 3,
        })
        fa_db = self.root / "leaders_fa.db"
        conn = sqlite3.connect(fa_db)
        conn.executescript("""
            CREATE TABLE raw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, source_post_id TEXT, author_username TEXT, author_name TEXT, created_at TEXT, fetched_at TEXT, raw_json TEXT);
        """)
        utc_now = now.astimezone(dt.timezone.utc)
        for idx, author in enumerate(("a1", "a2")):
            conn.execute(
                "INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) VALUES ('x', ?, ?, ?, ?, ?, ?)",
                (f"p{idx}", author, author, (utc_now - dt.timedelta(minutes=5)).isoformat(), (utc_now - dt.timedelta(minutes=5)).isoformat(), json.dumps({"text": f"电池化学品 涨价催化 #{idx}"})),
            )
        conn.commit()
        conn.close()

        con_fn = lambda _u, _t: {"schema_version": 1, "snapshot_id": "cs1", "snapshot_time": (now - dt.timedelta(seconds=20)).isoformat(), "stale": False, "collection_error": None, "collection_state": "ready", "universe": "ths_concept", "window": {"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"}, "summary": {"strengthening": []}}
        ind_fn = lambda _u, _t: {
            "schema_version": 1, "snapshot_id": "is1", "snapshot_time": (now - dt.timedelta(seconds=20)).isoformat(),
            "stale": False, "collection_error": None, "collection_state": "ready", "universe": "ths_industry",
            "window": {"minutes": 15, "elapsed_minutes": 15.0, "provisional": False, "status": "confirmed"},
            "benchmark": {"code": "883957.TI", "name": "同花顺全A", "change_pct": -2.44, "status": "available", "missing_reason": None},
            "market_breadth": {"decliner_share_pct": 82.0, "coverage_pct": 99.8, "status": "supported", "missing_reason": None},
            "rows": [{"code": "884310.TI", "name": "电池化学品", "status": "strengthening", "amount": 15_630_000_000.0, "absolute_return_pct": 0.4, "relative_strength_pct": 0.9, "daily_change_pct": 3.2, "elapsed_minutes": 15.0, "missing_reason": None, "relative_strength_missing_reason": None, "breadth": {"decliner_share_pct": 20.9, "valid_quote_count": 43, "status": "supported", "missing_reason": None}}],
        }
        sentinel_lock_free: list[bool] = []
        leaders_fixture = [
            {"code": "603799.SH", "name": "华友钴业", "price": 38.0, "change_pct": 8.5, "amount": 3e9, "role": "sector_leader"},
            {"code": "300750.SZ", "name": "宁德时代", "price": 210.5, "change_pct": 6.2, "amount": 8e9, "role": "sector_leader"},
            {"code": "002460.SZ", "name": "赣锋锂业", "price": 45.2, "change_pct": 4.1, "amount": 5e9, "role": "sector_leader"},
        ]

        def _leaders_spy(code: str, universe: str | None, timeout: float) -> list[dict[str, Any]]:
            self.assertEqual((code, universe), ("884310.TI", "industry"))
            self.assertLessEqual(timeout, rsct.BOARD_LEADERS_MAX_TIMEOUT_SEC)
            fd = os.open(sn / ".sentinel.lock", os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
                sentinel_lock_free.append(True)
            finally:
                os.close(fd)
            return leaders_fixture

        rc, summary = ris.run_precheck(
            now=now, trade_date=day, state_dir=sn, runtime_dir=rt, finagent_db=fa_db,
            skip_positions=True, skip_market_light=True, skip_finagent=True,
            concept_rotation_fetcher=con_fn, industry_rotation_fetcher=ind_fn,
            board_leaders_fetcher=_leaders_spy,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(sentinel_lock_free, [True])
        self.assertEqual(summary["stats"]["degraded"], 0)

        crc, ev = ris.claim_event(now=now, state_dir=sn, runtime_dir=rt)
        self.assertEqual(crc, 0)
        assert ev is not None
        self.assertIn("核心领涨：华友钴业(+8.5%)、宁德时代(+6.2%)、赣锋锂业(+4.1%)", ev["rendered_card"])
        arc, ack = ris.ack_event(event_id=ev["event_id"], status="delivered", lease_token=ev["lease_token"], now=now, state_dir=sn, runtime_dir=rt)
        self.assertEqual((arc, ack["status"]), (0, "delivered"))

        rows = _read_jsonl(rt / "timeline" / f"{day}.jsonl")
        ml = rows[0]
        self.assertEqual(ml["category"], "sentinel_mainline")
        self.assertEqual([t["code"] for t in ml["tickers"]], ["603799.SH", "300750.SZ", "002460.SZ"])
        self.assertTrue(all(t["role"] == "sector_leader" and t["ma10"] is None for t in ml["tickers"]))
        self.assertIn("；核心领涨：华友钴业(+8.5%)、宁德时代(+6.2%)、赣锋锂业(+4.1%)", ml["summary"])
        self.assertIn("；红灯只观察不追高", ml["summary"])
        self.assertLessEqual(len(ml["summary"]), rtf.SUMMARY_MAX_LEN)

        # Empty leaders must NOT append trailing semicolon or card line.
        empty_ev = {
            "event_id": "ml_empty", "trade_date": day, "event_type": "sector_mainline_surge",
            "created_at": f"{day}T11:00:00+08:00",
            "payload": {"trigger_channel": "15m_concept_surge", "code": "885459.TI", "name": "网络安全", "daily_change_pct": 2.5, "relative_strength_pct": 1.3, "amount_yi": 68.0, "top_leaders": []},
        }
        built_empty = rtf.build_event_from_sentinel_event(empty_ev)
        assert built_empty is not None
        self.assertEqual(built_empty["tickers"], [])
        self.assertNotIn("核心领涨", built_empty["summary"])
        self.assertFalse(built_empty["summary"].endswith("；"))
        self.assertNotIn("核心领涨", rsct.render_sector_surge_card(empty_ev))

        # mirror_sentinel_delivered_event fetches leaders unlocked when payload lacks top_leaders.
        tl_dir = self.root / "ml_mirror_tl"
        rtf.ensure_private_dir(tl_dir)
        tl_lock_free: list[bool] = []
        raw_legacy_ml = {
            "event_id": "ml_legacy_fetch", "trade_date": day, "event_type": "sector_mainline_surge",
            "status": "delivered", "created_at": f"{day}T11:05:00+08:00",
            "payload": {"trigger_channel": "15m_concept_surge", "universe": "concept", "code": "885459.TI", "name": "网络安全", "daily_change_pct": 2.8, "relative_strength_pct": 1.4, "amount_yi": 75.0},
        }

        def _tl_leader_spy(code: str, universe: str | None, timeout: float) -> list[dict[str, Any]]:
            self.assertEqual((code, universe), ("885459.TI", "concept"))
            self.assertLessEqual(timeout, rsct.BOARD_LEADERS_MAX_TIMEOUT_SEC)
            lock_path = tl_dir / ".timeline.lock"
            if lock_path.exists():
                fd = os.open(lock_path, os.O_RDONLY)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(fd, fcntl.LOCK_UN)
                    tl_lock_free.append(True)
                finally:
                    os.close(fd)
            else:
                tl_lock_free.append(True)
            return leaders_fixture

        res_ml = rtf.mirror_sentinel_delivered_event(raw_legacy_ml, timeline_dir=tl_dir, board_leaders_fetcher=_tl_leader_spy)
        self.assertTrue(res_ml["written"])
        self.assertEqual(tl_lock_free, [True])
        self.assertEqual([t["role"] for t in _read_jsonl(tl_dir / f"{day}.jsonl")[0]["tickers"]], ["sector_leader", "sector_leader", "sector_leader"])

    def test_catalyst_name_enrichment_unlocked_priority_and_fallback(self) -> None:
        tl_dir = self.root / "cat_enrich_tl"
        day = "2026-12-30"

        # 1) Event already has name (with redundant code parens) -> 0 calls to fetcher, no double parens, title uses 6-digit code.
        called = 0

        def _should_not_call(codes: list[str], timeout: float) -> dict[str, str]:
            nonlocal called
            called += 1
            return {}

        ev_named = {
            "event_id": "cat_named", "trade_date": day, "event_type": "catalyst_alert", "status": "delivered",
            "created_at": f"{day}T10:10:00+08:00",
            "payload": {
                "match_kind": "symbol_or_alias",
                "matched_symbols": [{"code6": "000688", "name": "国城矿业(000688.SZ)", "is_held": True}],
                "excerpt": "公开催化摘要",
            },
        }
        r1 = rtf.mirror_sentinel_delivered_event(ev_named, timeline_dir=tl_dir, quote_name_fetcher=_should_not_call)
        self.assertTrue(r1["written"])
        self.assertEqual(called, 0)

        # 2) Multi-stock (1 invalid skipped, 1 named with parens, 1 missing) queries ONLY missing code and never misbinds top-level bare name.
        batch_paths: list[str] = []

        def _batch_handler(path: str) -> tuple[int, Any]:
            batch_paths.append(path)
            if path == "/api/quotes/batch?codes=300750.SZ":
                return 200, {"schema_version": 1, "quotes": {"300750.SZ": {"code": "300750.SZ", "name": "宁德时代", "status": "unavailable"}}}
            if path == "/api/quotes/batch?codes=000688.SZ":
                return 200, {"schema_version": 1, "quotes": {"000688.SZ": {"code": "000688.SZ", "name": "国城矿业", "status": "unavailable"}}}
            return 404, {"error": "not found"}

        srv, base_url = self._start_stub_server(_batch_handler)
        try:
            self._guard_tl_names.stop()
            self._guard_rtf_http.stop()
            try:
                ev_multi = {
                    "event_id": "cat_multi", "trade_date": day, "event_type": "catalyst_alert", "status": "delivered",
                    "created_at": f"{day}T10:12:00+08:00",
                    "payload": {
                        "name": "错误顶层裸名不应错绑",
                        "match_kind": "symbol_or_alias",
                        "matched_symbols": [
                            {"code6": "999999", "name": "无效代码"},
                            {"code6": "000688", "name": "国城矿业(000688)"},
                            {"code6": "300750", "name": "300750.SZ"},
                        ],
                        "excerpt": "多股简称补全测试",
                    },
                }
                r_multi = rtf.mirror_sentinel_delivered_event(ev_multi, timeline_dir=tl_dir, sector_heatmap_url=base_url)
                self.assertTrue(r_multi["written"])

                # 3) ack_event forwards sector_heatmap_url through to mirror_sentinel_delivered_event.
                sn = self.root / "ack_rt" / "sentinel"
                _stage_in_flight_event(
                    sn, event_id="cat_ack_url", event_type="catalyst_alert",
                    payload={"match_kind": "symbol_or_alias", "matched_symbols": [{"code6": "000688"}], "excerpt": "ack 透传"},
                    cooldown_key="catalyst:sym:000688",
                )
                arc, ack = ris.ack_event(
                    event_id="cat_ack_url", status="delivered", lease_token="tok_test_1",
                    state_dir=sn, runtime_dir=self.root / "ack_rt", sector_heatmap_url=base_url,
                )
                self.assertEqual((arc, ack["status"]), (0, "delivered"))
            finally:
                self._guard_rtf_http.start()
                self._guard_tl_names.start()
        finally:
            srv.shutdown()
            srv.server_close()

        # 4) Unreachable batch quotes -> safe fallback to 盘中催化：000688.SZ (still unlocked).
        lock_free: list[bool] = []

        def _failing_names(codes: list[str], timeout: float) -> dict[str, str]:
            self.assertEqual(codes, ["000688.SZ"])
            self.assertLessEqual(timeout, rtf.BATCH_QUOTE_NAMES_MAX_TIMEOUT_SEC)
            fd = os.open(tl_dir / ".timeline.lock", os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
                lock_free.append(True)
            finally:
                os.close(fd)
            raise TimeoutError("simulated timeout")

        ev_fallback = {
            "event_id": "cat_fallback", "trade_date": day, "event_type": "catalyst_alert", "status": "delivered",
            "created_at": f"{day}T10:20:00+08:00",
            "payload": {"match_kind": "symbol_or_alias", "matched_symbols": [{"code6": "000688"}], "excerpt": "超时回退测试"},
        }
        r3 = rtf.mirror_sentinel_delivered_event(ev_fallback, timeline_dir=tl_dir, quote_name_fetcher=_failing_names)
        self.assertTrue(r3["written"])
        self.assertEqual(lock_free, [True])

        self.assertIn("/api/quotes/batch?codes=300750.SZ", batch_paths)
        self.assertIn("/api/quotes/batch?codes=000688.SZ", batch_paths)
        rows = {r["dedupe_key"]: r for r in _read_jsonl(tl_dir / f"{day}.jsonl")}
        self.assertEqual(rows["sentinel:cat_named"]["title"], "盘中催化：国城矿业(000688)")
        self.assertEqual(rows["sentinel:cat_named"]["tickers"][0]["name"], "国城矿业")
        self.assertEqual(rows["sentinel:cat_multi"]["title"], "盘中催化：国城矿业(000688)")
        self.assertEqual([t["name"] for t in rows["sentinel:cat_multi"]["tickers"]], ["国城矿业", "宁德时代"])
        self.assertEqual(rows["sentinel:cat_fallback"]["title"], "盘中催化：000688.SZ")
        self.assertEqual(rows["sentinel:cat_fallback"]["tickers"][0]["name"], "")
        ack_rows = _read_jsonl(self.root / "ack_rt" / "timeline" / f"{day}.jsonl")
        self.assertEqual(ack_rows[0]["title"], "盘中催化：国城矿业(000688)")

    def test_mainline_secondary_clean_tiered_truncation_and_backfill_zero_http(self) -> None:
        day = "2026-12-30"
        # Secondary cleaning strips ST / private-dirty name without dropping entire mainline event.
        dirty_ev = {
            "event_id": "ml_dirty", "trade_date": day, "event_type": "sector_mainline_surge",
            "created_at": f"{day}T10:30:00+08:00",
            "payload": {
                "trigger_channel": "15m_concept_surge", "code": "885459.TI", "name": "网络安全",
                "daily_change_pct": 2.9, "relative_strength_pct": 1.6, "amount_yi": 88.0,
                "top_leaders": [
                    {"code": "300001.SZ", "name": "ST风险股", "price": 10.0, "change_pct": 9.9, "amount": 5e8},
                    {"code": "300002.SZ", "name": "成本85元", "price": 10.0, "change_pct": 8.0, "amount": 5e8},
                    {"code": "300003.SZ", "name": "盈利5万元", "price": 10.0, "change_pct": 7.8, "amount": 5e8},
                    {"code": "002268.SZ", "name": "电科网安", "price": 31.1, "change_pct": 7.2, "amount": 2e9},
                ],
            },
        }
        built_dirty = rtf.build_event_from_sentinel_event(dirty_ev)
        assert built_dirty is not None
        self.assertEqual([t["code"] for t in built_dirty["tickers"]], ["002268.SZ"])
        self.assertIn("核心领涨：电科网安(+7.2%)", built_dirty["summary"])
        card = rsct.render_sector_surge_card(dirty_ev)
        self.assertNotIn("ST风险股", card)
        self.assertNotIn("成本85元", card)
        self.assertNotIn("盈利5万元", card)
        self.assertIn("核心领涨：电科网安(+7.2%)", card)
        self.assertEqual(rtf.append_timeline_event(built_dirty, timeline_dir=self.timeline_dir)["written"], True)

        # Tiered 3 -> 2 -> 1 -> 0 leader degradation under SUMMARY_MAX_LEN=240 (zero mid-token truncation).
        leaders3 = [
            {"code": "603799.SH", "name": "华友钴业股份", "price": 38.0, "change_pct": 8.5, "amount": 3e9},
            {"code": "300750.SZ", "name": "宁德时代新能", "price": 210.5, "change_pct": 6.2, "amount": 8e9},
            {"code": "002460.SZ", "name": "赣锋锂业集团", "price": 45.2, "change_pct": 4.1, "amount": 5e9},
        ]
        # Craft board name lengths so 2 leaders fit, 1 leader fits, and 0 leaders fit cleanly.
        seen_counts: set[int] = set()
        for name_len in range(130, 215, 2):
            ev_long = {
                "event_id": f"ml_len_{name_len}", "trade_date": day, "event_type": "sector_mainline_surge",
                "created_at": f"{day}T10:35:00+08:00",
                "payload": {
                    "trigger_channel": "counter_trend_alpha", "code": "884310.TI", "name": "锂" * name_len,
                    "daily_change_pct": 3.2, "alpha_pct": 5.64, "amount_yi": 156.3,
                    "market_light": "red", "red_light_guard": True, "top_leaders": leaders3,
                },
            }
            rec = rtf.build_event_from_sentinel_event(ev_long)
            assert rec is not None
            s = rec["summary"]
            self.assertLessEqual(len(s), rtf.SUMMARY_MAX_LEN)
            self.assertTrue(s.endswith("；红灯只观察不追高"))
            if "；核心领涨：" in s:
                body_part = s.split("；红灯只观察不追高", 1)[0].split("；核心领涨：", 1)[1]
                items = body_part.split("、")
                self.assertTrue(all(it.endswith("%)") for it in items), s)
                seen_counts.add(len(items))
            else:
                self.assertNotIn("核心领涨", s)
                seen_counts.add(0)
        self.assertTrue({0, 1, 2, 3}.issubset(seen_counts), seen_counts)

        # Backfill executes ZERO loopback HTTP calls (all fail-loud loopback guards remain active).
        bf_sc = self.root / "bf_sc"
        bf_sn = self.root / "bf_sn"
        bf_tl = self.root / "bf_tl"
        bf_sc.mkdir(parents=True)
        _write_json(bf_sn / "archive" / "cat1.json", {
            "event_id": "bf_cat_1", "trade_date": day, "event_type": "catalyst_alert", "status": "delivered",
            "created_at": f"{day}T10:15:00+08:00",
            "payload": {"match_kind": "symbol_or_alias", "matched_symbols": [{"code6": "000688"}]},
        })
        _write_json(bf_sn / "archive" / "ml1.json", {
            "event_id": "bf_ml_1", "trade_date": day, "event_type": "sector_mainline_surge", "status": "delivered",
            "created_at": f"{day}T10:40:00+08:00",
            "payload": {"trigger_channel": "15m_concept_surge", "code": "885459.TI", "name": "网络安全", "daily_change_pct": 2.5},
        })
        bf_res = rtf.backfill_trade_date(day, state_chain_dir=bf_sc, sentinel_dir=bf_sn, timeline_dir=bf_tl)
        self.assertEqual(bf_res["written"], 2)

    def test_pr237_p2_thousands_separator_no_false_positive(self) -> None:
        public_texts = (
            "碳酸锂成本85,000元/吨",
            "碳酸锂成本1,234,567.89元/吨",
            "硅料成本42,000元/吨",
            "公司预计2026年盈利5亿元",
            "归母净利润盈利8,000万元",
        )
        for text in public_texts:
            with self.subTest(public=text):
                self.assertEqual(rtf.scan_timeline_privacy(text), [])
                res = rtf.append_timeline_event(
                    _make_base_record(summary=text, dedupe_key=f"p2pub:{text}"),
                    timeline_dir=self.timeline_dir,
                )
                self.assertTrue(res["written"], res)

        private_texts = (
            "盈利85,000元",
            "亏损12,500元",
            "收益5万元",
            "盈利5万元",
            "持仓成本85,000元",
            "成本85,000元",
            "成本12.5,300",
            "总资产120万元",
            "浮盈5万元",
            "实盘盈利5万元",
            "公司业绩好但我的实盘盈利5万元",
            "公司预计盈利5亿元，我亏损12,500元",
            "公司预计盈利5亿元，盈利85,000元",
            "买入成本12,345.67元",
        )
        for text in private_texts:
            with self.subTest(private=text):
                hits = rtf.scan_timeline_privacy(text)
                self.assertTrue(hits, f"expected privacy block for {text!r}")
                res = rtf.append_timeline_event(
                    _make_base_record(summary=text, dedupe_key=f"p2priv:{text}"),
                    timeline_dir=self.timeline_dir,
                )
                self.assertFalse(res["written"])
                self.assertTrue(res["blocked"])


if __name__ == "__main__":
    unittest.main()
