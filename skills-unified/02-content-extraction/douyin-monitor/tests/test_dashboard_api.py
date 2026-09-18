from __future__ import annotations

import subprocess
import sys
import threading
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from scripts.errors import MonitorError
from scripts.models import VideoRecord
from scripts.scan_service import ScanService
from scripts.sqlite_store import SQLiteStore
from web import server
from web.server import create_app


def test_web_package_keeps_server_lazy_and_exports_create_app():
    project_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import web; "
                "assert 'web.server' not in sys.modules; "
                "from web import create_app; "
                "assert callable(create_app); print(create_app.__name__)"
            ),
        ],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "create_app"


def test_web_server_module_launch_has_no_runpy_preimport_warning():
    project_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "web.server", "--help"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "RuntimeWarning" not in result.stderr
    assert "found in sys.modules" not in result.stderr


class FakeDouyinClient:
    def __init__(self, resolved: dict[str, str] | None = None) -> None:
        self.resolved = resolved or {}
        self.calls: list[str] = []
        self.video_info: dict[str, dict[str, str]] = {}
        self.nicknames: dict[str, str] = {}
        self.signatures: dict[str, str] = {}

    def resolve_blogger_id(self, ref: str) -> str:
        self.calls.append(ref)
        if ref not in self.resolved:
            raise MonitorError("invalid_input", f"Unable to resolve blogger id from: {ref}")
        return self.resolved[ref]

    def resolve_blogger_from_video(self, video_link: str) -> dict[str, str]:
        self.calls.append(video_link)
        if video_link in self.video_info:
            return self.video_info[video_link]
        raise MonitorError("parse_error", "Unable to resolve video")

    def fetch_blogger_nickname(self, sec_user_id: str) -> str:
        return self.nicknames.get(sec_user_id, "")

    def fetch_blogger_profile(self, sec_user_id: str) -> dict[str, str]:
        nickname = self.nicknames.get(sec_user_id, "")
        signature = self.signatures.get(sec_user_id, "")
        if not nickname and not signature:
            return {}
        return {"nickname": nickname, "signature": signature}


class FakeScanService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object, int]] = []
        self.start_all_response: dict[str, object] | None = None
        self.start_blogger_response: dict[str, object] | None = None
        self.shutdown_calls: list[float] = []

    def start_all(self, days: int) -> dict[str, object]:
        self.calls.append(("all", None, days))
        if self.start_all_response is not None:
            return self.start_all_response
        return {"status": "started", "days": days}

    def start_blogger(self, blogger_id: str, days: int) -> dict[str, object]:
        self.calls.append(("blogger", blogger_id, days))
        if self.start_blogger_response is not None:
            return self.start_blogger_response
        return {"status": "started", "blogger_id": blogger_id, "days": days}

    def status(self) -> dict[str, object]:
        return {
            "status": "idle",
            "started_at": None,
            "last_run_at": None,
            "last_result": None,
            "last_error": None,
        }

    def shutdown(self, timeout: float) -> None:
        self.shutdown_calls.append(timeout)


class FakeVideoProxy:
    def __init__(self) -> None:
        self.preview_results: dict[str, dict[str, object]] = {}
        self.stream_results: dict[str, dict[str, object]] = {}
        self.closed_streams: list[str] = []
        self.range_headers: list[str | None] = []

    def preview(self, video_id: str) -> dict[str, object]:
        return self.preview_results.get(
            video_id,
            {
                "status": "error",
                "code": "video_not_found",
                "message": "Video not found.",
            },
        )

    def open_stream(self, video_id: str, range_header: str | None = None) -> dict[str, object]:
        self.range_headers.append(range_header)
        return self.stream_results.get(
            video_id,
            {
                "status": "error",
                "code": "video_not_found",
                "message": "Video not found.",
            },
        )


@pytest.fixture
def api(tmp_path):
    db_path = tmp_path / "monitor.db"
    store = SQLiteStore(db_path)
    store.blogger_add(
        blogger_id="one",
        alias="Alpha",
        source_ref="https://www.douyin.com/user/one",
        tags=["tech"],
    )
    store.video_upsert(
        "one",
        VideoRecord(
            video_id="video-one",
            title="First",
            create_time=1784995200,
            share_url="https://example.com/video-one",
        ),
    )
    fake_client = FakeDouyinClient({"https://www.douyin.com/user/two": "two"})
    fake_scan = FakeScanService()
    fake_video_proxy = FakeVideoProxy()
    app = create_app(
        db_path=db_path,
        project_root=tmp_path,
        client_factory=lambda: fake_client,
        scan_service=fake_scan,
        video_proxy=fake_video_proxy,
    )
    with TestClient(app) as client:
        yield client, db_path, fake_client, fake_scan, app


