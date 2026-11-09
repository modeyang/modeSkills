from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

try:
    from PIL import Image
    import pytesseract
except Exception:  # pragma: no cover - optional runtime dependency
    Image = None
    pytesseract = None

from ..models import NormalizedPost
from ..utils.url import url_domain
from .asr_runner import transcribe_video_file
from .content import classify_purpose


UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
WS_RE = re.compile(r"\s+")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？.!?])\s+")
TWITTER_DOMAINS = ("twitter.com", "x.com", "t.co")
TWITTER_INDICATOR_KEYWORDS = ("twitter.com", "x.com", "t.co", "status", "tweet", "threads.net")
TWITTER_PLACEHOLDER_ARTICLE_LEN = 80
MEDIA_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov", ".webm", ".m3u8")


@dataclass(slots=True)
class EnrichmentResult:
    link_meta: list[dict[str, Any]]
    image_ocr: list[dict[str, Any]]
    video_meta: list[dict[str, Any]]
    status: str
    error_text: str | None = None


class ContentEnricher:
    def __init__(
        self,
        enable_link_fetch: bool = True,
        enable_image_ocr: bool = True,
        enable_video_asr: bool = False,
        max_links_per_post: int = 2,
        max_images_per_post: int = 1,
        max_videos_per_post: int = 1,
        timeout_sec: float = 6.0,
        asr_timeout_sec: float = 90.0,
        asr_command: str | None = None,
        ocr_languages: str = "chi_sim+eng",
    ):
        self.enable_link_fetch = enable_link_fetch
        self.enable_image_ocr = enable_image_ocr
        self.enable_video_asr = enable_video_asr
        self.max_links_per_post = max(0, max_links_per_post)
        self.max_images_per_post = max(0, max_images_per_post)
        self.max_videos_per_post = max(0, max_videos_per_post)
        self.timeout_sec = max(1.0, timeout_sec)
        self.asr_timeout_sec = max(10.0, asr_timeout_sec)
        self.asr_command = asr_command.strip() if asr_command else None
        self.ocr_languages = ocr_languages.strip() or "chi_sim+eng"

    def enrich_post(self, post: NormalizedPost) -> EnrichmentResult:
        errors: list[str] = []

        link_meta: list[dict[str, Any]] = []
        image_ocr: list[dict[str, Any]] = []
        video_meta: list[dict[str, Any]] = []

        for index, url in enumerate(post.links):
            if index >= self.max_links_per_post:
                link_meta.append({"url": url, "domain": url_domain(url), "status": "deferred_budget"})
            elif self.enable_link_fetch and self.max_links_per_post > 0:
                link_meta.append(self._fetch_link_metadata(url, errors))
            else:
                link_meta.append({"url": url, "domain": url_domain(url), "status": "skipped"})

        if self.enable_video_asr and self.max_videos_per_post > 0 and post.video_urls:
            for url in post.video_urls[: self.max_videos_per_post]:
                video_meta.append(self._transcribe_video(url, errors))
        else:
            for url in post.video_urls[: self.max_videos_per_post]:
                video_meta.append(
                    {
                        "url": url,
                        "domain": url_domain(url),
                        "status": "pending",
                        "transcript_status": "pending",
                        "transcript_excerpt": "",
                    }
                )

        for index, image_url in enumerate(post.image_urls):
            if index >= self.max_images_per_post:
                image_ocr.append({"url": image_url, "status": "deferred_budget", "text": ""})
            elif not self.enable_image_ocr or self.max_images_per_post <= 0:
                image_ocr.append({"url": image_url, "status": "skipped", "text": ""})
            elif Image is None or pytesseract is None:
                errors.append("pytesseract_or_pillow_unavailable")
                image_ocr.append({"url": image_url, "status": "unavailable", "reason": "dependency_missing", "text": ""})
            else:
                image_ocr.append(self._ocr_image(image_url, errors))

        if errors and (link_meta or image_ocr or video_meta):
            status = "partial"
        elif errors:
            status = "failed"
        else:
            status = "success"

        return EnrichmentResult(
            link_meta=link_meta,
            image_ocr=image_ocr,
            video_meta=video_meta,
            status=status,
            error_text="; ".join(dict.fromkeys(errors)) if errors else None,
        )

    def _fetch_link_metadata(self, url: str, errors: list[str], depth: int = 0) -> dict[str, Any]:
        base = {"url": url, "domain": url_domain(url)}
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": UA},
                timeout=self.timeout_sec,
                allow_redirects=True,
                stream=False,
            )
            content_type = (resp.headers.get("content-type") or "").lower()
            final_url = resp.url or url
            base["final_url"] = final_url
            base["status_code"] = resp.status_code
            if resp.status_code >= 400:
                base.update({"status": "http_error", "eligible": True})
                errors.append(f"link:http_{resp.status_code}")
                return base

            if _is_non_content_url(final_url):
                base.update({"status": "not_applicable", "eligible": False})
                return base

            if "text/html" not in content_type:
                base["status"] = "non_html"
                return base

            html = resp.text[:500000]
            soup = BeautifulSoup(html, "html.parser")

            title = (soup.title.string or "").strip() if soup.title else ""
            desc = ""
            desc_tag = soup.find("meta", attrs={"name": "description"})
            if desc_tag and isinstance(desc_tag.get("content"), str):
                desc = desc_tag["content"].strip()

            if not desc:
                og_desc = soup.find("meta", attrs={"property": "og:description"})
                if og_desc and isinstance(og_desc.get("content"), str):
                    desc = og_desc["content"].strip()

            article_text = _extract_main_text(soup)
            summary_text = _summarize_text(article_text, max_sentences=3, max_len=320)
            low_quality = _is_low_quality_summary(
                final_url=final_url,
                title=title,
                description=desc,
                summary=summary_text,
                article_text=article_text,
            )
            if low_quality and depth == 0 and _domain_is_twitter(urlparse(final_url).netloc.lower(), final_url):
                external_url = _extract_external_link_from_twitter_page(soup)
                if external_url and external_url != final_url:
                    candidate = self._fetch_link_metadata(external_url, errors, depth=1)
                    if isinstance(candidate, dict):
                        candidate.setdefault("via_url", url)
                        candidate.setdefault("jump_page", final_url)
                        return candidate

            safe_summary = "" if low_quality else summary_text
            content_excerpt = "" if low_quality else _norm_text(article_text, 1200)
            container = soup.find("article") or soup.find("main")
            research_body = ""
            if not low_quality and container is not None and classify_purpose(title + " " + article_text) == "research":
                research_body = container.get_text("\n", strip=True)
            base.update(
                {
                    "status": "ok",
                    "eligible": True,
                    "title": _norm_text(title, 180),
                    "description": _norm_text(desc, 300),
                    "content_excerpt": content_excerpt,
                    "summary": safe_summary,
                    "low_quality_summary": low_quality,
                    "research_body": research_body[:60000],
                    "body_complete": bool(research_body) and len(research_body) <= 60000 and len(resp.text) <= 500000,
                }
            )
            return base

        except Exception as exc:  # noqa: BLE001
            errors.append(f"link:{type(exc).__name__}")
            base.update({"status": "error", "error": str(exc)[:200]})
            return base

    def _ocr_image(self, image_url: str, errors: list[str]) -> dict[str, Any]:
        base = {"url": image_url, "domain": url_domain(image_url)}
        try:
            resp = requests.get(image_url, headers={"User-Agent": UA}, timeout=self.timeout_sec)
            if resp.status_code >= 400:
                base.update({"status": "http_error", "status_code": resp.status_code, "text": ""})
                return base

            img = Image.open(BytesIO(resp.content))
            text = pytesseract.image_to_string(img, lang=self.ocr_languages)
            cleaned = _norm_text(text, 800)
            base.update(
                {
                    "status": "ok",
                    "text": cleaned,
                    "char_count": len(cleaned),
                }
            )
            return base
        except Exception as exc:  # noqa: BLE001
            errors.append(f"ocr:{type(exc).__name__}")
            base.update({"status": "error", "error": str(exc)[:200], "text": ""})
            return base

    def _transcribe_video(self, video_url: str, errors: list[str]) -> dict[str, Any]:
        base = {"url": video_url, "domain": url_domain(video_url)}
        ffmpeg_path = shutil.which("ffmpeg")
        if ffmpeg_path is None:
            errors.append("ffmpeg_not_found")
            base.update({"status": "unavailable", "transcript_status": "ffmpeg_not_found", "transcript_excerpt": ""})
            return base

        if not self.asr_command:
            base.update({"status": "pending", "transcript_status": "asr_command_missing", "transcript_excerpt": ""})
            return base

        tmp_video: Path | None = None
        try:
            suffix = _guess_video_suffix(video_url)
            with tempfile.NamedTemporaryFile(prefix="finagent_video_", suffix=suffix, delete=False) as vf:
                tmp_video = Path(vf.name)

            vresp = requests.get(video_url, headers={"User-Agent": UA}, timeout=self.timeout_sec)
            if vresp.status_code >= 400:
                base.update({"status": "http_error", "status_code": vresp.status_code, "transcript_excerpt": ""})
                return base
            tmp_video.write_bytes(vresp.content)

            result = transcribe_video_file(
                video_path=str(tmp_video),
                command_template=self.asr_command,
                timeout_sec=self.asr_timeout_sec,
            )
            status = str(result.get("status") or "")
            transcript_status = str(result.get("transcript_status") or "")
            if status == "error":
                errors.append(f"asr:{transcript_status or 'failed'}")
            base.update(
                {
                    "status": status or "error",
                    "transcript_status": transcript_status or "unknown",
                    "transcript_excerpt": str(result.get("transcript_excerpt") or "")[:280],
                    "error": str(result.get("error") or "")[:200],
                }
            )
            return base

        except Exception as exc:  # noqa: BLE001
            errors.append(f"asr:{type(exc).__name__}")
            base.update({"status": "error", "transcript_status": "exception", "error": str(exc)[:200], "transcript_excerpt": ""})
            return base
        finally:
            for p in (tmp_video,):
                if p and p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass


def _extract_main_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "header", "footer", "nav", "form", "aside"]):
        tag.decompose()

    container = soup.find("article") or soup.find("main") or soup.body or soup
    parts: list[str] = []
    for node in container.find_all(["h1", "h2", "h3", "p", "li"], limit=200):
        text = _norm_text(node.get_text(" ", strip=True), 400)
        if len(text) < 25:
            continue
        parts.append(text)

    # Fallback for pages with no paragraph-like blocks.
    if not parts:
        parts.append(_norm_text(container.get_text(" ", strip=True), 1500))

    # Deduplicate near-identical adjacent lines.
    uniq: list[str] = []
    seen = set()
    for part in parts:
        key = part[:120]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(part)

    return " ".join(uniq)


def _is_low_quality_summary(
    final_url: str, title: str, description: str, summary: str, article_text: str
) -> bool:
    low_url = (final_url or "").lower()
    domain = urlparse(final_url or "").netloc.lower()
    title_n = _norm_text(title, 220).lower()
    desc_n = _norm_text(description, 220).lower()
    summary_n = _norm_text(summary, 220).lower()
    article_n = _norm_text(article_text, 800).lower()

    if not _domain_is_twitter(domain, low_url):
        return False

    if any(title_n.startswith(prefix) for prefix in ("https://twitter.com/", "https://x.com/", "https://t.co/")):
        return True
    if any(desc_n.startswith(prefix) for prefix in ("https://twitter.com/", "https://x.com/", "https://t.co/")):
        return True
    if any(summary_n.startswith(prefix) for prefix in ("https://twitter.com/", "https://x.com/", "https://t.co/")):
        return True

    combined = " ".join(filter(None, [title_n, desc_n, summary_n])).strip()
    if not combined:
        return True
    if _text_is_url_placeholder(combined):
        return True
    if any(keyword in combined for keyword in TWITTER_INDICATOR_KEYWORDS) and len(article_n) < TWITTER_PLACEHOLDER_ARTICLE_LEN:
        return True

    return False


