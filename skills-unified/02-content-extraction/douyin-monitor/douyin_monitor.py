#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
抖音博主监控 - 旧版兼容入口
新功能请优先使用 scripts/main.py。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.cli import _build_runtime
from scripts.errors import MonitorError
from scripts.output_formatter import to_json
from scripts.video_filters import resolve_date_window

DEPRECATION_START_DATE = "2026-03-28"
LEGACY_FLAGS_REMOVAL_DATE = "2026-06-30"
LEGACY_ENTRY_REMOVAL_DATE = "2026-09-30"


def build_legacy_parser() -> argparse.ArgumentParser:
    """Build the compatibility CLI parser."""
    parser = argparse.ArgumentParser(description="抖音博主监控")
    parser.add_argument("blogger_id", nargs="?", help="博主 ID 或链接")
    parser.add_argument("--batch", help="批量监控（JSON 文件路径）")
    parser.add_argument("--status", action="store_true", help="查看监控状态")
    parser.add_argument("--clear", action="store_true", help="清除监控历史")
    parser.add_argument("--after", help="检查指定日期之后的视频 (YYYY-MM-DD)")
    parser.add_argument("--date", help="检查特定日期的视频 (YYYY-MM-DD)")
    parser.add_argument("--start", help="开始日期 (YYYY-MM-DD)")
    parser.add_argument("--end", help="结束日期 (YYYY-MM-DD)")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式（默认，兼容参数，已弃用）")
    parser.add_argument("--simple", action="store_true", help="输出简化格式（仅新视频，兼容参数，已弃用）")
    return parser


def _legacy_simple_output(result: dict) -> dict:
    return {
        "has_new_video": result.get("has_new_video", False),
        "blogger_id": result.get("blogger_id"),
        "latest_video": result.get("latest_video"),
    }


def _legacy_status_output(state_store, registry_store, blogger_key: str | None) -> dict:
    def _legacy_entry(entry: dict) -> dict:
        payload = dict(entry)
        if "last_video_id" not in payload and "last_seen_video_id" in payload:
            payload["last_video_id"] = payload.get("last_seen_video_id")
        if "last_check" not in payload and "last_checked_at" in payload:
            payload["last_check"] = payload.get("last_checked_at")
        return payload

    if blogger_key:
        record = registry_store.find(blogger_key)
        blogger_id = record.blogger_id if record is not None else blogger_key
        return {
            "status": "success",
            "blogger_id": blogger_id,
            "data": _legacy_entry(state_store.get(blogger_id)),
        }
    all_state = state_store.list_all()
    return {
        "status": "success",
        "total_bloggers": len(all_state),
        "bloggers": {
            blogger_id: _legacy_entry(entry)
            for blogger_id, entry in all_state.items()
        },
    }


def _legacy_clear_output(state_store, registry_store, blogger_key: str | None) -> dict:
    if blogger_key:
        record = registry_store.find(blogger_key)
        blogger_id = record.blogger_id if record is not None else blogger_key
        state_store.clear(blogger_id)
        return {"status": "success", "message": f"已清除博主 {blogger_id} 的监控历史"}
    state_store.clear()
    return {"status": "success", "message": "已清空所有监控历史"}


def _legacy_blogger_result(blogger_result, *, mode: str) -> dict:
    if blogger_result.status != "success":
        return {
            "status": "error",
            "blogger_id": blogger_result.blogger_id,
            "message": (blogger_result.error or {}).get("message", "未知错误"),
        }

    videos = blogger_result.new_videos if mode == "latest" else blogger_result.matched_videos
    payload = {
        "status": "success",
        "blogger_id": blogger_result.blogger_id,
        "has_new_video": len(videos) > 0,
        "total_videos": len(videos),
        "videos": [video.to_dict() for video in videos],
    }
    if videos:
        payload["latest_video"] = videos[0].to_dict()
    return payload


def _legacy_batch_output(run_result, blogger_inputs: list[str], *, mode: str) -> dict:
    mapping = {result.blogger_id: result for result in run_result.bloggers}
    results = []
    for blogger_input in blogger_inputs:
        matched = next(
            (result for result in run_result.bloggers if blogger_input in {result.alias, result.blogger_id}),
            None,
        )
        if matched is None:
            matched = mapping.get(blogger_input)
        if matched is None:
            results.append({"blogger_id": blogger_input, "has_new_video": False, "status": "error"})
            continue
        legacy = _legacy_blogger_result(matched, mode=mode)
        results.append(
            {
                "blogger_id": blogger_input,
                "has_new_video": legacy.get("has_new_video", False),
                "status": legacy.get("status", "error"),
            }
        )
    return {"status": "success", "count": len(blogger_inputs), "results": results}


