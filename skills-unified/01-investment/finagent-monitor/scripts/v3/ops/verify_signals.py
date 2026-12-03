"""Verify recent content_assessments signals against Kaze bookmarks and EchoPai reports."""
from __future__ import annotations

import argparse
import asyncio
import http.client
import json
import re
import os
import sqlite3
import sys
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.verification import (  # noqa: E402
    DEFAULT_TTL_DAYS,
    DEFAULT_WINDOW_DAYS,
    import_bookmarks,
    import_reports,
    parse_timestamp,
    verify_recent_signals,
)

DEFAULT_DB = Path.home() / ".finagent" / "finagent_monitor_v3.db"


def _safe_json(text: str, default: Any = None) -> Any:
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return default


async def _call_kaze_site_run(command: str, args: dict[str, Any]) -> dict[str, Any]:
    binary = os.environ.get(
        "FINAGENT_KAZE_MCP",
        str(Path.home() / "Library/Application Support/Kite/bin/kaze-mcp"),
    )
    process = await asyncio.create_subprocess_exec(
        binary,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=16 * 1024 * 1024,
    )
    stdin, stdout = process.stdin, process.stdout
    if stdin is None or stdout is None:
        raise RuntimeError("Kaze MCP pipes unavailable")

    async def request(message: dict[str, Any]) -> dict[str, Any]:
        stdin.write((json.dumps(message) + "\n").encode())
        await stdin.drain()
        while True:
            line = await stdout.readline()
            if not line:
                raise RuntimeError("Kaze MCP connection closed")
            response = _safe_json(line.decode("utf-8", errors="replace"))
            if not isinstance(response, dict):
                raise RuntimeError("invalid Kaze MCP response")
            if response.get("id") == message.get("id"):
                if "error" in response:
                    raise RuntimeError(str(response["error"]))
                return response["result"]

    try:
        async with asyncio.timeout(60):
            await request({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "finagent-verify", "version": "1"},
                },
            })
            stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            await stdin.drain()
            return await request({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "site_run",
                    "arguments": {"site": "twitter", "command": command, "args": args},
                },
            })
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
        await process.wait()


def _parse_kaze_payload(result: dict[str, Any]) -> dict[str, Any]:
    for item in result.get("content") or []:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            parsed = _safe_json(item["text"], {})
            if isinstance(parsed, dict):
                return parsed
    return {}


def fetch_kaze_bookmarks(limit: int = 80, pages: int = 2) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    per_page = min(max(limit, 1), 80)
    for _ in range(pages):
        args: dict[str, Any] = {"limit": per_page}
        if cursor:
            args["cursor"] = cursor
        payload = _parse_kaze_payload(asyncio.run(_call_kaze_site_run("bookmarks", args)))
        batch = payload.get("rows") or []
        if isinstance(batch, list):
            rows.extend(r for r in batch if isinstance(r, dict))
        cursor = payload.get("nextCursor")
        if not cursor or len(rows) >= limit:
            break
    return rows[:limit]


def fetch_twittercli_bookmarks(limit: int = 80, pages: int = 2) -> list[dict[str, Any]]:
    """主通道：twitter-cli bookmarks（与采集主通道一致）；kaze 仅作兜底。

    输出行形状对齐 import_bookmarks：id/author/text/created_at/links/url。
    只读；失败抛异常由调用方降级兜底，不阻断核验流水线。
    """
    import subprocess

    binary = os.environ.get("FINAGENT_TWITTER_CLI", str(Path.home() / ".local" / "bin" / "twitter"))
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    per_page = min(max(limit, 1), 80)
    for _ in range(pages):
        cmd = [binary, "bookmarks", "-n", str(per_page), "--json"]
        if cursor:
            cmd += ["--cursor", cursor]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"twitter bookmarks exit={proc.returncode}: {(proc.stderr or '')[:200]}")
        payload = _safe_json(proc.stdout, {})
        if not isinstance(payload, dict) or not payload.get("ok"):
            raise RuntimeError("twitter bookmarks returned non-ok payload")
        batch = payload.get("data") or []
        for item in batch:
            if not isinstance(item, dict):
                continue
            author = item.get("author") or {}
            screen = str(author.get("screenName") or "").strip()
            created = str(item.get("createdAtISO") or "").strip()
            post_id = str(item.get("id") or "").strip()
            if not post_id or not screen or not created:
                continue
            links = []
            for media_item in item.get("media") or []:
                if isinstance(media_item, dict) and isinstance(media_item.get("url"), str):
                    links.append(media_item["url"])
            entities = item.get("entities") or {}
            for u in (entities.get("urls") or []):
                if isinstance(u, dict):
                    expanded = u.get("expandedUrl") or u.get("expanded_url") or u.get("url")
                    if isinstance(expanded, str) and expanded.strip():
                        links.append(expanded.strip())
            rows.append({
                "id": post_id, "author": screen, "text": str(item.get("text") or ""),
                "created_at": created, "links": links,
                "url": str(item.get("url") or f"https://x.com/{screen}/status/{post_id}"),
            })
        cursor = payload.get("nextCursor") or payload.get("cursor")
        if not cursor or len(rows) >= limit:
            break
    return rows[:limit]


