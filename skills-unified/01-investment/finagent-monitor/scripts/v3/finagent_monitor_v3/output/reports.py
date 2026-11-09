from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..analysis.content import PURPOSE_LABELS, fallback_content, safe_source_url


def _objective_score(item: dict[str, Any]) -> float:
    return float(item.get("objective_impact_score", item.get("score", 0.0)) or 0.0)


def _portfolio_score(item: dict[str, Any]) -> float:
    return float(item.get("portfolio_exposure_score", item.get("portfolio_relevance_score", 0.0)) or 0.0)


def _tweet_url(item: dict[str, Any]) -> str:
    username = item.get("author_username", "")
    post_id = item.get("source_post_id", "")
    if username and post_id:
        return f"https://twitter.com/{username}/status/{post_id}"
    return ""


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _first_link_title(item: dict[str, Any]) -> str:
    metas = item.get("link_meta")
    if not isinstance(metas, list):
        return ""
    for meta in metas:
        if isinstance(meta, dict) and meta.get("title"):
            return str(meta["title"])
    return ""


def _first_link_summary(item: dict[str, Any]) -> str:
    metas = item.get("link_meta")
    if not isinstance(metas, list):
        return ""
    for meta in metas:
        if isinstance(meta, dict):
            summary = str(meta.get("summary") or meta.get("content_excerpt") or "").strip()
            if summary:
                return summary[:180]
    return ""


def _first_ocr_snippet(item: dict[str, Any]) -> str:
    ocr_items = item.get("image_ocr")
    if not isinstance(ocr_items, list):
        return ""
    for ocr in ocr_items:
        if isinstance(ocr, dict):
            txt = str(ocr.get("text") or "").strip()
            if txt:
                return txt[:160]
    return ""


def _first_video_transcript(item: dict[str, Any]) -> str:
    videos = item.get("video_meta")
    if not isinstance(videos, list):
        return ""
    for meta in videos:
        if isinstance(meta, dict):
            txt = str(meta.get("transcript_excerpt") or "").strip()
            if txt:
                return txt[:180]
    return ""


def _action_suggestion(item: dict[str, Any]) -> str:
    value = str(item.get("action_recommendation") or "").strip()
    if value:
        return value
    return "观察：保留在客观跟踪列表，等待下一条证据"


def _content_genre(item: dict[str, Any]) -> str:
    genre = str(item.get("content_genre") or "").strip().lower()
    if genre in {"flash", "news", "essay"}:
        return genre
    evidence = item.get("evidence")
    if isinstance(evidence, dict):
        g = str(evidence.get("content_genre") or "").strip().lower()
        if g in {"flash", "news", "essay"}:
            return g
    longform = item.get("longform")
    if isinstance(longform, dict) and longform.get("body"):
        return "essay"
    return "flash"


def _report_ref(item: dict[str, Any]) -> str:
    return str(item.get("report_ref") or item.get("event_key") or "事件")


def _report_status(item: dict[str, Any]) -> str:
    return str(item.get("report_status") or "盘中信号")


def _items_by_genre(signal_items: list[dict[str, Any]], genre: str, limit: int = 12) -> list[dict[str, Any]]:
    ranked = [item for item in signal_items if _content_genre(item) == genre]
    ranked.sort(
        key=lambda item: (
            _objective_score(item),
            float(item.get("confidence", 0.0) or 0.0),
        ),
        reverse=True,
    )
    return ranked[:limit]


def _content_lines(item: dict[str, Any]) -> list[str]:
    assessment = item.get("content_assessment") or fallback_content(str(item.get("text") or ""))
    summary = str(assessment.get("summary") or "").replace("\n", " ")
    summary = summary.replace("<", "&lt;").replace(">", "&gt;").replace("[", "\\[").replace("]", "\\]")
    label = "作者观点摘要" if assessment.get("summary_kind") == "synthesized" else "原文摘录·待分析"
    source = str(assessment.get("source_url") or _tweet_url(item))
    refs = f" · [原文](<{source}>)" if safe_source_url(source) else ""
    entities = assessment.get("entities") or item.get("impact_tickers") or item.get("impact_sectors") or []
    lines = [f"- **{label}**：{summary or '正文缺失'}{refs}",
             f"  @{item.get('author_username', 'unknown')} · {item.get('created_at') or '时间未知'} · {PURPOSE_LABELS.get(assessment.get('purpose'), '用途待审')} · 未核验 · 相关对象：{', '.join(str(v) for v in entities[:5]) or '未识别'}"]
    if assessment.get("purpose") == "research":
        lines.append(f"  研究日期：{assessment.get('report_date') or '未识别'} · 研究资格：{assessment.get('gate') or 'pending'}（不等于完整入库）")
    return lines


