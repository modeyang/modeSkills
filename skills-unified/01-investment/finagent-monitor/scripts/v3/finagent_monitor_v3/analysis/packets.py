from __future__ import annotations

from typing import Any

from ..models import ContentCompleteness, FactSignal, NormalizedPost, SourcePost


DEFAULT_MIN_SCORE = 70.0
DEFAULT_MIN_CONFIDENCE = 0.65
DEFAULT_MIN_COMPLETENESS = 60.0


def should_queue_packet(
    signal: FactSignal,
    completeness: ContentCompleteness,
    *,
    min_score: float = DEFAULT_MIN_SCORE,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    min_completeness: float = DEFAULT_MIN_COMPLETENESS,
) -> bool:
    return (
        signal.score >= min_score
        and signal.confidence >= min_confidence
        and completeness.score >= min_completeness
    )


def build_analysis_packet(
    *,
    source_post: SourcePost,
    normalized_post: NormalizedPost,
    signal: FactSignal,
    completeness: ContentCompleteness,
    enrichment: dict[str, Any],
) -> dict[str, Any]:
    evidence_refs = _evidence_refs(source_post, normalized_post, enrichment)
    return {
        "schema": "finagent.analysis_packet.v1",
        "source": {
            "source": source_post.source,
            "source_post_id": source_post.source_post_id,
            "tweet_url": _tweet_url(source_post),
            "author_username": source_post.author_username,
            "author_name": source_post.author_name,
            "created_at": source_post.created_at,
        },
        "content": {
            "canonical_text": normalized_post.canonical_text,
            "links": normalized_post.links,
            "image_urls": normalized_post.image_urls,
            "video_urls": normalized_post.video_urls,
            "content_genre": (signal.evidence or {}).get("content_genre")
            or enrichment.get("content_genre")
            or "flash",
        },
        "enrichment": {
            "link_meta": enrichment.get("link_meta") or [],
            "image_ocr": enrichment.get("image_ocr") or [],
            "video_meta": enrichment.get("video_meta") or [],
            "longform": enrichment.get("longform") or {},
            "status": enrichment.get("status"),
            "error_text": enrichment.get("error_text"),
        },
        "analysis": {
            "event_key": signal.event_key,
            "signal_type": signal.signal_type,
            "sentiment": signal.sentiment,
            "score": signal.score,
            "confidence": signal.confidence,
            "categories": signal.categories,
            "tags": signal.tags,
            "content_genre": (signal.evidence or {}).get("content_genre") or "flash",
            "evidence": signal.evidence,
        },
        "completeness": {
            "score": completeness.score,
            "missing_reasons": completeness.missing_reasons,
            "coverage": completeness.coverage,
        },
        "evidence_refs": evidence_refs,
    }


def _tweet_url(source_post: SourcePost) -> str | None:
    source = (source_post.source or "").lower()
    is_x = source == "bird" or source.startswith("bird:") or source.startswith("x-")
    if not is_x or not source_post.source_post_id:
        return None
    handle = (source_post.author_username or "").strip()
    if handle:
        return f"https://x.com/{handle}/status/{source_post.source_post_id}"
    return f"https://x.com/i/web/status/{source_post.source_post_id}"


def _evidence_refs(
    source_post: SourcePost,
    normalized_post: NormalizedPost,
    enrichment: dict[str, Any],
) -> list[str]:
    refs: list[str] = []
    if source_post.source_post_id:
        refs.append(f"tweet:{source_post.source_post_id}" if source_post.source == "bird" else f"post:{source_post.source_post_id}")
    refs.extend(f"link:{url}" for url in normalized_post.links)
    for item in enrichment.get("image_ocr") or []:
        if isinstance(item, dict) and item.get("url"):
            refs.append(f"image:{item['url']}")
    for item in enrichment.get("video_meta") or []:
        if isinstance(item, dict) and item.get("url"):
            refs.append(f"video:{item['url']}")
    return _dedupe(refs)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result
