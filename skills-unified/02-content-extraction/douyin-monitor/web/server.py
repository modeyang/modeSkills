#!/usr/bin/env python3

"""Loopback-only FastAPI management service for douyin-monitor."""

from __future__ import annotations

import argparse
import json
import re
import threading
import webbrowser
from collections.abc import Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StringConstraints, model_validator

from scripts.config import load_app_config
from scripts.content_extractor import ContentExtractor
from scripts.dashboard_db import DashboardDatabase
from scripts.douyin_client import DouyinClient
from scripts.errors import MonitorError
from scripts.scan_service import ScanService
from scripts.sqlite_store import SQLiteStore
from scripts.video_proxy import VideoProxy


NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ClientFactory = Callable[[], DouyinClient]


class BloggerCreate(BaseModel):
    ref: NonEmptyString
    alias: NonEmptyString | None = None
    tags: list[NonEmptyString] = Field(default_factory=list)


class BloggerUpdate(BaseModel):
    alias: NonEmptyString | None = None
    tags: list[NonEmptyString] | None = None
    enabled: StrictBool | None = None

    @model_validator(mode="after")
    def require_one_update(self) -> "BloggerUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one update field is required")
        if any(getattr(self, field_name) is None for field_name in self.model_fields_set):
            raise ValueError("Update fields cannot be null")
        return self


def _default_client_factory(project_root: Path) -> ClientFactory:
    def build_client() -> DouyinClient:
        config = load_app_config(project_root)
        return DouyinClient(
            cookie=config.cookie,
            user_agent=config.user_agent,
            timeout=config.request_timeout_seconds,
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


def create_app(
    db_path: Path,
    project_root: Path,
    client_factory: ClientFactory | None = None,
    scan_service: ScanService | None = None,
    video_proxy: VideoProxy | None = None,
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
    if video_proxy is None:
        video_config = load_app_config(configured_project_root)
        configured_video_proxy = VideoProxy(
            db_path=configured_db_path,
            cookie_loader=lambda: video_config.cookie,
            timeout=video_config.request_timeout_seconds,
            user_agent=video_config.user_agent,
            fallback_resolver=_build_url_resolver(extractor),
        )
    else:
        configured_video_proxy = video_proxy

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = SQLiteStore(configured_db_path)
        database = DashboardDatabase(configured_db_path)
        database.ensure_schema()
        runtime_dir.mkdir(parents=True, exist_ok=True)
        app.state.store = store
        app.state.database = database
        app.state.scan_service = configured_scan_service
        app.state.video_proxy = configured_video_proxy
        app.state.extractor = extractor
        try:
            yield
        finally:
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

    @app.get("/api/stats")
    def get_stats(request: Request) -> dict[str, object]:
        return database_from(request).get_stats()

    @app.get("/api/video_preview/{video_id}")
    def video_preview(video_id: str, request: Request):
        result = request.app.state.video_proxy.preview(video_id)
        if result.get("status") == "error":
            return video_error_response(result)
        return result

    @app.get("/api/video_stream/{video_id}")
    def video_stream(video_id: str, request: Request):
        result = request.app.state.video_proxy.open_stream(video_id)
        if result.get("status") == "error":
            return video_error_response(result)

        headers: dict[str, str] = {}
        content_length = result.get("content_length")
        if isinstance(content_length, str) and content_length.isdigit():
            headers["Content-Length"] = content_length
        return StreamingResponse(
            result["chunks"],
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
        if result["status"] in ("success", "partial_success"):
            store.video_mark_processed(video_id)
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
            if item.get("status") in ("success", "partial_success", "skipped"):
                store.video_mark_processed(item["video_id"])
        return JSONResponse(status_code=status.HTTP_200_OK, content=batch_result)

    @app.post("/api/blogger", status_code=status.HTTP_201_CREATED)
    def add_blogger(payload: BloggerCreate, request: Request) -> dict[str, object]:
        client = request.app.state.client_factory()
        blogger_id = client.resolve_blogger_id(payload.ref)
        record = store_from(request).blogger_add(
            blogger_id=blogger_id,
            alias=payload.alias or blogger_id,
            source_ref=payload.ref,
            tags=list(payload.tags),
        )
        return {"blogger": record.to_dict()}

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

    static_root = Path(__file__).resolve().parent / "static"

    @app.get("/", include_in_schema=False)
    def dashboard_index() -> FileResponse:
        return FileResponse(static_root / "index.html")

    # Register static serving after every API route so it cannot shadow /api/*.
    app.mount("/static", StaticFiles(directory=static_root), name="static")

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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project_root = Path(__file__).resolve().parents[1]
    db_path = args.db.expanduser() if args.db else project_root / "user-data" / "monitor.db"
    app = create_app(db_path=db_path, project_root=project_root)
    if not args.no_open:
        _open_browser_later(f"http://127.0.0.1:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
