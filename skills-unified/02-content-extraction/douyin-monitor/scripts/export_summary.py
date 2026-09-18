#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Public formatter for the Douyin investment and AI content summaries."""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = PROJECT_ROOT / "templates"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.content_extractor import ContentExtractor
from scripts.config import load_app_config
from scripts.content_summary import (
    ContentSummaryService,
    DashScopeSummaryClient,
    load_summary_config,
)
from scripts.dashboard_db import DashboardDatabase


def build_service(root: Path) -> ContentSummaryService:
    load_app_config(root)
    config = load_summary_config(root)
    runtime = root / "user-data"
    api_key = os.environ.get("LLM_API_KEY", "").strip() or os.environ.get("DASHSCOPE_API_KEY", "").strip()
    base_url = os.environ.get("LLM_BASE_URL", "").strip() or None
    model = os.environ.get("LLM_MODEL", "gpt-5.6-luna").strip() or "gpt-5.6-luna"
    llm_client = DashScopeSummaryClient(api_key, base_url=base_url, model=model) if api_key else None
    return ContentSummaryService(
        DashboardDatabase(runtime / "monitor.db"),
        ContentExtractor(output_dir=runtime / "extracted"),
        config,
        llm_client=llm_client,
    )


def collect(
    service: ContentSummaryService,
    kind: str,
    hours: int,
    blogger_id: str | None,
    tag: str | None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "skill": "douyin-monitor",
        "hours": hours,
        "filters": {"blogger_id": blogger_id, "tag": tag},
    }
    if kind in {"invest", "both"}:
        content = service.build(hours, blogger_id=blogger_id, tag=tag)
        result["investment"] = {
            "content": content,
            "digest": service.build_digest(hours, blogger_id=blogger_id, tag=tag),
        }
    if kind in {"ai", "both"}:
        result["ai"] = service.build_ai(hours, blogger_id=blogger_id, tag=tag)
    return result


def item_lines(items: list[dict[str, Any]], limit: int = 80) -> list[str]:
    lines: list[str] = []
    for item in items[:limit]:
        title = item.get("title") or "无标题"
        verdict = item.get("verdict") or "暂无核心结论"
        signal = item.get("signal") or "中性"
        blogger = item.get("blogger_alias") or "未知博主"
        lines.append(f"- **{blogger}**｜{item.get('create_time_str', '')}｜{signal}｜{title}\n  {verdict}")
    return lines


def _read_template(name: str) -> str:
    return (TEMPLATE_DIR / name).read_text(encoding="utf-8")


def render_markdown(data: dict[str, Any]) -> str:
    investment_lines: list[str] = []
    investment = data.get("investment")
    if investment:
        content = investment["content"]
        digest = investment["digest"].get("digest") or {}
        investment_lines += ["## 投资内容", "", f"样本 **{content.get('total_videos', 0)}** 条，已分析 **{content.get('analysis_count', 0)}** 条。", ""]
        if digest:
            investment_lines += ["### 投资综述", "", f"**市场行情**：{digest.get('market', '')}", "", "**投资方向**"]
            investment_lines += [f"- **{direction.get('topic', '其他')}（{direction.get('strength', '中')}）**：{direction.get('view', '')}" for direction in digest.get("directions", [])]
            investment_lines += ["", "**策略要点**"]
            investment_lines += [f"- {item}" for item in digest.get("strategy", [])]
            investment_lines += ["", f"**分歧与风险**：{digest.get('divergence', '')}", ""]
        investment_lines += ["### 代表内容", ""]
        investment_lines += item_lines(content.get("items", []))
        investment_lines.append("")

    ai_lines: list[str] = []
    ai = data.get("ai")
    if ai:
        digest = ai.get("digest") or {}
        ai_lines += ["## AI 技术内容", "", f"AI 内容 **{ai.get('ai_total', 0)}** 条，已分析 **{ai.get('analyzed_count', 0)}** 条。", ""]
        if digest:
            ai_lines += ["### AI 技术综述", "", f"**技术进展**：{digest.get('progress', '')}", ""]
            for direction in digest.get("directions", []):
                ai_lines += [f"- **{direction.get('domain', '其他')}（{direction.get('strength', '中')}，{direction.get('maturity', '导入期')}）**：{direction.get('view', '')}", f"  - 跟踪：{'；'.join(direction.get('watch', []))}"]
            ai_lines += ["", f"**投资映射**：{digest.get('investment_link', '')}", ""]
        ai_lines += ["### 分领域内容", ""]
        for group in ai.get("groups", []):
            domain = group.get("domain", {}).get("label", "其他")
            ai_lines += [f"#### {domain}（{group.get('count', 0)} 条）", ""]
            ai_lines += item_lines(group.get("items", []), limit=20)
            ai_lines.append("")

    template = _read_template("report.md.tmpl")
    return template.replace("{{hours}}", str(data["hours"])).replace("{{blogger_filter}}", data["filters"].get("blogger_id") or "全部").replace("{{tag_filter}}", data["filters"].get("tag") or "全部").replace("{{investment_section}}", "\n".join(investment_lines)).replace("{{ai_section}}", "\n".join(ai_lines)).strip() + "\n"


