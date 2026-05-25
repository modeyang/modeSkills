#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""一次性迁移脚本：将 JSON 文件（bloggers.json + state.json）迁移到 SQLite。

用法：
    uv run python scripts/migrate_json_to_db.py
    uv run python scripts/migrate_json_to_db.py --dry-run
    uv run python scripts/migrate_json_to_db.py --blogger test_alias
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.config import load_app_config
from scripts.registry_store import RegistryStore
from scripts.state_store import StateStore
from scripts.sqlite_store import SQLiteStore
from scripts.douyin_client import DouyinClient
from scripts.video_filters import resolve_date_window
from scripts.models import VideoRecord


def _timestamp_days_ago(days: int) -> int:
    dt = datetime.now(timezone.utc) - timedelta(days=days)
    return int(dt.timestamp())


def migrate_bloggers(
    json_store: RegistryStore,
    sqlite_store: SQLiteStore,
    dry_run: bool = False,
) -> dict:
    """把 bloggers.json 中的博主全部导入 SQLite（不重复）。"""
    bloggers = json_store.list(enabled_only=False)
    imported = 0
    skipped = 0
    for blogger in bloggers:
        try:
            if dry_run:
                print(f"  [DRY] Would import: {blogger.alias} ({blogger.blogger_id})")
            else:
                sqlite_store.blogger_add(
                    blogger_id=blogger.blogger_id,
                    alias=blogger.alias,
                    source_ref=blogger.source_ref,
                    tags=blogger.tags,
                )
                # 保持启用状态一致
                if not blogger.enabled:
                    sqlite_store.blogger_set_enabled(blogger.alias, False)
                print(f"  ✓ {blogger.alias}")
            imported += 1
        except Exception as exc:
            if "duplicate" in str(exc).lower():
                print(f"  - {blogger.alias} (already exists, skipped)")
                skipped += 1
            else:
                print(f"  ✗ {blogger.alias}: {exc}")
    return {"imported": imported, "skipped": skipped}


def migrate_state(
    json_store: RegistryStore,
    state_json_store: StateStore,
    sqlite_store: SQLiteStore,
    dry_run: bool = False,
) -> dict:
    """把 state.json 中的状态迁移到 SQLite。"""
    all_state = state_json_store.list_all()
    migrated = 0
    for blogger_id, entry in all_state.items():
        if dry_run:
            print(f"  [DRY] Would migrate state for: {blogger_id}")
            continue
        # 从 blogger_id 反查 alias（用于 find）
        blogger = json_store.find(blogger_id)
        alias = blogger.alias if blogger else blogger_id
        # 在 sqlite_store 中找到该博主
        sqlite_blogger = sqlite_store.blogger_find(alias)
        if not sqlite_blogger:
            print(f"  ! {alias}: no matching blogger in sqlite, skipping state")
            continue
        # 构造 VideoRecord 用于 state_update_latest
        last_video_id = entry.get("last_seen_video_id", "")
        last_create_time = entry.get("last_seen_create_time", 0)
        video = VideoRecord(
            video_id=last_video_id or "0",
            title="",
            create_time=last_create_time or 0,
            share_url="",
        )
        if last_video_id:
            sqlite_store.state_update_latest(sqlite_blogger.blogger_id, video, dry_run=False)
            print(f"  ✓ {alias}: last_seen={last_video_id}")
        migrated += 1
    return {"migrated": migrated, "total_state_entries": len(all_state)}


