from __future__ import annotations

from typing import Any

from ..models import ContentCompleteness, NormalizedPost


def compute_content_completeness(
    post: NormalizedPost,
    enrichment: dict[str, Any],
    *,
    detail_fetched: bool = True,
) -> ContentCompleteness:
    """Compute observable content coverage without penalizing absent media dimensions."""
    missing: list[str] = []

    resolution = enrichment.get("content_resolution")
    resolved_text = ""
    text_state = ""
    if isinstance(resolution, dict):
        resolved_text = str(resolution.get("text") or "").strip()
        text_state = str(resolution.get("text_state") or "").strip().lower()
    text_ratio = 1.0 if (resolved_text or post.canonical_text.strip()) else 0.0
    if text_ratio < 1:
        if text_state == "url_only":
            missing.append("text_url_only")
        elif text_state == "media_pending":
            missing.append("text_media_pending")
        else:
            missing.append("text_missing")

    detail_ratio = 1.0 if detail_fetched else 0.0
    if detail_ratio < 1:
        missing.append("detail_unfetched")

    link_meta = _as_list(enrichment.get("link_meta"))
    image_ocr = _as_list(enrichment.get("image_ocr"))
    video_meta = _as_list(enrichment.get("video_meta"))

    link_expected = _eligible_count(link_meta, fallback=len(post.links))
    link_covered = sum(1 for item in link_meta if _is_link_success(item) and _is_eligible(item))
    link_ratio, link_covered = _ratio(expected=link_expected, covered=link_covered)
    if link_expected and link_covered < link_expected:
        if any(_is_eligible(item) and _status(item) == "deferred_budget" for item in link_meta):
            missing.append("link_fetch_deferred")
        if any(_is_eligible(item) and _is_failed(item) for item in link_meta):
            missing.append("link_fetch_failed")

    image_ratio, image_covered = _ratio(
        expected=len(post.image_urls),
        covered=sum(1 for item in image_ocr if _is_image_success(item)),
    )
    if post.image_urls and image_covered < len(post.image_urls):
        missing.append(_image_reason(image_ocr))

    video_ratio, video_covered = _ratio(
        expected=len(post.video_urls),
        covered=sum(1 for item in video_meta if _is_video_success(item)),
    )
    if post.video_urls and video_covered < len(post.video_urls):
        missing.append(_video_reason(video_meta))

    coverage = {
        "text": {"expected": 1, "covered": int(text_ratio == 1.0), "state": text_state or "raw"},
        "detail": {"expected": 1, "covered": int(detail_ratio == 1.0)},
        "links": {"expected": link_expected, "covered": link_covered},
        "images": {"expected": len(post.image_urls), "covered": image_covered},
        "videos": {"expected": len(post.video_urls), "covered": video_covered},
    }

    score = 100.0 * (
        0.20 * text_ratio
        + 0.20 * detail_ratio
        + 0.20 * link_ratio
        + 0.20 * image_ratio
        + 0.20 * video_ratio
    )
    return ContentCompleteness(
        raw_event_id=post.raw_event_id,
        score=round(score, 1),
        missing_reasons=_dedupe(missing),
        coverage=coverage,
    )


def _as_list(value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _ratio(*, expected: int, covered: int) -> tuple[float, int]:
    if expected <= 0:
        return 1.0, 0
    bounded = max(0, min(covered, expected))
    return bounded / expected, bounded


def _status(item: dict[str, Any]) -> str:
    return str(item.get("status") or item.get("transcript_status") or "").strip().lower()


def _is_link_success(item: dict[str, Any]) -> bool:
    status = _status(item)
    if status in {"error", "failed", "skipped", "unavailable", "deferred_budget", "not_applicable"}:
        return False
    return bool(item.get("summary") or item.get("content_excerpt") or item.get("title")) or status in {
        "ok",
        "success",
        "non_html",
    }


def _is_image_success(item: dict[str, Any]) -> bool:
    status = _status(item)
    text = str(item.get("text") or item.get("content") or "").strip()
    return status in {"ok", "success"} or bool(text)


def _is_video_success(item: dict[str, Any]) -> bool:
    status = _status(item)
    text = str(item.get("transcript") or item.get("text") or "").strip()
    return status in {"ok", "success", "done"} or bool(text)


def _image_reason(items: list[dict[str, Any]]) -> str:
    statuses = {_status(item) for item in items}
    if statuses & {"unavailable", "dependency_missing", "missing_dependency"}:
        return "image_ocr_unavailable"
    if statuses & {"pending", "queued"}:
        return "image_ocr_pending"
    if "deferred_budget" in statuses:
        return "image_ocr_deferred"
    return "image_ocr_failed"


def _is_eligible(item: dict[str, Any]) -> bool:
    return item.get("eligible") is not False and _status(item) != "not_applicable"


def _eligible_count(items: list[dict[str, Any]], *, fallback: int) -> int:
    if not items:
        return fallback
    return sum(1 for item in items if _is_eligible(item))


def _is_failed(item: dict[str, Any]) -> bool:
    status = _status(item)
    return status not in {"ok", "success", "non_html", "deferred_budget", "not_applicable", ""}


def _video_reason(items: list[dict[str, Any]]) -> str:
    statuses = {_status(item) for item in items}
    if statuses & {"pending", "queued", ""}:
        return "video_asr_pending"
    if statuses & {"unavailable", "dependency_missing", "missing_dependency"}:
        return "video_asr_unavailable"
    return "video_asr_failed"


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result