def render_html(data: dict[str, Any]) -> str:
    investment = data.get("investment")
    ai = data.get("ai")
    sections: list[str] = []
    if investment:
        content = investment.get("content") or {}
        digest = investment["digest"].get("digest") or {}
        directions = "".join(
            f"<div class='direction'><strong>{html.escape(d.get('topic', '其他'))}（{html.escape(d.get('strength', '中'))}）</strong><span>{html.escape(d.get('view', ''))}</span></div>"
            for d in digest.get("directions", [])
        )
        market = html.escape(digest.get("market", "综述暂不可用，以下保留结构化内容样本。"))
        strategy = "".join(f"<li>{html.escape(value)}</li>" for value in digest.get("strategy", []))
        topics = "".join(
            f"<span class='summary-topic-tag'>{html.escape(topic.get('label', '其他'))} {topic.get('count', 0)}</span>"
            for topic in content.get("topics", [])
        )
        cards = "".join(
            f"<article><h4>{html.escape(item.get('title') or '无标题')}</h4><p>{html.escape(item.get('verdict') or '暂无核心结论')}</p><small>{html.escape(item.get('blogger_alias') or '未知博主')} · {html.escape(item.get('signal') or '中性')} · {html.escape(item.get('create_time_str') or '')}</small></article>"
            for item in content.get("items", [])[:40]
        )
        sections.append(
            f"<section><h2>投资综述</h2><p>{market}</p><p><small>样本 {content.get('total_videos', 0)} 条，已分析 {content.get('analysis_count', 0)} 条</small></p><h3>投资方向</h3><div class='direction-list'>{directions or topics}</div>"
            f"{('<h3>策略要点</h3><ul>' + strategy + '</ul>') if strategy else ''}</section>"
        )
        sections.append(f"<section><h3>代表投资内容</h3><div class='grid'>{cards}</div></section>")
    if ai:
        digest = ai.get("digest") or {}
        sections.append(f"<section><h2>AI 技术综述</h2><p>{html.escape(digest.get('progress', '暂无综述'))}</p><p><strong>投资映射：</strong>{html.escape(digest.get('investment_link', ''))}</p></section>")
        for group in ai.get("groups", []):
            label = group.get("domain", {}).get("label", "其他")
            cards = "".join(
                f"<article><h4>{html.escape(i.get('title') or '无标题')}</h4><p>{html.escape(i.get('verdict') or '')}</p><small>{html.escape(i.get('blogger_alias') or '未知博主')} · {html.escape(i.get('signal') or '中性')}</small></article>"
                for i in group.get("items", [])[:20]
            )
            sections.append(f"<section><h3>{html.escape(label)}（{group.get('count', 0)} 条）</h3><div class='grid'>{cards}</div></section>")
    template = _read_template("report.html.tmpl")
    css = _read_template("report.css")
    return template.replace("{{css}}", css).replace("{{hours}}", str(data["hours"])).replace("{{sections}}", "\n".join(sections))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export Douyin investment and AI summaries")
    parser.add_argument("--kind", choices=("invest", "ai", "both"), default="both")
    parser.add_argument("--hours", type=int, choices=(24, 48, 72), default=24)
    parser.add_argument("--blogger-id")
    parser.add_argument("--tag")
    parser.add_argument("--format", choices=("markdown", "json", "html"), default="markdown")
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        data = collect(build_service(PROJECT_ROOT), args.kind, args.hours, args.blogger_id, args.tag)
        if args.format == "json":
            output = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        elif args.format == "html":
            output = render_html(data)
        else:
            output = render_markdown(data)
        if args.output:
            args.output.expanduser().write_text(output, encoding="utf-8")
        else:
            print(output, end="")
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"douyin-monitor export failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
