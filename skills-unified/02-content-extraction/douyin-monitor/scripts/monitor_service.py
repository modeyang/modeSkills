#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Monitoring service for batch blogger execution."""

from __future__ import annotations

from datetime import datetime

from scripts.config import AppConfig
from scripts.errors import MonitorError
from scripts.logger import log
from scripts.models import BloggerRecord, BloggerResult, RunResult
from scripts.registry_store import RegistryStore
from scripts.state_store import StateStore
from scripts.video_filters import detect_new_videos, filter_videos_by_range


def _latest_video_by_create_time(videos):
    if not videos:
        return None
    return max(videos, key=lambda video: video.create_time if isinstance(video.create_time, int) else 0)


class MonitorService:
    """Coordinate registry selection, fetching, filtering, and state updates."""

    def __init__(
        self,
        *,
        config: AppConfig,
        registry_store: RegistryStore,
        state_store: StateStore,
        douyin_client,
        sqlite_store=None,
    ) -> None:
        self.config = config
        self.registry_store = registry_store
        self.state_store = state_store
        self.douyin_client = douyin_client
        self.sqlite_store = sqlite_store

    def _requested_at(self) -> str:
        return datetime.now().astimezone().isoformat()

    def _build_ad_hoc_record(self, ref: str) -> BloggerRecord:
        blogger_id = self.douyin_client.resolve_blogger_id(ref)
        return BloggerRecord(
            blogger_id=blogger_id,
            alias=blogger_id,
            source_ref=ref,
            enabled=True,
            tags=[],
            added_at="",
            updated_at="",
        )

    def _resolve_targets(
        self,
        blogger_keys: list[str] | None,
        direct_refs: list[str] | None,
        all_selected: bool,
    ) -> tuple[list[BloggerRecord], list[BloggerResult]]:
        # Prefer SQLite store when available (dashboard / --backend sqlite)
        store = self.sqlite_store if self.sqlite_store else self.registry_store
        base_records: list[BloggerRecord]
        errors: list[BloggerResult] = []
        if all_selected or (not blogger_keys and not direct_refs):
            base_records = self.sqlite_store.blogger_list(enabled_only=True) if self.sqlite_store else self.registry_store.list(enabled_only=True)
        else:
            base_records, missing = store.resolve_many(blogger_keys, enabled_only=False)
            errors.extend(
                BloggerResult(
                    blogger_id=key,
                    alias=key,
                    status="error",
                    error={"code": "blogger_not_found", "message": f"Blogger not found: {key}"},
                )
                for key in missing
            )
            base_records = [record for record in base_records if record.enabled]

        selected_by_id = {record.blogger_id: record for record in base_records}
        for ref in direct_refs or []:
            try:
                record = self._build_ad_hoc_record(ref)
                selected_by_id[record.blogger_id] = record
            except MonitorError as exc:
                errors.append(
                    BloggerResult(
                        blogger_id=ref,
                        alias=ref,
                        status="error",
                        error=exc.to_dict(),
                    )
                )

        return list(selected_by_id.values()), errors

    def monitor_latest(
        self,
        *,
        blogger_keys: list[str] | None = None,
        direct_refs: list[str] | None = None,
        all_selected: bool = False,
        dry_run: bool = False,
    ) -> RunResult:
        targets, errors = self._resolve_targets(blogger_keys, direct_refs, all_selected)
        results = list(errors)

        for blogger in targets:
            results.append(self._monitor_latest_blogger(blogger, dry_run=dry_run))

        return RunResult(
            schema_version=self.config.schema_version,
            mode="latest",
            requested_at=self._requested_at(),
            bloggers=results,
        )

    def _monitor_latest_blogger(self, blogger: BloggerRecord, *, dry_run: bool) -> BloggerResult:
        try:
            videos = self.douyin_client.fetch_blogger_videos(
                blogger.blogger_id,
                count=self.config.max_videos_per_blogger,
            )
            previous_state = self.state_store.get(blogger.blogger_id)
            last_seen = previous_state.get("last_seen_video_id")
            new_videos = detect_new_videos(videos, last_seen if isinstance(last_seen, str) else None)
            if getattr(videos, "reason", None):
                return BloggerResult(blogger_id=blogger.blogger_id, alias=blogger.alias, status="partial",
                                     matched_videos=list(videos), new_videos=new_videos,
                                     error={"code": "incomplete_capture", "message": videos.reason},
                                     state={"updated": False})
            state = {}
            latest_video = _latest_video_by_create_time(videos)
            if latest_video is not None:
                state = self.state_store.update_latest(
                    blogger.blogger_id,
                    latest_video,
                    dry_run=dry_run,
                )
            return BloggerResult(
                blogger_id=blogger.blogger_id,
                alias=blogger.alias,
                status="success",
                matched_videos=new_videos,
                new_videos=new_videos,
                state=state,
            )
        except MonitorError as exc:
            log(f"monitor latest failed for {blogger.alias}: {exc.message}", log_file=self.config.log_file, level="ERROR")
            return BloggerResult(
                blogger_id=blogger.blogger_id,
                alias=blogger.alias,
                status="error",
                error=exc.to_dict(),
            )

    def monitor_range(
        self,
        *,
        start_date,
        end_date,
        blogger_keys: list[str] | None = None,
        direct_refs: list[str] | None = None,
        all_selected: bool = False,
    ) -> RunResult:
        targets, errors = self._resolve_targets(blogger_keys, direct_refs, all_selected)
        results = list(errors)

        for blogger in targets:
            results.append(
                self._monitor_range_blogger(
                    blogger,
                    start_date=start_date,
                    end_date=end_date,
                )
            )

        return RunResult(
            schema_version=self.config.schema_version,
            mode="range" if start_date or end_date else "date",
            requested_at=self._requested_at(),
            bloggers=results,
        )

    def _monitor_range_blogger(self, blogger: BloggerRecord, *, start_date, end_date) -> BloggerResult:
        try:
            videos = self.douyin_client.fetch_blogger_videos(
                blogger.blogger_id,
                count=self.config.max_videos_per_blogger,
            )
            matched_videos = filter_videos_by_range(
                videos,
                start_date=start_date,
                end_date=end_date,
            )
            partial_reason = getattr(videos, "reason", None)
            return BloggerResult(
                blogger_id=blogger.blogger_id,
                alias=blogger.alias,
                status="partial" if partial_reason else "success",
                matched_videos=matched_videos,
                new_videos=[],
                error={"code": "incomplete_capture", "message": partial_reason} if partial_reason else None,
                state={"updated": False},
            )
        except MonitorError as exc:
            log(f"monitor range failed for {blogger.alias}: {exc.message}", log_file=self.config.log_file, level="ERROR")
            return BloggerResult(
                blogger_id=blogger.blogger_id,
                alias=blogger.alias,
                status="error",
                error=exc.to_dict(),
            )
