from __future__ import annotations

from collections.abc import Iterable
import re
from typing import Any
from urllib.parse import urlparse

from ..models import NormalizedPost, SourcePost
from ..utils.text import normalize_text, text_hash
from ..utils.time import parse_datetime, utc_now_iso
from ..utils.url import canonicalize_url

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def to_source_post(source: str, payload: dict[str, Any]) -> SourcePost:
    author = payload.get("author") if isinstance(payload.get("author"), dict) else {}
    text = str(payload.get("text", "") or "")
    post_id = str(payload.get("id", "") or "")
    created_raw = str(payload.get("createdAt", "") or "")
    created_at = parse_datetime(created_raw).isoformat(timespec="seconds")

    return SourcePost(
        source=source,
        source_post_id=post_id,
        created_at=created_at,
        fetched_at=utc_now_iso(),
        author_id=str(author.get("id", "") or "") or None,
        author_username=str(author.get("username", "") or "") or None,
        author_name=str(author.get("name", "") or "") or None,
        text=text,
        raw_payload=payload,
    )


def to_normalized_post(raw_event_id: int, post: SourcePost) -> NormalizedPost:
    links = extract_links(post.raw_payload, post.text)
    images, videos, media_meta = extract_media(post.raw_payload)
    canonical_text = normalize_text(post.text)

    referenced_post_ids = extract_referenced_post_ids(post.raw_payload)
    is_reply = bool(post.raw_payload.get("inReplyToStatusId"))
    is_repost = bool(post.raw_payload.get("retweetedStatus"))

    return NormalizedPost(
        raw_event_id=raw_event_id,
        source=post.source,
        source_post_id=post.source_post_id,
        created_at=post.created_at,
        text=post.text,
        canonical_text=canonical_text,
        normalized_text_hash=text_hash(canonical_text),
        links=links,
        image_urls=images,
        video_urls=videos,
        media_meta=media_meta,
        is_reply=is_reply,
        is_repost=is_repost,
        referenced_post_ids=referenced_post_ids,
    )


def extract_links(payload: dict[str, Any], text: str) -> list[str]:
    links: list[str] = []

    def add(url: str) -> None:
        if not url:
            return
        clean = canonicalize_url(url.strip())
        if clean and not _is_media_url(clean) and not _is_status_url(clean) and clean not in links:
            links.append(clean)

    for m in URL_RE.findall(text or ""):
        add(m)

    entities = payload.get("entities")
    if isinstance(entities, dict):
        urls = entities.get("urls")
        if isinstance(urls, list):
            for item in urls:
                if isinstance(item, dict):
                    add(str(item.get("expanded_url") or item.get("url") or ""))

    for url in walk_possible_urls(payload):
        add(url)

    return links


def extract_media(payload: dict[str, Any]) -> tuple[list[str], list[str], dict[str, Any]]:
    image_urls: list[str] = []
    video_urls: list[str] = []

    for url in walk_possible_urls(payload):
        lower = url.lower()
        if _is_image_url(lower):
            if url not in image_urls:
                image_urls.append(url)
        if any(lower.endswith(ext) for ext in (".mp4", ".mov", ".webm", ".m3u8")):
            if url not in video_urls:
                video_urls.append(url)

    # Placeholder fields for future OCR/video transcription pipeline.
    media_meta = {
        "image_count": len(image_urls),
        "video_count": len(video_urls),
        "ocr_status": "pending" if image_urls else "not_applicable",
        "video_transcript_status": "pending" if video_urls else "not_applicable",
    }

    return image_urls, video_urls, media_meta


def extract_referenced_post_ids(payload: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for key in ("quotedStatusId", "inReplyToStatusId"):
        value = payload.get(key)
        if value:
            ids.append(str(value))

    if isinstance(payload.get("retweetedStatus"), dict):
        retweet_id = payload["retweetedStatus"].get("id")
        if retweet_id:
            ids.append(str(retweet_id))

    return list(dict.fromkeys(ids))


def walk_possible_urls(node: Any) -> Iterable[str]:
    if isinstance(node, dict):
        for k, v in node.items():
            key = str(k).lower()
            if isinstance(v, str) and key in {
                "url",
                "expanded_url",
                "media_url",
                "media_url_https",
                "video_url",
                "thumbnail_url",
            }:
                if v.startswith("http"):
                    yield v
            else:
                yield from walk_possible_urls(v)
    elif isinstance(node, list):
        for item in node:
            yield from walk_possible_urls(item)


def _is_image_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")) or "format=jpg" in url or "format=png" in url


def _is_media_url(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov", ".webm", ".m3u8"))


def _is_status_url(url: str) -> bool:
    parsed = urlparse(url)
    domain = parsed.netloc.lower()
    return domain.endswith("x.com") or domain.endswith("twitter.com")
