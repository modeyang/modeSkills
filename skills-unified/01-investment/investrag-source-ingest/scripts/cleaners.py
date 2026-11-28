from __future__ import annotations

import re


_IMAGE_LINE = re.compile(r"^\s*!\[.*\]\([^)]+\)\s*$")
_LINK_IMAGE_LINE = re.compile(r"^\s*\[!\[.*\]\([^)]+\)\]\([^)]+\)\s*$")
_MENU_LINK_LINE = re.compile(r"^\s*\[[^\]]{1,80}\]\([^)]+\)\s*$")
_ICON_ONLY_LINE = re.compile(r"^[\s\W_\uE000-\uF8FF]+$")
_MARKDOWN_HEADING_DISCUSS = re.compile(r"^\s*#{1,6}\s*全部讨论")
_BASE64_IMAGE_INLINE = re.compile(r"!\[[^\]]*\]\(data:image/[^)]+\)")

_XUEQIU_STOP_MARKERS = (
    "### 全部讨论",
    "全部讨论（",
    "抱歉，本帖讨论暂时受限",
    "打开微信扫一扫",
    "分享到微信",
    "分享到朋友圈",
)

_GENERIC_STOP_MARKERS = (
    "评论区(",
    "查看全部",
    "文明用语，和气生财",
    "微信好友",
    "朋友圈",
    "风险提示：本文内容仅供参考",
)


def clean_content(provider_id: str, content: str, mode: str = "light") -> tuple[str, list[str]]:
    normalized_mode = _normalize_mode(mode)
    if normalized_mode == "off":
        return content, [f"clean_mode={normalized_mode}"]

    original = content
    text = content

    if provider_id == "xueqiu_article":
        text = _clean_xueqiu(text)
    elif provider_id == "x_twitter":
        text = _clean_x_twitter(text)
    elif provider_id == "weixin_article":
        text = _clean_weixin(text)
    else:
        text = _clean_generic(text)

    text = _normalize_whitespace(text)
    notes = [f"clean_mode={normalized_mode}"]
    if text != original:
        notes.append(f"cleaned_provider={provider_id}")
        notes.append(f"cleaned_removed_chars={len(original) - len(text)}")
    return text, notes


def _normalize_mode(mode: str) -> str:
    value = (mode or "light").strip().lower()
    if value in {"off", "light", "aggressive"}:
        return value
    return "light"


def _clean_xueqiu(text: str) -> str:
    lines = text.splitlines()

    # Keep from first meaningful article marker when possible.
    start_index = 0
    for idx, line in enumerate(lines):
        if "来源：雪球App" in line or "修改于" in line:
            start_index = idx
            break
    lines = lines[start_index:]

    cleaned: list[str] = []
    for line in lines:
        if _MARKDOWN_HEADING_DISCUSS.search(line):
            break
        if any(marker in line for marker in _XUEQIU_STOP_MARKERS):
            break
        if _is_noise_line(line):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


def _clean_x_twitter(text: str) -> str:
    lines = [line for line in text.splitlines() if not _is_noise_line(line)]
    return "\n".join(lines)


def _clean_weixin(text: str) -> str:
    lines = text.splitlines()
    cleaned: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("> 公众号:") or stripped.startswith("> 发布时间:") or stripped.startswith("> 原文链接:"):
            continue
        if _is_noise_line(line):
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


def _clean_generic(text: str) -> str:
    cleaned: list[str] = []
    for line in text.splitlines():
        if any(marker in line for marker in _GENERIC_STOP_MARKERS):
            break
        if _is_noise_line(line):
            continue
        stripped = line.strip()
        if stripped == "目录":
            continue
        normalized = _BASE64_IMAGE_INLINE.sub("", line).rstrip()
        if normalized.strip():
            cleaned.append(normalized)
    return "\n".join(cleaned)


def _is_noise_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if "data:image/" in stripped:
        return True
    if _IMAGE_LINE.match(stripped):
        return True
    if _LINK_IMAGE_LINE.match(stripped):
        return True
    if _MENU_LINK_LINE.match(stripped):
        return True
    if _ICON_ONLY_LINE.match(stripped):
        return True
    return False


def _normalize_whitespace(text: str) -> str:
    lines = text.splitlines()
    compact: list[str] = []
    blank_pending = False
    for line in lines:
        if line.strip():
            if blank_pending and compact:
                compact.append("")
            compact.append(line.rstrip())
            blank_pending = False
        else:
            blank_pending = True
    return "\n".join(compact).strip()