def test_app_factory_read_routes_are_deterministic_and_isolated(api, tmp_path):
    client, db_path, _, _, app = api

    assert app.state.database.path == db_path
    assert client.get("/api/health").json() == {"status": "ok"}

    bloggers = client.get("/api/bloggers").json()
    assert bloggers["total"] == 1
    assert bloggers["bloggers"][0]["blogger_id"] == "one"

    detail = client.get("/api/blogger/one").json()
    assert detail["blogger"]["alias"] == "Alpha"

    videos = client.get("/api/videos", params={"limit": 1}).json()
    assert videos["total"] == 1
    assert videos["videos"][0]["video_id"] == "video-one"

    stats = client.get("/api/stats").json()
    assert stats["total_bloggers"] == 1
    assert stats["total_videos"] == 1
    assert not (tmp_path / "user-data" / "monitor.db").exists()


def test_lifespan_initializes_fresh_injected_database(tmp_path):
    db_path = tmp_path / "fresh.db"
    app = create_app(
        db_path=db_path,
        project_root=tmp_path,
        client_factory=lambda: FakeDouyinClient(),
    )

    with TestClient(app) as client:
        assert client.get("/api/bloggers").json() == {"bloggers": [], "total": 0}
        with closing(app_connection(db_path)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
    assert {"bloggers", "videos", "state"} <= tables


def test_app_does_not_authorize_cross_origin_requests(api):
    client, _, _, _, _ = api

    response = client.get(
        "/api/health", headers={"Origin": "https://untrusted.example"}
    )

    assert "access-control-allow-origin" not in response.headers


def test_mutation_preflight_does_not_authorize_untrusted_origin(api):
    client, _, _, _, _ = api

    response = client.options(
        "/api/blogger/one",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "DELETE",
        },
    )

    assert response.status_code == 405
    assert "access-control-allow-origin" not in response.headers
    assert "access-control-allow-methods" not in response.headers


def test_read_routes_validate_queries_and_report_missing_bloggers(api):
    client, _, _, _, _ = api

    assert client.get("/api/blogger/missing").status_code == 404
    assert client.get("/api/videos", params={"limit": 0}).status_code == 422
    invalid_date = client.get("/api/videos", params={"start_date": "07-26-2026"})
    assert invalid_date.status_code == 422
    assert invalid_date.json()["detail"]["code"] == "invalid_date"


def test_create_update_delete_blogger_and_cascade(api):
    client, db_path, fake_client, _, _ = api

    created = client.post(
        "/api/blogger",
        json={
            "ref": "https://www.douyin.com/user/two",
            "alias": "Beta",
            "tags": ["finance", "AI"],
            "sync_days": 0,
        },
    )
    assert created.status_code == 201
    assert created.json()["blogger"]["blogger_id"] == "two"
    assert created.json()["blogger"]["tags"] == ["finance", "AI"]
    assert fake_client.calls == ["https://www.douyin.com/user/two"]

    updated = client.put(
        "/api/blogger/two", json={"alias": "Beta 2", "enabled": False}
    )
    assert updated.status_code == 200
    assert updated.json()["blogger"]["alias"] == "Beta 2"
    assert updated.json()["blogger"]["enabled"] is False
    assert updated.json()["blogger"]["tags"] == ["finance", "AI"]

    store = SQLiteStore(db_path)
    store.video_upsert(
        "two",
        VideoRecord(
            video_id="video-two",
            title="Second",
            create_time=1784995300,
            share_url="https://example.com/video-two",
        ),
    )
    deleted = client.delete("/api/blogger/two")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"]["blogger_id"] == "two"
    with closing(app_connection(db_path)) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM videos WHERE blogger_id = ?", ("two",)
        ).fetchone()[0] == 0


def app_connection(db_path: Path):
    import sqlite3

    return sqlite3.connect(db_path)


