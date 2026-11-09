import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dashboard import app as dashboard_app_module
from dashboard.app import DashboardApp
from dashboard.render import render_index
from dashboard.tests.test_queries import _create_report, _seed_db


def create_seed_dashboard_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    try:
        _seed_db(conn)
    finally:
        conn.close()


def create_report_fixture(report_dir: Path) -> None:
    _create_report(report_dir, "post1")


def call_wsgi_json(
    app: DashboardApp,
    path: str,
    *,
    query_string: str = "",
    method: str = "GET",
) -> tuple[str, dict[str, str], object]:
    captured: dict[str, object] = {}

    def start_response(
        status: str,
        headers: list[tuple[str, str]],
        exc_info: object = None,
    ) -> None:
        del exc_info
        captured["status"] = status
        captured["headers"] = dict(headers)

    body_chunks = app.wsgi_app(
        {"PATH_INFO": path, "QUERY_STRING": query_string, "REQUEST_METHOD": method},
        start_response,
    )
    body = b"".join(body_chunks)
    return (
        captured["status"],
        captured["headers"],
        json.loads(body.decode("utf-8")),
    )


def call_wsgi_post(app: DashboardApp, path: str, payload: dict[str, object], *, origin: str) -> tuple[str, object]:
    captured: dict[str, object] = {}
    body = json.dumps(payload).encode("utf-8")
    def start_response(status: str, headers: list[tuple[str, str]], exc_info: object = None) -> None:
        captured["status"] = status
    app.wsgi_app({"PATH_INFO": path, "QUERY_STRING": "", "REQUEST_METHOD": "POST", "HTTP_ORIGIN": origin,
                  "HTTP_HOST": "localhost", "wsgi.url_scheme": "http", "CONTENT_TYPE": "application/json",
                  "CONTENT_LENGTH": str(len(body)), "wsgi.input": __import__("io").BytesIO(body)}, start_response)
    return captured["status"], json.loads(b"".join(app.wsgi_app({"PATH_INFO": path, "QUERY_STRING": "", "REQUEST_METHOD": "POST", "HTTP_ORIGIN": origin,
                  "HTTP_HOST": "localhost", "wsgi.url_scheme": "http", "CONTENT_TYPE": "application/json",
                  "CONTENT_LENGTH": str(len(body)), "wsgi.input": __import__("io").BytesIO(body)}, lambda *args: None)).decode())


def call_wsgi_html(
    app: DashboardApp,
    path: str,
    *,
    query_string: str = "",
) -> tuple[str, dict[str, str], str]:
    captured: dict[str, object] = {}

    def start_response(
        status: str,
        headers: list[tuple[str, str]],
        exc_info: object = None,
    ) -> None:
        del exc_info
        captured["status"] = status
        captured["headers"] = dict(headers)

    body_chunks = app.wsgi_app(
        {"PATH_INFO": path, "QUERY_STRING": query_string},
        start_response,
    )
    body = b"".join(body_chunks)
    return (
        captured["status"],
        captured["headers"],
        body.decode("utf-8"),
    )


