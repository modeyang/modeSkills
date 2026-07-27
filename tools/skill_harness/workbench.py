"""Loopback-only HTTP and static assets for the Skill Governance Workbench."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .core import (
    HarnessContext,
    HarnessError,
    approve_governance_change_plan,
    build_report,
    create_governance_change_plan,
    event_history,
    execute_governance_change_plan,
    generate_test_plan,
    import_assessment_result,
    list_governance_change_plans,
    list_skill_views,
    list_test_plans,
    record_skill_event,
    run_audit,
    skill_capability_profile,
    utc_now,
    evaluate_skills,
)


STATIC_DIR = Path(__file__).with_name("static")
STATIC_FILES = {"workbench.css": "text/css; charset=utf-8", "workbench.js": "text/javascript; charset=utf-8"}
PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>技能治理工作台</title><link rel="stylesheet" href="/static/workbench.css"></head>
<body><header><div><h1>技能治理工作台</h1><p>计划审批 · 原子执行 · 可审计证据</p></div><span id="health" class="badge">检查中</span></header>
<main><nav aria-label="主导航"><button data-tab="overview">总览</button><button data-tab="skills">技能资产</button><button data-tab="external">外部隔离</button><button data-tab="plans">治理计划</button><button data-tab="insights">测试与六维</button></nav>
<section id="overview" class="tab"><div id="summary" class="cards" aria-live="polite"></div><article><h2>合规与审计</h2><button id="evaluate">运行评估</button><button id="audit" class="secondary">运行审计</button><pre id="evaluation">尚未运行。</pre></article><article><h2>最近事件</h2><div id="events">加载中…</div></article></section>
<section id="skills" class="tab hidden"><article><h2>受控技能</h2><form id="create-skill"><input name="slug" placeholder="skill-slug" required><input name="category" placeholder="分类" value="06-utilities" required><input name="display_name" placeholder="显示名称" required><input name="description" placeholder="技能介绍"><button>生成新增计划</button></form><div id="skill-list">加载中…</div></article><article id="detail"><h2>技能详情</h2><p>选择一项技能查看介绍、审计、调用、分发和六维画像。</p></article></section>
<section id="external" class="tab hidden"><article><h2>外部隔离登记</h2><div id="external-list">加载中…</div></article></section>
<section id="plans" class="tab hidden"><article><h2>治理计划</h2><p>变更必须先生成计划，再批准并执行。执行前将重新校验控制平面快照。</p><div id="plan-list">加载中…</div></article></section>
<section id="insights" class="tab hidden"><article><h2>测试方案与六维能力</h2><p>选择技能后生成治理、同类组与专属三层测试方案；工作台不直接运行具有外部副作用的测试。</p><div id="insights-content">请选择技能。</div></article></section>
</main><template id="error-template"><p class="error">此区域暂不可用。</p></template><script defer src="/static/workbench.js"></script></body></html>"""


def _envelope(data: Any = None, *, error: dict[str, Any] | None = None, status: int = 200) -> tuple[dict[str, Any], int]:
    return ({"ok": error is None, "data": data, "error": error, "meta": {"api_version": "2.0.0", "generated_at": utc_now()}}, status)


