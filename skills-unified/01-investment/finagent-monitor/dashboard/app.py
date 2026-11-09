from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from wsgiref.simple_server import make_server

try:
    from .blogger_profiles import (
        blogger_exists,
        fetch_blogger_profile,
        fetch_blogger_profiles,
    )
    from .queries import (
        fetch_authors,
        fetch_event_clusters,
        fetch_feed_rows,
        fetch_health,
        fetch_ingestion_runs,
        fetch_report_content,
        fetch_reports,
        fetch_sector_rollup,
        fetch_source_status,
        fetch_trace_detail,
    )
except ImportError:
    from blogger_profiles import (  # noqa: F401
        blogger_exists,
        fetch_blogger_profile,
        fetch_blogger_profiles,
    )
    from queries import (  # noqa: F401
        fetch_authors,
        fetch_event_clusters,
        fetch_feed_rows,
        fetch_health,
        fetch_ingestion_runs,
        fetch_report_content,
        fetch_reports,
        fetch_sector_rollup,
        fetch_source_status,
        fetch_trace_detail,
    )

Headers = dict[str, str]
Response = tuple[str, Headers, bytes]


def _render_html(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _default_report_dir() -> Path:
    configured = os.getenv("FINAGENT_REPORT_DIR") or os.getenv("FINAGENT_REPORTS_DIR")
    return Path(configured).expanduser() if configured else Path.home() / ".finagent" / "reports"


def _pipeline_python() -> str:
    configured = os.environ.get("FINAGENT_PYTHON_BIN", "").strip()
    if configured:
        return configured
    if sys.version_info >= (3, 10):
        return sys.executable
    fallback = Path("/opt/homebrew/bin/python3.11")
    if fallback.is_file():
        return str(fallback)
    raise RuntimeError(
        "FinAgent sync requires Python 3.10+; set FINAGENT_PYTHON_BIN to a compatible interpreter"
    )


def _sync_environment() -> dict[str, str]:
    env = os.environ.copy()
    paths = [
        "/opt/homebrew/bin",
        "/usr/local/bin",
        *env.get("PATH", "").split(":"),
    ]
    env["PATH"] = ":".join(dict.fromkeys(path for path in paths if path))
    env["FINAGENT_ENABLE_AUTHOR_SYNC"] = "false"
    env.setdefault("NODE_USE_ENV_PROXY", "1")
    return env


class DashboardApp:
    def __init__(self, db_path: Path | str, report_dir: Path | str | None = None) -> None:
        self.db_path = Path(db_path)
        configured_report_dir = os.getenv("FINAGENT_REPORT_DIR") or os.getenv("FINAGENT_REPORTS_DIR")
        default_report_dir = Path(configured_report_dir).expanduser() if configured_report_dir else self.db_path.parent / "reports"
        self.report_dir = Path(report_dir) if report_dir is not None else default_report_dir
        tmpl_dir = Path(__file__).resolve().parent / "templates"
        self.index_html = (tmpl_dir / "index.html").read_text(encoding="utf-8")
        self.static_dir = Path(__file__).resolve().parent / "static"
        self.skill_root = Path(__file__).resolve().parents[1]
        self._sync_jobs: dict[str, dict[str, object]] = {}
        self._sync_lock = threading.Lock()
        v3_dir = self.skill_root / "scripts" / "v3"
        if str(v3_dir) not in sys.path:
            sys.path.insert(0, str(v3_dir))

    def _save_feedback(self, environ: dict[str, object]) -> Response:
        origin = str(environ.get("HTTP_ORIGIN") or "")
        host = str(environ.get("HTTP_HOST") or "")
        scheme = str(environ.get("wsgi.url_scheme") or "http")
        fetch_site = str(environ.get("HTTP_SEC_FETCH_SITE") or "")
        try:
            parsed_origin = urlsplit(origin)
        except ValueError:
            return self._json_response("403 Forbidden", {"error": "cross_origin_forbidden"})
        if fetch_site == "cross-site" or (origin and (parsed_origin.scheme != scheme or parsed_origin.netloc != host)):
            return self._json_response("403 Forbidden", {"error": "cross_origin_forbidden"})
        if str(environ.get("CONTENT_TYPE") or "").split(";", 1)[0].strip().lower() != "application/json":
            return self._json_response("415 Unsupported Media Type", {"error": "application_json_required"})
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            if length < 1 or length > 4096:
                raise ValueError
            payload = json.loads(environ["wsgi.input"].read(length))
            raw_event_id = payload["raw_event_id"]
            if type(raw_event_id) is not int or raw_event_id <= 0:
                raise ValueError
            label = str(payload["label"]).lower()
            note = payload.get("note")
            if label not in {"useful", "useless", "neutral"} or (note is not None and (not isinstance(note, str) or len(note) > 1000)):
                raise ValueError
        except (ValueError, TypeError, KeyError, json.JSONDecodeError, UnicodeDecodeError):
            return self._json_response("400 Bad Request", {"error": "invalid_feedback"})
        import sqlite3
        try:
            conn = sqlite3.connect(f"file:{self.db_path.resolve().as_posix()}?mode=ro", uri=True)
            row = conn.execute(
                "SELECT (SELECT id FROM fact_signals WHERE raw_event_id=r.id ORDER BY generated_at DESC,id DESC LIMIT 1) FROM raw_events r WHERE r.id=?",
                (raw_event_id,),
            ).fetchone()
            conn.close()
        except sqlite3.Error:
            row = None
        if row is None:
            return self._json_response("404 Not Found", {"error": "not_found"})
        signal_id = row[0]
        try:
            from finagent_monitor_v3.feedback.service import add_feedback
            add_feedback(self.db_path, signal_id=signal_id, raw_event_id=raw_event_id, label=label, note=note)
        except (ValueError, sqlite3.Error):
            return self._json_response("500 Internal Server Error", {"error": "feedback_write_failed"})
        return self._json_response("201 Created", {"saved": True, "raw_event_id": raw_event_id, "signal_id": signal_id})

    def _json_response(self, status: str, payload: dict[str, object]) -> Response:
        return (
            status,
            {"Content-Type": "application/json; charset=utf-8"},
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        )

    def _html_response(self, status: str, body: str) -> Response:
        return (
            status,
            {"Content-Type": "text/html; charset=utf-8"},
            body.encode("utf-8"),
        )

    def _int(self, value: str, default: int) -> int:
        try:
            v = int(value)
            return max(0, v)
        except (ValueError, TypeError):
            return default

    def _bool(self, value: str) -> bool:
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    def _float_or_none(self, value: str | None) -> float | None:
        if value is None or str(value).strip() == "":
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def _serve_static(self, path: str) -> Response:
        relative = path[len("/static/") :]
        if not relative or ".." in relative:
            return self._html_response("404 Not Found", "<h1>Not Found</h1>")
        file_path = (self.static_dir / relative).resolve()
        if self.static_dir not in file_path.parents or not file_path.is_file():
            return self._html_response("404 Not Found", "<h1>Not Found</h1>")
        mime = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        return ("200 OK", {"Content-Type": f"{mime}; charset=utf-8"}, file_path.read_bytes())

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _run_blogger_sync(self, job_id: str, username: str) -> None:
        with self._sync_lock:
            job = self._sync_jobs.get(job_id)
            if job is None:
                return
            job["status"] = "running"
            job["started_at"] = self._now()

        env = _sync_environment()
        command = [
            _pipeline_python(),
            str(self.skill_root / "scripts" / "finagent-monitor-v3.py"),
            "--sources",
            "x-authors",
            "--x-priority-authors",
            username,
            "--x-author-limit",
            "100",
            "--x-author-sync-lookback-hours",
            "72",
            "--x-author-sync-max-pages",
            "3",
            "--mode",
            "intraday",
            "--no-report",
        ]
        try:
            completed = subprocess.run(
                command,
                cwd=self.skill_root,
                env=env,
                capture_output=True,
                text=True,
                timeout=600,
                check=False,
            )
            output = ((completed.stdout or "") + (completed.stderr or ""))[-6000:]
            run = self._latest_author_run(username)
            status = "completed" if completed.returncode == 0 else "failed"
            with self._sync_lock:
                job = self._sync_jobs.get(job_id)
                if job is not None:
                    job.update(
                        status=status,
                        finished_at=self._now(),
                        returncode=completed.returncode,
                        output=output,
                        run=run,
                    )
        except subprocess.TimeoutExpired as exc:
            with self._sync_lock:
                job = self._sync_jobs.get(job_id)
                if job is not None:
                    job.update(
                        status="failed",
                        finished_at=self._now(),
                        returncode=None,
                        output=f"同步超时（600 秒）\\n{str(exc)}",
                    )
        except Exception as exc:  # noqa: BLE001
            with self._sync_lock:
                job = self._sync_jobs.get(job_id)
                if job is not None:
                    job.update(
                        status="failed",
                        finished_at=self._now(),
                        returncode=None,
                        output=str(exc),
                    )

    def _latest_author_run(self, username: str) -> dict[str, object] | None:
        import sqlite3

        try:
            conn = sqlite3.connect(str(self.db_path), timeout=10)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT source, status, fetched_count, inserted_raw_count,
                       normalized_count, signal_count, error_text, ended_at
                FROM ingestion_runs
                WHERE source = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (f"x-authors:{username}",),
            ).fetchone()
            conn.close()
        except sqlite3.Error:
            return None
        return dict(row) if row is not None else None

    def _start_blogger_sync(self, username: str) -> dict[str, object]:
        clean_username = username.strip().lstrip("@").lower()
        with self._sync_lock:
            for job in reversed(list(self._sync_jobs.values())):
                if (
                    job.get("username") == clean_username
                    and job.get("status") in {"queued", "running"}
                ):
                    return dict(job)
            job_id = uuid.uuid4().hex[:12]
            job = {
                "id": job_id,
                "username": clean_username,
                "status": "queued",
                "created_at": self._now(),
                "started_at": None,
                "finished_at": None,
                "returncode": None,
                "output": "",
                "run": None,
            }
            self._sync_jobs[job_id] = job
        threading.Thread(
            target=self._run_blogger_sync,
            args=(job_id, clean_username),
            daemon=True,
            name=f"finagent-sync-{clean_username}",
        ).start()
        return dict(job)

    def _get_sync_job(self, username: str, job_id: str | None) -> dict[str, object] | None:
        with self._sync_lock:
            if job_id:
                job = self._sync_jobs.get(job_id)
                if job and job.get("username") == username:
                    return dict(job)
                return None
            for job in reversed(list(self._sync_jobs.values())):
                if job.get("username") == username:
                    return dict(job)
        return None

    def handle_json(
        self,
        path: str,
        query_string: str = "",
        *,
        method: str = "GET",
    ) -> Response:
        params = parse_qs(query_string, keep_blank_values=False)
        method = method.upper()

        if path == "/api/health":
            report_count = len(fetch_reports(self.report_dir, limit=200))
            return self._json_response(
                "200 OK",
                fetch_health(self.db_path, report_count=report_count),
            )

        if path == "/api/runs":
            limit = max(1, min(self._int(params.get("limit", ["10"])[0], 10), 100))
            return self._json_response("200 OK", fetch_ingestion_runs(self.db_path, limit=limit))

        if path == "/api/sources":
            limit = max(1, min(self._int(params.get("limit", ["100"])[0], 100), 300))
            return self._json_response("200 OK", fetch_source_status(self.db_path, limit=limit))

        if path == "/api/events":
            limit = max(1, min(self._int(params.get("limit", ["20"])[0], 20), 100))
            time_window = self._int(params.get("time_window", ["0"])[0], 0) or None
            return self._json_response(
                "200 OK",
                fetch_event_clusters(self.db_path, limit=limit, time_window_hours=time_window),
            )

        if path == "/api/feed":
            limit = self._int(params.get("limit", ["100"])[0], 100)
            offset = self._int(params.get("offset", ["0"])[0], 0)
            source = params.get("source", [""])[0].strip() or None
            time_window = self._int(params.get("time_window", ["0"])[0], 0) or None
            has_signal = None
            if "has_signal" in params:
                has_signal = self._bool(params["has_signal"][0])
            has_report = None
            if "has_report" in params:
                has_report = self._bool(params["has_report"][0])
            author = params.get("author", [""])[0].strip() or None
            latest_only = self._bool(params.get("latest_only", ["0"])[0])
            latest_per_author = self._bool(params.get("latest_per_author", ["0"])[0])
            min_score = self._float_or_none(params.get("min_score", [None])[0])
            max_score = self._float_or_none(params.get("max_score", [None])[0])
            content_genre = params.get("content_genre", [""])[0].strip().lower() or None
            if content_genre not in {None, "flash", "news", "essay"}:
                content_genre = None
            invest_only = self._bool(params.get("invest_only", ["0"])[0])
            sector = params.get("sector", [""])[0].strip() or None
            high_quality_only = self._bool(params.get("high_quality_only", ["0"])[0])
            priority_first = self._bool(params.get("priority_first", ["1"])[0])
            task = params.get("task", [""])[0].strip().lower() or None
            if task not in {None, "latest", "bloggers", "research", "market"}:
                task = None
            if task:
                has_signal = has_report = None
                min_score = max_score = None
                invest_only = high_quality_only = False
            limit = max(1, min(limit, 500))

            items = fetch_feed_rows(
                self.db_path,
                self.report_dir,
                limit=limit,
                offset=offset,
                source=source,
                time_window_hours=time_window,
                has_signal=has_signal,
                has_report=has_report,
                author_username=author,
                latest_only=latest_only,
                latest_per_author=latest_per_author,
                min_score=min_score,
                max_score=max_score,
                content_genre=content_genre,
                invest_only=invest_only,
                sector=sector,
                high_quality_only=high_quality_only,
                priority_first=priority_first,
                task=task,
            )
            return self._json_response(
                "200 OK",
                {
                    "items": items,
                    "meta": {
                        "content_genre": content_genre,
                        "invest_only": invest_only,
                        "sector": sector,
                        "high_quality_only": high_quality_only,
                        "priority_first": priority_first,
                        "count": len(items),
                    },
                },
            )

        if path == "/api/sectors":
            limit = max(1, min(self._int(params.get("limit", ["30"])[0], 30), 100))
            time_window = self._int(params.get("time_window", ["24"])[0], 24) or None
            min_score = self._float_or_none(params.get("min_score", [None])[0])
            return self._json_response(
                "200 OK",
                fetch_sector_rollup(
                    self.db_path,
                    limit=limit,
                    time_window_hours=time_window,
                    min_score=min_score,
                ),
            )

        if path == "/api/authors":
            authors = fetch_authors(self.db_path)
            return self._json_response("200 OK", {"authors": authors})

        if path == "/api/bloggers":
            limit = max(1, min(self._int(params.get("limit", ["100"])[0], 100), 300))
            offset = self._int(params.get("offset", ["0"])[0], 0)
            min_posts = max(1, self._int(params.get("min_posts", ["1"])[0], 1))
            search = params.get("search", [""])[0].strip() or None
            sort_by = params.get("sort", ["professionalism"])[0].strip().lower()
            if sort_by not in {"professionalism", "activity", "posts", "gaps"}:
                sort_by = "professionalism"
            items = fetch_blogger_profiles(
                self.db_path,
                limit=limit,
                offset=offset,
                search=search,
                min_posts=min_posts,
                sort_by=sort_by,
            )
            return self._json_response(
                "200 OK",
                {
                    "items": items,
                    "meta": {
                        "count": len(items),
                        "sort": sort_by,
                        "scope": "FinAgent List 已观测作者（含手动同步）",
                        "scope_note": "画像基于 FinAgent List 与手动同步内容，不代表 X List 当前全量成员或 X 全量发帖。",
                    },
                },
            )

        blogger_prefix = "/api/blogger/"
        if path.startswith(blogger_prefix):
            suffix = path[len(blogger_prefix) :]
            if suffix.endswith("/sync"):
                username = unquote(suffix[: -len("/sync")]).strip().lstrip("@").lower()
                if not username:
                    return self._json_response("404 Not Found", {"error": "not_found"})
                if not blogger_exists(self.db_path, username):
                    return self._json_response("404 Not Found", {"error": "not_found"})
                if method == "POST":
                    return self._json_response("202 Accepted", {"job": self._start_blogger_sync(username)})
                if method == "GET":
                    job_id = params.get("job_id", [None])[0]
                    job = self._get_sync_job(username, job_id)
                    if job is None:
                        return self._json_response("404 Not Found", {"error": "job_not_found"})
                    return self._json_response("200 OK", {"job": job})
                return self._json_response("405 Method Not Allowed", {"error": "method_not_allowed"})

            username = unquote(suffix).strip()
            history_limit = max(
                1, min(self._int(params.get("history_limit", ["30"])[0], 30), 100)
            )
            detail = fetch_blogger_profile(
                self.db_path,
                username,
                history_limit=history_limit,
            )
            if detail is None:
                return self._json_response("404 Not Found", {"error": "not_found"})
            return self._json_response("200 OK", detail)

        if path == "/api/reports":
            mode = params.get("mode", [""])[0].strip().lower() or None
            if mode not in {None, "premarket", "intraday", "eod"}:
                mode = None
            time_window = self._int(params.get("time_window", ["0"])[0], 0) or None
            limit = self._int(params.get("limit", ["50"])[0], 50)
            offset = self._int(params.get("offset", ["0"])[0], 0)
            limit = max(1, min(limit, 200))
            items = fetch_reports(
                self.report_dir,
                mode=mode,
                time_window_hours=time_window,
                limit=limit,
                offset=offset,
            )
            return self._json_response(
                "200 OK",
                {
                    "items": items,
                    "meta": {
                        "mode": mode,
                        "time_window_hours": time_window,
                        "count": len(items),
                        "report_dir": str(self.report_dir),
                    },
                },
            )

        report_prefix = "/api/report/"
        if path.startswith(report_prefix):
            filename = path[len(report_prefix) :]
            filename = unquote(filename)
            detail = fetch_report_content(self.report_dir, filename)
            if detail is None:
                return self._json_response("404 Not Found", {"error": "not_found"})
            return self._json_response("200 OK", detail)

        prefix = "/api/trace/"
        if path.startswith(prefix):
            try:
                raw_event_id = int(path[len(prefix) :])
            except ValueError:
                return self._json_response("404 Not Found", {"error": "not_found"})
            detail = fetch_trace_detail(
                self.db_path, raw_event_id=raw_event_id, report_dir=self.report_dir
            )
            if detail is None:
                return self._json_response("404 Not Found", {"error": "not_found"})
            return self._json_response("200 OK", detail)

        return self._json_response("404 Not Found", {"error": "not_found"})

    def wsgi_app(self, environ: dict[str, object], start_response) -> list[bytes]:
        path = str(environ.get("PATH_INFO") or "/")
        query_string = str(environ.get("QUERY_STRING") or "")
        method = str(environ.get("REQUEST_METHOD") or "GET")

        if path == "/":
            status, headers, body = self._html_response("200 OK", self.index_html)
        elif path == "/api/feedback" and method.upper() == "POST":
            status, headers, body = self._save_feedback(environ)
        elif path.startswith("/api/"):
            status, headers, body = self.handle_json(path, query_string, method=method)
        elif path.startswith("/static/"):
            status, headers, body = self._serve_static(path)
        else:
            status, headers, body = self._html_response("404 Not Found", "<h1>Not Found</h1>")

        start_response(status, list(headers.items()))
        return [body]


def _default_db_path() -> Path:
    return Path(os.getenv("FINAGENT_DB_PATH", str(Path.home() / ".finagent" / "finagent_monitor_v3.db"))).expanduser()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FinAgent Dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db-path", type=Path, default=_default_db_path())
    parser.add_argument("--reports-dir", type=Path, default=_default_report_dir())
    args = parser.parse_args(argv)

    app = DashboardApp(db_path=args.db_path, report_dir=args.reports_dir)
    with make_server(args.host, args.port, app.wsgi_app) as server:
        print(f"FinAgent Dashboard → http://{args.host}:{args.port}")
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
