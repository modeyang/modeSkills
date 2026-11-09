from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
from statistics import median
from typing import Iterable


def _list_source_sql(alias: str = "r") -> str:
    return f"({alias}.source = 'bird' OR {alias}.source = 'x-list' OR {alias}.source LIKE 'bird:list:%')"


def _author_sync_source_sql(alias: str = "r") -> str:
    return f"({alias}.source = 'x-authors' OR {alias}.source LIKE 'x-authors:%')"


def _blogger_source_sql() -> str:
    # Keep the author directory anchored to List membership, while allowing a
    # manual x-authors sync to refresh the selected author's visible history.
    return (
        f"({_list_source_sql()} OR ("
        f"{_author_sync_source_sql()} AND EXISTS ("
        f"SELECT 1 FROM raw_events list_r WHERE {_list_source_sql('list_r')} "
        "AND LOWER(TRIM(list_r.author_username)) = LOWER(TRIM(r.author_username))"
        "))"
        ")"
    )

TOPIC_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "semiconductor",
        "半导体与硬科技",
        ("半导体", "芯片", "晶圆", "封装", "光刻", "存储", "hbm", "gpu", "pcb", "覆铜板", "算力", "英伟达", "台积电"),
    ),
    (
        "ai_software",
        "AI 与软件",
        ("人工智能", "ai ", "大模型", "模型", "agent", "openai", "anthropic", "软件", "云计算"),
    ),
    ("new_energy", "新能源与电力", ("新能源", "光伏", "储能", "电池", "锂", "风电", "电网", "电力", "充电桩")),
    ("consumer_healthcare", "消费与医药", ("消费", "白酒", "零售", "医药", "创新药", "医疗", "biotech", "食品饮料")),
    ("macro_policy", "宏观与政策", ("宏观", "政策", "央行", "利率", "通胀", "汇率", "财政", "货币", "美联储", "地缘")),
    (
        "market_strategy",
        "市场与策略",
        ("a股", "港股", "美股", "指数", "大盘", "成交量", "资金流", "北向", "技术面", "复盘", "仓位", "交易策略"),
    ),
    ("company_fundamentals", "公司基本面", ("业绩", "财报", "营收", "利润", "订单", "估值", "现金流", "毛利率", "同比", "环比", "公司")),
    ("commodities", "周期与商品", ("有色", "黄金", "原油", "煤炭", "钢铁", "化工", "铜价", "商品", "周期")),
    ("crypto", "数字资产", ("加密", "比特币", "以太坊", "币市", "交易所", "区块链", "crypto", "bitcoin")),
)

CATEGORY_FALLBACKS = {
    "a_share": "market_strategy",
    "us_equity": "market_strategy",
    "hk_equity": "market_strategy",
    "macro": "macro_policy",
    "policy": "macro_policy",
    "sectors": "company_fundamentals",
    "earnings": "company_fundamentals",
    "strategy": "market_strategy",
    "commodities": "commodities",
    "crypto": "crypto",
}

TOPIC_LABELS = {key: label for key, label, _ in TOPIC_RULES} | {"other": "其他 / 待分类"}

_PROFILE_CACHE: dict[
    str,
    tuple[tuple[tuple[int, int], tuple[int, int]], list[dict[str, object]]],
] = {}

RISK_TERMS = ("风险", "证伪", "不及预期", "下行", "不确定", "回撤", "止损", "谨慎", "但 ", "但是")
CATALYST_TERMS = ("催化", "触发", "订单", "业绩", "落地", "拐点", "窗口", "会议", "放量", "验证")
VALUATION_TERMS = ("估值", "pe", "pb", "市盈率", "市净率", "现金流", "利润", "营收", "毛利率")
CAUSAL_TERMS = ("因为", "由于", "因此", "逻辑", "驱动", "受益", "取决于", "意味着", "原因")


