#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""按博主汇总最近 N 天抖音作品（标题 + 转写正文 + LLM 摘要），输出自包含 HTML。

用法：
    uv run python scripts/generate_weekly_blogger_report.py --days 7
    uv run python scripts/generate_weekly_blogger_report.py --days 7 --only-extracted
"""

from __future__ import annotations

import argparse
import html
import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = PROJECT_ROOT / "user-data" / "monitor.db"
DEFAULT_EXTRACTED = PROJECT_ROOT / "user-data" / "extracted"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "user-data" / "reports"

SUMMARY_PREVIEW = 110


def load_videos(db_path: Path, since_ts: int) -> list[dict[str, Any]]:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    rows = connection.execute(
        """
        SELECT v.video_id, v.title, v.create_time, v.share_url, v.processed,
               v.extract_fail_count, b.alias, b.enabled, b.tags
        FROM videos v
        LEFT JOIN bloggers b ON b.blogger_id = v.blogger_id
        WHERE typeof(v.create_time) = 'integer' AND v.create_time >= ?
        ORDER BY v.create_time DESC
        """,
        (since_ts,),
    ).fetchall()
    connection.close()
    return [dict(row) for row in rows]


def read_extracted(video_id: str, extracted_dir: Path) -> dict[str, Any]:
    base = extracted_dir / str(video_id)
    result: dict[str, Any] = {"status": "missing", "text": "", "summary": None, "title": ""}
    metadata_path = base / "metadata.json"
    if metadata_path.exists():
        try:
            payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            payload = {}
        parse = payload.get("parse") or {}
        transcribe = payload.get("transcribe") or {}
        result["status"] = transcribe.get("status") or parse.get("status") or "unknown"
        result["title"] = parse.get("title") or ""
        result["text"] = (transcribe.get("text") or "").strip()
        result["extracted_at"] = payload.get("extracted_at") or ""
        result["parse_title"] = parse.get("title") or ""

    transcript_path = base / "transcript.txt"
    if transcript_path.exists():
        try:
            raw = transcript_path.read_text(encoding="utf-8").strip()
        except OSError:
            raw = ""
        if len(raw) > len(result["text"]):
            result["text"] = raw

    summary_path = base / "summary.json"
    if summary_path.exists():
        try:
            result["summary"] = json.loads(summary_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            result["summary"] = None
    return result


def format_time(ts: Any) -> str:
    try:
        value = int(ts)
    except (TypeError, ValueError):
        return "—"
    return datetime.fromtimestamp(value).strftime("%m-%d %H:%M")


def iso_time(ts: Any) -> str:
    try:
        value = int(ts)
    except (TypeError, ValueError):
        return ""
    return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")


def preview_text(text: str, limit: int = SUMMARY_PREVIEW) -> str:
    collapsed = " ".join(text.split())
    return collapsed if len(collapsed) <= limit else collapsed[:limit] + "…"


def escape(text: Any) -> str:
    return html.escape(str(text or ""), quote=True)


def build_blogger_sections(videos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for item in videos:
        alias = item.get("alias") or "未归类"
        bucket = grouped.setdefault(
            alias,
            {"alias": alias, "tags": item.get("tags") or "", "items": [], "extracted": 0},
        )
        bucket["items"].append(item)
        if item["extracted"]["status"] == "success" and item["extracted"]["text"]:
            bucket["extracted"] += 1
    sections = sorted(
        grouped.values(),
        key=lambda section: (-len(section["items"]), section["alias"]),
    )
    return sections


def render_html(
    sections: list[dict[str, Any]],
    stats: dict[str, Any],
    window_label: str,
    generated_at: str,
) -> str:
    nav_items = "".join(
        f'<a class="nav-item" href="#{escape(_anchor(section["alias"]))}">'
        f'{escape(section["alias"])}<span>{len(section["items"])}</span></a>'
        for section in sections
    )

    blocks: list[str] = []
    for section in sections:
        tags = section["tags"]
        tag_html = ""
        if tags:
            try:
                tag_list = json.loads(tags) if str(tags).startswith("[") else str(tags).split(",")
            except (json.JSONDecodeError, TypeError):
                tag_list = str(tags).split(",")
            tag_html = "".join(
                f'<span class="tag">{escape(str(tag).strip())}</span>' for tag in tag_list if str(tag).strip()
            )
        cards: list[str] = []
        for item in section["items"]:
            extracted = item["extracted"]
            summary = extracted.get("summary") or {}
            text = extracted.get("text") or ""
            has_text = bool(text)
            title = extracted.get("title") or item.get("title") or "(无标题)"
            status = extracted.get("status") or "unknown"
            if has_text:
                badge_class = "ok"
                badge_text = "已提取"
            elif status == "missing":
                badge_class = "pending"
                badge_text = "未提取"
            else:
                badge_class = "warn"
                badge_text = {"error": "转写失败", "partial_success": "部分提取"}.get(status, f"状态:{status}")

            points = summary.get("points") or []
            points_html = ""
            if points:
                points_html = "<ul class='points'>" + "".join(
                    f"<li>{escape(point)}</li>" for point in points
                ) + "</ul>"
            entities = summary.get("entities") or []
            entities_html = ""
            if entities:
                entities_html = (
                    "<div class='entities'>"
                    + "".join(f"<span class='entity'>{escape(e)}</span>" for e in entities)
                    + "</div>"
                )
            verdict = summary.get("verdict") or ""
            verdict_html = (
                f"<div class='verdict'><span class='verdict-label'>摘要</span>{escape(verdict)}</div>"
                if verdict
                else ""
            )

            transcript_block = (
                f"<details class='transcript'><summary>展开完整转写（{len(text)} 字）</summary>"
                f"<p class='transcript-body'>{escape(text)}</p></details>"
                if has_text
                else "<p class='transcript-empty'>暂无提取文本</p>"
            )
            preview = f"<p class='preview'>{escape(preview_text(text))}</p>" if has_text else ""

            cards.append(
                f"""
        <article class="video">
          <div class="video-head">
            <span class="time">{escape(format_time(item['create_time']))}</span>
            <span class="badge {badge_class}">{escape(badge_text)}</span>
            <a class="link" href="{escape(item['share_url'] or '#')}" target="_blank" rel="noopener">原视频</a>
          </div>
          <h4 class="video-title">{escape(title)}</h4>
          {verdict_html}
          {preview}
          {points_html}
          {entities_html}
          {transcript_block}
        </article>"""
            )

        blocks.append(
            f"""
    <section class="blogger" id="{escape(_anchor(section['alias']))}">
      <header class="blogger-head">
        <h3>{escape(section['alias'])}</h3>
        <div class="blogger-meta">
          {tag_html}
          <span class="count">作品 {len(section['items'])} · 已提取 {section['extracted']}</span>
        </div>
      </header>
      <div class="videos">
        {''.join(cards)}
      </div>
    </section>"""
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>抖音博主近 {stats['range_label']}作品汇总</title>
<style>
  :root {{
    --bg: #faf9f7;
    --card: #ffffff;
    --line: #e8e4dd;
    --ink: #2f3033;
    --ink-soft: #6b6d72;
    --ink-faint: #9a9ca1;
    --accent: #8a7f6d;
    --ok: #4f7a5c;
    --warn: #a8732f;
    --pending: #9a9ca1;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 32px 20px 64px;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB",
      "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
    line-height: 1.7;
    -webkit-font-smoothing: antialiased;
  }}
  .wrap {{ max-width: 940px; margin: 0 auto; }}
  h1 {{ font-size: 24px; font-weight: 600; letter-spacing: .5px; margin: 0 0 6px; }}
  .sub {{ color: var(--ink-soft); font-size: 13px; margin-bottom: 24px; }}
  .stats {{
    display: flex; flex-wrap: wrap; gap: 28px;
    padding: 18px 22px; margin-bottom: 22px;
    background: var(--card); border: 1px solid var(--line); border-radius: 10px;
  }}
  .stat {{ display: flex; flex-direction: column; }}
  .stat b {{ font-size: 22px; font-weight: 600; }}
  .stat span {{ font-size: 12px; color: var(--ink-faint); }}
  .nav {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 28px; }}
  .nav-item {{
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 12px; font-size: 13px; text-decoration: none;
    color: var(--ink-soft); background: var(--card);
    border: 1px solid var(--line); border-radius: 999px;
  }}
  .nav-item span {{ color: var(--ink-faint); font-size: 12px; }}
  .nav-item:hover {{ border-color: var(--accent); color: var(--ink); }}
  .blogger {{ margin-bottom: 34px; }}
  .blogger-head {{
    display: flex; align-items: baseline; justify-content: space-between;
    gap: 12px; padding-bottom: 10px; margin-bottom: 14px;
    border-bottom: 1px solid var(--line);
  }}
  .blogger-head h3 {{ margin: 0; font-size: 17px; font-weight: 600; }}
  .blogger-meta {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .tag {{
    font-size: 11px; color: var(--accent); padding: 2px 8px;
    border: 1px solid var(--line); border-radius: 4px; background: #fdfcfa;
  }}
  .count {{ font-size: 12px; color: var(--ink-faint); }}
  .videos {{ display: flex; flex-direction: column; gap: 12px; }}
  .video {{
    background: var(--card); border: 1px solid var(--line);
    border-radius: 8px; padding: 14px 16px;
  }}
  .video-head {{ display: flex; align-items: center; gap: 10px; font-size: 12px; }}
  .time {{ color: var(--ink-faint); font-variant-numeric: tabular-nums; }}
  .badge {{ padding: 1px 8px; border-radius: 999px; border: 1px solid var(--line); font-size: 11px; }}
  .badge.ok {{ color: var(--ok); border-color: #cfded4; background: #f4faf6; }}
  .badge.warn {{ color: var(--warn); border-color: #e5d6c0; background: #fdf8f1; }}
  .badge.pending {{ color: var(--pending); }}
  .link {{ margin-left: auto; color: var(--accent); text-decoration: none; font-size: 12px; }}
  .video-title {{ margin: 8px 0 6px; font-size: 15px; font-weight: 600; line-height: 1.55; }}
  .verdict {{ font-size: 13px; color: var(--ink); background: #f7f5f1; border-left: 2px solid var(--accent);
    padding: 6px 10px; margin: 6px 0; }}
  .verdict-label {{ color: var(--accent); font-size: 11px; margin-right: 8px; }}
  .preview {{ margin: 6px 0; font-size: 13px; color: var(--ink-soft); }}
  .points {{ margin: 6px 0 6px 18px; padding: 0; font-size: 13px; color: var(--ink); }}
  .points li {{ margin: 2px 0; }}
  .entities {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0; }}
  .entity {{ font-size: 11px; color: var(--ink-soft); background: #f5f3ef; padding: 1px 7px; border-radius: 3px; }}
  details.transcript {{ margin-top: 8px; }}
  details.transcript summary {{ cursor: pointer; font-size: 12px; color: var(--accent); }}
  .transcript-body {{
    margin: 8px 0 0; padding: 10px 12px; font-size: 13px; color: var(--ink-soft);
    background: #fbfaf8; border: 1px solid var(--line); border-radius: 6px; white-space: pre-wrap;
  }}
  .transcript-empty {{ font-size: 12px; color: var(--ink-faint); margin: 6px 0 0; }}
  footer {{ margin-top: 40px; font-size: 12px; color: var(--ink-faint); border-top: 1px solid var(--line); padding-top: 14px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>抖音博主近 {stats['range_label']}作品汇总</h1>
  <div class="sub">统计窗口 {escape(window_label)} · 生成时间 {escape(generated_at)} · 内容样本研究，不构成投资建议</div>
  <div class="stats">
    <div class="stat"><b>{stats['bloggers']}</b><span>活跃博主</span></div>
    <div class="stat"><b>{stats['videos']}</b><span>作品总数</span></div>
    <div class="stat"><b>{stats['extracted']}</b><span>已提取正文</span></div>
    <div class="stat"><b>{stats['pending']}</b><span>未提取</span></div>
  </div>
  <nav class="nav">{nav_items}</nav>
  {''.join(blocks)}
  <footer>数据源：本地 douyin-monitor SQLite（user-data/monitor.db）+ 提取结果 user-data/extracted/。
  未提取作品不会出现在正文区，仅标记为待提取。</footer>
</div>
</body>
</html>
"""


