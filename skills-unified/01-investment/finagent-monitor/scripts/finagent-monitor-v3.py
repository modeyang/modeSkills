#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
V3_DIR = ROOT_DIR / "v3"
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.config import PipelineConfig  # type: ignore[import-not-found]  # noqa: E402
from finagent_monitor_v3.pipeline import FinAgentPipeline  # type: ignore[import-not-found]  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="FinAgent Monitor v3: multi-source + full-content extraction + fact-store pipeline"
    )
    parser.add_argument("--mode", choices=["all", "intraday", "eod", "premarket"], default="all")
    parser.add_argument(
        "--no-report",
        action="store_true",
        help="Ingest and analyze content without generating or advancing report output.",
    )
    parser.add_argument(
        "--sources",
        default="bird",
        help=(
            "Comma-separated sources: bird|x-list,x-search,x-authors,x-timeline,"
            "json-file,news-json,rss-feed"
        ),
    )
    parser.add_argument("--existing-schema", action="store_true", help="Use the existing database schema without migrations")
    parser.add_argument("--list-id", default="2002410599381393796")
    parser.add_argument("--cookie-source", default="chrome")
    parser.add_argument("--auth-token", default=None)
    parser.add_argument("--ct0", default=None)
    parser.add_argument("--fetch-limit", type=int, default=200)
    parser.add_argument(
        "--x-backend",
        default=None,
        choices=["auto", "twittercli", "bird", "opencli", "kaze"],
        help="X fetch backend (default: env FINAGENT_X_BACKEND or auto)",
    )
    parser.add_argument(
        "--x-search-queries",
        default=None,
        help="Comma-separated X search queries for x-search",
    )
    parser.add_argument(
        "--x-priority-authors",
        default=None,
        help="Comma-separated X usernames for x-authors",
    )
    parser.add_argument(
        "--x-timeline",
        default=None,
        help="following|for-you|off (default following when x-timeline enabled)",
    )
    parser.add_argument("--x-search-limit", type=int, default=None)
    parser.add_argument("--x-author-limit", type=int, default=None)
    parser.add_argument("--x-author-sync-lookback-hours", type=int, default=None)
    parser.add_argument("--x-author-sync-max-pages", type=int, default=None)
    parser.add_argument("--x-timeline-limit", type=int, default=None)
    parser.add_argument("--enable-longform", action="store_true", default=True)
    parser.add_argument("--disable-longform", action="store_true")
    parser.add_argument("--longform-timeout-sec", type=float, default=45.0)
    parser.add_argument("--longform-max-per-run", type=int, default=30)
    parser.add_argument("--enable-link-fetch", action="store_true", default=True)
    parser.add_argument("--disable-link-fetch", action="store_true")
    parser.add_argument("--enable-image-ocr", action="store_true", default=True)
    parser.add_argument("--disable-image-ocr", action="store_true")
    parser.add_argument("--enable-video-asr", action="store_true")
    parser.add_argument("--disable-video-asr", action="store_true")
    parser.add_argument("--max-enrich-links", type=int, default=2)
    parser.add_argument("--max-ocr-images", type=int, default=1)
    parser.add_argument("--max-videos", type=int, default=1)
    parser.add_argument(
        "--ocr-langs",
        default=None,
        help="Tesseract language expression (default: FINAGENT_OCR_LANGS or chi_sim+eng)",
    )
    parser.add_argument("--enrich-timeout-sec", type=float, default=6.0)
    parser.add_argument("--asr-timeout-sec", type=float, default=90.0)
    parser.add_argument("--asr-command", default=None, help="ASR command template, e.g. 'my_asr {audio_path}'")
    parser.add_argument("--portfolio-path", type=Path, default=None)
    parser.add_argument("--enable-feedback-calibration", action="store_true", default=None)
    parser.add_argument("--disable-feedback-calibration", action="store_true")
    parser.add_argument("--feedback-window-days", type=int, default=None)
    parser.add_argument("--feedback-weights-path", type=Path, default=None)
    parser.add_argument("--enable-entity-extraction", action="store_true", default=None)
    parser.add_argument("--disable-entity-extraction", action="store_true")
    parser.add_argument("--entity-extraction-limit", type=int, default=None)
    parser.add_argument("--entity-extraction-since-hours", type=int, default=None)
    parser.add_argument("--entity-extraction-workers", type=int, default=None)
    parser.add_argument(
        "--entity-extraction-genre",
        choices=["flash", "news", "essay"],
        default=None,
    )
    parser.add_argument("--json-input", type=Path, help="Input JSON file for json-file adapter")
    parser.add_argument("--news-json-input", type=Path, help="Input JSON file for news-json adapter")
    parser.add_argument("--rss-feed-url", default=None, help="RSS/Atom feed URL for rss-feed adapter")
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="SQLite fact-store path (default: FINAGENT_DB_PATH or ~/.finagent/finagent_monitor_v3.db)",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=None,
        help="Report directory (default: FINAGENT_REPORT_DIR or ~/.finagent/reports)",
    )
    parser.add_argument("--min-signal-score", type=float, default=60.0)
    parser.add_argument("--packet-min-score", type=float, default=70.0)
    parser.add_argument("--packet-min-confidence", type=float, default=0.65)
    parser.add_argument("--packet-min-completeness", type=float, default=60.0)
    parser.add_argument("--enable-author-sync", action="store_true", default=None)
    parser.add_argument("--author-sync-limit", type=int, default=None)
    parser.add_argument("--author-sync-fetch-limit", type=int, default=None)
    parser.add_argument("--author-sync-max-pages", type=int, default=None)
    parser.add_argument("--author-sync-delay-ms", type=int, default=None)
    parser.add_argument("--intraday-hours", type=int, default=2)
    parser.add_argument("--eod-hours", type=int, default=24)
    parser.add_argument("--premarket-hours", type=int, default=12)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    enable_link_fetch = args.enable_link_fetch and not args.disable_link_fetch
    enable_image_ocr = args.enable_image_ocr and not args.disable_image_ocr
    enable_video_asr = args.enable_video_asr and not args.disable_video_asr
    enable_longform = args.enable_longform and not args.disable_longform

    # Start from env defaults, then overlay CLI
    env_config = PipelineConfig.from_env()
    enable_feedback_calibration = (
        args.enable_feedback_calibration
        if args.enable_feedback_calibration is not None
        else env_config.enable_feedback_calibration
    ) and not args.disable_feedback_calibration
    enable_entity_extraction = (
        args.enable_entity_extraction
        if args.enable_entity_extraction is not None
        else env_config.enable_entity_extraction
    ) and not args.disable_entity_extraction
    x_search_queries = env_config.x_search_queries
    if args.x_search_queries:
        x_search_queries = tuple(s.strip() for s in args.x_search_queries.split(",") if s.strip())
    x_priority_authors = env_config.x_priority_authors
    if args.x_priority_authors:
        x_priority_authors = tuple(
            s.strip().lstrip("@") for s in args.x_priority_authors.split(",") if s.strip()
        )

    config = PipelineConfig(
        db_path=args.db_path if args.db_path is not None else env_config.db_path,
        report_dir=args.report_dir if args.report_dir is not None else env_config.report_dir,
        list_id=args.list_id,
        cookie_source=args.cookie_source,
        auth_token=args.auth_token,
        ct0=args.ct0,
        fetch_limit=args.fetch_limit,
        enable_link_fetch=enable_link_fetch,
        enable_image_ocr=enable_image_ocr,
        enable_video_asr=enable_video_asr,
        max_enrich_links_per_post=args.max_enrich_links,
        max_ocr_images_per_post=args.max_ocr_images,
        max_videos_per_post=args.max_videos,
        ocr_languages=args.ocr_langs or env_config.ocr_languages,
        enrich_timeout_sec=args.enrich_timeout_sec,
        asr_timeout_sec=args.asr_timeout_sec,
        asr_command=args.asr_command,
        portfolio_path=args.portfolio_path if args.portfolio_path is not None else env_config.portfolio_path,
        enable_feedback_calibration=enable_feedback_calibration,
        feedback_window_days=(
            args.feedback_window_days
            if args.feedback_window_days is not None
            else env_config.feedback_window_days
        ),
        feedback_weights_path=(
            args.feedback_weights_path
            if args.feedback_weights_path is not None
            else env_config.feedback_weights_path
        ),
        source_names=tuple(s.strip() for s in args.sources.split(",") if s.strip()),
        json_input=args.json_input,
        news_json_input=args.news_json_input,
        rss_feeds=((str(args.rss_feed_url).strip(),) if args.rss_feed_url else ()),
        min_signal_score=args.min_signal_score,
        packet_min_score=args.packet_min_score,
        packet_min_confidence=args.packet_min_confidence,
        packet_min_completeness=args.packet_min_completeness,
        enable_author_sync=(
            args.enable_author_sync if args.enable_author_sync is not None else env_config.enable_author_sync
        ),
        author_sync_limit=(
            args.author_sync_limit if args.author_sync_limit is not None else env_config.author_sync_limit
        ),
        author_sync_fetch_limit=(
            args.author_sync_fetch_limit
            if args.author_sync_fetch_limit is not None
            else env_config.author_sync_fetch_limit
        ),
        author_sync_max_pages=(
            args.author_sync_max_pages
            if args.author_sync_max_pages is not None
            else env_config.author_sync_max_pages
        ),
        author_sync_delay_ms=(
            args.author_sync_delay_ms
            if args.author_sync_delay_ms is not None
            else env_config.author_sync_delay_ms
        ),
        intraday_hours=args.intraday_hours,
        eod_hours=args.eod_hours,
        premarket_hours=args.premarket_hours,
        x_backend=args.x_backend or env_config.x_backend,
        x_search_queries=x_search_queries,
        x_priority_authors=x_priority_authors,
        x_timeline=args.x_timeline or env_config.x_timeline,
        x_search_limit=args.x_search_limit if args.x_search_limit is not None else env_config.x_search_limit,
        x_author_limit=args.x_author_limit if args.x_author_limit is not None else env_config.x_author_limit,
        x_author_sync_lookback_hours=(
            args.x_author_sync_lookback_hours
            if args.x_author_sync_lookback_hours is not None
            else env_config.x_author_sync_lookback_hours
        ),
        x_author_sync_max_pages=(
            args.x_author_sync_max_pages
            if args.x_author_sync_max_pages is not None
            else env_config.x_author_sync_max_pages
        ),
        x_timeline_limit=args.x_timeline_limit if args.x_timeline_limit is not None else env_config.x_timeline_limit,
        enable_longform=enable_longform,
        longform_timeout_sec=args.longform_timeout_sec,
        longform_max_per_run=args.longform_max_per_run,
        x_cross_channel_dedup=env_config.x_cross_channel_dedup,
        enable_entity_extraction=enable_entity_extraction,
        entity_extraction_limit=(
            args.entity_extraction_limit
            if args.entity_extraction_limit is not None
            else env_config.entity_extraction_limit
        ),
        entity_extraction_since_hours=(
            args.entity_extraction_since_hours
            if args.entity_extraction_since_hours is not None
            else env_config.entity_extraction_since_hours
        ),
        entity_extraction_workers=(
            args.entity_extraction_workers
            if args.entity_extraction_workers is not None
            else env_config.entity_extraction_workers
        ),
        entity_extraction_genre=(
            args.entity_extraction_genre
            if args.entity_extraction_genre is not None
            else env_config.entity_extraction_genre
        ),
    )

    if args.existing_schema and not config.db_path.is_file():
        print("❌ Existing database is required", file=sys.stderr)
        return 1
    pipeline = FinAgentPipeline(config, initialize_schema=not args.existing_schema)
    try:
        result = pipeline.run(mode=args.mode, generate_reports=not args.no_report)
    finally:
        pipeline.close()

    has_failure = any(r.get("status") != "success" for r in result.latest_run_summaries)

    print("❌ FinAgent v3 run failed" if has_failure else "✅ FinAgent v3 run completed")
    for report in result.reports:
        print(f"- report: {report}")
    if not result.reports and not has_failure and not args.no_report and args.mode == "intraday":
        print("- report: no new or updated intraday events")

    print("\nCurrent run summaries:")
    for run in result.latest_run_summaries:
        base = (
            f"- #{run['run_id']} source={run['source']} status={run['status']} "
            f"fetched={run['fetched_count']} inserted={run['inserted_raw_count']} "
            f"signals={run['signal_count']}"
        )
        if run.get("error_text"):
            base += f" error={run['error_text']}"
        print(base)

    print("\nRecent runs:")
    for run in result.runs[:5]:
        print(
            f"- #{run['id']} source={run['source']} status={run['status']} "
            f"fetched={run['fetched_count']} inserted={run['inserted_raw_count']} "
            f"signals={run['signal_count']}"
        )

    return 1 if has_failure else 0


if __name__ == "__main__":
    raise SystemExit(main())
