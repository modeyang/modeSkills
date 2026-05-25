#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""从 Hermes skills 目录的 douyin-monitor 迁移博主 + 视频到本地 SQLite。

源：
  ~/.hermes/skills/openclaw-imports/douyin-monitor/user-data/bloggers.json
  ~/.hermes/skills/openclaw-imports/douyin-monitor/user-data/state.json
目标：
  /Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/douyin-monitor/user-data/monitor.db
"""

from __future__ import annotations

import json
import time
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 手动设置路径（不依赖 load_app_config）
HERMES_DOUYIN = Path.home() / ".hermes" / "skills" / "openclaw-imports" / "douyin-monitor"
HERMES_USERDATA = HERMES_DOUYIN / "user-data"
SKILLS_DOUYIN = Path("/Users/yanggenxing/opensrc/modeSkills/skills-unified/02-content-extraction/douyin-monitor")
SKILLS_USERDATA = SKILLS_DOUYIN / "user-data"

# 把 skills 目录加入 path
sys.path.insert(0, str(SKILLS_DOUYIN))

from scripts.sqlite_store import SQLiteStore
from scripts.douyin_client import DouyinClient
from scripts.config import load_app_config


def _load_json(path: Path) -> list | dict:
    if not path.exists():
        return [] if "bloggers" in str(path) else {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _timestamp_days_ago(days: int) -> int:
    return int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())


def main() -> int:
    print("=" * 60)
    print("Hermes douyin-monitor → modeSkills SQLite")
    print("=" * 60)

    # 初始化 stores
    config = load_app_config()  # 用 skills 目录的 config
    sqlite_store = SQLiteStore(config.sqlite_file)
    client = DouyinClient(
        cookie=config.cookie,
        user_agent=config.user_agent,
        timeout=config.request_timeout_seconds,
    )

    # -------------------------------------------------------------------------
    # 1. 导入 bloggers
    # -------------------------------------------------------------------------
    bloggers_path = HERMES_USERDATA / "bloggers.json"
    state_path = HERMES_USERDATA / "state.json"

    raw_bloggers = _load_json(bloggers_path)
    raw_state = _load_json(state_path)

    print(f"\n[1/3] 导入 {len(raw_bloggers)} 个博主 → SQLite")
    imported = 0
    skipped = 0
    for item in raw_bloggers:
        try:
            sqlite_store.blogger_add(
                blogger_id=item["blogger_id"],
                alias=item["alias"],
                source_ref=item.get("source_ref", ""),
                tags=item.get("tags", []),
            )
            if not item.get("enabled", True):
                sqlite_store.blogger_set_enabled(item["alias"], False)
            print(f"  ✓ {item['alias']} ({item['blogger_id'][:20]}...)")
            imported += 1
        except Exception as exc:
            if "duplicate" in str(exc).lower():
                print(f"  - {item['alias']} (已存在)")
                skipped += 1
            else:
                print(f"  ✗ {item['alias']}: {exc}")
    print(f"  → 导入 {imported}，跳过 {skipped}")

    # -------------------------------------------------------------------------
    # 2. 导入 state
    # -------------------------------------------------------------------------
    print(f"\n[2/3] 导入 state.json → SQLite")
    if isinstance(raw_state, dict):
        migrated = 0
        for blogger_id, entry in raw_state.items():
            record = sqlite_store.blogger_find(blogger_id)
            if record is None:
                continue
            last_video_id = entry.get("last_seen_video_id", "")
            last_create_time = entry.get("last_seen_create_time", 0)
            if last_video_id:
                from scripts.models import VideoRecord
                video = VideoRecord(
                    video_id=last_video_id,
                    title="",
                    create_time=last_create_time,
                    share_url="",
                )
                sqlite_store.state_update_latest(record.blogger_id, video, dry_run=False)
                print(f"  ✓ {record.alias}: {last_video_id[:20]}...")
            migrated += 1
        print(f"  → 迁移 {migrated} 条状态")
    else:
        print("  state.json 格式异常，跳过")

    # -------------------------------------------------------------------------
    # 3. 抓取最近 7 天视频
    # -------------------------------------------------------------------------
    print(f"\n[3/3] 抓取最近 7 天视频 → videos 表")
    bloggers = sqlite_store.blogger_list(enabled_only=True)
    print(f"  共 {len(bloggers)} 个启用博主待抓取")

    total_saved = 0
    for blogger in bloggers:
        print(f"\n  博主：{blogger.alias}")
        start_ts = _timestamp_days_ago(7)
        end_ts = int(datetime.now(timezone.utc).timestamp())

        try:
            videos = client.fetch_blogger_videos(blogger.blogger_id, count=50)
        except Exception as exc:
            print(f"    ! API 请求失败: {exc}")
            time.sleep(1)
            continue

        # 过滤 7 天内
        filtered = [v for v in videos if start_ts <= v.create_time < end_ts]
        if not filtered:
            print(f"    - 最近 7 天无新视频")
            time.sleep(1)
            continue

        for video in filtered:
            try:
                sqlite_store.video_upsert(blogger.blogger_id, video)
                total_saved += 1
            except Exception as exc:
                print(f"    ! upsert failed: {exc}")

        print(f"    → 写入 {len(filtered)} 个视频")
        time.sleep(1)  # 礼貌性延迟

    # -------------------------------------------------------------------------
    # 完成
    # -------------------------------------------------------------------------
    print(f"\n[完成] 最终统计：")
    stats = sqlite_store.stats()
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print(f"\nDB 路径: {config.sqlite_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
