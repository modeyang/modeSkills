#!/usr/bin/env python3
"""Zero-dependency Markdown parser tailored for A-share pre-market briefings.

Fixes legacy rendering defects:
1. Parses Markdown links whose link text contains nested square brackets, e.g.:
   `[公开市场业务交易公告[2026]第243号](https://www.pbc.gov.cn/...)`
   as well as URLs with balanced parentheses.
2. Preserves ordered lists (`1. ...`, `2. ...`) as discrete items and parses
   Section 7 observation conditions into structured watch cards instead of
   flattening them into a single `<p>`.
3. Separates Fact (`事实`) vs Judgment (`研判`) blocks, extracts 5-tier source
   credibility badges, and splits Audit/Consistency & Gap sections for native
   `<details>` drawers.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any

SAFE_URL_SCHEMES = ("http://", "https://", "mailto:")

# A-share red-up / green-down pattern applied only to plain text spans
PCT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9/._-])((?:涨|跌)?[+-]?\d+(?:\.\d+)?%)"
)
ZH_MOVE_RE = re.compile(r"(?<![A-Za-z0-9])(涨\d+(?:\.\d+)?%|跌\d+(?:\.\d+)?%)")

# Source credibility badge mapping (5 canonical tiers)
SOURCE_TIER_RULES: list[tuple[str, str, str]] = [
    ("已核原文", "b-verified", "已核原文"),
    ("已核国家统计局原文", "b-verified", "已核原文"),
    ("已核央行原文", "b-verified", "已核原文"),
    ("已核官网原文", "b-verified", "已核原文"),
    ("同花顺快照", "b-hithink", "同花顺快照"),
    ("同花顺指数快照", "b-hithink", "同花顺快照"),
    ("同花顺特色数据", "b-hithink", "同花顺快照"),
    ("同花顺历史日线", "b-hithink", "同花顺快照"),
    ("账本快照", "b-ledger", "账本快照"),
    ("portfolio-sync", "b-ledger", "账本快照"),
    ("媒体转述", "b-media", "媒体转述(未核)"),
    ("媒体转引", "b-media", "媒体转述(未核)"),
    ("媒体转载", "b-media", "媒体转述(未核)"),
    ("摘录及媒体转述", "b-media", "媒体转述(未核)"),
    ("未核原文", "b-media", "媒体转述(未核)"),
    ("待证线索", "b-unverified", "待证线索"),
    ("待核", "b-unverified", "待证线索"),
    ("unverified", "b-unverified", "待证线索"),
]


@dataclass
class ParsedSection:
    """One top-level or audit section extracted from pre_market.md."""

    heading: str
    level: int
    section_num: int | None
    kind: str  # "main" | "consistency" | "gaps" | "other"
    raw_lines: list[str] = field(default_factory=list)


@dataclass
class ParsedDocument:
    """Structured representation of a pre_market.md file."""

    frontmatter: dict[str, Any]
    title: str
    lead_quotes: list[str]
    sections: list[ParsedSection]
    footer_notes: list[str]


def is_safe_url(url: str) -> bool:
    """Allow only safe external/mailto URLs."""
    u = url.strip().lower()
    return any(u.startswith(scheme) for scheme in SAFE_URL_SCHEMES)


def parse_frontmatter(md_text: str) -> tuple[dict[str, Any], str]:
    """Extract lightweight YAML frontmatter without PyYAML dependency."""
    text = md_text.lstrip("\ufeff")
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, text

    lines = text.splitlines()
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text

    fm: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key:
            fm.setdefault(current_list_key, []).append(stripped[2:].strip().strip('"').strip("'"))
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+)\s*:\s*(.*)$", raw)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if not val:
            fm[key] = []
            current_list_key = key
        else:
            current_list_key = None
            if val.startswith("[") and val.endswith("]"):
                items = [x.strip().strip('"').strip("'") for x in val[1:-1].split(",") if x.strip()]
                fm[key] = items
            elif val.lower() in ("true", "false"):
                fm[key] = val.lower() == "true"
            else:
                fm[key] = val.strip('"').strip("'")

    body = "\n".join(lines[end_idx + 1 :])
    return fm, body


def _find_matching_bracket(text: str, start: int) -> int:
    """Given text[start] == '[', find the matching ']' supporting nested brackets."""
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _find_matching_paren(text: str, start: int) -> int:
    """Given text[start] == '(', find the matching ')' supporting balanced parens."""
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        elif ch in ("\n", "\r"):
            return -1
        i += 1
    return -1


def _colorize_plain_text(escaped_text: str, colorize_moves: bool = True) -> str:
    """Colorize A-share percentage moves (+red / -green) in already-escaped text."""
    if not colorize_moves:
        return escaped_text

    def repl(match: re.Match[str]) -> str:
        tok = match.group(1)
        if tok.startswith("+") or tok.startswith("涨"):
            return f'<span class="up num">{tok}</span>'
        if tok.startswith("-") or tok.startswith("跌"):
            return f'<span class="down num">{tok}</span>'
        return tok

    return PCT_TOKEN_RE.sub(repl, escaped_text)


def render_inline(text: str, *, colorize_moves: bool = True) -> str:
    """Render inline Markdown to safe HTML with nested-bracket link support.

    Supports:
    - Inline code: `` `...` ``
    - Links with nested brackets: `[公开市场业务交易公告[2026]第243号](https://...)`
    - Bold: `**...**`
    - Italic: `*...*`
    - A-share red-up / green-down percentage coloring in plain text
    """
    if not text:
        return ""

    out: list[str] = []
    i = 0
    n = len(text)
    plain_buf: list[str] = []

    def flush_plain() -> None:
        if not plain_buf:
            return
        chunk = "".join(plain_buf)
        plain_buf.clear()
        out.append(_colorize_plain_text(html.escape(chunk), colorize_moves=colorize_moves))

    while i < n:
        ch = text[i]

        # 1. Inline code `...`
        if ch == "`":
            end = text.find("`", i + 1)
            if end != -1:
                flush_plain()
                out.append(f"<code>{html.escape(text[i + 1 : end])}</code>")
                i = end + 1
                continue

        # 2. Markdown link [label with [nested] brackets](url)
        if ch == "[":
            close_br = _find_matching_bracket(text, i)
            if close_br != -1 and close_br + 1 < n and text[close_br + 1] == "(":
                close_par = _find_matching_paren(text, close_br + 1)
                if close_par != -1:
                    label_raw = text[i + 1 : close_br]
                    url_raw = text[close_br + 2 : close_par].strip()
                    # Strip optional title after whitespace in Markdown link
                    url_clean = url_raw.split()[0].strip("<>") if url_raw else ""
                    if is_safe_url(url_clean):
                        flush_plain()
                        label_html = render_inline(label_raw, colorize_moves=False)
                        out.append(
                            f'<a href="{html.escape(url_clean, quote=True)}" '
                            f'target="_blank" rel="noopener noreferrer">{label_html}</a>'
                        )
                        i = close_par + 1
                        continue

        # 3. Bold **...**
        if ch == "*" and i + 1 < n and text[i + 1] == "*":
            end = text.find("**", i + 2)
            if end != -1 and end > i + 2:
                flush_plain()
                inner = render_inline(text[i + 2 : end], colorize_moves=colorize_moves)
                out.append(f"<strong>{inner}</strong>")
                i = end + 2
                continue

        # 4. Italic *...* (avoid matching *ST stock names like *ST宝馨)
        if ch == "*" and (i + 1 < n and text[i + 1] not in (" ", "\t", "*")):
            # Do not treat A-share *ST prefix as italic
            if not text[i : i + 3].upper().startswith("*ST"):
                end = text.find("*", i + 1)
                if end != -1 and end > i + 1 and text[end - 1] != " ":
                    flush_plain()
                    inner = render_inline(text[i + 1 : end], colorize_moves=colorize_moves)
                    out.append(f"<em>{inner}</em>")
                    i = end + 1
                    continue

        plain_buf.append(ch)
        i += 1

    flush_plain()
    return "".join(out)


def detect_source_badges(text: str) -> list[tuple[str, str]]:
    """Detect up to 2 distinct canonical credibility badges from text."""
    found: list[tuple[str, str]] = []
    seen_labels: set[str] = set()
    lower = text.lower()
    for needle, css_cls, label in SOURCE_TIER_RULES:
        if needle.lower() in lower and label not in seen_labels:
            found.append((css_cls, label))
            seen_labels.add(label)
            if len(found) >= 2:
                break
    return found


def _classify_heading(heading: str) -> tuple[int | None, str]:
    """Classify a heading into main numbered section (1-7), consistency, gaps, or other."""
    compact = re.sub(r"\s+", "", heading)
    m = re.match(r"^(\d+)[\.、\s]", heading.strip())
    if m:
        num = int(m.group(1))
        if 1 <= num <= 7:
            return num, "main"
    if "一致性检查" in compact or "chatgpt简报" in compact.lower():
        return None, "consistency"
    if "来源与执行缺口" in compact or "执行缺口" in compact:
        return None, "gaps"
    return None, "other"


def parse_document(md_text: str) -> ParsedDocument:
    """Parse pre_market.md into frontmatter, title, lead quotes, and sections."""
    fm, body = parse_frontmatter(md_text)
    lines = body.splitlines()

    title = str(fm.get("title") or "A股早盘财经汇总与盘前研判").strip()
    lead_quotes: list[str] = []
    sections: list[ParsedSection] = []
    footer_notes: list[str] = []

    current: ParsedSection | None = None
    in_preamble = True

    for line in lines:
        stripped = line.strip()

        # Top-level H1
        if stripped.startswith("# ") and not stripped.startswith("## "):
            title = stripped[2:].strip()
            continue

        # H2 or audit H3 headings
        m_h = re.match(r"^(#{2,3})\s+(.*)$", stripped)
        if m_h:
            level = len(m_h.group(1))
            heading = m_h.group(2).strip()
            sec_num, kind = _classify_heading(heading)
            # Treat H2 always as a section boundary; treat H3 as section boundary if it's audit/consistency/gaps
            if level == 2 or kind in ("consistency", "gaps"):
                in_preamble = False
                current = ParsedSection(
                    heading=heading,
                    level=level,
                    section_num=sec_num,
                    kind=kind,
                    raw_lines=[],
                )
                sections.append(current)
                continue

        if in_preamble:
            if stripped.startswith(">"):
                lead_quotes.append(stripped.lstrip(">").strip())
            elif stripped and stripped != "---":
                lead_quotes.append(stripped)
        else:
            assert current is not None
            # Trailing EGM audit stamp line (keep as footer note rather than swallowing into gaps)
            if stripped.startswith("已过 EGM 盲审") and current.kind == "gaps":
                footer_notes.append(stripped)
                continue
            current.raw_lines.append(line)

    return ParsedDocument(
        frontmatter=fm,
        title=title,
        lead_quotes=lead_quotes,
        sections=sections,
        footer_notes=footer_notes,
    )


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(re.match(r"^:?-{2,}:?$", c) for c in cells)


def _split_table_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    # Split on unescaped pipe
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


def _parse_alignments(sep_line: str) -> list[str]:
    cells = _split_table_row(sep_line)
    aligns: list[str] = []
    for c in cells:
        if c.endswith(":") and not c.startswith(":"):
            aligns.append("r")
        elif c.startswith(":") and c.endswith(":"):
            aligns.append("c")
        else:
            aligns.append("l")
    return aligns


def parse_watch_condition_text(text: str, idx: int) -> dict[str, str]:
    """Split a Section 7 numbered condition into title, baseline, trigger, boundary."""
    clean = text.strip()
    title = f"观察条件 {idx:02d}"
    rest = clean

    m_title = re.match(r"^(?:\*\*)?([^：:]{2,20})(?:\*\*)?[：:]\s*(.+)$", clean)
    if m_title:
        title = m_title.group(1).strip()
        rest = m_title.group(2).strip()

    # Split into sentences by Chinese semicolon/period to locate baseline / trigger / boundary
    sentences = [s.strip() for s in re.split(r"(?<=[。；;])", rest) if s.strip()]
    baseline_parts: list[str] = []
    trigger_parts: list[str] = []
    boundary_parts: list[str] = []

    for s in sentences:
        if any(k in s for k in ("若", "如果", "观察", "重点", "关注", "触发", "超过", "低于", "维持", "高于")):
            if any(k in s for k in ("不预判", "不得", "不等于", "不与", "不把", "确认是", "风险边界", "仅作", "不是")):
                boundary_parts.append(s)
            else:
                trigger_parts.append(s)
        elif any(k in s for k in ("不预判", "不得", "不等于", "不与", "不把", "风险边界", "不能", "不是", "仅对照", "实时池日期")):
            boundary_parts.append(s)
        elif not trigger_parts and not boundary_parts:
            baseline_parts.append(s)
        else:
            boundary_parts.append(s)

    if not trigger_parts and baseline_parts:
        # If everything landed in baseline, promote to trigger so the card highlights it
        trigger_parts = baseline_parts
        baseline_parts = []

    return {
        "title": title,
        "baseline": "".join(baseline_parts).strip(),
        "trigger": "".join(trigger_parts).strip() or rest,
        "boundary": "".join(boundary_parts).strip(),
    }


def _render_table(
    headers: list[str],
    aligns: list[str],
    rows: list[list[str]],
    *,
    sticky_first: bool = False,
    sensitive_cols: set[int] | None = None,
) -> str:
    """Render a GFM table into styled responsive HTML."""
    sensitive_cols = sensitive_cols or set()
    tbl_cls = "data-table sticky-first" if sticky_first else "data-table"
    ths = []
    for i, h in enumerate(headers):
        cls_attr = ' class="r"' if (i < len(aligns) and aligns[i] == "r") else ""
        ths.append(f"<th{cls_attr}>{render_inline(h, colorize_moves=False)}</th>")

    trs = []
    for row in rows:
        tds = []
        for i in range(len(headers)):
            cell = row[i] if i < len(row) else ""
            classes: list[str] = []
            if i < len(aligns) and aligns[i] == "r":
                classes.append("r")
            if i in sensitive_cols:
                classes.append("sensitive")
            cls_attr = f' class="{" ".join(classes)}"' if classes else ""
            tds.append(f"<td{cls_attr}>{render_inline(cell, colorize_moves=True)}</td>")
        trs.append("<tr>" + "".join(tds) + "</tr>")

    return (
        '<div class="table-wrap chart-only">'
        f'<table class="{tbl_cls}"><thead><tr>{"".join(ths)}</tr></thead>'
        f'<tbody>{"".join(trs)}</tbody></table></div>'
    )


def _detect_sensitive_columns(headers: list[str]) -> set[int]:
    """Identify portfolio quantity/amount columns that should blur under privacy toggle."""
    cols: set[int] = set()
    keywords = ("数量", "股数", "市值", "金额", "盈亏额", "持仓额")
    for idx, h in enumerate(headers):
        if any(k in h for k in keywords) and "占比" not in h and "涨跌" not in h:
            cols.add(idx)
    return cols


def _render_watch_cards_from_items(items: list[dict[str, str]]) -> str:
    """Render observation condition dicts into the 3-column card grid."""
    cards: list[str] = []
    for idx, item in enumerate(items, start=1):
        title = html.escape(item.get("title") or f"观察条件 {idx:02d}")
        baseline = item.get("baseline") or ""
        trigger = item.get("trigger") or ""
        boundary = item.get("boundary") or ""
        parts = [
            f'<div class="watch-head"><span class="watch-title">{title}</span>'
            f'<span class="watch-idx">{idx:02d}</span></div>'
        ]
        if baseline:
            parts.append(
                f'<div class="watch-row num"><b>基线：</b>{render_inline(baseline)}</div>'
            )
        if trigger:
            parts.append(
                f'<div class="watch-trigger num"><b>验证与触发：</b>{render_inline(trigger)}</div>'
            )
        if boundary:
            parts.append(
                f'<div class="watch-row"><b>风险边界：</b>{render_inline(boundary)}</div>'
            )
        cards.append(f'<div class="watch-card">{"".join(parts)}</div>')
    return (
        '<div class="watch-section">'
        '<div class="block-label-row">'
        f'<span class="block-tag tag-judge">研判｜条件观察（{len(items)}项）</span>'
        '<span class="panel-meta">每项拆分基线、验证阈值与风险边界</span>'
        '</div>'
        f'<div class="grid-3">{"".join(cards)}</div>'
        '</div>'
    )


def _render_watch_cards_from_table(headers: list[str], rows: list[list[str]]) -> str:
    """Convert a Section 7 schedule/condition table (e.g. 2026-12-21) into cards."""
    cards: list[str] = []
    for idx, row in enumerate(rows, start=1):
        c0 = row[0] if len(row) > 0 else ""
        c1 = row[1] if len(row) > 1 else ""
        c2 = row[2] if len(row) > 2 else ""
        extra = "；".join(row[3:]) if len(row) > 3 else ""
        title = c1 or c0 or f"观察项 {idx:02d}"
        parts = [
            f'<div class="watch-head"><span class="watch-title">{render_inline(title, colorize_moves=False)}</span>'
            f'<span class="watch-idx">{idx:02d}</span></div>'
        ]
        if c0 and c1:
            parts.append(
                f'<div class="watch-row num"><b>{html.escape(headers[0] if headers else "时间")}：</b>'
                f'{render_inline(c0, colorize_moves=False)}</div>'
            )
        if c2:
            label = headers[2] if len(headers) > 2 else "判断变更条件"
            parts.append(
                f'<div class="watch-trigger num"><b>{html.escape(label)}：</b>{render_inline(c2)}</div>'
            )
        if extra:
            parts.append(f'<div class="watch-row">{render_inline(extra)}</div>')
        cards.append(f'<div class="watch-card">{"".join(parts)}</div>')

    return (
        '<div class="watch-section">'
        '<div class="block-label-row">'
        f'<span class="block-tag tag-judge">今日观察条件与日程（{len(rows)}项）</span>'
        '<span class="panel-meta">阈值仅作观察条件，非交易指令</span>'
        '</div>'
        f'<div class="grid-3">{"".join(cards)}</div>'
        '</div>'
    )


def render_section_markdown_blocks(section: ParsedSection) -> str:
    """Render all Markdown blocks inside one section for fallback HTML mode."""
    lines = section.raw_lines
    n = len(lines)
    i = 0
    html_parts: list[str] = []
    is_sec6 = section.section_num == 6
    is_sec7 = section.section_num == 7

    while i < n:
        raw = lines[i]
        s = raw.strip()

        if not s or s == "---":
            i += 1
            continue

        # Sub-heading ###
        if s.startswith("### "):
            html_parts.append(f'<h3 class="sub-heading">{render_inline(s[4:].strip(), colorize_moves=False)}</h3>')
            i += 1
            continue

        # Table block
        if "|" in s and i + 1 < n and _is_table_sep(lines[i + 1]):
            headers = _split_table_row(s)
            aligns = _parse_alignments(lines[i + 1])
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_split_table_row(lines[i]))
                i += 1
            if is_sec7 and rows:
                html_parts.append(_render_watch_cards_from_table(headers, rows))
            else:
                sens = _detect_sensitive_columns(headers) if is_sec6 else set()
                html_parts.append(
                    _render_table(
                        headers,
                        aligns,
                        rows,
                        sticky_first=is_sec6,
                        sensitive_cols=sens,
                    )
                )
            continue

        # Ordered list block (1. ... 2. ...) -> fix single-paragraph flattening bug!
        if re.match(r"^\d+\.\s+", s):
            ol_items: list[str] = []
            while i < n:
                cur = lines[i].strip()
                m_ol = re.match(r"^\d+\.\s+(.*)$", cur)
                if m_ol:
                    ol_items.append(m_ol.group(1).strip())
                    i += 1
                elif cur and not cur.startswith(("#", "-", "*", ">", "|")) and ol_items:
                    # Continuation line of previous ordered item
                    ol_items[-1] += " " + cur
                    i += 1
                else:
                    break

            if is_sec7:
                parsed_cards = [
                    parse_watch_condition_text(item, idx)
                    for idx, item in enumerate(ol_items, start=1)
                ]
                html_parts.append(_render_watch_cards_from_items(parsed_cards))
            else:
                lis = "".join(
                    f'<li class="fact-item"><div class="fact-text num">{render_inline(it)}</div></li>'
                    for it in ol_items
                )
                html_parts.append(f'<ol class="watch-list fact-only">{lis}</ol>')
            continue

        # Unordered list block (- ... / * ..., supporting nested indented sub-items)
        if re.match(r"^[-*]\s+", s):
            ul_entries: list[tuple[str, list[str]]] = []
            while i < n:
                raw_li = lines[i]
                cur = raw_li.strip()
                if not cur:
                    i += 1
                    break
                indent = len(raw_li) - len(raw_li.lstrip(" "))
                m_ul = re.match(r"^[-*]\s+(.*)$", cur)
                if m_ul:
                    if indent >= 2 and ul_entries:
                        ul_entries[-1][1].append(m_ul.group(1).strip())
                    else:
                        ul_entries.append((m_ul.group(1).strip(), []))
                    i += 1
                elif indent >= 2 and ul_entries:
                    ul_entries[-1][0] += " " + cur
                    i += 1
                else:
                    break

            # Separate judgment list items (e.g. `- **研判｜...**` in 2026-12-21 Sec 1) from fact items
            fact_lis: list[str] = []
            judge_blocks: list[str] = []
            for main_txt, sub_items in ul_entries:
                is_judge_li = bool(re.match(r"^\*\*研判", main_txt))
                if is_judge_li:
                    body = re.sub(r"^\*\*研判[｜|：:]?\s*", "**", main_txt)
                    if body.startswith("****"):
                        body = body[4:].strip()
                    judge_blocks.append(
                        '<div class="judgment-box">'
                        '<div class="block-label-row"><span class="block-tag tag-judge">研判</span></div>'
                        f"<p>{render_inline(body)}</p></div>"
                    )
                    continue

                badges = detect_source_badges(main_txt)
                badge_html = "".join(
                    f'<span class="badge {cls}">{lbl}</span>' for cls, lbl in badges
                )
                sub_html = ""
                if sub_items:
                    sub_lis = "".join(
                        f'<li class="sub-fact-item">{render_inline(si)}</li>'
                        for si in sub_items
                    )
                    sub_html = f'<ul class="sub-fact-list">{sub_lis}</ul>'
                head_html = f'<div class="fact-head">{badge_html}</div>' if badge_html else ""
                fact_lis.append(
                    f'<li class="fact-item">{head_html}'
                    f'<div class="fact-text num">{render_inline(main_txt)}</div>{sub_html}</li>'
                )

            # Emit judgment first in Section 1 so conclusion sits at top, matching spec!
            if section.section_num == 1 and judge_blocks:
                html_parts.extend(judge_blocks)
            if fact_lis:
                list_cls = "fact-list detail-only" if section.section_num == 1 else "fact-list fact-only"
                html_parts.append(f'<ul class="{list_cls}">{"".join(fact_lis)}</ul>')
            if section.section_num != 1 and judge_blocks:
                html_parts.extend(judge_blocks)
            continue

        # Blockquote
        if s.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            html_parts.append(
                f'<div class="alert-box fact-only">{render_inline(" ".join(q_lines))}</div>'
            )
            continue

        # Standalone label / paragraph
        para_lines = [s]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt == "---"
                or nxt.startswith(("#", ">"))
                or re.match(r"^[-*]\s+", nxt)
                or re.match(r"^\d+\.\s+", nxt)
                or ("|" in nxt and i + 1 < n and _is_table_sep(lines[i + 1]))
            ):
                break
            para_lines.append(nxt)
            i += 1

        para = " ".join(para_lines)

        # Standalone **事实** or **事实｜...** label
        m_fact_hdr = re.match(r"^\*\*事实(?:[｜|：:]\s*(.*?))?\*\*[：:]?\s*(.*)$", para)
        if m_fact_hdr:
            sub_meta = (m_fact_hdr.group(1) or "").strip()
            rest_txt = (m_fact_hdr.group(2) or "").strip()
            badges = detect_source_badges(para)
            badge_html = "".join(
                f'<span class="badge {cls}">{lbl}</span>' for cls, lbl in badges
            )
            if not rest_txt:
                meta_span = (
                    f'<span class="panel-meta">{render_inline(sub_meta, colorize_moves=False)}</span>'
                    if sub_meta
                    else ""
                )
                html_parts.append(
                    '<div class="block-label-row fact-only">'
                    f'<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">'
                    f'<span class="block-tag tag-fact">事实</span>{badge_html}</div>'
                    f"{meta_span}</div>"
                )
            else:
                title_part = f"<strong>{render_inline(sub_meta)}</strong> " if sub_meta else ""
                html_parts.append(
                    '<div class="fact-block fact-only">'
                    f'<div class="fact-head"><span class="block-tag tag-fact">事实</span>{badge_html}</div>'
                    f'<div class="fact-text num">{title_part}{render_inline(rest_txt)}</div>'
                    "</div>"
                )
            continue

        # **研判** / **研判｜...**
        m_judge = re.match(r"^\*\*研判(?:[｜|：:]\s*(.*?))?\*\*[：:]?\s*(.*)$", para)
        if m_judge:
            sub_lbl = (m_judge.group(1) or "").strip()
            rest_txt = (m_judge.group(2) or "").strip()
            if not rest_txt and sub_lbl == "条件观察":
                # Header before Section 7 ordered list; cards themselves carry the tag
                continue
            tag_text = f"研判｜{sub_lbl}" if sub_lbl else (
                f"第{section.section_num}节研判" if section.section_num else "研判"
            )
            body_html = render_inline(rest_txt) if rest_txt else ""
            if body_html:
                html_parts.append(
                    '<div class="judgment-box">'
                    f'<div class="block-label-row"><span class="block-tag tag-judge">{html.escape(tag_text)}</span></div>'
                    f"<p>{body_html}</p></div>"
                )
            else:
                html_parts.append(
                    '<div class="block-label-row">'
                    f'<span class="block-tag tag-judge">{html.escape(tag_text)}</span></div>'
                )
            continue

        # **待核｜...** or **对账缺口｜...** -> amber alert box
        m_warn = re.match(r"^\*\*(待核|对账缺口|风险提示)(?:[｜|：:]\s*(.*?))?\*\*[：:]?\s*(.*)$", para)
        if m_warn:
            kind_lbl = m_warn.group(1)
            mid_txt = (m_warn.group(2) or "").strip()
            tail_txt = (m_warn.group(3) or "").strip()
            combined = f"{mid_txt} {tail_txt}".strip()
            badge_cls = "b-unverified" if kind_lbl == "待核" else "b-media"
            html_parts.append(
                '<div class="alert-box fact-only">'
                f'<span class="badge {badge_cls}" style="margin-right:6px">{html.escape(kind_lbl)}</span>'
                f"{render_inline(combined)}</div>"
            )
            continue

        # Generic paragraph
        html_parts.append(f'<p class="body-para fact-only num">{render_inline(para)}</p>')

    return "\n".join(html_parts)
