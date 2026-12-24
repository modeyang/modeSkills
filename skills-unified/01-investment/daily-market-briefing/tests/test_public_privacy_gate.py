#!/usr/bin/env python3
"""Unit tests for public_privacy_gate.py (synthetic data only).

Covers:
  - Positive cases: clean public research HTML/JSON containing English
    `unit cost`, `quantity growth`, and synthetic company names with public
    stock price analysis (no holding metrics / exposure keywords) pass with rc=0.
  - Hard-redline negative cases: static markers (#sec-6, id="sec-6",
    class="sensitive", data-privacy="off", b-ledger, portfolio-sync,
    privacyBtn, rzrqFundKey, fund_key, account_id) and dynamic synthetic SQLite
    fingerprints (account_id, holding name/code + exact cost/quantity/value,
    holding name + 成本价/持仓股数/持仓市值/浮盈/仓位占比) must all fail with
    non-zero exit code and NEVER echo raw matched text or fingerprint values.
  - Explicit dynamic_checked=False reporting when DB is absent or --no-dynamic
    is passed.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
GATE_SCRIPT = SCRIPTS_DIR / "public_privacy_gate.py"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import public_privacy_gate as gate  # noqa: E402


SYNTHETIC_ACCOUNT_ID = "8899001122"
SYNTHETIC_COMPANY = "示例科技"
SYNTHETIC_CODE = "309999"
SYNTHETIC_QTY = "1400"
SYNTHETIC_COST = "35.6980"
SYNTHETIC_VALUE = "43274.00"
SYNTHETIC_PRICE = "30.91"


def _create_synthetic_portfolio_db(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE observed_snapshots ("
            "run_id INTEGER PRIMARY KEY, "
            "account TEXT NOT NULL, "
            "date TEXT NOT NULL, "
            "source_time TEXT NOT NULL, "
            "payload TEXT NOT NULL)"
        )
        payload = {
            "account_id": SYNTHETIC_ACCOUNT_ID,
            "date": "2026-12-22",
            "source_time": "2026-12-22T07:30:00+08:00",
            "positions": [
                {
                    "code": SYNTHETIC_CODE,
                    "name": SYNTHETIC_COMPANY,
                    "quantity": SYNTHETIC_QTY,
                    "price": SYNTHETIC_PRICE,
                    "cost": SYNTHETIC_COST,
                    "value": SYNTHETIC_VALUE,
                    "market": "1",
                }
            ],
        }
        conn.execute(
            "INSERT INTO observed_snapshots (run_id, account, date, source_time, payload) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                10,
                SYNTHETIC_ACCOUNT_ID,
                "2026-12-22",
                "2026-12-22T07:30:00+08:00",
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        conn.commit()


class PublicPrivacyGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tdir = Path(self.tmpdir.name)
        self.db_path = self.tdir / "synthetic_portfolio.sqlite"
        _create_synthetic_portfolio_db(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(GATE_SCRIPT), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_clean_public_report_with_english_cost_quantity_and_company_passes(self) -> None:
        clean_html = self.tdir / "clean_report.html"
        clean_html.write_text(
            "<!doctype html><html><body data-view=\"full\">"
            "<h1>行业研报</h1>"
            "<p>BOM unit cost dropped 8% YoY while wafer supply quantity growth reached 15%.</p>"
            f"<p>{SYNTHETIC_COMPANY}（{SYNTHETIC_CODE}）昨日收盘价 {SYNTHETIC_PRICE} 元，"
            "公司总市值约 520 亿元，属于公开二级市场行情评述，不涉及个人仓位信息。</p>"
            "<p>This topic is price sensitive in normal prose without any HTML class marker.</p>"
            "</body></html>",
            encoding="utf-8",
        )
        res = self._run_cli(
            str(clean_html),
            "--portfolio-db",
            str(self.db_path),
            "--json",
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertTrue(data["dynamic_checked"])
        self.assertEqual(data["findings"], [])
        self.assertEqual(data["checked_files"], [str(clean_html)])

    def test_missing_db_and_no_dynamic_explicitly_report_dynamic_unchecked(self) -> None:
        clean_html = self.tdir / "clean.html"
        clean_html.write_text("<html><body><p>公开早盘摘要</p></body></html>", encoding="utf-8")

        missing_db = self.tdir / "does_not_exist.sqlite"
        res_missing = self._run_cli(
            str(clean_html), "--portfolio-db", str(missing_db), "--json"
        )
        self.assertEqual(res_missing.returncode, 0, res_missing.stdout + res_missing.stderr)
        data_missing = json.loads(res_missing.stdout)
        self.assertTrue(data_missing["ok"])
        self.assertFalse(data_missing["dynamic_checked"])
        self.assertEqual(data_missing["reason"], "db_not_found")

        res_disabled = self._run_cli(str(clean_html), "--no-dynamic", "--json")
        self.assertEqual(res_disabled.returncode, 0, res_disabled.stdout + res_disabled.stderr)
        data_disabled = json.loads(res_disabled.stdout)
        self.assertTrue(data_disabled["ok"])
        self.assertFalse(data_disabled["dynamic_checked"])
        self.assertEqual(data_disabled["reason"], "disabled_by_flag")

    def test_static_redline_rules_block_without_echoing_source_text(self) -> None:
        cases = [
            ("sec6_anchor", '<a href="#sec-6">6. 持仓暴露</a>', "#sec-6"),
            ("sec6_id_double", '<section id="sec-6">secret-marker-alpha</section>', "secret-marker-alpha"),
            ("sec6_id_single", "<section id='sec-6'>secret-marker-beta</section>", "secret-marker-beta"),
            ("sensitive_class_double", '<td class="r sensitive">99,999.00</td>', "99,999.00"),
            ("sensitive_class_single", "<span class='sensitive'>88,888.00</span>", "88,888.00"),
            ("data_privacy_attr", '<body data-view="full" data-privacy="off">', "data-privacy"),
            ("ledger_badge_class", '<span class="badge b-ledger">账本快照</span>', "账本快照"),
            ("portfolio_sync_marker", "<span>portfolio-sync run 99</span>", "run 99"),
            ("privacy_btn", '<button id="privacyBtn">脱敏</button>', "脱敏"),
            ("rzrq_fund_key", '{"rzrqFundKey": "synthetic-secret-token"}', "synthetic-secret-token"),
            ("fund_key", '{"fund_key": "synthetic-fk-value"}', "synthetic-fk-value"),
            ("account_id_key", '{"account_id": "synthetic-acc-label"}', "synthetic-acc-label"),
        ]
        for label, snippet, forbidden_echo in cases:
            with self.subTest(case=label):
                target = self.tdir / f"{label}.html"
                target.write_text(f"<html>\n<body>\n{snippet}\n</body>\n</html>\n", encoding="utf-8")
                res = self._run_cli(str(target), "--no-dynamic")
                self.assertNotEqual(res.returncode, 0, f"Expected violation for {label}")
                combined = res.stdout + res.stderr
                self.assertIn(":L3 ", combined)
                self.assertNotIn(forbidden_echo, combined)

    def test_dynamic_account_id_blocked_without_leaking_value(self) -> None:
        leaked = self.tdir / "leak_account.html"
        leaked.write_text(
            f"<html><body><p>账户编号 {SYNTHETIC_ACCOUNT_ID} 汇总</p></body></html>",
            encoding="utf-8",
        )
        res = self._run_cli(str(leaked), "--portfolio-db", str(self.db_path))
        self.assertNotEqual(res.returncode, 0)
        combined = res.stdout + res.stderr
        self.assertIn("dynamic_account_id", combined)
        self.assertNotIn(SYNTHETIC_ACCOUNT_ID, combined)

    def test_dynamic_holding_exact_metrics_blocked_raw_stripped_and_comma_variants(self) -> None:
        leak_cases = [
            ("raw_cost_trailing_zero", f"<p>{SYNTHETIC_COMPANY} 买点 {SYNTHETIC_COST}</p>", SYNTHETIC_COST),
            ("stripped_cost_no_zero", f"<p>{SYNTHETIC_COMPANY} 参考 35.698</p>", "35.698"),
            ("raw_quantity", f"<tr><td>{SYNTHETIC_CODE}</td><td>{SYNTHETIC_QTY}</td></tr>", SYNTHETIC_QTY),
            ("comma_quantity", f"<tr><td>{SYNTHETIC_COMPANY}</td><td>1,400</td></tr>", "1,400"),
            (
                "comma_value_across_verbose_html_tags",
                (
                    f'<tr><td class="col-name" data-sort="1"><b>{SYNTHETIC_COMPANY}</b></td>'
                    '<td class="col-pad" style="padding:4px 8px;color:#333;font-variant-numeric:tabular-nums">说明</td>'
                    '<td class="col-val" style="text-align:right;font-weight:700">43,274.00</td></tr>'
                ),
                "43,274.00",
            ),
            ("stripped_value_integer", f"<p>{SYNTHETIC_COMPANY} 合计 43274 元</p>", "43274"),
        ]
        for label, snippet, forbidden_val in leak_cases:
            with self.subTest(case=label):
                target = self.tdir / f"{label}.html"
                target.write_text(f"<html><body>\n{snippet}\n</body></html>", encoding="utf-8")
                res = self._run_cli(
                    str(target), "--portfolio-db", str(self.db_path), "--json"
                )
                self.assertNotEqual(res.returncode, 0, f"Expected dynamic block for {label}")
                combined = res.stdout + res.stderr
                self.assertNotIn(SYNTHETIC_COMPANY, combined)
                self.assertNotIn(SYNTHETIC_CODE, combined)
                self.assertNotIn(forbidden_val, combined)
                payload = json.loads(res.stdout)
                self.assertFalse(payload["ok"])
                self.assertTrue(payload["dynamic_checked"])
                rules = {f["rule"] for f in payload["findings"]}
                self.assertIn("dynamic_holding_metric_cooccurrence", rules)
                self.assertIn("dynamic_holding_metric_cooccurrence", res.stderr)

    def test_dynamic_holding_chinese_exposure_keywords_blocked(self) -> None:
        keyword_cases = [
            f"<p>{SYNTHETIC_COMPANY} 成本价偏高需跟踪</p>",
            f"<p>{SYNTHETIC_COMPANY} 持仓股数不变</p>",
            f"<p>{SYNTHETIC_COMPANY} 持仓市值略降</p>",
            f"<p>{SYNTHETIC_COMPANY} 当前浮盈收窄</p>",
            f"<p>{SYNTHETIC_COMPANY} 仓位占比第一</p>",
            f"<p>{SYNTHETIC_CODE} 持仓占比 25%</p>",
        ]
        for idx, snippet in enumerate(keyword_cases):
            with self.subTest(idx=idx):
                target = self.tdir / f"kw_{idx}.html"
                target.write_text(f"<html><body>\n{snippet}\n</body></html>", encoding="utf-8")
                res = self._run_cli(str(target), "--portfolio-db", str(self.db_path))
                self.assertNotEqual(res.returncode, 0)
                combined = res.stdout + res.stderr
                self.assertIn("dynamic_holding_keyword_cooccurrence", combined)
                self.assertNotIn(SYNTHETIC_COMPANY, combined)
                self.assertNotIn(SYNTHETIC_CODE, combined)

    def test_short_int_quantity_avoids_public_prose_false_positives_and_blocks_real_leaks(self) -> None:
        # Build synthetic DB with 3-digit holdings (200 / 300 / 600)
        short_db = self.tdir / "short_int_portfolio.sqlite"
        with sqlite3.connect(short_db) as conn:
            conn.execute(
                "CREATE TABLE observed_snapshots ("
                "run_id INTEGER PRIMARY KEY, account TEXT NOT NULL, date TEXT NOT NULL, "
                "source_time TEXT NOT NULL, payload TEXT NOT NULL)"
            )
            payload = {
                "account_id": "9988776655",
                "date": "2026-12-23",
                "source_time": "2026-12-23T15:36:00+08:00",
                "positions": [
                    {
                        "code": "002432",
                        "name": "示例医疗",
                        "quantity": "600",
                        "price": "69.85",
                        "cost": "62.415",
                        "value": "41910.00",
                    },
                    {
                        "code": "300260",
                        "name": "示例应材",
                        "quantity": "200",
                        "price": "40.28",
                        "cost": "41.125",
                        "value": "8056.00",
                    },
                    {
                        "code": "301047",
                        "name": "示例生物",
                        "quantity": "300",
                        "price": "103.67",
                        "cost": "98.510",
                        "value": "31101.00",
                    },
                ],
            }
            conn.execute(
                "INSERT INTO observed_snapshots VALUES (1, '9988776655', '2026-12-23', '2026-12-23T15:36:00+08:00', ?)",
                (json.dumps(payload, ensure_ascii=False),),
            )
            conn.commit()

        # Public market prose mentioning 沪深300 / 200亿 / 300只 / 600家 near company names must pass
        public_html = self.tdir / "public_market_prose.html"
        public_html.write_text(
            "<html><body>"
            "<p>示例生物与示例应材所属板块相对沪深300偏弱，板块成交200亿元，上涨300只，全市场跌停与弱势股超600家。</p>"
            "</body></html>",
            encoding="utf-8",
        )
        res_clean = self._run_cli(str(public_html), "--portfolio-db", str(short_db), "--json")
        self.assertEqual(res_clean.returncode, 0, res_clean.stdout + res_clean.stderr)
        self.assertTrue(json.loads(res_clean.stdout)["ok"])

        # True short-int holding leaks with portfolio context words must be 100% blocked
        leak_cases = [
            ("shares_suffix", "<p>示例医疗 600股 收盘观察</p>", "600"),
            ("holding_prefix", "<p>示例生物 持仓300 跟踪</p>", "300"),
            ("reduce_context", "<p>示例应材 昨日减持 200 笔录</p>", "200"),
            ("table_with_context", "<tr><td>示例医疗</td><td>持有</td><td>600</td></tr>", "600"),
        ]
        for label, snippet, secret_num in leak_cases:
            with self.subTest(case=label):
                target = self.tdir / f"short_leak_{label}.html"
                target.write_text(f"<html><body>\n{snippet}\n</body></html>", encoding="utf-8")
                res = self._run_cli(str(target), "--portfolio-db", str(short_db), "--json")
                self.assertNotEqual(res.returncode, 0, f"Expected block for {label}")
                combined = res.stdout + res.stderr
                self.assertIn("dynamic_holding_metric_cooccurrence", combined)
                self.assertNotIn(secret_num, combined)

    def test_numeric_variants_helper_handles_zero_and_decimals(self) -> None:
        self.assertEqual(gate._numeric_variants("0"), set())
        self.assertEqual(gate._numeric_variants("0.00"), set())
        self.assertIn("35.6980", gate._numeric_variants("35.6980"))
        self.assertIn("35.698", gate._numeric_variants("35.6980"))
        self.assertIn("43274.00", gate._numeric_variants("43274.00"))
        self.assertIn("43274", gate._numeric_variants("43274.00"))
        self.assertIn("43,274.00", gate._numeric_variants("43274.00"))
        self.assertIn("43,274", gate._numeric_variants("43274.00"))


if __name__ == "__main__":
    unittest.main()
