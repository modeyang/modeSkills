"""twitter-cli backend (github.com/jackwener/twitter-cli v0.9.x).

The binary is installed as `twitter` (default `~/.local/bin/twitter`); override
with FINAGENT_TWITTERCLI_BIN.  Payloads are normalized into the bird-compatible
post dict, so the pipeline and enrichment layer need no backend switch.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT = 90.0
VIA = "twittercli"


class TwitterCliError(RuntimeError):
    """Failure with a machine-readable kind: timeout | unavailable | bad_payload."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"twittercli {kind}: {detail}")
        self.kind = kind


def resolve_binary() -> str:
    """Fail loudly: a missing binary must surface as an error, never a silent skip."""
    override = os.getenv("FINAGENT_TWITTERCLI_BIN", "").strip()
    try:
        path = (
            Path(override).expanduser()
            if override
            else Path.home() / ".local" / "bin" / "twitter"
        )
    except RuntimeError as exc:
        raise TwitterCliError("unavailable", f"cannot resolve binary path: {exc}") from exc
    try:
        executable = path.is_file() and os.access(str(path), os.X_OK)
    except OSError:
        executable = False
    if not executable:
        raise TwitterCliError(
            "unavailable",
            f"binary not executable: {path} "
            "(install jackwener/twitter-cli or set FINAGENT_TWITTERCLI_BIN)",
        )
    return str(path)


def _decode(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def run(args: list[str], *, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    cmd = [resolve_binary(), *args, "--json"]
    label = " ".join(args[:2])
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise TwitterCliError("timeout", f"{label} exceeded {timeout:g}s") from exc

    payload = _decode(proc.stdout)
    if proc.returncode != 0:
        error = payload.get("error") if isinstance(payload, dict) else None
        detail = ""
        if isinstance(error, dict):
            detail = f"{error.get('code') or 'error'}: {error.get('message') or ''}".strip()
        detail = detail or (proc.stderr.strip() or proc.stdout.strip())[:300]
        raise TwitterCliError("unavailable", f"{label} exit={proc.returncode} {detail}")
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise TwitterCliError(
            "bad_payload",
            f"{label} missing ok=true envelope: {(proc.stdout or '').strip()[:200]}",
        )
    return payload


def _batch(payload: dict[str, Any], label: str) -> tuple[list[dict[str, Any]], str | None]:
    data = payload.get("data")
    if not isinstance(data, list):
        raise TwitterCliError("bad_payload", f"{label}: data is not a list")
    rows = [row for row in data if isinstance(row, dict)]
    pagination = payload.get("pagination")
    cursor = pagination.get("nextCursor") if isinstance(pagination, dict) else None
    return rows, (str(cursor) if cursor else None)


def fetch_list(
    list_id: str,
    limit: int,
    *,
    pages: int = 3,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[dict[str, Any]]:
    """List timeline; nextCursor only pages inside this call.

    The pipeline cursor is an ID watermark (filter_posts_after_cursor compares
    string IDs), so an opaque GraphQL token must never be stored there.
    """
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    for _ in range(max(1, pages)):
        want = max(1, limit - len(rows))
        args = ["list", list_id, "-n", str(want)]
        if cursor:
            args.extend(["--cursor", cursor])
        batch, cursor = _batch(run(args, timeout=timeout), "list")
        rows.extend(batch)
        if not cursor or len(rows) >= limit:
            break
    return rows


def fetch_search(
    query: str,
    limit: int,
    *,
    from_user: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> list[dict[str, Any]]:
    args = ["search"]
    if query:
        args.append(query)
    if from_user:
        args.extend(["--from", from_user])
    else:
        args.extend(["-t", "latest"])
    args.extend(["-n", str(limit)])
    rows, _ = _batch(run(args, timeout=timeout), "search")
    return rows


def fetch_article(tweet_id: str, *, timeout: float = DEFAULT_TIMEOUT) -> dict[str, Any]:
    """X Article body in the same {title, content, url} shape as the opencli path."""
    payload = run(["article", str(tweet_id)], timeout=timeout)
    data = payload.get("data")
    if not isinstance(data, dict):
        raise TwitterCliError("bad_payload", "article: data is not an object")
    body = str(data.get("articleText") or "")
    return {
        "title": str(data.get("articleTitle") or ""),
        "content": body,
        "body": body,
        "url": f"https://x.com/i/status/{tweet_id}",
    }


def _iso_fallback(created_at: object) -> str:
    """bird-style RFC822 fallback; ISO (`createdAtISO`) is preferred upstream."""
    raw = str(created_at or "").strip()
    if not raw:
        return ""
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return raw
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC).isoformat(timespec="seconds")


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def normalize_post(row: dict[str, Any]) -> dict[str, Any]:
    author = _as_dict(row.get("author"))
    metrics = _as_dict(row.get("metrics"))

    media: list[dict[str, Any]] = []
    for item in row.get("media") or []:
        if isinstance(item, dict) and item.get("url"):
            media.append(
                {
                    "media_url": item["url"],
                    "media_url_https": item["url"],
                    "type": item.get("type") or "",
                    "width": item.get("width"),
                    "height": item.get("height"),
                }
            )

    urls = [url for url in (row.get("urls") or []) if isinstance(url, str) and url]

    post: dict[str, Any] = {
        "id": str(row.get("id") or ""),
        "text": str(row.get("text") or ""),
        "createdAt": str(row.get("createdAtISO") or "") or _iso_fallback(row.get("createdAt")),
        "author": {
            "id": str(author.get("id") or ""),
            "username": str(author.get("screenName") or ""),
            "name": str(author.get("name") or ""),
            "followers": author.get("followers"),
            "verified": author.get("verified"),
        },
        "likeCount": metrics.get("likes") or 0,
        "retweetCount": metrics.get("retweets") or 0,
        "replyCount": metrics.get("replies") or 0,
        "quoteCount": metrics.get("quotes") or 0,
        "viewCount": metrics.get("views") or 0,
        "media": media,
        "via": VIA,
    }
    if urls:
        # Expanded links live where extract_links already looks for them.
        post["entities"] = {"urls": [{"url": url, "expanded_url": url} for url in urls]}
    if row.get("conversationId"):
        post["conversationId"] = str(row["conversationId"])
    if row.get("inReplyToStatusId"):
        post["inReplyToStatusId"] = str(row["inReplyToStatusId"])
    quoted = _as_dict(row.get("quotedTweet"))
    if quoted.get("id"):
        post["quotedStatusId"] = str(quoted["id"])
    return post
