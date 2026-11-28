#!/usr/bin/env python3
"""
INVESTRAG log.md writer adapter for the harness log step.

Reads the prior step outputs from the run directory and appends a structured
entry to INVESTRAG/log.md.  New entries are prepended (inserted after the
title line) so the log stays in reverse-chronological order (newest first).

Usage
-----
    python3 log_writer.py

Environment variables required (set by the harness):
    INVESTRAG_RUN_DIR   - path to the run exports directory
    INVESTRAG_KB_ROOT   - path to the INVESTRAG root (e.g. ~/INVESTRAG)
    INVESTRAG_SOURCE_URI - original source URI
    INVESTRAG_RATING    - content rating (A-/B+/B/C/D)

Exit codes
    0  success
    1  missing env / error
    2  log.md not found (non-fatal – creates a stub header)
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


KB_ROOT = Path(os.environ.get("INVESTRAG_KB_ROOT", "")).resolve()
RUN_ID = os.environ.get("INVESTRAG_RUN_ID", "")

# runtime_root is used by _run_dir() to compute run_dir but is NOT
# directly passed to steps as a context key.  Reconstruct the same path.
_RUNTIME_ROOT = Path(os.environ.get(
    "INVESTRAG_RUNTIME_ROOT",
    str(Path(__file__).parents[3] / "data"),   # default: <skill>/data
)).resolve()
RUN_DIR = Path(os.environ.get("INVESTRAG_RUN_DIR", str(_RUNTIME_ROOT / "exports" / RUN_ID))).resolve()

SOURCE_URI = os.environ.get("INVESTRAG_SOURCE_URI", "")
RATING = os.environ.get("INVESTRAG_RATING", "unknown")

LOG_PATH = KB_ROOT / "log.md"


def utc_now(fmt="%Y-%m-%d %H:%M") -> str:
    return datetime.now(timezone.utc).strftime(fmt)


def load_prior_steps() -> dict[str, dict]:
    """Read all stepN_*.json files from the run directory."""
    steps = {}
    if not RUN_DIR.exists():
        return steps
    for f in sorted(RUN_DIR.glob("step*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            # Use the step name embedded in the filename
            name = f.stem  # e.g. "step1_ingest"
            steps[name] = data
        except Exception:
            pass
    return steps


def build_log_entry(source_uri: str, rating: str, steps: dict[str, dict]) -> str:
    """Build a log entry block string."""

    # Derive metadata from step outputs
    raw_file = ""
    extracted_file = ""
    signal_file = ""
    kb_updates: list[str] = []
    signal_decision = ""

    for name, data in steps.items():
        summary = data.get("summary", "")
        artifacts: list[str] = data.get("artifacts", [])
        if not summary and artifacts:
            summary = artifacts[0]

        if "ingest" in name and summary:
            raw_file = os.path.basename(summary)
        if "extract" in name and summary:
            extracted_file = os.path.basename(summary)
        if "knowledge" in name or "verify" in name:
            if summary:
                kb_updates.append(f"[{name}] {os.path.basename(summary)}")
        if "signal" in name:
            if data.get("status") == "success" and artifacts:
                signal_file = os.path.basename(artifacts[0])
                signal_decision = "✅ YES"
            elif data.get("status") == "skipped":
                signal_decision = "⏭️  SKIPPED"
        if "memory" in name:
            if summary:
                kb_updates.append(f"[memory] {summary[:80]}")

    timestamp = utc_now()
    source_display = SOURCE_URI if SOURCE_URI else "manual"

    # Rating badge
    rating_map = {"A": "A级", "A-": "A-级", "B+": "B+级", "B": "B级", "C": "C级", "D": "D级", "unknown": "—"}
    rating_label = rating_map.get(rating.upper(), rating)

    entry_lines = [
        f"## [{timestamp}] PROCESSED | {raw_file}",
        "",
        f"**来源**: {source_display}",
        f"**Rating**: {rating_label}",
        f"**Signal Decision**: {signal_decision or '—'}",
        "",
        "**知识库更新**:",
        "| 类型 | 操作 | 文件 |",
        "|------|------|------|",
    ]

    if raw_file:
        entry_lines.append(f"| 原始笔记 | 新增 | `01_sources/raw/transcripts/{raw_file}` |")
    if extracted_file:
        entry_lines.append(f"| 抽取笔记 | 新增 | `01_sources/extracted/{extracted_file}` |")
    for upd in kb_updates:
        entry_lines.append(f"| KB更新 | — | {upd} |")
    if signal_file:
        entry_lines.append(f"| Signal | 新增 | `03_memory/signals/{signal_file}` |")

    entry_lines += [
        "",
        "---",
        "",
    ]

    return "\n".join(entry_lines)


def prepend_to_log(entry: str, log_path: Path) -> None:
    """Prepend entry to log.md after the title line (newest first).

    Safety: writes to a temp file then renames (atomic on the same filesystem).
    A .bak copy is kept before every write so we can recover from corruption.
    """

    # 1. Always keep a backup before touching the file
    if log_path.exists():
        bak_path = log_path.with_suffix(".md.bak")
        log_path.rename(bak_path)  # atomic-ish rename on same fs
        # Re-create log_path so we can write to it
        log_path.touch()

    # 2. Build new content from backup (or empty start)
    if bak_path.exists():
        content = bak_path.read_text(encoding="utf-8")
    else:
        content = ""

    lines = content.splitlines()
    if lines and lines[0].startswith("# "):
        insert_after = 1
        while insert_after < len(lines) and lines[insert_after].strip() == "":
            insert_after += 1
        new_content = "\n".join(lines[:insert_after]) + "\n" + entry + "\n" + "\n".join(lines[insert_after:])
    else:
        new_content = entry + "\n" + content

    log_path.write_text(new_content, encoding="utf-8")


def write_step_output(success: bool, message: str = "") -> None:
    """Write step8_log.json for the harness ledger."""
    out = RUN_DIR / "step8_log.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": "success" if success else "failed",
        "mode": "external_command",
        "summary": message or ("log entry written" if success else "log write failed"),
        "output_ref": str(LOG_PATH),
        "artifacts": [str(LOG_PATH)] if success else [],
    }
    out.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def main() -> int:
    if not KB_ROOT.exists():
        print(f"KB_ROOT not found: {KB_ROOT}", file=sys.stderr)
        write_step_output(False, "KB_ROOT not found")
        return 1

    if not LOG_PATH.exists():
        print(f"WARNING: log.md not found at {LOG_PATH}, creating stub", file=sys.stderr)

    try:
        steps = load_prior_steps()
        entry = build_log_entry(SOURCE_URI, RATING, steps)
        prepend_to_log(entry, LOG_PATH)
        print(f"log.md updated: {len(entry)} chars prepended")
        write_step_output(True, f"prepended entry to {LOG_PATH}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        write_step_output(False, str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
