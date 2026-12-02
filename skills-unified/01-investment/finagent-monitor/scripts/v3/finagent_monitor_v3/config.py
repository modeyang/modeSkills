from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_DIR = Path.home() / ".finagent"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "finagent_monitor_v3.db"
DEFAULT_WORKFLOW_DB_PATH = DEFAULT_DATA_DIR / "finagent_research_workflow.db"
DEFAULT_REPORT_DIR = DEFAULT_DATA_DIR / "reports"
DEFAULT_LOG_DIR = DEFAULT_DATA_DIR / "logs"
DEFAULT_ARCHIVE_DIR = DEFAULT_DATA_DIR / "archives"
DEFAULT_EXPORT_DIR = DEFAULT_DATA_DIR / "exports"
SAMPLE_PORTFOLIO_PATH = Path(__file__).resolve().parents[1] / "data" / "portfolio.sample.json"
USER_PORTFOLIO_PATH = DEFAULT_DATA_DIR / "portfolio.json"
DEFAULT_PORTFOLIO_PATH = USER_PORTFOLIO_PATH if USER_PORTFOLIO_PATH.is_file() else SAMPLE_PORTFOLIO_PATH
DEFAULT_FEEDBACK_WEIGHTS_PATH = DEFAULT_DATA_DIR / "feedback_weights.json"


def ensure_private_data_dir() -> None:
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    DEFAULT_DATA_DIR.chmod(0o700)


