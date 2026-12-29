"""Offline tests for the read-only counter-trend radar."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_counter_trend_radar as radar  # noqa: E402


AS_OF = "2026-12-25"
END = "2026-12-25T14:30:00+08:00"


def _market() -> dict:
    return {"decliner_share_pct": 62.0, "median_pct": -0.4, "market_light": "red"}


def _boards() -> dict:
    return {
        "rows": [
            {"name": "商业航天", "change_pct": 3.2},
            {"name": "机器人", "change_pct": 0.2},
            *[{"name": f"填充{i}", "change_pct": 1.0 - i * 0.05} for i in range(1, 9)],
        ]
    }


def _member(code: str, name: str, theme: str, boards: int) -> dict:
    return {
        "thscode": code,
        "name": name,
        "is_st": False,
        "is_new": False,
        "continue_day_cnt": boards,
        "theme": theme,
    }


class CounterTrendRadarTests(unittest.TestCase):
    def test_three_of_three_two_of_three_and_author_dedupe(self) -> None:
        pools = {
            "trade_date": AS_OF,
            "ex_st_new_limit_up": [
                _member("000001.SZ", "合成航天一", "商业航天", 3),
                _member("000002.SZ", "合成航天二", "商业航天", 1),
                _member("000003.SZ", "合成航天三", "商业航天", 1),
                _member("000004.SZ", "合成机器一", "机器人", 1),
                _member("000005.SZ", "合成机器二", "机器人", 1),
                _member("000006.SZ", "合成机器三", "机器人", 1),
                _member("000007.SZ", "ST不应计入", "商业航天", 4) | {"is_st": True, "name": "ST合成"},
            ],
            "announcements": [{
                "theme": "商业航天",
                "clarification_no_revenue": True,
                "next_open_limit_down": False,
                "next_limit_up": True,
            }],
        }
        events = [
            {"author": "作者甲", "text": "商业航天订单超预期", "created_at": END},
            {"author": "作者甲", "text": "商业航天再读一遍", "created_at": END},
            {"author": "作者乙", "text": "商业航天订单超预期", "created_at": END},
            {"author": "作者丙", "text": "商业航天独立催化", "created_at": END},
        ]
        # 甲+乙 share one text hash, 丙 is a second independent source.
        report = radar.evaluate(
            as_of=AS_OF,
            pools=pools,
            prev_pools={"ex_st_new_limit_up": []},
            boards=_boards(),
            market=_market(),
            events=events,
        )
        self.assertTrue(report["market_weak_context"]["weak"])
        self.assertIn("90 行业 MA20", report["candidates_filter_note"])
        leaders = {item["theme"]: item for item in report["counter_trend_leaders"]}
        self.assertIn("商业航天", leaders)
        self.assertTrue(leaders["商业航天"]["announcement_resilience_flag"])
        self.assertTrue(report["announcement_resilience_flag"])
        self.assertEqual(leaders["商业航天"]["conditions"]["independent_catalyst_density"]["unique_sources"], 2)
        self.assertNotIn("000007.SZ", leaders["商业航天"]["non_st_limit_up_codes"])
        watch = {item["theme"] for item in report["watchlist_2of3"]}
        self.assertIn("机器人", watch)
        self.assertNotIn("机器人", leaders)

        repeated = radar.evaluate(
            as_of=AS_OF,
            pools=pools,
            boards=_boards(),
            market=_market(),
            events=[
                {"author": "作者甲", "text": "商业航天甲稿", "created_at": END},
                {"author": "作者甲", "text": "商业航天甲稿改写", "created_at": END},
            ],
        )
        space = {item["theme"]: item for item in [*repeated["counter_trend_leaders"], *repeated["watchlist_2of3"]]}
        self.assertEqual(space["商业航天"]["hits"], 2)
        self.assertEqual(space["商业航天"]["conditions"]["independent_catalyst_density"]["unique_sources"], 1)

    def test_missing_finagent_is_a_gap_and_readonly_query_does_not_write(self) -> None:
        missing = radar.run_radar(
            as_of=AS_OF,
            pools_path=Path("/no/such/pools.json"),
            boards_path=Path("/no/such/boards.json"),
            market_path=Path("/no/such/market.json"),
            finagent_db=Path("/no/such/finagent.db"),
            intraday_dir=Path("/no/such/intraday"),
        )
        self.assertIn("finagent_unavailable", missing["unverified_gaps"])
        self.assertEqual(missing["counter_trend_leaders"], [])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "finagent.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                "CREATE TABLE raw_events (id INTEGER PRIMARY KEY, source TEXT, source_post_id TEXT, "
                "author_username TEXT, created_at TEXT, fetched_at TEXT, raw_json TEXT)"
            )
            conn.executemany(
                "INSERT INTO raw_events (source, source_post_id, author_username, created_at, fetched_at, raw_json) "
                "VALUES ('x', ?, ?, ?, ?, ?)",
                [
                    ("p1", "作者甲", END, END, json.dumps({"text": "商业航天第一来源"})),
                    ("p2", "作者乙", END, END, json.dumps({"text": "商业航天第二来源"})),
                ],
            )
            conn.commit()
            conn.close()
            before = hashlib.sha256(db_path.read_bytes()).hexdigest()
            db_path.chmod(0o444)
            pools = root / "pools.json"
            boards = root / "boards.json"
            market = root / "market.json"
            pools.write_text(json.dumps({
                "ex_st_new_limit_up": [
                    _member("000001.SZ", "合成航天一", "商业航天", 3),
                    _member("000002.SZ", "合成航天二", "商业航天", 1),
                    _member("000003.SZ", "合成航天三", "商业航天", 1),
                ]
            }), encoding="utf-8")
            boards.write_text(json.dumps(_boards()), encoding="utf-8")
            market.write_text(json.dumps(_market()), encoding="utf-8")
            names_before = sorted(p.name for p in root.iterdir())
            buf = __import__("io").StringIO()
            old = sys.stdout
            sys.stdout = buf
            try:
                rc = radar.main([
                    "--as-of", AS_OF,
                    "--pools-json", str(pools),
                    "--boards-json", str(boards),
                    "--market-json", str(market),
                    "--finagent-db", str(db_path),
                    "--skip-default-finagent",
                ])
            finally:
                sys.stdout = old
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf.getvalue())["counter_trend_leaders"][0]["theme"], "商业航天")
            self.assertEqual(hashlib.sha256(db_path.read_bytes()).hexdigest(), before)
            self.assertEqual(sorted(p.name for p in root.iterdir()), names_before)
            captured = radar.run_radar(
                as_of=AS_OF,
                pools_path=pools,
                boards_path=boards,
                market_path=market,
                finagent_db=db_path,
            )
            self.assertEqual(captured["unverified_gaps"], [])
            self.assertEqual(captured["counter_trend_leaders"][0]["theme"], "商业航天")
            self.assertEqual(
                captured["counter_trend_leaders"][0]["conditions"]["independent_catalyst_density"]["unique_sources"],
                2,
            )

    def test_stdout_reports_leaders_without_touching_default_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pools = root / "pools.json"
            pools.write_text(json.dumps({"ex_st_new_limit_up": []}), encoding="utf-8")
            buf = __import__("io").StringIO()
            old = sys.stdout
            sys.stdout = buf
            try:
                rc = radar.main([
                    "--as-of", AS_OF,
                    "--pools-json", str(pools),
                    "--skip-default-finagent",
                    "--intraday-dir", str(root / "missing-runtime"),
                ])
            finally:
                sys.stdout = old
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["as_of"], AS_OF)
            self.assertIn("boards_unavailable", payload["unverified_gaps"])
            self.assertIn("market_context_missing", payload["unverified_gaps"])
            self.assertFalse((root / "missing-runtime").exists())


if __name__ == "__main__":
    unittest.main()