def test_mutations_map_duplicate_missing_and_malformed_inputs(api):
    client, _, _, _, _ = api

    duplicate = client.post(
        "/api/blogger",
        json={"ref": "https://www.douyin.com/user/two", "alias": "Alpha", "sync_days": 0},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "duplicate_alias"

    assert client.put("/api/blogger/missing", json={"enabled": False}).status_code == 404
    assert client.delete("/api/blogger/missing").status_code == 404
    assert client.post("/api/blogger", json={"alias": "No ref"}).status_code == 422
    unresolved = client.post(
        "/api/blogger", json={"ref": "https://v.douyin.com/unknown/", "sync_days": 0}
    )
    assert unresolved.status_code == 502
    assert unresolved.json()["detail"]["code"] == "parse_error"
    assert client.put("/api/blogger/one", json={}).status_code == 422
    assert client.put("/api/blogger/one", json={"alias": None}).status_code == 422
    assert client.put("/api/blogger/one", json={"enabled": 1}).status_code == 422
    assert client.put("/api/blogger/one", json={"tags": "not-a-list"}).status_code == 422


def test_main_binds_loopback_and_accepts_startup_options(monkeypatch, tmp_path):
    captured: dict[str, Any] = {}

    def fake_run(app, **kwargs):
        captured["app"] = app
        captured.update(kwargs)

    monkeypatch.setattr(server.uvicorn, "run", fake_run)
    monkeypatch.setattr(
        server.webbrowser,
        "open",
        lambda *_args, **_kwargs: pytest.fail("--no-open must not open a browser"),
    )
    db_path = tmp_path / "custom.db"

    assert server.main(["--port", "9876", "--no-open", "--db", str(db_path)]) == 0
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 9876
    assert captured["app"].state.configured_db_path == db_path


def test_default_video_proxy_uses_single_loaded_config(monkeypatch, tmp_path):
    config_calls: list[Path] = []
    configured_timeout = 7
    config = SimpleNamespace(
        cookie="private-test-cookie",
        user_agent="configured-test-agent",
        request_timeout_seconds=configured_timeout,
    )

    def fake_load_config(project_root: Path):
        config_calls.append(project_root)
        return config

    monkeypatch.setattr(server, "load_app_config", fake_load_config)
    app = create_app(
        db_path=tmp_path / "monitor.db",
        project_root=tmp_path,
        client_factory=lambda: FakeDouyinClient(),
        scan_service=FakeScanService(),
    )

    with TestClient(app):
        assert app.state.video_proxy.timeout == configured_timeout
        assert app.state.video_proxy.user_agent == "configured-test-agent"

    assert config_calls == [tmp_path]


def test_content_summary_routes_use_injected_service(api):
    client, _, _, _, app = api

    class FakeSummaryService:
        def categories(self):
            return {"version": 1, "forms": [], "topics": []}

        def build(self, **kwargs):
            return {
                "hours": kwargs.get("hours", 24),
                "total_videos": 0,
                "analysis_count": 0,
                "degraded_count": 0,
                "analysis_availability": "degraded",
                "pending_ids": [],
                "groups": [],
                "items": [],
                "forms": [],
                "topics": [],
                "failed_ids": [],
                "start_time": 0,
                "end_time": 0,
                "classified_count": 0,
            }

        def build_digest(self, **kwargs):
            return {
                "hours": kwargs.get("hours", 24),
                "total_videos": 0,
                "analyzed_count": 0,
                "digest": None,
                "digest_status": "insufficient",
                "digest_message": "可分析内容不足（0 条），暂不生成综述。",
                "digest_error": None,
                "generated_at": None,
                "start_time": 0,
                "end_time": 0,
                "topics": [],
            }

        def build_ai(self, **kwargs):
            return {
                "hours": kwargs.get("hours", 24),
                "total_videos": 0,
                "ai_total": 0,
                "analyzed_count": 0,
                "digest": None,
                "digest_status": "insufficient",
                "digest_message": "可分析 AI 内容不足（0 条），暂不生成技术综述。",
                "digest_error": None,
                "generated_at": None,
                "start_time": 0,
                "end_time": 0,
                "groups": [],
                "domains": [],
            }

    app.state.summary_service = FakeSummaryService()
    assert client.get("/api/content-summary/categories").status_code == 200
    summary = client.get("/api/content-summary", params={"hours": 48})
    assert summary.status_code == 200
    assert summary.json()["hours"] == 48
    assert client.get("/api/content-summary", params={"hours": 12}).status_code == 422
    digest = client.get("/api/content-summary/digest", params={"hours": 24})
    assert digest.status_code == 200
    assert digest.json()["digest_status"] == "insufficient"
    assert client.get("/api/content-summary/digest", params={"hours": 12}).status_code == 422
    ai = client.get("/api/content-summary/ai", params={"hours": 24})
    assert ai.status_code == 200
    assert ai.json()["ai_total"] == 0
    assert client.get("/api/content-summary/ai", params={"hours": 12}).status_code == 422
    refresh = client.post("/api/content-summary/refresh", json={"hours": 24})
    assert refresh.status_code == 200


def test_summary_task_slot_drops_results_past_ttl():
    def settled(value: dict[str, object]) -> server.Future:
        future: server.Future = server.Future()
        future.set_result(value)
        return future

    running: server.Future = server.Future()
    tasks: dict[str, tuple[float, server.Future]] = {
        "done": (100.0, settled({"digest_status": "cached"})),
        "running": (100.0, running),
    }

    reused = server.take_fresh_task(tasks, "done", now=399.0, ttl_seconds=300.0)
    assert reused is not None and reused.result() == {"digest_status": "cached"}
    assert server.take_fresh_task(tasks, "running", now=399.0, ttl_seconds=300.0) is running
    assert server.take_fresh_task(tasks, "absent", now=399.0, ttl_seconds=300.0) is None

    # A finished result older than the TTL is dropped so the next request
    # rebuilds the digest instead of replaying it.
    assert server.take_fresh_task(tasks, "done", now=401.0, ttl_seconds=300.0) is None
    assert "done" not in tasks
    # An in-flight task is never evicted, however long it has been running.
    assert server.take_fresh_task(tasks, "running", now=9999.0, ttl_seconds=300.0) is running


def test_scan_routes_use_safe_methods_and_injected_service(api):
    client, _, _, fake_scan, _ = api

    assert client.get("/api/scan").status_code == 405
    assert client.post("/api/scan", params={"days": 3}).json() == {
        "status": "started",
        "days": 3,
    }
    assert client.get("/api/scan/status").json() == {
        "status": "idle",
        "started_at": None,
        "last_run_at": None,
        "last_result": None,
        "last_error": None,
    }
    assert client.post("/api/blogger/one/sync", params={"days": 7}).json() == {
        "status": "started",
        "blogger_id": "one",
        "days": 7,
    }
    assert client.post("/api/scan", params={"days": 0}).status_code == 422
    assert client.post("/api/blogger/missing/sync").status_code == 404
    assert fake_scan.calls == [("all", None, 3), ("blogger", "one", 7)]


def test_scan_routes_map_already_running_to_conflict(api):
    client, _, _, fake_scan, _ = api
    conflict = {
        "status": "already_running",
        "started_at": "2026-07-27T10:00:00+08:00",
    }
    fake_scan.start_all_response = conflict
    fake_scan.start_blogger_response = conflict

    all_response = client.post("/api/scan")
    blogger_response = client.post("/api/blogger/one/sync")

    assert all_response.status_code == 409
    assert all_response.json() == conflict
    assert blogger_response.status_code == 409
    assert blogger_response.json() == conflict


def test_video_preview_returns_metadata_and_controlled_errors(api):
    client, _, _, _, app = api
    video_proxy = app.state.video_proxy
    video_proxy.preview_results = {
        "video-one": {
            "status": "success",
            "video_id": "video-one",
            "video_url": "https://v3.douyinvod.com/play?video_id=video-one",
            "stream_url": "/api/video_stream/video-one",
            "title": "First",
            "cover": "cover-one",
        },
        "unavailable": {
            "status": "error",
            "code": "video_unavailable",
            "message": "Video URL is unavailable.",
        },
        "timeout": {
            "status": "error",
            "code": "upstream_timeout",
            "message": "Douyin video request timed out.",
        },
    }

    success = client.get("/api/video_preview/video-one")
    unavailable = client.get("/api/video_preview/unavailable")
    timeout = client.get("/api/video_preview/timeout")

    assert success.status_code == 200
    assert success.json()["stream_url"] == "/api/video_stream/video-one"
    assert unavailable.status_code == 404
    assert unavailable.json()["detail"]["code"] == "video_unavailable"
    assert timeout.status_code == 502
    assert timeout.json()["detail"]["code"] == "upstream_timeout"


def test_video_stream_forwards_chunks_and_closes_fake_upstream(api):
    client, _, _, _, app = api
    video_proxy = app.state.video_proxy

    def chunks():
        try:
            yield b"abc"
            yield b"def"
        finally:
            video_proxy.closed_streams.append("video-one")

    video_proxy.stream_results["video-one"] = {
        "status": "success",
        "status_code": 200,
        "content_type": "video/mp4",
        "content_length": "6",
        "content_range": None,
        "accept_ranges": "bytes",
        "chunks": chunks(),
    }
    video_proxy.stream_results["upstream-error"] = {
        "status": "error",
        "code": "upstream_error",
        "message": "Douyin video request failed.",
    }

    success = client.get("/api/video_stream/video-one")
    failure = client.get("/api/video_stream/upstream-error")
    missing = client.get("/api/video_stream/missing")

    assert success.status_code == 200
    assert success.content == b"abcdef"
    assert success.headers["content-type"].startswith("video/mp4")
    assert success.headers["content-length"] == "6"
    assert success.headers["accept-ranges"] == "bytes"
    assert video_proxy.closed_streams == ["video-one"]
    assert failure.status_code == 502
    assert failure.json()["detail"]["code"] == "upstream_error"
    assert missing.status_code == 404


def test_video_stream_supports_range_requests(api):
    client, _, _, _, app = api
    video_proxy = app.state.video_proxy

    video_proxy.stream_results["video-one"] = {
        "status": "success",
        "status_code": 206,
        "content_type": "video/mp4",
        "content_length": "4",
        "content_range": "bytes 2-5/6",
        "accept_ranges": "bytes",
        "chunks": iter([b"cdef"]),
    }

    response = client.get(
        "/api/video_stream/video-one", headers={"Range": "bytes=2-5"}
    )

    assert response.status_code == 206
    assert response.content == b"cdef"
    assert response.headers["content-range"] == "bytes 2-5/6"
    assert response.headers["content-length"] == "4"
    assert response.headers["accept-ranges"] == "bytes"
    assert video_proxy.range_headers == ["bytes=2-5"]


def test_app_shutdown_terminates_an_active_scan(tmp_path):
    class BlockingProcess:
        def __init__(self) -> None:
            self.returncode = None
            self.entered = threading.Event()
            self.release = threading.Event()
            self.completed = threading.Event()
            self.terminated = False

        def communicate(self, timeout=None):
            self.entered.set()
            assert self.release.wait(timeout=2)
            self.completed.set()
            return "", ""

        def poll(self):
            return self.returncode

        def terminate(self):
            self.terminated = True
            self.returncode = -15
            self.release.set()

        def kill(self):
            self.returncode = -9
            self.release.set()

    process = BlockingProcess()
    process_calls: list[dict[str, object]] = []

    def process_factory(_command, **kwargs):
        process_calls.append(kwargs)
        return process

    db_path = tmp_path / "monitor.db"
    scan_service = ScanService(
        project_root=tmp_path,
        process_factory=process_factory,
        timeout_seconds=60,
    )
    app = create_app(
        db_path=db_path,
        project_root=tmp_path,
        client_factory=lambda: FakeDouyinClient(),
        scan_service=scan_service,
    )

    with TestClient(app) as client:
        assert client.post("/api/scan").status_code == 200
        assert process.entered.wait(timeout=1)

    assert process_calls[0]["stdout"] is subprocess.PIPE
    assert process.terminated is True
    assert process.completed.is_set()
    assert process.poll() is not None
    assert scan_service.status()["status"] == "idle"


# ---------------------------------------------------------------------------
# Add blogger: video link, nickname, sync_days
# ---------------------------------------------------------------------------


def test_add_blogger_via_video_link(api):
    client, db_path, fake_client, fake_scan, _ = api
    fake_client.video_info["https://v.douyin.com/UmF-ODGPX_s/"] = {
        "sec_uid": "sec-vid-001",
        "nickname": "测试博主",
        "video_id": "7777",
        "title": "测试视频",
    }

    resp = client.post("/api/blogger", json={
        "ref": "https://v.douyin.com/UmF-ODGPX_s/",
        "sync_days": 0,
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["blogger"]["blogger_id"] == "sec-vid-001"
    assert data["blogger"]["alias"] == "测试博主"
    assert data["sync_status"] == "not_requested"


def test_add_blogger_via_share_text_with_noise(api):
    client, db_path, fake_client, fake_scan, _ = api
    share_text = "6.41 B@g.oQ FhO:/ 04/23 :3pm   https://v.douyin.com/UmF-ODGPX_s/ 复制此链接，打开Dou音搜索，直接观看视频！"
    fake_client.video_info["https://v.douyin.com/UmF-ODGPX_s/"] = {
        "sec_uid": "sec-vid-002",
        "nickname": "口令博主",
        "video_id": "8888",
        "title": "口令视频",
    }

    resp = client.post("/api/blogger", json={
        "ref": share_text,
        "sync_days": 0,
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["blogger"]["blogger_id"] == "sec-vid-002"
    assert data["blogger"]["alias"] == "口令博主"
    # Ensure the extracted URL (not the full text) was passed to the client
    assert "https://v.douyin.com/UmF-ODGPX_s/" in fake_client.calls


def test_add_blogger_nickname_priority_user_alias_over_api(api):
    client, db_path, fake_client, fake_scan, _ = api
    fake_client.video_info["https://v.douyin.com/abc/"] = {
        "sec_uid": "sec-prio",
        "nickname": "接口昵称",
        "video_id": "9999",
        "title": "x",
    }

    resp = client.post("/api/blogger", json={
        "ref": "https://v.douyin.com/abc/",
        "alias": "用户自定义",
        "sync_days": 0,
    })
    assert resp.status_code == 201
    assert resp.json()["blogger"]["alias"] == "用户自定义"


def test_add_blogger_user_profile_nickname_fallback(api):
    client, db_path, fake_client, fake_scan, _ = api
    fake_client.resolved["https://www.douyin.com/user/sec-profile"] = "sec-profile"
    fake_client.nicknames["sec-profile"] = "主页昵称"

    resp = client.post("/api/blogger", json={
        "ref": "https://www.douyin.com/user/sec-profile",
        "sync_days": 0,
    })
    assert resp.status_code == 201
    assert resp.json()["blogger"]["alias"] == "主页昵称"


def test_add_blogger_sync_days_triggers_scan(api):
    client, db_path, fake_client, fake_scan, _ = api
    fake_client.video_info["https://v.douyin.com/sync/"] = {
        "sec_uid": "sec-sync",
        "nickname": "同步博主",
        "video_id": "1111",
        "title": "sync",
    }

    resp = client.post("/api/blogger", json={
        "ref": "https://v.douyin.com/sync/",
        "sync_days": 7,
    })
    assert resp.status_code == 201
    assert resp.json()["sync_status"] == "started"
    assert ("blogger", "sec-sync", 7) in fake_scan.calls


def test_add_blogger_sync_days_zero_no_scan(api):
    client, db_path, fake_client, fake_scan, _ = api
    fake_client.video_info["https://v.douyin.com/nosync/"] = {
        "sec_uid": "sec-nosync",
        "nickname": "不同步",
        "video_id": "2222",
        "title": "nosync",
    }

    resp = client.post("/api/blogger", json={
        "ref": "https://v.douyin.com/nosync/",
        "sync_days": 0,
    })
    assert resp.status_code == 201
    assert resp.json()["sync_status"] == "not_requested"
    assert len(fake_scan.calls) == 0


def test_is_video_ref_and_extract_url():
    """Unit test helper functions directly."""
    assert server._is_video_ref("https://v.douyin.com/abc/") is True
    assert server._is_video_ref("https://www.douyin.com/video/123") is True
    assert server._is_video_ref("https://www.douyin.com/user/sec123") is False
    assert server._is_video_ref("MS4wLjABAAAA") is False
    share = "6.41 B@g.oQ https://v.douyin.com/UmF-ODGPX_s/ 复制此链接"
    assert server._is_video_ref(share) is True
    assert server._extract_url(share) == "https://v.douyin.com/UmF-ODGPX_s/"
    assert server._extract_url("https://v.douyin.com/x/") == "https://v.douyin.com/x/"
    assert server._extract_url("MS4wLjABAAAA") == "MS4wLjABAAAA"
