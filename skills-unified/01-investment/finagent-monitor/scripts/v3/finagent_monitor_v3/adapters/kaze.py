from __future__ import annotations

import asyncio
import json
import os
from contextlib import suppress
from pathlib import Path
from typing import Any


class CollectorError(RuntimeError):
    pass


def classify_error(error: object) -> str:
    if isinstance(error, TimeoutError):
        return "network"
    text = str(error).lower()
    if any(s in text for s in ("429", "rate limit", "rate_limit", "too many requests")):
        return "rate_limit"
    if any(s in text for s in ("401", "403", "auth", "login", "log in", "unauthorized", "cookie")):
        return "authentication"
    if any(s in text for s in ("not found", "not_found", "unknown tool", "unknown command", "unknown_command", "no such file", "adapter", "invalid_args", "missing rows")):
        return "adapter_missing"
    if any(s in text for s in ("http 0", "network", "timeout", "timed out", "connection", "upstream")):
        return "network"
    return "unknown"


async def _call_mcp(command: str, args: dict[str, Any]) -> dict[str, Any]:
    binary = os.environ.get("FINAGENT_KAZE_MCP", str(Path.home() / "Library/Application Support/Kite/bin/kaze-mcp"))
    process = await asyncio.create_subprocess_exec(
        binary, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=16 * 1024 * 1024,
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
            try:
                response = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError("invalid Kaze MCP response") from exc
            if response.get("id") == message.get("id"):
                if "error" in response:
                    raise RuntimeError(str(response["error"]))
                return response["result"]

    try:
        async with asyncio.timeout(120):
            await request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2024-11-05", "capabilities": {},
                "clientInfo": {"name": "finagent-monitor", "version": "1"},
            }})
            stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            await stdin.drain()
            return await request({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "site_run", "arguments": {"site": "twitter", "command": command,
                "args": args},
            }})
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
        await process.wait()


def _call_site(command: str, args: dict[str, Any]) -> dict[str, Any]:
    """Run one `site_run twitter <command>` call and return its JSON content."""
    result = asyncio.run(_call_mcp(command, args))
    content = result.get("structuredContent")
    if content is None:
        entries = result.get("content", [])
        try:
            content = json.loads(entries[0]["text"]) if entries else None
        except (json.JSONDecodeError, KeyError, TypeError, IndexError) as exc:
            raise RuntimeError("invalid Kaze response") from exc
    if result.get("isError") or not isinstance(content, dict) or content.get("ok") is False:
        raise RuntimeError(str(content or "invalid Kaze response"))
    return content


def fetch_article(tweet_id: str) -> dict[str, object]:
    """X Article (or long note) body via `site_run twitter article`.

    Kaze returns `{ok: true, value: {title, author, content, url}}`; a tweet with
    neither article nor note raises `empty_result` upstream.
    """
    content = _call_site("article", {"tweet_id": str(tweet_id)})
    raw_value = content.get("value")
    if not isinstance(raw_value, dict):
        raw_value = content.get("data")
    value: dict[str, Any] = raw_value if isinstance(raw_value, dict) else {}
    title = str(value.get("title") or "")
    if title == "(Note Tweet)":
        title = ""
    body = str(value.get("content") or value.get("markdown") or value.get("text") or "")
    if not body.strip():
        raise RuntimeError("empty article body")
    return {
        "title": title,
        "content": body,
        "body": body,
        "url": str(value.get("url") or ""),
    }


def fetch_list(list_id: str, limit: int) -> list[dict[str, object]]:
    # shortcut: Kaze MCP truncates site_run payloads above 120k chars; cap at 80 and halve once if truncated.
    attempt_limit = min(max(limit, 1), 80)
    content: dict[str, Any] | None = None
    for _ in range(2):
        content = _call_site("list-tweets", {"list_id": list_id, "limit": attempt_limit})
        if content.get("truncated") and attempt_limit > 20:
            attempt_limit //= 2
            continue
        break
    if content is None:
        raise RuntimeError("invalid Kaze response")
    rows = content.get("rows")
    if rows is None and isinstance(content.get("data"), dict):
        rows = content["data"].get("rows")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("invalid Kaze response: missing rows")
    return rows