def _load_echopai_config() -> tuple[str, dict[str, str]]:
    mcp_path = Path.home() / ".pi" / "agent" / "mcp.json"
    if not mcp_path.exists():
        return "", {}
    try:
        data = json.loads(mcp_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", {}
    cfg = (data.get("mcpServers") or data).get("EchoPai") or {}
    url = str(cfg.get("url") or "").strip()
    headers = {str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}
    return url, headers


def _call_echopai_tool(url: str, headers: dict[str, str], name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    parsed_url = urlsplit(url)
    if parsed_url.scheme != "https" or not parsed_url.hostname:
        return {}
    req_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        **headers,
    }
    body = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }).encode("utf-8")
    raw = ""
    for attempt in range(2):
        conn = http.client.HTTPSConnection(parsed_url.hostname, parsed_url.port or 443, timeout=30)
        try:
            path = parsed_url.path or "/"
            if parsed_url.query:
                path = f"{path}?{parsed_url.query}"
            conn.request("POST", path, body=body, headers=req_headers)
            raw = conn.getresponse().read().decode("utf-8", errors="replace")
            break
        except (OSError, http.client.HTTPException):
            if attempt == 1:
                raise
        finally:
            conn.close()
    for line in raw.splitlines():
        if line.startswith("data: "):
            raw = line[6:]
            break
    msg = _safe_json(raw, {})
    result = (msg.get("result") or {}) if isinstance(msg, dict) else {}
    for item in result.get("content") or []:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            parsed = _safe_json(item["text"], {})
            if isinstance(parsed, dict):
                return parsed.get("data") or parsed
    return {}


def _accepted_entity_names(conn: sqlite3.Connection, max_names: int = 25) -> list[str]:
    rows = conn.execute(
        """
        SELECT json_extract(a.assessment_json, '$.entities') AS ents
        FROM content_assessments a
        JOIN raw_events e ON e.id = a.raw_event_id
        WHERE json_extract(a.assessment_json, '$.gate') = 'accepted'
        ORDER BY e.created_at DESC
        """
    ).fetchall()
    names: list[str] = []
    seen: set[str] = set()
    for r in rows:
        ents = _safe_json(r["ents"], [])
        if not isinstance(ents, list):
            continue
        for ent in ents:
            if not isinstance(ent, str):
                continue
            val = ent.strip()
            if not val or val.endswith(("产业", "行业", "产业链")) or val in seen:
                continue
            seen.add(val)
            names.append(val)
            if len(names) >= max_names:
                return names
    return names


def fetch_echopai_reports(
    limit: int = 50,
    pages: int = 2,
    date_from: str = "",
    date_to: str = "",
    entity_names: list[str] | None = None,
) -> list[dict[str, Any]]:
    url, headers = _load_echopai_config()
    if not url:
        return []
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def add_items(items: Any) -> None:
        if not isinstance(items, list):
            return
        for r in items:
            if isinstance(r, dict):
                rid = str(r.get("id") or "")
                if rid and rid not in seen_ids:
                    seen_ids.add(rid)
                    rows.append(r)

    cursor: str | None = None
    for _ in range(pages):
        args: dict[str, Any] = {"report_only": True, "limit": limit}
        if cursor:
            args["cursor"] = cursor
        else:
            if date_from:
                args["from"] = date_from
            if date_to:
                args["to"] = date_to
        data = _call_echopai_tool(url, headers, "views", args)
        add_items(data.get("items"))
        cursor = data.get("next_cursor")
        if not cursor or not data.get("has_more"):
            break

    for name in entity_names or []:
        lookup_data = _call_echopai_tool(url, headers, "lookup", {"text": name, "limit": 2})
        matches = lookup_data.get("matches") or lookup_data.get("items") or lookup_data.get("results") or []
        if not isinstance(matches, list) or not matches:
            continue
        code = str((matches[0] or {}).get("canonical_code") or "").strip()
        if not code:
            continue
        view_args: dict[str, Any] = {"code": code, "report_only": True, "limit": 10}
        if date_from:
            view_args["from"] = date_from
        if date_to:
            view_args["to"] = date_to
        data = _call_echopai_tool(url, headers, "views", view_args)
        add_items(data.get("items"))
    return rows