def _render_content_sections(lines: list[str], signal_items: list[dict[str, Any]]) -> None:
    latest = sorted((item for item in signal_items if
                     (item.get("content_assessment") or fallback_content(str(item.get("text") or ""))).get("purpose") != "noise"),
                    key=lambda item: str(item.get("created_at") or ""), reverse=True)
    for title, purposes in (("最新情报要点", None), ("公司/产业研究", {"research"}),
                            ("市场观点与分歧", {"market_view"})):
        lines.extend([f"## {title}", ""])
        selected = [item for item in latest if purposes is None or
                    (item.get("content_assessment") or fallback_content(str(item.get("text") or ""))).get("purpose") in purposes]
        if not selected:
            lines.append("当前报告范围内暂无相关内容。")
        seen: set[str] = set()
        for item in selected[:12]:
            key = str(item.get("source_post_id") or item.get("text") or "")
            if key in seen:
                continue
            seen.add(key)
            lines.extend(_content_lines(item))
        if purposes == {"market_view"}:
            lines.append("以上为原作者观点，保留不同判断；转载数量不代表独立证据或市场共识。")
        lines.append("")


def _render_genre_sections(lines: list[str], signal_items: list[dict[str, Any]]) -> None:
    _render_content_sections(lines, signal_items)
    flash_items = _items_by_genre(signal_items, "flash", limit=12)
    news_items = _items_by_genre(signal_items, "news", limit=10)
    essay_items = _items_by_genre(signal_items, "essay", limit=8)

    lines.extend(["## 及时消息 (flash)", ""])
    if not flash_items:
        lines.append("暂无短时效消息。")
    else:
        for idx, item in enumerate(flash_items, 1):
            lines.append(
                f"- [{_report_ref(item)}] {_report_status(item)} | 客观分 {_objective_score(item)} | "
                f"@{item.get('author_username', 'unknown')}"
            )
    lines.append("")

    lines.extend(["## 新闻 (news)", ""])
    if not news_items:
        lines.append("暂无外链新闻摘要。")
    else:
        for idx, item in enumerate(news_items, 1):
            lines.append(
                f"- [{_report_ref(item)}] {_report_status(item)} | 客观分 {_objective_score(item)} | "
                f"@{item.get('author_username', 'unknown')}"
            )
    lines.append("")

    lines.extend(["## 小作文 (essay)", ""])
    if not essay_items:
        lines.append("暂无长帖/线程/X Article 小作文。")
    else:
        for idx, item in enumerate(essay_items, 1):
            longform = item.get("longform") if isinstance(item.get("longform"), dict) else {}
            essay_kind = longform.get("essay_kind") or (item.get("genre_info") or {}).get("essay_kind") or "essay"
            thread_count = longform.get("thread_count") or 0
            lines.append(
                f"- [{_report_ref(item)}] {_report_status(item)} | 客观分 {_objective_score(item)} | {essay_kind} | "
                f"@{item.get('author_username', 'unknown')} | thread={thread_count}"
            )
    lines.append("")


