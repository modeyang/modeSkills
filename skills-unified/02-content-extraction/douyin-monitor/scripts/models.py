#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Typed models for douyin-monitor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class BloggerRecord:
    blogger_id: str
    alias: str
    source_ref: str
    enabled: bool = True
    tags: list[str] = field(default_factory=list)
    description: str = ""
    added_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class VideoRecord:
    video_id: str
    title: str
    create_time: int
    share_url: str
    cover: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class BloggerResult:
    blogger_id: str
    alias: str
    status: str
    matched_videos: list[VideoRecord] = field(default_factory=list)
    new_videos: list[VideoRecord] = field(default_factory=list)
    error: dict[str, str] | None = None
    state: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["matched_videos"] = [video.to_dict() for video in self.matched_videos]
        data["new_videos"] = [video.to_dict() for video in self.new_videos]
        return data


@dataclass(slots=True)
class RunResult:
    schema_version: str
    mode: str
    requested_at: str
    bloggers: list[BloggerResult]

    def to_dict(self) -> dict[str, Any]:
        succeeded = sum(1 for item in self.bloggers if item.status == "success")
        partial = sum(1 for item in self.bloggers if item.status == "partial")
        failed = len(self.bloggers) - succeeded - partial
        matched_videos = sum(len(item.matched_videos) for item in self.bloggers)
        new_videos = sum(len(item.new_videos) for item in self.bloggers)
        state_updated = sum(1 for item in self.bloggers if item.state.get("updated"))
        return {
            "schema_version": self.schema_version,
            "mode": self.mode,
            "requested_at": self.requested_at,
            "summary": {
                "total_bloggers": len(self.bloggers),
                "succeeded": succeeded,
                "partial": partial,
                "failed": failed,
                "matched_videos": matched_videos,
                "new_videos": new_videos,
                "state_updated": state_updated,
            },
            "bloggers": [item.to_dict() for item in self.bloggers],
        }
