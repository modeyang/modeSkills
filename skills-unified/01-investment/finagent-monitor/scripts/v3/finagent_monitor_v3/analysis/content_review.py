"""Bounded, explicit content review; read paths never call a model or create tables."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .content import assess_content, body_hash, get_assessment, save_assessment, safe_source_url
from .llm_client import LLMConfig


def _json(value: object, default: Any) -> Any:
    try:
        return json.loads(value) if isinstance(value, str) else default
    except (ValueError, TypeError):
        return default


def content_input(row: dict[str, Any]) -> dict[str, Any]:
    """Only recovered full bodies can replace an original post as research input."""
    canonical = str(row.get("canonical_text") or "")
    raw = _json(row.get("raw_json"), {})
    raw = raw if isinstance(raw, dict) else {}
    complete = bool(canonical.strip()) and not canonical.rstrip().endswith(("...", "…")) and not raw.get("truncated") and not raw.get("is_truncated")
    source = str(raw.get("url") or raw.get("link") or "")
    if str(row.get("source") or "").startswith(("x-", "bird")):
        source = f"https://x.com/i/web/status/{row.get('source_post_id') or ''}"
    body = canonical
    videos = _json(row.get("video_meta_json"), [])
    for item in videos if isinstance(videos, list) else []:
        longform = item.get("_longform") if isinstance(item, dict) else None
        if isinstance(longform, dict) and len(str(longform.get("body") or "")) > len(body):
            body = str(longform["body"])
            complete = longform.get("status") == "ok"
    links = _json(row.get("link_meta_json"), [])
    for item in links if isinstance(links, list) else []:
        if not isinstance(item, dict):
            continue
        research = item.get("research_body")
        if isinstance(research, str) and research.strip() and item.get("status") == "ok":
            body = research
            complete = item.get("body_complete") is True
            source = str(item.get("final_url") or item.get("url") or source)
            break
    # A link card is not the report itself. OCR/summary fragments cannot certify coverage.
    if body == canonical and isinstance(links, list) and links and len(canonical.strip()) < 300:
        complete = False
    return {"text": body, "source_url": source if safe_source_url(source) else "",
            "published_at": str(row.get("created_at") or row.get("post_created_at") or ""), "complete": bool(complete)}


def review_content(conn: sqlite3.Connection, *, limit: int = 30, since_hours: int = 24,
                   config: LLMConfig | None = None, apply: bool = True) -> dict[str, int]:
    """Review newest unprocessed content, keeping a per-run model-call budget."""
    if not 1 <= limit <= 200 or not 1 <= since_hours <= 8760:
        raise ValueError("limit must be 1..200 and since_hours 1..8760")
    cfg = config or LLMConfig.from_env()
    cursor = conn.execute("""SELECT r.id AS raw_event_id,r.source,r.source_post_id,r.created_at,r.raw_json,
        np.canonical_text,ce.video_meta_json,ce.link_meta_json
        FROM raw_events r JOIN normalized_posts np ON np.raw_event_id=r.id
        LEFT JOIN content_enrichments ce ON ce.raw_event_id=r.id
        WHERE julianday(r.created_at)>=julianday('now',?)
        ORDER BY julianday(r.created_at) DESC,r.id DESC LIMIT 2000""", (f"-{since_hours} hours",))
    names = [desc[0] for desc in cursor.description]
    rows = cursor.fetchall()
    stats = {"reviewed": 0, "cached": 0, "accepted": 0, "pending": 0, "rejected": 0}
    for values in rows:
        row = dict(zip(names, values))
        canonical = str(row["canonical_text"] or "")
        material = content_input(row)
        cached = get_assessment(conn, int(row["raw_event_id"]), canonical)
        if cached and cached.get("body_sha256") == body_hash(material["text"]) and cached.get("source_complete") == material["complete"] and (
            cached.get("summary_kind") == "synthesized" or not cfg.enabled
        ):
            stats["cached"] += 1
            continue
        result = assess_content(**material, config=cfg)
        if apply:
            save_assessment(conn, int(row["raw_event_id"]), canonical, result)
        stats["reviewed"] += 1
        stats[result["gate"]] += 1
        if stats["reviewed"] >= limit:
            break
    if apply:
        conn.commit()
    return stats
