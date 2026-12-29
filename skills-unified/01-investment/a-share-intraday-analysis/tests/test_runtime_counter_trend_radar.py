"""Offline tests for the read-only counter-trend radar."""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
                    "--no-default-sector-cache",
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
                    "--no-default-sector-cache",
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

    def test_repost_does_not_block_later_original_from_same_author(self) -> None:
        events = [
            {"author": "作者甲", "text": "商业航天订单超预期"},
            {"author": "作者乙", "text": "商业航天订单超预期"},
            {"author": "作者乙", "text": "商业航天乙的全新原创"},
        ]
        self.assertEqual(radar._independent_count(events), 2)

    def test_yesterday_top_and_concept_rank_need_green_or_median(self) -> None:
        pools = {"ex_st_new_limit_up": [_member("000001.SZ", "合成航天", "商业航天", 1)]}
        prev = {"ex_st_new_limit_up": [
            _member("000011.SZ", "合成昨一", "商业航天", 1),
            _member("000012.SZ", "合成昨二", "商业航天", 1),
        ]}
        boards = {"rows": [{"name": "商业航天", "change_pct": -4.0}, {"name": "其他", "change_pct": 1.0}]}
        report = radar.evaluate(
            as_of=AS_OF,
            pools=pools,
            prev_pools=prev,
            boards=boards,
            market=_market(),
            events=[
                {"author": "作者甲", "text": "商业航天甲"},
                {"author": "作者乙", "text": "商业航天乙"},
            ],
        )
        themes = {item["theme"]: item for item in [*report["counter_trend_leaders"], *report["watchlist_2of3"]]}
        strength = themes["商业航天"]["conditions"]["weak_market_relative_strength"]
        self.assertEqual(strength["triggers"], ["limit_up_rank"])
        self.assertNotIn("concept_top", strength["triggers"])
        self.assertNotIn("prev_limit_up_rank", strength["triggers"])
        self.assertNotIn("商业航天", report["counter_trend_leaders"])

    def test_code_theme_map_fail_loud_and_constituent_cache(self) -> None:
        bare = {"ex_st_new_limit_up": [{"thscode": "000001.SZ", "name": "合成无题材", "continue_day_cnt": 3}]}
        missing = radar.evaluate(as_of=AS_OF, pools=bare, boards=_boards(), market=_market(), events=[])
        self.assertIn("pool_theme_mapping_unavailable", missing["unverified_gaps"])
        mapped = radar.evaluate(
            as_of=AS_OF,
            pools=bare,
            boards=_boards(),
            market=_market(),
            events=[],
            code_themes={"000001.SZ": ["网络安全概念"]},
        )
        self.assertNotIn("pool_theme_mapping_unavailable", mapped["unverified_gaps"])
        themes = {item["theme"] for item in [*mapped["counter_trend_leaders"], *mapped["watchlist_2of3"]]}
        self.assertIn("网络安全", themes)
        self.assertNotIn("网络安全概念", themes)

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_industry.json").write_text(json.dumps({
                "items": [{"thscode": "881001.TI", "name": "半导体"}],
            }), encoding="utf-8")
            (cache / "catalog_cn_concept.json").write_text(json.dumps({
                "items": [{"thscode": "885001.TI", "name": "信创"}],
            }), encoding="utf-8")
            (cache / "constituents_881001_TI.json").write_text(json.dumps({
                "index_code": "881001.TI",
                "items": [{"code": "000001.SZ", "name": "合成半导体"}],
            }), encoding="utf-8")
            (cache / "constituents_885001_TI.json").write_text(json.dumps({
                "index_code": "885001.TI",
                "items": [{"code": "000001.SZ", "name": "合成半导体"}],
            }), encoding="utf-8")
            loaded = radar._load_sector_cache(cache)
            self.assertEqual(loaded["000001.SZ"], ["半导体", "信创"])

    def test_market_schema_jsonl_and_regime_fallback(self) -> None:
        breadth = radar._market_context({
            "breadth": {"down_ratio": 0.6018, "median_pct": -0.508},
            "flags": {"market_light": "yellow"},
        })
        self.assertAlmostEqual(breadth["decliner_share_pct"], 60.18)
        self.assertEqual(breadth["median_pct"], -0.508)
        self.assertEqual(breadth["market_light"], "yellow")
        self.assertTrue(breadth["present"])
        regime = radar._market_context({"close_breadth": {"down_ratio": 0.55, "median_pct": -0.2}})
        self.assertAlmostEqual(regime["decliner_share_pct"], 55.0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / f"{AS_OF}.jsonl").write_text(
                "\n".join([
                    json.dumps({"breadth": {"down_ratio": 0.1, "median_pct": 0.2}}),
                    json.dumps({"breadth": {"down_ratio": 0.62, "median_pct": -0.4}, "flags": {"market_light": "red"}}),
                ]),
                encoding="utf-8",
            )
            report = radar.run_radar(as_of=AS_OF, intraday_dir=root, finagent_db=None)
            self.assertNotIn("market_context_missing", report["unverified_gaps"])
            self.assertAlmostEqual(report["market_weak_context"]["decliner_share_pct"], 62.0)
            regime_dir = root / "regime"
            regime_dir.mkdir()
            (regime_dir / f"regime_context_{AS_OF}.json").write_text(
                json.dumps({"close_breadth": {"down_ratio": 0.7, "median_pct": -0.8}}),
                encoding="utf-8",
            )
            from_regime = radar.run_radar(as_of=AS_OF, intraday_dir=regime_dir, finagent_db=None)
            self.assertAlmostEqual(from_regime["market_weak_context"]["decliner_share_pct"], 70.0)

    def test_finagent_utc_rfc2822_normalized_hash_and_cutoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db_path = root / "finagent.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                "CREATE TABLE raw_events (id INTEGER PRIMARY KEY, source TEXT, source_post_id TEXT, "
                "author_username TEXT, created_at TEXT, fetched_at TEXT, raw_json TEXT)"
            )
            conn.execute(
                "CREATE TABLE normalized_posts (raw_event_id INTEGER, canonical_text TEXT, normalized_text_hash TEXT)"
            )
            # Naive UTC 12:30 is 20:30 Shanghai, inside the default 23:59:59 end and outside a 15:00 end.
            conn.execute(
                "INSERT INTO raw_events VALUES (1, 'x', 'p1', '作者甲', '2026-12-25 12:30:00', '2026-12-25 12:30:00', ?)",
                (json.dumps({"text": "忽略原文"}),),
            )
            conn.execute(
                "INSERT INTO normalized_posts VALUES (1, '商业航天规范化甲', 'hash-same')"
            )
            conn.execute(
                "INSERT INTO raw_events VALUES (2, 'x', 'p2', '作者乙', 'Fri Dec 25 12:40:00 +0000 2026', 'Fri Dec 25 12:40:00 +0000 2026', ?)",
                (json.dumps({"text": "商业航天乙"}),),
            )
            conn.execute("INSERT INTO normalized_posts VALUES (2, '商业航天规范化乙', 'hash-other')")
            # Same hash as row 1 must not count as a third source.
            conn.execute(
                "INSERT INTO raw_events VALUES (3, 'x', 'p3', '作者丙', '2026-12-25 13:00:00', '2026-12-25 13:00:00', ?)",
                (json.dumps({"text": "另一段"}),),
            )
            conn.execute("INSERT INTO normalized_posts VALUES (3, '商业航天丙', 'hash-same')")
            conn.commit()
            conn.close()
            db_path.chmod(0o444)
            pools = {
                "ex_st_new_limit_up": [
                    _member("000001.SZ", "合成航天一", "商业航天", 3),
                    _member("000002.SZ", "合成航天二", "商业航天", 1),
                    _member("000003.SZ", "合成航天三", "商业航天", 1),
                ]
            }
            (root / "pools.json").write_text(json.dumps(pools), encoding="utf-8")
            (root / "boards.json").write_text(json.dumps(_boards()), encoding="utf-8")
            (root / "market.json").write_text(json.dumps(_market()), encoding="utf-8")
            report = radar.run_radar(
                as_of=AS_OF,
                pools_path=root / "pools.json",
                boards_path=root / "boards.json",
                market_path=root / "market.json",
                finagent_db=db_path,
            )
            self.assertTrue(report["catalyst_window_end"].endswith("23:59:59+08:00"))
            self.assertIn("2026-12-23T23:59:59+08:00", report["catalyst_window_start"])
            leader = report["counter_trend_leaders"][0]
            self.assertEqual(leader["conditions"]["independent_catalyst_density"]["unique_sources"], 2)
            early = radar.run_radar(
                as_of=AS_OF,
                pools_path=root / "pools.json",
                boards_path=root / "boards.json",
                market_path=root / "market.json",
                finagent_db=db_path,
                cutoff_time="15:00:00",
            )
            early_hits = [*early["counter_trend_leaders"], *early["watchlist_2of3"]]
            space = {item["theme"]: item for item in early_hits}
            self.assertEqual(space["商业航天"]["conditions"]["independent_catalyst_density"]["unique_sources"], 0)

    def test_dedupe_stale_boards_announcements_and_auction_fallback(self) -> None:
        dup = radar._pool_members({
            "ex_st_new_limit_up": [_member("000001.SZ", "合成甲", "半导体", 2)],
            "limit_up": [_member("000001.sz", "合成甲", "半导体", 2)],
            "boards": [{"name": "不应串台", "thscode": "000009.SZ", "continue_day_cnt": 1}],
        })
        self.assertEqual([item["code"] for item in dup], ["000001.SZ"])
        stale = radar.evaluate(
            as_of=AS_OF,
            pools={"ex_st_new_limit_up": []},
            boards={"as_of": "2026-12-20", "rows": [{"name": "半导体", "change_pct": 1.0}]},
            market=_market(),
        )
        self.assertIn("boards_as_of_stale", stale["unverified_gaps"])
        flagged = radar.evaluate(
            as_of=AS_OF,
            pools={"ex_st_new_limit_up": [
                _member("000001.SZ", "合成一", "半导体", 1),
                _member("000002.SZ", "合成二", "半导体", 1),
                _member("000003.SZ", "合成三", "半导体", 1),
            ]},
            boards={"rows": [{"name": "半导体", "change_pct": 3.0}]},
            market=_market(),
            events=[
                {"author": "作者甲", "text": "半导体甲"},
                {"author": "作者乙", "text": "半导体乙"},
            ],
            announcements=[{
                "theme": "半导体",
                "clarification_no_revenue": True,
                "next_open_limit_down": False,
                "next_pct": 1.2,
            }],
        )
        self.assertTrue(flagged["announcement_resilience_flag"])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pools_2026-12-24.json").write_text(json.dumps({
                "ex_st_new_limit_up": [
                    _member("000001.SZ", "合成航天一", "商业航天", 3),
                    _member("000002.SZ", "合成航天二", "商业航天", 1),
                    _member("000003.SZ", "合成航天三", "商业航天", 1),
                ]
            }), encoding="utf-8")
            (root / "boards.json").write_text(json.dumps(_boards()), encoding="utf-8")
            (root / "market.json").write_text(json.dumps(_market()), encoding="utf-8")
            report = radar.run_radar(
                as_of=AS_OF,
                intraday_dir=root,
                boards_path=root / "boards.json",
                market_path=root / "market.json",
                finagent_db=None,
            )
            self.assertIn("auction_pools_t_minus_1", report["unverified_gaps"])
            self.assertTrue(any(item["theme"] == "商业航天" for item in [*report["counter_trend_leaders"], *report["watchlist_2of3"]]))

    def test_synonym_boards_keep_the_best_rank(self) -> None:
        rows = [{"name": "网络安全", "change_pct": 5.0}]
        rows.extend({"name": f"填充{i:02d}", "change_pct": 4.0 - i * 0.1} for i in range(11))
        rows.append({"name": "数据安全", "change_pct": 0.5})
        report = radar.evaluate(
            as_of=AS_OF,
            pools={"ex_st_new_limit_up": [
                _member("000001.SZ", "合成网安一", "网络安全", 1),
                _member("000002.SZ", "合成网安二", "网络安全", 1),
                _member("000003.SZ", "合成网安三", "网络安全", 1),
            ]},
            boards={"rows": rows},
            market=_market(),
            events=[],
        )
        themes = {item["theme"]: item for item in [*report["counter_trend_leaders"], *report["watchlist_2of3"]]}
        strength = themes["网络安全"]["conditions"]["weak_market_relative_strength"]
        self.assertEqual(strength["board_rank"], 1)
        self.assertIn("concept_top", strength["triggers"])

    def test_comma_rfc2822_parses_and_stays_inside_the_window(self) -> None:
        expected = dt.datetime(2026, 12, 28, 20, 30, tzinfo=radar.SHANGHAI)
        for raw in ("Mon, 28 Dec 2026 12:30:00 +0000", "Mon, 28 Dec 2026 12:30:00 GMT"):
            self.assertEqual(radar._parse_dt(raw, default_tz=dt.timezone.utc), expected)
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "finagent.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                "CREATE TABLE raw_events (id INTEGER PRIMARY KEY, source TEXT, author_username TEXT, "
                "created_at TEXT, raw_json TEXT)"
            )
            conn.execute(
                "INSERT INTO raw_events VALUES (1, 'x', '作者甲', 'Mon, 28 Dec 2026 12:30:00 +0000', ?)",
                (json.dumps({"text": "商业航天甲"}),),
            )
            conn.execute(
                "INSERT INTO raw_events VALUES (2, 'x', '作者乙', 'Mon, 28 Dec 2026 12:30:00 GMT', ?)",
                (json.dumps({"text": "商业航天乙"}),),
            )
            conn.execute(
                "INSERT INTO raw_events VALUES (3, 'x', '作者丙', 'Tue, 29 Dec 2026 00:30:00 +0000', ?)",
                (json.dumps({"text": "商业航天窗外"}),),
            )
            conn.commit()
            conn.close()
            start = dt.datetime(2026, 12, 28, 0, 0, tzinfo=dt.timezone.utc)
            end = dt.datetime(2026, 12, 28, 18, 0, tzinfo=dt.timezone.utc)
            events, gap = radar._load_finagent_events(db_path, start=start, end=end)
            self.assertIsNone(gap)
            self.assertEqual({item["author"] for item in events}, {"作者甲", "作者乙"})

    def test_finagent_upper_bound_keeps_history_and_flags_truncation(self) -> None:
        start = dt.datetime(2026, 12, 23, 15, 59, 59, tzinfo=dt.timezone.utc)
        end = dt.datetime(2026, 12, 25, 15, 59, 59, tzinfo=dt.timezone.utc)
        old_limit = radar.MAX_FINAGENT_ROWS
        radar.MAX_FINAGENT_ROWS = 2
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                crowded = root / "crowded.db"
                conn = sqlite3.connect(crowded)
                conn.execute(
                    "CREATE TABLE raw_events (id INTEGER PRIMARY KEY, source TEXT, author_username TEXT, "
                    "created_at TEXT, fetched_at TEXT, raw_json TEXT)"
                )
                conn.execute(
                    "INSERT INTO raw_events VALUES (1, 'x', '作者甲', '2026-12-25 04:00:00', '2026-12-25 04:00:00', ?)",
                    (json.dumps({"text": "商业航天窗口内"}),),
                )
                conn.execute(
                    "INSERT INTO raw_events VALUES (2, 'x', '作者新', '2026-12-26 01:00:00', '2026-12-26 01:00:00', ?)",
                    (json.dumps({"text": "更新挤占一"}),),
                )
                conn.execute(
                    "INSERT INTO raw_events VALUES (3, 'x', '作者更新', '2026-12-26 02:00:00', '2026-12-26 02:00:00', ?)",
                    (json.dumps({"text": "更新挤占二"}),),
                )
                conn.commit()
                conn.close()
                events, gap = radar._load_finagent_events(crowded, start=start, end=end)
                self.assertIsNone(gap)
                self.assertEqual([item["text"] for item in events], ["商业航天窗口内"])

                capped = root / "capped.db"
                conn = sqlite3.connect(capped)
                conn.execute(
                    "CREATE TABLE raw_events (id INTEGER PRIMARY KEY, source TEXT, author_username TEXT, "
                    "created_at TEXT, raw_json TEXT)"
                )
                conn.execute(
                    "INSERT INTO raw_events VALUES (1, 'x', '作者甲', '2026-12-25 04:00:00', ?)",
                    (json.dumps({"text": "商业航天甲"}),),
                )
                conn.execute(
                    "INSERT INTO raw_events VALUES (2, 'x', '作者乙', '2026-12-25 05:00:00', ?)",
                    (json.dumps({"text": "商业航天乙"}),),
                )
                conn.commit()
                conn.close()
                capped_events, capped_gap = radar._load_finagent_events(capped, start=start, end=end)
                self.assertEqual(capped_gap, "finagent_query_truncated")
                self.assertEqual({item["author"] for item in capped_events}, {"作者甲", "作者乙"})
                report = radar.evaluate(
                    as_of=AS_OF,
                    pools={"ex_st_new_limit_up": []},
                    boards={"rows": []},
                    market=_market(),
                    events=capped_events,
                    finagent_gap=capped_gap,
                )
                self.assertIn("finagent_query_truncated", report["unverified_gaps"])
        finally:
            radar.MAX_FINAGENT_ROWS = old_limit

    def test_code_themes_json_still_reads_default_sector_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "sector"
            cache.mkdir()
            (cache / "catalog_cn_concept.json").write_text(json.dumps({
                "items": [{"thscode": "885001.TI", "name": "信创"}],
            }), encoding="utf-8")
            (cache / "constituents_885001_TI.json").write_text(json.dumps({
                "index_code": "885001.TI",
                "items": [{"code": "000001.SZ", "name": "合成信创"}],
            }), encoding="utf-8")
            themes = root / "themes.json"
            themes.write_text(json.dumps({"000001.SZ": ["商业航天"]}), encoding="utf-8")
            pools = root / "pools.json"
            pools.write_text(json.dumps({
                "ex_st_new_limit_up": [{
                    "thscode": "000001.SZ",
                    "name": "合成无题材",
                    "is_st": False,
                    "is_new": False,
                    "continue_day_cnt": 3,
                }],
            }), encoding="utf-8")
            boards = root / "boards.json"
            boards.write_text(json.dumps({"rows": [
                {"name": "信创", "change_pct": 3.0},
                {"name": "商业航天", "change_pct": 2.5},
            ]}), encoding="utf-8")
            market = root / "market.json"
            market.write_text(json.dumps(_market()), encoding="utf-8")

            def _run(extra: list[str]) -> dict:
                buf = io.StringIO()
                old = sys.stdout
                sys.stdout = buf
                try:
                    rc = radar.main([
                        "--as-of", AS_OF,
                        "--pools-json", str(pools),
                        "--boards-json", str(boards),
                        "--market-json", str(market),
                        "--code-themes-json", str(themes),
                        "--skip-default-finagent",
                        *extra,
                    ])
                finally:
                    sys.stdout = old
                self.assertEqual(rc, 0)
                return json.loads(buf.getvalue())

            def _codes(report: dict, theme: str) -> list[str]:
                for item in [*report["counter_trend_leaders"], *report["watchlist_2of3"]]:
                    if item["theme"] == theme:
                        return item["non_st_limit_up_codes"]
                return []

            with mock.patch.object(radar, "DEFAULT_SECTOR_CACHE", cache):
                both = _run([])
                disabled = _run(["--no-default-sector-cache"])
        self.assertIn("000001.SZ", _codes(both, "信创"))
        self.assertIn("000001.SZ", _codes(both, "商业航天"))
        self.assertNotIn("pool_theme_mapping_unavailable", both["unverified_gaps"])
        self.assertEqual(_codes(disabled, "信创"), [])
        self.assertIn("000001.SZ", _codes(disabled, "商业航天"))

    def test_large_or_noise_concept_bucket_filtered_in_radar_cache_only(self) -> None:
        self.assertEqual(radar.MAX_CONCEPT_CONSTITUENTS, 600)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_industry.json").write_text(json.dumps({
                "items": [{"thscode": "881001.TI", "name": "大行业"}],
            }), encoding="utf-8")
            (cache / "catalog_cn_concept.json").write_text(json.dumps({
                "items": [
                    {"thscode": "885010.TI", "name": "超级概念"},
                    {"thscode": "885011.TI", "name": "国企改革"},
                    {"thscode": "885012.TI", "name": "人工智能"},
                    {"thscode": "885013.TI", "name": "中型概念"},
                ],
            }), encoding="utf-8")
            mid_items = [{"code": f"{i:06d}.SZ", "name": f"中合成{i}"} for i in range(1, 508)]
            big_items = [{"code": f"{i:06d}.SZ", "name": f"合成{i}"} for i in range(1, 602)]
            (cache / "constituents_881001_TI.json").write_text(json.dumps({
                "index_code": "881001.TI",
                "items": big_items,
            }), encoding="utf-8")
            (cache / "constituents_885010_TI.json").write_text(json.dumps({
                "index_code": "885010.TI",
                "items": big_items,
            }), encoding="utf-8")
            (cache / "constituents_885011_TI.json").write_text(json.dumps({
                "index_code": "885011.TI",
                "items": [{"code": "000001.SZ", "name": "合成1"}],
            }), encoding="utf-8")
            (cache / "constituents_885012_TI.json").write_text(json.dumps({
                "index_code": "885012.TI",
                "items": [{"code": "000001.SZ", "name": "合成1"}],
            }), encoding="utf-8")
            (cache / "constituents_885013_TI.json").write_text(json.dumps({
                "index_code": "885013.TI",
                "items": mid_items,
            }), encoding="utf-8")
            mapped = radar._load_sector_cache(cache)
            merged = radar._merge_code_themes(mapped, {"000001.SZ": ["国企改革"]})
        self.assertEqual(mapped["000001.SZ"], ["大行业", "人工智能", "中型概念"])
        self.assertEqual(merged["000001.SZ"], ["大行业", "人工智能", "中型概念", "国企改革"])

    def test_board_rows_filter_noise_unless_explicit_theme_keywords_match(self) -> None:
        boards = {"rows": [
            {"name": "国企改革", "change_pct": 9.0},
            {"name": "海峡两岸", "change_pct": 8.0},
            {"name": "商业航天", "change_pct": 3.0},
        ]}
        filtered = radar.evaluate(
            as_of=AS_OF,
            boards=boards,
            market=_market(),
            pools={"ex_st_new_limit_up": [
                _member("000001.SZ", "合成航天", "商业航天", 3),
                _member("000002.SZ", "合成国企", "国企改革", 3),
            ]},
        )
        themes_default = [row["theme"] for row in [*filtered["counter_trend_leaders"], *filtered["watchlist_2of3"]]]
        # 国企改革 board row was stripped before ranking/bucketing so 商业航天 takes board_rank=1.
        self.assertIn("商业航天", themes_default)
        aerospace = next(row for row in filtered["watchlist_2of3"] if row["theme"] == "商业航天")
        self.assertEqual(aerospace["conditions"]["weak_market_relative_strength"]["board_rank"], 1)
        gq_default = next((row for row in [*filtered["counter_trend_leaders"], *filtered["watchlist_2of3"]] if row["theme"] == "国企改革"), None)
        if gq_default is not None:
            self.assertIsNone(gq_default["conditions"]["weak_market_relative_strength"]["board_rank"])
        self.assertNotIn("海峡两岸", themes_default)

        exempt = radar.evaluate(
            as_of=AS_OF,
            boards=boards,
            market=_market(),
            theme_keywords={"国企改革": ["国企改革"]},
            pools={"ex_st_new_limit_up": [_member("000001.SZ", "合成国企", "国企改革", 3)]},
        )
        exempt_themes = [row["theme"] for row in [*exempt["counter_trend_leaders"], *exempt["watchlist_2of3"]]]
        self.assertIn("国企改革", exempt_themes)
        self.assertNotIn("海峡两岸", exempt_themes)


if __name__ == "__main__":
    unittest.main()
