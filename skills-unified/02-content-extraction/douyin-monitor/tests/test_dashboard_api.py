from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from scripts.errors import MonitorError
from scripts.models import VideoRecord
from scripts.sqlite_store import SQLiteStore
from web import server
from web.server import create_app


class FakeDouyinClient:
    def __init__(self, resolved: dict[str, str] | None = None) -> None:
        self.resolved = resolved or {}
        self.calls: list[str] = []

    def resolve_blogger_id(self, ref: str) -> str:
        self.calls.append(ref)
        if ref not in self.resolved:
            raise MonitorError("invalid_input", f"Unable to resolve blogger id from: {ref}")
        return self.resolved[ref]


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
    app = create_app(
        db_path=db_path,
        project_root=tmp_path,
        client_factory=lambda: fake_client,
    )
    with TestClient(app) as client:
        yield client, db_path, fake_client, app


def test_app_factory_read_routes_are_deterministic_and_isolated(api, tmp_path):
    client, db_path, _, app = api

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
    assert {"bloggers", "videos", "state", "video_processing"} <= tables


def test_app_does_not_authorize_cross_origin_requests(api):
    client, _, _, _ = api

    response = client.get(
        "/api/health", headers={"Origin": "https://untrusted.example"}
    )

    assert "access-control-allow-origin" not in response.headers


def test_mutation_preflight_does_not_authorize_untrusted_origin(api):
    client, _, _, _ = api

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
    client, _, _, _ = api

    assert client.get("/api/blogger/missing").status_code == 404
    assert client.get("/api/videos", params={"limit": 0}).status_code == 422
    invalid_date = client.get("/api/videos", params={"start_date": "07-26-2026"})
    assert invalid_date.status_code == 422
    assert invalid_date.json()["detail"]["code"] == "invalid_date"


def test_create_update_delete_blogger_and_cascade(api):
    client, db_path, fake_client, _ = api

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
    client, _, _, _ = api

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
