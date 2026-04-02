#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Generate a visual HTML report for a single Douyin blogger target."""

from __future__ import annotations

import argparse
import html
import json
import shlex
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.config import load_app_config
from scripts.douyin_client import DouyinClient


DEFAULT_REF = "https://v.douyin.com/O61T4AlmHN4/"
DEFAULT_REPORT_BASENAME = "douyin-o61t4almhn4-report.html"
DEFAULT_DATA_BASENAME = "douyin-o61t4almhn4-data.json"
SUBAGENT_ID = "implementer-subagent"
GENERATED_BY = "codex-gpt5-implementer"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat()


def safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def safe_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme in {"http", "https"}:
        return url
    return "#"


def command_text(argv: list[str]) -> str:
    return shlex.join(argv)


def run_command(argv: list[str], cwd: Path) -> tuple[dict[str, Any], dict[str, Any] | list[Any] | None]:
    started_at = now_iso()
    started_ts = datetime.now().timestamp()
    proc = subprocess.run(
        argv,
        cwd=cwd,
        shell=False,
        text=True,
        capture_output=True,
        check=False,
    )
    ended_at = now_iso()
    ended_ts = datetime.now().timestamp()

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()

    parsed_json: dict[str, Any] | list[Any] | None = None
    parse_error: str | None = None
    if stdout:
        try:
            parsed_json = json.loads(stdout)
        except json.JSONDecodeError as exc:
            parse_error = str(exc)

    record: dict[str, Any] = {
        "command": command_text(argv),
        "argv": argv,
        "started_at": started_at,
        "ended_at": ended_at,
        "duration_ms": int((ended_ts - started_ts) * 1000),
        "exit_code": proc.returncode,
        "ok": proc.returncode == 0,
    }
    if stderr:
        record["stderr"] = stderr
    if parse_error:
        record["stdout_json_parse_error"] = parse_error
    return record, parsed_json


def resolve_target_blogger_id(project_root: Path, target_ref: str) -> str:
    config = load_app_config(project_root)
    client = DouyinClient(
        cookie=config.cookie,
        user_agent=config.user_agent,
        timeout=config.request_timeout_seconds,
    )
    return client.resolve_blogger_id(target_ref)


def summarize_status(record: dict[str, Any]) -> str:
    return "success" if record.get("ok") else "failed"


def unix_to_local(value: int) -> str:
    if not value:
        return "-"
    try:
        return datetime.fromtimestamp(value).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    except (ValueError, OSError):
        return str(value)


def _compute_filtered_summary(bloggers: list[dict[str, Any]]) -> dict[str, int]:
    succeeded = sum(1 for item in bloggers if item.get("status") == "success")
    failed = len(bloggers) - succeeded
    matched_videos = sum(
        len(item.get("matched_videos", []))
        for item in bloggers
        if isinstance(item.get("matched_videos"), list)
    )
    new_videos = sum(
        len(item.get("new_videos", []))
        for item in bloggers
        if isinstance(item.get("new_videos"), list)
    )
    state_updated = sum(
        1
        for item in bloggers
        if isinstance(item.get("state"), dict) and item.get("state", {}).get("updated")
    )
    return {
        "total_bloggers": len(bloggers),
        "succeeded": succeeded,
        "failed": failed,
        "matched_videos": matched_videos,
        "new_videos": new_videos,
        "state_updated": state_updated,
    }


def filter_monitor_result(result_json: dict[str, Any] | None, target_blogger_id: str) -> dict[str, Any]:
    if not isinstance(result_json, dict):
        return {}
    bloggers_raw = result_json.get("bloggers", [])
    bloggers = bloggers_raw if isinstance(bloggers_raw, list) else []
    filtered_bloggers = [
        item
        for item in bloggers
        if isinstance(item, dict) and str(item.get("blogger_id", "")) == target_blogger_id
    ]
    return {
        "schema_version": result_json.get("schema_version", ""),
        "mode": result_json.get("mode", ""),
        "requested_at": result_json.get("requested_at", ""),
        "summary": _compute_filtered_summary(filtered_bloggers),
        "bloggers": filtered_bloggers,
    }