@dataclass(slots=True)
class PipelineConfig:
    db_path: Path = DEFAULT_DB_PATH
    report_dir: Path = DEFAULT_REPORT_DIR
    list_id: str = "2002410599381393796"
    cookie_source: str = "chrome"
    auth_token: str | None = None
    ct0: str | None = None
    fetch_limit: int = 200
    enable_link_fetch: bool = True
    enable_image_ocr: bool = True
    enable_video_asr: bool = False
    max_enrich_links_per_post: int = 2
    max_ocr_images_per_post: int = 1
    max_videos_per_post: int = 1
    ocr_languages: str = "chi_sim+eng"
    enrich_timeout_sec: float = 6.0
    asr_timeout_sec: float = 90.0
    asr_command: str | None = None
    portfolio_path: Path | None = DEFAULT_PORTFOLIO_PATH
    enable_feedback_calibration: bool = True
    feedback_window_days: int = 30
    feedback_weights_path: Path = DEFAULT_FEEDBACK_WEIGHTS_PATH
    persist_feedback_weights: bool = True
    source_names: tuple[str, ...] = ("bird",)
    json_input: Path | None = None
    news_json_input: Path | None = None
    rss_feed_url: str | None = None
    rss_feeds: tuple[str, ...] = ()
    rss_timeout_sec: float = 8.0
    min_signal_score: float = 60.0
    packet_min_score: float = 60.0
    packet_min_confidence: float = 0.65
    packet_min_completeness: float = 60.0
    enable_author_sync: bool = False
    author_sync_limit: int = 30
    author_sync_fetch_limit: int = 100
    author_sync_max_pages: int = 3
    author_sync_delay_ms: int = 1000
    intraday_hours: int = 2
    eod_hours: int = 24
    premarket_hours: int = 12
    scoring_mode: str = "objective"
    # X multi-channel + longform
    x_backend: str = "auto"
    x_search_queries: tuple[str, ...] = ()
    x_priority_authors: tuple[str, ...] = ()
    x_timeline: str = "following"
    x_search_limit: int = 30
    x_author_limit: int = 100
    x_author_sync_lookback_hours: int = 72
    x_author_sync_max_pages: int = 3
    x_timeline_limit: int = 50
    enable_longform: bool = True
    longform_timeout_sec: float = 45.0
    longform_max_per_run: int = 30
    x_cross_channel_dedup: bool = True
    enable_entity_extraction: bool = False
    entity_extraction_limit: int = 50
    entity_extraction_since_hours: int = 24
    entity_extraction_workers: int = 4
    entity_extraction_genre: str | None = None

    @classmethod
    def from_env(cls) -> PipelineConfig:
        db_path = Path(os.getenv("FINAGENT_DB_PATH", str(DEFAULT_DB_PATH))).expanduser()
        report_dir = Path(
            os.getenv("FINAGENT_REPORT_DIR", os.getenv("FINAGENT_REPORTS_DIR", str(DEFAULT_REPORT_DIR)))
        ).expanduser()
        list_id = os.getenv("FINAGENT_LIST_ID", "2002410599381393796")
        cookie_source = os.getenv("FINAGENT_COOKIE_SOURCE", "chrome")
        auth_token = os.getenv("FINAGENT_AUTH_TOKEN", "").strip() or None
        ct0 = os.getenv("FINAGENT_CT0", "").strip() or None
        fetch_limit = int(os.getenv("FINAGENT_FETCH_LIMIT", "200"))
        enable_link_fetch = os.getenv("FINAGENT_ENABLE_LINK_FETCH", "true").lower() in {"1", "true", "yes"}
        enable_image_ocr = os.getenv("FINAGENT_ENABLE_IMAGE_OCR", "true").lower() in {"1", "true", "yes"}
        enable_video_asr = os.getenv("FINAGENT_ENABLE_VIDEO_ASR", "false").lower() in {"1", "true", "yes"}
        max_enrich_links_per_post = int(os.getenv("FINAGENT_MAX_ENRICH_LINKS", "2"))
        max_ocr_images_per_post = int(os.getenv("FINAGENT_MAX_OCR_IMAGES", "1"))
        max_videos_per_post = int(os.getenv("FINAGENT_MAX_VIDEOS", "1"))
        ocr_languages = os.getenv("FINAGENT_OCR_LANGS", "chi_sim+eng").strip() or "chi_sim+eng"
        enrich_timeout_sec = float(os.getenv("FINAGENT_ENRICH_TIMEOUT_SEC", "6"))
        asr_timeout_sec = float(os.getenv("FINAGENT_ASR_TIMEOUT_SEC", "90"))
        asr_command = os.getenv("FINAGENT_ASR_COMMAND", "").strip() or None
        portfolio_path_env = os.getenv("FINAGENT_PORTFOLIO_PATH", str(DEFAULT_PORTFOLIO_PATH)).strip()
        portfolio_path = Path(portfolio_path_env).expanduser() if portfolio_path_env else None
        enable_feedback_calibration = (
            os.getenv("FINAGENT_ENABLE_FEEDBACK_CALIBRATION", "true").lower() in {"1", "true", "yes"}
        )
        feedback_window_days = int(os.getenv("FINAGENT_FEEDBACK_WINDOW_DAYS", "30"))
        feedback_weights_path = Path(
            os.getenv("FINAGENT_FEEDBACK_WEIGHTS_PATH", str(DEFAULT_FEEDBACK_WEIGHTS_PATH))
        ).expanduser()
        persist_feedback_weights = (
            os.getenv("FINAGENT_PERSIST_FEEDBACK_WEIGHTS", "true").lower() in {"1", "true", "yes"}
        )
        source_names = tuple(
            s.strip() for s in os.getenv("FINAGENT_SOURCES", "bird").split(",") if s.strip()
        )
        json_input_env = os.getenv("FINAGENT_JSON_INPUT", "").strip()
        json_input = Path(json_input_env).expanduser() if json_input_env else None
        news_json_input_env = os.getenv("FINAGENT_NEWS_JSON_INPUT", "").strip()
        news_json_input = Path(news_json_input_env).expanduser() if news_json_input_env else None
        rss_feeds_env = os.getenv("FINAGENT_RSS_FEEDS", "").strip()
        rss_feeds: tuple[str, ...]
        if rss_feeds_env:
            rss_feeds = tuple(s.strip() for s in rss_feeds_env.split(",") if s.strip())
        else:
            legacy_feed = os.getenv("FINAGENT_RSS_FEED_URL", "").strip()
            rss_feeds = (legacy_feed,) if legacy_feed else ()
        rss_timeout_sec = float(os.getenv("FINAGENT_RSS_TIMEOUT_SEC", "8"))
        scoring_mode = os.getenv("FINAGENT_SCORING_MODE", "objective").strip().lower() or "objective"
        if scoring_mode not in {"objective", "legacy"}:
            scoring_mode = "objective"

        x_backend = os.getenv("FINAGENT_X_BACKEND", "auto").strip().lower() or "auto"
        if x_backend not in {"auto", "twittercli", "bird", "opencli", "kaze"}:
            x_backend = "auto"
        x_search_queries = tuple(
            s.strip() for s in os.getenv("FINAGENT_X_SEARCH_QUERIES", "").split(",") if s.strip()
        )
        x_priority_authors = tuple(
            s.strip().lstrip("@")
            for s in os.getenv("FINAGENT_X_PRIORITY_AUTHORS", "").split(",")
            if s.strip()
        )
        x_timeline = os.getenv("FINAGENT_X_TIMELINE", "following").strip().lower() or "following"
        enable_longform = os.getenv("FINAGENT_ENABLE_LONGFORM", "true").lower() in {"1", "true", "yes"}
        x_cross_channel_dedup = os.getenv("FINAGENT_X_CROSS_CHANNEL_DEDUP", "true").lower() in {
            "1",
            "true",
            "yes",
        }
        enable_entity_extraction = os.getenv("FINAGENT_ENABLE_ENTITY_EXTRACTION", "false").lower() in {
            "1", "true", "yes",
        }
        entity_extraction_genre = os.getenv("FINAGENT_ENTITY_GENRE", "").strip().lower() or None
        if entity_extraction_genre not in {None, "flash", "news", "essay"}:
            entity_extraction_genre = None

        return cls(
            db_path=db_path,
            report_dir=report_dir,
            list_id=list_id,
            cookie_source=cookie_source,
            auth_token=auth_token,
            ct0=ct0,
            fetch_limit=fetch_limit,
            enable_link_fetch=enable_link_fetch,
            enable_image_ocr=enable_image_ocr,
            enable_video_asr=enable_video_asr,
            max_enrich_links_per_post=max_enrich_links_per_post,
            max_ocr_images_per_post=max_ocr_images_per_post,
            max_videos_per_post=max_videos_per_post,
            ocr_languages=ocr_languages,
            enrich_timeout_sec=enrich_timeout_sec,
            asr_timeout_sec=asr_timeout_sec,
            asr_command=asr_command,
            portfolio_path=portfolio_path,
            enable_feedback_calibration=enable_feedback_calibration,
            feedback_window_days=feedback_window_days,
            feedback_weights_path=feedback_weights_path,
            persist_feedback_weights=persist_feedback_weights,
            source_names=source_names or ("bird",),
            json_input=json_input,
            news_json_input=news_json_input,
            rss_feed_url=(rss_feeds[0] if rss_feeds else None),
            rss_feeds=rss_feeds,
            rss_timeout_sec=rss_timeout_sec,
            min_signal_score=float(os.getenv("FINAGENT_MIN_SIGNAL_SCORE", "60")),
            packet_min_score=float(os.getenv("FINAGENT_PACKET_MIN_SCORE", "70")),
            packet_min_confidence=float(os.getenv("FINAGENT_PACKET_MIN_CONFIDENCE", "0.65")),
            packet_min_completeness=float(os.getenv("FINAGENT_PACKET_MIN_COMPLETENESS", "60")),
            enable_author_sync=(
                os.getenv("FINAGENT_ENABLE_AUTHOR_SYNC", "false").lower() in {"1", "true", "yes"}
            ),
            author_sync_limit=int(os.getenv("FINAGENT_AUTHOR_SYNC_LIMIT", "30")),
            author_sync_fetch_limit=int(os.getenv("FINAGENT_AUTHOR_SYNC_FETCH_LIMIT", "100")),
            author_sync_max_pages=int(os.getenv("FINAGENT_AUTHOR_SYNC_MAX_PAGES", "3")),
            author_sync_delay_ms=int(os.getenv("FINAGENT_AUTHOR_SYNC_DELAY_MS", "1000")),
            intraday_hours=int(os.getenv("FINAGENT_INTRADAY_HOURS", "2")),
            eod_hours=int(os.getenv("FINAGENT_EOD_HOURS", "24")),
            premarket_hours=int(os.getenv("FINAGENT_PREMARKET_HOURS", "12")),
            scoring_mode=scoring_mode,
            x_backend=x_backend,
            x_search_queries=x_search_queries,
            x_priority_authors=x_priority_authors,
            x_timeline=x_timeline,
            x_search_limit=int(os.getenv("FINAGENT_X_SEARCH_LIMIT", "30")),
            x_author_limit=int(os.getenv("FINAGENT_X_AUTHOR_LIMIT", "100")),
            x_author_sync_lookback_hours=int(
                os.getenv("FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS", "72")
            ),
            x_author_sync_max_pages=int(os.getenv("FINAGENT_X_AUTHOR_SYNC_MAX_PAGES", "3")),
            x_timeline_limit=int(os.getenv("FINAGENT_X_TIMELINE_LIMIT", "50")),
            enable_longform=enable_longform,
            longform_timeout_sec=float(os.getenv("FINAGENT_LONGFORM_TIMEOUT_SEC", "45")),
            longform_max_per_run=int(os.getenv("FINAGENT_LONGFORM_MAX_PER_RUN", "30")),
            x_cross_channel_dedup=x_cross_channel_dedup,
            enable_entity_extraction=enable_entity_extraction,
            entity_extraction_limit=int(os.getenv("FINAGENT_ENTITY_LIMIT", "50")),
            entity_extraction_since_hours=int(os.getenv("FINAGENT_ENTITY_SINCE_HOURS", "24")),
            entity_extraction_workers=int(os.getenv("FINAGENT_ENTITY_WORKERS", "4")),
            entity_extraction_genre=entity_extraction_genre,
        )

    def ensure_dirs(self) -> None:
        directories = (self.db_path.parent, self.report_dir, self.feedback_weights_path.parent)
        uses_default_root = any(
            path == DEFAULT_DATA_DIR or DEFAULT_DATA_DIR in path.parents for path in directories
        )
        if uses_default_root:
            ensure_private_data_dir()
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if directory == DEFAULT_DATA_DIR or DEFAULT_DATA_DIR in directory.parents:
                directory.chmod(0o700)
