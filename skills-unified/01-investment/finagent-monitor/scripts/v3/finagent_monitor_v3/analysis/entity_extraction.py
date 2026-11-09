"""L1 semantic extraction: turn free-form X posts into queryable entities.

The fact-store can dedupe, cluster and score posts, but it cannot answer
"sector X" style questions because nothing maps a post to a sector or a
ticker. This module fills that gap with an LLM pass and persists the result
in `signal_entities` so aggregation (L2) and briefing (L3) can build on it.

Extraction never blocks ingestion: failures are recorded per event and the
pipeline keeps the post regardless of extraction outcome.
"""

from __future__ import annotations

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .llm_client import LLMCallError, LLMConfig, LLMNotConfiguredError, chat_json

SECTOR = "sector"
TICKER = "ticker"
MAX_TEXT_CHARS = 3000
# List-style posts (涨停复盘 / 涨幅榜) would otherwise dump dozens of tickers
# and poison every sector rollup, so cap what one post may contribute.
MAX_SECTORS_PER_POST = 4
MAX_TICKERS_PER_POST = 8

# Seed names containing "/" are the canonical form; the split parts are aliases.
SECTOR_ALIASES: dict[str, str] = {
    "光通信": "光通信/CPO",
    "CPO": "光通信/CPO",
    "光电共封装": "光通信/CPO",
    "半导体热电": "半导体热电TEC",
    "TEC": "半导体热电TEC",
    "算力": "AI算力",
    "人工智能": "AI算力",
    "服务器": "AI服务器",
    "存储器": "存储",
    "内存": "存储",
    "印制电路板": "PCB",
}
DEFAULT_SECTOR_SEED = (
    "光通信/CPO",
    "光模块",
    "PCB",
    "覆铜板",
    "PTFE",
    "半导体设备",
    "半导体材料",
    "洁净室",
    "半导体热电TEC",
    "AI算力",
    "AI服务器",
    "存储",
    "消费电子",
    "创新药",
    "军工",
    "新能源",
    "光伏",
    "锂电",
    "有色",
    "机器人",
)

SYSTEM_PROMPT = (
    "你是投研信息抽取引擎。只输出一个 JSON 对象，不要解释、不要 markdown。"
    "严格依据原文，不得臆测；与投资无关的内容返回空数组。"
)

USER_TEMPLATE = """从下面这条社交平台帖子中抽取投资实体。

输出格式：
{{"sectors":["板块名"],"tickers":["公司名或股票代码"],"stance":"bullish|bearish|neutral","summary":"一句话核心观点，不超过30字，无观点则空字符串"}}

板块优先使用这些标准名（可补充其它中文板块名）：
{sectors}

规则：
- sectors 只填行业板块，不要填公司名；最多 {max_sectors} 个
- tickers 只填具体公司、股票代码或 ETF；最多 {max_tickers} 个
- 只抽取文中重点讨论的对象，不要罗列
- 若帖子是行情播报或股票列表（涨停复盘、涨幅榜、自选股清单等），
  sectors 只填这份列表的整体板块，tickers 返回空数组
- stance 是作者对主要标的/板块的态度，无法判断填 neutral
- summary 只概括原文观点，不要补充外部信息

帖子正文：
{text}
"""


@dataclass(slots=True)
class ExtractedEntity:
    entity_type: str
    entity_value: str
    canonical_key: str
    stance: str | None = None
    confidence: float | None = None


@dataclass(slots=True)
class ExtractionResult:
    raw_event_id: int
    entities: list[ExtractedEntity]
    stance: str | None = None
    summary: str = ""
    status: str = "ok"
    error_text: str | None = None


def canonical_key(entity_type: str, value: str) -> str:
    """Normalise an entity value so synonyms collapse onto one key."""
    cleaned = " ".join(str(value or "").split()).strip()
    if not cleaned:
        return ""
    if entity_type == TICKER:
        return cleaned.upper().lstrip("$")
    return SECTOR_ALIASES.get(cleaned, SECTOR_ALIASES.get(cleaned.upper(), cleaned))


def build_prompt(text: str, sector_seed: Iterable[str] = DEFAULT_SECTOR_SEED) -> str:
    return USER_TEMPLATE.format(
        sectors="、".join(sector_seed),
        text=text[:MAX_TEXT_CHARS],
        max_sectors=MAX_SECTORS_PER_POST,
        max_tickers=MAX_TICKERS_PER_POST,
    )


