#!/usr/bin/env python3
"""Schema validation and normalization for pre_market_data.json (Sidecar JSON).

Strictly follows Section 5.1 of the pre-market redesign specification while
allowing safe, graceful degradation when optional sections or fields are empty
(e.g., non-trading days, omitted private portfolio quantities, or partial feeds).
"""

from __future__ import annotations

from typing import Any

ALLOWED_SOURCE_TIERS = {
    "verified",
    "hithink",
    "ledger",
    "media",
    "unverified",
}

ALLOWED_TONES = {"up", "down", "warn", "neutral", "flat", "info"}

ALLOWED_EVENT_CATEGORIES = {
    "buyback_order",
    "risk_clarify",
    "industry_dividend",
    # Aliases accepted from prototype / upstream producers
    "positive",
    "risk",
    "industry",
}

CATEGORY_NORMALIZATION = {
    "buyback_order": "buyback_order",
    "positive": "buyback_order",
    "risk_clarify": "risk_clarify",
    "risk": "risk_clarify",
    "industry_dividend": "industry_dividend",
    "industry": "industry_dividend",
}

TOP_LEVEL_REQUIRED = ("meta",)
TOP_LEVEL_DICT_SECTIONS = (
    "meta",
    "executive_summary",
    "ashare_structure",
    "overseas",
    "domestic_policy",
    "hotspots",
    "portfolio",
    "watchlist_calendar",
)


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def validate_pre_market_data(data: Any) -> tuple[bool, list[str]]:
    """Validate a Sidecar JSON object against the pre-market schema.

    Returns:
        (is_valid, errors) where ``errors`` is a list of human-readable issues.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["根节点必须是 JSON 对象 (dict)"]

    for key in TOP_LEVEL_REQUIRED:
        if key not in data:
            errors.append(f"缺少必填顶层字段: {key}")

    for key in TOP_LEVEL_DICT_SECTIONS:
        if key in data and data[key] is not None and not isinstance(data[key], dict):
            errors.append(f"顶层字段 `{key}` 必须是对象 (dict)")

    # meta validation
    meta = data.get("meta")
    if isinstance(meta, dict):
        trade_date = meta.get("trade_date")
        if not isinstance(trade_date, str) or not trade_date.strip():
            errors.append("`meta.trade_date` 必须是非空字符串（如 2026-12-21）")
        if "is_trading_day" in meta and not isinstance(meta["is_trading_day"], bool):
            errors.append("`meta.is_trading_day` 必须是布尔值")
        if "audit_gap_count" in meta and meta["audit_gap_count"] is not None:
            if not isinstance(meta["audit_gap_count"], int) or isinstance(
                meta["audit_gap_count"], bool
            ):
                errors.append("`meta.audit_gap_count` 必须是整数")
        cc = meta.get("chatgpt_consistency")
        if cc is not None and not isinstance(cc, dict):
            errors.append("`meta.chatgpt_consistency` 必须是对象")

    # executive_summary validation
    es = data.get("executive_summary")
    if isinstance(es, dict):
        for list_field in ("verdict_tags", "facts", "kpis"):
            if list_field in es and es[list_field] is not None and not isinstance(es[list_field], list):
                errors.append(f"`executive_summary.{list_field}` 必须是数组")
        for idx, tag in enumerate(es.get("verdict_tags") or []):
            if not isinstance(tag, dict) or not tag.get("label") or not tag.get("value"):
                errors.append(f"`executive_summary.verdict_tags[{idx}]` 必须包含 label 与 value")
        for idx, fact in enumerate(es.get("facts") or []):
            if not isinstance(fact, dict) or not fact.get("text"):
                errors.append(f"`executive_summary.facts[{idx}]` 必须包含 text")
            elif fact.get("source_tier") and fact["source_tier"] not in ALLOWED_SOURCE_TIERS:
                errors.append(
                    f"`executive_summary.facts[{idx}].source_tier` 无效: {fact['source_tier']}"
                )

    # ashare_structure validation
    ashare = data.get("ashare_structure")
    if isinstance(ashare, dict):
        for list_field in (
            "indices",
            "industries_top_up",
            "industries_top_down",
            "concepts_top_up",
            "concepts_top_down",
            "watched_sectors",
            "media_reviews",
        ):
            if (
                list_field in ashare
                and ashare[list_field] is not None
                and not isinstance(ashare[list_field], list)
            ):
                errors.append(f"`ashare_structure.{list_field}` 必须是数组")
        breadth = ashare.get("breadth")
        if breadth is not None:
            if not isinstance(breadth, dict):
                errors.append("`ashare_structure.breadth` 必须是对象")
            else:
                for num_key in ("total", "up", "down", "flat"):
                    if num_key in breadth and breadth[num_key] is not None and not _is_num(breadth[num_key]):
                        errors.append(f"`ashare_structure.breadth.{num_key}` 必须是数字")

    # overseas validation
    overseas = data.get("overseas")
    if isinstance(overseas, dict):
        for list_field in (
            "us_indices",
            "tech_semi",
            "china_adr_global",
            "commodities_fx",
            "macro_events",
            "verified_items",
            "unverified_items",
        ):
            if (
                list_field in overseas
                and overseas[list_field] is not None
                and not isinstance(overseas[list_field], list)
            ):
                errors.append(f"`overseas.{list_field}` 必须是数组")

    # domestic_policy validation
    policy = data.get("domestic_policy")
    if isinstance(policy, dict):
        for list_field in ("nbs_metrics", "pboc_ops", "policy_items"):
            if (
                list_field in policy
                and policy[list_field] is not None
                and not isinstance(policy[list_field], list)
            ):
                errors.append(f"`domestic_policy.{list_field}` 必须是数组")
        if "kb_check" in policy and policy["kb_check"] is not None and not isinstance(policy["kb_check"], dict):
            errors.append("`domestic_policy.kb_check` 必须是对象")

    # hotspots validation
    hotspots = data.get("hotspots")
    if isinstance(hotspots, dict):
        for list_field in ("reason_tags", "anomalies", "company_events", "sector_directions"):
            if (
                list_field in hotspots
                and hotspots[list_field] is not None
                and not isinstance(hotspots[list_field], list)
            ):
                errors.append(f"`hotspots.{list_field}` 必须是数组")
        for idx, ev in enumerate(hotspots.get("company_events") or []):
            if not isinstance(ev, dict):
                errors.append(f"`hotspots.company_events[{idx}]` 必须是对象")
            elif ev.get("category") and ev["category"] not in ALLOWED_EVENT_CATEGORIES:
                errors.append(
                    f"`hotspots.company_events[{idx}].category` 无效: {ev['category']}"
                )

    # portfolio validation
    portfolio = data.get("portfolio")
    if isinstance(portfolio, dict):
        for list_field in ("holdings", "cleared", "intel_cards"):
            if (
                list_field in portfolio
                and portfolio[list_field] is not None
                and not isinstance(portfolio[list_field], list)
            ):
                errors.append(f"`portfolio.{list_field}` 必须是数组")

    # watchlist_calendar validation
    wc = data.get("watchlist_calendar")
    if isinstance(wc, dict):
        for list_field in ("conditions", "calendar"):
            if list_field in wc and wc[list_field] is not None and not isinstance(wc[list_field], list):
                errors.append(f"`watchlist_calendar.{list_field}` 必须是数组")

    # audit_gaps validation
    if "audit_gaps" in data and data["audit_gaps"] is not None:
        if not isinstance(data["audit_gaps"], list):
            errors.append("`audit_gaps` 必须是数组")

    return len(errors) == 0, errors


def normalize_category(category: str | None) -> str:
    """Normalize event category into one of the three canonical buckets."""
    if not category:
        return "industry_dividend"
    return CATEGORY_NORMALIZATION.get(category.strip(), "industry_dividend")
