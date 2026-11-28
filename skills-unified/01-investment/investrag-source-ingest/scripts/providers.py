from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from urllib.parse import urlparse
import re
import shutil


@dataclass(frozen=True)
class ProviderDefinition:
    id: str
    domains: tuple[str, ...] = ()
    local_suffixes: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class RequirementSet:
    skills: tuple[str, ...] = ()
    clis: tuple[str, ...] = ()
    env_vars: tuple[str, ...] = ()


@dataclass(frozen=True)
class AvailabilityRule:
    enabled: tuple[RequirementSet, ...] = ()
    degraded: tuple[RequirementSet, ...] = ()


PROVIDER_REGISTRY: tuple[ProviderDefinition, ...] = (
    ProviderDefinition("douyin", domains=("douyin.com", "iesdouyin.com", "v.douyin.com"), aliases=("dy",)),
    ProviderDefinition("weixin_article", domains=("mp.weixin.qq.com", "weixin.qq.com"), aliases=("weixin", "wechat")),
    ProviderDefinition("youtube", domains=("youtube.com", "youtu.be"), aliases=("yt",)),
    ProviderDefinition("bilibili", domains=("bilibili.com", "b23.tv")),
    ProviderDefinition("xueqiu_article", domains=("xueqiu.com", "xueqiu.cn"), aliases=("xueqiu",)),
    ProviderDefinition("x_twitter", domains=("x.com", "twitter.com", "t.co"), aliases=("twitter", "x")),
    ProviderDefinition("xiaohongshu", domains=("xiaohongshu.com", "xhslink.com"), aliases=("xhs",)),
    ProviderDefinition("bloomberg", domains=("bloomberg.com",)),
    ProviderDefinition("rss_feed", domains=("rsshub.app", "feedburner.com"), aliases=("rss", "feed")),
    ProviderDefinition("local_image", local_suffixes=(".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".avif")),
    ProviderDefinition("finagent_db", aliases=("finagent", "bird_db")),
    ProviderDefinition("generic_url"),
)

PROVIDER_BY_ID = {provider.id: provider for provider in PROVIDER_REGISTRY}
SOURCE_HINT_ALIASES = {
    alias: provider.id
    for provider in PROVIDER_REGISTRY
    for alias in (provider.id, *provider.aliases)
}

STATUS_ENABLED = "enabled"
STATUS_DEGRADED = "degraded"
STATUS_DISABLED = "disabled"

AVAILABILITY_RULES: dict[str, AvailabilityRule] = {
    "weixin_article": AvailabilityRule(enabled=(RequirementSet(skills=("weixin-article",)),)),
    "xueqiu_article": AvailabilityRule(
        enabled=(RequirementSet(skills=("xueqiu-article-extract",), clis=("mmx",)),),
    ),
    "youtube": AvailabilityRule(
        enabled=(RequirementSet(skills=("youtube-content",)),),
        degraded=(
            RequirementSet(clis=("opencli", "summarize")),
            RequirementSet(clis=("yt-dlp", "ffmpeg", "python3")),
        ),
    ),
    "bilibili": AvailabilityRule(
        enabled=(RequirementSet(clis=("opencli",)),),
        degraded=(RequirementSet(clis=("you-get",)), RequirementSet(clis=("yt-dlp",))),
    ),
    "douyin": AvailabilityRule(
        enabled=(RequirementSet(skills=("douyin-parser",)),),
        degraded=(RequirementSet(clis=("opencli",)),),
    ),
    "x_twitter": AvailabilityRule(
        enabled=(RequirementSet(clis=("bird",)),),
        degraded=(RequirementSet(clis=("opencli",)),),
    ),
    "rss_feed": AvailabilityRule(
        enabled=(
            RequirementSet(clis=("blogwatcher-cli",)),
            RequirementSet(clis=("blogwatcher",)),
        ),
    ),
    "xiaohongshu": AvailabilityRule(enabled=(RequirementSet(clis=("opencli",)),)),
    "bloomberg": AvailabilityRule(
        enabled=(RequirementSet(clis=("opencli",)),),
        degraded=(RequirementSet(clis=("summarize",)),),
    ),
    "local_image": AvailabilityRule(
        enabled=(RequirementSet(clis=("tesseract",)), RequirementSet(clis=("mmx",))),
    ),
    "finagent_db": AvailabilityRule(enabled=(RequirementSet(env_vars=("FINAGENT_DB_PATH",)),)),
    "generic_url": AvailabilityRule(
        enabled=(RequirementSet(clis=("opencli",)),),
        degraded=(RequirementSet(clis=("summarize",)), RequirementSet(skills=("jina-reader",))),
    ),
}

URL_PATTERN = re.compile(r"https?://[^\s<>'\"]+")


def provider_status(provider_id: str) -> str:
    rule = AVAILABILITY_RULES.get(provider_id)
    if rule is None:
        return STATUS_DISABLED
    if _any_requirement_set_met(rule.enabled):
        return STATUS_ENABLED
    if _any_requirement_set_met(rule.degraded):
        return STATUS_DEGRADED
    return STATUS_DISABLED


def provider_status_map() -> dict[str, str]:
    return {provider.id: provider_status(provider.id) for provider in PROVIDER_REGISTRY}


def _any_requirement_set_met(requirement_sets: tuple[RequirementSet, ...]) -> bool:
    return any(_requirement_set_met(requirement_set) for requirement_set in requirement_sets)


def _requirement_set_met(requirement_set: RequirementSet) -> bool:
    return all(_skill_exists(skill) for skill in requirement_set.skills) and all(
        _cli_exists(cli) for cli in requirement_set.clis
    ) and all(_env_var_set(env_var) for env_var in requirement_set.env_vars)


def _skill_exists(skill_name: str) -> bool:
    return any(_skill_path_exists(root, skill_name) for root in _skill_roots())


def _skill_roots() -> tuple[Path, ...]:
    home = Path.home()
    return (home / ".hermes" / "skills", home / ".agents" / "skills")


def _skill_path_exists(root: Path, skill_name: str) -> bool:
    if not root.exists():
        return False
    for candidate in root.rglob(skill_name):
        if candidate.is_dir() and (candidate / "SKILL.md").exists():
            return True
    return False


def _cli_exists(command: str) -> bool:
    return shutil.which(command) is not None


def _env_var_set(env_var: str) -> bool:
    return bool(os.environ.get(env_var))


def resolve_provider(source: str, source_hint: str | None = None) -> ProviderDefinition:
    provider = _resolve_source_hint(source_hint)
    if provider is not None:
        return provider

    provider = _match_local_image(source)
    if provider is not None:
        return provider

    provider = _match_rss_url(source)
    if provider is not None:
        return provider

    provider = _match_url_domain(source)
    if provider is not None:
        return provider

    provider = _match_share_text(source)
    if provider is not None:
        return provider

    return PROVIDER_BY_ID["generic_url"]


def _resolve_source_hint(source_hint: str | None) -> ProviderDefinition | None:
    if not source_hint:
        return None
    hint = source_hint.strip().lower()
    provider_id = SOURCE_HINT_ALIASES.get(hint)
    if provider_id is None:
        return None
    return PROVIDER_BY_ID[provider_id]


def _match_local_image(source: str) -> ProviderDefinition | None:
    if _looks_like_url(source):
        return None
    if source.startswith("file://"):
        path_text = source.removeprefix("file://")
        suffix = Path(path_text).suffix.lower()
        if suffix and suffix in PROVIDER_BY_ID["local_image"].local_suffixes:
            return PROVIDER_BY_ID["local_image"]
        return None
    path = Path(source)
    suffix = path.suffix.lower()
    if not suffix or suffix not in PROVIDER_BY_ID["local_image"].local_suffixes:
        return None
    if path.is_absolute() or path.exists() or _looks_like_relative_path(source):
        return PROVIDER_BY_ID["local_image"]
    return None


def _looks_like_url(source: str) -> bool:
    return source.startswith(("http://", "https://"))


def _looks_like_relative_path(source: str) -> bool:
    if source.startswith(("./", "../")):
        return True
    if "://" in source or any(char.isspace() for char in source):
        return False
    return Path(source).suffix.lower() in PROVIDER_BY_ID["local_image"].local_suffixes


def _match_url_domain(source: str) -> ProviderDefinition | None:
    candidate = _extract_url(source)
    if candidate is None:
        return None
    return _provider_for_domain(candidate)


def _match_rss_url(source: str) -> ProviderDefinition | None:
    candidate = _extract_url(source)
    if candidate is None:
        return None
    parsed = urlparse(candidate)
    path = parsed.path.lower().rstrip("/")
    query = parsed.query.lower()
    if path.endswith("/rss") or path.endswith("/feed") or path.endswith(".rss") or path.endswith(".atom"):
        return PROVIDER_BY_ID["rss_feed"]
    if "format=rss" in query or "output=rss" in query or "feed=rss" in query:
        return PROVIDER_BY_ID["rss_feed"]
    return None


def _match_share_text(source: str) -> ProviderDefinition | None:
    for candidate in _iter_host_candidates(source):
        provider = _provider_for_host(candidate)
        if provider is not None:
            return provider
    return None


HOST_CANDIDATE_PATTERN = re.compile(
    r"(?<![A-Za-z0-9@_-])(?:https?://)?([A-Za-z0-9.-]+\.[A-Za-z]{2,})(?:/[^\s<>'\"]*)?(?![A-Za-z0-9.-])"
)


def _iter_host_candidates(source: str) -> list[str]:
    candidates: list[str] = []
    for match in HOST_CANDIDATE_PATTERN.finditer(source):
        host = match.group(1).lower()
        candidates.append(host)
    return candidates


def _extract_url(source: str) -> str | None:
    if source.startswith(("http://", "https://")):
        return source
    match = URL_PATTERN.search(source)
    if match is None:
        return None
    return match.group(0)


def _provider_for_domain(source: str) -> ProviderDefinition | None:
    parsed = urlparse(source)
    host = parsed.netloc.lower()
    return _provider_for_host(host)


def _provider_for_host(host: str) -> ProviderDefinition | None:
    if host.startswith("www."):
        host = host[4:]
    for provider in PROVIDER_REGISTRY:
        for domain in provider.domains:
            if host == domain or host.endswith(f".{domain}"):
                return provider
    return None