def _domain_is_twitter(domain: str, raw_url: str) -> bool:
    domain = domain or raw_url
    domain = domain.lower()
    return any(domain == host or domain.endswith("." + host) for host in TWITTER_DOMAINS)


def _is_non_content_url(url: str) -> bool:
    parsed = urlparse(url or "")
    domain = parsed.netloc.lower()
    path = parsed.path.lower()
    if _domain_is_twitter(domain, url):
        return True
    return path.endswith(MEDIA_EXTENSIONS)


def _text_is_url_placeholder(text: str) -> bool:
    if not text:
        return False
    cleaned = re.sub(r"https?://\\S+", "", text).strip()
    return not cleaned


def _extract_external_link_from_twitter_page(soup: BeautifulSoup) -> str:
    for a in soup.find_all("a", href=True, limit=120):
        href = str(a.get("href") or "").strip()
        if not href.startswith("http"):
            continue
        domain = urlparse(href).netloc.lower()
        if _domain_is_twitter(domain, href):
            continue
        return href
    return ""


def _summarize_text(text: str, max_sentences: int = 3, max_len: int = 320) -> str:
    cleaned = _norm_text(text, 5000)
    if not cleaned:
        return ""
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]
    if not sentences:
        return cleaned[:max_len]

    summary = " ".join(sentences[:max_sentences])
    if len(summary) <= max_len:
        return summary
    return summary[: max_len - 3] + "..."


def _guess_video_suffix(url: str) -> str:
    low = url.lower()
    for ext in (".mp4", ".mov", ".webm", ".m4v"):
        if ext in low:
            return ext
    return ".mp4"


def _norm_text(text: str, limit: int) -> str:
    value = WS_RE.sub(" ", text or "").strip()
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."
