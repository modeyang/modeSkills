#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Filtering helpers for douyin-monitor."""

from __future__ import annotations

from datetime import datetime, timedelta

from scripts.errors import MonitorError
from scripts.models import VideoRecord


def _video_sort_key(video: VideoRecord) -> int:
    return video.create_time if isinstance(video.create_time, int) else 0


def parse_date(date_str: str) -> datetime:
    """Parse a supported date string."""
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    raise MonitorError("invalid_input", f"Unable to parse date: {date_str}")


def resolve_date_window(
    *,
    date_str: str | None = None,
    start_str: str | None = None,
    end_str: str | None = None,
) -> tuple[datetime | None, datetime | None]:
    """Return a start/end datetime window."""
    if date_str:
        start = parse_date(date_str)
        return start, start + timedelta(days=1)

    start = parse_date(start_str) if start_str else None
    end = parse_date(end_str) + timedelta(days=1) if end_str else None
    return start, end


def filter_videos_by_range(
    videos: list[VideoRecord],
    *,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> list[VideoRecord]:
    """Filter videos by an inclusive start and exclusive end range."""
    if start_date is None and end_date is None:
        return list(videos)

    filtered: list[VideoRecord] = []
    for video in videos:
        created_at = datetime.fromtimestamp(video.create_time)
        if start_date and created_at < start_date:
            continue
        if end_date and created_at >= end_date:
            continue
        filtered.append(video)
    return filtered


def detect_new_videos(videos: list[VideoRecord], last_seen_video_id: str | None) -> list[VideoRecord]:
    """Return videos published after the stored checkpoint."""
    ordered_videos = sorted(videos, key=_video_sort_key, reverse=True)
    if not last_seen_video_id:
        return list(ordered_videos[:1]) if ordered_videos else []

    new_videos: list[VideoRecord] = []
    for video in ordered_videos:
        if video.video_id == last_seen_video_id:
            break
        new_videos.append(video)
    return new_videos