def _objective_items(signal_items: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    ranked = [item for item in signal_items if _objective_score(item) > 0]
    ranked.sort(
        key=lambda item: (
            _objective_score(item),
            float(item.get("confidence", 0.0) or 0.0),
        ),
        reverse=True,
    )
    return ranked[:limit]


def _portfolio_overlay_items(signal_items: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    ranked = [item for item in signal_items if _portfolio_score(item) > 0]
    ranked.sort(
        key=lambda item: (
            _portfolio_score(item),
            _objective_score(item),
        ),
        reverse=True,
    )
    return ranked[:limit]


def _aggregate_labels(signal_items: list[dict[str, Any]], key: str, limit: int = 8) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    for item in signal_items:
        values = item.get(key) or []
        if not isinstance(values, list):
            continue
        for value in values:
            label = str(value).strip()
            if not label:
                continue
            counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]


def _render_aggregate_section(lines: list[str], title: str, values: list[tuple[str, int]], empty_text: str) -> None:
    lines.extend([title, ""])
    if not values:
        lines.append(empty_text)
    else:
        for idx, (label, count) in enumerate(values, 1):
            lines.append(f"- [{idx}] {label} | 命中 {count} 条")
    lines.append("")


def _detail_lines(item: dict[str, Any]) -> list[str]:
    lines = [
        f"- 本轮状态: {_report_status(item)} | {_report_ref(item)}",
        f"- 更新原因: {item.get('report_update_reason') or '本轮进入报告范围'}",
        f"- 作者: @{item.get('author_username', 'unknown')} ({item.get('author', 'unknown')})",
        f"- 类型: {_content_genre(item)} | 信号: {item.get('signal_type', 'watchlist')}",
        f"- 客观分: {_objective_score(item)} | 评分置信度（非事实核验概率）: {item.get('objective_confidence', item.get('confidence', 0.0))}",
        f"- 作者可靠度: {item.get('author_reliability', 0.45)} (history={item.get('author_history_count', 0)})",
        f"- 区域: {', '.join(item.get('impact_regions', [])) or 'n/a'}",
        f"- 板块: {', '.join(item.get('impact_sectors', [])) or 'n/a'}",
        f"- 个股: {', '.join(item.get('impact_tickers', [])) or 'n/a'}",
        f"- 主题: {', '.join(item.get('impact_themes', [])) or 'n/a'}",
        f"- 组合映射: {_portfolio_score(item)} | 反馈系数: {item.get('feedback_multiplier', 1.0)}",
        f"- 要点: {item.get('text', '')[:220]}",
        f"- 动作建议: {_action_suggestion(item)}",
    ]
    longform = item.get("longform") if isinstance(item.get("longform"), dict) else {}
    if longform.get("body"):
        lines.append(f"- 小作文展开: {longform.get('essay_kind')} | status={longform.get('status')} | backend={longform.get('backend')}")
        lines.append(f"- 小作文正文摘录: {str(longform.get('body'))[:320]}")
    matched_positions = item.get("matched_positions", [])
    if isinstance(matched_positions, list) and matched_positions:
        label = ", ".join(
            str(p.get("ticker") or p.get("name") or "") for p in matched_positions[:3] if isinstance(p, dict)
        )
        if label:
            lines.append(f"- 命中持仓: {label}")
    matched_themes = item.get("matched_themes", [])
    if isinstance(matched_themes, list) and matched_themes:
        lines.append(f"- 命中主题暴露: {', '.join(str(x) for x in matched_themes[:4])}")
    link_title = _first_link_title(item)
    if link_title:
        lines.append(f"- 链接标题: {link_title}")
    link_summary = _first_link_summary(item)
    if link_summary:
        lines.append(f"- 链接摘要: {link_summary}")
    ocr_snippet = _first_ocr_snippet(item)
    if ocr_snippet:
        lines.append(f"- 图片OCR: {ocr_snippet}")
    video_transcript = _first_video_transcript(item)
    if video_transcript:
        lines.append(f"- 视频转写: {video_transcript}")
    link = _tweet_url(item)
    if link:
        lines.append(f"- 原文: {link}")
    return lines


def render_intraday(report_dir: Path, signal_items: list[dict[str, Any]], min_score: float) -> Path:
    now = datetime.now(timezone.utc)
    path = report_dir / f"FinAgent-v3-intraday-{now.strftime('%Y%m%d-%H%M')}.md"

    selected = [x for x in signal_items if _objective_score(x) >= min_score]
    display_items = selected or signal_items
    display_items = [
        {**item, "report_ref": item.get("report_ref") or f"E{idx}"}
        for idx, item in enumerate(display_items, 1)
    ]
    lines = [
        "# FinAgent v3 盘中提醒",
        "",
        f"- 生成时间(UTC): {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 高优先级信号数: {len(selected)}",
        f"- 过滤阈值: objective_score >= {min_score}",
        "",
    ]

    _render_genre_sections(lines, display_items)

    objective_items = _objective_items(display_items, limit=12)
    lines.extend(["## 高影响事件", ""])
    if not objective_items:
        lines.append("暂无达到阈值的客观高影响信号。")
    else:
        for idx, item in enumerate(objective_items, 1):
            lines.append(
                f"- [{_report_ref(item)}] {_report_status(item)} | 客观分 {_objective_score(item)} | {_content_genre(item)} | @{item.get('author_username', 'unknown')} | "
                f"{', '.join(item.get('impact_sectors', [])[:2]) or ', '.join(item.get('impact_regions', [])[:2]) or '综合影响'}"
            )
            lines.append(f"  动作建议：{_action_suggestion(item)}")
    lines.append("")

    _render_aggregate_section(
        lines,
        "## 板块影响",
        _aggregate_labels(display_items, "impact_sectors"),
        "暂无明确板块聚焦。",
    )
    _render_aggregate_section(
        lines,
        "## 重点个股",
        _aggregate_labels(display_items, "impact_tickers"),
        "暂无明确点名或高置信关联个股。",
    )

    related = _portfolio_overlay_items(display_items, limit=10)
    lines.extend(["## 我的组合映射", ""])
    if not related:
        lines.append("暂无命中当前持仓/主题暴露的信号。")
    else:
        for idx, item in enumerate(related, 1):
            matched_positions = item.get("matched_positions", [])
            position_label = ", ".join(
                str(p.get("ticker") or p.get("name") or "") for p in matched_positions[:3] if isinstance(p, dict)
            )
            lines.append(
                f"- [{_report_ref(item)}] 组合映射 {_portfolio_score(item)} | 客观分 {_objective_score(item)} | "
                f"{position_label or ', '.join(item.get('matched_themes', [])[:2]) or '主题暴露'}"
            )
            lines.append(f"  动作建议：{_action_suggestion(item)}")
    lines.append("")

    if not display_items:
        lines.append("暂无达到阈值的盘中信号。")
    else:
        lines.extend(["## 事件详情", ""])
        for item in display_items[:30]:
            lines.append(
                f"### {_report_ref(item)}. {_report_status(item)} | {_content_genre(item)} | {item.get('signal_type', 'watchlist')} | "
                f"客观分 {_objective_score(item)} | {item.get('sentiment')}"
            )
            lines.extend(_detail_lines(item))
            lines.append("")

    return _write(path, "\n".join(lines))


def render_eod(report_dir: Path, event_cards: list[dict[str, Any]], signal_items: list[dict[str, Any]]) -> Path:
    now = datetime.now(timezone.utc)
    path = report_dir / f"FinAgent-v3-eod-{now.strftime('%Y%m%d')}.md"

    lines = [
        "# FinAgent v3 日终复盘",
        "",
        f"- 生成时间(UTC): {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 事件簇数量: {len(event_cards)}",
        f"- 信号数量: {len(signal_items)}",
        "",
    ]

    _render_genre_sections(lines, signal_items)

    objective_items = _objective_items(signal_items, limit=15)
    lines.extend(["## 高影响事件", ""])
    if not objective_items:
        lines.append("暂无客观高影响事件。")
    else:
        for idx, item in enumerate(objective_items, 1):
            lines.append(
                f"- [{idx}] 客观分 {_objective_score(item)} | {_content_genre(item)} | 组合映射 {_portfolio_score(item)} | "
                f"{item.get('text', '')[:110]}"
            )
            lines.append(f"  动作建议：{_action_suggestion(item)}")
    lines.append("")

    _render_aggregate_section(
        lines,
        "## 板块影响",
        _aggregate_labels(signal_items, "impact_sectors"),
        "暂无明确板块聚焦。",
    )
    _render_aggregate_section(
        lines,
        "## 重点个股",
        _aggregate_labels(signal_items, "impact_tickers"),
        "暂无明确点名或高置信关联个股。",
    )

    related = _portfolio_overlay_items(signal_items, limit=12)
    lines.extend(["## 我的组合映射", ""])
    if not related:
        lines.append("暂无与当前持仓显著相关的事件。")
    else:
        for idx, item in enumerate(related, 1):
            lines.append(
                f"- [{idx}] 组合映射 {_portfolio_score(item)} | 客观分 {_objective_score(item)} | "
                f"{item.get('text', '')[:110]}"
            )
            lines.append(f"  动作建议：{_action_suggestion(item)}")
    lines.append("")

    lines.extend(["## 今日高分事件簇", ""])
    if not event_cards:
        lines.append("无可用事件。")
    else:
        for i, card in enumerate(event_cards[:20], 1):
            lines.extend(
                [
                    f"### {i}. {card.get('title', 'Untitled event')}",
                    f"- event_key: `{card.get('event_key', '')[:12]}`",
                    f"- score: {card.get('score', 0)} | avg: {card.get('avg_score', 0)} | posts: {card.get('post_count', 0)}",
                    f"- sentiments: {', '.join(card.get('sentiments', [])) or 'n/a'}",
                    f"- categories: {', '.join(card.get('categories', [])) or 'n/a'}",
                    f"- tags: {', '.join(card.get('tags', [])) or 'n/a'}",
                ]
            )
            links = card.get("links", [])
            if links:
                lines.append(f"- links: {', '.join(links[:3])}")
            lines.append("")

    lines.extend(["## 样本信号", ""])
    for i, item in enumerate(signal_items[:25], 1):
        lines.append(
            f"- [{i}] 客观分 {_objective_score(item)} | {item.get('sentiment')} | @{item.get('author_username', 'unknown')} | {item.get('text', '')[:140]}"
        )

    return _write(path, "\n".join(lines))


def render_premarket(report_dir: Path, signal_items: list[dict[str, Any]]) -> Path:
    now = datetime.now(timezone.utc)
    path = report_dir / f"FinAgent-v3-premarket-{now.strftime('%Y%m%d')}.md"

    lines = [
        "# FinAgent v3 盘前摘要",
        "",
        f"- 生成时间(UTC): {now.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 关注信号数: {len(signal_items)}",
        "",
        "## 隔夜关注点",
        "",
    ]

    _render_genre_sections(lines, signal_items)

    objective_items = _objective_items(signal_items, limit=12)
    lines.extend(["## 高影响事件", ""])
    if not objective_items:
        lines.append("暂无客观高影响信号。")
    else:
        for idx, item in enumerate(objective_items, 1):
            lines.append(
                f"- [{idx}] 客观分 {_objective_score(item)} | {_content_genre(item)} | "
                f"{', '.join(item.get('impact_sectors', [])[:2]) or ', '.join(item.get('impact_regions', [])[:2]) or '综合影响'}"
            )
            lines.append(f"  动作建议：{_action_suggestion(item)}")
    lines.append("")

    _render_aggregate_section(
        lines,
        "## 板块影响",
        _aggregate_labels(signal_items, "impact_sectors"),
        "暂无明确板块聚焦。",
    )
    _render_aggregate_section(
        lines,
        "## 重点个股",
        _aggregate_labels(signal_items, "impact_tickers"),
        "暂无明确点名或高置信关联个股。",
    )

    related = _portfolio_overlay_items(signal_items, limit=10)
    lines.extend(["## 我的组合映射", ""])
    if not related:
        lines.append("暂无命中当前持仓/主题暴露的信号。")
    else:
        for idx, item in enumerate(related, 1):
            matched_positions = item.get("matched_positions", [])
            position_label = ", ".join(
                str(p.get("ticker") or p.get("name") or "") for p in matched_positions[:3] if isinstance(p, dict)
            )
            lines.append(
                f"- [{idx}] 组合映射 {_portfolio_score(item)} | 客观分 {_objective_score(item)} | "
                f"{position_label or ', '.join(item.get('matched_themes', [])[:2]) or '主题暴露'}"
            )
            lines.append(f"  动作建议：{_action_suggestion(item)}")
    lines.append("")

    if not signal_items:
        lines.append("无盘前关注信号。")
    else:
        for i, item in enumerate(signal_items[:20], 1):
            lines.append(
                f"### {i}. 客观分 {_objective_score(item)} | {_content_genre(item)} | "
                f"{item.get('signal_type')} | {item.get('sentiment')}"
            )
            lines.extend(_detail_lines(item))
            lines.append("")

    return _write(path, "\n".join(lines))
