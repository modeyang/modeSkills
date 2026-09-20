#!/usr/bin/env python3

"""Loopback-only FastAPI management service for douyin-monitor."""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
import webbrowser
from concurrent.futures import Future, ThreadPoolExecutor
from collections.abc import Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StringConstraints, model_validator

from scripts.config import load_app_config
from scripts.content_extractor import ContentExtractor
from scripts.content_summary import (
    ContentSummaryService,
    DashScopeSummaryClient,
    SummaryConfigError,
    load_summary_config,
)
from scripts.dashboard_db import DashboardDatabase
from scripts.douyin_client import DouyinClient
from scripts.errors import MonitorError
from scripts.scan_service import ScanService
from scripts.sqlite_store import SQLiteStore, DEFAULT_MAX_EXTRACT_FAIL
from scripts.video_proxy import VideoProxy


NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ClientFactory = Callable[[], DouyinClient]

_DOUYIN_URL_RE = re.compile(r"https?://[^\s]+")

# How long a finished summary task stays reusable in memory before the next
# request rebuilds it (and re-reads the on-disk digest cache).
SUMMARY_TASK_TTL_SECONDS = 300.0


def take_fresh_task(
    tasks: dict[str, tuple[float, Future[dict[str, object]]]],
    key: str,
    *,
    now: float,
    ttl_seconds: float = SUMMARY_TASK_TTL_SECONDS,
) -> Future[dict[str, object]] | None:
    """Return the in-flight or recently finished task stored under key.

    A finished future is dropped once it is older than ttl_seconds: holding on
    to it indefinitely would keep serving a stale digest long after the time
    window moved on.
    """
    entry = tasks.get(key)
    if entry is None:
        return None
    recorded_at, future = entry
    if future.done() and (now - recorded_at) > ttl_seconds:
        tasks.pop(key, None)
        return None
    return future


def _is_video_ref(ref: str) -> bool:
    """Detect whether ref is/contains a video link (short or full)."""
    urls = _DOUYIN_URL_RE.findall(ref)
    for url in urls:
        if "v.douyin.com" in url or "/video/" in url:
            return True
    return "/video/" in ref


def _extract_url(ref: str) -> str:
    """Extract the first URL from share text, or return ref as-is."""
    match = _DOUYIN_URL_RE.search(ref)
    return match.group(0) if match else ref


class RevalidatingStaticFiles(StaticFiles):
    """Static assets that always revalidate.

    Starlette ships ETag/Last-Modified but no freshness information, which lets
    a browser reuse a stale bundle after an edit. Marking responses no-cache
    keeps the 304 fast path while guaranteeing a reload runs the current build.
    """

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


class BloggerCreate(BaseModel):
    ref: NonEmptyString
    alias: NonEmptyString | None = None
    tags: list[NonEmptyString] = Field(default_factory=list)
    sync_days: Annotated[int, Field(ge=0, le=365)] = 30


class BloggerUpdate(BaseModel):
    alias: NonEmptyString | None = None
    tags: list[NonEmptyString] | None = None
    enabled: StrictBool | None = None
    description: str | None = None

    @model_validator(mode="after")
    def require_one_update(self) -> "BloggerUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one update field is required")
        if any(getattr(self, field_name) is None for field_name in self.model_fields_set):
            raise ValueError("Update fields cannot be null")
        return self


class SummaryRefreshRequest(BaseModel):
    hours: Annotated[int, Field(ge=24, le=72)] = 24
    video_ids: list[NonEmptyString] = Field(default_factory=list)
    blogger_id: NonEmptyString | None = None
    tag: NonEmptyString | None = None

    @model_validator(mode="after")
    def validate_hours(self) -> "SummaryRefreshRequest":
        if self.hours not in (24, 48, 72):
            raise ValueError("hours must be one of 24, 48, or 72")
        return self


def _default_client_factory(project_root: Path) -> ClientFactory:
    def build_client() -> DouyinClient:
        config = load_app_config(project_root)
        return DouyinClient(
            cookie=config.cookie,
            user_agent=config.user_agent,
            timeout=config.request_timeout_seconds,
            fetch_mode=config.fetch_mode,
            bsk_bin=config.bsk_bin or None,
        )

    return build_client


