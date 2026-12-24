#!/usr/bin/env python3
"""Dual-track self-contained HTML renderer for daily A-share pre-market briefings.

Tracks:
  1. Sidecar JSON (`pre_market_data.json`) + optional `pre_market.md` (preferred):
     Validates schema and renders full visual Editorial Financial Terminal layout
     with KPI strip, breadth stacked bar, sector/concept tabs, inline SVG
     sentiment chart, ladder, filterable company events, portfolio weights,
     observation watch cards, timeline, and native <details> audit drawers.
  2. Pure Markdown fallback (`pre_market.md` only):
     Applies the exact same warm-paper light + dark-mode design system, 3-state
     reading view switcher, privacy toggle, Fact vs Judgment visual separation,
     nested-bracket Markdown link fix, Section 7 watch-card rendering, and
     collapsible audit drawers.

Zero external dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from md_parser import (  # noqa: E402
    ParsedDocument,
    ParsedSection,
    detect_source_badges,
    is_safe_url,
    parse_document,
    render_inline,
    render_section_markdown_blocks,
)
from public_privacy_gate import scan_text_static  # noqa: E402
from schema import normalize_category, validate_pre_market_data  # noqa: E402


TIER_BADGE_MAP: dict[str, tuple[str, str]] = {
    "verified": ("b-verified", "已核原文"),
    "hithink": ("b-hithink", "同花顺快照"),
    "ledger": ("b-ledger", "账本快照"),
    "media": ("b-media", "媒体转述(未核)"),
    "unverified": ("b-unverified", "待证线索"),
}

CATEGORY_META: list[tuple[str, str]] = [
    ("buyback_order", "回购·订单·扩产"),
    ("risk_clarify", "立案·风险·澄清"),
    ("industry_dividend", "产业·分红"),
]


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val))


def _tier_badge(
    tier: str | None,
    custom_label: str | None = None,
    *,
    public_safe: bool = False,
) -> str:
    if not tier:
        return ""
    if public_safe and tier == "ledger":
        return ""
    css, default_lbl = TIER_BADGE_MAP.get(tier, ("b-flat", tier))
    return f'<span class="badge {css}">{_esc(custom_label or default_lbl)}</span>'


def _fmt_num(val: Any, decimals: int = 2, comma: bool = True) -> str:
    if val is None or val == "":
        return "—"
    if isinstance(val, str):
        return _esc(val)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fmt = f"{{:,.{decimals}f}}" if comma else f"{{:.{decimals}f}}"
        return fmt.format(val)
    return _esc(val)


def _fmt_int(val: Any) -> str:
    if val is None or val == "":
        return "—"
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return f"{int(round(val)):,}"
    return _esc(val)


def _fmt_pct(val: Any, decimals: int = 2, signed: bool = True) -> str:
    if val is None or val == "":
        return "—"
    if isinstance(val, str):
        return _esc(val)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        sign = "+" if (signed and val > 0) else ""
        return f"{sign}{val:.{decimals}f}%"
    return _esc(val)


def _move_cls(val: Any) -> str:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if val > 0:
            return "up"
        if val < 0:
            return "down"
        return "flat"
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("+") or s.startswith("涨"):
            return "up"
        if s.startswith("-") or s.startswith("跌"):
            return "down"
    return "flat"


def _pct_badge(val: Any, text: str | None = None) -> str:
    cls = _move_cls(val)
    b_cls = {"up": "b-up", "down": "b-down", "flat": "b-flat"}[cls]
    disp = text if text is not None else _fmt_pct(val)
    return f'<span class="badge {b_cls} num">{_esc(disp)}</span>'


def _safe_link(label: str, url: str | None) -> str:
    if url and is_safe_url(url):
        return (
            f'<a href="{html.escape(url.strip(), quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">{_esc(label)}</a>'
        )
    return _esc(label)


def _render_links_list(links: list[dict[str, Any]] | None) -> str:
    if not links:
        return ""
    out = []
    for lk in links:
        if isinstance(lk, dict) and lk.get("label"):
            out.append(_safe_link(str(lk["label"]), lk.get("url")))
    return " · ".join(out)


def _extract_as_of_short(as_of: str | None) -> str:
    if not as_of:
        return ""
    m = re.search(r"(\d{2}:\d{2})(?::\d{2})?", str(as_of))
    return f"{m.group(1)} CST" if m else str(as_of)


# ==============================================================================
# Shared CSS & Interactive JS (Warm Paper Light + Slate Charcoal Dark)
# ==============================================================================

BASE_CSS = r"""
:root {
  --bg-canvas: #F5F4EF;
  --bg-surface: #FFFFFF;
  --bg-subtle: #FAF9F6;
  --bg-muted: #EFECE3;
  --bg-topbar: rgba(245, 244, 239, 0.95);
  --bg-row-hover: #FAF9F4;
  --selection-bg: #D7E5F6;
  --text-primary: #171B21;
  --text-secondary: #465161;
  --text-muted: #5C6778;
  --link-color: #1A5692;
  --link-hover: #0F3A66;
  --code-color: #2B3645;
  --border-default: #E3E0D7;
  --border-strong: #CCC8BC;
  --brand-ink: #1B365D;
  --brand-ink-fg: #FFFFFF;
  --brand-ink-soft: #EEF3F9;
  --brand-ink-border: #C7D6EA;
  --judge-text: #19293D;

  /* A股语义色：严守红涨绿跌 */
  --up: #C5282F;
  --up-bg: #FDF1F1;
  --up-border: #F4C7C9;
  --up-bar: #D63E45;

  --down: #147A46;
  --down-bg: #EEF8F2;
  --down-border: #BCE3CD;
  --down-bar: #1F9357;

  --flat: #5D697A;
  --flat-bg: #F1F3F6;
  --flat-border: #D5DCE4;

  /* 来源可信度与警示色 */
  --verified: #0D6B5E;
  --verified-bg: #EAF6F4;
  --verified-border: #B9E1DB;

  --warn: #9E5608;
  --warn-bg: #FEF6EA;
  --warn-border: #F2D3A2;
  --warn-text: #6B3A05;
  --warn-strong: #562E03;

  --unverified: #5A468C;
  --unverified-bg: #F4F1FA;
  --unverified-border: #D6CBEB;

  --ledger: #1E4E7E;
  --ledger-bg: #EDF4FB;
  --ledger-border: #C3D9F0;

  /* SVG 图表语义色 */
  --svg-grid: #E9E6DD;
  --svg-prev-bar: #D5D2C7;
  --svg-broken-bar: #D98A2B;
  --svg-flat-seg: #A9B3C1;
  --svg-missing-seg: #D9A043;

  --radius-sm: 4px;
  --radius-md: 8px;
  --radius-lg: 10px;
  --shadow-sm: 0 1px 2px rgba(23, 27, 33, 0.04);
  --font-sans: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
}

:root[data-theme="dark"] {
  --bg-canvas: #10141A;
  --bg-surface: #171C24;
  --bg-subtle: #1D232D;
  --bg-muted: #252C38;
  --bg-topbar: rgba(16, 20, 26, 0.94);
  --bg-row-hover: #1E2530;
  --selection-bg: #264166;
  --text-primary: #ECEFF4;
  --text-secondary: #B4BECE;
  --text-muted: #8E9CB0;
  --link-color: #7DB3F0;
  --link-hover: #A4CCFA;
  --code-color: #D2DCEB;
  --border-default: #2B3340;
  --border-strong: #3E4859;
  --brand-ink: #7CA7E0;
  --brand-ink-fg: #0E1520;
  --brand-ink-soft: #182334;
  --brand-ink-border: #2C4160;
  --judge-text: #DDE7F5;

  --up: #F26B70;
  --up-bg: rgba(242, 107, 112, 0.14);
  --up-border: rgba(242, 107, 112, 0.34);
  --up-bar: #E5535A;

  --down: #3EC780;
  --down-bg: rgba(62, 199, 128, 0.14);
  --down-border: rgba(62, 199, 128, 0.34);
  --down-bar: #2DAE6B;

  --flat: #9BA7B8;
  --flat-bg: rgba(155, 167, 184, 0.12);
  --flat-border: rgba(155, 167, 184, 0.28);

  --verified: #45C6B4;
  --verified-bg: rgba(69, 198, 180, 0.14);
  --verified-border: rgba(69, 198, 180, 0.32);

  --warn: #F0B152;
  --warn-bg: rgba(240, 177, 82, 0.12);
  --warn-border: rgba(240, 177, 82, 0.32);
  --warn-text: #F2CFA0;
  --warn-strong: #F7DFAF;

  --unverified: #B9A3EE;
  --unverified-bg: rgba(185, 163, 238, 0.14);
  --unverified-border: rgba(185, 163, 238, 0.32);

  --ledger: #7CB4EE;
  --ledger-bg: rgba(124, 180, 238, 0.14);
  --ledger-border: rgba(124, 180, 238, 0.32);

  --svg-grid: #27303D;
  --svg-prev-bar: #495567;
  --svg-broken-bar: #E29B3C;
  --svg-flat-seg: #627084;
  --svg-missing-seg: #D99B38;
  --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.28);
}

*, *::before, *::after { box-sizing: border-box; }

html { scroll-behavior: smooth; scroll-padding-top: 112px; color-scheme: light; }
html[data-theme="dark"] { color-scheme: dark; }

::selection { background: var(--selection-bg); color: var(--text-primary); }

body {
  margin: 0;
  background: var(--bg-canvas);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 14px;
  line-height: 1.65;
  -webkit-font-smoothing: antialiased;
  overflow-x: clip;
}

a {
  color: var(--link-color);
  text-decoration: underline;
  text-decoration-color: color-mix(in srgb, var(--link-color) 40%, transparent);
  text-underline-offset: 3px;
  overflow-wrap: anywhere;
}
a:hover { color: var(--link-hover); text-decoration-color: currentColor; }

code {
  font-family: var(--font-mono);
  font-size: 12px;
  background: var(--bg-muted);
  padding: 1px 5px;
  border-radius: var(--radius-sm);
  color: var(--code-color);
  overflow-wrap: anywhere;
}

.num { font-variant-numeric: tabular-nums; }
.up { color: var(--up); font-weight: 600; }
.down { color: var(--down); font-weight: 600; }
.flat { color: var(--flat); font-weight: 500; }

/* 粘性顶栏 */
.topbar {
  position: sticky;
  top: 0;
  z-index: 50;
  background: var(--bg-topbar);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--border-default);
}
.topbar-inner {
  max-width: 1200px;
  margin: 0 auto;
  padding: 12px 20px 0;
}
.masthead {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding-bottom: 10px;
}
.brand-block { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 12px; min-width: 0; }
.brand-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: var(--text-primary);
}
.meta-pills { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  font-size: 11.5px;
  font-weight: 500;
  border-radius: 999px;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-secondary);
  white-space: nowrap;
}
.pill-live { background: var(--verified-bg); border-color: var(--verified-border); color: var(--verified); }
.pill-live::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--verified);
}
.pill-closed { background: var(--warn-bg); border-color: var(--warn-border); color: var(--warn); }

.controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.seg {
  display: inline-flex;
  background: var(--bg-muted);
  border: 1px solid var(--border-default);
  border-radius: 6px;
  padding: 2px;
  max-width: 100%;
}
.seg button {
  appearance: none;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 4px;
  cursor: pointer;
  white-space: nowrap;
  transition: background 140ms ease, color 140ms ease;
}
.seg button:hover { color: var(--text-primary); }
.seg button.active {
  background: var(--bg-surface);
  color: var(--brand-ink);
  font-weight: 600;
  box-shadow: var(--shadow-sm);
}
.seg button:focus-visible, .btn-ghost:focus-visible, .tab-btn:focus-visible, .filter-btn:focus-visible {
  outline: 2px solid var(--brand-ink);
  outline-offset: 1px;
}
.btn-ghost {
  appearance: none;
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 6px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.btn-ghost:hover { border-color: var(--border-strong); color: var(--text-primary); }
.btn-ghost.active {
  background: var(--brand-ink);
  border-color: var(--brand-ink);
  color: var(--brand-ink-fg);
}

/* 锚点导航栏 */
.nav-strip {
  display: flex;
  gap: 4px;
  overflow-x: auto;
  scrollbar-width: none;
  padding-bottom: 1px;
}
.nav-strip::-webkit-scrollbar { display: none; }
.nav-link {
  text-decoration: none;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
  padding: 7px 10px 8px;
  border-bottom: 2px solid transparent;
  white-space: nowrap;
  transition: color 140ms ease, border-color 140ms ease;
}
.nav-link:hover { color: var(--text-primary); }
.nav-link.active { color: var(--brand-ink); border-bottom-color: var(--brand-ink); font-weight: 600; }

/* 主容器 */
.container {
  max-width: 1200px;
  margin: 0 auto;
  padding: 18px 20px 64px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

/* 截点声明条 */
.notice-bar {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  padding: 10px 14px;
  font-size: 12.5px;
  color: var(--text-secondary);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.legend-row { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }

/* 徽章体系 */
.badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.01em;
  border: 1px solid transparent;
  white-space: nowrap;
  line-height: 1.5;
}
.b-verified { background: var(--verified-bg); color: var(--verified); border-color: var(--verified-border); }
.b-hithink { background: var(--brand-ink-soft); color: var(--brand-ink); border-color: var(--brand-ink-border); }
.b-media { background: var(--warn-bg); color: var(--warn); border-color: var(--warn-border); }
.b-unverified { background: var(--unverified-bg); color: var(--unverified); border-color: var(--unverified-border); }
.b-ledger { background: var(--ledger-bg); color: var(--ledger); border-color: var(--ledger-border); }
.b-up { background: var(--up-bg); color: var(--up); border-color: var(--up-border); }
.b-down { background: var(--down-bg); color: var(--down); border-color: var(--down-border); }
.b-flat { background: var(--flat-bg); color: var(--flat); border-color: var(--flat-border); }

/* 章节卡片 */
section.panel {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  overflow: hidden;
}
.panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  padding: 14px 20px;
  border-bottom: 1px solid var(--border-default);
  background: var(--bg-subtle);
}
.panel-title-wrap { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.panel-title {
  margin: 0;
  font-size: 16.5px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}
.panel-meta { font-size: 12px; color: var(--text-muted); }
.panel-body { padding: 18px 20px; display: flex; flex-direction: column; gap: 16px; }

/* 事实 vs 研判 视觉区隔 */
.block-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}
.block-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 4px;
  letter-spacing: 0.03em;
}
.tag-fact { background: var(--bg-muted); color: var(--text-primary); }
.tag-judge { background: var(--brand-ink); color: var(--brand-ink-fg); }

.judgment-box {
  background: var(--brand-ink-soft);
  border: 1px solid var(--brand-ink-border);
  border-top: 2px solid var(--brand-ink);
  border-radius: var(--radius-md);
  padding: 14px 16px;
}
.judgment-box p { margin: 0; font-size: 14px; color: var(--judge-text); line-height: 1.72; }

.fact-block {
  background: var(--bg-subtle);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.body-para { margin: 0; font-size: 13.5px; color: var(--text-secondary); line-height: 1.7; }
.sub-heading { margin: 4px 0 0; font-size: 14.5px; font-weight: 700; color: var(--text-primary); }

/* 首屏定调条 */
.verdict-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.verdict-item {
  background: var(--bg-surface);
  border: 1px solid var(--brand-ink-border);
  border-radius: 6px;
  padding: 9px 12px;
}
.verdict-k { font-size: 11px; color: var(--text-muted); font-weight: 600; margin-bottom: 2px; }
.verdict-v { font-size: 13.5px; font-weight: 700; color: var(--text-primary); }
.verdict-v.tone-up { color: var(--up); }
.verdict-v.tone-down { color: var(--down); }
.verdict-v.tone-warn { color: var(--warn); }

/* Executive Strip 5 KPI */
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
}
.kpi {
  background: var(--bg-subtle);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 6px;
  min-width: 0;
}
.kpi-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.kpi-name { font-size: 12px; font-weight: 600; color: var(--text-secondary); }
.kpi-main { font-size: 19px; font-weight: 700; line-height: 1.25; color: var(--text-primary); }
.kpi-sub { font-size: 12px; color: var(--text-muted); line-height: 1.45; }

