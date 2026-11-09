from __future__ import annotations

import json
from typing import Any


def _load_json_array(blob: str | None) -> list[str]:
    if not blob:
        return []
    value = blob.strip()
    values: list[str] = []

    def flatten(obj: object) -> None:
        if isinstance(obj, list):
            for item in obj:
                flatten(item)
            return
        if isinstance(obj, str) and obj:
            values.append(obj)

    for candidate in (value, f"[{value}]"):
        try:
            decoded = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        flatten(decoded)
        if values:
            return list(dict.fromkeys(values))

    for chunk in value.split(","):
        chunk = chunk.strip()
        if chunk:
            values.append(chunk)
    return list(dict.fromkeys(values))


def rows_to_event_cards(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for row in rows:
        cards.append(
            {
                "event_key": row.get("event_key", ""),
                "title": row.get("title") or "Untitled event",
                "score": float(row.get("max_score") or 0),
                "avg_score": float(row.get("avg_score") or 0),
                "post_count": int(row.get("post_count") or 0),
                "last_seen": row.get("last_seen") or row.get("last_generated") or "",
                "sentiments": [s for s in str(row.get("sentiments") or "").split(",") if s],
                "categories": _load_json_array(row.get("categories_blob")),
                "tags": _load_json_array(row.get("tags_blob")),
                "links": _load_json_array(row.get("links_blob")),
            }
        )
    return cards


def rows_to_signal_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for row in rows:
        try:
            categories = json.loads(row.get("categories_json") or "[]")
        except json.JSONDecodeError:
            categories = []
        try:
            tags = json.loads(row.get("tags_json") or "[]")
        except json.JSONDecodeError:
            tags = []
        try:
            links = json.loads(row.get("links_json") or "[]")
        except json.JSONDecodeError:
            links = []
        try:
            evidence = json.loads(row.get("evidence_json") or "{}")
        except json.JSONDecodeError:
            evidence = {}
        objective_data = evidence.get("objective_impact") if isinstance(evidence, dict) else {}
        if not isinstance(objective_data, dict):
            objective_data = {}
        portfolio_data = evidence.get("portfolio") if isinstance(evidence, dict) else {}
        if not isinstance(portfolio_data, dict):
            portfolio_data = {}
        try:
            link_meta = json.loads(row.get("link_meta_json") or "[]")
        except json.JSONDecodeError:
            link_meta = []
        try:
            image_ocr = json.loads(row.get("image_ocr_json") or "[]")
        except json.JSONDecodeError:
            image_ocr = []
        try:
            video_meta = json.loads(row.get("video_meta_json") or "[]")
        except json.JSONDecodeError:
            video_meta = []

        item = {
            "signal_id": row.get("id"),
            "raw_event_id": row.get("raw_event_id"),
            "event_key": row.get("event_key", ""),
            "score": float(row.get("score") or 0),
            "confidence": float(row.get("confidence") or 0),
            "sentiment": row.get("sentiment") or "neutral",
            "signal_type": row.get("signal_type") or "watchlist",
            "categories": categories,
            "tags": tags,
            "source": row.get("source") or "",
            "source_post_id": row.get("source_post_id") or "",
            "author": row.get("author_name") or row.get("author_username") or "unknown",
            "author_username": row.get("author_username") or "unknown",
            "created_at": row.get("created_at") or "",
            "generated_at": row.get("generated_at") or "",
            "text": row.get("canonical_text") or "",
            "links": links,
            "evidence": evidence,
            "link_meta": link_meta,
            "image_ocr": image_ocr,
            "video_meta": video_meta,
            "enrichment_status": row.get("enrichment_status") or "",
            "enrichment_error": row.get("enrichment_error") or "",
            "author_reliability": float(evidence.get("author_reliability", 0.45)),
            "author_history_count": int(evidence.get("author_history_count", 0)),
            "objective_impact_score": float(objective_data.get("objective_impact_score", row.get("score") or 0)),
            "objective_confidence": float(objective_data.get("objective_confidence", row.get("confidence") or 0)),
            "impact_regions": objective_data.get("impact_regions", []),
            "impact_sectors": objective_data.get("impact_sectors", []),
            "impact_tickers": objective_data.get("impact_tickers", []),
            "impact_themes": objective_data.get("impact_themes", []),
            "portfolio_exposure_score": float(
                portfolio_data.get("portfolio_exposure_score", portfolio_data.get("relevance_score", 0.0))
            ),
            "portfolio_relevance_score": float(portfolio_data.get("relevance_score", 0.0)),
            "matched_positions": portfolio_data.get("matched_positions", []),
            "matched_themes": portfolio_data.get("matched_themes", []),
            "inferred_tickers": portfolio_data.get("inferred_tickers", []),
            "feedback_multiplier": float(evidence.get("feedback_multiplier", 1.0)),
            "content_genre": str(evidence.get("content_genre") or "flash"),
            "genre_info": evidence.get("genre_info") if isinstance(evidence.get("genre_info"), dict) else {},
            "longform": _extract_longform(evidence, video_meta),
        }
        item["action_recommendation"] = _action_recommendation(item)
        items.append(item)
    return items


def _extract_longform(evidence: dict[str, Any], video_meta: Any) -> dict[str, Any]:
    enrichment = evidence.get("enrichment") if isinstance(evidence, dict) else {}
    if isinstance(enrichment, dict):
        longform = enrichment.get("longform")
        if isinstance(longform, dict):
            return longform
    if isinstance(video_meta, list):
        for item in video_meta:
            if isinstance(item, dict) and isinstance(item.get("_longform"), dict):
                return item["_longform"]
    return {}


def _action_recommendation(item: dict[str, Any]) -> str:
    score = float(item.get("objective_impact_score", item.get("score", 0.0)) or 0.0)
    sentiment = str(item.get("sentiment") or "neutral").lower()
    impact_tickers = item.get("impact_tickers") or []
    impact_sectors = item.get("impact_sectors") or []
    impact_regions = item.get("impact_regions") or []

    if sentiment == "bearish" and impact_tickers and score >= 70:
        return "风险：重点个股承压，优先核验基本面与盘面反馈"
    if sentiment == "bullish" and impact_tickers and score >= 70:
        return "机会：重点个股进入跟踪，等待确认信号"
    if sentiment == "bearish" and impact_sectors:
        return "风险：板块风险扩散，关注是否形成联动"
    if sentiment == "bullish" and impact_sectors:
        return "观察：板块热度抬升，留意扩散强度"
    if impact_regions and score >= 65:
        return "观察：宏观/跨市场信号升温，关注后续验证"
    return "观察：保留在客观跟踪列表，等待下一条证据"