def extract_summary(result_json: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(result_json, dict):
        return {}
    summary = result_json.get("summary", {})
    return summary if isinstance(summary, dict) else {}


def collect_video_rows(filtered_latest: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(filtered_latest, dict):
        return []
    bloggers = filtered_latest.get("bloggers", [])
    if not isinstance(bloggers, list):
        return []

    rows: list[dict[str, Any]] = []
    seen_video_ids: set[str] = set()
    for blogger in bloggers:
        if not isinstance(blogger, dict):
            continue
        alias = str(blogger.get("alias") or blogger.get("blogger_id") or "-")
        videos = blogger.get("matched_videos", [])
        if not isinstance(videos, list):
            continue
        for video in videos:
            if not isinstance(video, dict):
                continue
            video_id = str(video.get("video_id", "")).strip()
            if not video_id or video_id in seen_video_ids:
                continue
            seen_video_ids.add(video_id)
            create_time = safe_int(video.get("create_time"))
            rows.append(
                {
                    "blogger_alias": alias,
                    "video_id": video_id,
                    "title": str(video.get("title", "")),
                    "create_time": create_time,
                    "create_time_local": unix_to_local(create_time),
                    "share_url": str(video.get("share_url", "")),
                }
            )
    rows.sort(key=lambda item: item.get("create_time", 0), reverse=True)
    return rows


def to_pretty_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def build_html(report_data: dict[str, Any]) -> str:
    generated_at = report_data["generated_at"]
    target_ref = report_data["target_ref"]
    target_blogger_id = report_data["target_blogger_id"]
    commands = report_data["command_records"]
    capabilities = report_data["capabilities"]
    result_summaries = report_data.get("result_summaries", {})
    latest_summary = result_summaries.get("latest", {})
    date_summary = result_summaries.get("date", {})
    range_summary = result_summaries.get("range", {})
    video_rows = report_data["video_rows"]
    failures = report_data["failures"]
    subagent_trace = report_data.get("subagent_trace", {})
    raw_sections = report_data.get("raw_sections", [])

    capability_cards = "\n".join(
        f"""
        <div class="cap-card">
          <h3>{html.escape(item['name'])}</h3>
          <p>{html.escape(item['desc'])}</p>
        </div>
        """
        for item in capabilities
    )

    command_rows = "\n".join(
        f"""
        <tr>
          <td><code>{html.escape(item['command'])}</code></td>
          <td class="{summarize_status(item)}">{summarize_status(item)}</td>
          <td>{item['exit_code']}</td>
          <td>{html.escape(item['started_at'])}</td>
          <td>{html.escape(item['ended_at'])}</td>
          <td>{item['duration_ms']}</td>
        </tr>
        """
        for item in commands
    )

    target_ref_href = safe_url(target_ref)
    target_ref_rel = "noopener noreferrer" if target_ref_href != "#" else ""

    if video_rows:
        table_rows = "\n".join(
            f"""
            <tr>
              <td>{index}</td>
              <td>{html.escape(row['blogger_alias'])}</td>
              <td>{html.escape(row['video_id'])}</td>
              <td>{html.escape(row['title'])}</td>
              <td>{html.escape(row['create_time_local'])}</td>
              <td><a href="{html.escape(safe_url(row['share_url']))}" target="_blank" rel="noopener noreferrer">打开视频</a></td>
            </tr>
            """
            for index, row in enumerate(video_rows[:120], start=1)
        )
        video_table = f"""
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>博主</th>
              <th>视频 ID</th>
              <th>标题</th>
              <th>发布时间</th>
              <th>链接</th>
            </tr>
          </thead>
          <tbody>
            {table_rows}
          </tbody>
        </table>
        <p class="hint">共 {len(video_rows)} 条去重视频，页面最多展示前 120 条。</p>
        """
    else:
        video_table = "<p>当前未获取到可展示的视频列表。</p>"

    failure_block = ""
    if failures:
        failure_rows = "\n".join(
            f"""
            <li>
              <strong>{html.escape(item['command'])}</strong><br />
              exit_code={item['exit_code']}<br />
              stderr: <code>{html.escape(str(item.get('stderr', '-')))}</code>
            </li>
            """
            for item in failures
        )
        failure_block = f"""
        <section>
          <h2>失败明细与排查建议</h2>
          <ul>{failure_rows}</ul>
          <ol>
            <li>若出现鉴权问题，检查 <code>user-data/cookie.json</code> 或环境变量 <code>DOUYIN_COOKIE</code>。</li>
            <li>若返回网络错误，检查代理、防火墙和抖音接口可达性。</li>
          </ol>
        </section>
        """

    subagent_commands = subagent_trace.get("commands", [])
    subagent_commands_html = "".join(
        f"<li><code>{html.escape(str(command))}</code></li>" for command in subagent_commands
    )

    raw_blocks = []
    for entry in raw_sections:
        label = str(entry.get("label", "raw"))
        payload = entry.get("payload", {})
        raw_blocks.append(
            f"""
            <details>
              <summary>{html.escape(label)}</summary>
              <pre>{html.escape(to_pretty_json(payload))}</pre>
            </details>
            """
        )
    raw_json_section = "\n".join(raw_blocks)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Douyin 可视化监控报告</title>
  <style>
    :root {{
      --bg: #f5f7fb;
      --fg: #1e293b;
      --muted: #64748b;
      --card: #ffffff;
      --line: #dbe2ea;
      --ok: #0f766e;
      --bad: #b91c1c;
      --accent: #0ea5e9;
    }}
    body {{
      margin: 0;
      padding: 24px;
      background: radial-gradient(circle at top right, #e0f2fe, #f8fafc 35%, #f5f7fb 70%);
      color: var(--fg);
      font-family: "PingFang SC", "Helvetica Neue", Helvetica, Arial, sans-serif;
      line-height: 1.55;
    }}
    .wrap {{
      max-width: 1240px;
      margin: 0 auto;
    }}
    h1, h2, h3 {{
      margin: 0 0 12px;
      line-height: 1.25;
    }}
    section {{
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 18px;
      margin-bottom: 16px;
      box-shadow: 0 4px 16px rgba(15, 23, 42, 0.04);
    }}
    .meta {{
      color: var(--muted);
      font-size: 14px;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 12px;
    }}
    .cap-card, .sum-card {{
      background: #f8fbff;
      border: 1px solid #dbeafe;
      border-radius: 10px;
      padding: 12px;
    }}
    .sum-card .k {{
      font-size: 12px;
      color: var(--muted);
    }}
    .sum-card .v {{
      font-size: 24px;
      font-weight: 700;
      color: #0c4a6e;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      overflow: hidden;
      border-radius: 10px;
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      padding: 10px 8px;
      text-align: left;
      vertical-align: top;
      font-size: 14px;
    }}
    th {{
      background: #f8fafc;
    }}
    .success {{
      color: var(--ok);
      font-weight: 600;
    }}
    .failed {{
      color: var(--bad);
      font-weight: 600;
    }}
    details {{
      margin: 8px 0;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 8px 10px;
      background: #fcfdff;
    }}
    summary {{
      cursor: pointer;
      color: #0f172a;
      font-weight: 600;
    }}
    pre {{
      white-space: pre-wrap;
      word-break: break-word;
      background: #0f172a;
      color: #e2e8f0;
      border-radius: 8px;
      padding: 10px;
      font-size: 12px;
      overflow-x: auto;
    }}
    .hint {{
      color: var(--muted);
      font-size: 13px;
    }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
      background: #f1f5f9;
      padding: 2px 4px;
      border-radius: 4px;
    }}
    a {{
      color: var(--accent);
      text-decoration: none;
    }}
    a:hover {{
      text-decoration: underline;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <section>
      <h1>Douyin 监控能力与实时结果报告</h1>
      <p class="meta">生成时间：{html.escape(generated_at)}</p>
      <p class="meta">目标链接：<a href="{html.escape(target_ref_href)}" target="_blank" rel="{target_ref_rel}">{html.escape(target_ref)}</a></p>
      <p class="meta">目标博主 ID：<code>{html.escape(target_blogger_id)}</code></p>
      <p class="meta"><strong>仅展示目标博主过滤后数据</strong></p>
    </section>

    <section>
      <h2>Subagent Trace</h2>
      <p class="meta">agent_id: <code>{html.escape(str(subagent_trace.get("agent_id", "")))}</code></p>
      <p class="meta">generated_by: <code>{html.escape(str(subagent_trace.get("generated_by", "")))}</code></p>
      <p class="meta">generated_at: <code>{html.escape(str(subagent_trace.get("generated_at", "")))}</code></p>
      <p class="meta">task_scope: {html.escape(str(subagent_trace.get("task_scope", "")))}</p>
      <div class="meta">commands:</div>
      <ul>{subagent_commands_html}</ul>
    </section>

    <section>
      <h2>功能清单</h2>
      <div class="grid">{capability_cards}</div>
    </section>

    <section>
      <h2>执行记录（命令 / 时间 / 结果）</h2>
      <table>
        <thead>
          <tr>
            <th>命令</th>
            <th>状态</th>
            <th>Exit</th>
            <th>开始时间</th>
            <th>结束时间</th>
            <th>耗时(ms)</th>
          </tr>
        </thead>
        <tbody>{command_rows}</tbody>
      </table>
    </section>

    <section>
      <h2>实时拉取结果摘要</h2>
      <div class="grid">
        <div class="sum-card"><div class="k">latest.total_bloggers</div><div class="v">{latest_summary.get("total_bloggers", "-")}</div></div>
        <div class="sum-card"><div class="k">latest.succeeded</div><div class="v">{latest_summary.get("succeeded", "-")}</div></div>
        <div class="sum-card"><div class="k">latest.failed</div><div class="v">{latest_summary.get("failed", "-")}</div></div>
        <div class="sum-card"><div class="k">latest.matched_videos</div><div class="v">{latest_summary.get("matched_videos", "-")}</div></div>
        <div class="sum-card"><div class="k">date.matched_videos</div><div class="v">{date_summary.get("matched_videos", "-")}</div></div>
        <div class="sum-card"><div class="k">range.matched_videos</div><div class="v">{range_summary.get("matched_videos", "-")}</div></div>
      </div>
      <p class="hint">注：以上 summary 已过滤为目标博主（{html.escape(target_blogger_id)}）后的结果。</p>
    </section>

    <section>
      <h2>视频列表（实时回包）</h2>
      {video_table}
    </section>

    {failure_block}

    <section>
      <h2>原始 JSON 折叠区</h2>
      <p class="hint">此区块仅保留目标博主过滤后的 monitor 数据、state(target) 与 subagent trace。</p>
      {raw_json_section}
    </section>
  </div>
</body>
</html>
"""


def parse_args() -> argparse.Namespace:
    today = datetime.now().astimezone().date()
    default_date = today.isoformat()
    default_start = today.replace(day=1).isoformat()
    default_end = default_date

    default_report_dir = PROJECT_ROOT / "user-data" / "reports"
    default_report_dir.mkdir(parents=True, exist_ok=True)

    parser = argparse.ArgumentParser(description="Generate a visual report for a Douyin target.")
    parser.add_argument("--ref", default=DEFAULT_REF, help="Douyin ref link or sec_user_id.")
    parser.add_argument("--date", default=default_date, help="Date for monitor date mode (YYYY-MM-DD).")
    parser.add_argument("--start", default=default_start, help="Start date for monitor range mode (YYYY-MM-DD).")
    parser.add_argument("--end", default=default_end, help="End date for monitor range mode (YYYY-MM-DD).")
    parser.add_argument(
        "--output-html",
        default=str(default_report_dir / DEFAULT_REPORT_BASENAME),
        help="Output HTML path.",
    )
    parser.add_argument(
        "--output-json",
        default=str(default_report_dir / DEFAULT_DATA_BASENAME),
        help="Output JSON path.",
    )
    return parser.parse_args()


def resolve_output_path(path_value: str, project_root: Path) -> Path:
    path = Path(path_value).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return path


def main() -> int:
    args = parse_args()
    project_root = PROJECT_ROOT

    target_ref = args.ref
    target_blogger_id = resolve_target_blogger_id(project_root, target_ref)

    latest_argv = [
        "python3",
        "scripts/main.py",
        "monitor",
        "latest",
        "--ref",
        target_ref,
        "--dry-run",
    ]
    date_argv = [
        "python3",
        "scripts/main.py",
        "monitor",
        "date",
        "--ref",
        target_ref,
        "--date",
        args.date,
    ]
    range_argv = [
        "python3",
        "scripts/main.py",
        "monitor",
        "range",
        "--ref",
        target_ref,
        "--start",
        args.start,
        "--end",
        args.end,
    ]
    state_argv = [
        "python3",
        "scripts/main.py",
        "state",
        "show",
        "--blogger",
        target_blogger_id,
    ]

    command_specs = [
        ("monitor_latest", latest_argv),
        ("monitor_date", date_argv),
        ("monitor_range", range_argv),
        ("state_target", state_argv),
    ]

    command_records: list[dict[str, Any]] = []
    command_payloads: dict[str, dict[str, Any] | list[Any] | None] = {}

    for key, argv in command_specs:
        record, payload = run_command(argv, project_root)
        record["key"] = key
        command_records.append(record)
        command_payloads[key] = payload

    latest_filtered = filter_monitor_result(
        command_payloads.get("monitor_latest")
        if isinstance(command_payloads.get("monitor_latest"), dict)
        else None,
        target_blogger_id,
    )
    date_filtered = filter_monitor_result(
        command_payloads.get("monitor_date")
        if isinstance(command_payloads.get("monitor_date"), dict)
        else None,
        target_blogger_id,
    )
    range_filtered = filter_monitor_result(
        command_payloads.get("monitor_range")
        if isinstance(command_payloads.get("monitor_range"), dict)
        else None,
        target_blogger_id,
    )
    state_payload = (
        command_payloads.get("state_target")
        if isinstance(command_payloads.get("state_target"), dict)
        else {}
    )

    capabilities = [
        {
            "name": "博主管理（blogger）",
            "desc": "add/remove/list/enable/disable/import/export；支持 pending list 与 retry-pending。",
        },
        {
            "name": "监控模式（monitor）",
            "desc": "latest/date/range 三种模式，支持 --all/--blogger/--ref；latest 支持 --dry-run。",
        },
        {
            "name": "状态管理（state）",
            "desc": "state show/clear/migrate/normalize-keys，可查看和维护监控状态。",
        },
        {
            "name": "输出能力",
            "desc": "统一 JSON 输出，包含 summary 指标、bloggers 结果、matched/new 视频与错误信息。",
        },
    ]

    subagent_trace = {
        "agent_id": SUBAGENT_ID,
        "generated_by": GENERATED_BY,
        "generated_at": now_iso(),
        "task_scope": f"仅针对目标博主 {target_ref} 的能力说明与实时数据展示",
        "commands": [command_text(argv) for _, argv in command_specs],
    }

    raw_sections = [
        {
            "label": "monitor latest (filtered target)",
            "payload": latest_filtered,
        },
        {
            "label": "monitor date (filtered target)",
            "payload": date_filtered,
        },
        {
            "label": "monitor range (filtered target)",
            "payload": range_filtered,
        },
        {
            "label": "state show (target blogger)",
            "payload": state_payload,
        },
        {
            "label": "subagent_trace",
            "payload": subagent_trace,
        },
    ]

    report_data: dict[str, Any] = {
        "generated_at": now_iso(),
        "target_ref": target_ref,
        "target_blogger_id": target_blogger_id,
        "subagent_trace": subagent_trace,
        "capabilities": capabilities,
        "command_records": command_records,
        "result_summaries": {
            "latest": extract_summary(latest_filtered),
            "date": extract_summary(date_filtered),
            "range": extract_summary(range_filtered),
            "state": extract_summary(state_payload if isinstance(state_payload, dict) else None),
        },
        "filtered_monitor_results": {
            "latest": latest_filtered,
            "date": date_filtered,
            "range": range_filtered,
        },
        "state_result": state_payload,
        "video_rows": collect_video_rows(latest_filtered),
        "failures": [item for item in command_records if not item.get("ok")],
        "raw_sections": raw_sections,
    }

    html_path = resolve_output_path(args.output_html, project_root)
    json_path = resolve_output_path(args.output_json, project_root)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)

    json_path.write_text(to_pretty_json(report_data), encoding="utf-8")
    html_path.write_text(build_html(report_data), encoding="utf-8")

    print(
        json.dumps(
            {
                "status": "success",
                "data_file": str(json_path),
                "report_file": str(html_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

