"""Shared constants and simple models for INVESTRAG harness."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

DEFAULT_DB_PATH = os.environ.get(
    "INVESTRAG_HARNESS_DB",
    "/Users/yanggenxing/.hermes/workspaces/investrag-workflow/data/investrag_harness.db",
)

KNOWLEDGE_BASE_ROOT = "/Users/yanggenxing/INVESTRAG/"

WORKFLOW_STEPS = (
    "ingest",
    "verify",
    "extract",
    "knowledge",
    "signal",
    "signal_push",
    "memory",
    "log",
)

ERROR_CATEGORIES = (
    "Transient",
    "Recoverable",
    "Deterministic",
    "JudgmentRequired",
)

RESOLUTION_MODES = (
    "retry",
    "fallback",
    "manual_review",
    "drop",
    "ignore",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class ErrorResolution:
    category: str
    resolution_mode: str
    retryable: bool


@dataclass
class RunRequest:
    source_type: str
    source_uri: str
    rating: str = "unknown"
    payload: Optional[Dict[str, Any]] = None
    # Required for non-manual runs: without it the bridge fails closed instead of
    # defaulting to the production knowledge base.
    kb_root: str | None = None


@dataclass
class RunResult:
    run_id: str
    status: str
    message: str


@dataclass
class StepResult:
    status: str
    output_ref: str