def _http_status_for_monitor_error(error: MonitorError) -> int:
    if error.code in {"duplicate_alias", "duplicate_blogger"}:
        return status.HTTP_409_CONFLICT
    if error.code == "blogger_not_found":
        return status.HTTP_404_NOT_FOUND
    if error.code == "invalid_stored_data":
        return status.HTTP_500_INTERNAL_SERVER_ERROR
    if error.code.startswith("invalid_"):
        return 422
    return status.HTTP_502_BAD_GATEWAY


def _build_url_resolver(extractor: ContentExtractor) -> Callable[[str], str | None]:
    """Fallback video URL resolver: local extracted metadata first, then parser."""

    def resolve(share_url: str) -> str | None:
        # 1. Check locally extracted metadata (cached play URL)
        match = re.search(r"/video/(\d+)", share_url)
        if match:
            metadata_path = extractor.output_dir / match.group(1) / "metadata.json"
            if metadata_path.exists():
                try:
                    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                    url = metadata.get("parse", {}).get("url", "")
                    if isinstance(url, str) and url.startswith("https://"):
                        return url
                except (json.JSONDecodeError, OSError):
                    pass
        # 2. Invoke douyin-parser to resolve a fresh play URL
        return extractor.resolve_play_url(share_url)

    return resolve


def _apply_extract_outcome(store: SQLiteStore, item: dict[str, object]) -> None:
    """Persist the extraction outcome for one video, shared by web endpoints.

    - success / skipped        -> mark processed, reset failure counter
    - error / partial_success  -> increment failure counter; when the counter
      reaches DEFAULT_MAX_EXTRACT_FAIL the video is marked processed (given up)
      so it stops being re-attempted, saving tokens.
    - 抖音图文笔记（图片形态非视频流）-> 语音转写通道必然失败，归类 skipped：
      标记已处理并重置失败计数，不消耗 token 无效重试（与 CLI 侧 _is_image_note_error 一致）。
    """
    status = item.get("status")
    video_id = item.get("video_id")
    if not video_id:
        return
    if status in ("error", "partial_success") and _is_image_note_error(item):
        store.video_mark_processed(video_id)
        store.video_reset_extract_fail(video_id)
        item["status"] = "skipped"
        item["reason"] = "image_note"
        return
    if status in ("success", "skipped"):
        store.video_mark_processed(video_id)
        store.video_reset_extract_fail(video_id)
    elif status in ("error", "partial_success"):
        fail_count = store.video_increment_extract_fail(video_id)
        item["extract_fail_count"] = fail_count
        if fail_count >= DEFAULT_MAX_EXTRACT_FAIL:
            store.video_mark_processed(video_id)
            item["stopped"] = True


