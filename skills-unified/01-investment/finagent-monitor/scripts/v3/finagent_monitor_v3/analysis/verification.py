"""Signal verification against X bookmarks and institutional research reports.

Note: With only X bookmarks and broker reports connected, ``verified_primary`` is
structurally unreachable (1461-row baseline = 0) until an official announcement source is added.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

from ..utils.time import utc_now_iso

CLAIM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "订单": ("订单", "中标", "定点", "供货", "交付", "锁量", "长单", "意向订单", "签约"),
    "产能": ("产能", "扩产", "投产", "量产", "产线", "满产", "供不应求", "万吨", "扩建"),
    "价格": ("价格", "涨价", "提价", "降价", "加工费", "报价", "均价", "毛利率", "量价"),
    "进展": ("进展", "验证", "测试", "认证", "导入", "送样", "突破", "调研", "拐点", "放量"),
    "业绩": ("业绩", "营收", "收入", "利润", "净利", "盈利", "增速", "指引", "预增", "财报"),
}

OFFICIAL_DOMAINS = (
    "cninfo.com.cn",
    "sse.com.cn",
    "szse.cn",
    "bse.cn",
    "hkexnews.hk",
    "sec.gov",
    "gov.cn",
)

TOP_VERIFIED_STATUSES = frozenset({"verified_primary", "verified_secondary"})
DEFAULT_WINDOW_DAYS = 14
DEFAULT_TTL_DAYS = 90

_BRACKET_ENTITY_RE = re.compile(r"【([^【】]{2,20})】")
_TITLE_PREFIX_RE = re.compile(r"^([^\s：:]{2,12}?)(?:调研|纪要|深度|跟踪|更新|点评)")
_TICKER_RE = re.compile(r"(?:\$[A-Za-z]{1,6}\b|\b\d{6}\b)")
_TOKEN_RE = re.compile(r"[A-Za-z0-9]{2,}|[\u4e00-\u9fff]{2,}")
_STOP_ENTITIES = frozenset({"业绩指引", "调研纪要", "核心结论", "核心逻辑", "风险提示", "光刻胶期权"})


def ensure_evidence_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS signal_evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            source_id TEXT NOT NULL,
            author_or_org TEXT NOT NULL,
            source_url TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            body_excerpt TEXT NOT NULL DEFAULT '',
            entities_json TEXT NOT NULL DEFAULT '[]',
            claims_json TEXT NOT NULL DEFAULT '[]',
            evidence_type TEXT NOT NULL,
            published_at TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            raw_json TEXT NOT NULL DEFAULT '{}',
            UNIQUE(source, source_id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_signal_evidence_pub ON signal_evidence(published_at DESC)"
    )


def parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def _is_official_url(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    try:
        parsed = urlsplit(url.strip())
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host == dom or host.endswith(f".{dom}") for dom in OFFICIAL_DOMAINS)


def _normalize_entity(value: str) -> str:
    cleaned = value.strip()
    for prefix in ("SSE:", "SZSE:", "BSE:", "HK:", "US:"):
        if cleaned.upper().startswith(prefix):
            cleaned = cleaned[len(prefix):]
    return cleaned.lstrip("$").strip().lower()


def extract_entities(text: str, seed: list[str] | None = None) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add(item: str) -> None:
        val = item.strip()
        key = _normalize_entity(val)
        if not val or len(key) < 2 or val in _STOP_ENTITIES or key in seen:
            return
        seen.add(key)
        found.append(val)

    for item in seed or []:
        if isinstance(item, str):
            add(item)
    for match in _BRACKET_ENTITY_RE.findall(text):
        add(match)
    for line in text.splitlines()[:3]:
        m = _TITLE_PREFIX_RE.match(line.strip())
        if m:
            add(m.group(1))
    for match in _TICKER_RE.findall(text):
        add(match)
    return found[:30]


def extract_claims(text: str) -> list[str]:
    return [cat for cat, kws in CLAIM_KEYWORDS.items() if any(kw in text for kw in kws)]


def _upsert_evidence(
    conn: sqlite3.Connection,
    *,
    source: str,
    source_id: str,
    author_or_org: str,
    source_url: str,
    title: str,
    body_excerpt: str,
    entities: list[str],
    claims: list[str],
    evidence_type: str,
    published_at: str,
    raw_obj: dict[str, Any],
) -> None:
    conn.execute(
        """
        INSERT INTO signal_evidence (
            source, source_id, author_or_org, source_url, title, body_excerpt,
            entities_json, claims_json, evidence_type, published_at, fetched_at, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source, source_id) DO UPDATE SET
            author_or_org = excluded.author_or_org,
            source_url = excluded.source_url,
            title = excluded.title,
            body_excerpt = excluded.body_excerpt,
            entities_json = excluded.entities_json,
            claims_json = excluded.claims_json,
            evidence_type = excluded.evidence_type,
            published_at = excluded.published_at,
            fetched_at = excluded.fetched_at,
            raw_json = excluded.raw_json
        """,
        (
            source,
            source_id,
            author_or_org,
            source_url,
            title[:300],
            body_excerpt[:2000],
            json.dumps(entities, ensure_ascii=False),
            json.dumps(claims, ensure_ascii=False),
            evidence_type,
            published_at,
            utc_now_iso(),
            json.dumps(raw_obj, ensure_ascii=False),
        ),
    )


def import_bookmarks(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    ensure_evidence_schema(conn)
    imported = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        post_id = str(row.get("id") or "").strip()
        author = str(row.get("author") or "").strip()
        text = str(row.get("text") or "").strip()
        dt = parse_timestamp(row.get("created_at"))
        if not post_id or not author or not text or dt is None:
            continue
        links = [str(u).strip() for u in (row.get("links") or []) if isinstance(u, str) and u.strip()]
        official_link = next((u for u in links if _is_official_url(u)), "")
        evidence_type = "primary" if official_link else "corroboration"
        source_url = official_link or str(row.get("url") or f"https://x.com/{author}/status/{post_id}").strip()
        title = text.splitlines()[0].strip()[:160]
        entities = extract_entities(text)
        claims = extract_claims(text)
        _upsert_evidence(
            conn,
            source="kaze_bookmark",
            source_id=post_id,
            author_or_org=author,
            source_url=source_url,
            title=title,
            body_excerpt=text,
            entities=entities,
            claims=claims,
            evidence_type=evidence_type,
            published_at=dt.isoformat(),
            raw_obj=row,
        )
        imported += 1
    conn.commit()
    return imported


def _extract_report_org(row: dict[str, Any]) -> str:
    for key in ("source_label", "analyst_team_name"):
        val = str(row.get(key) or "").strip()
        if val:
            return val
    broker = row.get("broker")
    if isinstance(broker, dict) and str(broker.get("name") or "").strip():
        return str(broker["name"]).strip()
    primary = row.get("primary_analyst")
    if isinstance(primary, dict) and str(primary.get("name") or "").strip():
        return str(primary["name"]).strip()
    return ""


def _extract_report_entities(row: dict[str, Any], text: str) -> list[str]:
    seed: list[str] = []
    for key in ("security_name", "canonical_code", "ticker"):
        val = str(row.get(key) or "").strip()
        if val:
            seed.append(val)
    primary_sec = row.get("primary_security")
    if isinstance(primary_sec, dict):
        for key in ("name", "ticker", "canonical_code"):
            val = str(primary_sec.get(key) or "").strip()
            if val:
                seed.append(val)
    for sec in row.get("securities") or []:
        if isinstance(sec, dict):
            for key in ("name", "ticker", "canonical_code"):
                val = str(sec.get(key) or "").strip()
                if val:
                    seed.append(val)
    return extract_entities(text, seed=seed)


def import_reports(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    ensure_evidence_schema(conn)
    imported = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        report_id = str(row.get("id") or "").strip()
        org = _extract_report_org(row)
        dt = parse_timestamp(row.get("published_at") or row.get("created_at"))
        full_text_ok = bool(row.get("full_text_available"))
        body = str(row.get("full_text") or row.get("content") or row.get("ai_summary") or "").strip()
        title = str(
            row.get("title")
            or (row.get("report") or {}).get("title")
            or (body.splitlines()[0] if body else "")
        ).strip()
        # Require verifiable institution, publication time, and non-empty body with full text available.
        if not report_id or not org or dt is None or not full_text_ok or not body:
            continue
        combined = f"{title}\n{body}"
        entities = _extract_report_entities(row, combined)
        claims = extract_claims(combined)
        source_url = str(row.get("url") or f"echopai://view/{report_id}").strip()
        _upsert_evidence(
            conn,
            source="echopai_report",
            source_id=report_id,
            author_or_org=org,
            source_url=source_url,
            title=title or body[:120],
            body_excerpt=body,
            entities=entities,
            claims=claims,
            evidence_type="research",
            published_at=dt.isoformat(),
            raw_obj=row,
        )
        imported += 1
    conn.commit()
    return imported


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not isinstance(raw, str) or not raw:
        return default
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return default


def _text_bigrams(text: str) -> set[str]:
    grams: set[str] = set()
    for tok in _TOKEN_RE.findall(text.lower()):
        if tok.isascii() or len(tok) == 2:
            grams.add(tok)
        else:
            for i in range(len(tok) - 1):
                grams.add(tok[i : i + 2])
    return grams


def _entities_match(sig_entities: set[str], ev_entities: set[str], ev_text: str) -> bool:
    if not sig_entities:
        return False
    if sig_entities & ev_entities:
        return True
    ev_lower = ev_text.lower()
    return any(len(ent) >= 2 and ent in ev_lower for ent in sig_entities)


def _topic_matches(sig_claims: set[str], ev_claims: set[str], sig_text: str, ev_text: str) -> bool:
    if sig_claims and ev_claims and (sig_claims & ev_claims):
        return True
    overlap = _text_bigrams(sig_text) & _text_bigrams(ev_text)
    return len(overlap) >= 2


def _classify_matches(matches: list[dict[str, Any]]) -> tuple[str, str | None, list[dict[str, Any]]]:
    if not matches:
        return "unverified", None, []
    primaries = [m for m in matches if m["evidence_type"] == "primary" and m["source_url"].startswith(("http://", "https://"))]
    if primaries:
        return "verified_primary", "primary", primaries[:5]
    researches = [m for m in matches if m["evidence_type"] == "research"]
    if researches:
        return "verified_secondary", "research", researches[:5]
    corroborations = [m for m in matches if m["evidence_type"] == "corroboration"]
    if corroborations:
        return "corroborated", "corroboration", corroborations[:5]
    return "unverified", None, []


def _load_active_evidences(
    conn: sqlite3.Connection, now_dt: datetime, ttl_days: int
) -> list[dict[str, Any]]:
    ev_rows = conn.execute(
        """
        SELECT source, source_id, author_or_org, source_url, title, body_excerpt,
               entities_json, claims_json, evidence_type, published_at
        FROM signal_evidence
        ORDER BY published_at DESC
        """
    ).fetchall()
    evidences: list[dict[str, Any]] = []
    for row in ev_rows:
        pub_dt = parse_timestamp(row["published_at"])
        if pub_dt is None or pub_dt > now_dt or (now_dt - pub_dt) > timedelta(days=ttl_days):
            continue
        raw_ents = _safe_json_loads(row["entities_json"], [])
        raw_claims = _safe_json_loads(row["claims_json"], [])
        ev_entities = {_normalize_entity(x) for x in raw_ents if isinstance(x, str)} if isinstance(raw_ents, list) else set()
        ev_claims = {str(x) for x in raw_claims if isinstance(x, str)} if isinstance(raw_claims, list) else set()
        evidences.append({
            "source": row["source"],
            "source_id": row["source_id"],
            "author_or_org": row["author_or_org"],
            "source_url": row["source_url"],
            "title": row["title"],
            "body_excerpt": row["body_excerpt"],
            "entities": {x for x in ev_entities if x},
            "claims": ev_claims,
            "evidence_type": row["evidence_type"],
            "published_at": row["published_at"],
            "pub_dt": pub_dt,
        })
    return evidences


def _collect_signal_context(
    conn: sqlite3.Connection, raw_event_id: int, assessment: dict[str, Any]
) -> tuple[set[str], str, set[str]]:
    ent_rows = conn.execute(
        "SELECT entity_value, canonical_key FROM signal_entities WHERE raw_event_id = ?",
        (raw_event_id,),
    ).fetchall()
    raw_entities = list(assessment.get("entities") or [])
    for er in ent_rows:
        raw_entities.extend([str(er["entity_value"] or ""), str(er["canonical_key"] or "")])
    sig_entities = {_normalize_entity(x) for x in raw_entities if isinstance(x, str) and _normalize_entity(x)}
    claim_texts = [
        f"{c.get('claim', '')} {c.get('quote', '')}"
        for c in (assessment.get("claims") or [])
        if isinstance(c, dict)
    ]
    sig_text = " ".join([str(assessment.get("summary") or ""), *claim_texts])
    return sig_entities, sig_text, set(extract_claims(sig_text))


def _match_signal_evidences(
    evidences: list[dict[str, Any]],
    *,
    sig_dt: datetime | None,
    sig_author: str,
    sig_entities: set[str],
    sig_claims: set[str],
    sig_text: str,
    window_days: int,
) -> list[dict[str, Any]]:
    if sig_dt is None or not sig_entities:
        return []
    matches: list[dict[str, Any]] = []
    for ev in evidences:
        if ev["author_or_org"].strip().lower() == sig_author:
            continue
        if abs(ev["pub_dt"] - sig_dt) > timedelta(days=window_days):
            continue
        ev_full = f"{ev['title']}\n{ev['body_excerpt']}"
        if not _entities_match(sig_entities, ev["entities"], ev_full):
            continue
        if not _topic_matches(sig_claims, ev["claims"], sig_text, ev_full):
            continue
        matches.append({
            "source": ev["source"],
            "source_id": ev["source_id"],
            "evidence_type": ev["evidence_type"],
            "author_or_org": ev["author_or_org"],
            "source_url": ev["source_url"],
            "published_at": ev["published_at"],
            "title": ev["title"],
        })
    return matches


def verify_recent_signals(
    conn: sqlite3.Connection,
    *,
    limit: int = 50,
    now: datetime | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    ttl_days: int = DEFAULT_TTL_DAYS,
    writeback: bool = True,
) -> dict[str, Any]:
    ensure_evidence_schema(conn)
    now_dt = (now or datetime.now(UTC)).astimezone(UTC)
    evidences = _load_active_evidences(conn, now_dt, ttl_days)

    sig_rows = conn.execute(
        """
        SELECT a.raw_event_id, a.assessment_json, e.author_username, e.created_at
        FROM content_assessments a
        JOIN raw_events e ON e.id = a.raw_event_id
        ORDER BY e.created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    distribution = {
        "verified_primary": 0,
        "verified_secondary": 0,
        "corroborated": 0,
        "unverified": 0,
    }
    top_eligible = 0
    samples: list[dict[str, Any]] = []

    for row in sig_rows:
        raw_event_id = row["raw_event_id"]
        assessment = _safe_json_loads(row["assessment_json"], None)
        if not isinstance(assessment, dict):
            continue
        sig_entities, sig_text, sig_claims = _collect_signal_context(conn, raw_event_id, assessment)
        matches = _match_signal_evidences(
            evidences,
            sig_dt=parse_timestamp(row["created_at"]),
            sig_author=str(row["author_username"] or "").strip().lower(),
            sig_entities=sig_entities,
            sig_claims=sig_claims,
            sig_text=sig_text,
            window_days=window_days,
        )
        status, ev_type, refs = _classify_matches(matches)
        distribution[status] += 1
        gate = assessment.get("gate")
        if gate == "accepted" and status in TOP_VERIFIED_STATUSES:
            top_eligible += 1
        if status in TOP_VERIFIED_STATUSES and len(samples) < 5:
            samples.append({
                "raw_event_id": raw_event_id,
                "gate": gate,
                "verification_status": status,
                "evidence_type": ev_type,
                "refs": refs,
            })

        if writeback:
            assessment["verification_status"] = status
            assessment["verification_evidence_refs"] = refs
            assessment["verification_checked_at"] = now_dt.isoformat()
            if ev_type is not None:
                assessment["evidence_type"] = ev_type
            else:
                assessment.pop("evidence_type", None)
            conn.execute(
                "UPDATE content_assessments SET assessment_json = ?, updated_at = ? WHERE raw_event_id = ?",
                (json.dumps(assessment, ensure_ascii=False), now_dt.isoformat(), raw_event_id),
            )

    if writeback:
        conn.commit()

    checked = len(sig_rows)
    verified_count = distribution["verified_primary"] + distribution["verified_secondary"]
    hit_count = verified_count + distribution["corroborated"]
    return {
        "checked": checked,
        "distribution": distribution,
        "hit_rate": round(hit_count / checked, 4) if checked else 0.0,
        "verified_rate": round(verified_count / checked, 4) if checked else 0.0,
        "top_eligible": top_eligible,
        "samples": samples,
    }