def _connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _file_signature(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
        return stat.st_mtime_ns, stat.st_size
    except OSError:
        return 0, 0


def _db_fingerprint(db_path: Path | str) -> tuple[tuple[int, int], tuple[int, int]]:
    path = Path(db_path)
    return _file_signature(path), _file_signature(Path(f"{path}-wal"))


def _safe_json(value: object, fallback: object) -> object:
    if not value:
        return fallback
    try:
        return json.loads(str(value))
    except (json.JSONDecodeError, TypeError, ValueError):
        return fallback


def _safe_list(value: object) -> list[object]:
    parsed = _safe_json(value, [])
    return parsed if isinstance(parsed, list) else []


def _safe_dict(value: object) -> dict[str, object]:
    parsed = _safe_json(value, {})
    return parsed if isinstance(parsed, dict) else {}


def _parse_datetime(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def _pct(value: float) -> float:
    return round(max(0.0, min(1.0, value)) * 100, 1)


def _contains_any(text: str, terms: Iterable[str]) -> bool:
    low = text.lower()
    return any(term.lower() in low for term in terms)


def _extract_text(row: sqlite3.Row) -> str:
    """Return the fullest locally resolved post body available.

    Longform enrichment stores a formatted body in video_meta_json under the
    _longform marker. Prefer it over the short canonical excerpt, while
    remaining compatible with old/test databases that have no enrichment.
    """
    canonical = str(row["canonical_text"] or "").strip()
    raw = str(row["raw_text"] or "").strip()
    best = canonical or raw
    video_meta = row["video_meta_json"] if "video_meta_json" in row.keys() else None
    if video_meta:
        try:
            payload = json.loads(str(video_meta))
        except (json.JSONDecodeError, TypeError, ValueError):
            payload = []
        if isinstance(payload, list):
            for item in payload:
                if not isinstance(item, dict) or not isinstance(item.get("_longform"), dict):
                    continue
                longform = item["_longform"]
                body = str(longform.get("body") or "").strip()
                if len(body) > len(best):
                    best = body
    return best


def _extract_genre(row: sqlite3.Row) -> str:
    genre = str(row["content_genre"] or "").lower()
    if genre in {"flash", "news", "essay"}:
        return genre
    return "essay" if len(_extract_text(row)) >= 280 else "flash"


def _topic_for(text: str, categories: list[object]) -> str:
    low = text.lower()
    general_matches: list[tuple[int, str]] = []
    for key, _label, keywords in TOPIC_RULES:
        hits = sum(1 for keyword in keywords if keyword.lower() in low)
        if not hits:
            continue
        # Sector/theme terms are more discriminative than generic financial
        # words such as "订单" or "业绩". Preserve taxonomy priority for them.
        if key not in {"company_fundamentals", "market_strategy"}:
            return key
        general_matches.append((hits, key))
    if general_matches:
        return max(general_matches)[1]
    for category in categories:
        fallback = CATEGORY_FALLBACKS.get(str(category).lower())
        if fallback:
            return fallback
    return "other"


def _tweet_url(username: str, source_post_id: object) -> str:
    post_id = str(source_post_id or "").strip()
    handle = username.strip().lstrip("@")
    return f"https://x.com/{handle}/status/{post_id}" if handle and post_id else ""


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (table,),
    ).fetchone()
    return row is not None


def _fetch_rows(
    conn: sqlite3.Connection,
    username: str | None = None,
    scope: str = "list",
) -> list[sqlite3.Row]:
    """Load per-post features.

    scope="list" keeps the historical FinAgent List coverage contract.
    scope="all" widens to every observed author so professionalism can be
    persisted for authors outside the list.
    """
    params: list[object] = []
    where = "1=1" if scope == "all" else _blogger_source_sql()
    if username:
        where += " AND LOWER(TRIM(r.author_username)) = LOWER(?)"
        params.append(username.strip().lstrip("@"))
    entity_select = (
        "COALESCE((SELECT json_group_array(json_object('type', se.entity_type, "
        "'value', se.entity_value, 'stance', se.stance)) "
        "FROM signal_entities se WHERE se.raw_event_id = r.id), '[]') AS entity_json,"
        if _has_table(conn, "signal_entities")
        else "'[]' AS entity_json,"
    )
    sql = f"""
        WITH latest_signal_ids AS (
            SELECT raw_event_id, MAX(id) AS signal_id
            FROM fact_signals
            GROUP BY raw_event_id
        )
        SELECT
            r.id AS raw_event_id,
            r.source_post_id,
            r.author_username,
            r.author_name,
            r.created_at,
            r.fetched_at,
            CASE
                WHEN json_valid(r.raw_json)
                THEN json_extract(r.raw_json, '$.text')
                ELSE ''
            END AS raw_text,
            np.canonical_text,
            np.links_json,
            np.image_urls_json,
            np.video_urls_json,
            np.is_reply,
            np.is_repost,
            ce.raw_event_id IS NOT NULL AS has_enrichment,
            ce.video_meta_json,
            cc.completeness_score,
            cc.missing_reasons_json,
            fs.signal_type,
            fs.score,
            fs.confidence,
            fs.sentiment,
            {entity_select}
            fs.categories_json,
            fs.tags_json,
            CASE
                WHEN json_valid(fs.evidence_json)
                THEN json_extract(fs.evidence_json, '$.content_genre')
                ELSE NULL
            END AS content_genre
        FROM raw_events r
        LEFT JOIN normalized_posts np ON np.raw_event_id = r.id
        LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
        LEFT JOIN content_completeness cc ON cc.raw_event_id = r.id
        LEFT JOIN latest_signal_ids latest ON latest.raw_event_id = r.id
        LEFT JOIN fact_signals fs ON fs.id = latest.signal_id
        WHERE {where}
          AND TRIM(COALESCE(r.author_username, '')) != ''
        ORDER BY COALESCE(r.created_at, r.fetched_at) DESC, r.id DESC
    """
    return conn.execute(sql, params).fetchall()


def _row_features(row: sqlite3.Row) -> dict[str, object]:
    text = _extract_text(row)
    links = _safe_list(row["links_json"])
    categories = _safe_list(row["categories_json"])
    genre = _extract_genre(row)
    score = float(row["score"]) if row["score"] is not None else None
    confidence = float(row["confidence"]) if row["confidence"] is not None else None
    sentiment = str(row["sentiment"] or "").strip().lower()
    entities = [item for item in _safe_list(row["entity_json"]) if isinstance(item, dict)]
    completeness = (
        float(row["completeness_score"]) if row["completeness_score"] is not None else None
    )
    return {
        "raw_event_id": int(row["raw_event_id"]),
        "source_post_id": str(row["source_post_id"] or ""),
        "created_at": str(row["created_at"] or row["fetched_at"] or ""),
        "text": text,
        "text_len": len(text),
        "genre": genre,
        "topic": _topic_for(text, categories),
        "score": score,
        "confidence": confidence,
        "sentiment": sentiment,
        "entities": entities,
        "completeness": completeness,
        "has_score": score is not None,
        "has_signal": str(row["signal_type"] or "") == "alpha_candidate",
        "has_normalized": row["canonical_text"] is not None,
        "has_enrichment": bool(row["has_enrichment"]),
        "has_link": bool(links),
        "has_media": bool(_safe_list(row["image_urls_json"]) or _safe_list(row["video_urls_json"])),
        "has_number": any(char.isdigit() for char in text),
        "has_risk": _contains_any(text, RISK_TERMS),
        "has_catalyst": _contains_any(text, CATALYST_TERMS),
        "has_valuation": _contains_any(text, VALUATION_TERMS),
        "has_causal": _contains_any(text, CAUSAL_TERMS),
        "is_reply": bool(row["is_reply"]),
        "is_repost": bool(row["is_repost"]),
        "missing_reasons": [str(item) for item in _safe_list(row["missing_reasons_json"])],
    }


def _sample_confidence(
    post_count: int,
    scored_count: int,
    alpha_count: int,
) -> dict[str, object]:
    effective = min(post_count, scored_count)
    if effective >= 20:
        level, label = "high", "高可信"
    elif effective >= 8:
        level, label = "medium", "中等可信"
    else:
        level, label = "low", "低样本试算"
    return {
        "level": level,
        "label": label,
        "post_count": post_count,
        "scored_count": scored_count,
        "signal_count": alpha_count,
        "note": "低样本分数仅用于排序参考" if level == "low" else "样本量可支持横向比较",
    }


def _professionalism(features: list[dict[str, object]]) -> dict[str, object]:
    count = len(features)
    signal_rows = [item for item in features if item["has_signal"]]
    scored_rows = [item for item in features if item["has_score"]]
    signal_count = len(signal_rows)
    avg_score = _ratio(sum(float(item["score"]) for item in scored_rows), len(scored_rows))
    known_topic_rate = _ratio(sum(item["topic"] != "other" for item in features), count)
    signal_rate = _ratio(signal_count, count)

    completeness_values = [
        float(item["completeness"])
        for item in features
        if item["completeness"] is not None
    ]
    avg_completeness = _ratio(sum(completeness_values), len(completeness_values))
    evidence = (
        0.30 * _ratio(sum(bool(item["has_link"]) for item in features), count)
        + 0.25 * _ratio(sum(bool(item["has_number"]) for item in features), count)
        + 0.15 * _ratio(sum(bool(item["has_media"]) for item in features), count)
        + 0.30 * (avg_completeness / 100)
    )
    depth = (
        0.35 * _ratio(sum(item["genre"] == "essay" for item in features), count)
        + 0.20 * _ratio(sum(int(item["text_len"]) >= 280 for item in features), count)
        + 0.20 * _ratio(sum(bool(item["has_causal"]) for item in features), count)
        + 0.25 * min(1.0, _ratio(sum(int(item["text_len"]) for item in features), count) / 500)
    )
    discipline = (
        0.40 * _ratio(sum(bool(item["has_risk"]) for item in features), count)
        + 0.25 * _ratio(sum(bool(item["has_catalyst"]) for item in features), count)
        + 0.20 * _ratio(sum(bool(item["has_valuation"]) for item in features), count)
        + 0.15 * _ratio(sum(bool(item["has_causal"]) for item in features), count)
    )
    relevance = 0.45 * signal_rate + 0.35 * (avg_score / 100) + 0.20 * known_topic_rate
    components = {
        "investment_relevance": _pct(relevance),
        "evidence_quality": _pct(evidence),
        "analytical_depth": _pct(depth),
        "risk_discipline": _pct(discipline),
    }
    raw_score = (
        0.35 * relevance + 0.25 * evidence + 0.25 * depth + 0.15 * discipline
    ) * 100
    # Pull sparse samples toward neutral instead of presenting false precision.
    reliability = min(1.0, math.sqrt(count / 20))
    score = round(50 + (raw_score - 50) * reliability, 1)
    grade = (
        "A"
        if score >= 85
        else "B"
        if score >= 75
        else "C"
        if score >= 65
        else "D"
        if score >= 50
        else "E"
    )
    return {
        "score": score,
        "raw_score": round(raw_score, 1),
        "grade": grade,
        "components": components,
        "formula": "相关性35% · 证据25% · 深度25% · 风险纪律15%",
        "sample_adjusted": count < 20,
    }


def _opinion_summary(features: list[dict[str, object]]) -> dict[str, object]:
    """Build a compact latest-opinion snapshot for the profile first screen."""
    recent = features[:20]
    scored = [item for item in recent if item["has_score"]]
    bullish = sum(str(item["sentiment"]) in {"bullish", "positive"} for item in scored)
    bearish = sum(str(item["sentiment"]) in {"bearish", "negative"} for item in scored)
    neutral = max(0, len(scored) - bullish - bearish)
    latest_at = str(recent[0]["created_at"] or "") if recent else ""
    topic_counts: dict[str, int] = defaultdict(int)
    for item in recent:
        topic_counts[str(item["topic"])] += 1
    top_topics = sorted(topic_counts.items(), key=lambda pair: (-pair[1], pair[0]))[:3]
    if bullish > bearish and bullish >= max(2, len(scored) * 0.35):
        stance, stance_label = "bullish", "近期偏多"
    elif bearish > bullish and bearish >= max(2, len(scored) * 0.25):
        stance, stance_label = "bearish", "近期偏空"
    else:
        stance, stance_label = "mixed", "近期中性 / 分化"
    return {
        "stance": stance,
        "stance_label": stance_label,
        "bullish_count": bullish,
        "bearish_count": bearish,
        "neutral_count": neutral,
        "sample_count": len(recent),
        "latest_at": latest_at,
        "top_topics": [
            {"key": key, "label": TOPIC_LABELS.get(key, key), "count": count}
            for key, count in top_topics
        ],
        "text": _opinion_summary_text(stance_label, top_topics, bullish, bearish, len(recent)),
    }


def _opinion_summary_text(
    stance_label: str,
    top_topics: list[tuple[str, int]],
    bullish: int,
    bearish: int,
    sample_count: int,
) -> str:
    topics = "、".join(TOPIC_LABELS.get(key, key) for key, _count in top_topics) or "暂无明确主题"
    return f"最近 {sample_count} 条内容主要聚焦 {topics}，整体{stance_label}（看多 {bullish} / 看空 {bearish}）。"


def _cluster_features(features: list[dict[str, object]], *, with_examples: bool) -> list[dict[str, object]]:
    buckets: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in features:
        buckets[str(item["topic"])].append(item)
    clusters: list[dict[str, object]] = []
    total = len(features)
    for key, items in buckets.items():
        signals = [item for item in items if item["has_signal"]]
        scored = [item for item in items if item["has_score"]]
        cluster: dict[str, object] = {
            "key": key,
            "label": TOPIC_LABELS.get(key, key),
            "count": len(items),
            "share": _pct(_ratio(len(items), total)),
            "signal_rate": _pct(_ratio(len(signals), len(items))),
            "avg_score": round(_ratio(sum(float(item["score"]) for item in scored), len(scored)), 1),
            "latest_at": str(items[0]["created_at"] or ""),
        }
        if with_examples:
            cluster["examples"] = [
                {
                    "raw_event_id": item["raw_event_id"],
                    "created_at": item["created_at"],
                    "excerpt": str(item["text"])[:160],
                    "score": item["score"],
                }
                for item in sorted(
                    items,
                    key=lambda value: (float(value["score"] or 0), str(value["created_at"])),
                    reverse=True,
                )[:3]
            ]
        clusters.append(cluster)
    return sorted(clusters, key=lambda item: (int(item["count"]), float(item["avg_score"])), reverse=True)


def _archetype(clusters: list[dict[str, object]], features: list[dict[str, object]]) -> str:
    leading = str(clusters[0]["label"]) if clusters else "综合市场"
    essay_rate = _ratio(sum(item["genre"] == "essay" for item in features), len(features))
    signal_rate = _ratio(sum(bool(item["has_signal"]) for item in features), len(features))
    if essay_rate >= 0.35:
        style = "深度研究型"
    elif signal_rate >= 0.65:
        style = "投资讯号型"
    else:
        style = "资讯跟踪型"
    return f"{leading} · {style}"


def _coverage_audit(features: list[dict[str, object]]) -> dict[str, object]:
    count = len(features)
    now = datetime.now(timezone.utc)
    dates = sorted(dt for dt in (_parse_datetime(item["created_at"]) for item in features) if dt)
    first_seen = dates[0] if dates else None
    last_seen = dates[-1] if dates else None
    history_days = max(1, (last_seen - first_seen).days + 1) if first_seen and last_seen else 0
    active_days = len({dt.date() for dt in dates})
    gaps = [(right - left).total_seconds() / 86400 for left, right in zip(dates, dates[1:])]
    usual_gap = median(gaps) if gaps else None
    stale_days = (now - last_seen).total_seconds() / 86400 if last_seen else None

    normalized_rate = _ratio(sum(bool(item["has_normalized"]) for item in features), count)
    enrichment_rate = _ratio(sum(bool(item["has_enrichment"]) for item in features), count)
    signal_rate = _ratio(sum(bool(item["has_score"]) for item in features), count)
    risk_rate = _ratio(sum(bool(item["has_risk"]) for item in features), count)
    essay_rate = _ratio(sum(item["genre"] == "essay" for item in features), count)
    link_rate = _ratio(sum(bool(item["has_link"]) for item in features), count)
    missing_counts: dict[str, int] = defaultdict(int)
    for item in features:
        for reason in item["missing_reasons"]:
            missing_counts[str(reason)] += 1

    recommendations: list[dict[str, object]] = []
    if count < 20 or history_days < 30:
        recommendations.append({
            "code": "history_backfill",
            "severity": "medium",
            "title": "可比历史样本偏少",
            "detail": f"本地当前仅观测到 {count} 条 / {history_days} 天；先核对作者实际发帖频率和 List 成员状态，再决定是否补采近 90 天内容。",
        })
    stale_threshold = max(3.0, (usual_gap or 1.0) * 3)
    if stale_days is not None and stale_days > stale_threshold:
        recommendations.append({
            "code": "collection_stale",
            "severity": "medium",
            "title": "近期未见新入库内容",
            "detail": f"距最后入库 {stale_days:.1f} 天，超过本地观测到的常见发帖间隔；建议先检查作者 X 更新与 List 成员状态，不能仅凭此判定漏采。",
        })
    if normalized_rate < 0.98 or enrichment_rate < 0.90:
        recommendations.append({
            "code": "pipeline_missing",
            "severity": "medium",
            "title": "处理链路有缺口",
            "detail": f"标准化 {_pct(normalized_rate)}%，富化 {_pct(enrichment_rate)}%，建议重跑失败项。",
        })
    if missing_counts:
        missing_total = sum(missing_counts.values())
        top_missing = "、".join(
            f"{reason}({amount})"
            for reason, amount in sorted(
                missing_counts.items(), key=lambda pair: pair[1], reverse=True
            )[:3]
        )
        recommendations.append({
            "code": "extraction_gap",
            "severity": "medium",
            "title": "正文 / 媒体提取待补",
            "detail": f"共记录 {missing_total} 个完整性缺口：{top_missing}。",
        })
    if essay_rate >= 0.15 and link_rate < 0.15:
        recommendations.append({
            "code": "evidence_gap",
            "severity": "medium",
            "title": "深度内容缺少外部证据",
            "detail": "小作文占比较高，但来源链接偏少；建议补充公告、财报或原始数据交叉验证。",
        })
    if signal_rate >= 0.30 and risk_rate < 0.10:
        recommendations.append({
            "code": "risk_gap",
            "severity": "medium",
            "title": "风险与证伪条件不足",
            "detail": "投资相关内容较多，但较少明确风险、证伪或不及预期条件。",
        })
    topic_buckets: dict[str, list[dict[str, object]]] = defaultdict(list)
    for item in features:
        topic_buckets[str(item["topic"])].append(item)
    for topic, items in topic_buckets.items():
        if topic == "other" or len(items) < max(5, int(count * 0.10)):
            continue
        latest_topic_date = max(
            (dt for dt in (_parse_datetime(item["created_at"]) for item in items) if dt),
            default=None,
        )
        topic_signal_rate = _ratio(sum(bool(item["has_signal"]) for item in items), len(items))
        if latest_topic_date and (now - latest_topic_date).days >= 30:
            recommendations.append({
                "code": "topic_dropoff",
                "severity": "low",
                "title": f"历史主题沉寂：{TOPIC_LABELS.get(topic, topic)}",
                "detail": f"历史占比 {_pct(_ratio(len(items), count))}%，最近 30 天未见新内容，可检查是否漏采或已发生研究重心迁移。",
            })
        if topic_signal_rate < 0.20:
            recommendations.append({
                "code": "topic_low_signal",
                "severity": "low",
                "title": f"主题信息密度偏低：{TOPIC_LABELS.get(topic, topic)}",
                "detail": f"该主题共 {len(items)} 条，但 Signal 率仅 {_pct(topic_signal_rate)}%，建议补充数据、催化与证伪条件。",
            })
    if not recommendations:
        recommendations.append({
            "code": "healthy",
            "severity": "low",
            "title": "当前覆盖健康",
            "detail": "历史样本和处理链路未发现明显缺口，继续按现有频率观察。",
        })
    return {
        "observed_scope": "已入库的 FinAgent List + 博主同步内容；不等同于 X 全量发帖审计",
        "first_seen_at": first_seen.isoformat() if first_seen else "",
        "last_seen_at": last_seen.isoformat() if last_seen else "",
        "history_days": history_days,
        "active_days": active_days,
        "posts_per_active_day": round(_ratio(count, active_days), 1),
        "usual_gap_days": round(usual_gap, 1) if usual_gap is not None else None,
        "stale_days": round(stale_days, 1) if stale_days is not None else None,
        "pipeline": {
            "normalized_rate": _pct(normalized_rate),
            "enrichment_rate": _pct(enrichment_rate),
            "signal_rate": _pct(signal_rate),
            "missing_reasons": dict(
                sorted(missing_counts.items(), key=lambda pair: pair[1], reverse=True)[:8]
            ),
        },
        "recommendations": recommendations,
    }


def _build_profile(
    rows: list[sqlite3.Row],
    *,
    detail: bool,
    history_limit: int = 30,
) -> dict[str, object]:
    features = [_row_features(row) for row in rows]
    username = str(rows[0]["author_username"] or "").strip().lstrip("@")
    display_names = [str(row["author_name"] or "").strip() for row in rows if row["author_name"]]
    display_name = display_names[0] if display_names else username
    clusters = _cluster_features(features, with_examples=detail)
    opinion = _opinion_summary(features)
    signal_rows = [item for item in features if item["has_signal"]]
    scored_rows = [item for item in features if item["has_score"]]
    genre_counts = {
        genre: sum(item["genre"] == genre for item in features)
        for genre in ("flash", "news", "essay")
    }
    coverage = _coverage_audit(features)
    profile: dict[str, object] = {
        "username": username,
        "display_name": display_name,
        "profile_url": f"https://x.com/{username}",
        "post_count": len(features),
        "signal_count": len(signal_rows),
        "signal_rate": _pct(_ratio(len(signal_rows), len(features))),
        "avg_score": round(
            _ratio(sum(float(item["score"]) for item in scored_rows), len(scored_rows)), 1
        ),
        "avg_confidence": round(
            _ratio(
                sum(float(item["confidence"] or 0) for item in scored_rows),
                len(scored_rows),
            )
            * 100,
            1,
        ),
        "first_seen_at": coverage["first_seen_at"],
        "last_seen_at": coverage["last_seen_at"],
        "genre_mix": {
            key: {"count": value, "share": _pct(_ratio(value, len(features)))}
            for key, value in genre_counts.items()
        },
        "professionalism": _professionalism(features),
        "sample_confidence": _sample_confidence(
            len(features), len(scored_rows), len(signal_rows)
        ),
        "archetype": _archetype(clusters, features),
        "opinion_summary": opinion,
        "top_clusters": clusters[:3],
        "gap_count": sum(item["code"] != "healthy" for item in coverage["recommendations"]),
        "gap_severity": next(
            (
                item["severity"]
                for item in coverage["recommendations"]
                if item["code"] != "healthy"
            ),
            "low",
        ),
    }
    if detail:
        profile.update({
            "identity": {
                "username": username,
                "display_name": display_name,
                "profile_url": f"https://x.com/{username}",
                "scope": "FinAgent List 已观测作者（含手动同步）",
            },
            "clusters": clusters,
            "coverage_audit": coverage,
            "recent_posts": [
                {
                    "raw_event_id": item["raw_event_id"],
                    "source_post_id": item["source_post_id"],
                    "created_at": item["created_at"],
                    "genre": item["genre"],
                    "topic": item["topic"],
                    "topic_label": TOPIC_LABELS.get(str(item["topic"]), str(item["topic"])),
                    "score": item["score"],
                    "sentiment": item["sentiment"],
                    "entities": item["entities"][:8],
                    "content": str(item["text"]),
                    "excerpt": str(item["text"])[:220],
                    "tweet_url": _tweet_url(username, item["source_post_id"]),
                }
                for item in features[: max(1, min(history_limit, 100))]
            ],
        })
    return profile


def blogger_exists(db_path: Path | str, username: str) -> bool:
    clean_username = username.strip().lstrip("@")
    if not clean_username:
        return False
    conn = _connect(db_path)
    try:
        row = conn.execute(
            f"""
            SELECT 1
            FROM raw_events r
            WHERE {_list_source_sql()}
              AND LOWER(TRIM(r.author_username)) = LOWER(?)
            LIMIT 1
            """,
            (clean_username,),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def fetch_blogger_profiles(
    db_path: Path | str,
    *,
    limit: int = 100,
    offset: int = 0,
    search: str | None = None,
    min_posts: int = 1,
    sort_by: str = "professionalism",
    scope: str = "list",
) -> list[dict[str, object]]:
    cache_key = f"{Path(db_path).resolve()}::{scope}"
    fingerprint = _db_fingerprint(db_path)
    cached = _PROFILE_CACHE.get(cache_key)
    if cached and cached[0] == fingerprint:
        base_profiles = cached[1]
    else:
        conn = _connect(db_path)
        try:
            rows = _fetch_rows(conn, scope=scope)
        finally:
            conn.close()
        grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
        for row in rows:
            grouped[str(row["author_username"] or "").strip().lower()].append(row)
        base_profiles = [
            _build_profile(author_rows, detail=False)
            for author_rows in grouped.values()
        ]
        _PROFILE_CACHE[cache_key] = (fingerprint, base_profiles)

    clean_search = (search or "").strip().lower()
    profiles = []
    for profile in base_profiles:
        if int(profile["post_count"]) < max(1, min_posts):
            continue
        cluster_terms = " ".join(
            f"{item.get('key', '')} {item.get('label', '')}"
            for item in profile["top_clusters"]
        )
        haystack = (
            f"{profile['username']} {profile['display_name']} {profile['archetype']} "
            f"{profile['professionalism']['grade']} {profile['sample_confidence']['label']} "
            f"{cluster_terms}"
        ).lower()
        if clean_search and clean_search not in haystack:
            continue
        profiles.append(profile)
    if sort_by == "activity":
        key = lambda item: (str(item["last_seen_at"]), int(item["post_count"]))
    elif sort_by == "posts":
        key = lambda item: (int(item["post_count"]), float(item["professionalism"]["score"]))
    elif sort_by == "gaps":
        key = lambda item: (int(item["gap_count"]), int(item["post_count"]))
    else:
        key = lambda item: (float(item["professionalism"]["score"]), int(item["post_count"]))
    profiles.sort(key=key, reverse=True)
    return profiles[max(0, offset) : max(0, offset) + max(1, min(limit, 300))]


def fetch_blogger_profile(
    db_path: Path | str,
    username: str,
    *,
    history_limit: int = 30,
) -> dict[str, object] | None:
    clean_username = username.strip().lstrip("@")
    if not clean_username:
        return None
    conn = _connect(db_path)
    try:
        rows = _fetch_rows(conn, clean_username)
    finally:
        conn.close()
    if not rows:
        return None
    return _build_profile(rows, detail=True, history_limit=history_limit)