def _signal_date_window(conn: sqlite3.Connection, limit: int, window_days: int) -> tuple[str, str]:
    rows = conn.execute(
        """
        SELECT e.created_at FROM content_assessments a
        JOIN raw_events e ON e.id = a.raw_event_id
        ORDER BY e.created_at DESC LIMIT ?
        """,
        (limit,),
    ).fetchall()
    dts = [dt for r in rows if (dt := parse_timestamp(r["created_at"])) is not None]
    if not dts:
        return "", ""
    start = (min(dts) - timedelta(days=window_days)).date().isoformat()
    end = min(datetime.now(UTC), max(dts) + timedelta(days=window_days)).date().isoformat()
    return start, end


def _load_json_rows(path: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("rows", "items"):
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
        if isinstance(data.get("data"), dict) and isinstance(data["data"].get("items"), list):
            return [r for r in data["data"]["items"] if isinstance(r, dict)]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify recent finagent signals with X bookmarks & EchoPai reports")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to finagent_monitor_v3.db")
    parser.add_argument("--limit", type=int, default=100, help="Recent N signals to verify")
    parser.add_argument("--window-days", type=int, default=DEFAULT_WINDOW_DAYS, help="Matching time window (+/- days)")
    parser.add_argument("--ttl-days", type=int, default=DEFAULT_TTL_DAYS, help="Evidence TTL in days")
    parser.add_argument("--bookmarks-json", default="", help="Optional JSON file of Kaze bookmarks")
    parser.add_argument("--reports-json", default="", help="Optional JSON file of EchoPai reports")
    parser.add_argument("--skip-fetch", action="store_true", help="Verify using existing signal_evidence only")
    parser.add_argument("--dry-run", action="store_true", help="Do not write back to content_assessments")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        imported_bookmarks = 0
        imported_reports = 0
        imported_announcements = 0
        errors: list[str] = []

        if args.bookmarks_json:
            imported_bookmarks = import_bookmarks(conn, _load_json_rows(args.bookmarks_json))
        elif not args.skip_fetch:
            # 能力路由对齐采集主通道：twitter-cli 主、kaze 兜底（kaze search 已实测不可用，
            # bookmarks 也频发超时；两路都失败才记 error，不再让 kaze 单点拖死核验）。
            try:
                imported_bookmarks = import_bookmarks(conn, fetch_twittercli_bookmarks())
            except Exception as primary_exc:
                try:
                    imported_bookmarks = import_bookmarks(conn, fetch_kaze_bookmarks())
                except Exception as fallback_exc:
                    errors.append(
                        f"bookmarks: twittercli {type(primary_exc).__name__}: {primary_exc}; "
                        f"kaze {type(fallback_exc).__name__}: {fallback_exc}")

        if args.reports_json:
            imported_reports = import_reports(conn, _load_json_rows(args.reports_json))
        elif not args.skip_fetch:
            try:
                date_from, date_to = _signal_date_window(conn, args.limit, args.window_days)
                entities = _accepted_entity_names(conn)
                imported_reports = import_reports(
                    conn, fetch_echopai_reports(date_from=date_from, date_to=date_to, entity_names=entities)
                )
            except Exception as exc:
                errors.append(f"echopai_reports: {type(exc).__name__}: {exc}")

        # 三期：巨潮官方公告→ primary 证据（verified_primary 首个真实数据源）。
        # 失败不阻断核验流水线，只记 error。
        if not args.skip_fetch:
            try:
                from finagent_monitor_v3.analysis.announcements import import_announcements
                codes = []
                for name in _accepted_entity_names(conn):
                    code = re.match(r"^(\d{6})$", str(name).strip())
                    if code:
                        codes.append(code.group(1))
                # 实体名多为中文简称；从 signal_evidence 已有证据的代码字段兼容取数
                for (ents,) in conn.execute(
                        "SELECT entities_json FROM signal_evidence ORDER BY published_at DESC LIMIT 200"):
                    try:
                        for e in json.loads(ents) or []:
                            if isinstance(e, str) and re.fullmatch(r"\d{6}", e):
                                codes.append(e)
                    except (ValueError, TypeError):
                        continue
                if codes:
                    imported_announcements = import_announcements(conn, codes[:30])
                    conn.commit()
            except Exception as exc:
                errors.append(f"cninfo_announcements: {type(exc).__name__}: {exc}")

        summary = verify_recent_signals(
            conn,
            limit=args.limit,
            window_days=args.window_days,
            ttl_days=args.ttl_days,
            writeback=not args.dry_run,
        )
        output = {
            "imported_bookmarks": imported_bookmarks,
            "imported_reports": imported_reports,
            "imported_announcements": imported_announcements,
            "errors": errors,
            "writeback": not args.dry_run,
            **summary,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
