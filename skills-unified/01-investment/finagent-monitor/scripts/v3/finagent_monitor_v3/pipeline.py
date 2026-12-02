from __future__ import annotations

import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .adapters import BirdUserTweetsAdapter, JsonFileAdapter, RssFeedAdapter, build_x_adapters
from .adapters.x_runtime import is_x_source
from .analysis.clustering import EventClusterer
from .analysis.completeness import compute_content_completeness
from .analysis.content_resolution import resolve_content
from .analysis.content_genre import classify_content_genre
from .analysis.content import fallback_content, get_assessment
from .analysis.content_review import review_content
from .analysis.enrichers import ContentEnricher
from .analysis.events import rows_to_event_cards, rows_to_signal_items
from .analysis.entity_extraction import EntityExtractor
from .analysis.extractors import to_normalized_post, to_source_post
from .analysis.longform import apply_longform_to_post, enrich_longform
from .analysis.packets import build_analysis_packet, should_queue_packet
from .analysis.portfolio import load_portfolio
from .analysis.scoring import make_fact_signal
from .config import PipelineConfig
from .analysis.llm_client import LLMConfig
from .feedback.service import build_feedback_weights, load_feedback_weights, save_feedback_weights
from .models import IngestionStats
from .output.reports import render_eod, render_intraday, render_premarket
from .storage import Repository
from .utils import backend_health
from .utils.text import short_text
from .utils.time import utc_now_iso


def _score_band(score: float) -> int:
    if score >= 90:
        return 3
    if score >= 75:
        return 2
    if score >= 60:
        return 1
    return 0


@dataclass(slots=True)
class PipelineResult:
    reports: list[Path]
    runs: list[dict[str, Any]]
    latest_run_summaries: list[dict[str, Any]]