def fetch_and_save_videos_for_blogger(
    sqlite_store: SQLiteStore,
    client: DouyinClient,
    blogger_id: str,
    max_days: int = 7,
    count: int = 50,
) -> int:
    """为单个博主抓取最近 max_days 天的视频，存入 videos 表。

    返回实际保存的视频数量。
    """
    start_timestamp = _timestamp_days_ago(max_days)
    end_timestamp = int(datetime.now(timezone.utc).timestamp())

    try:
        videos = client.fetch_blogger_videos(blogger_id, count=count)
    except Exception as exc:
        print(f"    ! fetch failed: {exc}")
        return 0

    # 过滤日期范围
    filtered: list[VideoRecord] = []
    for v in videos:
        if start_timestamp <= v.create_time < end_timestamp:
            filtered.append(v)

    if not filtered:
        print(f"    - no videos in last {max_days} days")
        return 0

    saved = 0
    for video in filtered:
        try:
            sqlite_store.video_upsert(blogger_id, video)
            saved += 1
        except Exception as exc:
            print(f"    ! upsert failed for {video.video_id}: {exc}")
    return saved


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="迁移 JSON store → SQLite")
    parser.add_argument("--dry-run", action="store_true", help="只打印，不写入")
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="抓取最近多少天的视频（默认 7）",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=50,
        help="API 请求的视频数量上限（默认 50）",
    )
    parser.add_argument(
        "--blogger",
        help="只迁移指定博主（alias 或 blogger_id）",
    )
    parser.add_argument(
        "--skip-videos",
        action="store_true",
        help="跳过视频抓取，只迁移博主和状态",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    config = load_app_config()

    print("=" * 60)
    print("JSON → SQLite 迁移脚本")
    print("=" * 60)

    # 加载 JSON store
    json_registry = RegistryStore(config.registry_file)
    json_state = StateStore(config.state_file)
    sqlite_store = SQLiteStore(config.sqlite_file)
    client = DouyinClient(
        cookie=config.cookie,
        user_agent=config.user_agent,
        timeout=config.request_timeout_seconds,
    )

    # 1. 检查 bloggers.json 是否存在
    if not config.registry_file.exists():
        print(f"\n! bloggers.json 不存在：{config.registry_file}")
        print("  无需迁移博主，直接进入视频抓取阶段。")
        bloggers_to_migrate = []
    else:
        print(f"\n[1/3] 迁移 bloggers.json → SQLite")
        bloggers = json_registry.list(enabled_only=False)
        if args.blogger:
            bloggers = [b for b in bloggers if args.blogger in {b.alias, b.blogger_id}]
            if not bloggers:
                print(f"  未找到博主：{args.blogger}")
                return 1
        print(f"  共 {len(bloggers)} 个博主")
        result = migrate_bloggers(json_registry, sqlite_store, dry_run=args.dry_run)
        print(f"  结果：导入 {result['imported']}，跳过 {result['skipped']}")

    # 2. 迁移 state.json → SQLite
    if not config.state_file.exists():
        print(f"\n[2/3] state.json 不存在，跳过状态迁移。")
    else:
        print(f"\n[2/3] 迁移 state.json → SQLite")
        result = migrate_state(json_registry, json_state, sqlite_store, dry_run=args.dry_run)
        print(f"  结果：迁移 {result['migrated']}/{result['total_state_entries']} 条状态")

    # 3. 抓取历史视频
    if args.skip_videos:
        print("\n[3/3] 跳过视频抓取（--skip-videos）")
    else:
        print(f"\n[3/3] 抓取最近 {args.days} 天的视频 → videos 表")
        # 决定要抓取的博主列表
        if args.blogger:
            blogger_records = [sqlite_store.blogger_find(args.blogger)]
        else:
            blogger_records = sqlite_store.blogger_list(enabled_only=True)

        total_saved = 0
        for blogger in blogger_records:
            if blogger is None:
                continue
            print(f"\n  博主：{blogger.alias} ({blogger.blogger_id})")
            saved = fetch_and_save_videos_for_blogger(
                sqlite_store, client,
                blogger.blogger_id,
                max_days=args.days,
                count=args.count,
            )
            if saved > 0:
                print(f"    → 保存了 {saved} 个视频")
            total_saved += saved
            time.sleep(1)  # 避免请求过快

        print(f"\n  视频合计：{total_saved} 个")

    # 4. 最终统计
    print(f"\n[完成] SQLite 数据统计：")
    stats = sqlite_store.stats()
    for k, v in stats.items():
        print(f"  {k}: {v}")

    print(f"\n数据库路径：{config.sqlite_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