class DashboardAppRouteTest(unittest.TestCase):
    def test_pipeline_python_falls_back_from_python39(self) -> None:
        with patch.dict("os.environ", {"FINAGENT_PYTHON_BIN": ""}, clear=False):
            with patch.object(dashboard_app_module.sys, "version_info", (3, 9, 6)):
                with patch.object(dashboard_app_module.Path, "is_file", return_value=True):
                    self.assertEqual(
                        dashboard_app_module._pipeline_python(),
                        "/opt/homebrew/bin/python3.11",
                    )

    def test_sync_environment_exposes_node_tools(self) -> None:
        with patch.dict(
            "os.environ",
            {"PATH": "/usr/bin", "FINAGENT_ENABLE_AUTHOR_SYNC": "true"},
            clear=False,
        ):
            env = dashboard_app_module._sync_environment()

        self.assertIn("/opt/homebrew/bin", env["PATH"].split(":"))
        self.assertEqual(env["FINAGENT_ENABLE_AUTHOR_SYNC"], "false")

    def test_observability_routes_return_explicit_status(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            report_dir = Path(td) / "reports"
            create_seed_dashboard_db(db_path)
            create_report_fixture(report_dir)
            app = DashboardApp(db_path=db_path, report_dir=report_dir)

            for path in ("/api/health", "/api/runs", "/api/sources", "/api/events"):
                status, headers, payload = call_wsgi_json(app, path)
                self.assertEqual(status, "200 OK")
                self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
                self.assertIn(payload["status"], {"ok", "empty", "unavailable", "degraded"})

            status, _, payload = call_wsgi_json(app, "/api/health")
            self.assertEqual(status, "200 OK")
            self.assertEqual(payload["counts"]["items"], 1)
            self.assertEqual(payload["counts"]["reports"], 1)

    def test_observability_routes_report_missing_optional_tables(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE raw_events(id INTEGER PRIMARY KEY, source TEXT, fetched_at TEXT)")
            conn.execute("CREATE TABLE fact_signals(id INTEGER PRIMARY KEY, generated_at TEXT)")
            conn.execute("CREATE TABLE events(event_key TEXT PRIMARY KEY)")
            conn.commit()
            conn.close()
            app = DashboardApp(db_path=db_path)

            status, _, runs = call_wsgi_json(app, "/api/runs")
            self.assertEqual(status, "200 OK")
            self.assertEqual(runs["status"], "unavailable")

            status, _, events = call_wsgi_json(app, "/api/events")
            self.assertEqual(status, "200 OK")
            self.assertEqual(events["status"], "unavailable")

    def test_api_feed_returns_json_payload(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            report_dir = Path(td) / "reports"
            create_seed_dashboard_db(db_path)
            create_report_fixture(report_dir)
            app = DashboardApp(db_path=db_path, report_dir=report_dir)

            status, headers, body = app.handle_json("/api/feed")

            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            payload = json.loads(body.decode("utf-8"))
            self.assertIn("items", payload)
            self.assertEqual(payload["items"][0]["raw_event_id"], 1)

    def test_wsgi_api_feed_returns_json_payload(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            report_dir = Path(td) / "reports"
            create_seed_dashboard_db(db_path)
            create_report_fixture(report_dir)
            app = DashboardApp(db_path=db_path, report_dir=report_dir)

            status, headers, payload = call_wsgi_json(app, "/api/feed")

            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertIn("items", payload)
            self.assertEqual(payload["items"][0]["raw_event_id"], 1)

    def test_wsgi_api_feed_accepts_limit_and_offset(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                INSERT INTO raw_events(
                    id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json
                )
                VALUES(
                    2, 'bird', 'def', 'beta', 'Beta',
                    '2026-04-18T10:00:00+00:00', '2026-04-18T10:01:00+00:00',
                    '{"text":"newer"}'
                )
                """
            )
            conn.commit()
            conn.close()
            app = DashboardApp(db_path=db_path)

            status, headers, payload = call_wsgi_json(
                app,
                "/api/feed",
                query_string="limit=1&offset=1",
            )

            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual(len(payload["items"]), 1)
            self.assertEqual(payload["items"][0]["raw_event_id"], 2)

    def test_wsgi_api_feed_accepts_author_latest_filters(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                INSERT INTO raw_events(
                    id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json
                )
                VALUES
                    (2, 'bird', 'def', 'alpha', 'Alpha', '2026-04-18T10:00:00+00:00', '2026-04-18T10:01:00+00:00', '{"text":"alpha-newest"}'),
                    (3, 'bird', 'ghi', 'beta', 'Beta', '2026-04-18T09:30:00+00:00', '2026-04-18T09:31:00+00:00', '{"text":"beta-newest"}')
                """
            )
            conn.commit()
            conn.close()
            app = DashboardApp(db_path=db_path)

            status, headers, payload = call_wsgi_json(
                app,
                "/api/feed",
                query_string="latest_per_author=1&limit=10",
            )
            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual([item["raw_event_id"] for item in payload["items"]], [1, 2, 3])

            status, headers, payload = call_wsgi_json(
                app,
                "/api/feed",
                query_string="author=alpha&latest_only=1",
            )
            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual(len(payload["items"]), 1)
            self.assertEqual(payload["items"][0]["raw_event_id"], 2)

    def test_wsgi_api_feed_accepts_score_filters(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, payload = call_wsgi_json(
                app,
                "/api/feed",
                query_string="min_score=79&limit=10",
            )

            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual(payload["items"], [])

    def test_wsgi_api_bloggers_and_detail_return_profiles(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, payload = call_wsgi_json(app, "/api/bloggers")
            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual(payload["items"][0]["username"], "alice")

            status, _, detail = call_wsgi_json(app, "/api/blogger/alice")
            self.assertEqual(status, "200 OK")
            self.assertEqual(detail["identity"]["username"], "alice")

    def test_wsgi_api_blogger_returns_404_for_unknown_author(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, _, payload = call_wsgi_json(app, "/api/blogger/not-found")

            self.assertEqual(status, "404 Not Found")
            self.assertEqual(payload["error"], "not_found")

    def test_wsgi_api_blogger_sync_starts_a_job(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)
            job = {"id": "job-1", "username": "alice", "status": "queued"}

            with patch.object(app, "_start_blogger_sync", return_value=job):
                status, _, payload = call_wsgi_json(
                    app,
                    "/api/blogger/alice/sync",
                    method="POST",
                )

            self.assertEqual(status, "202 Accepted")
            self.assertEqual(payload["job"]["id"], "job-1")

    def test_wsgi_api_blogger_sync_reports_job_status(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)
            app._sync_jobs["job-1"] = {
                "id": "job-1",
                "username": "alice",
                "status": "completed",
            }

            status, _, payload = call_wsgi_json(
                app,
                "/api/blogger/alice/sync",
                query_string="job_id=job-1",
            )

            self.assertEqual(status, "200 OK")
            self.assertEqual(payload["job"]["status"], "completed")

    def test_feedback_post_rejects_cross_origin_and_links_unscored_raw_event(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute("DELETE FROM fact_signals")
            conn.commit()
            conn.close()
            app = DashboardApp(db_path=db_path)
            status, payload = call_wsgi_post(app, "/api/feedback", {"raw_event_id": 1, "label": "useful"}, origin="https://evil.example")
            self.assertEqual(status, "403 Forbidden")
            status, payload = call_wsgi_post(app, "/api/feedback", {"raw_event_id": 1, "label": "useful"}, origin="http://localhost")
            self.assertEqual(status, "201 Created")
            conn = sqlite3.connect(db_path)
            row = conn.execute("SELECT raw_event_id, label FROM raw_feedback").fetchone()
            self.assertEqual(conn.execute("SELECT count(*) FROM feedback").fetchone()[0], 0)
            conn.close()
            self.assertEqual(row, (1, "useful"))

    def test_task_feed_includes_unscored_relevant_and_omits_noise(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            conn = sqlite3.connect(db_path)
            conn.execute("INSERT INTO raw_events VALUES(2,'x-search','two','bob','Bob','2026-04-19T10:00:00+00:00','2026-04-19T10:01:00+00:00', '{\"text\":\"半导体公司产业研究\"}')")
            conn.execute("INSERT INTO normalized_posts(raw_event_id,canonical_text) VALUES(2,'半导体公司产业研究')")
            conn.execute("INSERT INTO raw_events VALUES(3,'x-search','three','spammer','Spam','2026-04-19T11:00:00+00:00','2026-04-19T11:01:00+00:00', '{\"text\":\"加我进群，扫码入群\"}')")
            conn.execute("INSERT INTO normalized_posts(raw_event_id,canonical_text) VALUES(3,'加我进群，扫码入群')")
            conn.commit(); conn.close()
            app = DashboardApp(db_path=db_path)
            status, _, payload = call_wsgi_json(app, "/api/feed", query_string="task=latest&limit=20")
            self.assertEqual(status, "200 OK")
            ids = [item["raw_event_id"] for item in payload["items"]]
            self.assertIn(2, ids)
            self.assertNotIn(3, ids)

    def test_feedback_rejects_invalid_id_and_malformed_origin(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)
            for raw_id in (True, 1.2, "1", -1):
                status, _ = call_wsgi_post(app, "/api/feedback", {"raw_event_id": raw_id, "label": "useful"}, origin="http://localhost")
                self.assertEqual(status, "400 Bad Request")
            status, _ = call_wsgi_post(app, "/api/feedback", {"raw_event_id": 1, "label": "useful"}, origin="http://[")
            self.assertEqual(status, "403 Forbidden")

    def test_api_trace_returns_404_for_missing_item(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, body = app.handle_json("/api/trace/999")

            self.assertEqual(status, "404 Not Found")

    def test_wsgi_api_trace_returns_404_for_missing_item(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, payload = call_wsgi_json(app, "/api/trace/999")

            self.assertEqual(status, "404 Not Found")
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertEqual(payload["error"], "not_found")


class DashboardShellTest(unittest.TestCase):
    def test_root_page_contains_feed_and_trace_shell(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, html = call_wsgi_html(app, "/")

            self.assertEqual(status, "200 OK")
            self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
            self.assertIn("投资讯息", html)
            self.assertIn("genre-tabs", html)
            self.assertIn("view-invest", html)
            self.assertIn("view-review", html)
            self.assertIn("分析复盘", html)
            self.assertIn("panel-invest-filters", html)
            self.assertIn("panel-review-filters", html)
            self.assertIn("最近 2 天", html)
            self.assertIn("最近 3 天", html)
            self.assertIn("Trace Detail", html)
            self.assertIn("/static/dashboard.js", html)
            self.assertIn("/static/dashboard.css", html)
            self.assertIn('id="filter-author"', html)
            self.assertIn('id="filter-min-score"', html)
            self.assertIn('id="filter-max-score"', html)
            self.assertIn('id="health-status"', html)
            self.assertIn('id="health-item-count"', html)
            self.assertIn('id="view-contract"', html)
            self.assertIn('data-theme-option="system"', html)
            self.assertIn('data-theme-option="light"', html)
            self.assertIn('data-theme-option="dark"', html)

    def test_dashboard_js_uses_60_second_polling(self) -> None:
        js_path = Path(__file__).resolve().parents[1] / "static" / "dashboard.js"
        self.assertTrue(js_path.exists())
        content = js_path.read_text(encoding="utf-8")
        self.assertIn("60000", content)
        self.assertIn("refreshHealth", content)
        self.assertIn('unavailable: "不可用"', content)

    def test_dashboard_js_formats_timestamps_without_raw_slice(self) -> None:
        js_path = Path(__file__).resolve().parents[1] / "static" / "dashboard.js"
        content = js_path.read_text(encoding="utf-8")
        self.assertIn('toLocaleString("zh-CN"', content)
        self.assertNotIn("slice(0, 16)", content)

    def test_dashboard_js_contains_empty_feed_state_copy(self) -> None:
        js_path = Path(__file__).resolve().parents[1] / "static" / "dashboard.js"
        content = js_path.read_text(encoding="utf-8")
        self.assertIn("暂无符合条件的投资讯息", content)
        self.assertIn("分析复盘", content)
        self.assertIn("/api/reports", content)

    def test_dashboard_js_wires_score_filters_and_content_card_actions(self) -> None:
        js_path = Path(__file__).resolve().parents[1] / "static" / "dashboard.js"
        content = js_path.read_text(encoding="utf-8")
        self.assertIn("min_score", content)
        self.assertIn("max_score", content)
        self.assertIn('data-feedback="useful"', content)
        self.assertIn('data-feedback="useless"', content)
        self.assertIn('data-feedback="neutral"', content)
        self.assertIn("处理详情 · Trace", content)
        self.assertIn("data-task", content)

    def test_dashboard_css_keeps_hidden_hint_hidden(self) -> None:
        css_path = Path(__file__).resolve().parents[1] / "static" / "dashboard.css"
        content = css_path.read_text(encoding="utf-8")
        self.assertIn(".new-content-hint[hidden]", content)

    def test_dashboard_theme_is_persistent_and_token_based(self) -> None:
        dashboard_dir = Path(__file__).resolve().parents[1]
        js = (dashboard_dir / "static" / "dashboard.js").read_text(encoding="utf-8")
        css = (dashboard_dir / "static" / "dashboard.css").read_text(encoding="utf-8")
        self.assertIn('THEME_STORAGE_KEY = "finagent-dashboard-theme"', js)
        self.assertIn("window.localStorage.setItem", js)
        self.assertIn('document.body.dataset.theme = resolved', js)
        self.assertIn('body[data-theme="light"]', css)
        self.assertIn("Theme tokens live in one place", css)

    def test_static_assets_are_served(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "dashboard.db"
            create_seed_dashboard_db(db_path)
            app = DashboardApp(db_path=db_path)

            status, headers, _ = call_wsgi_html(app, "/static/dashboard.css")
            self.assertEqual(status, "200 OK")
            self.assertTrue(headers["Content-Type"].startswith("text/css"))

            status, headers, _ = call_wsgi_html(app, "/static/dashboard.js")
            self.assertEqual(status, "200 OK")
            self.assertTrue(
                headers["Content-Type"].startswith("text/javascript")
                or headers["Content-Type"].startswith("application/javascript")
            )


class DashboardInteractionContractTest(unittest.TestCase):
    def test_root_page_contains_stable_selection_hooks(self) -> None:
        html = render_index()
        self.assertIn('id="feed-list"', html)
        self.assertIn('id="trace-detail"', html)
        self.assertIn('id="filter-author"', html)
        self.assertIn('class="panel detail-panel"', html)

    def test_dashboard_js_refreshes_feed_without_forcing_scroll_jump(self) -> None:
        content = (Path(__file__).resolve().parents[1] / "static" / "dashboard.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("selectedRawEventId", content)
        self.assertIn("refreshFeed", content)
        self.assertIn("refreshTraceDetail", content)
        self.assertIn("latestFeedIds", content)
        self.assertIn("renderFeed(feedItems, true)", content)
