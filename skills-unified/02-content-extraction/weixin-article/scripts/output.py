#!/usr/bin/env python3
"""
Output helpers for terminal rendering and file writing.
"""

from __future__ import annotations

import json
import re
from hashlib import md5
from pathlib import Path
from typing import Any


def print_json(data: Any) -> None:
    """Print pretty JSON."""
    print(json.dumps(data, ensure_ascii=False, indent=2))


def sanitize_filename(name: str, *, max_length: int = 80) -> str:
    """Convert a title into a filesystem-safe file name."""
    filename = re.sub(r'[<>:"/\\|?*]', "", name).strip()
    filename = re.sub(r"\s+", " ", filename)
    return (filename[:max_length] or "article").strip()


def default_download_dir() -> Path:
    """Return the default download directory."""
    return Path(__file__).resolve().parents[1] / "user-data" / "downloads"


def resolve_download_path(
    article_url: str,
    format: str,
    output: str | None,
    *,
    title: str | None = None,
) -> Path:
    """Resolve an output path for a downloaded article."""
    if output:
        output_path = Path(output).expanduser()
        if output_path.exists() and output_path.is_dir():
            base_name = sanitize_filename(title or f"article_{md5(article_url.encode()).hexdigest()[:8]}")
            return output_path / f"{base_name}.{format}"
        if str(output).endswith("/"):
            output_path.mkdir(parents=True, exist_ok=True)
            base_name = sanitize_filename(title or f"article_{md5(article_url.encode()).hexdigest()[:8]}")
            return output_path / f"{base_name}.{format}"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        return output_path

    target_dir = default_download_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    base_name = sanitize_filename(title or f"article_{md5(article_url.encode()).hexdigest()[:8]}")
    return target_dir / f"{base_name}.{format}"


def write_text_file(path: Path, content: str) -> Path:
    """Write UTF-8 text to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path.resolve()


def write_json_file(path: Path, payload: dict[str, Any]) -> Path:
    """Write pretty JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return path.resolve()
