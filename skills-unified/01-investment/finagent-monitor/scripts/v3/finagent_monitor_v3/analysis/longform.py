from __future__ import annotations

import sys
from typing import Any

from ..adapters import twittercli as tc
from ..adapters import x_runtime as xr
from ..adapters.kaze import fetch_article as fetch_kaze_article
from ..models import NormalizedPost


MAX_BODY_CHARS = 8000


def enrich_longform(
    post: NormalizedPost,
    *,
    genre_info: dict[str, Any],
    payload: dict[str, Any] | None = None,
    cookie_source: str = "chrome",
    auth_token: str | None = None,
    ct0: str | None = None,
    timeout_sec: float = 45.0,
) -> dict[str, Any]:
    """Deep-fetch thread/article body for essay candidates.

    Always attempts deep fetch when should_longform is true (caller-controlled).
    Failures return status=error without raising.
    """
    essay_kind = str(genre_info.get("essay_kind") or "long_post")
    result: dict[str, Any] = {
        "genre": "essay",
        "essay_kind": essay_kind,
        "status": "pending",
        "body": "",
        "title": "",
        "thread_posts": [],
        "thread_count": 0,
        "source_post_id": post.source_post_id,
        "error": None,
        "backend": None,
    }

    tweet_id = post.source_post_id
    if not tweet_id:
        result["status"] = "error"
        result["error"] = "missing source_post_id"
        return result

    # Article path first when marked as article
    if essay_kind == "article" or _payload_has_article(payload):
        for backend_name, fetch_article in (
            ("twittercli-article", lambda: tc.fetch_article(tweet_id, timeout=timeout_sec)),
            ("kaze-article", lambda: fetch_kaze_article(tweet_id)),
            ("opencli-article", lambda: xr.run_opencli_article(tweet_id, timeout=timeout_sec)),
        ):
            try:
                article = fetch_article()
            except Exception as exc:  # noqa: BLE001
                result["error"] = f"article:{exc}"
                print(f"[WARN] longform {backend_name} failed id={tweet_id}: {exc}", file=sys.stderr)
                continue
            title = str(article.get("title") or "")
            body = str(article.get("content") or article.get("body") or article.get("text") or "")
            if body.strip():
                result.update(
                    {
                        "status": "ok",
                        "essay_kind": "article",
                        "title": title,
                        "body": body.strip()[:MAX_BODY_CHARS],
                        "backend": backend_name,
                        "url": article.get("url") or "",
                    }
                )
                return result

    # Thread expansion for thread / long_post / article-fallback
    try:
        thread_posts, backend = _fetch_thread(
            tweet_id,
            cookie_source=cookie_source,
            auth_token=auth_token,
            ct0=ct0,
            timeout_sec=timeout_sec,
        )
        body = _compose_thread_body(thread_posts, root_id=tweet_id)
        if body.strip():
            result.update(
                {
                    "status": "ok",
                    "essay_kind": essay_kind if essay_kind != "article" else "thread",
                    "body": body[:MAX_BODY_CHARS],
                    "thread_posts": thread_posts[:80],
                    "thread_count": len(thread_posts),
                    "backend": backend,
                    "error": result.get("error"),
                }
            )
            return result
        if not result.get("error"):
            result["error"] = "empty_thread_body"
    except Exception as exc:  # noqa: BLE001
        err = f"thread:{exc}"
        result["error"] = f"{result['error']}; {err}" if result.get("error") else err
        print(f"[WARN] longform thread failed id={tweet_id}: {exc}", file=sys.stderr)

    # Fallback: use original text as body
    original = (post.canonical_text or post.text or "").strip()
    if original:
        result.update(
            {
                "status": "partial",
                "body": original[:MAX_BODY_CHARS],
                "backend": result.get("backend") or "original",
            }
        )
    else:
        result["status"] = "error"
    return result


def apply_longform_to_post(post: NormalizedPost, longform: dict[str, Any]) -> NormalizedPost:
    """Return a shallow-updated NormalizedPost using longform body for scoring text."""
    body = str(longform.get("body") or "").strip()
    if not body:
        return post
    title = str(longform.get("title") or "").strip()
    combined = f"{title}\n\n{body}".strip() if title else body
    # mutate in place is ok for pipeline local object
    post.text = combined[:MAX_BODY_CHARS]
    post.canonical_text = combined[:MAX_BODY_CHARS]
    meta = dict(post.media_meta or {})
    meta["content_genre"] = "essay"
    meta["essay_kind"] = longform.get("essay_kind")
    meta["longform_status"] = longform.get("status")
    meta["longform_backend"] = longform.get("backend")
    meta["thread_count"] = longform.get("thread_count") or 0
    post.media_meta = meta
    return post


def _payload_has_article(payload: dict[str, Any] | None) -> bool:
    if not payload:
        return False
    blob = str(payload).lower()
    return "/i/article" in blob or "article" in blob and ("x.com" in blob or "twitter.com" in blob)


def _fetch_thread(
    tweet_id: str,
    *,
    cookie_source: str,
    auth_token: str | None,
    ct0: str | None,
    timeout_sec: float,
) -> tuple[list[dict[str, Any]], str]:
    backend = xr.x_backend_mode()
    errors: list[str] = []

    if backend in {"auto", "bird"}:
        try:
            cmd = [
                xr.resolve_bird_binary(prefer_real=True),
                "thread",
                tweet_id,
                "--json",
            ]
            xr.append_auth_args(
                cmd,
                cookie_source=cookie_source,
                auth_token=auth_token,
                ct0=ct0,
            )
            posts = xr.run_subprocess_json(cmd, timeout=timeout_sec, label="bird thread")
            if posts:
                return [_thread_item_from_bird(p) for p in posts], "bird-thread"
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))
            if backend == "bird":
                raise

    # opencli fallback / force
    posts = xr.run_opencli_json(
        ["twitter", "thread", tweet_id, "--limit", "50", "-f", "json"],
        timeout=max(timeout_sec, 60.0),
    )
    if posts:
        return [_thread_item_from_opencli(p) for p in posts], "opencli-thread"
    raise RuntimeError("; ".join(errors) or "empty thread")


def _thread_item_from_bird(post: dict[str, object]) -> dict[str, Any]:
    author = post.get("author")
    if not isinstance(author, dict):
        author = {}
    return {
        "id": str(post.get("id") or ""),
        "text": str(post.get("text") or ""),
        "author": str(author.get("username") or ""),
        "created_at": str(post.get("createdAt") or post.get("created_at") or ""),
    }


def _thread_item_from_opencli(post: dict[str, object]) -> dict[str, Any]:
    return {
        "id": str(post.get("id") or ""),
        "text": str(post.get("text") or ""),
        "author": str(post.get("author") or ""),
        "created_at": str(post.get("created_at") or post.get("createdAt") or ""),
    }


def _compose_thread_body(posts: list[dict[str, Any]], root_id: str) -> str:
    if not posts:
        return ""
    # Prefer same-author chain starting from root when possible
    root = next((p for p in posts if str(p.get("id")) == str(root_id)), posts[0])
    root_author = str(root.get("author") or "").lstrip("@").lower()
    ordered = posts
    if root_author:
        same = [p for p in posts if str(p.get("author") or "").lstrip("@").lower() == root_author]
        if same:
            ordered = same
    chunks: list[str] = []
    seen_text: set[str] = set()
    for idx, item in enumerate(ordered, 1):
        text = str(item.get("text") or "").strip()
        if not text or text in seen_text:
            continue
        seen_text.add(text)
        chunks.append(f"[{idx}] {text}")
    return "\n\n".join(chunks)
