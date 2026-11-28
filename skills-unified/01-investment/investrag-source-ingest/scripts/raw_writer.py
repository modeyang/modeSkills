from __future__ import annotations

import re
from typing import Iterable


DEFAULT_INGEST_MODE = "raw"
DEFAULT_CONTENT_KIND = "text"
DEFAULT_PROVIDER_ID = "unknown"

_METADATA_FIELDS: tuple[tuple[str, str], ...] = (
    ("title", "Title"),
    ("source_type", "Source Type"),
    ("source_url", "Source URL"),
    ("author", "Author"),
    ("source_date", "Source Date"),
    ("created", "Created"),
    ("provider_id", "Provider ID"),
    ("ingest_mode", "Ingest Mode"),
    ("content_kind", "Content Kind"),
)

_SEMANTIC_SCALAR_VALUES = {"true", "false", "null", "~", "yes", "no", "on", "off"}
_DATE_SCALAR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_YAML_SPECIAL_FLOAT_PATTERN = re.compile(r"^[+-]?(?:\.inf|\.nan)$", re.IGNORECASE)
_YAML_HEX_INTEGER_PATTERN = re.compile(r"^[+-]?0x[0-9a-fA-F]+$")
_YAML_INT_WITH_SEPARATORS_PATTERN = re.compile(r"^[+-]?\d+(?:_\d+)+$")
_NUMBER_SCALAR_PATTERN = re.compile(r"^[+-]?(?:\d+|\d*\.\d+)(?:[eE][+-]?\d+)?$")


def render_raw_markdown(
    title: str,
    source_type: str,
    source_url: str,
    author: str,
    content: str,
    *,
    source_date: str | None = None,
    created: str | None = None,
    provider_id: str = DEFAULT_PROVIDER_ID,
    ingest_mode: str = DEFAULT_INGEST_MODE,
    content_kind: str = DEFAULT_CONTENT_KIND,
    media_references: Iterable[str] | None = None,
    extraction_notes: Iterable[str] | str | None = None,
) -> str:
    """Render a raw source document as markdown with standardized frontmatter."""
    metadata_items = _metadata_items(
        title=title,
        source_type=source_type,
        source_url=source_url,
        author=author,
        source_date=source_date or "",
        created=created or "",
        provider_id=provider_id,
        ingest_mode=ingest_mode,
        content_kind=content_kind,
    )
    frontmatter = _render_frontmatter(metadata_items)

    sections = [
        frontmatter,
        f"# {_normalize_heading_text(title)}",
        "",
        "## Raw Content",
        "",
        _indent_block(content),
    ]

    if media_references:
        sections.extend(["", "## Media References", ""])
        sections.extend(f"- {reference}" for reference in media_references)

    notes_lines = _normalize_notes(extraction_notes)
    if notes_lines:
        sections.extend(["", "## Extraction Notes", ""])
        sections.extend(f"- {note}" for note in notes_lines)

    return "\n".join(sections).rstrip() + "\n"


def _metadata_items(
    *,
    title: str,
    source_type: str,
    source_url: str,
    author: str,
    source_date: str,
    created: str,
    provider_id: str,
    ingest_mode: str,
    content_kind: str,
) -> tuple[tuple[str, str], ...]:
    values = {
        "title": title,
        "source_type": source_type,
        "source_url": source_url,
        "author": author,
        "source_date": source_date,
        "created": created,
        "provider_id": provider_id,
        "ingest_mode": ingest_mode,
        "content_kind": content_kind,
    }
    return tuple((key, values[key]) for key, _ in _METADATA_FIELDS)


def _render_frontmatter(metadata_items: tuple[tuple[str, str], ...]) -> str:
    lines = ["---"]
    for key, value in metadata_items:
        lines.append(f"{key}: {_format_yaml_scalar(value)}")
    lines.append("---")
    return "\n".join(lines)


def _format_yaml_scalar(value: str) -> str:
    if value == "":
        return "''"
    if _is_plain_yaml_scalar(value):
        return value
    if "\n" in value or "\r" in value:
        return "|-\n" + "\n".join(f"  {line}" for line in value.splitlines())
    return "'" + value.replace("'", "''") + "'"


def _is_plain_yaml_scalar(value: str) -> bool:
    if not value:
        return False
    if value[0].isspace() or value[-1].isspace():
        return False
    if any(ch in value for ch in ("\n", "\r", ":", "#", "\0", "\t")):
        return False
    if value in {"---", "..."}:
        return False
    if value.casefold() in _SEMANTIC_SCALAR_VALUES:
        return False
    if _DATE_SCALAR_PATTERN.fullmatch(value):
        return False
    if _YAML_SPECIAL_FLOAT_PATTERN.fullmatch(value):
        return False
    if _YAML_HEX_INTEGER_PATTERN.fullmatch(value):
        return False
    if _YAML_INT_WITH_SEPARATORS_PATTERN.fullmatch(value):
        return False
    if _NUMBER_SCALAR_PATTERN.fullmatch(value):
        return False
    if value.startswith(("-", "?", "!", "@", "&", "*", "{", "}", "[", "]", ",", "|", ">", "%")):
        return False
    return True


def _normalize_heading_text(value: str) -> str:
    collapsed = " ".join(value.split())
    return collapsed or value


def _indent_block(text: str) -> str:
    lines = text.splitlines() or [""]
    return "\n".join(f"    {line}" if line else "    " for line in lines)


def _normalize_notes(extraction_notes: Iterable[str] | str | None) -> list[str]:
    if extraction_notes is None:
        return []
    if isinstance(extraction_notes, str):
        return [extraction_notes]
    return [note for note in extraction_notes if note]