/* 事实条目列表 */
.fact-list, .watch-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.fact-item {
  padding: 10px 12px;
  border: 1px solid var(--border-default);
  border-radius: 6px;
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.fact-head { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.fact-title { font-weight: 600; color: var(--text-primary); font-size: 13.5px; }
.fact-text { font-size: 13.5px; color: var(--text-secondary); }
.fact-caveat { font-size: 12px; color: var(--text-muted); }
.sub-fact-list {
  margin: 6px 0 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.sub-fact-item { font-size: 13px; color: var(--text-secondary); }

/* 网格与表格 */
.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
.grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }

.sub-panel {
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  background: var(--bg-subtle);
  min-width: 0;
}
.sub-title {
  margin: 0 0 10px;
  font-size: 13.5px;
  font-weight: 700;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.table-wrap { width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }
table.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
table.data-table th, table.data-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--border-default);
  text-align: left;
  vertical-align: top;
}
table.data-table.nowrap-cells th,
table.data-table.nowrap-cells td {
  white-space: nowrap;
}
table.data-table th {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-muted);
  background: var(--bg-subtle);
  white-space: nowrap;
}
table.data-table th.r, table.data-table td.r { text-align: right; white-space: nowrap; }
table.data-table tbody tr:hover { background: var(--bg-row-hover); }
table.data-table tfoot td {
  font-weight: 700;
  background: var(--bg-subtle);
  border-top: 1px solid var(--border-strong);
  border-bottom: none;
}

/* 市场宽度堆叠条 */
.stack-bar {
  display: flex;
  height: 14px;
  border-radius: 4px;
  overflow: hidden;
  background: var(--bg-muted);
  gap: 1px;
}
.stack-bar.sm { height: 7px; border-radius: 3px; }
.stack-seg { height: 100%; }
.breadth-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-top: 10px;
}
.bstat {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 6px;
  padding: 8px 10px;
}
.bstat-k { font-size: 11.5px; color: var(--text-muted); }
.bstat-v { font-size: 16px; font-weight: 700; margin-top: 2px; }
.bstat-p { font-size: 11.5px; color: var(--text-muted); }

/* 行业/概念 双向横向柱图 */
.tabs { display: flex; flex-wrap: wrap; gap: 6px; }
.tab-btn, .filter-btn {
  appearance: none;
  border: 1px solid var(--border-default);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  padding: 5px 11px;
  border-radius: 6px;
  cursor: pointer;
}
.tab-btn.active, .filter-btn.active {
  background: var(--brand-ink);
  border-color: var(--brand-ink);
  color: var(--brand-ink-fg);
}
.bar-list { display: flex; flex-direction: column; gap: 6px; }
.bar-row {
  display: grid;
  grid-template-columns: 112px 1fr 56px;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
}
.bar-label {
  color: var(--text-primary);
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.bar-track {
  height: 10px;
  background: var(--bg-muted);
  border-radius: 3px;
  overflow: hidden;
}
.bar-fill { height: 100%; border-radius: 3px; }
.bar-fill.up { background: var(--up-bar); }
.bar-fill.down { background: var(--down-bar); }
.bar-val { text-align: right; font-variant-numeric: tabular-nums; font-weight: 600; }

/* 外围芯片墙 */
.chip-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(126px, 1fr));
  gap: 8px;
}
.asset-chip {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 6px;
  padding: 8px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}
.asset-chip.c-up { background: var(--up-bg); border-color: var(--up-border); }
.asset-chip.c-down { background: var(--down-bg); border-color: var(--down-border); }
.asset-name { font-size: 12px; font-weight: 600; color: var(--text-primary); }
.asset-pct { font-size: 14px; font-weight: 700; font-variant-numeric: tabular-nums; }
.asset-note { font-size: 11px; color: var(--text-muted); }

/* 连板天梯 */
.ladder { display: flex; flex-direction: column; gap: 8px; }
.ladder-row {
  display: grid;
  grid-template-columns: 74px 1fr;
  gap: 10px;
  align-items: start;
  padding: 8px 10px;
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 6px;
}
.ladder-tier {
  font-size: 12px;
  font-weight: 700;
  color: var(--up);
  background: var(--up-bg);
  border: 1px solid var(--up-border);
  border-radius: 4px;
  padding: 2px 6px;
  text-align: center;
}
.ladder-tier.t1 { color: var(--text-secondary); background: var(--bg-muted); border-color: var(--border-default); }
.stock-pills { display: flex; flex-wrap: wrap; gap: 6px; }
.stock-pill {
  font-size: 12px;
  background: var(--bg-subtle);
  border: 1px solid var(--border-default);
  border-radius: 4px;
  padding: 2px 7px;
  color: var(--text-primary);
}
.stock-pill small { color: var(--text-muted); font-size: 11px; margin-left: 3px; }

/* 警示卡与空态 */
.alert-box {
  background: var(--warn-bg);
  border: 1px solid var(--warn-border);
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 12.5px;
  color: var(--warn-text);
}
.alert-box strong { color: var(--warn-strong); }

.empty-state {
  background: var(--bg-subtle);
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  font-size: 13px;
  color: var(--text-muted);
  text-align: center;
}

/* 观察条件卡片 */
.watch-card {
  background: var(--bg-subtle);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  padding: 13px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.watch-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.watch-title { font-size: 14px; font-weight: 700; color: var(--brand-ink); }
.watch-idx {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 700;
  color: var(--text-muted);
  background: var(--bg-muted);
  padding: 1px 6px;
  border-radius: 4px;
}
.watch-row { font-size: 12.5px; color: var(--text-secondary); line-height: 1.55; }
.watch-row b { color: var(--text-primary); }
.watch-trigger {
  background: var(--bg-surface);
  border: 1px solid var(--brand-ink-border);
  border-radius: 5px;
  padding: 7px 9px;
  font-size: 12.5px;
  color: var(--judge-text);
}

/* 时间轴 */
.timeline {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 10px;
}
.tl-item {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: 6px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.tl-time {
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 700;
  color: var(--brand-ink);
}
.tl-desc { font-size: 13px; color: var(--text-primary); }

/* 折叠抽屉 */
details.drawer {
  background: var(--bg-surface);
  border: 1px solid var(--border-default);
  border-radius: var(--radius-md);
  overflow: hidden;
}
details.drawer summary {
  list-style: none;
  cursor: pointer;
  padding: 12px 16px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  background: var(--bg-subtle);
  user-select: none;
}
details.drawer summary::-webkit-details-marker { display: none; }
details.drawer summary::after {
  content: "展开";
  font-size: 11.5px;
  font-weight: 500;
  color: var(--text-muted);
  border: 1px solid var(--border-default);
  padding: 1px 7px;
  border-radius: 4px;
  background: var(--bg-surface);
  flex-shrink: 0;
}
details.drawer[open] summary { border-bottom: 1px solid var(--border-default); }
details.drawer[open] summary::after { content: "收起"; }
.drawer-body { padding: 14px 16px; font-size: 13px; color: var(--text-secondary); }
.drawer-body ul { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 8px; }

.footer-stamp {
  font-size: 12px;
  color: var(--text-muted);
  text-align: right;
  padding: 4px 2px 0;
}

/* 持仓权重颜色 */
.p-c0 { background: #1B365D; }
.p-c1 { background: #3B6998; }
.p-c2 { background: #5B8BB4; }
.p-c3 { background: #8A764A; }
.p-c4 { background: #C27B48; }
.p-c5 { background: #9AA4B2; }
.legend-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
  margin-right: 4px;
  vertical-align: middle;
}

/* 隐私脱敏模式 */
body[data-privacy="on"] .sensitive { filter: blur(5px); user-select: none; }
body[data-privacy="on"] .sensitive:hover { filter: none; }

/* 阅读视图模式切换 */
body[data-view="brief"] .detail-only { display: none !important; }
body[data-view="judgment"] .fact-only,
body[data-view="judgment"] .detail-only,
body[data-view="judgment"] .chart-only { display: none !important; }

/* 响应式 */
@media (max-width: 1023px) {
  .kpi-strip { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .verdict-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .grid-2 { grid-template-columns: 1fr; }
  .grid-3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 767px) {
  html { scroll-padding-top: 152px; }
  .topbar-inner { padding: 10px 12px 0; }
  .container { padding: 12px 12px 48px; gap: 14px; }
  .brand-title { font-size: 16.5px; }
  .seg button { padding: 4px 7px; font-size: 11.5px; }
  .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kpi.kpi-wide { grid-column: span 2; }
  .verdict-strip { grid-template-columns: 1fr; }
  .grid-3 { grid-template-columns: 1fr; }
  .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .breadth-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .panel-head { padding: 12px 14px; }
  .panel-body { padding: 14px; }
  .bar-row { grid-template-columns: 92px 1fr 50px; }
  table.sticky-first th:first-child,
  table.sticky-first td:first-child {
    position: sticky;
    left: 0;
    background: var(--bg-surface);
    z-index: 2;
    box-shadow: 1px 0 0 var(--border-default);
  }
  table.sticky-first thead th:first-child { background: var(--bg-subtle); }
  table.sticky-first tfoot td:first-child { background: var(--bg-subtle); }
}
"""

INTERACTIVE_JS = r"""
(function () {
  /* ---- 阅读视图切换 ---- */
  document.querySelectorAll('[data-set-view]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var mode = btn.getAttribute('data-set-view');
      document.body.setAttribute('data-view', mode);
      document.querySelectorAll('[data-set-view]').forEach(function (b) {
        var active = b === btn;
        b.classList.toggle('active', active);
        b.setAttribute('aria-pressed', String(active));
      });
    });
  });

  /* ---- 持仓脱敏开关 ---- */
  var privacyBtn = document.getElementById('privacyBtn');
  if (privacyBtn) {
    privacyBtn.addEventListener('click', function () {
      var next = document.body.getAttribute('data-privacy') === 'on' ? 'off' : 'on';
      document.body.setAttribute('data-privacy', next);
      privacyBtn.classList.toggle('active', next === 'on');
      privacyBtn.setAttribute('aria-pressed', String(next === 'on'));
      var lbl = privacyBtn.querySelector('span');
      if (lbl) lbl.textContent = next === 'on' ? '已脱敏' : '持仓脱敏';
    });
  }

  /* ---- 浅色 / 暗色模式切换 ---- */
  var themeBtn = document.getElementById('themeBtn');
  var iconSun = document.getElementById('themeIconSun');
  var iconMoon = document.getElementById('themeIconMoon');
  function applyTheme(theme) {
    var isDark = theme === 'dark';
    document.documentElement.setAttribute('data-theme', isDark ? 'dark' : 'light');
    if (themeBtn) {
      themeBtn.classList.toggle('active', isDark);
      themeBtn.setAttribute('aria-pressed', String(isDark));
      var lbl = themeBtn.querySelector('span');
      if (lbl) lbl.textContent = isDark ? '浅色' : '暗色';
    }
    if (iconSun) iconSun.hidden = !isDark;
    if (iconMoon) iconMoon.hidden = isDark;
  }
  try {
    var saved = localStorage.getItem('pre_market_theme');
    if (saved === 'dark' || saved === 'light') applyTheme(saved);
  } catch (_) {}
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      applyTheme(next);
      try { localStorage.setItem('pre_market_theme', next); } catch (_) {}
    });
  }

  /* ---- 第2节板块 Tab 切换 ---- */
  document.querySelectorAll('[data-tab-target]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var grp = btn.getAttribute('data-tab-group');
      var tgt = btn.getAttribute('data-tab-target');
      document.querySelectorAll('[data-tab-group="' + grp + '"]').forEach(function (b) {
        var active = b === btn;
        b.classList.toggle('active', active);
        b.setAttribute('aria-selected', String(active));
      });
      document.querySelectorAll('[data-tab-panel="' + grp + '"]').forEach(function (p) {
        p.hidden = p.id !== tgt;
      });
    });
  });

  /* ---- 第5节公司事件筛选 ---- */
  document.querySelectorAll('[data-event-filter]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var cat = btn.getAttribute('data-event-filter');
      document.querySelectorAll('[data-event-filter]').forEach(function (b) {
        var active = b === btn;
        b.classList.toggle('active', active);
        b.setAttribute('aria-pressed', String(active));
      });
      document.querySelectorAll('#company-events-list > li').forEach(function (li) {
        li.style.display = (cat === 'all' || li.getAttribute('data-ev-cat') === cat) ? '' : 'none';
      });
    });
  });

  /* ---- 滚动高亮锚点 ---- */
  var navLinks = Array.prototype.slice.call(document.querySelectorAll('.nav-link'));
  var sections = navLinks.map(function (a) {
    return document.querySelector(a.getAttribute('href'));
  }).filter(Boolean);
  if ('IntersectionObserver' in window && sections.length > 0) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          var id = '#' + entry.target.id;
          navLinks.forEach(function (a) {
            a.classList.toggle('active', a.getAttribute('href') === id);
          });
        }
      });
    }, { rootMargin: '-120px 0px -65% 0px', threshold: 0 });
    sections.forEach(function (s) { io.observe(s); });
  }
})();
"""


def _get_css(*, public_safe: bool = False) -> str:
    if not public_safe:
        return BASE_CSS
    lines = []
    for ln in BASE_CSS.splitlines():
        if (
            ".b-ledger" in ln
            or "--ledger" in ln
            or "data-privacy" in ln
            or "/* 隐私脱敏模式 */" in ln
        ):
            continue
        lines.append(ln)
    lines.append(
        "@media (min-width: 1024px) { .kpi-strip.kpi-strip-4 { grid-template-columns: repeat(4, minmax(0, 1fr)); } }"
    )
    return "\n".join(lines) + "\n"


def _get_js(*, public_safe: bool = False) -> str:
    if not public_safe:
        return INTERACTIVE_JS
    return re.sub(
        r"\n\s*/\* ---- 持仓脱敏开关 ---- \*/.*?(?=\n\s*/\* ---- 浅色 / 暗色模式切换 ---- \*/)",
        "\n",
        INTERACTIVE_JS,
        flags=re.S,
    )


# ==============================================================================
# Shared Shell Builder (Masthead + Nav + Notice Bar)
# ==============================================================================

def _build_topbar(
    *,
    title: str,
    trade_date: str,
    as_of_short: str,
    is_trading_day: bool,
    market_status: str,
    nav_items: list[tuple[str, str]],
    public_safe: bool = False,
) -> str:
    status_pill = (
        f'<span class="pill pill-live">{_esc(trade_date)} 交易日</span>'
        if is_trading_day
        else f'<span class="pill pill-closed">{_esc(trade_date)} 休市日</span>'
    )
    as_of_pill = (
        f'<span class="pill num">截点 {_esc(as_of_short)}</span>' if as_of_short else ""
    )
    mkt_pill = f'<span class="pill">{_esc(market_status)}</span>' if market_status else ""

    nav_links = []
    for idx, (href, label) in enumerate(nav_items):
        active = " active" if idx == 0 else ""
        nav_links.append(f'<a class="nav-link{active}" href="{_esc(href)}">{_esc(label)}</a>')

    privacy_btn_html = (
        ""
        if public_safe
        else """        <button type="button" class="btn-ghost" id="privacyBtn" aria-pressed="false" title="隐藏持仓具体金额与股数，仅保留占比">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
          <span>持仓脱敏</span>
        </button>\n"""
    )

    return f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="masthead">
      <div class="brand-block">
        <h1 class="brand-title">{_esc(title)}</h1>
        <div class="meta-pills">
          {status_pill}
          {as_of_pill}
          {mkt_pill}
        </div>
      </div>
      <div class="controls">
        <div class="seg" role="group" aria-label="阅读模式切换">
          <button type="button" class="active" aria-pressed="true" data-set-view="full">全量视图</button>
          <button type="button" aria-pressed="false" data-set-view="brief">30秒速览</button>
          <button type="button" aria-pressed="false" data-set-view="judgment">仅看研判与观察</button>
        </div>
{privacy_btn_html}        <button type="button" class="btn-ghost" id="themeBtn" aria-pressed="false" title="切换浅色 / 暗色模式">
          <svg id="themeIconSun" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" hidden><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>
          <svg id="themeIconMoon" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
          <span>暗色</span>
        </button>
      </div>
    </div>
    <nav class="nav-strip" aria-label="章节导航">
      {"".join(nav_links)}
    </nav>
  </div>
</header>"""


