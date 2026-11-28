from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class ExecutionStep:
    kind: str
    target: str | None = None
    command: tuple[str, ...] = ()
    wrapper: str | None = None
    optional: bool = False
    notes: str | None = None


@dataclass(frozen=True)
class ExecutionPlan:
    provider_id: str
    primary: ExecutionStep
    fallbacks: tuple[ExecutionStep, ...] = field(default_factory=tuple)
    optional_followups: tuple[ExecutionStep, ...] = field(default_factory=tuple)


def skill_step(
    target: str,
    *,
    wrapper: str | None = None,
    optional: bool = False,
    notes: str | None = None,
) -> ExecutionStep:
    return ExecutionStep(
        kind="skill",
        target=target,
        wrapper=wrapper,
        optional=optional,
        notes=notes,
    )


def cli_step(
    *command: str,
    optional: bool = False,
    notes: str | None = None,
) -> ExecutionStep:
    return ExecutionStep(
        kind="cli",
        command=tuple(command),
        optional=optional,
        notes=notes,
    )


def provider_step(provider_id: str, *, optional: bool = False, notes: str | None = None) -> ExecutionStep:
    return ExecutionStep(
        kind="provider",
        target=provider_id,
        optional=optional,
        notes=notes,
    )


def agent_step(
    target: str,
    *,
    wrapper: str | None = None,
    optional: bool = False,
    notes: str | None = None,
) -> ExecutionStep:
    return ExecutionStep(
        kind="agent",
        target=target,
        wrapper=wrapper,
        optional=optional,
        notes=notes,
    )


def build_execution_plan(provider_id: str) -> ExecutionPlan:
    builder = _EXECUTION_PLAN_BUILDERS.get(provider_id)
    if builder is None:
        raise KeyError(f"Unknown provider_id: {provider_id}")
    return builder()


def _plan(
    provider_id: str,
    primary: ExecutionStep,
    *fallbacks: ExecutionStep,
    optional_followups: tuple[ExecutionStep, ...] = (),
) -> ExecutionPlan:
    return ExecutionPlan(
        provider_id=provider_id,
        primary=primary,
        fallbacks=tuple(fallbacks),
        optional_followups=optional_followups,
    )


def _weixin_article_plan() -> ExecutionPlan:
    return _plan(
        "weixin_article",
        skill_step("weixin-article"),
        provider_step("generic_url"),
    )


def _xueqiu_article_plan() -> ExecutionPlan:
    return _plan(
        "xueqiu_article",
        skill_step("xueqiu-article-extract"),
        cli_step("opencli", "xueqiu"),
        provider_step("generic_url"),
    )


def _youtube_plan() -> ExecutionPlan:
    return _plan(
        "youtube",
        skill_step("youtube-content"),
        cli_step("opencli", "youtube", "transcript"),
        skill_step("youtube-asr-local", notes="local yt-dlp + whisper fallback for no-caption videos"),
        cli_step("summarize", "--extract", "--video-mode", "transcript", "--youtube", "yt-dlp", "--timestamps"),
        provider_step("generic_url"),
    )


def _bilibili_plan() -> ExecutionPlan:
    return _plan(
        "bilibili",
        cli_step("opencli", "bilibili"),
        cli_step("you-get", optional=True, notes="preferred download fallback"),
        cli_step("yt-dlp", optional=True, notes="alternate download fallback"),
        provider_step("generic_url"),
    )


def _douyin_plan() -> ExecutionPlan:
    return _plan(
        "douyin",
        skill_step("douyin-parser", wrapper="douyin-skill-execution"),
    )


def _x_twitter_plan() -> ExecutionPlan:
    return _plan(
        "x_twitter",
        cli_step("bird"),
        cli_step("opencli", "twitter"),
        skill_step("jina-reader"),
        cli_step("summarize", "--extract"),
    )


def _xiaohongshu_plan() -> ExecutionPlan:
    return _plan(
        "xiaohongshu",
        cli_step("opencli", "xiaohongshu"),
        provider_step("generic_url"),
    )


def _bloomberg_plan() -> ExecutionPlan:
    return _plan(
        "bloomberg",
        cli_step("opencli", "bloomberg", "news"),
        cli_step("summarize", "--extract"),
    )


def _rss_feed_plan() -> ExecutionPlan:
    return _plan(
        "rss_feed",
        cli_step("blogwatcher-cli"),
        provider_step("generic_url"),
    )


def _local_image_plan() -> ExecutionPlan:
    return _plan(
        "local_image",
        skill_step("ocr-and-documents"),
        optional_followups=(
            cli_step("mmx", optional=True, notes="optional enrichment for image/text extraction"),
        ),
    )


def _finagent_db_plan() -> ExecutionPlan:
    return _plan(
        "finagent_db",
        provider_step("finagent_db"),
    )


def _generic_url_plan() -> ExecutionPlan:
    return _plan(
        "generic_url",
        cli_step("opencli", "web", "read", notes="primary generic extractor — browser-backed markdown export"),
        agent_step("browser", notes="secondary fallback for JS-rendered pages"),
        cli_step("summarize", "--extract", notes="CLI fallback — may fail on JS-rendered pages"),
        skill_step("jina-reader", optional=True, notes="last-resort fallback (requires FIRECRAWL_API_KEY)"),
    )


_EXECUTION_PLAN_BUILDERS: dict[str, Callable[[], ExecutionPlan]] = {
    "weixin_article": _weixin_article_plan,
    "xueqiu_article": _xueqiu_article_plan,
    "youtube": _youtube_plan,
    "bilibili": _bilibili_plan,
    "douyin": _douyin_plan,
    "x_twitter": _x_twitter_plan,
    "xiaohongshu": _xiaohongshu_plan,
    "bloomberg": _bloomberg_plan,
    "rss_feed": _rss_feed_plan,
    "local_image": _local_image_plan,
    "finagent_db": _finagent_db_plan,
    "generic_url": _generic_url_plan,
}