def _build_migration_hint(args: argparse.Namespace) -> str:
    command = "python scripts/main.py"
    if args.status:
        if args.blogger_id:
            return f"{command} state show --blogger {args.blogger_id}"
        return f"{command} state show"
    if args.clear:
        if args.blogger_id:
            return f"{command} state clear --blogger {args.blogger_id}"
        return f"{command} state clear --all"
    if args.batch:
        return (
            f"{command} blogger import --file {args.batch} && "
            f"{command} monitor latest --all"
        )
    if args.blogger_id and args.date:
        return f"{command} monitor date --date {args.date} --ref {args.blogger_id}"
    if args.blogger_id and (args.after or args.start or args.end):
        start_value = args.after or args.start or "<YYYY-MM-DD>"
        end_value = args.end or "<YYYY-MM-DD>"
        return f"{command} monitor range --start {start_value} --end {end_value} --ref {args.blogger_id}"
    if args.blogger_id:
        return f"{command} monitor latest --ref {args.blogger_id}"
    return f"{command} --help"


def _print_deprecation_warnings(args: argparse.Namespace) -> None:
    print(
        (
            "[DEPRECATION] `douyin_monitor.py` 已于 "
            f"{DEPRECATION_START_DATE} 进入弃用期，将在 {LEGACY_ENTRY_REMOVAL_DATE} 后移除。"
        ),
        file=sys.stderr,
    )
    print(
        (
            "[MIGRATION] 请切换到 `scripts/main.py`。"
            f"建议命令：{_build_migration_hint(args)}"
        ),
        file=sys.stderr,
    )
    print(
        (
            "[TIMELINE] 兼容参数 `--simple/--json` 在 "
            f"{LEGACY_FLAGS_REMOVAL_DATE} 前继续保留；{LEGACY_ENTRY_REMOVAL_DATE} 后不再保证兼容。"
        ),
        file=sys.stderr,
    )
    if args.simple:
        print(
            (
                "[DEPRECATION] `--simple` 将在 "
                f"{LEGACY_FLAGS_REMOVAL_DATE} 后移除。"
                "迁移建议：使用 `python scripts/main.py ... | jq ...` 生成简化字段。"
            ),
            file=sys.stderr,
        )
    if args.json:
        print(
            (
                "[DEPRECATION] `--json` 已为默认行为且即将移除，"
                f"请在 {LEGACY_FLAGS_REMOVAL_DATE} 前从调用脚本中删除该参数。"
            ),
            file=sys.stderr,
        )


def main() -> None:
    """Run the compatibility CLI."""
    parser = build_legacy_parser()
    args = parser.parse_args()

    try:
        _print_deprecation_warnings(args)
        _, registry_store, state_store, _, service = _build_runtime()

        if args.status:
            print(to_json(_legacy_status_output(state_store, registry_store, args.blogger_id)))
            return

        if args.clear:
            print(to_json(_legacy_clear_output(state_store, registry_store, args.blogger_id)))
            return

        if args.batch:
            with open(args.batch, "r", encoding="utf-8") as file_obj:
                blogger_inputs = json.load(file_obj)
            mode, run_result = _run_monitor(service, direct_refs=blogger_inputs, args=args)
            print(to_json(_legacy_batch_output(run_result, blogger_inputs, mode=mode)))
            return

        if args.blogger_id:
            mode, run_result = _run_monitor(service, direct_refs=[args.blogger_id], args=args)
            blogger_result = run_result.bloggers[0] if run_result.bloggers else None
            if blogger_result is None:
                raise MonitorError("invalid_input", "No blogger result available.")
            legacy = _legacy_blogger_result(blogger_result, mode=mode)
            if args.simple and legacy.get("has_new_video"):
                legacy = _legacy_simple_output(legacy)
            print(to_json(legacy))
            return

        parser.print_help()
    except MonitorError as exc:
        print(to_json({"status": "error", "message": exc.message, "error": exc.to_dict()}))


def _run_monitor(service, *, direct_refs: list[str], args) -> tuple[str, object]:
    if args.date:
        start_date, end_date = resolve_date_window(date_str=args.date)
        return (
            "date",
            service.monitor_range(
                start_date=start_date,
                end_date=end_date,
                direct_refs=direct_refs,
            ),
        )
    if args.after or args.start or args.end:
        start_date, end_date = resolve_date_window(
            start_str=args.after or args.start,
            end_str=args.end,
        )
        return (
            "range",
            service.monitor_range(
                start_date=start_date,
                end_date=end_date,
                direct_refs=direct_refs,
            ),
        )
    return ("latest", service.monitor_latest(direct_refs=direct_refs, dry_run=False))


if __name__ == "__main__":
    main()