def _build_notice_bar(notice_html: str, *, public_safe: bool = False) -> str:
    ledger_legend = (
        "" if public_safe else '    <span class="badge b-ledger">账本快照</span>\n'
    )
    return f"""<div class="notice-bar">
  <span>{notice_html}</span>
  <div class="legend-row">
    <span class="badge b-verified">已核原文</span>
    <span class="badge b-hithink">同花顺快照</span>
{ledger_legend}    <span class="badge b-media">媒体转述(未核)</span>
    <span class="badge b-unverified">待证线索</span>
  </div>
</div>"""


def _wrap_document(
    *,
    page_title: str,
    topbar_html: str,
    body_html: str,
    render_track: str,
    public_safe: bool = False,
) -> str:
    body_attrs = 'data-view="full"' if public_safe else 'data-view="full" data-privacy="off"'
    public_meta = (
        '\n<meta name="x-premarket-public-safe" content="true">' if public_safe else ""
    )
    css_text = _get_css(public_safe=public_safe)
    js_text = _get_js(public_safe=public_safe)
    return f"""<!doctype html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-premarket-track" content="{_esc(render_track)}">{public_meta}
<title>{_esc(page_title)}</title>
<style>
{css_text}
</style>
</head>
<body {body_attrs}>
{topbar_html}
<main class="container">
{body_html}
</main>
<script>
{js_text}
</script>
</body>
</html>
"""


# ==============================================================================
# Track A: Sidecar JSON Structured Renderer
# ==============================================================================

def _render_bars_html(rows: list[dict[str, Any]], *, unit: str = "%") -> str:
    if not rows:
        return '<div class="empty-state">暂无该维度排行数据</div>'
    vals = []
    for r in rows:
        v = r.get("pct") if unit == "%" else r.get("count")
        if isinstance(v, (int, float)):
            vals.append(abs(v))
    max_abs = max(vals) if vals else 1.0
    if max_abs <= 0:
        max_abs = 1.0

    parts = []
    for r in rows:
        name = str(r.get("name") or r.get("tag") or "—")
        val = r.get("pct") if unit == "%" else r.get("count")
        if isinstance(val, (int, float)):
            pct_w = max(4.0, min(100.0, (abs(val) / max_abs) * 100.0))
            if unit == "%":
                cls = "up" if val >= 0 else "down"
                disp = _fmt_pct(val)
            else:
                cls = "up"
                disp = f"{int(val)} 次"
        else:
            pct_w = 4.0
            cls = "flat"
            disp = _esc(val or "—")
        parts.append(
            f'<div class="bar-row">'
            f'<span class="bar-label" title="{_esc(name)}">{_esc(name)}</span>'
            f'<div class="bar-track"><div class="bar-fill {cls}" style="width:{pct_w:.1f}%"></div></div>'
            f'<span class="bar-val {cls}">{disp}</span></div>'
        )
    return f'<div class="bar-list">{"".join(parts)}</div>'


