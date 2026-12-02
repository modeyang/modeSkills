from __future__ import annotations

import functools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import Any


X_SOURCE_PREFIXES = ("x-", "bird")


def is_x_source(source: str) -> bool:
    name = (source or "").strip().lower()
    if name == "bird" or name.startswith("bird:"):
        return True
    return name.startswith("x-")


def resolve_opencli_binary() -> str:
    override = os.getenv("FINAGENT_OPENCLI_BIN", "").strip()
    if override:
        return override
    which_opencli = shutil.which("opencli")
    if which_opencli:
        return which_opencli
    return "opencli"


@functools.lru_cache(maxsize=1)
def resolve_bird_binary(*, prefer_real: bool = False) -> str:
    """Resolve bird binary.

    prefer_real=True skips list-only wrappers (FINAGENT_BIRD_BIN wrappers that only
    implement list-timeline), used for search/user-tweets/thread.
    """
    candidates: list[str] = []
    override = os.getenv("FINAGENT_BIRD_BIN", "").strip()
    if override and not prefer_real:
        candidates.append(override)
    # Always consider real bird paths for non-list commands
    candidates.extend(
        [
            "/opt/homebrew/bin/bird",
            "/usr/local/bin/bird",
        ]
    )
    which_bird = shutil.which("bird")
    if which_bird:
        candidates.append(which_bird)
    # If prefer_real, still allow override only when it looks like a real bird binary
    if prefer_real and override and _looks_like_real_bird(override):
        candidates.insert(0, override)

    scored: list[tuple[tuple[int, int, int], int, str]] = []
    seen: set[str] = set()
    for idx, path in enumerate(candidates):
        if not path or path in seen:
            continue
        seen.add(path)
        p = Path(path)
        if not (p.exists() and os.access(path, os.X_OK)):
            continue
        if prefer_real and _looks_like_list_wrapper(path):
            continue
        version = probe_bird_version(path)
        scored.append((version, -idx, path))

    if not scored:
        return "bird"
    scored.sort(reverse=True)
    return scored[0][2]


def _looks_like_list_wrapper(path: str) -> bool:
    name = Path(path).name.lower()
    return "wrapper" in name or "finagent-bird" in name


def _looks_like_real_bird(path: str) -> bool:
    if _looks_like_list_wrapper(path):
        return False
    version = probe_bird_version(path)
    return version > (0, 0, 0)


def probe_bird_version(binary: str) -> tuple[int, int, int]:
    try:
        proc = subprocess.run(
            [binary, "--version"],
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
        )
    except Exception:  # noqa: BLE001
        return (0, 0, 0)

    text = (proc.stdout or proc.stderr or "").strip()
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    if not match:
        return (0, 0, 0)
    return tuple(int(x) for x in match.groups())  # type: ignore[return-value]


def resolve_cookie_sources(cookie_source: str | None) -> list[str]:
    raw = str(cookie_source or "").strip()
    if not raw or raw.lower() == "auto":
        env_sources = os.getenv("FINAGENT_COOKIE_SOURCE", "").strip()
        raw = env_sources or "chrome"

    parts = [x.strip() for x in raw.replace(";", ",").split(",") if x.strip()]
    deduped: list[str] = []
    seen: set[str] = set()
    for part in parts:
        low = part.lower()
        if low in seen:
            continue
        seen.add(low)
        deduped.append(low)
    return deduped or ["chrome"]


