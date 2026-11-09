from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class SourcePost:
    source: str
    source_post_id: str
    created_at: str
    fetched_at: str
    author_id: str | None
    author_username: str | None
    author_name: str | None
    text: str
    raw_payload: dict[str, Any]


@dataclass(slots=True)
class NormalizedPost:
    raw_event_id: int
    source: str
    source_post_id: str
    created_at: str
    text: str
    canonical_text: str
    normalized_text_hash: str
    links: list[str] = field(default_factory=list)
    image_urls: list[str] = field(default_factory=list)
    video_urls: list[str] = field(default_factory=list)
    media_meta: dict[str, Any] = field(default_factory=dict)
    is_reply: bool = False
    is_repost: bool = False
    referenced_post_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class FactSignal:
    raw_event_id: int
    event_key: str
    signal_type: str
    sentiment: str
    score: float
    confidence: float
    categories: list[str]
    tags: list[str]
    evidence: dict[str, Any]
    generated_at: str


@dataclass(slots=True)
class ContentCompleteness:
    raw_event_id: int
    score: float
    missing_reasons: list[str]
    coverage: dict[str, Any]


@dataclass(slots=True)
class EventCard:
    event_key: str
    title: str
    post_count: int
    last_seen_at: str
    score: float
    sentiment: str
    categories: list[str]
    tags: list[str]
    links: list[str]
    sample_posts: list[dict[str, Any]]


@dataclass(slots=True)
class IngestionStats:
    source: str
    fetched_count: int
    inserted_raw_count: int
    normalized_count: int
    signal_count: int
    status: str
    error_text: str | None = None
    started_at: str = field(default_factory=lambda: datetime.utcnow().isoformat(timespec="seconds"))
    ended_at: str | None = None
