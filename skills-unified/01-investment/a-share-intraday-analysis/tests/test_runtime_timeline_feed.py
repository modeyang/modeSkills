"""Offline unit tests for runtime_timeline_feed.py and lock-free producer hooks."""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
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
            {
                "code": "002268.SZ",
                "name": "电科网安",
                "trigger_price": 31.13,
                "ma10": 27.82,
                "role": "watch",
            }
        ],
        "boards": [
            {"code": "885459.TI", "name": "网络安全", "trigger_chg_pct": 1.25}
        ],
        "artifact_url": "https://share.orca.dev/a/demo123",
        "dedupe_key": "state_chain:2026-12-30:10:30",
    }
    rec.update(overrides)
    return rec


def _make_state_obs(
    *,
    trade_date: str = "2026-12-30",
    slot: str = "11:30",
    market_light: str | None = None,
    extreme_panic: bool = False,
    red_hit: bool = False,
    artifact_url: str | None = None,
    flags_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    flags: dict[str, Any] = (
        dict(flags_override)
        if flags_override is not None
        else {
            "red_breadth_hit": red_hit,
            "red_relay_hit": False,
            "any_red_light_hit": red_hit,
        }
    )
    if market_light is not None:
        flags["market_light"] = market_light
    obs: dict[str, Any] = {
        "trade_date": trade_date,
        "captured_at": f"{trade_date}T{slot}:00+08:00",
        "mode": "close" if slot == "15:00" else "breadth",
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
            "raw_count": 5100,
            "valid_count": 5000,
            "null_count": 100,
            "up": 1200,
            "down": 3700,
            "flat": 100,
            "median_pct": -1.45,
            "down_ratio": 0.74,
            "turnover_yuan": 1.35e12,
        },
        "indices": [{"code": "000001.SH", "name": "上证指数", "change_pct": -0.82}],
        "pools": {"limit_up_count": 32, "limit_down_count": 18, "break_rate": 0.28},
        "sectors": {
            "industry": {
                "top": [{"code": "881281.TI", "name": "电池", "change_pct": 2.4}],
                "bottom": [],
                "count": 90,
            },
            "concept": {
                "top": [{"code": "885459.TI", "name": "网络安全", "change_pct": 1.6}],
                "bottom": [],
                "count": 300,
            },
        },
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
    sentinel_dir: Path,
    *,
    event_id: str,
    event_type: str,
    payload: dict[str, Any],
    trade_date: str = "2026-12-30",
    lease_token: str = "tok_test_1",
    retry_count: int = 0,
    cooldown_key: str = "pos:002268.SZ",
) -> dict[str, Any]:
    now_iso = f"{trade_date}T10:16:00+08:00"
    ev = {
        "schema_version": 1,
        "event_id": event_id,
        "trade_date": trade_date,
        "event_type": event_type,
        "dedupe_key": f"dedupe:{event_id}",
        "cooldown_key": cooldown_key,
        "cooldown_sec": 7200,
        "is_emergency": False,
        "consumes_quota": True,
        "status": "in_flight",
        "created_at": now_iso,
        "claimed_at": now_iso,
        "lease_token": lease_token,
        "retry_count": retry_count,
        "payload": payload,
    }
    _write_json(sentinel_dir / "events" / f"{event_id}.json", ev)
    return ev


class RuntimeTimelineFeedTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.timeline_dir = self.root / "timeline"
        self.state_dir = self.root / "state"
        self.sentinel_dir = self.state_dir / "sentinel"
        self._env_patch = patch.dict(
            os.environ,
            {
                "MODEBOT_TIMELINE_DIR": str(self.timeline_dir),
                "MODEBOT_INTRADAY_DIR": str(self.state_dir),
            },
            clear=False,
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmp.cleanup()

    # ------------------------------------------------------------------ Schema & M3 normalization

    def test_schema_v1_and_all_five_categories(self) -> None:
        obs = _make_state_obs(slot="11:30", extreme_panic=True, flags_override={})
        obs["watch_tickers"] = [
            {"code": "002268", "name": "电科网安", "trigger_price": 31.13, "ma10": 27.82, "role": "position"}
        ]
        ev_brief = rtf.build_event_from_state_chain(obs, "2026-12-30")
        assert ev_brief is not None
        self.assertEqual(ev_brief["category"], "scheduled_brief")
        self.assertIsNone(ev_brief["market_light"])
        self.assertIn("session_1130", ev_brief["tags"])
        self.assertIn("extreme_panic", ev_brief["tags"])
        self.assertEqual(ev_brief["tickers"][0]["code"], "002268.SZ")
        self.assertEqual(ev_brief["tickers"][0]["role"], "watch")
        self.assertEqual(set(ev_brief.keys()), set(rtf.SCHEMA_KEYS))

        ev_0926 = rtf.build_event_from_state_chain(_make_state_obs(slot="09:26"), "2026-12-30")
        ev_1500 = rtf.build_event_from_state_chain(_make_state_obs(slot="15:00"), "2026-12-30")
        assert ev_0926 is not None and ev_1500 is not None
        self.assertIn("09:26", ev_0926["title"])
        self.assertIn("15:00", ev_1500["title"])

        ev_def = rtf.build_event_from_sentinel_event({
            "event_id": "ev_def_1",
            "trade_date": "2026-12-30",
            "event_type": "position_defense",
            "created_at": "2026-12-30T10:16:00+08:00",
            "payload": {
                "thscode": "002268.SZ",
                "name": "电科网安",
                "cur": 31.13,
                "pct": -2.35,
                "ma10": 27.82,
                "drawdown_from_high_pct": 3.21,
                "regime_light": "黄灯",
                "conditions": [
                    {"type": "active_drawdown_from_high"},
                    {"type": "hard_stop_immediate"},
                    {"type": "profit_take_partial"},
                ],
            },
        })
        assert ev_def is not None
        self.assertEqual(ev_def["category"], "sentinel_defense")
        self.assertEqual(ev_def["market_light"], "yellow")
        self.assertEqual(ev_def["tags"], ["intraday_drawdown"])
        self.assertEqual(ev_def["tickers"][0]["role"], "watch")

        ev_light_red = rtf.build_event_from_sentinel_event({
            "event_id": "ev_light_1",
            "trade_date": "2026-12-30",
            "event_type": "market_light_shift",
            "created_at": "2026-12-30T10:20:00+08:00",
            "payload": {
                "from_light": "yellow",
                "to_light": "red_defense",
                "trigger_reason": "p90_ice_point",
                "decliner_share_pct": 85.2,
                "median_daily_return_pct": -2.4,
            },
        })
        ev_light_rep = rtf.build_event_from_sentinel_event({
            "event_id": "ev_light_2",
            "trade_date": "2026-12-30",
            "event_type": "market_light_change",
            "created_at": "2026-12-30T13:20:00+08:00",
            "payload": {
                "from_light": "红灯",
                "to_light": "yellow_intraday_repair",
                "trigger_reason": "consecutive_2_rounds_repair",
            },
        })
        assert ev_light_red is not None and ev_light_rep is not None
        self.assertEqual(ev_light_red["category"], "sentinel_light")
        self.assertEqual(ev_light_red["market_light"], "red")
        self.assertIn("extreme_panic", ev_light_red["tags"])
        self.assertEqual(ev_light_rep["market_light"], "yellow_intraday_repair")
        self.assertIn("intraday_repair", ev_light_rep["tags"])

        ev_cat = rtf.build_event_from_sentinel_event({
            "event_id": "ev_cat_1",
            "trade_date": "2026-12-30",
            "event_type": "catalyst_alert",
            "created_at": "2026-12-30T10:25:00+08:00",
            "payload": {
                "theme": "算力互联",
                "match_kind": "symbol_or_alias",
                "trigger_mode": "multi_author_30m",
                "distinct_authors_30m": 3,
                "matched_symbols": [{"code6": "300750", "is_held": True, "name": "宁德时代"}],
                "excerpt": "行业标准发布带来公开催化关注",
            },
        })
        ev_burst = rtf.build_event_from_sentinel_event({
            "event_id": "ev_cat_2",
            "trade_date": "2026-12-30",
            "event_type": "catalyst_burst",
            "created_at": "2026-12-30T10:26:00+08:00",
            "payload": {"theme": "电网设备", "excerpt": "公开订单招标放量"},
        })
        assert ev_cat is not None and ev_burst is not None
        self.assertEqual(ev_cat["category"], "sentinel_catalyst")
        self.assertEqual(ev_cat["tickers"][0]["code"], "300750.SZ")
        self.assertEqual(ev_cat["tickers"][0]["role"], "watch")
        self.assertNotIn("is_held", json.dumps(ev_cat, ensure_ascii=False))
        self.assertEqual(ev_burst["category"], "sentinel_catalyst")

        ev_4a = rtf.build_event_from_sentinel_event({
            "event_id": "ev_m_4a",
            "trade_date": "2026-12-30",
            "event_type": "sector_mainline_surge",
            "created_at": "2026-12-30T10:35:00+08:00",
            "payload": {
                "trigger_channel": "15m_concept_surge",
                "code": "885459.TI",
                "name": "网络安全",
                "daily_change_pct": 2.8,
                "relative_strength_pct": 1.6,
                "amount_yi": 72.5,
                "market_light": "yellow",
                "leaders": [{"code": "600519", "name": "示例龙头", "price": 120.5}],
            },
        })
        ev_4b = rtf.build_event_from_sentinel_event({
            "event_id": "ev_m_4b",
            "trade_date": "2026-12-30",
            "event_type": "sector_mainline_surge",
            "created_at": "2026-12-30T10:40:00+08:00",
            "payload": {
                "trigger_channel": "counter_trend_alpha",
                "code": "884310.TI",
                "name": "电池化学品",
                "daily_change_pct": 3.2,
                "alpha_pct": 5.64,
                "amount_yi": 156.3,
                "finagent_catalyst_count": 3,
                "market_light": "red",
                "red_light_guard": True,
                "leaders": [{"code": "300750", "name": "宁德时代", "price": 210.0}],
            },
        })
        assert ev_4a is not None and ev_4b is not None
        self.assertEqual(ev_4a["category"], "sentinel_mainline")
        self.assertIn("mainline_15m_surge", ev_4a["tags"])
        self.assertEqual(ev_4a["tickers"][0]["code"], "600519.SH")
        self.assertEqual(ev_4a["tickers"][0]["role"], "sector_leader")

        self.assertEqual(ev_4b["category"], "sentinel_mainline")
        self.assertIn("counter_trend_alpha", ev_4b["tags"])
        self.assertIn("red_light_guard", ev_4b["tags"])
        self.assertIn("红灯只观察不追高", ev_4b["summary"])
        self.assertEqual(ev_4b["tickers"][0]["code"], "300750.SZ")
        self.assertEqual(ev_4b["tickers"][0]["role"], "sector_leader")

    def test_market_light_normalization_map(self) -> None:
        cases = {
            "红灯": "red",
            "red_defense": "red",
            "黄灯": "yellow",
            "黄灯修复": "yellow_intraday_repair",
            "yellow_intraday_repair": "yellow_intraday_repair",
            "绿灯": "green",
            "unknown_color": None,
            "": None,
            None: None,
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(rtf.normalize_market_light(raw), expected)

    def test_m3_stock_code_normalization_prefixes(self) -> None:
        for pfx in ("60", "68", "90", "50", "51", "52", "56", "58"):
            self.assertEqual(rtf.normalize_stock_code(f"{pfx}1234"), f"{pfx}1234.SH")
        for pfx in ("00", "12", "15", "16", "18", "20", "30"):
            self.assertEqual(rtf.normalize_stock_code(f"{pfx}1234"), f"{pfx}1234.SZ")
        for pfx in ("43", "83", "87", "92"):
            self.assertEqual(rtf.normalize_stock_code(f"{pfx}1234"), f"{pfx}1234.BJ")
        self.assertEqual(rtf.normalize_stock_code("sz002268"), "002268.SZ")
        self.assertEqual(rtf.normalize_stock_code("002268.sz"), "002268.SZ")
        self.assertEqual(rtf.normalize_stock_code("sh600000"), "600000.SH")
        self.assertEqual(rtf.normalize_stock_code("bj920001"), "920001.BJ")
        for bad in ("399001", "885459", "400001", "610000", "12345", "002268.TI", ""):
            with self.subTest(bad=bad):
                self.assertIsNone(rtf.normalize_stock_code(bad))

    def test_m3_artifact_url_validation(self) -> None:
        self.assertEqual(
            rtf.sanitize_artifact_url("https://share.orca.dev/a/123"),
            "https://share.orca.dev/a/123",
        )
        rejected = [
            "http://share.orca.dev/a/123",
            "https://user:pass@share.orca.dev/a",
            "https://token@share.orca.dev/a",
            "https://@share.orca.dev/a",
            "https://:443/a",
            "https://share.orca.dev/a 1",
            "https://share.orca.dev/a\n2",
            "https://share.orca.dev/a?note=持仓成本10",
            "javascript:alert(1)",
            "",
            None,
        ]
        for url in rejected:
            with self.subTest(url=url):
                self.assertIsNone(rtf.sanitize_artifact_url(url))

    def test_m3_timestamp_validation_and_cst_conversion(self) -> None:
        self.assertEqual(rtf.parse_cst_timestamp("2026-12-30T02:30:00Z"), "2026-12-30T10:30:00+08:00")
        self.assertEqual(rtf.parse_cst_timestamp("2026-12-30T02:30:00+00:00"), "2026-12-30T10:30:00+08:00")
        self.assertEqual(rtf.parse_cst_timestamp("2026-12-30T10:30:00"), "2026-12-30T10:30:00+08:00")
        for bad_ts in ("not-a-ts", "2026-12-30", None, ""):
            with self.subTest(bad_ts=bad_ts):
                with self.assertRaises(ValueError):
                    rtf.append_timeline_event(_make_base_record(timestamp=bad_ts), timeline_dir=self.timeline_dir)
        # Historical date missing timestamp must be deterministic, not today's now().
        hist_ts = rtf._normalize_timestamp("bad", "2025-01-15", slot=None)
        self.assertEqual(hist_ts, "2025-01-15T00:00:00+08:00")

    # ------------------------------------------------------------------ Privacy red-lights (P0)

    def test_privacy_gate_blocks_all_private_patterns_fail_closed(self) -> None:
        dirty_summaries = [
            "关注持仓成本变化",
            "当前股数异常",
            "成交1000股观察",
            "注意浮亏风险",
            "控制仓位 50%",
            "来自账户 ID: A123",
            "涉及12,345 元金额",
            "字段 cost_price 异常",
            "字段 unrealized_pnl 异常",
            "参数 position_pct=40%",
            "参数 shares=500",
        ]
        for idx, text in enumerate(dirty_summaries):
            with self.subTest(text=text):
                res = rtf.append_timeline_event(
                    _make_base_record(summary=text, dedupe_key=f"priv:{idx}"),
                    timeline_dir=self.timeline_dir,
                )
                self.assertFalse(res["written"])
                self.assertTrue(res["blocked"])
                self.assertEqual(res["reason"], "privacy_blocked")
        self.assertFalse((self.timeline_dir / "2026-12-30.jsonl").exists())

        # Forbidden roles position / holding must be blocked.
        for bad_role in ("position", "holding"):
            res = rtf.append_timeline_event(
                _make_base_record(
                    dedupe_key=f"role:{bad_role}",
                    tickers=[{"code": "002268.SZ", "name": "电科网安", "trigger_price": 30.0, "ma10": 28.0, "role": bad_role}],
                ),
                timeline_dir=self.timeline_dir,
            )
            self.assertFalse(res["written"])
            self.assertTrue(res["blocked"])
            self.assertEqual(res["reason"], "privacy_blocked")

        # Benign English word "accounting" must not trigger account_id false positive.
        ok_res = rtf.append_timeline_event(
            _make_base_record(
                summary="公开季报 accounting 准则更新观察",
                dedupe_key="benign:accounting",
            ),
            timeline_dir=self.timeline_dir,
        )
        self.assertTrue(ok_res["written"])

    def test_position_defense_strips_all_dirty_private_fields(self) -> None:
        dirty_event = {
            "event_id": "ev_dirty_pos",
            "trade_date": "2026-12-30",
            "event_type": "position_defense",
            "created_at": "2026-12-30T10:45:00+08:00",
            "payload": {
                "thscode": "002268",
                "name": "电科网安",
                "cur": 31.13,
                "pct": -1.8,
                "ma10": 27.82,
                "drawdown_from_high_pct": 2.9,
                "regime_light": "yellow",
                "cost_price": 26.5432,
                "shares": 1700,
                "quantity": 1700,
                "position_market_value": 52921.0,
                "weight_pct": 42.7,
                "unrealized_pnl": 7801.56,
                "unrealized_pnl_pct": 17.28,
                "day_pnl": -969.11,
                "account_id": "ACCT_SECRET_99988",
                "defense_levels": {"stop": 25.11},
                "hard_stop_price": 24.95,
                "t_plus_1_locked": True,
                "conditions": [
                    {"type": "active_drawdown_from_high", "note": "成本 26.54 浮亏 -999 元"},
                    {"type": "hard_stop_immediate", "note": "仓位 42.7%"},
                ],
            },
        }
        built = rtf.build_event_from_sentinel_event(dirty_event)
        assert built is not None
        res = rtf.append_timeline_event(built, timeline_dir=self.timeline_dir)
        self.assertTrue(res["written"])
        raw_line = (self.timeline_dir / "2026-12-30.jsonl").read_text(encoding="utf-8")
        for secret in (
            "cost_price", "shares", "quantity", "position_market_value", "weight_pct",
            "unrealized_pnl", "day_pnl", "account_id", "defense_levels", "hard_stop_price",
            "t_plus_1_locked", "26.5432", "1700", "52921", "42.7", "7801.56", "-969.11",
            "ACCT_SECRET_99988", "25.11", "24.95",
        ):
            self.assertNotIn(secret, raw_line)
        rec = json.loads(raw_line.strip())
        self.assertEqual(rec["tickers"][0]["role"], "watch")
        self.assertEqual(rec["tickers"][0]["code"], "002268.SZ")
        self.assertEqual(rec["tags"], ["intraday_drawdown"])

    def test_filtered_private_and_ops_sentinel_events(self) -> None:
        for ev_type in ("portfolio_negative_alpha", "ma_cache_missing", "finagent_offline"):
            with self.subTest(ev_type=ev_type):
                ev = {
                    "event_id": f"ev_filt_{ev_type}",
                    "trade_date": "2026-12-30",
                    "event_type": ev_type,
                    "status": "delivered",
                    "payload": {"msg": "internal"},
                }
                self.assertIsNone(rtf.build_event_from_sentinel_event(ev))
                res = rtf.mirror_sentinel_delivered_event(ev, timeline_dir=self.timeline_dir)
                self.assertFalse(res["written"])
                self.assertTrue(res["skipped"])
                self.assertEqual(res["reason"], "filtered_event_type")
        self.assertFalse((self.timeline_dir / "2026-12-30.jsonl").exists())

    # ------------------------------------------------------------------ Concurrency, perms, caps, safety

    def test_dedupe_replace_permissions_and_atomic_write(self) -> None:
        r1 = rtf.append_timeline_event(_make_base_record(summary="版本一"), timeline_dir=self.timeline_dir)
        self.assertTrue(r1["written"])
        r2 = rtf.append_timeline_event(_make_base_record(summary="版本二"), timeline_dir=self.timeline_dir)
        self.assertFalse(r2["written"])
        self.assertEqual(r2["reason"], "duplicate_dedupe_key")
        r3 = rtf.append_timeline_event(
            _make_base_record(summary="版本三"),
            timeline_dir=self.timeline_dir,
            replace_on_dedupe=True,
        )
        self.assertTrue(r3["written"])

        day_path = self.timeline_dir / "2026-12-30.jsonl"
        rows = _read_jsonl(day_path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["summary"], "版本三")
        self.assertEqual(stat.S_IMODE(self.timeline_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(day_path.stat().st_mode), 0o600)
        self.assertEqual(list(self.timeline_dir.glob("*.tmp")), [])

    def test_path_traversal_symlink_and_git_repo_rejected(self) -> None:
        for bad_date in ("../evil", "2026/12/30", "20261230", "2026-02-30"):
            with self.subTest(bad_date=bad_date):
                with self.assertRaises(ValueError):
                    rtf.append_timeline_event(_make_base_record(trade_date=bad_date), timeline_dir=self.timeline_dir)

        self.timeline_dir.mkdir(parents=True, exist_ok=True)
        outside = self.root / "outside.jsonl"
        outside.write_text("", encoding="utf-8")
        sym = self.timeline_dir / "2026-12-30.jsonl"
        sym.symlink_to(outside)
        with self.assertRaises(ValueError):
            rtf.append_timeline_event(_make_base_record(), timeline_dir=self.timeline_dir)

        repo_dir = SKILL_DIR / "tmp_timeline_forbidden"
        with self.assertRaises(ValueError):
            rtf.append_timeline_event(_make_base_record(), timeline_dir=repo_dir)

    def test_record_count_and_byte_caps_truncate_oldest(self) -> None:
        for i in range(505):
            res = rtf.append_timeline_event(
                _make_base_record(
                    dedupe_key=f"cap:{i:04d}",
                    title=f"节点 {i:04d}",
                    timestamp=f"2026-12-30T10:{(i // 60) % 60:02d}:{i % 60:02d}+08:00",
                ),
                timeline_dir=self.timeline_dir,
            )
            self.assertTrue(res["written"])
            if i >= 500:
                self.assertTrue(res["truncated"])
        rows = _read_jsonl(self.timeline_dir / "2026-12-30.jsonl")
        self.assertEqual(len(rows), 500)
        self.assertEqual(rows[0]["dedupe_key"], "cap:0005")
        self.assertEqual(rows[-1]["dedupe_key"], "cap:0504")

        byte_dir = self.root / "timeline_bytes"
        with patch.object(rtf, "MAX_DAILY_BYTES", 700):
            for i in range(5):
                rtf.append_timeline_event(
                    _make_base_record(dedupe_key=f"byte:{i}", summary=f"公开观察记录序号{i}" + "中" * 30),
                    timeline_dir=byte_dir,
                )
        b_path = byte_dir / "2026-12-30.jsonl"
        self.assertLessEqual(b_path.stat().st_size, 700)
        b_rows = _read_jsonl(b_path)
        self.assertGreaterEqual(len(b_rows), 1)
        self.assertEqual(b_rows[-1]["dedupe_key"], "byte:4")

    def test_concurrent_writes_zero_corruption(self) -> None:
        def write_one(idx: int) -> dict[str, Any]:
            return rtf.append_timeline_event(
                _make_base_record(
                    dedupe_key=f"conc:{idx:02d}",
                    title=f"并发 {idx:02d}",
                    summary=f"公开并发观察 {idx:02d}",
                ),
                timeline_dir=self.timeline_dir,
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(write_one, range(24)))
        self.assertTrue(all(r["written"] for r in results))
        rows = _read_jsonl(self.timeline_dir / "2026-12-30.jsonl")
        self.assertEqual(len(rows), 24)
        self.assertEqual(len({r["dedupe_key"] for r in rows}), 24)

    # ------------------------------------------------------------------ Producer hook integrations

    def test_state_chain_mirror_and_fail_open(self) -> None:
        obs = _make_state_obs(
            slot="11:30",
            market_light="yellow_intraday_repair",
            extreme_panic=True,
            artifact_url="https://share.orca.dev/a/brief1130",
        )
        res = rsc.append_observation(obs, runtime_dir=self.state_dir)
        self.assertEqual(res["market_light"], "yellow")  # original return contract preserved
        rows = _read_jsonl(self.timeline_dir / "2026-12-30.jsonl")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "scheduled_brief")
        self.assertEqual(rows[0]["market_light"], "yellow_intraday_repair")
        self.assertEqual(rows[0]["artifact_url"], "https://share.orca.dev/a/brief1130")
        self.assertIn("extreme_panic", rows[0]["tags"])

        # Fail-open when mirror raises.
        with patch.object(rtf, "mirror_state_chain_observation", side_effect=RuntimeError("boom")):
            res2 = rsc.append_observation(_make_state_obs(slot="14:40"), runtime_dir=self.state_dir)
        self.assertEqual(res2["slot"], "14:40")

        # Fail-open when MODEBOT_TIMELINE_DIR points inside a git repo.
        with patch.dict(os.environ, {"MODEBOT_TIMELINE_DIR": str(SKILL_DIR / "forbidden_tl")}):
            res3 = rsc.append_observation(_make_state_obs(slot="15:00"), runtime_dir=self.state_dir)
        self.assertEqual(res3["slot"], "15:00")

    def test_sentinel_ack_mirrors_unlocked_and_skips_failed_or_filtered(self) -> None:
        _stage_in_flight_event(
            self.sentinel_dir,
            event_id="ev_ack_ok",
            event_type="position_defense",
            payload={
                "thscode": "002268.SZ",
                "name": "电科网安",
                "cur": 31.13,
                "ma10": 27.82,
                "cost_price": 25.0,
                "shares": 1000,
                "account_id": "SECRET_01",
            },
        )
        lock_verified: list[bool] = []
        orig_mirror = rtf.mirror_sentinel_delivered_event

        def spy_mirror(event: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            lock_path = self.sentinel_dir / ".sentinel.lock"
            fd = os.open(lock_path, os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
                lock_verified.append(True)
            finally:
                os.close(fd)
            return orig_mirror(event, **kwargs)

        with patch.object(rtf, "mirror_sentinel_delivered_event", side_effect=spy_mirror):
            rc, ack = ris.ack_event(
                event_id="ev_ack_ok",
                status="delivered",
                lease_token="tok_test_1",
                now=dt.datetime(2026, 12, 30, 10, 18, tzinfo=SHANGHAI),
                state_dir=self.sentinel_dir,
                runtime_dir=self.state_dir,
            )
        self.assertEqual(rc, 0)
        self.assertEqual(ack["status"], "delivered")
        self.assertEqual(lock_verified, [True])

        rows = _read_jsonl(self.timeline_dir / "2026-12-30.jsonl")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["dedupe_key"], "sentinel:ev_ack_ok")
        self.assertNotIn("SECRET_01", json.dumps(rows[0], ensure_ascii=False))

        # Failed ack (requeued and dead_letter) must NOT write timeline.
        _stage_in_flight_event(
            self.sentinel_dir,
            event_id="ev_ack_fail",
            event_type="sector_mainline_surge",
            payload={"code": "884310.TI", "name": "电池化学品", "trigger_channel": "counter_trend_alpha"},
            retry_count=0,
            cooldown_key="sector_surge:884310.TI",
        )
        rc_rq, ack_rq = ris.ack_event(
            event_id="ev_ack_fail", status="failed", lease_token="tok_test_1",
            state_dir=self.sentinel_dir, runtime_dir=self.state_dir,
        )
        self.assertEqual((rc_rq, ack_rq["status"]), (0, "requeued"))

        _stage_in_flight_event(
            self.sentinel_dir,
            event_id="ev_ack_dead",
            event_type="sector_mainline_surge",
            payload={"code": "884310.TI", "name": "电池化学品", "trigger_channel": "counter_trend_alpha"},
            retry_count=ris.MAX_EVENT_RETRIES,
            cooldown_key="sector_surge:884310.TI",
        )
        rc_dl, ack_dl = ris.ack_event(
            event_id="ev_ack_dead", status="failed", lease_token="tok_test_1",
            state_dir=self.sentinel_dir, runtime_dir=self.state_dir,
        )
        self.assertEqual((rc_dl, ack_dl["status"]), (0, "dead_letter"))
        self.assertEqual(len(_read_jsonl(self.timeline_dir / "2026-12-30.jsonl")), 1)

        # Mirror exception must not break ack_event delivery or cooldown state.
        _stage_in_flight_event(
            self.sentinel_dir,
            event_id="ev_ack_boom",
            event_type="market_light_shift",
            payload={"from_light": "yellow", "to_light": "red", "trigger_reason": "p90_ice_point"},
            cooldown_key="light:yellow_to_red",
        )
        with patch.object(rtf, "mirror_sentinel_delivered_event", side_effect=RuntimeError("tl down")):
            rc_b, ack_b = ris.ack_event(
                event_id="ev_ack_boom", status="delivered", lease_token="tok_test_1",
                state_dir=self.sentinel_dir, runtime_dir=self.state_dir,
            )
        self.assertEqual((rc_b, ack_b["status"]), (0, "delivered"))
        self.assertEqual(ack_b["cooldown_key"], "light:yellow_to_red")
        self.assertEqual(len(_read_jsonl(self.timeline_dir / "2026-12-30.jsonl")), 1)

        # Filtered event delivered must not write timeline.
        _stage_in_flight_event(
            self.sentinel_dir,
            event_id="ev_ack_filt",
            event_type="portfolio_negative_alpha",
            payload={"alpha": -2.5},
            cooldown_key="portfolio:alpha",
        )
        rc_f, ack_f = ris.ack_event(
            event_id="ev_ack_filt", status="delivered", lease_token="tok_test_1",
            state_dir=self.sentinel_dir, runtime_dir=self.state_dir,
        )
        self.assertEqual((rc_f, ack_f["status"]), (0, "delivered"))
        self.assertEqual(len(_read_jsonl(self.timeline_dir / "2026-12-30.jsonl")), 1)

    # ------------------------------------------------------------------ Backfill & CLI smoke

    def _seed_backfill_fixtures(self) -> tuple[Path, Path]:
        sc_dir = self.root / "bf_state"
        sn_dir = self.root / "bf_sentinel"
        sc_dir.mkdir(parents=True, exist_ok=True)
        obs1 = _make_state_obs(slot="10:30", market_light="yellow")
        obs2 = _make_state_obs(slot="10:30", market_light="red")
        obs_other = _make_state_obs(trade_date="2026-12-29", slot="10:30")
        (sc_dir / "2026-12-30.jsonl").write_text(
            "\n".join(json.dumps(x, ensure_ascii=False) for x in (obs1, obs2, obs_other)) + "\n",
            encoding="utf-8",
        )
        arch = sn_dir / "archive"
        _write_json(arch / "01_pos.json", {
            "event_id": "bf_pos",
            "trade_date": "2026-12-30",
            "event_type": "position_defense",
            "status": "delivered",
            "acked_at": "2026-12-30T10:40:00+08:00",
            "payload": {"thscode": "002268", "name": "电科网安", "cur": 30.5, "cost_price": 22.1, "shares": 500},
        })
        _write_json(arch / "02_light.json", {
            "event_id": "bf_light",
            "trade_date": "2026-12-30",
            "event_type": "market_light_shift",
            "status": "delivered",
            "acked_at": "2026-12-30T10:45:00+08:00",
            "payload": {"from_light": "yellow", "to_light": "red", "trigger_reason": "p90_ice_point"},
        })
        _write_json(arch / "03_mainline.json", {
            "event_id": "bf_4b",
            "trade_date": "2026-12-30",
            "event_type": "sector_mainline_surge",
            "status": "delivered",
            "acked_at": "2026-12-30T10:50:00+08:00",
            "payload": {"trigger_channel": "counter_trend_alpha", "code": "884310.TI", "name": "电池化学品", "daily_change_pct": 3.2, "red_light_guard": True},
        })
        _write_json(arch / "04_cat_dirty.json", {
            "event_id": "bf_cat_dirty",
            "trade_date": "2026-12-30",
            "event_type": "catalyst_alert",
            "status": "delivered",
            "acked_at": "2026-12-30T10:55:00+08:00",
            "payload": {"theme": "电网", "excerpt": "疑似涉及账户 ID: ACCT9 浮亏"},
        })
        _write_json(arch / "05_filtered.json", {
            "event_id": "bf_filt",
            "trade_date": "2026-12-30",
            "event_type": "finagent_offline",
            "status": "delivered",
            "acked_at": "2026-12-30T11:00:00+08:00",
            "payload": {},
        })
        _write_json(arch / "06_failed.json", {
            "event_id": "bf_fail",
            "trade_date": "2026-12-30",
            "event_type": "market_light_shift",
            "status": "dead_letter",
            "acked_at": "2026-12-30T11:05:00+08:00",
            "payload": {"from_light": "red", "to_light": "yellow_intraday_repair"},
        })
        _write_json(arch / "07_other_day.json", {
            "event_id": "bf_other",
            "trade_date": "2026-12-29",
            "event_type": "market_light_shift",
            "status": "delivered",
            "acked_at": "2026-12-29T10:00:00+08:00",
            "payload": {"from_light": "yellow", "to_light": "red"},
        })
        return sc_dir, sn_dir

    def test_backfill_trade_date_sanitized_and_idempotent(self) -> None:
        sc_dir, sn_dir = self._seed_backfill_fixtures()
        dry = rtf.backfill_trade_date(
            "2026-12-30",
            state_chain_dir=sc_dir,
            sentinel_dir=sn_dir,
            timeline_dir=self.timeline_dir,
            dry_run=True,
        )
        self.assertFalse(self.timeline_dir.exists())
        self.assertEqual(dry["candidates"], 5)
        self.assertEqual(dry["would_write"], 4)
        self.assertEqual(dry["privacy_blocked"], 1)
        self.assertEqual(dry["filtered_events"], 1)
        self.assertEqual(dry["sentinel_skipped_status"], 1)

        real = rtf.backfill_trade_date(
            "2026-12-30",
            state_chain_dir=sc_dir,
            sentinel_dir=sn_dir,
            timeline_dir=self.timeline_dir,
            dry_run=False,
        )
        self.assertEqual(real["written"], 4)
        self.assertEqual(real["privacy_blocked"], 1)
        raw_text = (self.timeline_dir / "2026-12-30.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("cost_price", raw_text)
        self.assertNotIn("ACCT9", raw_text)
        self.assertIn("红灯只观察不追高", raw_text)

        again = rtf.backfill_trade_date(
            "2026-12-30",
            state_chain_dir=sc_dir,
            sentinel_dir=sn_dir,
            timeline_dir=self.timeline_dir,
            dry_run=False,
        )
        self.assertEqual(again["written"], 0)
        self.assertEqual(again["skipped_duplicate"], 4)

    def test_cli_smoke_help_backfill_and_inspect(self) -> None:
        sc_dir, sn_dir = self._seed_backfill_fixtures()
        script = str(SCRIPTS_DIR / "runtime_timeline_feed.py")
        env = dict(os.environ)
        env["MODEBOT_TIMELINE_DIR"] = str(self.timeline_dir)

        cp_help = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True, env=env)
        self.assertEqual(cp_help.returncode, 0, cp_help.stderr)

        cp_dry = subprocess.run(
            [
                sys.executable, script, "backfill",
                "--trade-date", "2026-12-30",
                "--state-chain-dir", str(sc_dir),
                "--sentinel-dir", str(sn_dir),
                "--timeline-dir", str(self.timeline_dir),
                "--dry-run",
            ],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(cp_dry.returncode, 0, cp_dry.stderr)
        dry_json = json.loads(cp_dry.stdout)
        self.assertEqual(dry_json["would_write"], 4)

        cp_bf = subprocess.run(
            [
                sys.executable, script, "backfill",
                "--trade-date", "2026-12-30",
                "--state-chain-dir", str(sc_dir),
                "--sentinel-dir", str(sn_dir),
                "--timeline-dir", str(self.timeline_dir),
            ],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(cp_bf.returncode, 0, cp_bf.stderr)
        bf_json = json.loads(cp_bf.stdout)
        self.assertEqual(bf_json["written"], 4)

        cp_ins = subprocess.run(
            [
                sys.executable, script, "inspect",
                "--trade-date", "2026-12-30",
                "--timeline-dir", str(self.timeline_dir),
            ],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(cp_ins.returncode, 0, cp_ins.stderr)
        ins_json = json.loads(cp_ins.stdout)
        self.assertTrue(ins_json["exists"])
        self.assertEqual(ins_json["record_count"], 4)
        self.assertTrue(ins_json["privacy_ok"])
        self.assertEqual(ins_json["light_chain"], ["red"])


if __name__ == "__main__":
    unittest.main()