class FinAgentPipeline:
    def __init__(self, config: PipelineConfig, *, initialize_schema: bool = True):
        self.config = config
        self.config.ensure_dirs()
        self.repo = Repository(config.db_path)
        if initialize_schema:
            self.repo.init_schema()
        self.enricher = ContentEnricher(
            enable_link_fetch=config.enable_link_fetch,
            enable_image_ocr=config.enable_image_ocr,
            enable_video_asr=config.enable_video_asr,
            max_links_per_post=config.max_enrich_links_per_post,
            max_images_per_post=config.max_ocr_images_per_post,
            max_videos_per_post=config.max_videos_per_post,
            ocr_languages=config.ocr_languages,
            timeout_sec=config.enrich_timeout_sec,
            asr_timeout_sec=config.asr_timeout_sec,
            asr_command=config.asr_command,
        )
        self.clusterer = EventClusterer(repo=self.repo)
        self.portfolio = load_portfolio(config.portfolio_path)
        self.feedback_weights: dict[str, Any] = {
            "global_multiplier": 1.0,
            "author_adjustments": {},
            "theme_adjustments": {},
            "label_bias": {},
        }
        self._longform_count = 0

    def close(self) -> None:
        self.repo.close()

    def _wants_x_sources(self) -> bool:
        return any(
            name.strip().lower() == "bird" or is_x_source(name)
            for name in self.config.source_names
        )

    def _build_adapters(self) -> list[Any]:
        adapters: list[Any] = []
        x_names = {
            "bird",
            "x-list",
            "x_list",
            "x-search",
            "x_search",
            "x-authors",
            "x_authors",
            "x-author",
            "x_author",
            "x-timeline",
            "x_timeline",
        }
        # X multi-channel adapters (list/search/authors/timeline)
        x_requested = [s for s in self.config.source_names if s.strip().lower() in x_names]
        if x_requested:
            adapters.extend(build_x_adapters(self.config))
            # Rotate through locally observed FinAgent List authors in addition
            # to explicit priority accounts.  A bounded cohort per run keeps the
            # per-author recovery sync operationally safe while the 72h overlap
            # heals transient fetch gaps.
            if self.config.enable_author_sync:
                already_configured = {
                    str(getattr(adapter, "sync_username", "") or "").lower()
                    for adapter in adapters
                }
                candidates = self.repo.fetch_recent_authors_for_sync(
                    limit=self.config.author_sync_limit + len(already_configured)
                )
                added = 0
                for username in candidates:
                    if username.lower() in already_configured:
                        continue
                    adapters.append(
                        BirdUserTweetsAdapter(
                            username=username,
                            count=self.config.author_sync_fetch_limit,
                            max_pages=self.config.author_sync_max_pages,
                            sync_lookback_hours=self.config.x_author_sync_lookback_hours,
                            delay_ms=self.config.author_sync_delay_ms,
                            cookie_source=self.config.cookie_source,
                            auth_token=self.config.auth_token,
                            ct0=self.config.ct0,
                        )
                    )
                    added += 1
                    if added >= self.config.author_sync_limit:
                        break

        for source_name in self.config.source_names:
            name = source_name.strip().lower()
            if name in x_names:
                continue
            if name == "json-file":
                if not self.config.json_input:
                    raise ValueError("json-file source requires --json-input")
                adapters.append(JsonFileAdapter(path=self.config.json_input))
            elif name == "news-json":
                if not self.config.news_json_input:
                    raise ValueError("news-json source requires --news-json-input")
                from .adapters.news_json import NewsJsonAdapter

                adapters.append(NewsJsonAdapter(path=self.config.news_json_input))
            elif name == "rss-feed":
                feeds = tuple(x for x in (self.config.rss_feeds or ()) if x)
                if not feeds:
                    raise ValueError("rss-feed source requires --rss-feed-url or FINAGENT_RSS_FEEDS")
                for idx, feed_url in enumerate(feeds, 1):
                    adapters.append(
                        RssFeedAdapter(
                            feed_url=feed_url,
                            timeout_sec=self.config.rss_timeout_sec,
                            name=f"rss-feed-{idx}",
                        )
                    )
            else:
                raise ValueError(f"unsupported source: {source_name}")
        return adapters

    def run(self, mode: str = "all", *, generate_reports: bool = True) -> PipelineResult:
        if self._wants_x_sources():
            backend_health.run_preflight()
        adapters = self._build_adapters()
        latest_run_summaries: list[dict[str, Any]] = []
        self.feedback_weights = self._compute_feedback_weights()
        self._longform_count = 0

        for adapter in adapters:
            latest_run_summaries.append(self._run_single_source(adapter))

        self._run_entity_extraction()
        if generate_reports:
            try:
                review_content(self.repo.conn, limit=5, since_hours=24)
            except (ValueError, OSError, sqlite3.Error) as exc:
                print(f"[WARN] content review unavailable: {type(exc).__name__}", file=sys.stderr)
        reports = self._generate_reports(mode) if generate_reports else []
        runs = self.repo.fetch_last_runs(limit=20)
        return PipelineResult(
            reports=reports,
            runs=runs,
            latest_run_summaries=latest_run_summaries,
        )

    def _run_entity_extraction(self) -> dict[str, Any]:
        """Optionally enrich the fact-store without blocking ingestion."""
        if not self.config.enable_entity_extraction:
            return {"status": "disabled"}

        llm_config = LLMConfig.from_env()
        if not llm_config.enabled:
            return {"status": "skipped", "reason": "llm_not_configured"}

        try:
            extractor = EntityExtractor(self.repo.conn, llm_config)
            stats = extractor.run(
                limit=max(1, self.config.entity_extraction_limit),
                since_hours=self.config.entity_extraction_since_hours or None,
                workers=max(1, self.config.entity_extraction_workers),
                genre=self.config.entity_extraction_genre,
            )
            return {"status": "success", **stats}
        except Exception as exc:  # noqa: BLE001
            # Semantic enrichment is advisory; raw ingestion and deterministic
            # scoring must remain available when the model endpoint is down.
            print(f"[WARN] semantic entity extraction skipped: {exc}", file=sys.stderr)
            return {"status": "error", "error": str(exc)[:500]}

    def _run_single_source(self, adapter: Any) -> dict[str, Any]:
        source_name = adapter.name
        run_id = self.repo.start_run(source_name)
        stats = IngestionStats(
            source=source_name,
            fetched_count=0,
            inserted_raw_count=0,
            normalized_count=0,
            signal_count=0,
            status="success",
        )
        dlq_count = 0
        sync_username = str(getattr(adapter, "sync_username", "") or "").strip()
        sync_lookback_hours = int(
            getattr(adapter, "sync_lookback_hours", self.config.x_author_sync_lookback_hours) or 0
        )

        try:
            if sync_username:
                self.repo.start_author_timeline_sync(sync_username, sync_lookback_hours)
            cursor = self.repo.get_cursor(source_name)
            batch = adapter.fetch(cursor=cursor, limit=self.config.fetch_limit)
            stats.fetched_count = len(batch.posts)

            dlq_count = 0
            for payload in batch.posts:
                post_t0 = time.monotonic()
                post_source = str(getattr(adapter, "post_source", source_name))
                source_post_id = None
                raw_event_id = None
                try:
                    source_post = to_source_post(post_source, payload)
                    source_post_id = source_post.source_post_id
                    if not source_post_id:
                        continue

                    # Cross-channel dedup for X posts (list/search/authors/timeline)
                    if (
                        self.config.x_cross_channel_dedup
                        and is_x_source(post_source)
                        and self.repo.has_source_post_id(source_post_id, x_family_only=True)
                    ):
                        continue

                    raw_event_id = self.repo.insert_raw_event(source_post, source_cursor=cursor)
                    if raw_event_id is None:
                        continue

                    stats.inserted_raw_count += 1

                    normalized_post = to_normalized_post(raw_event_id, source_post)
                    seen_count = self.repo.get_hash_seen_count(normalized_post.normalized_text_hash)
                    self.repo.insert_normalized_post(normalized_post)
                    stats.normalized_count += 1

                    enrichment = self.enricher.enrich_post(normalized_post)
                    enrichment_payload: dict[str, Any] = {
                        "link_meta": enrichment.link_meta,
                        "image_ocr": enrichment.image_ocr,
                        "video_meta": list(enrichment.video_meta or []),
                        "status": enrichment.status,
                        "error_text": enrichment.error_text,
                    }

                    genre_info = classify_content_genre(
                        normalized_post,
                        payload=payload if isinstance(payload, dict) else {},
                        link_meta=enrichment.link_meta,
                    )
                    enrichment_payload["content_genre"] = genre_info.get("genre")
                    enrichment_payload["genre_info"] = genre_info
                    meta = dict(normalized_post.media_meta or {})
                    meta["content_genre"] = genre_info.get("genre")
                    meta["genre_reasons"] = genre_info.get("reasons") or []
                    normalized_post.media_meta = meta

                    # Essay deep-fetch: suspected longform always expands (capped per run)
                    longform_meta: dict[str, Any] | None = None
                    if (
                        self.config.enable_longform
                        and genre_info.get("should_longform")
                        and self._longform_count < int(self.config.longform_max_per_run or 30)
                    ):
                        longform_meta = enrich_longform(
                            normalized_post,
                            genre_info=genre_info,
                            payload=payload if isinstance(payload, dict) else {},
                            cookie_source=self.config.cookie_source,
                            auth_token=self.config.auth_token,
                            ct0=self.config.ct0,
                            timeout_sec=float(self.config.longform_timeout_sec or 45.0),
                        )
                        self._longform_count += 1
                        enrichment_payload["longform"] = longform_meta
                        # Store longform marker inside video_meta JSON for persistence without schema change
                        enrichment_payload["video_meta"] = list(enrichment_payload.get("video_meta") or [])
                        enrichment_payload["video_meta"].append({"_longform": longform_meta})
                        if longform_meta.get("status") in {"ok", "partial"} and longform_meta.get("body"):
                            normalized_post = apply_longform_to_post(normalized_post, longform_meta)
                        # Reclassify after longform may upgrade body but genre stays essay
                        genre_info = {
                            **genre_info,
                            "genre": "essay",
                            "should_longform": True,
                        }
                        enrichment_payload["content_genre"] = "essay"
                        enrichment_payload["genre_info"] = genre_info

                    # Secondary news upgrade once link meta is available
                    if genre_info.get("genre") == "flash":
                        genre_info = classify_content_genre(
                            normalized_post,
                            payload=payload if isinstance(payload, dict) else {},
                            link_meta=enrichment.link_meta,
                        )
                        enrichment_payload["content_genre"] = genre_info.get("genre")
                        enrichment_payload["genre_info"] = genre_info

                    content_resolution = resolve_content(
                        normalized_post,
                        payload=payload if isinstance(payload, dict) else {},
                        enrichment=enrichment_payload,
                    )
                    enrichment_payload["content_resolution"] = content_resolution

                    self.repo.upsert_content_enrichment(
                        raw_event_id=raw_event_id,
                        link_meta=enrichment.link_meta,
                        image_ocr=enrichment.image_ocr,
                        video_meta=enrichment_payload.get("video_meta") or enrichment.video_meta,
                        status=enrichment.status,
                        error_text=enrichment.error_text,
                        content_resolution=content_resolution,
                    )
                    completeness = compute_content_completeness(
                        normalized_post,
                        enrichment=enrichment_payload,
                    )
                    self.repo.upsert_content_completeness(completeness)

                    author_stats = self.repo.get_author_reliability(
                        source=source_post.source,
                        author_username=source_post.author_username,
                    )
                    event_key = self.clusterer.assign_event_key(normalized_post)
                    signal = make_fact_signal(
                        normalized_post,
                        seen_count_before_insert=seen_count,
                        enrichment=enrichment_payload,
                        event_key_override=event_key,
                        author_reliability=float(author_stats["reliability"]),
                        author_history_count=int(author_stats["post_count"]),
                        portfolio=self.portfolio,
                        link_summary=_best_link_summary(enrichment.link_meta),
                        feedback_weights=self.feedback_weights,
                        author_username=source_post.author_username,
                        scoring_mode=self.config.scoring_mode,
                        content_genre=str(genre_info.get("genre") or "flash"),
                    )
                    self.repo.add_event_membership(
                        event_key=signal.event_key,
                        raw_event_id=raw_event_id,
                        title=short_text(source_post.text, 90) or "Untitled event",
                        created_at=source_post.created_at,
                    )
                    signal_id = self.repo.insert_fact_signal(signal)
                    self.repo.upsert_author_profile(
                        source=source_post.source,
                        author_username=source_post.author_username,
                        author_name=source_post.author_name,
                        score=signal.score,
                        confidence=signal.confidence,
                    )
                    if should_queue_packet(
                        signal,
                        completeness,
                        min_score=self.config.packet_min_score,
                        min_confidence=self.config.packet_min_confidence,
                        min_completeness=self.config.packet_min_completeness,
                    ):
                        packet = build_analysis_packet(
                            source_post=source_post,
                            normalized_post=normalized_post,
                            signal=signal,
                            completeness=completeness,
                            enrichment=enrichment_payload,
                        )
                        self.repo.upsert_analysis_packet(
                            raw_event_id=raw_event_id,
                            signal_id=signal_id,
                            score=signal.score,
                            confidence=signal.confidence,
                            completeness_score=completeness.score,
                            evidence_refs=list(packet.get("evidence_refs") or []),
                            packet=packet,
                            status="queued",
                        )
                    stats.signal_count += 1

                    # Log successful pipeline event
                    duration_ms = int((time.monotonic() - post_t0) * 1000)
                    self.repo.insert_pipeline_event(
                        ts=utc_now_iso(),
                        step="post_process",
                        source=post_source,
                        source_id=source_post_id,
                        rating=_score_to_rating(signal.score),
                        duration_ms=duration_ms,
                        status="success",
                        detail={
                            "raw_event_id": raw_event_id,
                            "signal_id": signal_id,
                            "score": signal.score,
                            "confidence": signal.confidence,
                            "event_key": signal.event_key,
                        },
                    )

                except Exception as exc:  # noqa: BLE001
                    dlq_count += 1
                    duration_ms = int((time.monotonic() - post_t0) * 1000)
                    error_type = type(exc).__name__
                    error_text = str(exc) or error_type

                    # Write to Dead Letter Queue — only if raw_event was
                    # persisted (FK constraint requires valid raw_event_id)
                    if raw_event_id is not None:
                        try:
                            self.repo.insert_dlq(
                                raw_event_id=raw_event_id,
                                source=post_source,
                                source_post_id=source_post_id,
                                step="post_process",
                                error_text=error_text[:2000],
                                error_type=error_type,
                                payload={"source_post_id": source_post_id},
                            )
                        except Exception:  # noqa: BLE001
                            pass  # DLQ write failure must not break the batch

                    # Log failed pipeline event
                    try:
                        self.repo.insert_pipeline_event(
                            ts=utc_now_iso(),
                            step="post_process",
                            source=post_source,
                            source_id=source_post_id,
                            duration_ms=duration_ms,
                            status="failed",
                            detail={
                                "error_type": error_type,
                                "error_text": error_text[:500],
                                "raw_event_id": raw_event_id,
                            },
                        )
                    except Exception:  # noqa: BLE001
                        pass  # observability failure must not break the batch

            # Update stats with DLQ count
            if dlq_count > 0:
                stats.error_text = f"{dlq_count} posts failed → DLQ"

            if batch.next_cursor:
                self.repo.upsert_cursor(source_name, batch.next_cursor)
            if sync_username:
                self.repo.finish_author_timeline_sync(
                    sync_username,
                    recovery_hours=sync_lookback_hours,
                    fetched_count=stats.fetched_count,
                    latest_post_id=batch.next_cursor,
                )

        except Exception as exc:  # noqa: BLE001
            stats.status = "failed"
            stats.error_text = str(exc)
            if sync_username:
                self.repo.finish_author_timeline_sync(
                    sync_username,
                    recovery_hours=sync_lookback_hours,
                    fetched_count=stats.fetched_count,
                    latest_post_id=None,
                    error_text=stats.error_text,
                )
        finally:
            stats.ended_at = utc_now_iso()
            self.repo.finish_run(run_id, stats)

        return {
            "run_id": run_id,
            "source": source_name,
            "status": stats.status,
            "fetched_count": stats.fetched_count,
            "inserted_raw_count": stats.inserted_raw_count,
            "signal_count": stats.signal_count,
            "dlq_count": dlq_count if dlq_count > 0 else 0,
            "error_text": stats.error_text,
        }

    def _generate_reports(self, mode: str) -> list[Path]:
        reports: list[Path] = []

        if mode in {"all", "intraday"}:
            intraday_items, watermark, watermark_signal_id = self._build_intraday_delta()
            if intraday_items:
                report = render_intraday(
                    report_dir=self.config.report_dir,
                    signal_items=intraday_items,
                    min_score=self.config.min_signal_score,
                )
                self.repo.record_report_delivery("intraday", watermark, watermark_signal_id, intraday_items)
                reports.append(report)
            else:
                self.repo.record_report_delivery("intraday", watermark, watermark_signal_id, [])

        if mode in {"all", "eod"}:
            eod_event_rows = self.repo.fetch_event_cards(
                hours=self.config.eod_hours,
                min_score=0,
                limit=60,
            )
            eod_events = rows_to_event_cards(eod_event_rows)
            eod_signal_rows = self.repo.fetch_recent_signals(
                hours=self.config.eod_hours,
                min_score=0,
                limit=300,
            )
            eod_items = self._attach_content(rows_to_signal_items(eod_signal_rows))

            reports.append(
                render_eod(
                    report_dir=self.config.report_dir,
                    event_cards=eod_events,
                    signal_items=eod_items,
                )
            )

        if mode in {"all", "premarket"}:
            premarket_rows = self.repo.fetch_recent_signals(
                hours=self.config.premarket_hours,
                min_score=0,
                limit=120,
            )
            premarket_items = self._attach_content(rows_to_signal_items(premarket_rows))
            reports.append(
                render_premarket(
                    report_dir=self.config.report_dir,
                    signal_items=premarket_items,
                )
            )

        return reports

    def _attach_content(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for item in items:
            raw_id = item.get("raw_event_id")
            cached = get_assessment(self.repo.conn, raw_id, item["text"]) if raw_id is not None else None
            item["content_assessment"] = cached or fallback_content(item["text"])
        return items

    def _build_intraday_delta(self) -> tuple[list[dict[str, Any]], str, int]:
        watermark, watermark_signal_id = self.repo.get_report_watermark("intraday")
        rows = self.repo.fetch_signals_since(
            since=watermark,
            fallback_hours=self.config.intraday_hours,
            after_signal_id=watermark_signal_id,
            min_score=self.config.min_signal_score,
            limit=120,
        )
        items = self._attach_content(rows_to_signal_items(rows))
        groups: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            event_key = str(item.get("event_key") or item.get("source_post_id") or "")
            if not event_key:
                continue
            groups.setdefault(event_key, []).append(item)

        states = self.repo.get_report_event_states("intraday", list(groups))
        output: list[dict[str, Any]] = []
        for event_key, members in groups.items():
            representative = max(
                members,
                key=lambda item: (
                    float(item.get("objective_impact_score", item.get("score", 0.0)) or 0.0),
                    str(item.get("generated_at") or ""),
                ),
            ).copy()
            representative["event_key"] = event_key
            representative["report_event_source_count"] = len(members)
            previous = states.get(event_key)
            if previous is None:
                representative["report_status"] = "新增事件"
                representative["report_update_reason"] = f"新增 {len(members)} 条来源"
            else:
                reasons = [f"新增 {len(members)} 条来源"]
                score = float(representative.get("objective_impact_score", representative.get("score", 0.0)) or 0.0)
                previous_score = float(previous.get("max_score", 0.0) or 0.0)
                if _score_band(score) > _score_band(previous_score):
                    reasons.append(f"客观分 {previous_score:.1f}→{score:.1f}")
                if set(representative.get("impact_sectors") or []) != set(previous.get("impact_sectors") or []):
                    reasons.append("板块映射变化")
                if set(representative.get("impact_tickers") or []) != set(previous.get("impact_tickers") or []):
                    reasons.append("个股映射变化")
                representative["report_status"] = "事件更新"
                representative["report_update_reason"] = "；".join(reasons)
            output.append(representative)

        output.sort(
            key=lambda item: (
                item.get("report_status") != "新增事件",
                -float(item.get("objective_impact_score", item.get("score", 0.0)) or 0.0),
            )
        )
        return output, utc_now_iso(), self.repo.get_latest_fact_signal_id()

    def _compute_feedback_weights(self) -> dict[str, Any]:
        default = {
            "global_multiplier": 1.0,
            "author_adjustments": {},
            "theme_adjustments": {},
            "tag_adjustments": {},
            "label_bias": {},
        }
        if not self.config.enable_feedback_calibration:
            if self.config.feedback_weights_path:
                loaded = load_feedback_weights(self.config.feedback_weights_path)
                if isinstance(loaded, dict):
                    default.update(loaded)
            return default

        try:
            weights = build_feedback_weights(self.config.db_path, days=self.config.feedback_window_days)
            if self.config.feedback_weights_path:
                save_feedback_weights(weights, self.config.feedback_weights_path)
            default.update(weights)
            return default
        except Exception:  # noqa: BLE001
            if self.config.feedback_weights_path:
                loaded = load_feedback_weights(self.config.feedback_weights_path)
                if isinstance(loaded, dict):
                    default.update(loaded)
            return default

def _best_link_summary(link_meta: list[dict[str, Any]]) -> str:
    best = ""
    for item in link_meta:
        if not isinstance(item, dict):
            continue
        if item.get("low_quality_summary"):
            continue

        domain = str(item.get("domain") or "").lower()
        summary = str(item.get("summary") or "").strip()
        excerpt = str(item.get("content_excerpt") or "").strip()

        if summary and not _is_twitter_domain(domain):
            return summary
        if summary and not best:
            best = summary
        if excerpt and not best and not _is_twitter_domain(domain):
            best = excerpt
    return best


def _is_twitter_domain(domain: str) -> bool:
    return domain.endswith("twitter.com") or domain.endswith("x.com") or domain.endswith("t.co")


def _score_to_rating(score: float) -> str:
    """Convert numeric score to letter rating for pipeline event observability."""
    if score >= 90:
        return "S"
    if score >= 80:
        return "A"
    if score >= 70:
        return "A-"
    if score >= 60:
        return "B+"
    if score >= 50:
        return "B"
    if score >= 40:
        return "C"
    return "D"