def parse_payload(payload: dict[str, Any] | None) -> tuple[list[ExtractedEntity], str, str]:
    """Convert a raw LLM payload into entities plus stance/summary."""
    if not payload:
        return [], "neutral", ""
    stance = str(payload.get("stance") or "neutral").strip().lower()
    if stance not in {"bullish", "bearish", "neutral"}:
        stance = "neutral"
    summary = str(payload.get("summary") or "").strip()

    entities: list[ExtractedEntity] = []
    for key, entity_type, cap in (
        ("sectors", SECTOR, MAX_SECTORS_PER_POST),
        ("tickers", TICKER, MAX_TICKERS_PER_POST),
    ):
        values = payload.get(key)
        if not isinstance(values, list):
            continue
        for value in values[:cap]:
            text = " ".join(str(value or "").split()).strip()
            if not text or len(text) > 40:
                continue
            ck = canonical_key(entity_type, text)
            if not ck:
                continue
            entities.append(
                ExtractedEntity(
                    entity_type=entity_type,
                    entity_value=text,
                    canonical_key=ck,
                    stance=stance if entity_type == TICKER else None,
                )
            )
    # A post can repeat the same entity in different casing/wording.
    deduped: dict[tuple[str, str], ExtractedEntity] = {}
    for entity in entities:
        deduped.setdefault((entity.entity_type, entity.canonical_key), entity)
    return list(deduped.values()), stance, summary


def extract_text(text: str, config: LLMConfig | None = None) -> ExtractionResult:
    """Extract entities from a raw text blob. raw_event_id stays 0 for ad-hoc use."""
    cfg = config or LLMConfig.from_env()
    if not text or not text.strip():
        return ExtractionResult(0, [], status="empty")
    try:
        payload = chat_json(SYSTEM_PROMPT, build_prompt(text), cfg)
    except LLMNotConfiguredError as exc:
        return ExtractionResult(0, [], status="error", error_text=str(exc))
    except LLMCallError as exc:
        return ExtractionResult(0, [], status="error", error_text=str(exc))
    entities, stance, summary = parse_payload(payload)
    if not entities and not summary:
        return ExtractionResult(0, [], stance=stance, status="empty")
    return ExtractionResult(0, entities, stance=stance, summary=summary)