def _render_asset_chips(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<div class="empty-state">暂无对应资产行情数据</div>'
    chips = []
    for r in rows:
        name = str(r.get("name") or "—")
        url = r.get("url")
        name_html = _safe_link(name, url) if url else _esc(name)
        pct = r.get("pct")
        change_text = r.get("change_text")
        if change_text is not None:
            disp_pct = _esc(change_text)
            m_cls = _move_cls(pct if pct is not None else change_text)
        elif pct is not None:
            disp_pct = _fmt_pct(pct)
            m_cls = _move_cls(pct)
        else:
            disp_pct = _esc(r.get("value") or "—")
            m_cls = "flat"

        chip_cls = {"up": "c-up", "down": "c-down", "flat": ""}[m_cls]
        note_parts = []
        if r.get("value") is not None and (pct is not None or change_text is not None):
            note_parts.append(str(r["value"]))
        if r.get("note"):
            note_parts.append(str(r["note"]))
        note_html = (
            f'<span class="asset-note num">{_esc(" · ".join(note_parts))}</span>'
            if note_parts
            else ""
        )
        chips.append(
            f'<div class="asset-chip {chip_cls}">'
            f'<span class="asset-name">{name_html}</span>'
            f'<span class="asset-pct {m_cls} num">{disp_pct}</span>'
            f"{note_html}</div>"
        )
    return f'<div class="chip-grid">{"".join(chips)}</div>'


def _render_sentiment_svg(compare: dict[str, Any]) -> str:
    """Render inline theme-aware SVG grouped bar chart (or single-day chart)."""
    curr = compare.get("curr") or {}
    prev = compare.get("prev") or {}
    has_prev = any(prev.get(k) is not None for k in ("lu", "ld", "broken"))

    curr_lu = curr.get("lu") or 0
    curr_ld = curr.get("ld") or 0
    curr_br = curr.get("broken") or 0
    prev_lu = prev.get("lu") if has_prev else None
    prev_ld = prev.get("ld") if has_prev else None
    prev_br = prev.get("broken") if has_prev else None

    all_vals = [v for v in (curr_lu, curr_ld, curr_br, prev_lu, prev_ld, prev_br) if isinstance(v, (int, float))]
    max_val = max(all_vals) if all_vals else 60
    # Nice rounded Y ceiling (multiple of 10 or 20, min 20)
    step = 10 if max_val <= 60 else (20 if max_val <= 120 else 50)
    y_max = max(20, ((int(max_val) + step) // step) * step)
    y_mid = y_max // 2

    base_y = 124.0
    top_y = 24.0
    span_y = base_y - top_y

    def y_pos(v: float) -> tuple[float, float]:
        h = (float(v) / float(y_max)) * span_y
        h = max(2.0, min(span_y, h)) if v > 0 else 0.0
        return base_y - h, h

    curr_date = _esc(curr.get("date") or "前一日")
    prev_date = _esc(prev.get("date") or "前前日")

    legend_svg = ""
    if has_prev:
        legend_svg = (
            f'<g font-family="-apple-system,PingFang SC,sans-serif" font-size="11" fill="var(--text-secondary)">'
            f'<rect x="260" y="4" width="10" height="10" rx="2" fill="var(--svg-prev-bar)"/>'
            f'<text x="274" y="13">{prev_date} 前日</text>'
            f'<rect x="356" y="4" width="10" height="10" rx="2" fill="var(--brand-ink)"/>'
            f'<text x="370" y="13">{curr_date} 最新</text></g>'
        )
    else:
        legend_svg = (
            f'<g font-family="-apple-system,PingFang SC,sans-serif" font-size="11" fill="var(--text-secondary)">'
            f'<rect x="334" y="4" width="10" height="10" rx="2" fill="var(--brand-ink)"/>'
            f'<text x="348" y="13">{curr_date} 历史池</text></g>'
        )

    groups = [
        ("涨停池", prev_lu, curr_lu, "var(--up-bar)", "var(--up)", 68),
        ("跌停池", prev_ld, curr_ld, "var(--down-bar)", "var(--down)", 204),
        ("炸板池", prev_br, curr_br, "var(--svg-broken-bar)", "var(--warn)", 340),
    ]
    bars_svg = []
    for label, pv, cv, fill_var, txt_var, gx in groups:
        cy, ch = y_pos(cv)
        if has_prev and pv is not None:
            py, ph = y_pos(pv)
            diff = cv - pv
            diff_txt = f"较前日 {'+' if diff > 0 else ''}{int(diff)}"
            diff_color = "var(--up)" if (label == "涨停池" and diff > 0) or (label == "跌停池" and diff > 0) else (
                "var(--down)" if diff < 0 and label == "涨停池" else "var(--text-muted)"
            )
            bars_svg.append(
                f'<g transform="translate({gx},0)">'
                f'<rect x="0" y="{py:.1f}" width="32" height="{ph:.1f}" rx="3" fill="var(--svg-prev-bar)"/>'
                f'<text x="16" y="{py - 5:.1f}" text-anchor="middle" font-size="11" fill="var(--text-muted)" font-weight="600">{int(pv)}</text>'
                f'<rect x="38" y="{cy:.1f}" width="32" height="{ch:.1f}" rx="3" fill="{fill_var}"/>'
                f'<text x="54" y="{cy - 5:.1f}" text-anchor="middle" font-size="11.5" fill="{txt_var}" font-weight="700">{int(cv)}</text>'
                f'<text x="35" y="142" text-anchor="middle" font-size="12" fill="var(--text-primary)" font-weight="600">{label}</text>'
                f'<text x="35" y="157" text-anchor="middle" font-size="11" fill="{diff_color}">{diff_txt}</text></g>'
            )
        else:
            bars_svg.append(
                f'<g transform="translate({gx},0)">'
                f'<rect x="16" y="{cy:.1f}" width="38" height="{ch:.1f}" rx="3" fill="{fill_var}"/>'
                f'<text x="35" y="{cy - 5:.1f}" text-anchor="middle" font-size="12" fill="{txt_var}" font-weight="700">{int(cv)}</text>'
                f'<text x="35" y="142" text-anchor="middle" font-size="12" fill="var(--text-primary)" font-weight="600">{label}</text>'
                f'<text x="35" y="157" text-anchor="middle" font-size="11" fill="var(--text-muted)">{curr_date} 口径</text></g>'
            )

    return (
        f'<svg viewBox="0 0 460 170" style="width:100%;height:auto;display:block" role="img" '
        f'aria-label="短线情绪涨停、跌停、炸板对比图">'
        f'<g font-family="-apple-system,PingFang SC,sans-serif" font-size="11" fill="var(--text-muted)">'
        f'<line x1="36" y1="24" x2="444" y2="24" stroke="var(--svg-grid)" stroke-dasharray="3 3"/>'
        f'<line x1="36" y1="74" x2="444" y2="74" stroke="var(--svg-grid)" stroke-dasharray="3 3"/>'
        f'<line x1="36" y1="124" x2="444" y2="124" stroke="var(--border-strong)"/>'
        f'<text x="28" y="28" text-anchor="end">{y_max}</text>'
        f'<text x="28" y="78" text-anchor="end">{y_mid}</text>'
        f'<text x="28" y="128" text-anchor="end">0</text></g>'
        f'{legend_svg}{"".join(bars_svg)}</svg>'
    )


_PORTFOLIO_KPI_RE = re.compile(r"(持仓|账本|账户|组合暴露|portfolio)", re.IGNORECASE)


def _derive_kpi_cards(data: dict[str, Any], *, public_safe: bool = False) -> str:
    """Render Executive Strip KPI cards (5 in private mode, 4 in public-safe mode)."""
    es = data.get("executive_summary") or {}
    explicit = es.get("kpis")
    if isinstance(explicit, list) and explicit:
        filtered = [
            k
            for k in explicit
            if not (
                public_safe
                and (
                    k.get("badge_tier") == "ledger"
                    or bool(k.get("sensitive"))
                    or bool(_PORTFOLIO_KPI_RE.search(str(k.get("name") or "")))
                )
            )
        ]
        cards = []
        for idx, k in enumerate(filtered):
            wide = " kpi-wide" if idx == len(filtered) - 1 and len(filtered) % 2 == 1 else ""
            badge = _tier_badge(
                k.get("badge_tier"), k.get("badge_label"), public_safe=public_safe
            )
            if not badge and k.get("badge_label"):
                badge = f'<span class="badge b-flat">{_esc(k["badge_label"])}</span>'
            sens = " sensitive" if (k.get("sensitive") and not public_safe) else ""
            cards.append(
                f'<div class="kpi{wide}">'
                f'<div class="kpi-head"><span class="kpi-name">{_esc(k.get("name") or "")}</span>{badge}</div>'
                f'<div class="kpi-main num{sens}">{render_inline(str(k.get("main") or "—"))}</div>'
                f'<div class="kpi-sub num">{render_inline(str(k.get("sub") or ""))}</div>'
                f"</div>"
            )
        strip_cls = "kpi-strip kpi-strip-4 chart-only" if (public_safe and len(cards) == 4) else "kpi-strip chart-only"
        return f'<div class="{strip_cls}">{"".join(cards)}</div>'

    meta = data.get("meta") or {}
    prev_dt = str(meta.get("prev_trade_date") or "")[-5:] or "前日"
    ashare = data.get("ashare_structure") or {}
    indices = ashare.get("indices") or []
    breadth = ashare.get("breadth") or {}
    hotspots = data.get("hotspots") or {}
    sc = hotspots.get("sentiment_compare") or {}
    overseas = data.get("overseas") or {}
    portfolio = data.get("portfolio") or {}

    cards: list[str] = []

    # KPI 1: Major Indices
    if indices:
        first = indices[0]
        others = indices[1:4]
        sub_bits = [
            f'{_esc(x.get("name"))} <span class="{_move_cls(x.get("pct"))}">{_fmt_pct(x.get("pct"))}</span>'
            for x in others
        ]
        f_cls = _move_cls(first.get("pct"))
        cards.append(
            f'<div class="kpi">'
            f'<div class="kpi-head"><span class="kpi-name">{_esc(first.get("name") or "主要指数")}</span>'
            f'<span class="badge b-hithink">{_esc(prev_dt)}收盘</span></div>'
            f'<div class="kpi-main num">{_fmt_num(first.get("close"))} '
            f'<span class="{f_cls}" style="font-size:13px">{_fmt_pct(first.get("pct"))}</span></div>'
            f'<div class="kpi-sub num">{" · ".join(sub_bits) or "同花顺收盘快照"}</div></div>'
        )
    else:
        cards.append(
            '<div class="kpi"><div class="kpi-head"><span class="kpi-name">A股主要指数</span>'
            '<span class="badge b-flat">空态</span></div>'
            '<div class="kpi-main num">—</div><div class="kpi-sub">无收盘指数快照</div></div>'
        )

    # KPI 2: Market Breadth
    b_total = breadth.get("total")
    b_up = breadth.get("up")
    b_down = breadth.get("down")
    b_flat = breadth.get("flat") or 0
    if b_total and b_up is not None and b_down is not None:
        up_p = (b_up / b_total) * 100.0
        down_p = (b_down / b_total) * 100.0
        flat_p = max(0.0, 100.0 - up_p - down_p)
        med = breadth.get("median_pct")
        med_txt = (
            f' · 中位数 <span class="{_move_cls(med)}">{_fmt_pct(med)}</span>'
            if isinstance(med, (int, float)) and not isinstance(med, bool)
            else ""
        )
        amt_txt = f" · 成交 {_fmt_num(breadth.get('amount_yi'), 0)}亿" if breadth.get("amount_yi") else ""
        main_cls = "up" if up_p >= 50 else "down"
        cards.append(
            f'<div class="kpi">'
            f'<div class="kpi-head"><span class="kpi-name">市场宽度 ({_fmt_int(b_total)}只)</span>'
            f'<span class="badge b-hithink">样本口径</span></div>'
            f'<div class="kpi-main num {main_cls}">{up_p:.2f}% '
            f'<span style="font-size:12px;font-weight:500;color:var(--text-muted)">上涨</span></div>'
            f'<div class="stack-bar sm" aria-label="上涨{up_p:.1f}% 下跌{down_p:.1f}%">'
            f'<div class="stack-seg" style="width:{up_p:.2f}%;background:var(--up-bar)"></div>'
            f'<div class="stack-seg" style="width:{flat_p:.2f}%;background:var(--svg-flat-seg)"></div>'
            f'<div class="stack-seg" style="width:{down_p:.2f}%;background:var(--down-bar)"></div></div>'
            f'<div class="kpi-sub num">涨 {_fmt_int(b_up)} · 跌 {_fmt_int(b_down)}{med_txt}{amt_txt}</div></div>'
        )
    else:
        cards.append(
            '<div class="kpi"><div class="kpi-head"><span class="kpi-name">市场宽度</span>'
            '<span class="badge b-flat">未采集</span></div>'
            '<div class="kpi-main num">—</div><div class="kpi-sub">待补充同口径样本</div></div>'
        )

    # KPI 3: Short-term Sentiment
    curr = sc.get("curr") or {}
    if any(curr.get(k) is not None for k in ("lu", "ld", "broken")):
        lu, ld, br = curr.get("lu"), curr.get("ld"), curr.get("broken")
        mb = curr.get("max_board")
        sent_badge = (
            '<span class="badge b-down">跌停&gt;涨停</span>'
            if (isinstance(lu, (int, float)) and isinstance(ld, (int, float)) and ld > lu)
            else '<span class="badge b-hithink">历史池</span>'
        )
        prev = sc.get("prev") or {}
        prev_txt = (
            f"（前日 {prev.get('lu')}/{prev.get('ld')}/{prev.get('broken')}）"
            if prev.get("lu") is not None
            else ""
        )
        mb_txt = f"<br>最高 <b>{mb}板</b>" if mb is not None else ""
        cards.append(
            f'<div class="kpi">'
            f'<div class="kpi-head"><span class="kpi-name">短线情绪 ({_esc(curr.get("date") or prev_dt)})</span>{sent_badge}</div>'
            f'<div class="kpi-main num"><span class="up">{_fmt_int(lu)}</span> / '
            f'<span class="down">{_fmt_int(ld)}</span> / '
            f'<span style="color:var(--warn)">{_fmt_int(br)}</span></div>'
            f'<div class="kpi-sub num">涨停/跌停/炸板{prev_txt}{mb_txt}</div></div>'
        )
    else:
        cards.append(
            '<div class="kpi"><div class="kpi-head"><span class="kpi-name">短线情绪</span>'
            '<span class="badge b-flat">空态</span></div>'
            '<div class="kpi-main num">—</div><div class="kpi-sub">无涨跌停历史池数据</div></div>'
        )

    # KPI 4: Overseas Wind
    us_idx = overseas.get("us_indices") or []
    if us_idx:
        lead = us_idx[0]
        l_cls = _move_cls(lead.get("pct"))
        sub_list = [
            f'{_esc(x.get("name"))} <span class="{_move_cls(x.get("pct"))}">{_fmt_pct(x.get("pct"))}</span>'
            for x in us_idx[1:4]
        ]
        ov_tier = overseas.get("source_tier") or "media"
        cards.append(
            f'<div class="kpi">'
            f'<div class="kpi-head"><span class="kpi-name">隔夜外围风向</span>{_tier_badge(ov_tier)}</div>'
            f'<div class="kpi-main num {l_cls}">{_esc(lead.get("name"))} {_fmt_pct(lead.get("pct"))}</div>'
            f'<div class="kpi-sub num">{" · ".join(sub_list) or "海外收盘对照"}</div></div>'
        )
    else:
        cards.append(
            '<div class="kpi"><div class="kpi-head"><span class="kpi-name">隔夜外围</span>'
            '<span class="badge b-flat">休市/缺省</span></div>'
            '<div class="kpi-main num">—</div><div class="kpi-sub">暂无外围指数更新</div></div>'
        )

    if public_safe:
        return f'<div class="kpi-strip kpi-strip-4 chart-only">{"".join(cards)}</div>'

    # KPI 5: Portfolio Snapshot
    holdings = portfolio.get("holdings") or []
    run_id = portfolio.get("run_id")
    run_lbl = f"run {run_id}" if run_id is not None else (portfolio.get("snapshot_date") or "快照")
    if portfolio.get("total_mv") is not None:
        mv_str = f"¥{_fmt_num(portfolio.get('total_mv'))}"
        ts = portfolio.get("trades_summary") or {}
        sub_parts = []
        if ts.get("count") is not None:
            net_v = ts.get("net")
            net_lbl = "净买" if (isinstance(net_v, (int, float)) and net_v >= 0) else "净卖"
            sub_parts.append(
                f'成交{ts["count"]}笔 · {net_lbl} <span class="sensitive">¥{_fmt_num(abs(net_v) if isinstance(net_v, (int, float)) else net_v)}</span>'
            )
        top3 = sum(
            h.get("weight") for h in sorted(holdings, key=lambda x: x.get("weight") or 0, reverse=True)[:3]
            if isinstance(h.get("weight"), (int, float))
        )
        if top3:
            sub_parts.append(f"前三集中度 <b>{top3:.1f}%</b>")
        cards.append(
            f'<div class="kpi kpi-wide">'
            f'<div class="kpi-head"><span class="kpi-name">持仓快照 ({_esc(run_lbl)})</span>'
            f'<span class="badge b-ledger">{len(holdings)}只</span></div>'
            f'<div class="kpi-main num sensitive">{mv_str}</div>'
            f'<div class="kpi-sub num">{"<br>".join(sub_parts) or "本地账本已确认快照"}</div></div>'
        )
    elif holdings:
        names = "、".join(str(h.get("name") or "") for h in holdings[:4])
        cards.append(
            f'<div class="kpi kpi-wide">'
            f'<div class="kpi-head"><span class="kpi-name">持仓暴露 ({_esc(run_lbl)})</span>'
            f'<span class="badge b-ledger">{len(holdings)}只</span></div>'
            f'<div class="kpi-main num" style="font-size:16px">{_esc(names)}</div>'
            f'<div class="kpi-sub">已确认快照 · 不披露金额与股数</div></div>'
        )
    else:
        cards.append(
            '<div class="kpi kpi-wide"><div class="kpi-head"><span class="kpi-name">持仓快照</span>'
            '<span class="badge b-flat">空仓/未同步</span></div>'
            '<div class="kpi-main num">—</div><div class="kpi-sub">暂无可用本地持仓快照</div></div>'
        )

    return f'<div class="kpi-strip chart-only">{"".join(cards)}</div>'


def _render_sec1_json(data: dict[str, Any], *, public_safe: bool = False) -> str:
    meta = data.get("meta") or {}
    es = data.get("executive_summary") or {}
    verdicts = es.get("verdict_tags") or []
    judgment = es.get("judgment") or ""
    facts = es.get("facts") or []
    if public_safe:
        facts = [
            f
            for f in facts
            if f.get("source_tier") != "ledger"
            and not scan_text_static(
                f"{f.get('title') or ''}\n{f.get('text') or ''}\n{f.get('caveat') or ''}"
            )
        ]

    verdict_html = ""
    if verdicts:
        items = []
        for v in verdicts:
            tone = str(v.get("tone") or "neutral")
            tone_cls = {
                "up": "tone-up",
                "down": "tone-down",
                "warn": "tone-warn",
            }.get(tone, "")
            items.append(
                f'<div class="verdict-item">'
                f'<div class="verdict-k">{_esc(v.get("label"))}</div>'
                f'<div class="verdict-v {tone_cls}">{_esc(v.get("value"))}</div></div>'
            )
        verdict_html = f'<div class="verdict-strip">{"".join(items)}</div>'

    judge_html = ""
    if verdict_html or judgment:
        sub_hint = _esc(es.get("judgment_hint") or "事实与研判分离 · 盘前不预判开盘方向")
        judge_p = f"<p>{render_inline(judgment)}</p>" if judgment else ""
        judge_html = (
            '<div class="judgment-box">'
            f'<div class="block-label-row"><span class="block-tag tag-judge">盘前研判</span>'
            f'<span class="panel-meta">{sub_hint}</span></div>'
            f"{verdict_html}{judge_p}</div>"
        )

    kpi_html = _derive_kpi_cards(data, public_safe=public_safe)

    facts_html = ""
    if facts:
        lis = []
        for f in facts:
            tb = _tier_badge(f.get("source_tier"), f.get("source_label"), public_safe=public_safe)
            ftitle = f'<span class="fact-title">{_esc(f.get("title"))}</span>' if f.get("title") else ""
            head = f'<div class="fact-head">{tb}{ftitle}</div>' if (tb or ftitle) else ""
            cav = (
                f'<div class="fact-caveat">口径边界：{render_inline(str(f["caveat"]), colorize_moves=False)}</div>'
                if f.get("caveat")
                else ""
            )
            lis.append(
                f'<li class="fact-item">{head}'
                f'<div class="fact-text num">{render_inline(str(f.get("text") or ""))}</div>'
                f"{cav}</li>"
            )
        facts_html = (
            '<div class="detail-only">'
            '<div class="block-label-row">'
            f'<span class="block-tag tag-fact">核心事实摘要（{len(facts)}条）</span>'
            '<span class="panel-meta">每条保留来源可信度与口径边界</span></div>'
            f'<ul class="fact-list">{"".join(lis)}</ul></div>'
        )

    prev_dt = meta.get("prev_trade_date") or "—"
    return f"""<section class="panel" id="sec-1">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">1. 盘前结论</h2>
      <span class="badge b-hithink">30秒决策区</span>
    </div>
    <span class="panel-meta">收盘基线：{_esc(prev_dt)} · 盘前不预判开盘方向</span>
  </div>
  <div class="panel-body">
    {judge_html}
    {kpi_html}
    {facts_html}
  </div>
</section>"""


def _render_sec2_json(data: dict[str, Any]) -> str:
    meta = data.get("meta") or {}
    a = data.get("ashare_structure") or {}
    indices = a.get("indices") or []
    breadth = a.get("breadth") or {}
    ind_up = a.get("industries_top_up") or []
    ind_dn = a.get("industries_top_down") or []
    con_up = a.get("concepts_top_up") or []
    con_dn = a.get("concepts_top_down") or []
    watched = a.get("watched_sectors") or []
    media_reviews = a.get("media_reviews") or []
    tech_note = a.get("technical_note") or ""
    judgment = a.get("judgment") or ""

    # Left: Indices table
    has_amt = any(x.get("amount_yi") is not None for x in indices)
    if indices:
        amt_th = '<th class="r">成交额(亿)</th>' if has_amt else ""
        rows_html = []
        for x in indices:
            amt_td = f'<td class="r">{_fmt_num(x.get("amount_yi"))}</td>' if has_amt else ""
            rows_html.append(
                f'<tr><td>{_esc(x.get("name"))}</td>'
                f'<td class="r">{_fmt_num(x.get("close"))}</td>'
                f'<td class="r">{_pct_badge(x.get("pct"))}</td>{amt_td}</tr>'
            )
        idx_panel = (
            '<div class="sub-panel">'
            '<div class="sub-title"><span>主要指数收盘表现</span>'
            '<span class="panel-meta">涨跌幅按前收 · 指数成交额不可相加</span></div>'
            '<div class="table-wrap"><table class="data-table nowrap-cells">'
            f'<thead><tr><th>指数</th><th class="r">收盘点位</th><th class="r">涨跌幅</th>{amt_th}</tr></thead>'
            f'<tbody>{"".join(rows_html)}</tbody></table></div></div>'
        )
    else:
        idx_panel = '<div class="sub-panel"><div class="sub-title"><span>主要指数收盘表现</span></div><div class="empty-state">暂无主要指数快照</div></div>'

    # Right: Market Breadth
    b_total = breadth.get("total")
    b_up = breadth.get("up")
    b_down = breadth.get("down")
    b_flat = breadth.get("flat") or 0
    b_miss = breadth.get("missing_pct")
    if b_total and b_up is not None and b_down is not None:
        up_p = (b_up / b_total) * 100.0
        down_p = (b_down / b_total) * 100.0
        flat_p = (b_flat / b_total) * 100.0
        miss_p = ((b_miss or 0) / b_total) * 100.0
        miss_seg = (
            f'<div class="stack-seg" style="width:{max(0.3, miss_p):.2f}%;background:var(--svg-missing-seg)" '
            f'title="缺失 {_fmt_int(b_miss)} ({miss_p:.2f}%)"></div>'
            if b_miss
            else ""
        )
        miss_card = (
            f'<div class="bstat"><div class="bstat-k">涨跌缺失</div>'
            f'<div class="bstat-v num" style="color:var(--warn)">{_fmt_int(b_miss)}</div>'
            f'<div class="bstat-p num">{miss_p:.2f}%</div></div>'
            if b_miss is not None
            else f'<div class="bstat"><div class="bstat-k">样本总数</div>'
            f'<div class="bstat-v num">{_fmt_int(b_total)}</div>'
            f'<div class="bstat-p">同花顺快照</div></div>'
        )
        med = breadth.get("median_pct")
        has_med = isinstance(med, (int, float)) and not isinstance(med, bool)
        amt_block = ""
        if has_med or breadth.get("amount_yi") is not None or breadth.get("media_note"):
            left_parts = []
            if has_med:
                m_cls = _move_cls(med)
                left_parts.append(
                    f'<div><b>涨跌幅中位数：</b><span class="num {m_cls}" style="font-weight:700">中位数 {_fmt_pct(med)}</span></div>'
                )
            if breadth.get("amount_yi") is not None:
                left_parts.append(
                    f'<div><b>样本成交额：</b><span class="num" style="font-weight:700">{_fmt_num(breadth.get("amount_yi"))} 亿元</span>'
                    + (
                        f' <span class="panel-meta">（{_esc(breadth.get("amount_caveat"))}）</span>'
                        if breadth.get("amount_caveat")
                        else ""
                    )
                    + "</div>"
                )
            amt_left = "".join(left_parts)
            amt_right = (
                f'<div><span class="badge b-media">媒体口径</span> {render_inline(str(breadth["media_note"]))}</div>'
                if breadth.get("media_note")
                else ""
            )
            amt_block = (
                '<div style="margin-top:12px;padding-top:10px;border-top:1px dashed var(--border-default);'
                'display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;font-size:12.5px">'
                f"{amt_left}{amt_right}</div>"
            )
        breadth_panel = (
            '<div class="sub-panel">'
            f'<div class="sub-title"><span>市场宽度与量能（同花顺 {_fmt_int(b_total)} 只样本）</span>'
            '<span class="badge b-hithink">样本口径</span></div>'
            f'<div class="stack-bar" role="img" aria-label="上涨{up_p:.2f}% 下跌{down_p:.2f}%">'
            f'<div class="stack-seg" style="width:{up_p:.2f}%;background:var(--up-bar)" title="上涨 {_fmt_int(b_up)} ({up_p:.2f}%)"></div>'
            f'<div class="stack-seg" style="width:{flat_p:.2f}%;background:var(--svg-flat-seg)" title="平盘 {_fmt_int(b_flat)} ({flat_p:.2f}%)"></div>'
            f"{miss_seg}"
            f'<div class="stack-seg" style="width:{down_p:.2f}%;background:var(--down-bar)" title="下跌 {_fmt_int(b_down)} ({down_p:.2f}%)"></div></div>'
            '<div class="breadth-stats">'
            f'<div class="bstat"><div class="bstat-k">上涨</div><div class="bstat-v up num">{_fmt_int(b_up)}</div><div class="bstat-p num">{up_p:.2f}%</div></div>'
            f'<div class="bstat"><div class="bstat-k">下跌</div><div class="bstat-v down num">{_fmt_int(b_down)}</div><div class="bstat-p num">{down_p:.2f}%</div></div>'
            f'<div class="bstat"><div class="bstat-k">平盘</div><div class="bstat-v flat num">{_fmt_int(b_flat)}</div><div class="bstat-p num">{flat_p:.2f}%</div></div>'
            f"{miss_card}</div>{amt_block}</div>"
        )
    else:
        breadth_panel = '<div class="sub-panel"><div class="sub-title"><span>市场宽度与量能</span></div><div class="empty-state">暂无市场宽度快照</div></div>'

    # Middle: Sector / Concept Tabs (only when at least one list has data)
    tabs_html = ""
    if ind_up or ind_dn or con_up or con_dn or watched:
        tab_defs: list[tuple[str, str, str]] = []
        if ind_up or ind_dn:
            tab_defs.append(
                (
                    "tab-ind",
                    "行业指数 Top 10",
                    '<div class="grid-2">'
                    f'<div><div class="panel-meta" style="margin-bottom:8px;font-weight:600;color:var(--up)">行业涨幅居前</div>{_render_bars_html(ind_up)}</div>'
                    f'<div><div class="panel-meta" style="margin-bottom:8px;font-weight:600;color:var(--down)">行业跌幅居前</div>{_render_bars_html(ind_dn)}</div>'
                    "</div>",
                )
            )
        if con_up or con_dn:
            tab_defs.append(
                (
                    "tab-con",
                    "概念指数 Top 10",
                    '<div class="grid-2">'
                    f'<div><div class="panel-meta" style="margin-bottom:8px;font-weight:600;color:var(--up)">概念涨幅居前</div>{_render_bars_html(con_up)}</div>'
                    f'<div><div class="panel-meta" style="margin-bottom:8px;font-weight:600;color:var(--down)">概念跌幅居前</div>{_render_bars_html(con_dn)}</div>'
                    "</div>",
                )
            )
        if watched:
            tab_defs.append(
                ("tab-watch", f"重点追踪板块 ({len(watched)})", _render_asset_chips(watched))
            )

        btns = []
        panels = []
        for idx, (tid, tlbl, content) in enumerate(tab_defs):
            act = " active" if idx == 0 else ""
            sel = "true" if idx == 0 else "false"
            hid = "" if idx == 0 else " hidden"
            btns.append(
                f'<button type="button" class="tab-btn{act}" role="tab" aria-selected="{sel}" '
                f'data-tab-group="sec2" data-tab-target="{tid}">{_esc(tlbl)}</button>'
            )
            panels.append(f'<div id="{tid}" data-tab-panel="sec2"{hid}>{content}</div>')

        tabs_html = (
            '<div class="sub-panel chart-only">'
            '<div class="sub-title"><span>板块强弱排行（盘面数据，非已核催化）</span>'
            f'<div class="tabs" role="tablist" aria-label="板块维度切换">{"".join(btns)}</div></div>'
            f'{"".join(panels)}</div>'
        )

    # Details: media reviews & technical note drawer
    detail_parts = []
    for mr in media_reviews:
        if isinstance(mr, dict):
            detail_parts.append(
                '<div class="fact-item">'
                f'<div class="fact-head"><span class="badge b-media">媒体复盘对照</span>'
                f'<span class="fact-title">{_esc(mr.get("source") or "")}</span></div>'
                f'<div class="fact-text">{render_inline(str(mr.get("text") or ""))}</div></div>'
            )
        else:
            detail_parts.append(
                f'<div class="fact-item"><div class="fact-text">{render_inline(str(mr))}</div></div>'
            )
    if tech_note:
        detail_parts.append(
            '<details class="drawer">'
            '<summary>口径技术说明：<code>market_failover.py breadth</code> 与快照边界</summary>'
            f'<div class="drawer-body">{render_inline(tech_note)}</div></details>'
        )
    detail_html = (
        f'<div class="detail-only" style="display:flex;flex-direction:column;gap:8px">{"".join(detail_parts)}</div>'
        if detail_parts
        else ""
    )

    judge_html = (
        '<div class="judgment-box">'
        '<div class="block-label-row"><span class="block-tag tag-judge">第2节研判</span></div>'
        f"<p>{render_inline(judgment)}</p></div>"
        if judgment
        else ""
    )

    prev_dt = meta.get("prev_trade_date") or "前日"
    return f"""<section class="panel" id="sec-2">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">2. 前一交易日 A 股结构</h2>
      <span class="badge b-hithink">同花顺快照 · {_esc(prev_dt)} 收盘</span>
    </div>
    <span class="panel-meta">{_esc(a.get("as_of_note") or "盘面结构非催化归因")}</span>
  </div>
  <div class="panel-body">
    <div class="grid-2 chart-only">{idx_panel}{breadth_panel}</div>
    {tabs_html}
    {detail_html}
    {judge_html}
  </div>
</section>"""


def _render_sec3_json(data: dict[str, Any]) -> str:
    ov = data.get("overseas") or {}
    us_idx = ov.get("us_indices") or []
    tech = ov.get("tech_semi") or []
    global_adr = ov.get("china_adr_global") or []
    comm = ov.get("commodities_fx") or []
    macro_events = ov.get("macro_events") or []
    verified_items = ov.get("verified_items") or []
    unverified_items = ov.get("unverified_items") or []
    fx_note = ov.get("fx_note") or ""
    judgment = ov.get("judgment") or ""

    left_blocks = []
    if us_idx:
        left_blocks.append(
            '<div class="sub-title"><span>美股主要指数与费半</span>'
            f'<span class="panel-meta">{_esc(ov.get("us_note") or "当地收盘")}</span></div>'
            f"{_render_asset_chips(us_idx)}"
        )
    if tech:
        mt = ' style="margin-top:14px"' if left_blocks else ""
        left_blocks.append(
            f'<div class="sub-title"{mt}><span>美股科技、半导体与波动率</span></div>'
            f"{_render_asset_chips(tech)}"
        )

    right_blocks = []
    if global_adr:
        right_blocks.append(
            '<div class="sub-title"><span>中概股与欧亚港股</span></div>'
            f"{_render_asset_chips(global_adr)}"
        )
    if comm:
        mt = ' style="margin-top:14px"' if right_blocks else ""
        right_blocks.append(
            f'<div class="sub-title"{mt}><span>大宗商品、美债与汇率</span></div>'
            f"{_render_asset_chips(comm)}"
        )
    if fx_note:
        right_blocks.append(
            f'<div class="alert-box" style="margin-top:10px"><strong>时点口径提示：</strong>{render_inline(fx_note)}</div>'
        )

    matrix_html = ""
    if left_blocks or right_blocks:
        left_div = f'<div class="sub-panel">{"".join(left_blocks)}</div>' if left_blocks else ""
        right_div = f'<div class="sub-panel">{"".join(right_blocks)}</div>' if right_blocks else ""
        grid_cls = "grid-2 chart-only" if (left_div and right_div) else "chart-only"
        matrix_html = f'<div class="{grid_cls}">{left_div}{right_div}</div>'
    else:
        matrix_html = '<div class="empty-state chart-only">暂无隔夜外围跨资产行情</div>'

    # Macro events / verified & unverified items
    ev_left = ""
    if macro_events:
        # Table if structured actual/expected/prev exists, else list
        is_table = all(isinstance(x, dict) and ("actual" in x or "expected" in x) for x in macro_events)
        if is_table:
            trs = "".join(
                f'<tr><td>{_esc(x.get("indicator") or x.get("name"))}</td>'
                f'<td class="r num">{render_inline(str(x.get("actual") or "—"))}</td>'
                f'<td class="r num">{_esc(x.get("expected") or "—")}</td>'
                f'<td class="r num">{_esc(x.get("prev") or "—")}</td></tr>'
                for x in macro_events
            )
            ev_left = (
                '<div class="sub-panel"><div class="sub-title"><span>海外宏观指标与表态</span>'
                f'{_tier_badge(ov.get("macro_tier") or "media")}</div>'
                '<div class="table-wrap"><table class="data-table nowrap-cells">'
                '<thead><tr><th>指标</th><th class="r">实际</th><th class="r">预期</th><th class="r">前值</th></tr></thead>'
                f'<tbody>{trs}</tbody></table></div>'
                + (
                    f'<div class="fact-caveat" style="margin-top:8px">{render_inline(str(ov["macro_note"]))}</div>'
                    if ov.get("macro_note")
                    else ""
                )
                + "</div>"
            )
        else:
            lis = []
            for x in macro_events:
                if isinstance(x, dict):
                    tb = _tier_badge(x.get("source_tier") or "media", x.get("source_label"))
                    lis.append(
                        f'<li class="fact-item"><div class="fact-head">{tb}'
                        f'<span class="fact-title">{_esc(x.get("title") or "")}</span></div>'
                        f'<div class="fact-text">{render_inline(str(x.get("text") or ""))}</div></li>'
                    )
                else:
                    lis.append(f'<li class="fact-item"><div class="fact-text">{render_inline(str(x))}</div></li>')
            ev_left = (
                '<div class="sub-panel"><div class="sub-title"><span>海外央行与重要事件</span></div>'
                f'<ul class="fact-list">{"".join(lis)}</ul></div>'
            )

    ev_right_items = []
    for it in verified_items:
        ev_right_items.append(
            f'<div class="fact-item"><div class="fact-head">{_tier_badge(it.get("source_tier") or "verified")}'
            f'<span class="fact-title">{_esc(it.get("title") or "")}</span></div>'
            f'<div class="fact-text">{render_inline(str(it.get("text") or ""))}</div></div>'
        )
    for it in unverified_items:
        ev_right_items.append(
            f'<div class="fact-item"><div class="fact-head">{_tier_badge(it.get("source_tier") or "unverified")}'
            f'<span class="fact-title">{_esc(it.get("title") or "")}</span></div>'
            f'<div class="fact-text">{render_inline(str(it.get("text") or ""))}</div></div>'
        )
    ev_right = (
        '<div class="sub-panel" style="display:flex;flex-direction:column;gap:10px">'
        '<div class="sub-title" style="margin-bottom:0"><span>隔夜原文核验与待证线索</span></div>'
        f'{"".join(ev_right_items)}</div>'
        if ev_right_items
        else ""
    )

    events_html = ""
    if ev_left and ev_right:
        events_html = f'<div class="grid-2 fact-only">{ev_left}{ev_right}</div>'
    elif ev_left or ev_right:
        events_html = f'<div class="fact-only">{ev_left}{ev_right}</div>'

    judge_html = (
        '<div class="judgment-box">'
        '<div class="block-label-row"><span class="block-tag tag-judge">第3节研判</span></div>'
        f"<p>{render_inline(judgment)}</p></div>"
        if judgment
        else ""
    )

    return f"""<section class="panel" id="sec-3">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">3. 隔夜外围市场与跨资产映射</h2>
      {_tier_badge(ov.get("source_tier") or "media", ov.get("source_label"))}
    </div>
    <span class="panel-meta">{_esc(ov.get("as_of_note") or "按当地交易日收盘计")}</span>
  </div>
  <div class="panel-body">
    {matrix_html}
    {events_html}
    {judge_html}
  </div>
</section>"""


def _render_sec4_json(data: dict[str, Any]) -> str:
    pol = data.get("domestic_policy") or {}
    nbs = pol.get("nbs_metrics") or []
    pboc = pol.get("pboc_ops") or []
    items = pol.get("policy_items") or []
    kb = pol.get("kb_check") or {}
    judgment = pol.get("judgment") or ""

    # Top: NBS / Macro metrics grid
    nbs_html = ""
    if nbs:
        cards = []
        for m in nbs:
            tone = str(m.get("tone") or "flat")
            c_cls = {"up": "c-up", "down": "c-down"}.get(tone, "")
            t_cls = {"up": "up", "down": "down"}.get(tone, "num")
            cards.append(
                f'<div class="asset-chip {c_cls}">'
                f'<span class="asset-name">{_esc(m.get("name"))}</span>'
                f'<span class="asset-pct {t_cls}">{_esc(m.get("value"))}</span>'
                + (f'<span class="asset-note num">{_esc(m.get("note"))}</span>' if m.get("note") else "")
                + "</div>"
            )
        links_html = _render_links_list(pol.get("nbs_links"))
        nbs_tier = pol.get("nbs_tier") or "verified"
        nbs_badge_label = pol.get("nbs_badge_label")
        nbs_html = (
            '<div class="sub-panel chart-only">'
            f'<div class="sub-title"><span>{_esc(pol.get("nbs_title") or "宏观与官方统计核心指标")}</span>'
            f'<div style="display:flex;gap:8px;align-items:center">{_tier_badge(nbs_tier, nbs_badge_label)}{links_html}</div></div>'
            f'<div class="grid-4">{"".join(cards)}</div></div>'
        )

    # Middle: PBOC ops + policy items
    pboc_html = ""
    if pboc:
        trs = "".join(
            f'<tr><td>{_esc(x.get("tool") or x.get("name"))}</td>'
            f'<td class="r"><b>{_esc(x.get("amount"))}</b></td>'
            f'<td>{render_inline(str(x.get("note") or ""))}</td></tr>'
            for x in pboc
        )
        div_note = (
            f'<div class="alert-box" style="margin-top:10px">{render_inline(str(pol["pboc_divergence_note"]))}</div>'
            if pol.get("pboc_divergence_note")
            else ""
        )
        pboc_tier = pol.get("pboc_tier") or "verified"
        pboc_badge_label = pol.get("pboc_badge_label") or (
            "已核公告原文" if pboc_tier == "verified" else None
        )
        pboc_html = (
            '<div class="sub-panel"><div class="sub-title"><span>央行公开市场操作</span>'
            f'{_tier_badge(pboc_tier, pboc_badge_label)}</div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th>操作工具</th><th class="r">规模</th><th>要点与原文</th></tr></thead>'
            f"<tbody>{trs}</tbody></table></div>{div_note}</div>"
        )

    policy_lis = []
    for it in items:
        if isinstance(it, dict):
            tb = _tier_badge(it.get("source_tier") or "media", it.get("source_label"))
            j_line = (
                f'<div class="fact-caveat" style="color:var(--judge-text);margin-top:2px">'
                f'<b>研判与证伪：</b>{render_inline(str(it["judgment"]))}</div>'
                if it.get("judgment")
                else ""
            )
            policy_lis.append(
                f'<li class="fact-item">'
                f'<div class="fact-head">{tb}<span class="fact-title">{_esc(it.get("title") or it.get("topic") or "")}</span></div>'
                f'<div class="fact-text num">{render_inline(str(it.get("text") or it.get("summary") or ""))}</div>'
                f"{j_line}</li>"
            )
        else:
            policy_lis.append(f'<li class="fact-item"><div class="fact-text">{render_inline(str(it))}</div></li>')

    if kb and kb.get("summary"):
        policy_lis.append(
            f'<li class="fact-item">'
            f'<div class="fact-head">{_tier_badge(kb.get("source_tier") or "unverified", "本地 KB 检查")}'
            f'<span class="fact-title">{_esc(kb.get("title") or "INVESTRAG 近 7 日信号与主题研究")}</span></div>'
            f'<div class="fact-text">{render_inline(str(kb["summary"]))}</div></li>'
        )

    policy_panel = (
        '<div class="sub-panel"><div class="sub-title"><span>政策、部委动态与消息核验</span></div>'
        f'<ul class="fact-list">{"".join(policy_lis)}</ul></div>'
        if policy_lis
        else ""
    )

    mid_html = ""
    if pboc_html and policy_panel:
        mid_html = f'<div class="grid-2 fact-only">{pboc_html}{policy_panel}</div>'
    elif pboc_html or policy_panel:
        mid_html = f'<div class="fact-only">{pboc_html}{policy_panel}</div>'
    elif not nbs_html:
        mid_html = '<div class="empty-state fact-only">暂无国内政策与宏观核验条目</div>'

    judge_html = (
        '<div class="judgment-box">'
        '<div class="block-label-row"><span class="block-tag tag-judge">第4节研判</span></div>'
        f"<p>{render_inline(judgment)}</p></div>"
        if judgment
        else ""
    )

    return f"""<section class="panel" id="sec-4">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">4. 国内政策、宏观数据与消息核验</h2>
      <span class="badge b-verified">区分官网原文与媒体转引</span>
    </div>
    <span class="panel-meta">{_esc(pol.get("as_of_note") or "证据状态前置标注")}</span>
  </div>
  <div class="panel-body">
    {nbs_html}
    {mid_html}
    {judge_html}
  </div>
</section>"""


def _render_sec5_json(data: dict[str, Any]) -> str:
    h = data.get("hotspots") or {}
    sc = h.get("sentiment_compare") or {}
    ladder = h.get("ladder") or {}
    tags = h.get("reason_tags") or []
    anomalies = h.get("anomalies") or []
    events = h.get("company_events") or []
    directions = h.get("sector_directions") or []
    x_clues = h.get("x_clues") or ""
    judgment = h.get("judgment") or ""

    # Left: SVG Sentiment chart + reason tags
    curr = sc.get("curr") or {}
    prev = sc.get("prev") or {}
    has_sc = any(curr.get(k) is not None for k in ("lu", "ld", "broken"))
    left_parts = []
    if has_sc:
        mb_c = curr.get("max_board")
        mb_p = prev.get("max_board")
        if mb_c is not None and mb_p is not None:
            mb_badge = f'<span class="badge b-down">高度 {mb_p}板 → {mb_c}板</span>'
        elif mb_c is not None:
            mb_badge = f'<span class="badge b-hithink">最高 {mb_c}板</span>'
        else:
            mb_badge = ""
        title_txt = (
            f'短线情绪对比（{_esc(curr.get("date") or "最新")} vs {_esc(prev.get("date") or "前日")}）'
            if prev.get("lu") is not None
            else f'短线情绪历史池（{_esc(curr.get("date") or "前一日")}）'
        )
        left_parts.append(
            f'<div class="sub-title"><span>{title_txt}</span>{mb_badge}</div>'
            f"{_render_sentiment_svg(sc)}"
        )
    if tags:
        mt = ' style="margin-top:12px"' if left_parts else ""
        left_parts.append(
            f'<div class="sub-title"{mt}><span>涨停原因标签频次</span>'
            '<span class="panel-meta">平台标签≠已核催化</span></div>'
            f'{_render_bars_html(tags, unit="次")}'
        )
    if sc.get("pool_note"):
        left_parts.append(
            f'<div class="fact-caveat" style="margin-top:8px">{render_inline(str(sc["pool_note"]))}</div>'
        )

    # Right: Ladder + anomalies
    ladder_rows = []
    numeric_tiers = []
    for k, v in ladder.items():
        if str(k).isdigit():
            numeric_tiers.append((int(k), v))
    for tier_num, stocks in sorted(numeric_tiers, key=lambda x: x[0], reverse=True):
        if isinstance(stocks, list):
            pills = []
            for st in stocks:
                if isinstance(st, dict):
                    note = f'<small>{_esc(st.get("note"))}</small>' if st.get("note") else ""
                    pills.append(f'<span class="stock-pill"><b>{_esc(st.get("name"))}</b>{note}</span>')
                else:
                    pills.append(f'<span class="stock-pill"><b>{_esc(st)}</b></span>')
            ladder_rows.append(
                f'<div class="ladder-row"><div class="ladder-tier">{tier_num}板 ({len(stocks)})</div>'
                f'<div class="stock-pills">{"".join(pills)}</div></div>'
            )
        elif isinstance(stocks, (int, str)):
            ladder_rows.append(
                f'<div class="ladder-row"><div class="ladder-tier">{tier_num}板</div>'
                f'<div class="stock-pills"><span class="stock-pill">{_esc(stocks)}</span></div></div>'
            )
    if ladder.get("1_count") is not None or ladder.get("1_samples"):
        s1_pills = []
        for st in ladder.get("1_samples") or []:
            if isinstance(st, dict):
                note = f'<small>{_esc(st.get("note"))}</small>' if st.get("note") else ""
                s1_pills.append(f'<span class="stock-pill"><b>{_esc(st.get("name"))}</b>{note}</span>')
            else:
                s1_pills.append(f'<span class="stock-pill"><b>{_esc(st)}</b></span>')
        cnt1 = ladder.get("1_count")
        if cnt1 is not None:
            rem = max(0, int(cnt1) - len(s1_pills))
            extra_lbl = (
                f"及其他 {rem} 只首板" if s1_pills and rem > 0 else f"涨停池首板共 {cnt1} 只（含 ST）"
            )
            s1_pills.append(f'<span class="stock-pill" style="color:var(--text-muted)">{extra_lbl}</span>')
        tier_lbl = f"首板 ({cnt1})" if cnt1 is not None else "首板"
        ladder_rows.append(
            f'<div class="ladder-row"><div class="ladder-tier t1">{tier_lbl}</div>'
            f'<div class="stock-pills">{"".join(s1_pills)}</div></div>'
        )

    right_parts = []
    if ladder_rows:
        promo_meta = _esc(ladder.get("promotion_note") or ladder.get("prev_note") or "带日期天梯口径")
        right_parts.append(
            f'<div class="sub-title"><span>连板天梯</span><span class="panel-meta">{promo_meta}</span></div>'
            f'<div class="ladder">{"".join(ladder_rows)}</div>'
        )
    if ladder.get("diff_note"):
        right_parts.append(
            f'<div class="fact-caveat" style="margin-top:8px">{render_inline(str(ladder["diff_note"]))}</div>'
        )
    for an in anomalies:
        if isinstance(an, dict):
            stock = _esc(an.get("stock") or "口径警示")
            right_parts.append(
                f'<div class="alert-box" style="margin-top:10px"><strong>{stock}：</strong>'
                f'{render_inline(str(an.get("note") or ""))}</div>'
            )
        else:
            right_parts.append(f'<div class="alert-box" style="margin-top:10px">{render_inline(str(an))}</div>')
    if h.get("limit_down_note"):
        right_parts.append(
            f'<div class="fact-caveat" style="margin-top:8px">{render_inline(str(h["limit_down_note"]))}</div>'
        )

    top_grid = ""
    if left_parts and right_parts:
        top_grid = (
            f'<div class="grid-2 chart-only">'
            f'<div class="sub-panel">{"".join(left_parts)}</div>'
            f'<div class="sub-panel">{"".join(right_parts)}</div></div>'
        )
    elif left_parts or right_parts:
        top_grid = f'<div class="sub-panel chart-only">{"".join(left_parts)}{"".join(right_parts)}</div>'

    # Sector directions table (optional, great for 2026-12-21 style)
    dir_html = ""
    if directions:
        trs = "".join(
            f'<tr><td><b>{_esc(d.get("direction") or d.get("name"))}</b></td>'
            f'<td>{render_inline(str(d.get("fact") or ""))}</td>'
            f'<td>{render_inline(str(d.get("judgment") or ""))}</td></tr>'
            for d in directions
        )
        dir_html = (
            '<div class="sub-panel fact-only">'
            '<div class="sub-title"><span>热点方向核验与失效条件</span>'
            '<span class="panel-meta">先看消息，再看盘面</span></div>'
            '<div class="table-wrap"><table class="data-table">'
            '<thead><tr><th>方向</th><th>已知事实 / 核验状态</th><th>盘前阶段研判与失效条件</th></tr></thead>'
            f"<tbody>{trs}</tbody></table></div></div>"
        )

    # Company events filterable panel
    events_html = ""
    if events:
        counts = {"buyback_order": 0, "risk_clarify": 0, "industry_dividend": 0}
        lis = []
        for ev in events:
            cat = normalize_category(ev.get("category"))
            counts[cat] = counts.get(cat, 0) + 1
            tag_lbl = ev.get("tag") or {
                "buyback_order": "回购/订单",
                "risk_clarify": "风险/澄清",
                "industry_dividend": "产业/分红",
            }[cat]
            tag_cls = {
                "buyback_order": "b-up",
                "risk_clarify": "b-down",
                "industry_dividend": "b-hithink",
            }[cat]
            src_link = (
                _safe_link(str(ev.get("source_name") or "来源"), ev.get("source_url"))
                if ev.get("source_url")
                else (_esc(ev.get("source_name")) if ev.get("source_name") else "")
            )
            tb = _tier_badge(ev.get("source_tier")) if ev.get("source_tier") else ""
            lis.append(
                f'<li class="fact-item" data-ev-cat="{cat}">'
                f'<div class="fact-head"><span class="badge {tag_cls}">{_esc(tag_lbl)}</span>'
                f'<span class="fact-title">{_esc(ev.get("company") or "")}</span>{tb}'
                f'<span style="font-size:12px">{src_link}</span></div>'
                f'<div class="fact-text num">{render_inline(str(ev.get("summary") or ""))}</div></li>'
            )

        filter_btns = [
            f'<button type="button" class="filter-btn active" aria-pressed="true" data-event-filter="all">全部 ({len(events)})</button>'
        ]
        for cat_key, cat_lbl in CATEGORY_META:
            filter_btns.append(
                f'<button type="button" class="filter-btn" aria-pressed="false" data-event-filter="{cat_key}">'
                f'{cat_lbl} ({counts[cat_key]})</button>'
            )

        x_block = (
            f'<div class="fact-caveat" style="margin-top:8px"><span class="badge b-unverified">待证线索</span> {render_inline(x_clues)}</div>'
            if x_clues
            else ""
        )
        events_html = (
            '<div class="sub-panel fact-only">'
            f'<div class="sub-title"><span>公司事件与公告摘要（{len(events)}条）</span>'
            f'<div class="tabs" role="group" aria-label="公司事件筛选">{"".join(filter_btns)}</div></div>'
            f'<ul class="fact-list" id="company-events-list">{"".join(lis)}</ul>{x_block}</div>'
        )
    elif x_clues:
        events_html = (
            f'<div class="fact-caveat fact-only"><span class="badge b-unverified">待证线索</span> {render_inline(x_clues)}</div>'
        )

    judge_html = (
        '<div class="judgment-box">'
        '<div class="block-label-row"><span class="block-tag tag-judge">第5节研判</span></div>'
        f"<p>{render_inline(judgment)}</p></div>"
        if judgment
        else ""
    )

    body_content = top_grid + dir_html + events_html + judge_html
    if not body_content.strip():
        body_content = '<div class="empty-state">暂无热点、涨停梯队或公司事件数据</div>'

    return f"""<section class="panel" id="sec-5">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">5. 热点、涨停梯队与公司事件</h2>
      <span class="badge b-hithink">{_esc(h.get("source_label") or "同花顺特色数据")}</span>
    </div>
    <span class="panel-meta">{_esc(h.get("as_of_note") or "历史池与天梯交叉核对")}</span>
  </div>
  <div class="panel-body">
    {body_content}
  </div>
</section>"""


def _render_sec6_json(data: dict[str, Any]) -> str:
    p = data.get("portfolio") or {}
    holdings = p.get("holdings") or []
    cleared = p.get("cleared") or []
    intel_cards = p.get("intel_cards") or []
    ts = p.get("trades_summary") or {}
    recon_gap = p.get("reconciliation_gap") or ""
    judgment = p.get("judgment") or ""

    run_id = p.get("run_id")
    snap_dt = p.get("snapshot_date") or "—"
    recon = p.get("reconciliation") or ""
    run_badge = (
        f'<span class="badge b-ledger">portfolio-sync run {run_id} · {_esc(snap_dt)}</span>'
        if run_id is not None
        else f'<span class="badge b-ledger">portfolio-sync · {_esc(snap_dt)}</span>'
    )
    recon_badge = (
        f'<span class="badge b-verified">reconciliation={_esc(recon)}</span>' if recon else ""
    )

    # Weight distribution bar (only when weight values exist)
    has_weights = any(isinstance(h.get("weight"), (int, float)) for h in holdings)
    weight_html = ""
    if has_weights:
        top3 = sum(
            h.get("weight") for h in sorted(holdings, key=lambda x: x.get("weight") or 0, reverse=True)[:3]
            if isinstance(h.get("weight"), (int, float))
        )
        segs = []
        legends = []
        for idx, h in enumerate(holdings):
            w = h.get("weight") or 0
            c_cls = f"p-c{idx % 6}"
            nm = _esc(h.get("name") or h.get("code") or "")
            segs.append(f'<div class="stack-seg {c_cls}" style="width:{w:.1f}%" title="{nm} {w:.1f}%"></div>')
            legends.append(f'<span><i class="legend-dot {c_cls}"></i>{nm} {w:.1f}%</span>')
        mv_meta = ""
        if p.get("total_mv") is not None:
            cost_part = f' · 成本 <span class="sensitive">¥{_fmt_num(p.get("total_cost"))}</span>' if p.get("total_cost") is not None else ""
            pnl_part = ""
            if p.get("total_cost") and p.get("total_mv") is not None:
                diff = p["total_mv"] - p["total_cost"]
                diff_pct = (diff / p["total_cost"]) * 100.0
                d_cls = _move_cls(diff)
                pnl_part = (
                    f' · 账面 <span class="{d_cls}">{_fmt_pct(diff_pct)} '
                    f'(<span class="sensitive">{"+" if diff > 0 else ""}¥{_fmt_num(diff)}</span>)</span>'
                )
            mv_meta = f'<span class="num" style="font-size:12.5px;font-weight:600">快照市值 <span class="sensitive">¥{_fmt_num(p.get("total_mv"))}</span>{cost_part}{pnl_part}</span>'
        weight_html = (
            '<div class="sub-panel chart-only">'
            f'<div class="sub-title"><span>组合权重分布（前三大集中度 {top3:.1f}%）</span>{mv_meta}</div>'
            f'<div class="stack-bar" role="img" aria-label="持仓权重分布">{"".join(segs)}</div>'
            f'<div style="display:flex;flex-wrap:wrap;gap:10px 16px;margin-top:8px;font-size:12px;color:var(--text-secondary)" class="num">'
            f'{"".join(legends)}</div></div>'
        )

    # Holdings table: adaptive full-ledger vs privacy-safe exposure table
    table_html = ""
    if holdings:
        full_ledger = any(h.get("qty") is not None or h.get("mv") is not None for h in holdings)
        if full_ledger:
            rows_html = []
            for h in holdings:
                cost = h.get("cost")
                price = h.get("price")
                pnl_pct = ((price - cost) / cost * 100.0) if (isinstance(cost, (int, float)) and cost and isinstance(price, (int, float))) else None
                pnl_cls = _move_cls(pnl_pct)
                act = str(h.get("action") or "持仓")
                act_cls = "b-ledger" if ("新进" in act or "加仓" in act) else ("b-media" if "减仓" in act else "b-flat")
                rows_html.append(
                    f'<tr>'
                    f'<td><code>{_esc(h.get("code"))}</code> <b>{_esc(h.get("name"))}</b></td>'
                    f'<td><span class="badge {act_cls}">{_esc(act)}</span></td>'
                    f'<td class="r sensitive">{_fmt_int(h.get("qty"))}</td>'
                    f'<td class="r">{_fmt_num(cost, 3)}</td>'
                    f'<td class="r">{_fmt_num(price, 2)}</td>'
                    f'<td class="r {pnl_cls}">{_fmt_pct(pnl_pct)}</td>'
                    f'<td class="r">{_pct_badge(h.get("day_pct"))}</td>'
                    f'<td class="r">{_fmt_num(h.get("day_amt_yi")) + "亿" if h.get("day_amt_yi") is not None else "—"}</td>'
                    f'<td class="r sensitive">{_fmt_num(h.get("mv"))}</td>'
                    f'<td class="r"><b>{_fmt_pct(h.get("weight"), 1, signed=False)}</b></td></tr>'
                )
            cleared_txt = ""
            if cleared:
                c_names = "、".join(
                    f'{_esc(c.get("name"))} {c.get("prev_qty")}→0' if c.get("prev_qty") else _esc(c.get("name"))
                    for c in cleared
                )
                cleared_txt = f"（另有 {c_names} 已清仓）"
            ts_txt = ""
            if ts.get("count") is not None:
                ts_txt = (
                    f'成交{ts["count"]}笔：买 <span class="sensitive">{_fmt_num(ts.get("buy"))}</span> · '
                    f'卖 <span class="sensitive">{_fmt_num(ts.get("sell"))}</span> · '
                    f'净额 <span class="sensitive">{_fmt_num(ts.get("net"))}元</span>'
                )
            tfoot = (
                f'<tfoot><tr><td colspan="2">合计{cleared_txt}</td>'
                f'<td colspan="6" class="num" style="font-weight:500;color:var(--text-secondary)">{ts_txt}</td>'
                f'<td class="r sensitive">{_fmt_num(p.get("total_mv"))}</td>'
                f'<td class="r">100%</td></tr></tfoot>'
                if p.get("total_mv") is not None or ts_txt
                else ""
            )
            table_html = (
                '<div class="table-wrap chart-only"><table class="data-table sticky-first nowrap-cells">'
                '<thead><tr><th>代码 / 名称</th><th>调仓动作</th><th class="r">数量</th>'
                '<th class="r">成本(元)</th><th class="r">快照价(元)</th><th class="r">账面盈亏</th>'
                '<th class="r">前日涨跌</th><th class="r">日成交额</th><th class="r">市值(元)</th>'
                '<th class="r">占比</th></tr></thead>'
                f'<tbody>{"".join(rows_html)}</tbody>{tfoot}</table></div>'
            )
        else:
            # Privacy-first exposure mode (e.g., 2026-12-21: no qty/cost/mv disclosed)
            rows_html = []
            for h in holdings:
                price_disp = f'{_fmt_num(h.get("price"))} 元' if h.get("price") is not None else "—"
                ev_txt = render_inline(str(h.get("evidence") or h.get("intel") or "—"))
                watch_txt = render_inline(str(h.get("watch") or "—"))
                rows_html.append(
                    f'<tr>'
                    f'<td style="white-space:nowrap"><code>{_esc(h.get("code"))}</code> <b>{_esc(h.get("name"))}</b></td>'
                    f'<td class="r">{price_disp} / {_pct_badge(h.get("day_pct"))}</td>'
                    f"<td>{ev_txt}</td><td>{watch_txt}</td></tr>"
                )
            table_html = (
                '<div class="table-wrap chart-only"><table class="data-table sticky-first">'
                '<thead><tr><th>标的</th><th class="r">前日收盘 / 涨跌</th><th>公司证据</th><th>今日观察（研判）</th></tr></thead>'
                f'<tbody>{"".join(rows_html)}</tbody></table></div>'
            )
    else:
        table_html = '<div class="empty-state chart-only">当前无持仓明细或未同步有效本地快照</div>'

    # Intel cards (from explicit intel_cards or per-holding intel field in full-ledger mode)
    cards_src = list(intel_cards)
    if not cards_src and holdings and any(h.get("intel") for h in holdings) and any(h.get("qty") is not None for h in holdings):
        for h in holdings:
            if h.get("intel"):
                cards_src.append({"name": h.get("name"), "text": h.get("intel")})
    intel_html = ""
    if cards_src:
        ic_divs = []
        for c in cards_src:
            b = (
                f'<span class="badge {_esc(c.get("badge_cls") or "b-media")}">{_esc(c["badge"])}</span>'
                if c.get("badge")
                else ""
            )
            ic_divs.append(
                f'<div class="fact-item"><div class="fact-head">'
                f'<span class="fact-title">{_esc(c.get("name") or "")}</span>{b}</div>'
                f'<div class="fact-text num">{render_inline(str(c.get("text") or ""))}</div></div>'
            )
        intel_html = f'<div class="grid-3 fact-only">{"".join(ic_divs)}</div>'

    gap_html = ""
    if recon_gap:
        gap_html = (
            '<details class="drawer detail-only">'
            '<summary>账本元数据与发布对账缺口</summary>'
            f'<div class="drawer-body">{render_inline(recon_gap)}</div></details>'
        )

    judge_html = (
        '<div class="judgment-box">'
        '<div class="block-label-row"><span class="block-tag tag-judge">第6节研判</span></div>'
        f"<p>{render_inline(judgment)}</p></div>"
        if judgment
        else ""
    )

    privacy_note = (
        f'<div class="fact-caveat fact-only">{render_inline(str(p["privacy_note"]))}</div>'
        if p.get("privacy_note")
        else ""
    )

    return f"""<section class="panel" id="sec-6">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">6. 持仓快照与组合暴露</h2>
      {run_badge}{recon_badge}
    </div>
    <span class="panel-meta">{_esc(p.get("sync_note") or "账本同步快照 · 非实时撮合价")}</span>
  </div>
  <div class="panel-body">
    {privacy_note}
    {weight_html}
    {table_html}
    {intel_html}
    {gap_html}
    {judge_html}
  </div>
</section>"""


def _render_sec7_json(data: dict[str, Any]) -> str:
    wc = data.get("watchlist_calendar") or {}
    conditions = wc.get("conditions") or []
    calendar = wc.get("calendar") or []

    cond_html = ""
    if conditions:
        cards = []
        for idx, c in enumerate(conditions, start=1):
            parts = [
                f'<div class="watch-head"><span class="watch-title">{_esc(c.get("title") or f"观察项 {idx:02d}")}</span>'
                f'<span class="watch-idx">{idx:02d}</span></div>'
            ]
            if c.get("baseline"):
                parts.append(
                    f'<div class="watch-row num"><b>基线：</b>{render_inline(str(c["baseline"]))}</div>'
                )
            if c.get("trigger"):
                parts.append(
                    f'<div class="watch-trigger num"><b>验证阈值：</b>{render_inline(str(c["trigger"]))}</div>'
                )
            if c.get("boundary"):
                parts.append(
                    f'<div class="watch-row"><b>风险边界：</b>{render_inline(str(c["boundary"]))}</div>'
                )
            cards.append(f'<div class="watch-card">{"".join(parts)}</div>')
        cond_html = (
            '<div><div class="block-label-row">'
            f'<span class="block-tag tag-judge">研判｜条件观察（{len(conditions)}项）</span>'
            '<span class="panel-meta">每项拆分基线、验证阈值与风险边界</span></div>'
            f'<div class="grid-3">{"".join(cards)}</div></div>'
        )

    cal_html = ""
    if calendar:
        tl_items = []
        for item in calendar:
            t_lbl = str(item.get("time") or "")
            reg = str(item.get("region") or "")
            head = f"{t_lbl} · {reg}" if (t_lbl and reg) else (t_lbl or reg or "日程")
            tb = _tier_badge(item.get("source_tier")) if item.get("source_tier") else ""
            tl_items.append(
                f'<div class="tl-item"><div class="tl-time">{_esc(head)}</div>'
                f'<div class="tl-desc num">{render_inline(str(item.get("event") or ""))} {tb}</div></div>'
            )
        cal_html = (
            '<div class="fact-only"><div class="block-label-row">'
            '<span class="block-tag tag-fact">事实｜今日日程与近期事件</span>'
            f'<span class="panel-meta">{_esc(wc.get("calendar_note") or "按北京时间标注，另注除外")}</span></div>'
            f'<div class="timeline">{"".join(tl_items)}</div></div>'
        )

    body = cond_html + cal_html
    if not body:
        body = '<div class="empty-state">暂无观察条件与日程记录</div>'

    return f"""<section class="panel" id="sec-7">
  <div class="panel-head">
    <div class="panel-title-wrap">
      <h2 class="panel-title">7. 今日观察条件、日历与风险边界</h2>
      <span class="badge b-hithink">{len(conditions)} 项触发阈值 + {len(calendar)} 项日程</span>
    </div>
    <span class="panel-meta">阈值仅作观察条件，非买卖指令</span>
  </div>
  <div class="panel-body">
    {body}
  </div>
</section>"""


def _render_audit_drawers_json(data: dict[str, Any], *, public_safe: bool = False) -> str:
    meta = data.get("meta") or {}
    cc = meta.get("chatgpt_consistency")
    gaps = data.get("audit_gaps") or []
    if public_safe:
        gaps = [g for g in gaps if not scan_text_static(str(g))]

    cc_drawer_html = ""
    if isinstance(cc, dict) and cc:
        status = str(cc.get("status") or "unavailable")
        status_badge_map = {
            "matched": ("b-verified", "已比对一致"),
            "partial": ("b-media", "部分差异 · 详见正文"),
            "unavailable": ("b-media", "未提取正文 · 无法比对"),
            "stale": ("b-media", "会话非当日 · 不可核"),
            "converged": ("b-verified", "已收敛至早盘"),
        }
        b_cls, b_lbl = status_badge_map.get(status, ("b-media", cc.get("badge_label") or status))
        cc_summary = cc.get("summary") or "未提供 ChatGPT 简报一致性比对记录。"
        if public_safe and scan_text_static(str(cc_summary)):
            cc_summary = "公网脱敏版本已隐藏私有账本审计说明。"
        cc_drawer_html = f"""  <details class="drawer">
    <summary>
      <span>ChatGPT 简报与本地底稿一致性检查 <span class="badge {b_cls}" style="margin-left:6px">{_esc(cc.get("badge_label") or b_lbl)}</span></span>
    </summary>
    <div class="drawer-body">{render_inline(str(cc_summary))}</div>
  </details>
"""

    gap_lis = "".join(f"<li>{render_inline(str(g))}</li>" for g in gaps)
    gap_body = f"<ul>{gap_lis}</ul>" if gap_lis else "<p>无执行缺口记录。</p>"
    gap_count = len(gaps) if public_safe else meta.get("audit_gap_count")
    if gap_count is None:
        gap_count = len(gaps)

    footer_stamp = (
        f'<div class="footer-stamp">{_esc(meta["footer_note"])}</div>'
        if meta.get("footer_note")
        else ""
    )

    return f"""<section id="sec-audit" style="display:flex;flex-direction:column;gap:10px">
{cc_drawer_html}  <details class="drawer">
    <summary>
      <span>来源与执行缺口 <span class="badge b-flat" style="margin-left:6px">{gap_count} 项审计记录</span></span>
    </summary>
    <div class="drawer-body">{gap_body}</div>
  </details>
  {footer_stamp}
</section>"""


def render_from_json(
    data: dict[str, Any],
    *,
    md_doc: ParsedDocument | None = None,
    public_safe: bool = False,
) -> str:
    """Render full structured single-file HTML from validated Sidecar JSON."""
    if public_safe:
        data = {k: v for k, v in data.items() if k not in ("portfolio", "holdings")}
    meta = data.get("meta") or {}
    trade_date = str(meta.get("trade_date") or (md_doc.frontmatter.get("trade_date") if md_doc else "") or "未知日期")
    as_of = meta.get("as_of") or (md_doc.frontmatter.get("as_of") if md_doc else "")
    as_of_short = _extract_as_of_short(as_of)
    is_trading_day = meta.get("is_trading_day", True)
    market_status = str(meta.get("market_status") or ("A股未开盘" if is_trading_day else "A股休市"))
    title = str(meta.get("title") or "A股早盘财经汇总与盘前研判").split("｜")[0].strip()
    page_title = f"{title}｜{trade_date}"

    gaps = data.get("audit_gaps") or []
    if public_safe:
        gaps = [g for g in gaps if not scan_text_static(str(g))]
        gap_count = len(gaps)
    else:
        gap_count = meta.get("audit_gap_count") if meta.get("audit_gap_count") is not None else len(gaps)

    nav_items = [
        ("#sec-1", "1. 盘前结论"),
        ("#sec-2", "2. A股结构"),
        ("#sec-3", "3. 隔夜外围"),
        ("#sec-4", "4. 政策宏观"),
        ("#sec-5", "5. 热点梯队"),
    ]
    if not public_safe:
        nav_items.append(("#sec-6", "6. 持仓暴露"))
    nav_items.extend(
        [
            ("#sec-7", "7. 今日观察"),
            ("#sec-audit", f"审计与缺口 ({gap_count})"),
        ]
    )
    topbar = _build_topbar(
        title=title,
        trade_date=trade_date,
        as_of_short=as_of_short,
        is_trading_day=is_trading_day,
        market_status=market_status,
        nav_items=nav_items,
        public_safe=public_safe,
    )

    notice_txt = meta.get("notice")
    if not notice_txt and md_doc and md_doc.lead_quotes:
        notice_txt = " ".join(md_doc.lead_quotes)
    if not notice_txt:
        notice_txt = (
            f"数据截点：{trade_date} {as_of_short or ''}；"
            + ("A股尚未开盘。" if is_trading_day else "今日A股休市。")
            + "事实与研判分开，阈值仅作观察条件，不构成投资建议。"
        )
    notice_html = _build_notice_bar(
        render_inline(str(notice_txt), colorize_moves=False),
        public_safe=public_safe,
    )

    section_parts = [
        notice_html,
        _render_sec1_json(data, public_safe=public_safe),
        _render_sec2_json(data),
        _render_sec3_json(data),
        _render_sec4_json(data),
        _render_sec5_json(data),
    ]
    if not public_safe:
        section_parts.append(_render_sec6_json(data))
    section_parts.extend(
        [
            _render_sec7_json(data),
            _render_audit_drawers_json(data, public_safe=public_safe),
        ]
    )
    sections_html = "\n".join(section_parts)
    return _wrap_document(
        page_title=page_title,
        topbar_html=topbar,
        body_html=sections_html,
        render_track="sidecar-json",
        public_safe=public_safe,
    )


# ==============================================================================
# Track B: Pure Markdown Fallback Renderer (Section 5.2)
# ==============================================================================

def _short_nav_label(sec: ParsedSection) -> str:
    short_map = {
        1: "1. 盘前结论",
        2: "2. A股结构",
        3: "3. 隔夜外围",
        4: "4. 政策宏观",
        5: "5. 热点梯队",
        6: "6. 持仓暴露",
        7: "7. 今日观察",
    }
    if sec.section_num in short_map:
        return short_map[sec.section_num]
    return sec.heading[:12]


def _count_gap_bullets(section: ParsedSection) -> int:
    cnt = sum(1 for ln in section.raw_lines if re.match(r"^\s*[-*]\s+", ln))
    if cnt:
        return cnt
    return sum(1 for ln in section.raw_lines if ln.strip())


_PUBLIC_UNSAFE_SECTION_HEADING_RE = re.compile(
    r"(?:^|\s)(?:6|六)[\.、\s:：\-].*(?:持仓|账本|账户|组合|暴露|portfolio)"
    r"|\bsec-6\b|\bportfolio-sync\b|\bsensitive\b",
    re.IGNORECASE,
)
_SENSITIVE_BLOCK_START_RE = re.compile(
    r"""<\s*(div|section|aside|table|tr|p|span)\b[^>]*class\s*=\s*["'][^"']*\bsensitive\b""",
    re.IGNORECASE,
)
_SENSITIVE_LINE_MARKER_RE = re.compile(
    r"""\bsensitive\b\s*(?:block|section|区块|标记)|<!--\s*sensitive\b""",
    re.IGNORECASE,
)


def _is_public_unsafe_section(sec: ParsedSection) -> bool:
    if sec.section_num == 6:
        return True
    return bool(_PUBLIC_UNSAFE_SECTION_HEADING_RE.search(sec.heading or ""))


def _sanitize_section_lines_for_public(sec: ParsedSection) -> ParsedSection:
    cleaned: list[str] = []
    skip_until_tag: str | None = None
    skip_until_blank = False
    for line in sec.raw_lines:
        stripped = line.strip()
        if skip_until_tag:
            if re.search(rf"</\s*{re.escape(skip_until_tag)}\s*>", line, re.IGNORECASE):
                skip_until_tag = None
            continue
        if skip_until_blank:
            if not stripped:
                skip_until_blank = False
            continue
        m_block = _SENSITIVE_BLOCK_START_RE.search(line)
        if m_block:
            tag = m_block.group(1)
            if not re.search(rf"</\s*{re.escape(tag)}\s*>", line, re.IGNORECASE):
                skip_until_tag = tag
            continue
        if _SENSITIVE_LINE_MARKER_RE.search(line):
            skip_until_blank = True
            continue
        if scan_text_static(line):
            continue
        cleaned.append(line)
    return ParsedSection(
        heading=sec.heading,
        level=sec.level,
        section_num=sec.section_num,
        kind=sec.kind,
        raw_lines=cleaned,
    )


def render_from_markdown(md_text: str, *, public_safe: bool = False) -> str:
    """Render self-contained HTML directly from pre_market.md (fallback track)."""
    doc = parse_document(md_text)
    fm = doc.frontmatter
    trade_date = str(fm.get("trade_date") or "")
    if not trade_date:
        m_dt = re.search(r"(20\d{2}-\d{2}-\d{2})", doc.title + " " + " ".join(doc.lead_quotes))
        trade_date = m_dt.group(1) if m_dt else "未标注日期"
    as_of_short = _extract_as_of_short(str(fm.get("as_of") or ""))
    if not as_of_short:
        m_t = re.search(r"(\d{2}:\d{2})(?::\d{2})?", " ".join(doc.lead_quotes))
        as_of_short = f"{m_t.group(1)} CST" if m_t else ""

    lead_joined = " ".join(doc.lead_quotes)
    if public_safe and scan_text_static(lead_joined):
        lead_joined = ""
    if "is_trading_day" in fm:
        is_trading_day = bool(fm["is_trading_day"])
    else:
        is_trading_day = "休市" not in lead_joined

    market_status = "A股未开盘" if is_trading_day else "A股休市"
    base_title = doc.title.split("｜")[0].strip() or "A股早盘财经汇总与盘前研判"
    page_title = f"{base_title}｜{trade_date}"

    main_sections: list[ParsedSection] = []
    audit_sections: list[ParsedSection] = []
    for sec in doc.sections:
        if public_safe and _is_public_unsafe_section(sec):
            continue
        effective_sec = _sanitize_section_lines_for_public(sec) if public_safe else sec
        if effective_sec.kind in ("consistency", "gaps"):
            audit_sections.append(effective_sec)
        else:
            main_sections.append(effective_sec)

    nav_items: list[tuple[str, str]] = []
    for idx, sec in enumerate(main_sections, start=1):
        sec_id = f"sec-{sec.section_num}" if sec.section_num else f"sec-extra-{idx}"
        nav_items.append((f"#{sec_id}", _short_nav_label(sec)))

    total_gaps = sum(_count_gap_bullets(s) for s in audit_sections if s.kind == "gaps")
    if audit_sections:
        gap_lbl = f"审计与缺口 ({total_gaps})" if total_gaps else "审计与缺口"
        nav_items.append(("#sec-audit", gap_lbl))

    topbar = _build_topbar(
        title=base_title,
        trade_date=trade_date,
        as_of_short=as_of_short,
        is_trading_day=is_trading_day,
        market_status=market_status,
        nav_items=nav_items,
        public_safe=public_safe,
    )

    notice_content = (
        render_inline(lead_joined, colorize_moves=False)
        if lead_joined
        else f"Markdown 兜底渲染模式 · 数据日期 {_esc(trade_date)} · 事实与研判分离，仅供参考。"
    )
    body_blocks: list[str] = [_build_notice_bar(notice_content, public_safe=public_safe)]

    for idx, sec in enumerate(main_sections, start=1):
        sec_id = f"sec-{sec.section_num}" if sec.section_num else f"sec-extra-{idx}"
        joined_sec = "\n".join(sec.raw_lines)
        badges = detect_source_badges(joined_sec)
        if public_safe:
            badges = [(c, l) for c, l in badges if c != "b-ledger"]
        badge_html = "".join(f'<span class="badge {c}">{l}</span>' for c, l in badges)
        if sec.section_num == 1 and not badge_html:
            badge_html = '<span class="badge b-hithink">30秒决策区</span>'
        inner_html = render_section_markdown_blocks(sec)
        if public_safe:
            inner_html = re.sub(r'<span class="badge b-ledger">[^<]*</span>', "", inner_html)
        if not inner_html.strip():
            inner_html = '<div class="empty-state">本节暂无内容</div>'
        body_blocks.append(
            f'<section class="panel" id="{sec_id}">'
            f'<div class="panel-head"><div class="panel-title-wrap">'
            f'<h2 class="panel-title">{render_inline(sec.heading, colorize_moves=False)}</h2>'
            f"{badge_html}</div>"
            f'<span class="panel-meta">Markdown 同源降级视图</span></div>'
            f'<div class="panel-body">{inner_html}</div></section>'
        )

    if audit_sections:
        drawers = []
        for asec in audit_sections:
            raw_txt = "\n".join(asec.raw_lines)
            if asec.kind == "consistency":
                if "不可核" in raw_txt or "未提取" in raw_txt or "无法" in raw_txt:
                    pill = '<span class="badge b-media" style="margin-left:6px">当日不可核 / 未提取</span>'
                else:
                    pill = '<span class="badge b-verified" style="margin-left:6px">已核查</span>'
                body_inner = render_section_markdown_blocks(asec)
            else:
                cnt = _count_gap_bullets(asec)
                pill = f'<span class="badge b-flat" style="margin-left:6px">{cnt} 项记录</span>'
                bullet_lines = [
                    re.sub(r"^\s*[-*]\s+", "", ln).strip()
                    for ln in asec.raw_lines
                    if re.match(r"^\s*[-*]\s+", ln)
                ]
                if bullet_lines:
                    body_inner = (
                        "<ul>"
                        + "".join(f"<li>{render_inline(b)}</li>" for b in bullet_lines)
                        + "</ul>"
                    )
                else:
                    body_inner = render_section_markdown_blocks(asec)
            drawers.append(
                '<details class="drawer">'
                f'<summary><span>{_esc(asec.heading)} {pill}</span></summary>'
                f'<div class="drawer-body">{body_inner}</div></details>'
            )
        footer_html = (
            "".join(f'<div class="footer-stamp">{_esc(n)}</div>' for n in doc.footer_notes)
            if doc.footer_notes
            else ""
        )
        body_blocks.append(
            '<section id="sec-audit" style="display:flex;flex-direction:column;gap:10px">'
            f'{"".join(drawers)}{footer_html}</section>'
        )
    elif doc.footer_notes:
        body_blocks.append(
            "".join(f'<div class="footer-stamp">{_esc(n)}</div>' for n in doc.footer_notes)
        )

    return _wrap_document(
        page_title=page_title,
        topbar_html=topbar,
        body_html="\n".join(body_blocks),
        render_track="markdown-fallback",
        public_safe=public_safe,
    )


# ==============================================================================
# Built-in Anti-Nonsense Self-Check & Dual-Track Orchestrator
# ==============================================================================

EXTERNAL_ASSET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("external stylesheet <link>", re.compile(r"<link[^>]+href=['\"]https?://", re.I)),
    ("external <script src>", re.compile(r"<script[^>]+src=['\"]", re.I)),
    ("external <img src>", re.compile(r"<img[^>]+src=['\"]https?://", re.I)),
    ("CSS @import", re.compile(r"@import\s+url\(", re.I)),
    ("external font/CDN", re.compile(r"fonts\.googleapis\.com|cdn\.jsdelivr\.net|unpkg\.com", re.I)),
]

UNPARSED_MD_LINK_RE = re.compile(r"\[[^\]]*(?:\[[^\]]*\][^\]]*)*\]\(https?://[^)\s]+\)")
EMPTY_FACT_TEXT_RE = re.compile(r'<div class="fact-text[^"]*">\s*</div>')
EMPTY_KPI_NAME_RE = re.compile(r'<span class="kpi-name">\s*</span>')
EMPTY_CAVEAT_ALERT_RE = re.compile(r"<strong>口径警示：</strong>\s*</div>")
INDEX_TABLE_TBODY_RE = re.compile(
    r"主要指数收盘表现.*?<tbody>(.*?)</tbody>",
    flags=re.S,
)
TR_RE = re.compile(r"<tr>(.*?)</tr>", flags=re.S)
TD_RE = re.compile(r"<td\b[^>]*>(.*?)</td>", flags=re.S)
TAG_STRIP_RE = re.compile(r"<[^>]+>")


def audit_rendered_html(html_text: str, *, public_safe: bool = False) -> list[str]:
    """Run hard sanity checks on generated HTML; return list of violations."""
    issues: list[str] = []
    for name, pat in EXTERNAL_ASSET_PATTERNS:
        if pat.search(html_text):
            issues.append(f"检测到外部静态资源依赖: {name}")
    # Strip <script> blocks before scanning for unparsed Markdown links
    no_script = re.sub(r"<script\b[^>]*>.*?</script>", "", html_text, flags=re.S | re.I)
    m_link = UNPARSED_MD_LINK_RE.search(no_script)
    if m_link:
        issues.append(f"存在未解析的 Markdown 链接: {m_link.group(0)[:80]}")
    if EMPTY_FACT_TEXT_RE.search(no_script):
        issues.append("检测到空 .fact-text 区块（疑似 Sidecar JSON 字段键漂移）")
    if EMPTY_KPI_NAME_RE.search(no_script):
        issues.append("检测到空 .kpi-name 标签（疑似 KPI 使用了 label 而非 name）")
    if EMPTY_CAVEAT_ALERT_RE.search(no_script):
        issues.append("检测到空 `口径警示：` 提示框（疑似 anomalies 缺少 stock/note）")
    if 'content="sidecar-json"' in html_text and 'class="pill pill-closed"' not in html_text:
        m_idx = INDEX_TABLE_TBODY_RE.search(no_script)
        if m_idx:
            trs = TR_RE.findall(m_idx.group(1))
            if trs:
                all_dash = True
                for tr in trs:
                    tds = [
                        TAG_STRIP_RE.sub("", td).strip()
                        for td in TD_RE.findall(tr)
                    ]
                    # cols: [name, close, pct, (optional amount_yi)]
                    if len(tds) >= 3 and (tds[1] != "—" or tds[2] != "—"):
                        all_dash = False
                        break
                if all_dash:
                    issues.append("主要指数表所有行的点位与涨跌均为 `—`（疑似使用 last/change_pct 漂移键）")
    required_tokens = (
        (':root[data-theme="dark"]', "pre_market_theme", 'data-view="full"')
        if public_safe
        else (':root[data-theme="dark"]', "pre_market_theme", 'data-privacy="off"', 'data-view="full"')
    )
    for required_token in required_tokens:
        if required_token not in html_text:
            issues.append(f"缺失必要主题/交互标记: {required_token}")
    if public_safe:
        for finding in scan_text_static(html_text):
            issues.append(
                f"公网隐私闸门命中: [{finding.layer}] rule={finding.rule} (L{finding.line})"
            )
    return issues


def render_pre_market(
    *,
    md_path: Path | None = None,
    data_path: Path | None = None,
    mode: str = "auto",
    public_safe: bool = False,
) -> tuple[str, str, list[str]]:
    """Orchestrate dual-track rendering.

    Args:
        md_path: Path to `pre_market.md`.
        data_path: Optional path to `pre_market_data.json`. In `auto` mode, if
            omitted and `md_path` is provided, automatically checks sibling
            `pre_market_data.json`.
        mode: `"auto"` | `"json"` | `"markdown"`.
        public_safe: When True, physically strip all private portfolio/ledger
            content, section 6, privacy toggles, and sensitive markers.

    Returns:
        (html_output, track_used, warnings)
    """
    warnings: list[str] = []
    md_text = md_path.read_text(encoding="utf-8") if md_path and md_path.exists() else None
    md_doc = parse_document(md_text) if md_text is not None else None

    effective_data_path = data_path
    if effective_data_path is None and mode == "auto" and md_path is not None:
        sibling = md_path.parent / "pre_market_data.json"
        if sibling.exists():
            effective_data_path = sibling

    if mode in ("auto", "json") and effective_data_path is not None and effective_data_path.exists():
        raw_obj = json.loads(effective_data_path.read_text(encoding="utf-8"))
        ok, errs = validate_pre_market_data(raw_obj)
        if ok:
            return (
                render_from_json(raw_obj, md_doc=md_doc, public_safe=public_safe),
                "sidecar-json",
                warnings,
            )
        if mode == "json":
            raise ValueError("Sidecar JSON 校验失败:\n- " + "\n- ".join(errs))
        warnings.append("Sidecar JSON 校验未通过，自动降级为纯 Markdown 渲染: " + "; ".join(errs))
    elif mode == "json":
        raise FileNotFoundError(f"未找到 Sidecar JSON 文件: {effective_data_path}")

    if md_text is None:
        raise FileNotFoundError(f"未找到可用的 Markdown 底稿: {md_path}")

    return render_from_markdown(md_text, public_safe=public_safe), "markdown-fallback", warnings


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="A股每日早盘财经汇总双轨单文件 HTML 渲染器（Sidecar JSON + Markdown 兜底）"
    )
    parser.add_argument("--md", type=Path, help="pre_market.md 底稿路径")
    parser.add_argument("--data", type=Path, help="pre_market_data.json Sidecar 路径（可选）")
    parser.add_argument("--out", type=Path, help="输出 HTML 路径（默认同目录 pre_market.html）")
    parser.add_argument(
        "--mode",
        choices=("auto", "json", "markdown"),
        default="auto",
        help="渲染轨道：auto（有合法 JSON 走 JSON，否则降级 Markdown）/ json / markdown",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="仅校验 --data 指定的 Sidecar JSON Schema，不输出 HTML",
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="渲染后执行零外链、无残留链接、双主题与交互标记（及 --public-safe 隐私闸门）硬红灯检查",
    )
    parser.add_argument(
        "--public-safe",
        action="store_true",
        help="源码级物理脱敏：移除持仓 KPI、第 6 节、#sec-6 导航、privacyBtn 及敏感标记；发布到 share.orca.dev 公网分享页时必须开启",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)

    if args.validate_only:
        if not args.data or not args.data.exists():
            print(json.dumps({"ok": False, "errors": [f"文件不存在: {args.data}"]}, ensure_ascii=False, indent=2))
            return 1
        obj = json.loads(args.data.read_text(encoding="utf-8"))
        ok, errs = validate_pre_market_data(obj)
        print(json.dumps({"ok": ok, "errors": errs, "path": str(args.data)}, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    try:
        rendered, track, warnings = render_pre_market(
            md_path=args.md,
            data_path=args.data,
            mode=args.mode,
            public_safe=args.public_safe,
        )
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        print(f"❌ 渲染失败: {exc}", file=sys.stderr)
        return 1

    for w in warnings:
        print(f"⚠️ {w}", file=sys.stderr)

    if args.self_check:
        issues = audit_rendered_html(rendered, public_safe=args.public_safe)
        if issues:
            print("❌ 自检红灯未通过:\n- " + "\n- ".join(issues), file=sys.stderr)
            return 2

    out_path = args.out
    if out_path is None:
        base_dir = (args.md.parent if args.md else args.data.parent)  # type: ignore[union-attr]
        out_path = base_dir / "pre_market.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(
        f"✅ 已生成 {out_path} (track={track}, public_safe={args.public_safe}, "
        f"bytes={len(rendered.encode('utf-8'))})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
