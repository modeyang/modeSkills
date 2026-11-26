from __future__ import annotations

import hashlib
import re

URL_RE = re.compile(r"https?://[^\s（）【】《》、，。：；！？]+", re.IGNORECASE)
MENTION_RE = re.compile(r"@\w+")
WS_RE = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    value = URL_RE.sub(" ", text)
    value = MENTION_RE.sub(" ", value)
    value = value.lower()
    value = WS_RE.sub(" ", value).strip()
    return value


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def short_text(text: str, max_len: int = 120) -> str:
    value = WS_RE.sub(" ", text).strip()
    if len(value) <= max_len:
        return value
    return value[: max_len - 3] + "..."