class EntityExtractor:
    """Batch extraction backed by the fact-store."""

    def __init__(self, conn: sqlite3.Connection, config: LLMConfig | None = None) -> None:
        self.conn = conn
        self.config = config or LLMConfig.from_env()
        self.model = self.config.model

    def run(
        self,
        limit: int = 50,
        since_hours: int | None = 24,
        min_score: float | None = None,
        workers: int = 4,
        genre: str | None = None,
    ) -> dict[str, Any]:
        rows = self._pending(limit=limit, since_hours=since_hours, min_score=min_score, genre=genre)
        if not rows:
            return {"processed": 0, "ok": 0, "empty": 0, "error": 0, "entities": 0}

        stats = {"processed": 0, "ok": 0, "empty": 0, "error": 0, "entities": 0}
        effective_workers = max(1, min(workers, len(rows)))
        if effective_workers == 1:
            results = [self._extract_row(row) for row in rows]
        else:
            # Only the LLM call runs off-thread; SQLite writes stay on the caller thread.
            with ThreadPoolExecutor(max_workers=effective_workers) as pool:
                results = list(pool.map(self._extract_row, rows))
        for result in results:
            self._persist(result)
            self._merge(stats, result)
        self.conn.commit()
        return stats

    def _merge(self, stats: dict[str, Any], result: ExtractionResult) -> None:
        stats["processed"] += 1
        stats[result.status if result.status in stats else "error"] += 1
        stats["entities"] += len(result.entities)

    def _extract_row(self, row: sqlite3.Row) -> ExtractionResult:
        """Run the LLM pass for one row. Must not touch the connection."""
        raw_event_id = int(row["raw_event_id"])
        text = self._row_text(row)
        result = extract_text(text, self.config)
        result.raw_event_id = raw_event_id
        return result

    def _persist(self, result: ExtractionResult) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.conn.execute(
            "DELETE FROM signal_entities WHERE raw_event_id = ?",
            (result.raw_event_id,),
        )
        for entity in result.entities:
            self.conn.execute(
                """
                INSERT OR IGNORE INTO signal_entities(
                    raw_event_id, entity_type, entity_value, canonical_key,
                    stance, confidence, model, extracted_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.raw_event_id,
                    entity.entity_type,
                    entity.entity_value,
                    entity.canonical_key,
                    entity.stance,
                    entity.confidence,
                    self.model,
                    now,
                ),
            )
        self.conn.execute(
            """
            INSERT INTO entity_extraction_state(
                raw_event_id, status, model, entity_count, error_text, extracted_at
            ) VALUES(?, ?, ?, ?, ?, ?)
            ON CONFLICT(raw_event_id) DO UPDATE SET
                status = excluded.status,
                model = excluded.model,
                entity_count = excluded.entity_count,
                error_text = excluded.error_text,
                extracted_at = excluded.extracted_at
            """,
            (
                result.raw_event_id,
                result.status,
                self.model,
                len(result.entities),
                (result.error_text or "")[:500] or None,
                now,
            ),
        )

    def _pending(
        self,
        limit: int,
        since_hours: int | None,
        min_score: float | None,
        genre: str | None,
    ) -> list[sqlite3.Row]:
        clauses = [
            "NOT EXISTS(SELECT 1 FROM entity_extraction_state s "
            "WHERE s.raw_event_id = r.id AND s.status IN ('ok', 'empty'))",
            "(NULLIF(TRIM(np.normalized_text_hash), '') IS NULL OR NOT EXISTS("
            "SELECT 1 FROM normalized_posts prior_np "
            "JOIN entity_extraction_state prior_s "
            "ON prior_s.raw_event_id = prior_np.raw_event_id "
            "AND prior_s.status IN ('ok', 'empty') "
            "WHERE prior_np.normalized_text_hash = np.normalized_text_hash))",
            "np.canonical_text IS NOT NULL",
            "TRIM(np.canonical_text) <> ''",
        ]
        params: list[Any] = []
        if since_hours:
            cutoff = (datetime.now(timezone.utc) - timedelta(hours=since_hours)).isoformat(
                timespec="seconds"
            )
            clauses.append("r.created_at >= ?")
            params.append(cutoff)
        if min_score is not None:
            clauses.append("fs.score >= ?")
            params.append(min_score)
        if genre:
            clauses.append("json_extract(fs.evidence_json, '$.content_genre') = ?")
            params.append(genre)
        params.append(max(1, limit))
        sql = f"""
            SELECT r.id AS raw_event_id, r.author_username, np.canonical_text,
                   np.normalized_text_hash,
                   ce.content_resolution_json, ce.video_meta_json
            FROM raw_events r
            JOIN normalized_posts np ON np.raw_event_id = r.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = r.id
            LEFT JOIN fact_signals fs ON fs.raw_event_id = r.id
            WHERE {' AND '.join(clauses)}
            ORDER BY r.created_at DESC
            LIMIT ?
        """
        rows = list(self.conn.execute(sql, params))
        # Deduplicate one batch by normalized content before paying for an LLM call.
        seen_hashes: set[str] = set()
        unique_rows: list[sqlite3.Row] = []
        for row in rows:
            text_hash = str(row["normalized_text_hash"] or "").strip()
            if text_hash and text_hash in seen_hashes:
                continue
            if text_hash:
                seen_hashes.add(text_hash)
            unique_rows.append(row)
        return unique_rows

    @staticmethod
    def _row_text(row: sqlite3.Row) -> str:
        base = str(row["canonical_text"] or "")
        for column in ("content_resolution_json", "video_meta_json"):
            raw = row[column] if column in row.keys() else None
            if not raw:
                continue
            try:
                payload = json.loads(str(raw))
            except (TypeError, ValueError):
                continue
            extra = _longform_text(payload)
            if extra and len(extra) > len(base):
                base = extra
        return base


def _longform_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    resolved = payload.get("text")
    if isinstance(resolved, str) and resolved.strip():
        return resolved
    marker = payload.get("_longform")
    if isinstance(marker, dict):
        for key in ("text", "content", "body"):
            value = marker.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def default_workers() -> int:
    return max(1, min(8, int(os.getenv("FINAGENT_ENTITY_WORKERS", "4"))))
