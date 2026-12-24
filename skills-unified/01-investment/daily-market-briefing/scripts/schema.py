#!/usr/bin/env python3
"""Schema validation and normalization for pre_market_data.json (Sidecar JSON).

Strictly follows the pre-market schema contract while allowing safe, graceful
degradation when optional sections or arrays are empty (e.g., non-trading days,
omitted private portfolio quantities, or partial feeds). Non-empty arrays are
validated element-by-element and known drifted keys are explicitly rejected.
"""

from __future__ import annotations

import math
from typing import Any

ALLOWED_SOURCE_TIERS = {
    "verified",
    "hithink",
    "ledger",
    "media",
    "unverified",
}

ALLOWED_TONES = {"up", "down", "warn", "neutral", "flat", "info"}

ALLOWED_CHATGPT_STATUS = {
    "matched",
    "partial",
    "unavailable",
    "stale",
    "converged",
}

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
    return (
        isinstance(val, (int, float))
        and not isinstance(val, bool)
        and math.isfinite(float(val))
    )


def _is_nonempty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _has_value(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, bool):
        return False
    return True


def _reject_forbidden_keys(
    obj: dict[str, Any],
    path: str,
    forbidden: dict[str, str],
    errors: list[str],
) -> None:
    for bad_key, hint in forbidden.items():
        if bad_key in obj:
            errors.append(f"`{path}` 禁止使用漂移字段 `{bad_key}`（{hint}）")


