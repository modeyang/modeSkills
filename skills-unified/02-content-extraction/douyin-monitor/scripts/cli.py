#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Command-line interface for douyin-monitor."""

from __future__ import annotations

import argparse
import atexit
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Sequence

from scripts.config import load_app_config
from scripts.sqlite_store import SQLiteStore, DEFAULT_MAX_EXTRACT_FAIL
from scripts.douyin_client import DouyinClient
from scripts.errors import MonitorError
from scripts.models import RunResult
from scripts.monitor_service import MonitorService
from scripts.output_formatter import to_json
from scripts.registry_store import RegistryStore
from scripts.state_store import StateStore
from scripts.store_utils import advisory_lock, read_json, write_json_atomic
from scripts.video_filters import resolve_date_window

# 同一视频作品提取失败达到该次数后停止解析（见 sqlite_store.DEFAULT_MAX_EXTRACT_FAIL）
MAX_EXTRACT_FAIL = DEFAULT_MAX_EXTRACT_FAIL


def _is_image_note_error(item: dict) -> bool:
    """判断提取失败是否为抖音「图文笔记」形态（图片非视频流，语音转写必然失败）。

    douyin-parser 对图文笔记统一报错：`❌ 这是图文笔记，请使用 parse_image_note 方法`。
    此类内容走语音转写通道永远失败，反复重试只会消耗 token，故归类 skipped
    （标记已处理 + 重置失败计数，不再进入重试队列）。
    """
    mp = item.get("metadata_path")
    if not mp:
        return False
    try:
        meta = json.loads(Path(mp).read_text(encoding="utf-8"))
    except Exception:
        return False
    for key in ("transcribe", "parse"):
        err = str(meta.get(key, {}).get("error", ""))
        if "图文笔记" in err:
            return True
    return False


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI parser."""
    parser = argparse.ArgumentParser(description="抖音博主管理与批量监控")
    parser.add_argument(
        "--backend",
        choices=["json", "sqlite"],
        default="sqlite",
        help="存储后端：sqlite（默认）或 json（兼容模式）",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    blogger_parser = subparsers.add_parser("blogger", help="管理监听博主")
    blogger_subparsers = blogger_parser.add_subparsers(dest="blogger_command", required=True)

    blogger_add = blogger_subparsers.add_parser("add", help="添加监听博主")
    blogger_add.add_argument("ref", help="博主链接或 sec_user_id")
    blogger_add.add_argument("--alias", help="自定义别名")
    blogger_add.add_argument("--tag", action="append", default=[], help="重复添加标签")
    blogger_add.add_argument(
        "--sync-days",
        type=int,
        default=30,
        help="添加后默认同步最近 N 天作品（默认 30，0 表示不自动同步）",
    )

    blogger_parse_ref = blogger_subparsers.add_parser(
        "parse-ref",
        help="从视频链接解析博主信息（支持短链接/v.douyin.com），不解码图文笔记",
    )
    blogger_parse_ref.add_argument("ref", help="视频链接（短链接、视频页、分享文本均可）")
    blogger_parse_ref.add_argument("--add", metavar="ALIAS", help="解析成功后自动添加到监听列表，使用指定别名")
    blogger_parse_ref.add_argument("--tag", action="append", default=[], help="重复添加标签")
    blogger_parse_ref.add_argument(
        "--sync-days",
        type=int,
        default=30,
        help="--add 添加成功后默认同步最近 N 天作品（默认 30，0 表示不自动同步）",
    )

    blogger_remove = blogger_subparsers.add_parser("remove", help="移除监听博主")
    blogger_remove.add_argument("key", help="alias、blogger_id 或 source_ref")

    blogger_list = blogger_subparsers.add_parser("list", help="列出监听博主")
    blogger_list.add_argument("--enabled-only", action="store_true", help="仅显示启用项")

    blogger_enable = blogger_subparsers.add_parser("enable", help="启用监听博主")
    blogger_enable.add_argument("key", help="alias、blogger_id 或 source_ref")

    blogger_disable = blogger_subparsers.add_parser("disable", help="禁用监听博主")
    blogger_disable.add_argument("key", help="alias、blogger_id 或 source_ref")

    blogger_import = blogger_subparsers.add_parser("import", help="从 JSON 文件导入监听博主")
    blogger_import.add_argument("--file", required=True, help="导入文件路径")
    blogger_import.add_argument("--replace", action="store_true", help="先清空注册表再导入")
    blogger_import.add_argument("--pending-file", help="导入失败待处理队列文件路径")

    blogger_export = blogger_subparsers.add_parser("export", help="导出监听博主到 JSON 文件")
    blogger_export.add_argument("--file", required=True, help="导出文件路径")

    blogger_pending = blogger_subparsers.add_parser("pending", help="查看导入待处理队列")
    blogger_pending_subparsers = blogger_pending.add_subparsers(dest="pending_command", required=True)

    blogger_pending_list = blogger_pending_subparsers.add_parser("list", help="列出待处理短链")
    blogger_pending_list.add_argument("--pending-file", help="待处理队列文件路径")

    blogger_retry_pending = blogger_subparsers.add_parser("retry-pending", help="重试导入待处理短链")
    blogger_retry_pending.add_argument("--pending-file", help="待处理队列文件路径")

    blogger_refresh_profiles = blogger_subparsers.add_parser(
        "refresh-profiles", help="批量获取博主介绍（signature）并更新到数据库"
    )
    blogger_refresh_profiles.add_argument(
        "--all", action="store_true", dest="refresh_all",
        help="刷新所有博主（默认只刷新介绍为空的）",
    )

    state_parser = subparsers.add_parser("state", help="查看或清理监控状态")
    state_subparsers = state_parser.add_subparsers(dest="state_command", required=True)

    state_show = state_subparsers.add_parser("show", help="查看监控状态")
    state_show.add_argument("--blogger", action="append", default=[], help="重复传入 alias 或 blogger_id")

    state_clear = state_subparsers.add_parser("clear", help="清理监控状态")
    state_clear.add_argument("--blogger", action="append", default=[], help="重复传入 alias 或 blogger_id")
    state_clear.add_argument("--all", action="store_true", help="清空所有状态")

    state_migrate = state_subparsers.add_parser("migrate", help="迁移旧版状态字段到新版结构")
    state_migrate.add_argument("--apply", action="store_true", help="实际写回迁移结果")

    state_normalize = state_subparsers.add_parser("normalize-keys", help="将状态键标准化为 blogger_id")
    state_normalize.add_argument("--apply", action="store_true", help="实际写回标准化结果")

    monitor_parser = subparsers.add_parser("monitor", help="执行批量监控")
    monitor_subparsers = monitor_parser.add_subparsers(dest="monitor_command", required=True)

    latest = monitor_subparsers.add_parser("latest", help="检查最新作品")
    _add_monitor_selection_args(latest)
    latest.add_argument("--dry-run", action="store_true", help="只检查，不更新状态")

    date_parser = monitor_subparsers.add_parser("date", help="检查指定日期的作品")
    _add_monitor_selection_args(date_parser)
    date_parser.add_argument("--date", required=True, help="日期，格式 YYYY-MM-DD")

    range_parser = monitor_subparsers.add_parser("range", help="检查日期范围内的作品")
    _add_monitor_selection_args(range_parser)
    range_parser.add_argument("--start", required=True, help="开始日期，格式 YYYY-MM-DD")
    range_parser.add_argument("--end", required=True, help="结束日期，格式 YYYY-MM-DD")

    extract_parser = monitor_subparsers.add_parser("extract", help="提取视频内容（解析+转写）保存到本地")
    extract_parser.add_argument("--video", action="append", default=[], help="指定 video_id 提取")
    extract_parser.add_argument("--blogger", action="append", default=[], help="提取指定博主的未处理视频")
    extract_parser.add_argument("--all", action="store_true", help="提取所有未处理视频")
    extract_parser.add_argument("--limit", type=int, default=10, help="最多提取数量（默认 10）")

    return parser


def _add_monitor_selection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--all", action="store_true", help="检查所有启用的博主")
    parser.add_argument("--blogger", action="append", default=[], help="重复传入 alias 或 blogger_id")
    parser.add_argument("--ref", action="append", default=[], help="直接传入链接或 sec_user_id，不写入注册表")


def _build_runtime(backend: str = "json"):
    config = load_app_config()
    registry_store = RegistryStore(config.registry_file)
    state_store = StateStore(config.state_file)
    sqlite_store = SQLiteStore(config.sqlite_file) if backend == "sqlite" else None
    client = DouyinClient(
        cookie=config.cookie,
        user_agent=config.user_agent,
        timeout=config.request_timeout_seconds,
        fetch_mode=config.fetch_mode,
        bsk_bin=config.bsk_bin or None,
    )
    # 浏览器通道会开启 bsk 会话，进程退出前确保回收，避免占用用户 Chrome。
    atexit.register(client.close)
    service = MonitorService(
        config=config,
        registry_store=registry_store,
        state_store=state_store,
        douyin_client=client,
        sqlite_store=sqlite_store,
    )
    return config, registry_store, state_store, sqlite_store, client, service


def _initial_sync_new_blogger(
    service: MonitorService,
    sqlite_store: SQLiteStore | None,
    blogger_key: str,
    sync_days: int,
) -> dict | None:
    """添加博主后默认同步最近 N 天作品并入库。

    - sync_days <= 0 时跳过（不自动同步）。
    - 窗口为 [今天 - (N-1) 天, 明天)，含今天，与 monitor range 的排他 end 语义一致。
    - SQLite 后端会将匹配视频 upsert 到 videos 表；JSON 后端仅打印结果。
    """
    if sync_days <= 0:
        return None
    today = datetime.now().date()
    start = today - timedelta(days=sync_days - 1)
    end = today + timedelta(days=1)
    try:
        result = service.monitor_range(
            start_date=datetime.combine(start, datetime.min.time()),
            end_date=datetime.combine(end, datetime.min.time()),
            blogger_keys=[blogger_key],
        )
    except MonitorError as exc:
        return {"error": {"code": exc.code, "message": exc.message}}

    summary: dict = {"window": f"{start.isoformat()} ~ {today.isoformat()}", "synced_videos": 0}
    for br in result.bloggers:
        if br.status != "success":
            summary["error"] = br.error or {"code": "sync_failed", "message": "initial sync failed"}
            if br.status != "partial":
                continue
        matched = br.matched_videos or []
        if matched and sqlite_store:
            blogger_record = sqlite_store.blogger_find(br.blogger_id)
            if blogger_record:
                sqlite_store.video_upsert_batch(br.blogger_id, matched)
        summary["synced_videos"] += len(matched)
    return summary


def run_cli(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and print JSON output to stdout."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        config, registry_store, state_store, sqlite_store, client, service = _build_runtime(args.backend)

        if args.command == "blogger":
            # 统一存储访问接口（JSON store 或 SQLite store）
            blog_store = sqlite_store if sqlite_store else registry_store

            if args.blogger_command == "add":
                blogger_id = client.resolve_blogger_id(args.ref)
                alias = args.alias or blogger_id
                if sqlite_store:
                    record = sqlite_store.blogger_add(
                        blogger_id=blogger_id,
                        alias=alias,
                        source_ref=args.ref,
                        tags=args.tag,
                    )
                else:
                    record = registry_store.add(
                        blogger_id=blogger_id,
                        alias=alias,
                        source_ref=args.ref,
                        tags=args.tag,
                    )
                out: dict = {"status": "success", "blogger": record.to_dict()}
                initial_sync = _initial_sync_new_blogger(service, sqlite_store, blogger_id, args.sync_days)
                if initial_sync is not None:
                    out["initial_sync"] = initial_sync
                print(to_json(out))
                return 0

            if args.blogger_command == "parse-ref":
                blogger_info = client.resolve_blogger_from_video(args.ref)
                result = {
                    "status": "success",
                    "platform": "douyin",
                    "sec_uid": blogger_info["sec_uid"],
                    "nickname": blogger_info["nickname"],
                    "video_id": blogger_info["video_id"],
                    "title": blogger_info["title"],
                    "added": False,
                }
                if args.add is not None:
                    alias = args.add
                    if sqlite_store:
                        record = sqlite_store.blogger_add(
                            blogger_id=blogger_info["sec_uid"],
                            alias=alias,
                            source_ref=args.ref,
                            tags=args.tag,
                        )
                    else:
                        record = registry_store.add(
                            blogger_id=blogger_info["sec_uid"],
                            alias=alias,
                            source_ref=args.ref,
                            tags=args.tag,
                        )
                    result["added"] = True
                    result["blogger"] = record.to_dict()
                    initial_sync = _initial_sync_new_blogger(
                        service, sqlite_store, blogger_info["sec_uid"], args.sync_days
                    )
                    if initial_sync is not None:
                        result["initial_sync"] = initial_sync
                print(to_json(result))
                return 0

            if args.blogger_command == "remove":
                if sqlite_store:
                    removed = sqlite_store.blogger_remove(args.key)
                else:
                    removed = registry_store.remove(args.key)
                print(to_json({"status": "success", "removed": removed.to_dict()}))
                return 0

            if args.blogger_command == "list":
                if sqlite_store:
                    bloggers = sqlite_store.blogger_list(enabled_only=args.enabled_only)
                else:
                    bloggers = registry_store.list(enabled_only=args.enabled_only)
                print(
                    to_json(
                        {
                            "status": "success",
                            "total_bloggers": len(bloggers),
                            "bloggers": [blogger.to_dict() for blogger in bloggers],
                        }
                    )
                )
                return 0

            if args.blogger_command == "enable":
                if sqlite_store:
                    enabled = sqlite_store.blogger_set_enabled(args.key, True)
                else:
                    enabled = registry_store.set_enabled(args.key, True)
                print(to_json({"status": "success", "blogger": enabled.to_dict()}))
                return 0

            if args.blogger_command == "disable":
                if sqlite_store:
                    disabled = sqlite_store.blogger_set_enabled(args.key, False)
                else:
                    disabled = registry_store.set_enabled(args.key, False)
                print(to_json({"status": "success", "blogger": disabled.to_dict()}))
                return 0

            if args.blogger_command == "refresh-profiles":
                if not sqlite_store:
                    print(to_json({"status": "error", "message": "refresh-profiles requires sqlite backend"}))
                    return 1
                bloggers = sqlite_store.blogger_list()
                updated = 0
                failed = 0
                for b in bloggers:
                    if not args.refresh_all and b.description:
                        continue
                    profile = client.fetch_blogger_profile(b.blogger_id)
                    sig = profile.get("signature", "")
                    if sig:
                        sqlite_store.blogger_update(b.blogger_id, description=sig)
                        updated += 1
                    else:
                        failed += 1
                print(to_json({"status": "success", "updated": updated, "failed_or_empty": failed, "total": len(bloggers)}))
                return 0

            if args.blogger_command == "import":
                summary = _import_bloggers_from_file(
                    file_path=Path(args.file),
                    replace=args.replace,
                    registry_store=registry_store,
                    sqlite_store=sqlite_store,
                    client=client,
                    pending_file=Path(args.pending_file) if args.pending_file else config.pending_imports_file,
                )
                print(to_json({"status": "success", **summary}))
                return 0

            if args.blogger_command == "export":
                if sqlite_store:
                    exported = sqlite_store.blogger_export()
                else:
                    exported = registry_store.export()
                write_json_atomic(Path(args.file), exported)
                print(
                    to_json(
                        {
                            "status": "success",
                            "file": str(Path(args.file)),
                            "total_bloggers": len(exported),
                        }
                    )
                )
                return 0

            if args.blogger_command == "pending":
                pending_file = Path(args.pending_file) if args.pending_file else config.pending_imports_file
                if args.pending_command == "list":
                    pending_items = _read_pending_items(pending_file)
                    print(
                        to_json(
                            {
                                "status": "success",
                                "pending_file": str(pending_file),
                                "total_pending": len(pending_items),
                                "items": pending_items,
                            }
                        )
                    )
                    return 0

            if args.blogger_command == "retry-pending":
                pending_file = Path(args.pending_file) if args.pending_file else config.pending_imports_file
                summary = _retry_pending_items(
                    pending_file=pending_file,
                    registry_store=registry_store,
                    client=client,
                )
                print(to_json({"status": "success", **summary}))
                return 0

        if args.command == "state":
            if args.state_command == "show":
                if sqlite_store:
                    filtered_state = sqlite_store.state_list_all()
                    # filter by blogger keys if provided
                    if args.blogger:
                        filtered_state = {
                            k: v for k, v in filtered_state.items()
                            if any(k == _resolve_state_key(key, registry_store) for key in args.blogger)
                        }
                else:
                    filtered_state = _filter_state(state_store.list_all(), registry_store, args.blogger)
                print(
                    to_json(
                        {
                            "status": "success",
                            "total_bloggers": len(filtered_state),
                            "state": filtered_state,
                        }
                    )
                )
                return 0

            if args.state_command == "clear":
                if sqlite_store:
                    if args.all:
                        sqlite_store.state_clear()
                        print(to_json({"status": "success", "cleared_all": True, "cleared": []}))
                        return 0
                    if not args.blogger:
                        raise MonitorError("invalid_input", "Use --all or pass at least one --blogger.")
                    cleared: list[str] = []
                    for key in args.blogger:
                        blogger_id = _resolve_state_key(key, registry_store)
                        sqlite_store.state_clear(blogger_id)
                        cleared.append(blogger_id)
                    print(to_json({"status": "success", "cleared_all": False, "cleared": cleared}))
                    return 0
                else:
                    if args.all:
                        state_store.clear()
                        print(to_json({"status": "success", "cleared_all": True, "cleared": []}))
                        return 0
                    if not args.blogger:
                        raise MonitorError("invalid_input", "Use --all or pass at least one --blogger.")
                    cleared: list[str] = []
                    for key in args.blogger:
                        blogger_id = _resolve_state_key(key, registry_store)
                        state_store.clear(blogger_id)
                        cleared.append(blogger_id)
                    print(to_json({"status": "success", "cleared_all": False, "cleared": cleared}))
                    return 0

            if args.state_command == "migrate":
                summary = state_store.migrate_legacy(apply=args.apply)
                print(to_json({"status": "success", **summary}))
                return 0

            if args.state_command == "normalize-keys":
                summary = state_store.normalize_keys(
                    resolve_key=lambda key: _resolve_canonical_state_key(key, registry_store, client),
                    apply=args.apply,
                )
                print(to_json({"status": "success", **summary}))
                return 0

        if args.command == "monitor":
            # SQLite 模式下先采集所有视频到数据库
            if args.monitor_command == "latest":
                result = service.monitor_latest(
                    blogger_keys=args.blogger,
                    direct_refs=args.ref,
                    all_selected=args.all,
                    dry_run=args.dry_run,
                )
                # SQLite 后端：保存视频记录
                if sqlite_store and not args.dry_run:
                    for br in result.bloggers:
                        if br.status in {"success", "partial"} and br.matched_videos:
                            blogger_record = (sqlite_store.blogger_find(br.blogger_id)
                                             or RegistryStore(config.registry_file).find(br.blogger_id))
                            if blogger_record:
                                sqlite_store.video_upsert_batch(br.blogger_id, br.matched_videos)
                print(to_json(_run_result_to_dict(result)))
                return 0

            if args.monitor_command == "date":
                start_date, end_date = resolve_date_window(date_str=args.date)
                result = service.monitor_range(
                    start_date=start_date,
                    end_date=end_date,
                    blogger_keys=args.blogger,
                    direct_refs=args.ref,
                    all_selected=args.all,
                )
                # SQLite 后端：保存视频记录
                if sqlite_store:
                    for br in result.bloggers:
                        if br.status in {"success", "partial"} and br.matched_videos:
                            blogger_record = (sqlite_store.blogger_find(br.blogger_id)
                                             or RegistryStore(config.registry_file).find(br.blogger_id))
                            if blogger_record:
                                sqlite_store.video_upsert_batch(br.blogger_id, br.matched_videos)
                result.mode = "date"
                print(to_json(_run_result_to_dict(result)))
                return 0

            if args.monitor_command == "range":
                start_date, end_date = resolve_date_window(
                    start_str=args.start,
                    end_str=args.end,
                )
                result = service.monitor_range(
                    start_date=start_date,
                    end_date=end_date,
                    blogger_keys=args.blogger,
                    direct_refs=args.ref,
                    all_selected=args.all,
                )
                # SQLite 后端：保存视频记录
                if sqlite_store:
                    for br in result.bloggers:
                        if br.status in {"success", "partial"} and br.matched_videos:
                            blogger_record = (sqlite_store.blogger_find(br.blogger_id)
                                             or RegistryStore(config.registry_file).find(br.blogger_id))
                            if blogger_record:
                                sqlite_store.video_upsert_batch(br.blogger_id, br.matched_videos)
                result.mode = "range"
                print(to_json(_run_result_to_dict(result)))
                return 0

            if args.monitor_command == "extract":
                return _handle_extract(args, config, sqlite_store, registry_store)

        raise MonitorError("invalid_input", "Unsupported command combination.")
    except MonitorError as exc:
        print(to_json({"status": "error", "error": exc.to_dict()}))
        return 1


def _run_result_to_dict(run_result: RunResult) -> dict:
    return run_result.to_dict()


def _handle_extract(args, config, sqlite_store, registry_store) -> int:
    """Handle the monitor extract subcommand."""
    from scripts.content_extractor import ContentExtractor

    extractor = ContentExtractor(
        output_dir=config.runtime_dir / "extracted",
        log_file=config.log_file,
    )

    videos_to_extract: list[dict[str, str]] = []

    if args.video:
        # Extract specific video IDs
        if sqlite_store is None:
            raise MonitorError("invalid_input", "extract --video requires sqlite backend.")
        for vid in args.video:
            row = sqlite_store.video_get(vid)
            if row is None:
                raise MonitorError("video_not_found", f"Video not found: {vid}")
            videos_to_extract.append({"video_id": vid, "share_url": row["share_url"]})
    elif args.blogger or args.all:
        # Extract unprocessed videos for bloggers
        if sqlite_store is None:
            raise MonitorError("invalid_input", "extract --blogger/--all requires sqlite backend.")
        # 一次性迁移：磁盘上已存在失败 metadata 的未处理视频，失败计数记为 1，
        # 使历史失败计入重试上限（失败 >= MAX_EXTRACT_FAIL 后不再尝试）。
        sqlite_store.video_init_extract_fail_counts(config.runtime_dir / "extracted")
        blogger_ids = None if args.all else args.blogger
        # --all 时：①只处理 3 天内发布的作品（超过 3 天的历史作品不做解析入库）；
        # ②拉取全部未处理视频（不过早应用 limit），在内存中按博主标签过滤后再截取 limit
        since_ts = None
        if args.all:
            since_ts = int(time.time()) - 3 * 86400
        unprocessed = sqlite_store.unprocessed_videos(
            blogger_ids=blogger_ids,
            since_timestamp=since_ts,
            limit=None if args.all else args.limit,
            max_fail_count=MAX_EXTRACT_FAIL,
        )
        if args.all:
            # 仅提取投资/财经相关标签博主的视频：
            # 博主所有 tags 均命中非投资标签集合（纯 AI/技术类，如 ai/agent/深度研究）→ 跳过（只同步不入库）
            NON_INVEST_TAGS = {"ai", "agent", "ai理论", "ai应用", "深度研究", "人工智能", "ai科普"}
            filtered = []
            for v in unprocessed:
                vtags = [str(t).strip().lower() for t in (v.get("tags") or [])]
                if vtags and all(t in NON_INVEST_TAGS for t in vtags):
                    continue
                filtered.append(v)
            if args.limit:
                filtered = filtered[: args.limit]
            unprocessed = filtered
        videos_to_extract = [
            {"video_id": v["video_id"], "share_url": v["share_url"]}
            for v in unprocessed
        ]
    else:
        raise MonitorError("invalid_input", "Use --video, --blogger, or --all to select videos.")

    if not videos_to_extract:
        print(to_json({"status": "success", "message": "No videos to extract.", "total": 0, "succeeded": 0, "failed": 0, "results": []}))
        return 0

    batch_result = extractor.extract_batch(videos_to_extract)

    # Mark successfully extracted videos as processed; failed videos increment
    # extract_fail_count and stop being retried once the cap is reached.
    # partial_success（解析成功但转录失败）也计入失败，因为它同样消耗 token
    # 且未产出 transcript，需要重试。
    if sqlite_store:
        for item in batch_result["results"]:
            status = item.get("status")
            video_id = item.get("video_id", "")
            if not video_id:
                continue
            # 图文笔记（图片形态，非视频流）：语音转写通道必然失败，
            # 归类 skipped 标记已处理并重置失败计数，不消耗 token 无效重试。
            if status in ("error", "partial_success") and _is_image_note_error(item):
                sqlite_store.video_mark_processed(video_id)
                sqlite_store.video_reset_extract_fail(video_id)
                item["status"] = "skipped"
                item["reason"] = "image_note"
                continue
            if status in ("success", "skipped"):
                sqlite_store.video_mark_processed(video_id)
                sqlite_store.video_reset_extract_fail(video_id)
            elif status in ("error", "partial_success"):
                fail_count = sqlite_store.video_increment_extract_fail(video_id)
                item["extract_fail_count"] = fail_count
                if fail_count >= MAX_EXTRACT_FAIL:
                    # 达到重试上限：标记为已处理（放弃），停止后续解析
                    sqlite_store.video_mark_processed(video_id)
                    item["stopped"] = True

    print(to_json({"status": "success", **batch_result}))
    return 0


def _resolve_state_key(key: str, registry_store: RegistryStore) -> str:
    record = registry_store.find(key)
    if record is not None:
        return record.blogger_id
    return key


def _filter_state(
    state: dict[str, dict[str, object]],
    registry_store: RegistryStore,
    blogger_keys: list[str],
) -> dict[str, dict[str, object]]:
    if not blogger_keys:
        return state

    filtered: dict[str, dict[str, object]] = {}
    for key in blogger_keys:
        blogger_id = _resolve_state_key(key, registry_store)
        if blogger_id in state:
            filtered[blogger_id] = state[blogger_id]
    return filtered


def _import_bloggers_from_file(
    *,
    file_path: Path,
    replace: bool,
    registry_store: RegistryStore,
    sqlite_store: SQLiteStore | None,
    client: DouyinClient,
    pending_file: Path | None,
) -> dict[str, object]:
    if not file_path.exists():
        raise MonitorError("invalid_input", f"Import file not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as file_obj:
        payload = json.load(file_obj)
    if not isinstance(payload, list):
        raise MonitorError("invalid_input", "Import file must be a JSON array.")

    resolved_items: list[dict[str, object]] = []
    errors: list[dict[str, str]] = []
    pending: list[dict[str, str]] = []

    for idx, item in enumerate(payload):
        try:
            ref, alias, tags, enabled = _parse_import_item(item)
            blogger_id = client.resolve_blogger_id(ref)
            resolved_items.append(
                {
                    "blogger_id": blogger_id,
                    "alias": alias or blogger_id,
                    "source_ref": ref,
                    "tags": tags,
                    "enabled": enabled,
                }
            )
        except MonitorError as exc:
            errors.append(
                {
                    "index": str(idx),
                    "code": exc.code,
                    "message": exc.message,
                }
            )
            if _should_queue_pending(item, exc):
                pending.append(
                    {
                        "index": str(idx),
                        "ref": _extract_import_ref(item),
                        "code": exc.code,
                        "message": exc.message,
                    }
                )

    if sqlite_store:
        import_result = sqlite_store.blogger_import_batch(resolved_items, replace=replace)
    else:
        import_result = registry_store.import_batch(resolved_items, replace=replace)

    pending_written = 0
    if pending_file is not None and pending:
        pending_written = _append_pending_items(pending_file, pending)

    return {
        "file": str(file_path),
        "replace_mode": replace,
        "total_items": len(payload),
        "imported": import_result["imported"],
        "skipped": import_result["skipped"],
        "pending_written": pending_written,
        "pending_file": str(pending_file) if pending_file is not None else None,
        "errors": errors,
    }


def _parse_import_item(item: object) -> tuple[str, str | None, list[str], bool]:
    if isinstance(item, str):
        return item, None, [], True
    if not isinstance(item, dict):
        raise MonitorError("invalid_input", "Import item must be a string or object.")

    ref = item.get("ref") or item.get("source_ref") or item.get("blogger_id")
    if not isinstance(ref, str) or not ref.strip():
        raise MonitorError("invalid_input", "Import item is missing ref/source_ref/blogger_id.")

    alias = item.get("alias")
    if alias is not None and not isinstance(alias, str):
        raise MonitorError("invalid_input", "alias must be a string.")

    tags = item.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise MonitorError("invalid_input", "tags must be an array of strings.")

    enabled = item.get("enabled", True)
    if not isinstance(enabled, bool):
        raise MonitorError("invalid_input", "enabled must be true or false.")

    return ref.strip(), alias.strip() if isinstance(alias, str) else None, tags, enabled


def _extract_import_ref(item: object) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        ref = item.get("ref") or item.get("source_ref") or item.get("blogger_id")
        if isinstance(ref, str):
            return ref
    return ""


def _should_queue_pending(item: object, exc: MonitorError) -> bool:
    ref = _extract_import_ref(item)
    if not ref.startswith("http"):
        return False
    return exc.code in {"invalid_input", "network_error"}


def _append_pending_items(file_path: Path, items: list[dict[str, str]]) -> int:
    lock_path = _pending_lock_path(file_path)
    with advisory_lock(lock_path):
        existing = _read_pending_items_unlocked(file_path)
        existing_refs = {entry.get("ref") for entry in existing if isinstance(entry, dict)}
        appended = 0
        for item in items:
            ref = item.get("ref")
            if not ref or ref in existing_refs:
                continue
            existing.append(item)
            existing_refs.add(ref)
            appended += 1
        write_json_atomic(file_path, existing)
    return appended


def _read_pending_items(file_path: Path) -> list[dict[str, str]]:
    with advisory_lock(_pending_lock_path(file_path)):
        return _read_pending_items_unlocked(file_path)


def _write_pending_items(file_path: Path, items: list[dict[str, str]]) -> None:
    with advisory_lock(_pending_lock_path(file_path)):
        write_json_atomic(file_path, items)


def _retry_pending_items(
    *,
    pending_file: Path,
    registry_store: RegistryStore,
    client: DouyinClient,
) -> dict[str, object]:
    pending_items = _read_pending_items(pending_file)
    pending_refs = {item.get("ref", "") for item in pending_items if isinstance(item, dict)}
    remaining: list[dict[str, str]] = []
    retried = 0
    resolved = 0
    skipped = 0

    for item in pending_items:
        ref = item.get("ref", "")
        if not ref:
            skipped += 1
            continue
        retried += 1
        try:
            blogger_id = client.resolve_blogger_id(ref)
            try:
                registry_store.add(
                    blogger_id=blogger_id,
                    alias=blogger_id,
                    source_ref=ref,
                    tags=[],
                )
            except MonitorError as exc:
                if exc.code not in {"duplicate_alias", "duplicate_blogger"}:
                    raise
            resolved += 1
        except MonitorError as exc:
            updated_item = dict(item)
            updated_item["code"] = exc.code
            updated_item["message"] = exc.message
            remaining.append(updated_item)

    remaining = _prune_pending_items_with_registry(remaining, registry_store)
    final_pending_count = len(remaining)
    with advisory_lock(_pending_lock_path(pending_file)):
        latest_pending = _read_pending_items_unlocked(pending_file)
        carry_over = [
            item
            for item in latest_pending
            if isinstance(item, dict) and item.get("ref", "") not in pending_refs
        ]
        final_items = _prune_pending_items_with_registry(remaining + carry_over, registry_store)
        _write_pending_items_unlocked(pending_file, final_items)
        final_pending_count = len(final_items)

    return {
        "pending_file": str(pending_file),
        "retried": retried,
        "resolved": resolved,
        "remaining": final_pending_count,
        "skipped": skipped,
    }


def _pending_lock_path(file_path: Path) -> Path:
    return file_path.with_suffix(file_path.suffix + ".lock")


def _read_pending_items_unlocked(file_path: Path) -> list[dict[str, str]]:
    data = read_json(file_path, [])
    if not isinstance(data, list):
        write_json_atomic(file_path, [])
        return []
    normalized = [item for item in data if isinstance(item, dict)]
    if len(normalized) != len(data):
        write_json_atomic(file_path, normalized)
    return normalized


def _write_pending_items_unlocked(file_path: Path, items: list[dict[str, str]]) -> None:
    write_json_atomic(file_path, items)


def _prune_pending_items_with_registry(
    items: list[dict[str, str]],
    registry_store: RegistryStore,
) -> list[dict[str, str]]:
    pruned: list[dict[str, str]] = []
    for item in items:
        ref = item.get("ref", "")
        if ref and registry_store.find(ref) is not None:
            continue
        pruned.append(item)
    return pruned


def _resolve_canonical_state_key(
    key: str,
    registry_store: RegistryStore,
    client: DouyinClient,
) -> str | None:
    record = registry_store.find(key)
    if record is not None:
        return record.blogger_id
    if not key.startswith("http"):
        return key
    try:
        return client.resolve_blogger_id(key)
    except MonitorError:
        return None
