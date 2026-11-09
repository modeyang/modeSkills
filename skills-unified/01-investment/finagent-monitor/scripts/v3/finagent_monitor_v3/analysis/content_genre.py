from __future__ import annotations

import re
from typing import Any

from ..models import NormalizedPost
from ..utils.url import url_domain

ESSAY_MARKERS = (
    "小作文",
    "一文说清",
    "深度复盘",
    "深度分析",
    "投资逻辑",
    "线程",
    "thread",
    "long thread",
    "🧵",
    "1/",
    "1.",
)

ARTICLE_MARKERS = (
    "twitter.com/i/article",
    "x.com/i/article",
    "article",
)

TWITTER_DOMAINS = {"twitter.com", "x.com", "t.co", "mobile.twitter.com", "www.twitter.com", "www.x.com"}


def classify_content_genre(
    post: NormalizedPost,
    *,
    payload: dict[str, Any] | None = None,
    link_meta: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify post into flash | news | essay.

    Returns:
        {
          genre: flash|news|essay,
          essay_kind: thread|article|long_post|None,
          reasons: list[str],
          should_longform: bool,
        }
    """
    text = post.canonical_text or post.text or ""
    payload = payload or post_payload_from_normalized(post)
    reasons: list[str] = []
    essay_kind: str | None = None

    has_article = _has_x_article(payload, post.links)
    if has_article:
        reasons.append("x_article")
        essay_kind = "article"

    if _looks_like_thread(post, payload, text):
        reasons.append("thread_like")
        essay_kind = essay_kind or "thread"

    if _looks_like_long_post(text):
        reasons.append("long_post")
        essay_kind = essay_kind or "long_post"

    if essay_kind:
        return {
            "genre": "essay",
            "essay_kind": essay_kind,
            "reasons": reasons,
            "should_longform": True,
        }

    if _looks_like_news(post, link_meta):
        return {
            "genre": "news",
            "essay_kind": None,
            "reasons": ["external_article_link"],
            "should_longform": False,
        }

    return {
        "genre": "flash",
        "essay_kind": None,
        "reasons": ["default_flash"],
        "should_longform": False,
    }


def post_payload_from_normalized(post: NormalizedPost) -> dict[str, Any]:
    # NormalizedPost does not carry raw payload; callers should pass payload when available.
    return {
        "id": post.source_post_id,
        "text": post.text,
        "inReplyToStatusId": post.referenced_post_ids[0] if post.referenced_post_ids else None,
        "is_reply": post.is_reply,
        "is_repost": post.is_repost,
    }


def _looks_like_long_post(text: str) -> bool:
    clean = (text or "").strip()
    if len(clean) >= 280:
        return True
    paragraphs = [p for p in re.split(r"\n\s*\n+", clean) if p.strip()]
    if len(paragraphs) >= 3 and len(clean) >= 160:
        return True
    lines = [ln for ln in clean.splitlines() if ln.strip()]
    if len(lines) >= 6 and len(clean) >= 200:
        return True
    lower = clean.lower()
    if any(marker.lower() in lower for marker in ESSAY_MARKERS) and len(clean) >= 120:
        return True
    return False


def _looks_like_thread(post: NormalizedPost, payload: dict[str, Any], text: str) -> bool:
    if post.is_reply and _self_reply(payload):
        return True
    # bird sometimes includes conversation metadata
    if payload.get("conversationId") and payload.get("inReplyToStatusId"):
        author = _author_username(payload)
        reply_user = str(payload.get("inReplyToUserName") or payload.get("inReplyToScreenName") or "")
        if author and reply_user and author.lower() == reply_user.lstrip("@").lower():
            return True
    lower = (text or "").lower()
    if re.search(r"\b\d+/\d+\b", lower) or re.search(r"(^|\s)1/\d*", lower):
        return True
    # Common Chinese/English thread openers: "1/" or "1." at line start
    if re.search(r"(?m)^\s*1[/.、]\s*\S", text or ""):
        return True
    if "🧵" in (text or "") or "thread" in lower:
        return True
    return False


def _self_reply(payload: dict[str, Any]) -> bool:
    author = _author_username(payload)
    reply_user = str(
        payload.get("inReplyToUserName")
        or payload.get("inReplyToScreenName")
        or ""
    ).lstrip("@")
    if author and reply_user and author.lower() == reply_user.lower():
        return True
    return False


def _author_username(payload: dict[str, Any]) -> str:
    author = payload.get("author")
    if isinstance(author, dict):
        return str(author.get("username") or "").lstrip("@")
    return str(payload.get("author") or payload.get("username") or "").lstrip("@")


def _has_x_article(payload: dict[str, Any], links: list[str]) -> bool:
    card = payload.get("card")
    if isinstance(card, dict):
        name = str(card.get("name") or card.get("type") or "").lower()
        url = str(card.get("url") or card.get("binding_values") or "").lower()
        if "article" in name or "article" in url:
            return True
    blob = str(payload).lower()
    if any(m in blob for m in ARTICLE_MARKERS):
        return True
    for link in links:
        low = (link or "").lower()
        if "/i/article" in low or "article" in low and ("x.com" in low or "twitter.com" in low):
            return True
    return False


def _looks_like_news(post: NormalizedPost, link_meta: list[dict[str, Any]] | None) -> bool:
    external_links = [u for u in post.links if url_domain(u) not in TWITTER_DOMAINS and url_domain(u)]
    if not external_links:
        return False
    if link_meta:
        for item in link_meta:
            if not isinstance(item, dict):
                continue
            if item.get("status") == "ok" and (
                item.get("summary") or item.get("content_excerpt") or item.get("title")
            ):
                domain = url_domain(str(item.get("url") or item.get("final_url") or ""))
                if domain and domain not in TWITTER_DOMAINS:
                    return True
    # Without enrichment yet, treat non-twitter primary link + short text as news candidate
    if external_links and len((post.canonical_text or post.text or "").strip()) < 400:
        return True
    return False
