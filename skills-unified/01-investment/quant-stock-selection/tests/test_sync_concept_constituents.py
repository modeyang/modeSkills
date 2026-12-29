"""Offline tests for incremental concept constituent cache sync."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import sync_concept_constituents as sync  # noqa: E402

NOW = "2026-12-29T21:45:00+08:00"


def _now():
    import datetime as dt
    return dt.datetime.fromisoformat(NOW)


def _catalog(items: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "kind": "catalog",
        "category": "cn_concept",
        "source": "hithink-finance index.catalog",
        "fetched_at": NOW,
        "items": items,
    }


def _members(code: str, rows: list[dict]) -> dict:
    return {"ok": True, "data": {"item": rows, "index_code": code}}


class SyncConceptConstituentsTest(unittest.TestCase):
    def test_explicit_codes_write_atomic_constituent_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_cn_concept.json").write_text(
                json.dumps(_catalog([{"thscode": "885975.TI", "name": "网络安全"}])),
                encoding="utf-8",
            )
            calls: list[tuple[str, ...]] = []

            def runner(*args: str) -> dict:
                calls.append(args)
                self.assertEqual(args[:2], ("index", "constituents"))
                return _members(args[-1], [{"thscode": "000713.SZ", "name": "合成股份"}, {"thscode": "000713.SZ", "name": "重复"}])

            buf = io.StringIO()
            old = sys.stdout
            sys.stdout = buf
            try:
                rc = sync.main([
                    "--cache-dir", str(cache),
                    "--codes", "885975.TI,885975.ti,bad",
                    "--sleep-sec", "0",
                ])
            finally:
                sys.stdout = old
            self.assertEqual(rc, 2)
            self.assertEqual(calls, [])

            sys.stdout = io.StringIO()
            try:
                with mock.patch.object(sync, "_default_cmd_runner", runner), mock.patch.object(sync, "_default_now", _now):
                    rc = sync.main([
                        "--cache-dir", str(cache),
                        "--codes", "885975.TI, 885566.TI,885975.TI",
                        "--sleep-sec", "0",
                    ])
            finally:
                out = sys.stdout.getvalue()
                sys.stdout = old
            self.assertEqual(rc, 0)
            summary = json.loads(out)
            self.assertEqual(summary["selected_count"], 2)
            self.assertEqual(summary["fetched_count"], 2)
            self.assertEqual(summary["failed_count"], 0)
            self.assertFalse(summary["catalog_refreshed"])
            path = cache / "constituents_885975_TI.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema_version"], 1)
            self.assertEqual(payload["kind"], "constituents")
            self.assertEqual(payload["index_code"], "885975.TI")
            self.assertEqual(payload["source"], "hithink-finance index.constituents")
            self.assertEqual(payload["fetched_at"], NOW)
            self.assertEqual(payload["items"], [{"code": "000713.SZ", "name": "合成股份"}])
            self.assertEqual(list(cache.glob("*.tmp")), [])
            self.assertEqual([call[1] for call in calls], ["constituents", "constituents"])

    def test_top_n_filters_noise_and_unions_core_whitelist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_cn_concept.json").write_text(json.dumps(_catalog([
                {"thscode": "885001.TI", "name": "网络安全"},
                {"thscode": "885013.TI", "name": "低空经济"},
                {"thscode": "885099.TI", "name": "融资融券"},
            ])), encoding="utf-8")
            boards = cache / "boards.json"
            boards.write_text(json.dumps({"rows": [
                {"code": "885099.TI", "name": "融资融券", "amount": 90_000_000_000},
                {"code": "885011.TI", "name": "稀土永磁", "amount": 50_000_000_000},
                {"code": "885012.TI", "name": "商业航天", "amount": 40_000_000_000},
                {"code": "885013.TI", "name": "低空经济", "amount": 30_000_000_000},
                {"code": "885001.TI", "name": "网络安全", "amount": 100_000_000},
            ]}), encoding="utf-8")
            seen: list[str] = []

            def runner(*args: str) -> dict:
                self.assertNotEqual(args[1], "catalog")
                seen.append(args[-1])
                return _members(args[-1], [{"thscode": "000001.SZ", "name": "合成"}])

            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                boards_json=boards,
                top_n=2,
                sleep_sec=0,
                cmd_runner=runner,
                now_fn=_now,
                boards_fetcher=lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("url fetch")),
            )
            self.assertEqual(code, 0)
            self.assertEqual(seen, ["885011.TI", "885012.TI", "885001.TI", "885013.TI"])
            self.assertEqual(summary["selected_count"], 4)
            self.assertNotIn("885099.TI", seen)
            self.assertIn("core_concept_not_in_catalog:量子科技", summary["warnings"])
            self.assertNotIn("core_concept_not_in_catalog:网络安全", summary["warnings"])

    def test_ttl_skip_refresh_dry_run_and_failure_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_cn_concept.json").write_text(
                json.dumps(_catalog([{"thscode": "885001.TI", "name": "网络安全"}])),
                encoding="utf-8",
            )
            fresh = {
                "schema_version": 1,
                "kind": "constituents",
                "index_code": "885001.TI",
                "source": "hithink-finance index.constituents",
                "fetched_at": NOW,
                "items": [{"code": "000001.SZ", "name": "旧成分"}],
            }
            target = cache / "constituents_885001_TI.json"
            target.write_text(json.dumps(fresh), encoding="utf-8")
            calls: list[str] = []

            def runner(*args: str) -> dict:
                calls.append(args[-1])
                if args[-1] == "885002.TI":
                    raise RuntimeError("boom")
                return _members(args[-1], [{"thscode": "000002.SZ", "name": "新成分"}])

            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885001.TI"],
                sleep_sec=0,
                cmd_runner=runner,
                now_fn=_now,
            )
            self.assertEqual(code, 0)
            self.assertEqual(summary["skipped_fresh_count"], 1)
            self.assertEqual(summary["fetched_count"], 0)
            self.assertFalse(any(w.startswith("skip_fresh:") for w in summary["warnings"]))
            self.assertEqual(calls, [])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["items"][0]["name"], "旧成分")

            sleeps: list[float] = []
            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885001.TI"],
                refresh=True,
                sleep_sec=0.2,
                cmd_runner=runner,
                now_fn=_now,
                sleep_fn=lambda _sec: sleeps.append(_sec),
            )
            self.assertEqual(code, 0)
            self.assertEqual(calls, ["885001.TI"])
            self.assertEqual(sleeps, [])
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["items"][0]["code"], "000002.SZ")

            sleeps.clear()
            calls.clear()
            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885001.TI", "885003.TI"],
                refresh=True,
                sleep_sec=0.2,
                cmd_runner=runner,
                now_fn=_now,
                sleep_fn=lambda _sec: sleeps.append(_sec),
            )
            self.assertEqual(code, 0)
            self.assertEqual(calls, ["885001.TI", "885003.TI"])
            self.assertEqual(sleeps, [0.2])

            sleeps.clear()
            calls.clear()
            before = target.read_bytes()
            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885001.TI", "885002.TI"],
                dry_run=True,
                sleep_sec=0.2,
                cmd_runner=runner,
                now_fn=_now,
                sleep_fn=lambda _sec: sleeps.append(_sec),
            )
            self.assertEqual(code, 0)
            self.assertTrue(summary["dry_run"])
            self.assertEqual(summary["fetched_count"], 0)
            self.assertEqual(summary["planned_codes"], ["885002.TI"])
            self.assertEqual(calls, [])
            self.assertEqual(sleeps, [])
            self.assertFalse(any(w.startswith("dry_run_plan:") for w in summary["warnings"]))
            self.assertEqual(target.read_bytes(), before)
            self.assertFalse((cache / "constituents_885002_TI.json").exists())

            stale = dict(fresh)
            stale["fetched_at"] = "2026-12-01T00:00:00+08:00"
            stale["items"] = [{"code": "000009.SZ", "name": "保留"}]
            (cache / "constituents_885002_TI.json").write_text(json.dumps(stale), encoding="utf-8")
            kept = (cache / "constituents_885002_TI.json").read_bytes()
            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885002.TI", "885003.TI"],
                refresh=True,
                sleep_sec=0,
                cmd_runner=runner,
                now_fn=_now,
            )
            self.assertEqual(code, 0)
            self.assertEqual(summary["failed_count"], 1)
            self.assertEqual(summary["failed"], ["885002.TI"])
            self.assertEqual(summary["fetched_count"], 1)
            self.assertEqual((cache / "constituents_885002_TI.json").read_bytes(), kept)

            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885002.TI"],
                refresh=True,
                sleep_sec=0,
                cmd_runner=runner,
                now_fn=_now,
            )
            self.assertEqual(code, 1)
            self.assertEqual(summary["fetched_count"], 0)
            self.assertEqual(summary["skipped_fresh_count"], 0)
            self.assertEqual((cache / "constituents_885002_TI.json").read_bytes(), kept)

    def test_boards_unreachable_falls_back_to_core_whitelist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_cn_concept.json").write_text(
                json.dumps(_catalog([
                    {"thscode": "885001.TI", "name": "网络安全"},
                    {"thscode": "999999.TI", "name": "量子科技不存在的别名"},
                ])),
                encoding="utf-8",
            )

            def runner(*args: str) -> dict:
                self.assertEqual(args[1], "constituents")
                self.assertEqual(args[-1], "885001.TI")
                return _members("885001.TI", [{"code": "300001.SZ", "name": "合成网安"}])

            def explode(_url: str, _timeout: float) -> dict:
                raise TimeoutError("18975 down")

            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                sleep_sec=0,
                cmd_runner=runner,
                boards_fetcher=explode,
                now_fn=_now,
            )
            self.assertEqual(code, 0)
            self.assertEqual(summary["selected_count"], 1)
            self.assertEqual(summary["fetched_count"], 1)
            self.assertIn("boards_unavailable", summary["warnings"])
            self.assertIn("degraded_to_core_whitelist", summary["warnings"])
            written = json.loads((cache / "constituents_885001_TI.json").read_text(encoding="utf-8"))
            self.assertEqual(written["items"], [{"code": "300001.SZ", "name": "合成网安"}])
            self.assertEqual(list(cache.glob("constituents_*.json")), [cache / "constituents_885001_TI.json"])

    def test_noise_word_boundaries_default_now_patch_and_double_fault(self) -> None:
        self.assertTrue(sync._is_noise_name("ST板块"))
        self.assertTrue(sync._is_noise_name("*ST概念"))
        self.assertTrue(sync._is_noise_name("MSCI中国"))
        self.assertFalse(sync._is_noise_name("Starlink"))
        self.assertFalse(sync._is_noise_name("EAST"))
        self.assertFalse(sync._is_noise_name("Stablecoin"))
        self.assertFalse(sync._is_noise_name("网络安全"))

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_cn_concept.json").write_text(
                json.dumps(_catalog([{"thscode": "885001.TI", "name": "网络安全"}])),
                encoding="utf-8",
            )
            with mock.patch.object(sync, "_default_now", _now):
                code, summary = sync.sync_concept_constituents(
                    cache_dir=cache,
                    codes=["885001.TI"],
                    sleep_sec=0,
                    cmd_runner=lambda *args: _members(args[-1], [{"thscode": "000001.SZ", "name": "合成"}]),
                )
            self.assertEqual(code, 0)
            self.assertEqual(summary["fetched_count"], 1)
            written = json.loads((cache / "constituents_885001_TI.json").read_text(encoding="utf-8"))
            self.assertEqual(written["fetched_at"], NOW)

        with tempfile.TemporaryDirectory() as tmp:
            empty_cache = Path(tmp)

            def fail_catalog(*_args: str) -> dict:
                raise RuntimeError("catalog down")

            def fail_boards(_url: str, _timeout: float) -> dict:
                raise TimeoutError("18975 down")

            code, summary = sync.sync_concept_constituents(
                cache_dir=empty_cache,
                sleep_sec=0,
                cmd_runner=fail_catalog,
                boards_fetcher=fail_boards,
                now_fn=_now,
            )
            self.assertEqual(code, 1)
            self.assertEqual(summary["selected_count"], 0)
            self.assertIn("boards_unavailable", summary["warnings"])
            self.assertIn("catalog_refresh_failed:RuntimeError", summary["warnings"])
            self.assertNotIn("degraded_to_core_whitelist", summary["warnings"])

    def test_egm_round1_core_22_noise_empty_array_loopback_and_sleep_validation(self) -> None:
        self.assertEqual(len(sync.CORE_CONCEPT_NAMES), 19)
        self.assertEqual(sync.MAX_CONCEPT_CONSTITUENTS, 600)
        self.assertEqual(len(sync.NOISE_NAME_SUBSTRINGS), 71)
        for absent in ("CPO", "共封装光学", "半导体", "后量子密码", "人工智能", "芯片概念", "DeepSeek概念"):
            self.assertNotIn(absent, sync.CORE_CONCEPT_NAMES)
        for kept in (*sync.CORE_CONCEPT_NAMES, "人工智能", "军工", "芯片概念", "共封装光学(CPO)", "DeepSeek概念", "Starlink", "EAST", "Stablecoin"):
            self.assertFalse(sync.is_noise_concept_name(kept), kept)
        for noisy in (
            "国企改革", "央企", "专精特新", "中字头", "预增", "高股息", "QFII重仓", "基金重仓", "ST板块",
            "中国AI50", "海峡两岸", "横琴新区", "新疆振兴", "共同富裕", "自由贸易港",
        ):
            self.assertTrue(sync.is_noise_concept_name(noisy), noisy)

        with self.assertRaises(ValueError):
            sync._default_boards_fetcher("https://example.com/api/boards", 1.0)
        with tempfile.TemporaryDirectory() as tmp:
            err_buf = io.StringIO()
            old_err = sys.stderr
            sys.stderr = err_buf
            try:
                rc_ext = sync.main([
                    "--cache-dir", tmp,
                    "--boards-url", "https://example.com/api/boards",
                    "--sleep-sec", "0",
                ])
            finally:
                sys.stderr = old_err
            self.assertEqual(rc_ext, 2)
            self.assertIn("loopback", err_buf.getvalue())
            with self.assertRaises(ValueError):
                sync.sync_concept_constituents(
                    cache_dir=Path(tmp),
                    boards_url="https://example.com/api/boards",
                    sleep_sec=0,
                    cmd_runner=lambda *_a: _members("885001.TI", [{"thscode": "000001.SZ", "name": "合成"}]),
                    now_fn=_now,
                )

        with mock.patch.object(sync, "run_hithink_cmd", return_value={"ok": True}) as mock_run:
            sync._default_cmd_runner("index", "catalog", "--tag", "cn_concept")
        self.assertTrue(mock_run.call_args.kwargs.get("require_env_file"))

        for bad_sleep in ("nan", "inf", "-1"):
            self.assertEqual(sync.main(["--codes", "885001.TI", "--sleep-sec", bad_sleep]), 2)

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_cn_concept.json").write_text(json.dumps(_catalog([
                {"thscode": "885001.TI", "name": "网络安全"},
                {"thscode": "885777.TI", "name": "超大概念"},
            ])), encoding="utf-8")
            old_file = cache / "constituents_885001_TI.json"
            old_payload = {
                "schema_version": 1,
                "kind": "constituents",
                "index_code": "885001.TI",
                "source": "hithink-finance index.constituents",
                "fetched_at": "2026-12-01T00:00:00+08:00",
                "items": [{"code": "000009.SZ", "name": "健康旧缓存"}],
            }
            old_file.write_text(json.dumps(old_payload), encoding="utf-8")
            before = old_file.read_bytes()
            boards_arr = cache / "boards_arr.json"
            boards_arr.write_text(json.dumps([
                {"code": "885001.TI", "name": "网络安全", "amount": 20_000_000_000},
                {"code": "885098.TI", "name": "国企改革", "amount": 90_000_000_000},
            ]), encoding="utf-8")
            code, summary = sync.sync_concept_constituents(
                cache_dir=cache,
                boards_json=boards_arr,
                top_n=2,
                refresh=True,
                sleep_sec=0,
                cmd_runner=lambda *args: _members(args[-1], []),
                now_fn=_now,
            )
            self.assertEqual(code, 1)
            self.assertEqual(summary["fetched_count"], 0)
            self.assertEqual(summary["failed"], ["885001.TI"])
            self.assertIn("empty_constituents:885001.TI", summary["warnings"])
            self.assertIn("core_concept_not_in_catalog:AI智能体", summary["warnings"])
            self.assertEqual(old_file.read_bytes(), before)

            # Empty cached file inside TTL must auto-refetch and report oversized concepts non-fatally.
            empty_fresh = cache / "constituents_885777_TI.json"
            empty_fresh.write_text(json.dumps({
                "schema_version": 1,
                "kind": "constituents",
                "index_code": "885777.TI",
                "source": "hithink-finance index.constituents",
                "fetched_at": NOW,
                "items": [],
            }), encoding="utf-8")
            big_members = [{"thscode": f"{i:06d}.SZ", "name": f"合成{i}"} for i in range(1, 602)]
            rc_heal, sum_heal = sync.sync_concept_constituents(
                cache_dir=cache,
                codes=["885777.TI"],
                sleep_sec=0,
                cmd_runner=lambda *args: _members(args[-1], big_members),
                now_fn=_now,
            )
            self.assertEqual(rc_heal, 0)
            self.assertEqual(sum_heal["skipped_fresh_count"], 0)
            self.assertEqual(sum_heal["fetched_count"], 1)
            self.assertEqual(sum_heal["oversized_count"], 1)
            self.assertEqual(sum_heal["oversized_codes"], ["885777.TI"])
            self.assertEqual(len(json.loads(empty_fresh.read_text(encoding="utf-8"))["items"]), 601)


if __name__ == "__main__":
    unittest.main()