def _validate_asset_items(
    items: list[Any],
    field_path: str,
    errors: list[str],
    *,
    forbidden: dict[str, str],
) -> None:
    for idx, entry in enumerate(items):
        ep = f"{field_path}[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"`{ep}` 必须是对象 (dict)")
            continue
        _reject_forbidden_keys(entry, ep, forbidden, errors)
        if not _is_nonempty_str(entry.get("name")):
            errors.append(f"`{ep}` 必须包含非空字符串 `name`")
        has_pct = _is_num(entry.get("pct"))
        has_change_text = _is_nonempty_str(entry.get("change_text"))
        has_val = _has_value(entry.get("value"))
        if "pct" in entry and entry.get("pct") is not None and not has_pct:
            errors.append(f"`{ep}.pct` 必须是有限数字")
        if not (has_pct or has_change_text or has_val):
            errors.append(f"`{ep}` 必须至少包含数值型 `pct`、非空 `change_text` 或 `value` 之一")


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

    # ------------------------------------------------------------------ meta
    meta = data.get("meta")
    if isinstance(meta, dict):
        trade_date = meta.get("trade_date")
        if not _is_nonempty_str(trade_date):
            errors.append("`meta.trade_date` 必须是非空字符串（如 2026-12-21）")
        if "is_trading_day" in meta and not isinstance(meta["is_trading_day"], bool):
            errors.append("`meta.is_trading_day` 必须是布尔值")
        if "audit_gap_count" in meta and meta["audit_gap_count"] is not None:
            if not isinstance(meta["audit_gap_count"], int) or isinstance(
                meta["audit_gap_count"], bool
            ):
                errors.append("`meta.audit_gap_count` 必须是整数")
        cc = meta.get("chatgpt_consistency")
        if cc is not None:
            if not isinstance(cc, dict):
                errors.append("`meta.chatgpt_consistency` 必须是对象")
            elif cc:
                if not _is_nonempty_str(cc.get("summary")):
                    errors.append("`meta.chatgpt_consistency` 非空时必须包含非空字符串 `summary`")
                if "status" in cc and cc["status"] is not None:
                    if not isinstance(cc["status"], str) or cc["status"] not in ALLOWED_CHATGPT_STATUS:
                        allowed_str = ", ".join(sorted(ALLOWED_CHATGPT_STATUS))
                        errors.append(
                            f"`meta.chatgpt_consistency.status` 无效: {cc['status']!r}（仅允许 {allowed_str}）"
                        )

    # ----------------------------------------------------- executive_summary
    es = data.get("executive_summary")
    if isinstance(es, dict):
        for list_field in ("verdict_tags", "facts", "kpis"):
            if list_field in es and es[list_field] is not None and not isinstance(es[list_field], list):
                errors.append(f"`executive_summary.{list_field}` 必须是数组")
        if isinstance(es.get("verdict_tags"), list):
            for idx, tag in enumerate(es["verdict_tags"]):
                if not isinstance(tag, dict) or not _is_nonempty_str(tag.get("label")) or not _is_nonempty_str(tag.get("value")):
                    errors.append(f"`executive_summary.verdict_tags[{idx}]` 必须包含非空 `label` 与 `value`")
        if isinstance(es.get("facts"), list):
            for idx, fact in enumerate(es["facts"]):
                if not isinstance(fact, dict) or not _is_nonempty_str(fact.get("text")):
                    errors.append(f"`executive_summary.facts[{idx}]` 必须包含非空 `text`")
                elif fact.get("source_tier") and fact["source_tier"] not in ALLOWED_SOURCE_TIERS:
                    errors.append(
                        f"`executive_summary.facts[{idx}].source_tier` 无效: {fact['source_tier']}"
                    )
        if isinstance(es.get("kpis"), list):
            for idx, kpi in enumerate(es["kpis"]):
                kp = f"executive_summary.kpis[{idx}]"
                if not isinstance(kpi, dict):
                    errors.append(f"`{kp}` 必须是对象 (dict)")
                    continue
                _reject_forbidden_keys(
                    kpi,
                    kp,
                    {"label": "请使用 `name`", "value": "请使用 `main`"},
                    errors,
                )
                if not _is_nonempty_str(kpi.get("name")) or not _has_value(kpi.get("main")):
                    errors.append(f"`{kp}` 必须包含非空 `name` 与 `main`")

    # ------------------------------------------------------ ashare_structure
    ashare = data.get("ashare_structure")
    if isinstance(ashare, dict):
        _reject_forbidden_keys(
            ashare,
            "ashare_structure",
            {
                "turnover_yuan": "请迁移至 `ashare_structure.breadth.amount_yi`（单位：亿元）",
                "turnover_note": "请迁移至 `ashare_structure.breadth.amount_caveat`",
            },
            errors,
        )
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
                if "note" in breadth and not (
                    _is_nonempty_str(breadth.get("amount_caveat"))
                    or _is_nonempty_str(breadth.get("media_note"))
                ):
                    errors.append(
                        "`ashare_structure.breadth.note` 禁止单独出现（请改用 `amount_caveat` 或 `media_note`）"
                    )
                for num_key in (
                    "total",
                    "up",
                    "down",
                    "flat",
                    "missing_pct",
                    "amount_yi",
                    "median_pct",
                ):
                    if (
                        num_key in breadth
                        and breadth[num_key] is not None
                        and not _is_num(breadth[num_key])
                    ):
                        errors.append(f"`ashare_structure.breadth.{num_key}` 必须是数字")

        if isinstance(ashare.get("indices"), list):
            for idx, item in enumerate(ashare["indices"]):
                ip = f"ashare_structure.indices[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"`{ip}` 必须是对象 (dict)")
                    continue
                _reject_forbidden_keys(
                    item,
                    ip,
                    {"last": "请使用 `close`", "change_pct": "请使用 `pct`"},
                    errors,
                )
                if not _is_nonempty_str(item.get("name")):
                    errors.append(f"`{ip}` 必须包含非空字符串 `name`")
                if not _is_num(item.get("close")):
                    errors.append(f"`{ip}` 必须包含数值型 `close`")
                if not _is_num(item.get("pct")):
                    errors.append(f"`{ip}` 必须包含数值型 `pct`")

        for rank_field in (
            "industries_top_up",
            "industries_top_down",
            "concepts_top_up",
            "concepts_top_down",
        ):
            if isinstance(ashare.get(rank_field), list):
                for idx, item in enumerate(ashare[rank_field]):
                    rp = f"ashare_structure.{rank_field}[{idx}]"
                    if not isinstance(item, dict):
                        errors.append(f"`{rp}` 必须是对象 (dict)")
                        continue
                    _reject_forbidden_keys(
                        item,
                        rp,
                        {"sector": "请使用 `name`", "change_pct": "请使用 `pct`"},
                        errors,
                    )
                    if not (_is_nonempty_str(item.get("name")) or _is_nonempty_str(item.get("tag"))):
                        errors.append(f"`{rp}` 必须包含非空 `name`（或 `tag`）")
                    if not _is_num(item.get("pct")):
                        errors.append(f"`{rp}` 必须包含数值型 `pct`")

        if isinstance(ashare.get("watched_sectors"), list):
            _validate_asset_items(
                ashare["watched_sectors"],
                "ashare_structure.watched_sectors",
                errors,
                forbidden={
                    "sector": "请使用 `name`",
                    "trend": "请使用 `pct` / `change_text` / `value` 配合 `note`",
                },
            )

        if isinstance(ashare.get("media_reviews"), list):
            for idx, item in enumerate(ashare["media_reviews"]):
                mp = f"ashare_structure.media_reviews[{idx}]"
                if isinstance(item, dict):
                    if not _is_nonempty_str(item.get("text")):
                        errors.append(f"`{mp}` 必须包含非空 `text`（不得仅写 `title`/`verified`）")
                elif not _is_nonempty_str(item):
                    errors.append(f"`{mp}` 必须是非空字符串或包含 `text` 的对象")

    # -------------------------------------------------------------- overseas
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

        for asset_field in ("us_indices", "tech_semi", "china_adr_global", "commodities_fx"):
            if isinstance(overseas.get(asset_field), list):
                _validate_asset_items(
                    overseas[asset_field],
                    f"overseas.{asset_field}",
                    errors,
                    forbidden={
                        "last": "请使用 `value`",
                        "change_pct": "请使用 `pct`",
                        "item": "请拆分为 `name` + `pct`/`change_text`/`value`",
                    },
                )

        if isinstance(overseas.get("macro_events"), list):
            for idx, item in enumerate(overseas["macro_events"]):
                ep = f"overseas.macro_events[{idx}]"
                if isinstance(item, dict):
                    _reject_forbidden_keys(
                        item,
                        ep,
                        {"item": "列表形态请使用 `text`，表形态请使用 `indicator`/`name` + `actual`/`expected`"},
                        errors,
                    )
                    is_table_row = any(k in item for k in ("actual", "expected", "indicator"))
                    if is_table_row:
                        if not (
                            _is_nonempty_str(item.get("indicator"))
                            or _is_nonempty_str(item.get("name"))
                        ):
                            errors.append(f"`{ep}` 表形态必须包含 `indicator` 或 `name`")
                        if not (
                            _has_value(item.get("actual"))
                            or _has_value(item.get("expected"))
                        ):
                            errors.append(f"`{ep}` 表形态必须包含 `actual` 或 `expected`")
                    else:
                        if not _is_nonempty_str(item.get("text")):
                            errors.append(f"`{ep}` 列表形态必须包含非空 `text`")
                elif not _is_nonempty_str(item):
                    errors.append(f"`{ep}` 必须是非空字符串或对象")

        for item_list in ("verified_items", "unverified_items"):
            if isinstance(overseas.get(item_list), list):
                for idx, item in enumerate(overseas[item_list]):
                    ip = f"overseas.{item_list}[{idx}]"
                    if not isinstance(item, dict):
                        errors.append(f"`{ip}` 必须是对象 (dict)")
                        continue
                    _reject_forbidden_keys(
                        item, ip, {"item": "请使用 `text`（可配合 `title`）"}, errors
                    )
                    if not _is_nonempty_str(item.get("text")):
                        errors.append(f"`{ip}` 必须包含非空 `text`")

    # ------------------------------------------------------- domestic_policy
    policy = data.get("domestic_policy")
    if isinstance(policy, dict):
        for list_field in ("nbs_metrics", "pboc_ops", "policy_items"):
            if (
                list_field in policy
                and policy[list_field] is not None
                and not isinstance(policy[list_field], list)
            ):
                errors.append(f"`domestic_policy.{list_field}` 必须是数组")

        if isinstance(policy.get("nbs_metrics"), list):
            for idx, item in enumerate(policy["nbs_metrics"]):
                np = f"domestic_policy.nbs_metrics[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"`{np}` 必须是对象 (dict)")
                    continue
                if not _is_nonempty_str(item.get("name")) or not _has_value(item.get("value")):
                    errors.append(f"`{np}` 必须包含非空 `name` 与 `value`")

        if isinstance(policy.get("pboc_ops"), list):
            for idx, item in enumerate(policy["pboc_ops"]):
                pp = f"domestic_policy.pboc_ops[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"`{pp}` 必须是对象 (dict)")
                    continue
                if not (_is_nonempty_str(item.get("tool")) or _is_nonempty_str(item.get("name"))):
                    errors.append(f"`{pp}` 必须包含非空 `tool` 或 `name`")
                if not _has_value(item.get("amount")):
                    errors.append(f"`{pp}` 必须包含非空 `amount`")

        if isinstance(policy.get("policy_items"), list):
            for idx, item in enumerate(policy["policy_items"]):
                ip = f"domestic_policy.policy_items[{idx}]"
                if isinstance(item, dict):
                    _reject_forbidden_keys(
                        item, ip, {"key_points": "请合并为字符串 `text` 或 `summary`"}, errors
                    )
                    if not (
                        _is_nonempty_str(item.get("text"))
                        or _is_nonempty_str(item.get("summary"))
                    ):
                        errors.append(f"`{ip}` 必须包含非空 `text` 或 `summary`")
                elif not _is_nonempty_str(item):
                    errors.append(f"`{ip}` 必须是非空字符串或对象")

        kb = policy.get("kb_check")
        if kb is not None:
            if not isinstance(kb, dict):
                errors.append("`domestic_policy.kb_check` 必须是对象")
            elif kb:
                if not _is_nonempty_str(kb.get("summary")):
                    hint = "（检测到 `note`，请改用 `summary`）" if "note" in kb else ""
                    errors.append(f"`domestic_policy.kb_check` 非空时必须包含非空 `summary`{hint}")

    # -------------------------------------------------------------- hotspots
    hotspots = data.get("hotspots")
    if isinstance(hotspots, dict):
        for list_field in ("reason_tags", "anomalies", "company_events", "sector_directions"):
            if (
                list_field in hotspots
                and hotspots[list_field] is not None
                and not isinstance(hotspots[list_field], list)
            ):
                errors.append(f"`hotspots.{list_field}` 必须是数组")

        if isinstance(hotspots.get("reason_tags"), list):
            for idx, item in enumerate(hotspots["reason_tags"]):
                tp = f"hotspots.reason_tags[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"`{tp}` 必须是对象 (dict)")
                    continue
                if not (_is_nonempty_str(item.get("tag")) or _is_nonempty_str(item.get("name"))):
                    errors.append(f"`{tp}` 必须包含非空 `tag` 或 `name`")
                if not _is_num(item.get("count")):
                    errors.append(f"`{tp}` 必须包含数值型 `count`")

        if isinstance(hotspots.get("anomalies"), list):
            for idx, item in enumerate(hotspots["anomalies"]):
                ap = f"hotspots.anomalies[{idx}]"
                if isinstance(item, dict):
                    _reject_forbidden_keys(
                        item,
                        ap,
                        {
                            "sector": "请使用 `stock` + `note`（板块观察请放入 `sector_directions`）",
                            "fact": "请合并为 `note`（板块观察请放入 `sector_directions`）",
                            "judgement": "请合并为 `note`（板块观察请放入 `sector_directions`）",
                        },
                        errors,
                    )
                    if not _is_nonempty_str(item.get("stock")) or not _is_nonempty_str(item.get("note")):
                        errors.append(f"`{ap}` 必须包含非空 `stock` 与 `note`")
                elif not _is_nonempty_str(item):
                    errors.append(f"`{ap}` 必须是非空字符串或对象")

        if isinstance(hotspots.get("sector_directions"), list):
            for idx, item in enumerate(hotspots["sector_directions"]):
                dp = f"hotspots.sector_directions[{idx}]"
                if not isinstance(item, dict):
                    errors.append(f"`{dp}` 必须是对象 (dict)")
                    continue
                _reject_forbidden_keys(
                    item,
                    dp,
                    {"condition": "请拆分为 `fact` 与 `judgment`"},
                    errors,
                )
                if not (_is_nonempty_str(item.get("direction")) or _is_nonempty_str(item.get("name"))):
                    errors.append(f"`{dp}` 必须包含非空 `direction` 或 `name`")
                if not (_is_nonempty_str(item.get("fact")) or _is_nonempty_str(item.get("judgment"))):
                    errors.append(f"`{dp}` 必须至少包含非空 `fact` 或 `judgment`")

        if isinstance(hotspots.get("company_events"), list):
            for idx, ev in enumerate(hotspots["company_events"]):
                ep = f"hotspots.company_events[{idx}]"
                if not isinstance(ev, dict):
                    errors.append(f"`{ep}` 必须是对象")
                    continue
                _reject_forbidden_keys(
                    ev,
                    ep,
                    {"name": "请使用 `company`", "event": "请使用 `summary`"},
                    errors,
                )
                if not _is_nonempty_str(ev.get("company")) or not _is_nonempty_str(ev.get("summary")):
                    errors.append(f"`{ep}` 必须包含非空 `company` 与 `summary`")
                if ev.get("category") and ev["category"] not in ALLOWED_EVENT_CATEGORIES:
                    errors.append(f"`{ep}.category` 无效: {ev['category']}")

    # ------------------------------------------------------------- portfolio
    portfolio = data.get("portfolio")
    if isinstance(portfolio, dict):
        for list_field in ("holdings", "cleared", "intel_cards"):
            if (
                list_field in portfolio
                and portfolio[list_field] is not None
                and not isinstance(portfolio[list_field], list)
            ):
                errors.append(f"`portfolio.{list_field}` 必须是数组")

    # ---------------------------------------------------- watchlist_calendar
    wc = data.get("watchlist_calendar")
    if isinstance(wc, dict):
        for list_field in ("conditions", "calendar"):
            if list_field in wc and wc[list_field] is not None and not isinstance(wc[list_field], list):
                errors.append(f"`watchlist_calendar.{list_field}` 必须是数组")
        if isinstance(wc.get("conditions"), list):
            for idx, cond in enumerate(wc["conditions"]):
                cp = f"watchlist_calendar.conditions[{idx}]"
                if not isinstance(cond, dict):
                    errors.append(f"`{cp}` 必须是对象 (dict)")
                    continue
                _reject_forbidden_keys(
                    cond,
                    cp,
                    {"name": "请使用 `title`", "failure": "请使用 `boundary`"},
                    errors,
                )
                if not _is_nonempty_str(cond.get("title")) or not _is_nonempty_str(cond.get("trigger")):
                    errors.append(f"`{cp}` 必须包含非空 `title` 与 `trigger`")

    # ------------------------------------------------------------ audit_gaps
    if "audit_gaps" in data and data["audit_gaps"] is not None:
        if not isinstance(data["audit_gaps"], list):
            errors.append("`audit_gaps` 必须是数组")

    return len(errors) == 0, errors


def normalize_category(category: str | None) -> str:
    """Normalize event category into one of the three canonical buckets."""
    if not category:
        return "industry_dividend"
    return CATEGORY_NORMALIZATION.get(category.strip(), "industry_dividend")