def _is_image_note_error(item: dict[str, object]) -> bool:
    """判断提取失败是否为抖音「图文笔记」形态（图片非视频流，语音转写必然失败）。

    douyin-parser 对图文笔记统一报错：`❌ 这是图文笔记，请使用 parse_image_note 方法`。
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


def create_app(
    db_path: Path,
    project_root: Path,
    client_factory: ClientFactory | None = None,
    scan_service: ScanService | None = None,
    video_proxy: VideoProxy | None = None,
    summary_service: ContentSummaryService | None = None,
) -> FastAPI:
    """Create an app whose storage and network client are explicitly injected."""
    configured_db_path = Path(db_path)
    configured_project_root = Path(project_root)
    make_client = client_factory or _default_client_factory(configured_project_root)
    configured_scan_service = scan_service or ScanService(configured_project_root)
    runtime_dir = configured_project_root / "user-data"
    extractor = ContentExtractor(
        output_dir=runtime_dir / "extracted",
        log_file=runtime_dir / "monitor.log",
    )
    configured_app_config = None
    if video_proxy is None or summary_service is None:
        configured_app_config = load_app_config(configured_project_root)
    configured_summary_service = summary_service
    if configured_summary_service is None:
        try:
            summary_config = load_summary_config(configured_project_root)
        except SummaryConfigError:
            summary_config = None
        llm_client = None
        if summary_config is not None:
            import os

            api_key = os.environ.get("LLM_API_KEY", "").strip() or os.environ.get("DASHSCOPE_API_KEY", "").strip()
            base_url = os.environ.get("LLM_BASE_URL", "").strip() or None
            model = os.environ.get("LLM_MODEL", "gpt-5.6-luna").strip() or "gpt-5.6-luna"
            if api_key:
                llm_client = DashScopeSummaryClient(api_key, base_url=base_url, model=model)
            configured_summary_service = ContentSummaryService(
                DashboardDatabase(configured_db_path),
                extractor,
                summary_config,
                llm_client=llm_client,
            )
    if video_proxy is None:
        assert configured_app_config is not None
        configured_video_proxy = VideoProxy(
            db_path=configured_db_path,
            cookie_loader=lambda: configured_app_config.cookie,
            timeout=configured_app_config.request_timeout_seconds,
            user_agent=configured_app_config.user_agent,
            fallback_resolver=_build_url_resolver(extractor),
        )
    else:
        configured_video_proxy = video_proxy

    summary_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="summary")
    # key -> (recorded_at, future); finished results are reused only briefly.
    summary_tasks: dict[str, tuple[float, Future[dict[str, object]]]] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = SQLiteStore(configured_db_path)
        store.reconcile_processed(runtime_dir / "extracted")
        database = DashboardDatabase(configured_db_path)
        database.ensure_schema()
        runtime_dir.mkdir(parents=True, exist_ok=True)
        app.state.store = store
        app.state.database = database
        app.state.scan_service = configured_scan_service
        app.state.video_proxy = configured_video_proxy
        app.state.extractor = extractor
        app.state.summary_service = configured_summary_service
        app.state.summary_executor = summary_executor
        app.state.summary_tasks = summary_tasks
        try:
            yield
        finally:
            for _recorded_at, future in summary_tasks.values():
                future.cancel()
            summary_executor.shutdown(wait=False, cancel_futures=True)
            configured_scan_service.shutdown(timeout=5)

    app = FastAPI(title="Douyin Monitor", lifespan=lifespan)
    app.state.configured_db_path = configured_db_path
    app.state.project_root = configured_project_root
    app.state.client_factory = make_client

    @app.exception_handler(MonitorError)
    async def handle_monitor_error(
        _request: Request, error: MonitorError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=_http_status_for_monitor_error(error),
            content={"detail": error.to_dict()},
        )

    def database_from(request: Request) -> DashboardDatabase:
        return request.app.state.database

    def store_from(request: Request) -> SQLiteStore:
        return request.app.state.store

    def scan_response(result: dict[str, object]) -> JSONResponse:
        response_status = (
            status.HTTP_409_CONFLICT
            if result.get("status") == "already_running"
            else status.HTTP_200_OK
        )
        return JSONResponse(status_code=response_status, content=result)

    def video_error_response(result: dict[str, object]) -> JSONResponse:
        response_status = (
            status.HTTP_404_NOT_FOUND
            if result.get("code") in {"video_not_found", "video_unavailable"}
            else status.HTTP_502_BAD_GATEWAY
        )
        return JSONResponse(
            status_code=response_status,
            content={
                "detail": {
                    "code": result.get("code", "upstream_error"),
                    "message": result.get(
                        "message", "Douyin video request failed."
                    ),
                }
            },
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/bloggers")
    def list_bloggers(request: Request) -> dict[str, object]:
        bloggers = database_from(request).list_bloggers()
        return {"bloggers": bloggers, "total": len(bloggers)}

    @app.get("/api/blogger/{blogger_id}")
    def get_blogger(blogger_id: str, request: Request) -> dict[str, object]:
        blogger = database_from(request).get_blogger(blogger_id)
        if blogger is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "blogger_not_found",
                    "message": f"Blogger not found: {blogger_id}",
                },
            )
        return {"blogger": blogger}

    @app.get("/api/videos")
    def list_videos(
        request: Request,
        blogger_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        tag: str | None = None,
        limit: Annotated[int, Query(ge=1)] = 200,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, object]:
        return database_from(request).list_videos(
            blogger_id=blogger_id,
            start_date=start_date,
            end_date=end_date,
            tag=tag,
            limit=limit,
            offset=offset,
        )

    def summary_task_key(kind: str, hours: int, blogger_id: str | None, tag: str | None) -> str:
        return json.dumps([kind, hours, blogger_id or "", tag or ""], ensure_ascii=False)

    def summary_task_slot(
        kind: str, hours: int, blogger_id: str | None, tag: str | None
    ) -> tuple[str, Future[dict[str, object]] | None]:
        """Return the task key plus a reusable result, dropping stale entries."""
        key = summary_task_key(kind, hours, blogger_id, tag)
        future = take_fresh_task(summary_tasks, key, now=time.monotonic())
        return key, future

    def summary_generating_payload(
        hours: int, blogger_id: str | None, tag: str | None
    ) -> dict[str, object]:
        return {
            "hours": hours,
            "blogger_id": blogger_id,
            "tag": tag,
            "digest": None,
            "digest_status": "generating",
            "digest_message": "综述正在后台生成，页面会自动更新。",
            "digest_error": None,
            "generated_at": None,
        }

    @app.get("/api/stats")
    def get_stats(request: Request) -> dict[str, object]:
        return database_from(request).get_stats()

    @app.get("/api/content-summary/categories")
    def content_summary_categories(request: Request) -> dict[str, object]:
        service: ContentSummaryService | None = request.app.state.summary_service
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"code": "summary_config_invalid", "message": "分类词表不可用，请检查配置。"},
            )
        return service.categories()

    @app.get("/api/content-summary")
    def content_summary(
        request: Request,
        hours: Annotated[int, Query(ge=24, le=72)] = 24,
        blogger_id: str | None = None,
        tag: str | None = None,
    ) -> dict[str, object]:
        if hours not in (24, 48, 72):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_hours", "message": "hours 仅支持 24、48、72。"},
            )
        service: ContentSummaryService | None = request.app.state.summary_service
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"code": "summary_config_invalid", "message": "分类词表不可用，请检查配置。"},
            )
        try:
            return service.build(hours=hours, blogger_id=blogger_id, tag=tag)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_summary_request", "message": str(exc)},
            ) from exc

    @app.get("/api/content-summary/digest")
    def content_summary_digest(
        request: Request,
        hours: Annotated[int, Query(ge=24, le=72)] = 24,
        blogger_id: str | None = None,
        tag: str | None = None,
    ) -> dict[str, object]:
        if hours not in (24, 48, 72):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_hours", "message": "hours 仅支持 24、48、72。"},
            )
        service: ContentSummaryService | None = request.app.state.summary_service
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"code": "summary_config_invalid", "message": "分类词表不可用，请检查配置。"},
            )
        key, future = summary_task_slot("invest", hours, blogger_id, tag)
        if future is not None:
            if not future.done():
                return summary_generating_payload(hours, blogger_id, tag)
            try:
                return future.result()
            except Exception as exc:
                summary_tasks.pop(key, None)
                return {
                    **summary_generating_payload(hours, blogger_id, tag),
                    "digest_status": "degraded",
                    "digest_message": "综述生成失败，已保留内容分组。",
                    "digest_error": str(exc)[:240],
                }
        try:
            if getattr(service, "llm_client", None) is not None:
                summary_tasks[key] = (
                    time.monotonic(),
                    request.app.state.summary_executor.submit(
                        service.build_digest,
                        hours=hours,
                        blogger_id=blogger_id,
                        tag=tag,
                    ),
                )
                return summary_generating_payload(hours, blogger_id, tag)
            return service.build_digest(hours=hours, blogger_id=blogger_id, tag=tag)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_summary_request", "message": str(exc)},
            ) from exc

    @app.get("/api/content-summary/ai")
    def content_summary_ai(
        request: Request,
        hours: Annotated[int, Query(ge=24, le=72)] = 24,
        blogger_id: str | None = None,
        tag: str | None = None,
    ) -> dict[str, object]:
        if hours not in (24, 48, 72):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_hours", "message": "hours 仅支持 24、48、72。"},
            )
        service: ContentSummaryService | None = request.app.state.summary_service
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"code": "summary_config_invalid", "message": "分类词表不可用，请检查配置。"},
            )
        key, future = summary_task_slot("ai", hours, blogger_id, tag)
        if future is not None:
            if not future.done():
                return summary_generating_payload(hours, blogger_id, tag)
            try:
                return future.result()
            except Exception as exc:
                summary_tasks.pop(key, None)
                return {
                    **summary_generating_payload(hours, blogger_id, tag),
                    "digest_status": "degraded",
                    "digest_message": "AI 技术综述生成失败，已保留内容分组。",
                    "digest_error": str(exc)[:240],
                }
        try:
            if getattr(service, "llm_client", None) is not None:
                summary_tasks[key] = (
                    time.monotonic(),
                    request.app.state.summary_executor.submit(
                        service.build_ai,
                        hours=hours,
                        blogger_id=blogger_id,
                        tag=tag,
                    ),
                )
                return summary_generating_payload(hours, blogger_id, tag)
            return service.build_ai(hours=hours, blogger_id=blogger_id, tag=tag)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_summary_request", "message": str(exc)},
            ) from exc

    @app.post("/api/content-summary/refresh")
    def refresh_content_summary(
        payload: SummaryRefreshRequest, request: Request
    ) -> dict[str, object]:
        service: ContentSummaryService | None = request.app.state.summary_service
        if service is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"code": "summary_config_invalid", "message": "分类词表不可用，请检查配置。"},
            )
        try:
            result = service.build(
                hours=payload.hours,
                blogger_id=payload.blogger_id,
                tag=payload.tag,
                force=True,
                video_ids=list(payload.video_ids) or None,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "invalid_summary_request", "message": str(exc)},
            ) from exc
        if result["total_videos"] and result["degraded_count"] == result["total_videos"] and result["failed_ids"]:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail={"code": "summary_unavailable", "message": "分析服务不可用，已保留本地截取结果。", "result": result},
            )
        # Refresh the digests last so they aggregate the analyses just produced.
        for kind, builder in (("invest", service.build_digest), ("ai", service.build_ai)):
            try:
                digest_payload = builder(
                    hours=payload.hours,
                    blogger_id=payload.blogger_id,
                    tag=payload.tag,
                    force=True,
                )
            except ValueError:
                digest_payload = None
            result["digest_payload" if kind == "invest" else "ai_payload"] = digest_payload
            # Publish the fresh digest so the next GET returns it right away
            # instead of replaying whatever was cached in memory before.
            summary_tasks.pop(summary_task_key(kind, payload.hours, payload.blogger_id, payload.tag), None)
            if isinstance(digest_payload, dict):
                settled: Future[dict[str, object]] = Future()
                settled.set_result(digest_payload)
                summary_tasks[
                    summary_task_key(kind, payload.hours, payload.blogger_id, payload.tag)
                ] = (time.monotonic(), settled)
        return result

    @app.get("/api/video_preview/{video_id}")
    def video_preview(video_id: str, request: Request):
        result = request.app.state.video_proxy.preview(video_id)
        if result.get("status") == "error":
            return video_error_response(result)
        return result

    @app.get("/api/video_stream/{video_id}")
    def video_stream(video_id: str, request: Request):
        range_header = request.headers.get("range")
        result = request.app.state.video_proxy.open_stream(
            video_id, range_header=range_header
        )
        if result.get("status") == "error":
            return video_error_response(result)

        headers: dict[str, str] = {"Accept-Ranges": "bytes"}
        content_length = result.get("content_length")
        if isinstance(content_length, str) and content_length.isdigit():
            headers["Content-Length"] = content_length
        content_range = result.get("content_range")
        if isinstance(content_range, str) and content_range:
            headers["Content-Range"] = content_range
        status_code = result.get("status_code", 200)
        return StreamingResponse(
            result["chunks"],
            status_code=status_code if status_code in (200, 206) else 200,
            media_type=str(result.get("content_type") or "video/mp4"),
            headers=headers,
        )

    @app.post("/api/scan")
    def start_scan(
        request: Request,
        days: Annotated[int, Query(ge=1, le=365)] = 3,
    ) -> JSONResponse:
        return scan_response(request.app.state.scan_service.start_all(days))

    @app.get("/api/scan/status")
    def scan_status(request: Request) -> dict[str, object]:
        return request.app.state.scan_service.status()

    @app.post("/api/blogger/{blogger_id}/sync")
    def sync_blogger(
        blogger_id: str,
        request: Request,
        days: Annotated[int, Query(ge=1, le=365)] = 7,
    ) -> JSONResponse:
        if database_from(request).get_blogger(blogger_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "blogger_not_found",
                    "message": f"Blogger not found: {blogger_id}",
                },
            )
        return scan_response(
            request.app.state.scan_service.start_blogger(blogger_id, days)
        )

    @app.get("/api/video/{video_id}/transcript")
    def video_transcript(video_id: str, request: Request) -> dict[str, object]:
        """Return the locally stored transcript for a video."""
        extractor_instance: ContentExtractor = request.app.state.extractor
        transcript = extractor_instance.get_transcript(video_id)
        if transcript is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "transcript_not_found",
                    "message": "暂无口播文本，请先提取视频内容。",
                },
            )
        return {"video_id": video_id, "transcript": transcript}

    @app.post("/api/video/{video_id}/extract")
    def extract_video(video_id: str, request: Request) -> JSONResponse:
        """Extract content (parse + transcribe) for a single video."""
        store = store_from(request)
        video = store.video_get(video_id)
        if video is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"code": "video_not_found", "message": f"Video not found: {video_id}"},
            )
        extractor: ContentExtractor = request.app.state.extractor
        result = extractor.extract_video(video["share_url"], video_id)
        _apply_extract_outcome(store, result)
        return JSONResponse(status_code=status.HTTP_200_OK, content=result)

    @app.post("/api/extract")
    def extract_batch(
        request: Request,
        blogger_id: str | None = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> JSONResponse:
        """Batch extract unprocessed videos."""
        store = store_from(request)
        blogger_ids = [blogger_id] if blogger_id else None
        unprocessed = store.unprocessed_videos(blogger_ids=blogger_ids, limit=limit)
        if not unprocessed:
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content={"status": "success", "total": 0, "succeeded": 0, "failed": 0, "results": []},
            )
        extractor: ContentExtractor = request.app.state.extractor
        videos = [{"video_id": v["video_id"], "share_url": v["share_url"]} for v in unprocessed]
        batch_result = extractor.extract_batch(videos)
        for item in batch_result["results"]:
            _apply_extract_outcome(store, item)
        return JSONResponse(status_code=status.HTTP_200_OK, content=batch_result)

    @app.post("/api/blogger", status_code=status.HTTP_201_CREATED)
    def add_blogger(payload: BloggerCreate, request: Request) -> dict[str, object]:
        client = request.app.state.client_factory()
        ref = payload.ref
        nickname = ""
        description = ""
        if _is_video_ref(ref):
            video_url = _extract_url(ref)
            info = client.resolve_blogger_from_video(video_url)
            blogger_id = info["sec_uid"]
            nickname = info.get("nickname", "")
            # Also try to fetch signature for description
            profile = client.fetch_blogger_profile(blogger_id)
            description = profile.get("signature", "")
        else:
            blogger_id = client.resolve_blogger_id(ref)
            profile = client.fetch_blogger_profile(blogger_id)
            nickname = profile.get("nickname", "")
            description = profile.get("signature", "")
        alias = payload.alias or nickname or blogger_id
        record = store_from(request).blogger_add(
            blogger_id=blogger_id,
            alias=alias,
            source_ref=ref,
            tags=list(payload.tags),
            description=description,
        )
        sync_status = "not_requested"
        if payload.sync_days > 0:
            result = request.app.state.scan_service.start_blogger(blogger_id, payload.sync_days)
            sync_status = result.get("status", "unknown")
        return {"blogger": record.to_dict(), "sync_status": sync_status}

    @app.put("/api/blogger/{blogger_id}")
    def update_blogger(
        blogger_id: str, payload: BloggerUpdate, request: Request
    ) -> dict[str, object]:
        values: dict[str, Any] = {}
        for field_name in payload.model_fields_set:
            values[field_name] = getattr(payload, field_name)
        record = store_from(request).blogger_update(blogger_id, **values)
        return {"blogger": record.to_dict()}

    @app.delete("/api/blogger/{blogger_id}")
    def remove_blogger(blogger_id: str, request: Request) -> dict[str, object]:
        record = store_from(request).blogger_remove(blogger_id)
        return {"deleted": record.to_dict()}

    @app.post("/api/bloggers/refresh-profiles")
    def refresh_profiles(request: Request, all: bool = False) -> dict[str, object]:
        """Batch fetch blogger signatures from Douyin and update descriptions."""
        store = store_from(request)
        client = request.app.state.client_factory()
        bloggers = store.blogger_list()
        updated = 0
        failed = 0
        for b in bloggers:
            if not all and b.description:
                continue
            profile = client.fetch_blogger_profile(b.blogger_id)
            sig = profile.get("signature", "")
            if sig:
                store.blogger_update(b.blogger_id, description=sig)
                updated += 1
            else:
                failed += 1
        return {"updated": updated, "failed_or_empty": failed, "total": len(bloggers)}

    static_root = Path(__file__).resolve().parent / "static"

    @app.get("/", include_in_schema=False)
    def dashboard_index() -> FileResponse:
        response = FileResponse(static_root / "index.html")
        response.headers["Cache-Control"] = "no-cache"
        return response

    # Register static serving after every API route so it cannot shadow /api/*.
    app.mount("/static", RevalidatingStaticFiles(directory=static_root), name="static")

    return app


def _open_browser_later(url: str) -> None:
    timer = threading.Timer(0.8, webbrowser.open, args=(url,))
    timer.daemon = True
    timer.start()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Start the local Douyin dashboard")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("--db", type=Path)
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Debug mode: auto-reload on code changes (scripts/ and web/)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project_root = Path(__file__).resolve().parents[1]
    db_path = args.db.expanduser() if args.db else project_root / "user-data" / "monitor.db"

    if args.reload:
        # Reload mode: uvicorn needs an import string, not an app instance.
        # Pass config via env so the factory can pick it up.
        import os

        os.environ["DOUYIN_MONITOR_DB"] = str(db_path)
        os.environ["DOUYIN_MONITOR_ROOT"] = str(project_root)
        if not args.no_open:
            _open_browser_later(f"http://127.0.0.1:{args.port}")
        uvicorn.run(
            "web.server:reloadable_app",
            host="127.0.0.1",
            port=args.port,
            reload=True,
            reload_dirs=[str(project_root / "scripts"), str(project_root / "web")],
            factory=True,
        )
    else:
        app = create_app(db_path=db_path, project_root=project_root)
        if not args.no_open:
            _open_browser_later(f"http://127.0.0.1:{args.port}")
        uvicorn.run(app, host="127.0.0.1", port=args.port)
    return 0


def reloadable_app() -> FastAPI:
    """App factory for uvicorn --reload mode. Reads config from env."""
    import os

    db_path = Path(os.environ.get("DOUYIN_MONITOR_DB", "user-data/monitor.db"))
    project_root = Path(os.environ.get("DOUYIN_MONITOR_ROOT", "."))
    return create_app(db_path=db_path, project_root=project_root)


if __name__ == "__main__":
    raise SystemExit(main())
