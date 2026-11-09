from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha1
from typing import Any
from xml.etree import ElementTree as ET

import requests

from .base import FetchBatch

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


@dataclass(slots=True)
class RssFeedAdapter:
    feed_url: str
    timeout_sec: float = 8.0
    name: str = "rss-feed"

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        if not self.feed_url:
            raise ValueError("rss feed url is required")

        resp = requests.get(self.feed_url, headers={"User-Agent": UA}, timeout=max(2.0, self.timeout_sec))
        resp.raise_for_status()

        root = ET.fromstring(resp.text)
        entries = _iter_entries(root)

        posts: list[dict[str, Any]] = []
        for entry in entries:
            post = _map_entry(entry, feed_url=self.feed_url)
            if not post:
                continue
            post_id = str(post.get("id") or "")
            if cursor and post_id <= str(cursor):
                continue
            posts.append(post)

        posts.sort(key=lambda p: p.get("createdAt") or "", reverse=True)
        if limit > 0:
            posts = posts[:limit]

        next_cursor = str(posts[0].get("id") or "") if posts else None
        return FetchBatch(source=self.name, posts=posts, next_cursor=next_cursor)


def _iter_entries(root: ET.Element) -> list[ET.Element]:
    # RSS 2.0
    rss_entries = root.findall("./channel/item")
    if rss_entries:
        return rss_entries

    # Atom
    atom_entries = root.findall("{http://www.w3.org/2005/Atom}entry")
    if atom_entries:
        return atom_entries

    # Fallback: try local-name style matching
    entries: list[ET.Element] = []
    for element in root.iter():
        if _local_name(element.tag) in {"item", "entry"}:
            entries.append(element)
    return entries


def _map_entry(entry: ET.Element, feed_url: str) -> dict[str, Any] | None:
    title = _first_text(entry, "title")
    description = _first_text(entry, "description") or _first_text(entry, "summary")
    content = _first_text(entry, "content")
    text = "\n".join(x for x in (title, description, content) if x).strip()

    link = _entry_link(entry)
    published = (
        _first_text(entry, "pubDate")
        or _first_text(entry, "published")
        or _first_text(entry, "updated")
        or ""
    )
    guid = _first_text(entry, "guid") or _first_text(entry, "id")
    uid_seed = guid or link or published or text
    if not uid_seed:
        return None

    uid = sha1(uid_seed.encode("utf-8", errors="ignore")).hexdigest()
    source_name = _source_name(feed_url)

    return {
        "id": uid,
        "text": text or title or description or "",
        "createdAt": published,
        "author": {"name": _first_text(entry, "author") or source_name},
        "entities": {
            "urls": ([{"url": link, "expanded_url": link}] if link else []),
        },
        "url": link,
        "title": title,
        "source": source_name,
    }


def _entry_link(entry: ET.Element) -> str:
    direct = _first_text(entry, "link")
    if direct and direct.startswith("http"):
        return direct

    for child in entry:
        if _local_name(child.tag) != "link":
            continue
        href = (child.attrib.get("href") or "").strip()
        if href:
            return href
        text = (child.text or "").strip()
        if text.startswith("http"):
            return text
    return ""


def _first_text(entry: ET.Element, name: str) -> str:
    for child in entry.iter():
        if _local_name(child.tag) == name:
            text = (child.text or "").strip()
            if text:
                return text
    return ""


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _source_name(feed_url: str) -> str:
    low = (feed_url or "").split("//")[-1].split("/")[0].strip().lower()
    return low or "rss"
