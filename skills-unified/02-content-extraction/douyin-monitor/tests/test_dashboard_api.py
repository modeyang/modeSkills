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

    def resolve_blogger_id(self, ref: str) -> str:
        self.calls.append(ref)
        if ref not in self.resolved:
            raise MonitorError("invalid_input", f"Unable to resolve blogger id from: {ref}")
        return self.resolved[ref]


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

    def preview(self, video_id: str) -> dict[str, object]:
        return self.preview_results.get(
            video_id,
            {
                "status": "error",
                "code": "video_not_found",
                "message": "Video not found.",
            },
        )

    def open_stream(self, video_id: str) -> dict[str, object]:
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
    fake_client = FakeDouyinClient({"https://v.douyin.com/new/": "two"})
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
            "ref": "https://v.douyin.com/new/",
            "alias": "Beta",
            "tags": ["finance", "AI"],
        },
    )
    assert created.status_code == 201
    assert created.json()["blogger"]["blogger_id"] == "two"
    assert created.json()["blogger"]["tags"] == ["finance", "AI"]
    assert fake_client.calls == ["https://v.douyin.com/new/"]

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
        json={"ref": "https://v.douyin.com/new/", "alias": "Alpha"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["code"] == "duplicate_alias"

    assert client.put("/api/blogger/missing", json={"enabled": False}).status_code == 404
    assert client.delete("/api/blogger/missing").status_code == 404
    assert client.post("/api/blogger", json={"alias": "No ref"}).status_code == 422
    unresolved = client.post(
        "/api/blogger", json={"ref": "https://v.douyin.com/unknown/"}
    )
    assert unresolved.status_code == 422
    assert unresolved.json()["detail"]["code"] == "invalid_input"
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
        "content_type": "video/mp4",
        "content_length": "6",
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
    assert video_proxy.closed_streams == ["video-one"]
    assert failure.status_code == 502
    assert failure.json()["detail"]["code"] == "upstream_error"
    assert missing.status_code == 404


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