def resolve_tokens(explicit_auth: str | None, explicit_ct0: str | None) -> tuple[str | None, str | None]:
    auth = (explicit_auth or "").strip() or None
    ct0 = (explicit_ct0 or "").strip() or None

    if not auth:
        auth = first_env(
            "FINAGENT_AUTH_TOKEN",
            "AUTH_TOKEN",
            "TWITTER_AUTH_TOKEN",
            "X_AUTH_TOKEN",
        )
    if not ct0:
        ct0 = first_env(
            "FINAGENT_CT0",
            "CT0",
            "TWITTER_CT0",
            "X_CT0",
        )

    if auth and ct0:
        return auth, ct0

    for key in ("FINAGENT_TWITTER_COOKIE_FILE", "TWITTER_COOKIE_FILE", "X_COOKIE_FILE"):
        cookie_file = os.getenv(key, "").strip()
        if not cookie_file:
            continue
        c_auth, c_ct0 = parse_cookie_file(Path(cookie_file))
        auth = auth or c_auth
        ct0 = ct0 or c_ct0
        if auth and ct0:
            return auth, ct0

    c_auth, c_ct0 = read_tokens_from_bird_config()
    auth = auth or c_auth
    ct0 = ct0 or c_ct0
    return auth, ct0


def first_env(*keys: str) -> str | None:
    for key in keys:
        value = os.getenv(key, "").strip()
        if value:
            return value
    return None


def parse_cookie_file(path: Path) -> tuple[str | None, str | None]:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None, None

    auth = None
    ct0 = None
    am = re.search(r"auth_token\s*=\s*([^;\s]+)", text)
    cm = re.search(r"\bct0\s*=\s*([^;\s]+)", text)
    if am:
        auth = am.group(1).strip().strip('"').strip("'")
    if cm:
        ct0 = cm.group(1).strip().strip('"').strip("'")
    return auth, ct0


def read_tokens_from_bird_config() -> tuple[str | None, str | None]:
    candidates = [
        Path.cwd() / ".birdrc.json5",
        Path.home() / ".config" / "bird" / "config.json5",
    ]
    auth = None
    ct0 = None
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if not auth:
            auth = extract_jsonish_string(text, "authToken") or extract_jsonish_string(text, "auth_token")
        if not ct0:
            ct0 = extract_jsonish_string(text, "ct0")
        if auth and ct0:
            break
    return auth, ct0


def extract_jsonish_string(text: str, key: str) -> str | None:
    pattern = rf'["\']{re.escape(key)}["\']\s*:\s*["\']([^"\']+)["\']'
    m = re.search(pattern, text)
    if not m:
        return None
    return m.group(1).strip()


def append_auth_args(
    cmd: list[str],
    *,
    cookie_source: str,
    auth_token: str | None,
    ct0: str | None,
) -> None:
    resolved_auth, resolved_ct0 = resolve_tokens(
        explicit_auth=auth_token,
        explicit_ct0=ct0,
    )
    for source in resolve_cookie_sources(cookie_source):
        cmd.extend(["--cookie-source", source])
    if resolved_auth:
        cmd.extend(["--auth-token", resolved_auth])
    if resolved_ct0:
        cmd.extend(["--ct0", resolved_ct0])


def run_subprocess_json(
    cmd: list[str],
    *,
    timeout: float = 90.0,
    label: str = "cmd",
) -> list[dict[str, object]]:
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or proc.stdout.strip()
        raise RuntimeError(f"{label} failed: {stderr}")
    return parse_bird_json_posts(proc.stdout)


