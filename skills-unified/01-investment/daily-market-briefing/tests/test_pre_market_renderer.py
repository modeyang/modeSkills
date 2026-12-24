#!/usr/bin/env python3
"""Self-contained unit tests for the dual-track pre-market HTML renderer.

Uses synthetic fixtures only so tests run deterministically in any environment
with zero external network or database dependencies.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from md_parser import parse_document, render_inline  # noqa: E402
from pre_market_renderer import (  # noqa: E402
    BASE_CSS,
    audit_rendered_html,
    render_from_json,
    render_from_markdown,
    render_pre_market,
)
from schema import validate_pre_market_data  # noqa: E402


SYNTHETIC_FULL_JSON = {
    "meta": {
        "trade_date": "2026-12-16",
        "as_of": "2026-12-16T07:35:00+08:00",
        "is_trading_day": True,
        "prev_trade_date": "2026-12-15",
        "audit_gap_count": 2,
        "chatgpt_consistency": {
            "status": "unavailable",
            "summary": "未提取到当日正文，无法比对。",
        },
        "footer_note": "已过 EGM 盲审（拔刺 2 条）",
    },
    "executive_summary": {
        "verdict_tags": [
            {"label": "A股结构", "value": "指数分化·个股普跌", "tone": "warn"},
            {"label": "短线情绪", "value": "6板→3板", "tone": "down"},
            {"label": "隔夜外围", "value": "美股续跌", "tone": "down"},
            {"label": "政策持仓", "value": "11月数据落地", "tone": "neutral"},
        ],
        "judgment": "盘前不预判开盘方向，重点观察宽度与成交配合。",
        "facts": [
            {
                "source_tier": "verified",
                "title": "央行逆回购操作",
                "text": "开展1,815亿元隔夜逆回购，见[公开市场业务交易公告[2026]第243号](https://www.pbc.gov.cn/demo/243.html)。",
                "caveat": "净投放为媒体测算，不作公告口径。",
            },
            {
                "source_tier": "hithink",
                "title": "市场宽度",
                "text": "上涨2,146只、下跌3,261只、平盘171只，上证指数跌0.14%。",
            },
        ],
    },
    "ashare_structure": {
        "indices": [
            {"name": "上证指数", "close": 3627.56, "pct": -0.14, "amount_yi": 6495.07},
            {"name": "科创50", "close": 1343.80, "pct": 0.80, "amount_yi": 822.76},
        ],
        "breadth": {
            "total": 5587,
            "up": 2146,
            "down": 3261,
            "flat": 171,
            "missing_pct": 9,
            "amount_yi": 13605.09,
            "missing_amount": 5,
            "media_note": "媒体称全市场约1.36万亿元",
        },
        "industries_top_up": [{"name": "半导体设备", "pct": 4.01}],
        "industries_top_down": [{"name": "海洋捕捞", "pct": -4.86}],
        "concepts_top_up": [{"name": "光刻机", "pct": 1.28}],
        "concepts_top_down": [{"name": "华为昇腾", "pct": -2.82}],
        "watched_sectors": [{"name": "人形机器人", "pct": 1.11, "note": "重点追踪"}],
        "judgment": "科创相对偏强但宽度不足。",
    },
    "overseas": {
        "us_indices": [
            {"name": "道指", "value": "47,713.51", "pct": -1.62},
            {"name": "纳指", "value": "23,106.43", "pct": -0.87},
        ],
        "tech_semi": [{"name": "英伟达", "pct": -3.56, "note": "科技"}],
        "china_adr_global": [{"name": "金龙指数", "pct": -1.20}],
        "commodities_fx": [{"name": "COMEX黄金", "pct": 0.96, "value": "$3,724.9/oz"}],
        "macro_events": [
            {"indicator": "11月核心PPI环比", "actual": "+0.4%", "expected": "0.2%", "prev": "—"}
        ],
        "judgment": "外围偏弱构成外部压制线索。",
    },
    "domestic_policy": {
        "nbs_metrics": [
            {"name": "规上工业增加值", "value": "+4.6% 同比", "note": "环比+0.31%", "tone": "up"}
        ],
        "pboc_ops": [
            {
                "tool": "隔夜逆回购",
                "amount": "1,815亿",
                "note": "见[公开市场业务交易公告[2026]第243号](https://www.pbc.gov.cn/demo/243.html)",
            }
        ],
        "policy_items": [
            {
                "title": "现代化产业体系",
                "source_tier": "media",
                "text": "媒体转载报道强调实体经济与新兴产业。",
            }
        ],
        "kb_check": {"summary": "近7日无新增信号，主题库有未核线索。"},
        "judgment": "生产端相对强于需求端。",
    },
    "hotspots": {
        "sentiment_compare": {
            "curr": {"date": "12-15", "lu": 41, "ld": 42, "broken": 28, "max_board": 3},
            "prev": {"date": "12-14", "lu": 51, "ld": 15, "broken": 41, "max_board": 6},
        },
        "ladder": {
            "3": ["样本高标A"],
            "2": ["样本二板B", "样本二板C"],
            "1_count": 35,
        },
        "reason_tags": [{"tag": "人形机器人", "count": 8}],
        "anomalies": [{"stock": "样本股X", "note": "跨池分类矛盾，仅披露不推断。"}],
        "company_events": [
            {
                "category": "buyback_order",
                "company": "样本科技",
                "summary": "拟回购25亿元至50亿元。",
                "source_url": "https://example.com/buyback",
                "source_name": "媒体摘要",
                "source_tier": "media",
            },
            {
                "category": "risk_clarify",
                "company": "样本制造",
                "summary": "澄清不从事相关核心零部件业务。",
                "source_url": "https://example.com/risk",
                "source_name": "每经",
                "source_tier": "media",
            },
            {
                "category": "industry_dividend",
                "company": "沪市中期分红",
                "summary": "已披露中期分红总额超7,400亿元。",
                "source_url": "https://example.com/div",
                "source_name": "上交所转述",
                "source_tier": "hithink",
            },
        ],
        "judgment": "短线情绪转弱，追涨证伪风险上升。",
    },
    "portfolio": {
        "run_id": 102,
        "snapshot_date": "2026-12-15",
        "reconciliation": "passed",
        "total_mv": 168791.30,
        "total_cost": 169465.98,
        "trades_summary": {"count": 25, "buy": 130375.27, "sell": 161844.00, "net": -31468.73},
        "holdings": [
            {
                "code": "301413",
                "name": "样本持仓A",
                "qty": 600,
                "cost": 96.407,
                "price": 97.20,
                "mv": 58320.00,
                "weight": 60.0,
                "day_pct": 5.66,
                "day_amt_yi": 11.32,
                "action": "做T不变",
                "intel": "主力资金净流入示例。",
            },
            {
                "code": "688729",
                "name": "样本持仓B",
                "qty": 400,
                "cost": 29.598,
                "price": 29.30,
                "mv": 11720.00,
                "weight": 40.0,
                "day_pct": -1.41,
                "day_amt_yi": 15.31,
                "action": "新进",
            },
        ],
        "cleared": [{"name": "样本清仓C", "prev_qty": 800}],
        "reconciliation_gap": "历史成交存在跨颗粒度重复记录，需去重。",
        "judgment": "前三大集中度高，需关注细分板块宽度。",
    },
    "watchlist_calendar": {
        "conditions": [
            {
                "title": "宽度与指数",
                "baseline": "上涨占比38.41%，上证3,627.56点。",
                "trigger": "上涨占比>50%且站上3,627.56记为修复。",
                "boundary": "盘前不预判达成。",
            },
            {
                "title": "短线情绪",
                "baseline": "涨停41、跌停42、炸板28。",
                "trigger": "跌停>42则风险扩散增强。",
                "boundary": "需核验实时池日期。",
            },
        ],
        "calendar": [
            {"time": "21:30", "region": "美国", "event": "美国11月零售销售", "source_tier": "media"}
        ],
    },
    "audit_gaps": [
        "缺口 1：未取得同口径前日全量快照。",
        "缺口 2：ChatGPT 会话正文未提取。",
    ],
}


SYNTHETIC_FALLBACK_MD = """---
title: A股早盘财经汇总与盘前研判｜2026-12-16
trade_date: 2026-12-16
as_of: 2026-12-16T07:35:00+08:00
---

