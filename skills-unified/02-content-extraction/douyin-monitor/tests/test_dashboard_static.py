from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from web.server import create_app


SKILL_ROOT = Path(__file__).resolve().parents[1]
STATIC_ROOT = SKILL_ROOT / "web" / "static"


class _FakeScanService:
    def shutdown(self, timeout: float) -> None:
        del timeout


class _FakeVideoProxy:
    pass


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        db_path=tmp_path / "monitor.db",
        project_root=tmp_path,
        client_factory=lambda: object(),
        scan_service=_FakeScanService(),
        video_proxy=_FakeVideoProxy(),
    )
    return TestClient(app)


def test_root_serves_packaged_html_and_only_local_assets(tmp_path):
    with _client(tmp_path) as client:
        response = client.get("/")
        stylesheet = client.get("/static/css/styles.css")
        script = client.get("/static/js/app.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    # Assets must revalidate, otherwise an edited bundle can be reused.
    assert response.headers["cache-control"] == "no-cache"
    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert stylesheet.headers["cache-control"] == "no-cache"
    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]
    assert script.headers["cache-control"] == "no-cache"

    html = response.text
    assert 'href="/static/css/styles.css"' in html
    assert 'src="/static/js/app.js"' in html
    asset_urls = re.findall(r'(?:href|src)="([^"]+)"', html)
    assert asset_urls
    assert all(url.startswith("/static/") for url in asset_urls)
    assert not re.search(r"https?://", html, flags=re.IGNORECASE)


def test_assets_have_no_machine_paths_external_dependencies_or_process_ui():
    assets = [
        STATIC_ROOT / "index.html",
        STATIC_ROOT / "css" / "styles.css",
        STATIC_ROOT / "js" / "app.js",
    ]
    combined = "\n".join(path.read_text(encoding="utf-8") for path in assets)

    assert "/Users/" not in combined
    assert "cdnjs" not in combined.lower()
    assert "unpkg" not in combined.lower()
    assert "/api/process" not in combined
    assert "INVESTRAG" not in combined


def test_javascript_uses_safe_methods_and_dom_rendering():
    javascript = (STATIC_ROOT / "js" / "app.js").read_text(encoding="utf-8")

    assert re.search(
        r'request\("/api/scan\?days="[^\n]+method:\s*"POST"',
        javascript,
    )
    assert re.search(
        r'/sync\?days="[^\n]+method:\s*"POST"',
        javascript,
    )
    assert "innerHTML" not in javascript
    assert "textContent" in javascript
    assert "createElement" in javascript
    assert "window.confirm" in javascript


def test_video_loading_ignores_stale_and_aborted_requests():
    javascript = (STATIC_ROOT / "js" / "app.js").read_text(encoding="utf-8")
    load_videos = javascript.split("async function loadVideos()", 1)[1].split(
        "function renderVideos", 1
    )[0]

    version_index = load_videos.index(
        "const requestVersion = ++state.videoRequestVersion;"
    )
    abort_index = load_videos.index("state.videoAbortController.abort()")
    request_index = load_videos.index("await request(")
    success_guard_index = load_videos.index(
        "if (requestVersion !== state.videoRequestVersion) return;"
    )
    state_write_index = load_videos.index("state.totalVideos =")
    error_guard_index = load_videos.index(
        'if (error.name === "AbortError" || requestVersion !== state.videoRequestVersion) return;'
    )
    error_render_index = load_videos.index(
        'showNotice(byId("page-status"), "error"'
    )

    assert version_index < abort_index < request_index
    assert "signal: controller.signal" in load_videos
    assert request_index < success_guard_index < state_write_index
    assert error_guard_index < error_render_index


def test_management_controls_cover_required_workflows():
    html = (STATIC_ROOT / "index.html").read_text(encoding="utf-8")
    javascript = (STATIC_ROOT / "js" / "app.js").read_text(encoding="utf-8")

    for control_id in (
        "tab-invest",
        "tab-ai",
        "tab-library",
        "panel-invest",
        "panel-ai",
        "panel-library",
        "summary-hours",
        "summary-refresh",
        "summary-groups",
        "ai-groups",
        "add-blogger-form",
        "blogger-list",
        "start-date",
        "end-date",
        "tag-filter",
        "previous-page",
        "next-page",
        "sync-all",
        "video-dialog",
    ):
        assert f'id="{control_id}"' in html

    for method in (
        "POST",
        "PUT",
        "DELETE",
    ):
        assert f'method: "{method}"' in javascript
    assert "/api/video_preview/" in javascript
    assert "/api/video_stream/" in javascript
    assert "/api/content-summary" in javascript
    assert 'role="tabpanel"' in html
    assert "aria-selected" in javascript


def test_static_mount_does_not_shadow_api_routes(tmp_path):
    with _client(tmp_path) as client:
        health = client.get("/api/health")
        missing_api = client.get("/api/not-a-route")

    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    assert missing_api.status_code == 404
    assert missing_api.headers["content-type"].startswith("application/json")