def parse_opencli_json(raw: str) -> list[dict[str, object]]:
    text = (raw or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            # opencli sometimes wraps results
            for key in ("data", "items", "results", "tweets", "posts"):
                nested = data.get(key)
                if isinstance(nested, list):
                    return [item for item in nested if isinstance(item, dict)]
            return [data]
    except json.JSONDecodeError:
        print("[WARN] opencli json parse failed", file=sys.stderr)
    return []


def normalize_opencli_post(post: dict[str, object]) -> dict[str, object]:
    """Convert opencli twitter output format to bird-compatible payload."""
    author_username = str(post.get("author", "") or post.get("username", "") or "")
    author_name = str(post.get("name", "") or post.get("author_name", "") or "")

    media_list: list[dict[str, object]] = []
    media_urls = post.get("media_urls")
    if isinstance(media_urls, list):
        for url in media_urls:
            if isinstance(url, str) and url:
                media_list.append({"media_url": url, "media_url_https": url})

    result: dict[str, object] = {
        "id": str(post.get("id", "") or ""),
        "text": str(post.get("text", "") or post.get("content", "") or ""),
        "createdAt": str(post.get("created_at", "") or post.get("createdAt", "") or ""),
        "author": {
            "username": author_username.lstrip("@"),
            "name": author_name,
            "id": str(post.get("author_id", "") or ""),
        },
        "likes": post.get("likes", 0),
        "retweets": post.get("retweets", 0),
        "replies": post.get("replies", 0),
        "views": post.get("views", 0),
        "url": post.get("url", ""),
    }
    if media_list:
        result["media"] = media_list

    quoted = post.get("quoted_tweet")
    if isinstance(quoted, dict) and quoted:
        result["quotedStatusId"] = str(quoted.get("id", "") or "")

    card = post.get("card")
    if isinstance(card, dict) and card:
        result["card"] = card

    return result


def run_opencli_json(args: list[str], *, timeout: float = 90.0) -> list[dict[str, object]]:
    cmd = [resolve_opencli_binary(), *args]
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or proc.stdout.strip()
        raise RuntimeError(f"opencli failed: {stderr}")
    raw_posts = parse_opencli_json(proc.stdout)
    return [normalize_opencli_post(p) for p in raw_posts]


def run_opencli_article(tweet_id: str, *, timeout: float = 90.0) -> dict[str, object]:
    cmd = [
        resolve_opencli_binary(),
        "twitter",
        "article",
        tweet_id,
        "-f",
        "json",
    ]
    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or proc.stdout.strip()
        raise RuntimeError(f"opencli article failed: {stderr}")
    items = parse_opencli_json(proc.stdout)
    if items:
        return items[0]
    text = (proc.stdout or "").strip()
    if text:
        return {"content": text, "title": "", "url": ""}
    return {}


def x_backend_mode() -> str:
    mode = os.getenv("FINAGENT_X_BACKEND", "auto").strip().lower() or "auto"
    if mode not in {"auto", "twittercli", "bird", "opencli", "kaze"}:
        return "auto"
    return mode


def filter_posts_after_cursor(posts: list[dict[str, object]], cursor: str | None) -> list[dict[str, object]]:
    if not cursor:
        return posts
    return [p for p in posts if str(p.get("id", "")) > str(cursor)]


def filter_posts_within_lookback(
    posts: list[dict[str, object]],
    lookback_hours: int,
    *,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    """Keep author-timeline posts inside a recovery window.

    Posts without a parseable timestamp are retained: silently dropping them would
    make a successful fetch look complete when the provider changed its payload.
    A non-positive window disables time filtering for explicit backfills.
    """
    if lookback_hours <= 0:
        return posts
    reference = now or datetime.now(timezone.utc)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=timezone.utc)
    cutoff = reference.astimezone(timezone.utc) - timedelta(hours=lookback_hours)
    kept: list[dict[str, object]] = []
    for post in posts:
        created_at = parse_post_created_at(post)
        if created_at is None or created_at >= cutoff:
            kept.append(post)
    return kept


def parse_post_created_at(post: dict[str, object]) -> datetime | None:
    raw = str(post.get("createdAt") or post.get("created_at") or "").strip()
    if not raw:
        return None
    try:
        value = raw.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def max_post_id(posts: list[dict[str, object]]) -> str | None:
    if not posts:
        return None
    return str(posts[0].get("id", "") or "") or None


# --- bird JSON recovery (moved from bird.py) ---


def parse_bird_json_posts(raw: str) -> list[dict[str, object]]:
    text = (raw or "").strip()
    if not text:
        return []

    errors: list[str] = []
    for blob in _candidate_json_blobs(text):
        parsed = _decode_post_list(blob, errors)
        if parsed is not None:
            return parsed

    line_parsed = _parse_json_lines(text, errors)
    if line_parsed:
        return line_parsed

    object_parsed = _extract_object_candidates(text, errors)
    if object_parsed:
        return object_parsed

    if errors:
        print(
            f"[WARN] bird json parse degraded to empty list; last_error={errors[-1]}",
            file=sys.stderr,
        )
    return []


def _decode_post_list(blob: str, errors: list[str]) -> list[dict[str, object]] | None:
    for candidate in _prepare_json_candidates(blob):
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
            continue
        return _coerce_post_list(data)
    return None


def _coerce_post_list(data: Any) -> list[dict[str, object]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        for key in ("data", "items", "results", "tweets", "posts"):
            nested = data.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
        return [data]
    return []


def _prepare_json_candidates(blob: str) -> list[str]:
    base = blob.strip().lstrip("\ufeff")
    variants = [
        base,
        base.replace("\x00", ""),
        _escape_controls_inside_strings(base),
        _escape_controls_inside_strings(base.replace("\x00", "")),
    ]
    deduped: list[str] = []
    seen: set[str] = set()
    for item in variants:
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def _candidate_json_blobs(text: str) -> list[str]:
    blobs: list[str] = [text]

    for opener, closer in (("[", "]"), ("{", "}")):
        start = text.find(opener)
        while start != -1:
            segment = _extract_balanced_segment(text, start, opener, closer)
            if segment:
                blobs.append(segment)
                break
            start = text.find(opener, start + 1)

    first_arr = text.find("[")
    last_arr = text.rfind("]")
    if first_arr != -1 and last_arr > first_arr:
        blobs.append(text[first_arr : last_arr + 1])

    deduped: list[str] = []
    seen: set[str] = set()
    for blob in blobs:
        candidate = blob.strip()
        if candidate and candidate not in seen:
            seen.add(candidate)
            deduped.append(candidate)
    return deduped


def _extract_balanced_segment(text: str, start: int, opener: str, closer: str) -> str | None:
    if start < 0 or start >= len(text) or text[start] != opener:
        return None

    in_string = False
    escaped = False
    depth = 0
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
            continue
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return text[start : idx + 1]
    return None


def _escape_controls_inside_strings(text: str) -> str:
    out: list[str] = []
    in_string = False
    escaped = False

    for ch in text:
        if in_string:
            if escaped:
                out.append(ch)
                escaped = False
                continue
            if ch == "\\":
                out.append(ch)
                escaped = True
                continue
            if ch == '"':
                out.append(ch)
                in_string = False
                continue
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                out.append("\\r")
                continue
            if ch == "\t":
                out.append("\\t")
                continue
            if ord(ch) < 0x20:
                out.append(" ")
                continue
            out.append(ch)
            continue

        out.append(ch)
        if ch == '"':
            in_string = True

    return "".join(out)


def _parse_json_lines(text: str, errors: list[str]) -> list[dict[str, object]]:
    posts: list[dict[str, object]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip().rstrip(",")
        if not line or not line.startswith("{"):
            continue
        parsed = _decode_json_object(line, errors)
        if parsed is not None:
            posts.append(parsed)
    return posts


def _extract_object_candidates(text: str, errors: list[str]) -> list[dict[str, object]]:
    posts: list[dict[str, object]] = []
    in_string = False
    escaped = False
    depth = 0
    obj_start: int | None = None

    for idx, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
            continue
        if ch == "{":
            if depth == 0:
                obj_start = idx
            depth += 1
            continue
        if ch == "}":
            if depth == 0:
                continue
            depth -= 1
            if depth == 0 and obj_start is not None:
                segment = text[obj_start : idx + 1]
                parsed = _decode_json_object(segment, errors)
                if parsed is not None:
                    posts.append(parsed)
                obj_start = None
    return posts


def _decode_json_object(segment: str, errors: list[str]) -> dict[str, object] | None:
    for candidate in _prepare_json_candidates(segment):
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
            continue
        if isinstance(data, dict):
            return data
    return None