def _json_response(handler: BaseHTTPRequestHandler, payload: dict[str, Any], status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


def _error_response(handler: BaseHTTPRequestHandler, exc: Exception) -> None:
    if isinstance(exc, HarnessError):
        payload, status = _envelope(error=exc.to_payload()["error"], status=400)
    else:
        payload, status = _envelope(error={"code": "bad_request", "message": "请求无法处理", "details": {}}, status=400)
    _json_response(handler, payload, status)


def _build_handler(context: HarnessContext):
    class WorkbenchHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _path(self) -> tuple[str, dict[str, list[str]]]:
            parsed = urlparse(self.path)
            return parsed.path, parse_qs(parsed.query)

        def _body(self) -> dict[str, Any]:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 131_072:
                raise HarnessError("payload_too_large", "请求体超过 128 KiB 限制")
            value = json.loads((self.rfile.read(size) if size else b"{}").decode("utf-8"))
            if not isinstance(value, dict):
                raise HarnessError("invalid_json_body", "请求体必须是 JSON 对象")
            return value

        def _send(self, data: Any, status: int = 200) -> None:
            payload, code = _envelope(data, status=status)
            _json_response(self, payload, code)

        def do_GET(self) -> None:
            path, query = self._path()
            try:
                if path == "/":
                    body = PAGE.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers(); self.wfile.write(body); return
                if path.startswith("/static/"):
                    name = path.rsplit("/", 1)[-1]
                    if name not in STATIC_FILES:
                        self.send_error(404); return
                    body = (STATIC_DIR / name).read_bytes()
                    self.send_response(200); self.send_header("Content-Type", STATIC_FILES[name]); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
                if path == "/api/v1/health":
                    report = build_report(context)
                    self._send({"status": "ready", "control_plane": report["control_plane"], "database_counts": report["database_counts"], "inventory": report["inventory"]}); return
                if path == "/api/v1/skills":
                    result = list_skill_views(
                        context,
                        status=query.get("status", [None])[0],
                        source=query.get("source", [None])[0],
                        category=query.get("category", [None])[0],
                        query=query.get("q", [None])[0],
                        include_deleted=query.get("include_deleted", ["false"])[0] == "true",
                        limit=int(query.get("limit", ["100"])[0]),
                        offset=int(query.get("offset", ["0"])[0]),
                    )
                    self._send(result); return
                if path.startswith("/api/v1/skills/"):
                    suffix = unquote(path[len("/api/v1/skills/"):])
                    if suffix.endswith("/capability"):
                        self._send(skill_capability_profile(context, suffix[:-11])); return
                    if suffix.endswith("/test-plans"):
                        self._send(list_test_plans(context, skill_id=suffix[:-11])); return
                    view = next((item for item in list_skill_views(context, include_deleted=True)["skills"] if item["skill_id"] == suffix), None)
                    if view is None:
                        raise HarnessError("not_found", "技能不存在")
                    self._send(view); return
                if path == "/api/v1/events":
                    self._send(event_history(
                        context,
                        limit=min(int(query.get("limit", ["100"])[0]), 500),
                        offset=int(query.get("offset", ["0"])[0]),
                        skill_id=query.get("skill_id", [None])[0],
                        event_type=query.get("event_type", [None])[0],
                        profile_name=query.get("profile_name", [None])[0],
                        target_name=query.get("target_name", [None])[0],
                        source=query.get("source", [None])[0],
                        since=query.get("since", [None])[0],
                        until=query.get("until", [None])[0],
                    )); return
                if path == "/api/v1/governance-plans":
                    self._send(list_governance_change_plans(context)); return
                if path == "/api/v1/test-plans":
                    self._send(list_test_plans(context, skill_id=query.get("skill_id", [None])[0])); return
                if path == "/api/summary":
                    _json_response(self, build_report(context)); return
                self._send({"code": "not_found", "message": "未找到资源"}, 404)
            except Exception as exc:
                _error_response(self, exc)

        def do_POST(self) -> None:
            path, _ = self._path()
            try:
                body = self._body()
                if path == "/api/v1/telemetry/events":
                    self._send(record_skill_event(context, body), 201); return
                if path == "/api/v1/governance-plans":
                    self._send(create_governance_change_plan(context, action=str(body.get("action", "")), payload=body.get("payload", {}), actor=str(body.get("actor", "local-user"))), 201); return
                if path.startswith("/api/v1/governance-plans/") and path.endswith("/approve"):
                    plan_id = path[len("/api/v1/governance-plans/"):-8]
                    self._send(approve_governance_change_plan(context, plan_id, actor=str(body.get("actor", "local-user")))); return
                if path.startswith("/api/v1/governance-plans/") and path.endswith("/execute"):
                    plan_id = path[len("/api/v1/governance-plans/"):-8]
                    self._send(execute_governance_change_plan(context, plan_id, approval_token=str(body.get("approval_token", "")), actor=str(body.get("actor", "local-user")))); return
                if path == "/api/v1/test-plans/generate":
                    self._send(generate_test_plan(context, skill_id=str(body.get("skill_id", ""))), 201); return
                if path == "/api/v1/assessment-results/import":
                    self._send(import_assessment_result(context, body), 201); return
                if path == "/api/v1/evaluations":
                    self._send(evaluate_skills(context, profile_name=body.get("profile"))); return
                if path == "/api/v1/audits":
                    self._send(run_audit(context, profile_name=body.get("profile"))); return
                self._send({"code": "not_found", "message": "未找到资源"}, 404)
            except Exception as exc:
                _error_response(self, exc)
    return WorkbenchHandler


def serve_workbench(context: HarnessContext, *, host: str = "127.0.0.1", port: int = 8787) -> None:
    if host not in {"127.0.0.1", "::1", "localhost"}:
        raise ValueError("Phase 1 workbench only supports loopback hosts")
    server = ThreadingHTTPServer((host, port), _build_handler(context))
    try:
        print(f"Skill Governance Workbench: http://{host}:{port}")
        server.serve_forever()
    finally:
        server.server_close()