def _anchor(alias: str) -> str:
    keep = [ch for ch in str(alias) if ch.isalnum() or ch in "-_"]
    return "b-" + ("".join(keep) or "x")


def main() -> int:
    parser = argparse.ArgumentParser(description="按博主汇总最近 N 天抖音作品并输出 HTML")
    parser.add_argument("--days", type=int, default=7, help="回溯天数，默认 7")
    parser.add_argument("--hours", type=float, default=None, help="回溯小时数，优先于 --days（如 24）")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--extracted-dir", type=Path, default=DEFAULT_EXTRACTED)
    parser.add_argument("--output", type=Path, default=None, help="输出 HTML 路径")
    parser.add_argument("--only-extracted", action="store_true", help="只保留已提取正文的作品")
    args = parser.parse_args()

    now_ts = int(time.time())
    if args.hours:
        since_ts = now_ts - int(args.hours * 3600)
        range_label = f"{int(args.hours) if args.hours.is_integer() else args.hours} 小时"
    else:
        since_ts = now_ts - args.days * 86400
        range_label = f"{args.days} 天"
    videos = load_videos(args.db, since_ts)

    for item in videos:
        item["extracted"] = read_extracted(item["video_id"], args.extracted_dir)

    if args.only_extracted:
        videos = [v for v in videos if v["extracted"]["text"]]

    sections = build_blogger_sections(videos)
    extracted_count = sum(1 for v in videos if v["extracted"]["text"])
    stats = {
        "range_label": range_label,
        "bloggers": len(sections),
        "videos": len(videos),
        "extracted": extracted_count,
        "pending": len(videos) - extracted_count,
    }
    window_label = f"{iso_time(since_ts)} ~ {iso_time(now_ts)}"
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    html_text = render_html(sections, stats, window_label, generated_at)

    output = args.output or (
        DEFAULT_OUTPUT_DIR
        / f"douyin-{range_label.replace(' ', '')}-{datetime.now().strftime('%Y%m%d-%H%M')}.html"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html_text, encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "success",
                "output": str(output),
                "window": window_label,
                "bloggers": stats["bloggers"],
                "videos": stats["videos"],
                "extracted": stats["extracted"],
                "pending": stats["pending"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