> 数据截点：2026-12-16 07:35 北京时间；A 股尚未开盘。

## 1. 盘前结论

**事实**

- 央行12月15日操作见[公开市场业务交易公告[2026]第243号](https://www.pbc.gov.cn/demo/243.html)与[第25号](https://www.pbc.gov.cn/demo/25.html)，上证指数跌0.14%，科创50涨0.80%。
- *ST宝馨（002514）在涨停池出现，不按斜体解析。

**研判**：个股下跌面较广，盘前先按观察处理。

## 2. 前一交易日 A 股结构

| 指数 | 收盘 | 涨跌 |
|---|---:|---:|
| 上证指数 | 3,627.56 | -0.14% |
| 科创50 | 1,343.80 | +0.80% |

**研判｜** 科创强于主板，需看宽度配合。

## 3. 隔夜外围市场与跨资产映射

**事实｜已核原文：** [日本央行决议 PDF](https://www.boj.or.jp/demo.pdf)生效。
**待核｜** 社交媒体传闻未核原站。

## 4. 国内政策、宏观数据与消息核验

**事实**

- **已核国家统计局原文**：规上工业增加值同比增长4.6%。

## 5. 热点、涨停梯队与公司事件

**事实｜同花顺特色数据**

- 涨停41、跌停42、炸板28。

## 6. 持仓快照与组合暴露

| 代码 | 名称 | 数量 | 市值（元） | 占比 |
|---|---|---:|---:|---:|
| 301413 | 样本A | 600 | 58,320.00 | 100% |

**对账缺口｜** 本地发布队列仍有待处理记录。

## 7. 今日观察条件、日历与风险边界

**研判｜条件观察**

1. 宽度与指数：12月15日上涨占比38.41%。若今日上涨占比超过50%，记为修复。盘前不预判达成。
2. 科创与半导体链：科创50收1,343.80点。观察能否维持在该点位上方。不等于必然上涨。
3. 短线情绪：涨停41、跌停42。若跌停超过42只，记为风险扩散。实时池日期需确认。

### ChatGPT 简报与本地底稿一致性检查

未提取到当日正文，当日一致性不可核。

### 来源与执行缺口

- 缺口一：样本无逐股时间戳。
- 缺口二：未取得全市场炸板率。

已过 EGM 盲审（拔刺 3 条）。
"""


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def _rel_luminance(hex_color: str) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = _hex_to_rgb(hex_color)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


class PreMarketRendererTests(unittest.TestCase):
    def test_nested_bracket_markdown_links_and_safety(self) -> None:
        raw = (
            "见[公开市场业务交易公告[2026]第243号]"
            "(https://www.pbc.gov.cn/path/243.html)与"
            "[多层[嵌套[标签]]说明](https://example.com/a_(1).pdf)，"
            "危险链接[点我](javascript:alert(1))不应成链，*ST宝馨保持原样。"
        )
        rendered = render_inline(raw)
        self.assertIn(
            '<a href="https://www.pbc.gov.cn/path/243.html" target="_blank" rel="noopener noreferrer">'
            "公开市场业务交易公告[2026]第243号</a>",
            rendered,
        )
        self.assertIn(
            '<a href="https://example.com/a_(1).pdf" target="_blank" rel="noopener noreferrer">'
            "多层[嵌套[标签]]说明</a>",
            rendered,
        )
        self.assertNotIn("javascript:alert", rendered.split('href="')[1] if 'href="' in rendered else "")
        self.assertNotIn('href="javascript:', rendered)
        self.assertIn("*ST宝馨", rendered)
        self.assertNotIn("<em>ST", rendered)

    def test_section7_watch_conditions_render_as_cards_not_single_paragraph(self) -> None:
        out = render_from_markdown(SYNTHETIC_FALLBACK_MD)
        self.assertEqual(out.count('class="watch-card"'), 3)
        self.assertIn("宽度与指数", out)
        self.assertIn("科创与半导体链", out)
        self.assertIn("短线情绪", out)
        # Ensure it was NOT flattened into a single <p>1. ... 2. ... 3. ...</p>
        self.assertIsNone(re.search(r"<p>[^<]*1\.\s*宽度与指数.*2\.\s*科创", out))

    def test_section7_table_format_also_renders_as_cards(self) -> None:
        md = """---
trade_date: 2026-12-21
---
## 7. 今日观察条件、日历与风险边界

| 时间 | 关注 | 判断变更条件 |
|---|---|---|
| 09:35–10:00 | 市场宽度 | 若上涨家数过半则上修判断。 |
| 12 月 23 日 | 美国 GDP | [BEA 日历](https://www.bea.gov/news/schedule)已核原文。 |
"""
        out = render_from_markdown(md)
        self.assertEqual(out.count('class="watch-card"'), 2)
        self.assertIn("https://www.bea.gov/news/schedule", out)

    def test_sidecar_json_validation_and_full_render_zero_external_assets(self) -> None:
        ok, errs = validate_pre_market_data(SYNTHETIC_FULL_JSON)
        self.assertTrue(ok, f"Unexpected validation errors: {errs}")

        out = render_from_json(SYNTHETIC_FULL_JSON)
        issues = audit_rendered_html(out)
        self.assertEqual(issues, [], f"Audit issues: {issues}")

        # Verify key sections, nested link resolution, SVG CSS vars, interactive hooks
        for sec_id in ("sec-1", "sec-2", "sec-3", "sec-4", "sec-5", "sec-6", "sec-7", "sec-audit"):
            self.assertIn(f'id="{sec_id}"', out)
        self.assertIn("公开市场业务交易公告[2026]第243号</a>", out)
        self.assertIn("var(--up-bar)", out)
        self.assertIn("var(--svg-grid)", out)
        self.assertNotIn('height="auto"', out)
        self.assertIn('data-tab-target="tab-ind"', out)
        self.assertIn('data-tab-target="tab-con"', out)
        self.assertIn('data-tab-target="tab-watch"', out)
        self.assertIn('data-event-filter="buyback_order"', out)
        self.assertIn('data-event-filter="risk_clarify"', out)
        self.assertIn('data-event-filter="industry_dividend"', out)
        self.assertIn("table class=\"data-table sticky-first", out)
        self.assertIn('class="r sensitive"', out)
        self.assertIn("<details class=\"drawer\">", out)
        self.assertIn("已过 EGM 盲审（拔刺 2 条）", out)

    def test_markdown_fallback_preserves_all_sections_drawers_and_badges(self) -> None:
        out = render_from_markdown(SYNTHETIC_FALLBACK_MD)
        issues = audit_rendered_html(out)
        self.assertEqual(issues, [], f"Audit issues: {issues}")

        for sec_id in ("sec-1", "sec-2", "sec-3", "sec-4", "sec-5", "sec-6", "sec-7", "sec-audit"):
            self.assertIn(f'id="{sec_id}"', out)
        self.assertIn("公开市场业务交易公告[2026]第243号</a>", out)
        self.assertIn('class="judgment-box"', out)
        self.assertIn("b-verified", out)
        self.assertIn("b-unverified", out)
        self.assertIn("sticky-first", out)
        self.assertIn("sensitive", out)
        self.assertEqual(out.count('<details class="drawer">'), 2)
        self.assertIn("已过 EGM 盲审（拔刺 3 条）", out)

    def test_missing_fields_and_non_trading_day_degrade_safely(self) -> None:
        holiday_json = {
            "meta": {
                "trade_date": "2026-06-19",
                "is_trading_day": False,
                "chatgpt_consistency": {"status": "unavailable", "summary": "休市日未生成。"},
            },
            "executive_summary": {
                "judgment": "端午休市，关注节后开盘宽度。",
                "facts": [],
            },
            "portfolio": {
                "snapshot_date": "2026-06-18",
                "holdings": [
                    {
                        "code": "688729",
                        "name": "屹唐股份",
                        "price": 28.71,
                        "day_pct": 0.91,
                        "evidence": "股东会决议已核原文",
                        "watch": "看板块共振",
                    }
                ],
            },
        }
        ok, errs = validate_pre_market_data(holiday_json)
        self.assertTrue(ok, f"Unexpected validation errors: {errs}")
        out = render_from_json(holiday_json)
        self.assertEqual(audit_rendered_html(out), [])
        self.assertIn("2026-06-19 休市日", out)
        self.assertIn("empty-state", out)
        # Privacy-first 4-column holdings table when qty/mv absent
        self.assertIn("今日观察（研判）", out)
        self.assertNotIn("成本(元)", out)

    def test_invalid_json_auto_falls_back_to_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            md_path = tdir / "pre_market.md"
            json_path = tdir / "pre_market_data.json"
            md_path.write_text(SYNTHETIC_FALLBACK_MD, encoding="utf-8")
            json_path.write_text(json.dumps({"bad": "schema"}), encoding="utf-8")

            html_out, track, warnings = render_pre_market(md_path=md_path, mode="auto")
            self.assertEqual(track, "markdown-fallback")
            self.assertTrue(warnings)
            self.assertEqual(audit_rendered_html(html_out), [])

            with self.assertRaises(ValueError):
                render_pre_market(md_path=md_path, data_path=json_path, mode="json")

    def test_cli_validate_and_self_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            md_path = tdir / "pre_market.md"
            json_path = tdir / "pre_market_data.json"
            out_path = tdir / "pre_market.html"
            md_path.write_text(SYNTHETIC_FALLBACK_MD, encoding="utf-8")
            json_path.write_text(json.dumps(SYNTHETIC_FULL_JSON, ensure_ascii=False), encoding="utf-8")

            script = SCRIPTS_DIR / "pre_market_renderer.py"
            val_res = subprocess.run(
                [sys.executable, str(script), "--data", str(json_path), "--validate-only"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(val_res.returncode, 0, val_res.stdout + val_res.stderr)
            self.assertTrue(json.loads(val_res.stdout)["ok"])

            run_res = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--md",
                    str(md_path),
                    "--data",
                    str(json_path),
                    "--out",
                    str(out_path),
                    "--self-check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(run_res.returncode, 0, run_res.stdout + run_res.stderr)
            self.assertTrue(out_path.exists())
            self.assertIn('content="sidecar-json"', out_path.read_text(encoding="utf-8"))

    def test_wcag_aa_contrast_light_and_dark_themes(self) -> None:
        # Verify core text & A-share semantic colors meet >= 4.5:1 against surface & canvas
        pairs = [
            # Light theme
            ("#171B21", "#FFFFFF", "light text-primary on surface"),
            ("#465161", "#FFFFFF", "light text-secondary on surface"),
            ("#5C6778", "#FFFFFF", "light text-muted on surface"),
            ("#1A5692", "#FFFFFF", "light link on surface"),
            ("#C5282F", "#FFFFFF", "light A-share up on surface"),
            ("#147A46", "#FFFFFF", "light A-share down on surface"),
            ("#19293D", "#EEF3F9", "light judge-text on brand-ink-soft"),
            # Dark theme
            ("#ECEFF4", "#171C24", "dark text-primary on surface"),
            ("#B4BECE", "#171C24", "dark text-secondary on surface"),
            ("#8E9CB0", "#171C24", "dark text-muted on surface"),
            ("#7DB3F0", "#171C24", "dark link on surface"),
            ("#F26B70", "#171C24", "dark A-share up on surface"),
            ("#3EC780", "#171C24", "dark A-share down on surface"),
            ("#DDE7F5", "#182334", "dark judge-text on brand-ink-soft"),
        ]
        for fg, bg, label in pairs:
            self.assertIn(fg, BASE_CSS, f"Token {fg} missing from BASE_CSS ({label})")
            self.assertIn(bg, BASE_CSS, f"Token {bg} missing from BASE_CSS ({label})")
            ratio = _contrast_ratio(fg, bg)
            self.assertGreaterEqual(
                ratio, 4.5, f"WCAG AA contrast failed for {label}: {fg} on {bg} = {ratio:.2f}:1"
            )

    def test_public_safe_sidecar_json_physically_strips_portfolio_and_passes_gate(self) -> None:
        enriched = json.loads(json.dumps(SYNTHETIC_FULL_JSON, ensure_ascii=False))
        enriched["holdings"] = [{"code": "309999", "name": "顶层残留持仓"}]
        enriched["executive_summary"]["facts"].append(
            {
                "source_tier": "ledger",
                "title": "私密持仓摘要",
                "text": "portfolio-sync run 102 持仓明细",
            }
        )
        enriched["audit_gaps"].append("缺口 3：portfolio-sync 同步延迟。")

        out = render_from_json(enriched, public_safe=True)
        self.assertEqual(audit_rendered_html(out, public_safe=True), [])

        for forbidden in (
            "#sec-6",
            'id="sec-6"',
            "privacyBtn",
            "data-privacy",
            "b-ledger",
            "portfolio-sync",
            'class="sensitive"',
            'class="r sensitive"',
            "样本持仓A",
            "样本持仓B",
            "样本清仓C",
            "顶层残留持仓",
            "168,791.30",
            "58,320.00",
        ):
            self.assertNotIn(forbidden, out, f"Forbidden token leaked in public-safe JSON HTML: {forbidden}")

        self.assertEqual(out.count('<div class="kpi">'), 4)
        self.assertIn('class="kpi-strip kpi-strip-4 chart-only"', out)
        for kept_sec in ("sec-1", "sec-2", "sec-3", "sec-4", "sec-5", "sec-7", "sec-audit"):
            self.assertIn(f'id="{kept_sec}"', out)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            json_path = tdir / "pre_market_data.json"
            out_path = tdir / "public.html"
            json_path.write_text(json.dumps(enriched, ensure_ascii=False), encoding="utf-8")

            render_res = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "pre_market_renderer.py"),
                    "--data",
                    str(json_path),
                    "--mode",
                    "json",
                    "--out",
                    str(out_path),
                    "--public-safe",
                    "--self-check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(render_res.returncode, 0, render_res.stdout + render_res.stderr)

            gate_res = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "public_privacy_gate.py"),
                    str(out_path),
                    "--no-dynamic",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(gate_res.returncode, 0, gate_res.stdout + gate_res.stderr)
            self.assertTrue(json.loads(gate_res.stdout)["ok"])

    def test_public_safe_markdown_fallback_skips_sec6_and_sensitive_blocks(self) -> None:
        md_with_extra_private = (
            SYNTHETIC_FALLBACK_MD
            + """
## 六、个人账户与持仓备忘

- 不应出现在公网输出中的账户备注。

## sec-6 补充持仓

- 不应出现在公网输出中的 sec-6 补充。
"""
        ).replace(
            "- 涨停41、跌停42、炸板28。",
            '- 涨停41、跌停42、炸板28。\n<div class="sensitive">\n私密敏感区块内容 999888\n</div>',
        )

        out = render_from_markdown(md_with_extra_private, public_safe=True)
        self.assertEqual(audit_rendered_html(out, public_safe=True), [])

        for forbidden in (
            "#sec-6",
            'id="sec-6"',
            "privacyBtn",
            "data-privacy",
            "b-ledger",
            "portfolio-sync",
            "样本A",
            "58,320.00",
            "不应出现在公网输出中的账户备注",
            "不应出现在公网输出中的 sec-6 补充",
            "私密敏感区块内容 999888",
        ):
            self.assertNotIn(forbidden, out, f"Forbidden token leaked in public-safe MD HTML: {forbidden}")

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            md_path = tdir / "pre_market.md"
            out_path = tdir / "public_md.html"
            md_path.write_text(md_with_extra_private, encoding="utf-8")

            render_res = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "pre_market_renderer.py"),
                    "--md",
                    str(md_path),
                    "--mode",
                    "markdown",
                    "--out",
                    str(out_path),
                    "--public-safe",
                    "--self-check",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(render_res.returncode, 0, render_res.stdout + render_res.stderr)

            gate_res = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "public_privacy_gate.py"),
                    str(out_path),
                    "--no-dynamic",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(gate_res.returncode, 0, gate_res.stdout + gate_res.stderr)

    def test_public_safe_audit_redline_rejects_private_html(self) -> None:
        private_html = render_from_json(SYNTHETIC_FULL_JSON, public_safe=False)
        issues = audit_rendered_html(private_html, public_safe=True)
        self.assertTrue(issues, "Private HTML must fail public_safe audit")
        self.assertTrue(any("公网隐私闸门命中" in msg for msg in issues))

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "private.html"
            p.write_text(private_html, encoding="utf-8")
            gate_res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "public_privacy_gate.py"), str(p), "--no-dynamic"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(gate_res.returncode, 0)

    def test_strict_schema_rejects_drifted_keys_and_accepts_valid_variants(self) -> None:
        # Valid: omitted kpis/verdict_tags/chatgpt_consistency, string ladder tier, change_text asset
        valid_variant = {
            "meta": {"trade_date": "2026-12-22", "is_trading_day": True},
            "executive_summary": {"judgment": "观察为主", "facts": []},
            "ashare_structure": {
                "indices": [{"name": "上证指数", "close": 3624.26, "pct": 0.12}],
                "breadth": {
                    "total": 5587,
                    "up": 4714,
                    "down": 777,
                    "flat": 96,
                    "amount_yi": 13684.63,
                    "median_pct": 1.25,
                    "amount_caveat": "同花顺样本口径",
                },
                "industries_top_up": [],
                "watched_sectors": [{"name": "软件", "pct": 6.56, "note": "扩散"}],
                "media_reviews": [{"source": "同花顺", "text": "早报摘要"}],
            },
            "overseas": {
                "commodities_fx": [{"name": "美债10Y", "value": "5.01%", "change_text": "+3.8bp"}],
                "macro_events": [{"title": "日央行", "text": "维持观察"}],
                "verified_items": [{"title": "原文", "text": "已核公告"}],
            },
            "domestic_policy": {
                "nbs_metrics": [{"name": "规上工业", "value": "+4.6%"}],
                "pboc_ops": [{"tool": "7天逆回购", "amount": "1,000亿"}],
                "policy_items": [{"title": "通知", "summary": "政策要点"}],
                "kb_check": {"summary": "近7日无新增信号"},
            },
            "hotspots": {
                "ladder": {"2": "共 8 只"},
                "reason_tags": [{"tag": "机器人", "count": 5}],
                "anomalies": [{"stock": "样本X", "note": "口径说明"}],
                "sector_directions": [{"direction": "机器人", "fact": "分歧", "judgment": "观察"}],
                "company_events": [{"company": "样本A", "summary": "回购"}],
            },
            "portfolio": {"holdings": []},
            "watchlist_calendar": {
                "conditions": [{"title": "宽度", "trigger": "上涨>50%", "boundary": "不预判"}]
            },
        }
        ok, errs = validate_pre_market_data(valid_variant)
        self.assertTrue(ok, f"Valid variant rejected: {errs}")

        # Drifted JSON resembling 2026-12-24 schema drift
        drifted = {
            "meta": {
                "trade_date": "2026-12-24",
                "chatgpt_consistency": {"status": "旧稿日期不同"},
            },
            "executive_summary": {
                "kpis": [{"label": "全A下跌", "value": "86.2%"}],
            },
            "ashare_structure": {
                "turnover_yuan": 1319017926271.3,
                "turnover_note": "样本口径",
                "breadth": {"total": 5589, "up": 717, "down": 4815, "flat": 57, "note": "旧note"},
                "indices": [{"name": "上证指数", "last": 3578.63, "change_pct": -0.68}],
                "industries_top_up": [{"sector": "银行", "change_pct": 1.2}],
                "watched_sectors": [{"sector": "机器人", "trend": "分歧"}],
                "media_reviews": [{"title": "仅标题", "verified": "媒体转述"}],
            },
            "overseas": {
                "us_indices": [{"name": "纳指", "last": 25028.96, "change_pct": 1.14}],
                "commodities_fx": [{"item": "黄金 3642"}],
                "macro_events": [{"time": "2026-12-24", "item": "休市"}],
                "verified_items": [{"item": "原文"}],
                "unverified_items": [{"item": "线索"}],
            },
            "domestic_policy": {
                "policy_items": [{"title": "通知", "key_points": ["要点1"]}],
                "kb_check": {"note": "旧note"},
            },
            "hotspots": {
                "reason_tags": [{"tag": "机器人", "tier": "标签"}],
                "anomalies": [{"sector": "机器人", "fact": "5板", "judgement": "分歧"}],
                "sector_directions": [{"direction": "机器人", "condition": "观察"}],
                "company_events": [{"name": "样本A", "event": "转让股权"}],
            },
            "watchlist_calendar": {
                "conditions": [{"name": "宽度", "trigger": "上涨>50%", "failure": "继续跌"}]
            },
        }
        ok2, errs2 = validate_pre_market_data(drifted)
        self.assertFalse(ok2)
        joined = "\n".join(errs2)
        for marker in (
            "chatgpt_consistency",
            "kpis[0]",
            "turnover_yuan",
            "breadth.note",
            "indices[0]",
            "industries_top_up[0]",
            "watched_sectors[0]",
            "media_reviews[0]",
            "us_indices[0]",
            "commodities_fx[0]",
            "macro_events[0]",
            "verified_items[0]",
            "unverified_items[0]",
            "policy_items[0]",
            "kb_check",
            "reason_tags[0]",
            "anomalies[0]",
            "sector_directions[0]",
            "company_events[0]",
            "conditions[0]",
        ):
            self.assertIn(marker, joined, f"Missing drift error for {marker}: {errs2}")

    def test_renderer_median_pct_tier_defaults_audit_drawer_and_css_cleanup(self) -> None:
        sample = json.loads(json.dumps(SYNTHETIC_FULL_JSON, ensure_ascii=False))
        sample["meta"].pop("chatgpt_consistency", None)
        sample["ashare_structure"]["breadth"]["median_pct"] = -1.35
        sample["overseas"]["macro_events"] = [{"title": "海外线索", "text": "默认媒体转述"}]
        sample["domestic_policy"]["nbs_tier"] = "media"
        sample["domestic_policy"]["pboc_tier"] = "media"

        out = render_from_json(sample, public_safe=True)
        self.assertEqual(audit_rendered_html(out, public_safe=True), [])
        # median_pct rendered in both KPI sub and Section 2 breadth panel with green down styling
        self.assertIn("中位数 <span class=\"down\">-1.35%</span>", out)
        self.assertIn("中位数 -1.35%", out)
        # macro_events list defaults to media badge (not verified)
        self.assertIn('<span class="badge b-media">媒体转述(未核)</span><span class="fact-title">海外线索</span>', out)
        # nbs/pboc respect nbs_tier/pboc_tier override
        self.assertIn('央行公开市场操作</span><span class="badge b-media">媒体转述(未核)</span>', out)
        # omitted chatgpt_consistency renders NO empty ChatGPT drawer
        self.assertNotIn("ChatGPT 简报与本地底稿一致性检查", out)
        # public_safe CSS strips --ledger variables
        self.assertNotIn("--ledger", out)

    def test_self_check_structural_redlines_block_empty_shells(self) -> None:
        base = render_from_json(SYNTHETIC_FULL_JSON, public_safe=True)
        self.assertEqual(audit_rendered_html(base, public_safe=True), [])

        bad_fact = base.replace("</ul>", '<li class="fact-item"><div class="fact-text num">  </div></li></ul>', 1)
        self.assertTrue(any(".fact-text" in x for x in audit_rendered_html(bad_fact, public_safe=True)))

        bad_kpi = base.replace('<span class="kpi-name">上证指数</span>', '<span class="kpi-name"></span>', 1)
        self.assertTrue(any(".kpi-name" in x for x in audit_rendered_html(bad_kpi, public_safe=True)))

        bad_caveat = base.replace("</main>", '<div class="alert-box"><strong>口径警示：</strong></div></main>', 1)
        self.assertTrue(any("口径警示" in x for x in audit_rendered_html(bad_caveat, public_safe=True)))

        # Simulate all-dash index rows on non-holiday sidecar-json HTML
        bad_idx = re.sub(
            r"(主要指数收盘表现.*?<tbody>).*?(</tbody>)",
            r'\1<tr><td>上证指数</td><td class="r">—</td><td class="r"><span class="badge b-flat num">—</span></td></tr>\2',
            base,
            count=1,
            flags=re.S,
        )
        self.assertTrue(any("主要指数表" in x for x in audit_rendered_html(bad_idx, public_safe=True)))


if __name__ == "__main__":
    unittest.main()
