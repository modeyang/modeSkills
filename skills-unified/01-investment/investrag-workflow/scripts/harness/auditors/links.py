"""Markdown link auditor for INVESTRAG content."""

from __future__ import annotations

import os
import re
from typing import Dict, List

WIKI_LINK_RE = re.compile(r"\[\[([^\]]+)\]\]")
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def audit_links(kb_root: str) -> Dict[str, object]:
    markdown_files = []
    broken = []
    checked = 0

    for root, _, files in os.walk(kb_root):
        for name in files:
            if not name.endswith(".md"):
                continue
            path = os.path.join(root, name)
            markdown_files.append(path)

    for file_path in markdown_files:
        with open(file_path, "r", encoding="utf-8") as handle:
            text = handle.read()

        for raw_target in WIKI_LINK_RE.findall(text):
            checked += 1
            target_path = _resolve_wiki_target(kb_root, raw_target)
            if not os.path.exists(target_path):
                broken.append({"source": file_path, "target": raw_target, "resolved": target_path})

        for raw_target in MARKDOWN_LINK_RE.findall(text):
            if raw_target.startswith("http://") or raw_target.startswith("https://"):
                continue
            checked += 1
            target_path = raw_target
            if not os.path.isabs(target_path):
                target_path = os.path.normpath(os.path.join(os.path.dirname(file_path), raw_target))
            if not os.path.exists(target_path):
                broken.append({"source": file_path, "target": raw_target, "resolved": target_path})

    return {
        "kb_root": kb_root,
        "files": len(markdown_files),
        "checked": checked,
        "broken": len(broken),
        "broken_links": broken,
    }


def _resolve_wiki_target(kb_root: str, raw_target: str) -> str:
    target = raw_target.split("|", 1)[0].strip()
    if target.endswith(".md"):
        candidate = target
    else:
        candidate = f"{target}.md"

    if os.path.isabs(candidate):
        return candidate
    return os.path.normpath(os.path.join(kb_root, candidate))
