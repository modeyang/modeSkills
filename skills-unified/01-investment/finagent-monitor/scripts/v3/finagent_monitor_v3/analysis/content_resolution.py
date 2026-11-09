"""Resolve a tweet into displayable evidence without changing its dedup text."""
from __future__ import annotations

from typing import Any

from ..models import NormalizedPost
from ..utils.text import normalize_text


def resolve_content(
    post: NormalizedPost,
    *,
    payload: dict[str, Any],
    enrichment: dict[str, Any],
) -> dict[str, Any]:
    """Build deterministic, provenance-aware content for display and audit."""
    parts: list[dict[str, str]] = []

    raw_text = str(post.text or "").strip()
    canonical = str(post.canonical_text or "").strip()
    if canonical:
        parts.append({"source": "post_text", "text": canonical})

    longform = enrichment.get("longform")
    if isinstance(longform, dict) and str(longform.get("body") or "").strip():
        parts.append({"source": "longform", "text": str(longform["body"]).strip()})

    card = payload.get("card") if isinstance(payload.get("card"), dict) else {}
    card_text = " ".join(
        str(card.get(key) or "").strip() for key in ("title", "description")
    ).strip()
    if card_text:
        parts.append({"source": "card", "text": card_text})

    for item in _items(enrichment.get("link_meta")):
        if str(item.get("status") or "").lower() != "ok":
            continue
        text = str(item.get("summary") or item.get("content_excerpt") or item.get("description") or "").strip()
        if text:
            parts.append({"source": "link", "text": text})

    for item in _items(enrichment.get("image_ocr")):
        text = str(item.get("text") or item.get("content") or "").strip()
        if text:
            parts.append({"source": "image_ocr", "text": text})

    for item in _items(enrichment.get("video_meta")):
        text = str(item.get("transcript") or item.get("transcript_excerpt") or item.get("text") or "").strip()
        if text:
            parts.append({"source": "video_asr", "text": text})

    unique: list[dict[str, str]] = []
    seen: set[str] = set()
    for part in parts:
        normalized = normalize_text(part["text"])
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(part)

    resolved_text = "\n\n".join(part["text"] for part in unique)
    url_only = bool(raw_text) and not canonical
    if resolved_text:
        state = "resolved" if canonical else "recovered"
    elif url_only and (post.image_urls or post.video_urls):
        state = "media_pending"
    elif url_only:
        state = "url_only"
    else:
        state = "missing"
    return {
        "text": resolved_text[:8000],
        "sources": unique,
        "text_state": state,
        "raw_url_only": url_only,
        "requires_rescore": bool(unique and not canonical),
    }


def _items(value: object) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []
