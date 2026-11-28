"""State machine helpers for run and step lifecycle."""

from __future__ import annotations

from typing import Dict, Set

RUN_STATUS_QUEUED = "queued"
RUN_STATUS_RUNNING = "running"
RUN_STATUS_SUCCEEDED = "succeeded"
RUN_STATUS_PARTIAL_FAILED = "partial_failed"
RUN_STATUS_FAILED = "failed"
RUN_STATUS_CANCELLED = "cancelled"
RUN_STATUS_NEEDS_REVIEW = "needs_review"

STEP_STATUS_PENDING = "pending"
STEP_STATUS_RUNNING = "running"
STEP_STATUS_SUCCESS = "success"
STEP_STATUS_FAILED = "failed"
STEP_STATUS_SKIPPED = "skipped"
STEP_STATUS_RETRYING = "retrying"
STEP_STATUS_BLOCKED = "blocked"

RUN_TRANSITIONS: Dict[str, Set[str]] = {
    RUN_STATUS_QUEUED: {RUN_STATUS_RUNNING, RUN_STATUS_CANCELLED},
    RUN_STATUS_RUNNING: {
        RUN_STATUS_SUCCEEDED,
        RUN_STATUS_PARTIAL_FAILED,
        RUN_STATUS_FAILED,
        RUN_STATUS_NEEDS_REVIEW,
        RUN_STATUS_CANCELLED,
    },
    RUN_STATUS_PARTIAL_FAILED: {RUN_STATUS_RUNNING, RUN_STATUS_NEEDS_REVIEW, RUN_STATUS_FAILED},
    RUN_STATUS_FAILED: {RUN_STATUS_RUNNING},
    RUN_STATUS_NEEDS_REVIEW: {RUN_STATUS_RUNNING, RUN_STATUS_FAILED},
    RUN_STATUS_SUCCEEDED: set(),
    RUN_STATUS_CANCELLED: set(),
}

STEP_TRANSITIONS: Dict[str, Set[str]] = {
    STEP_STATUS_PENDING: {STEP_STATUS_RUNNING, STEP_STATUS_SKIPPED, STEP_STATUS_BLOCKED},
    STEP_STATUS_RUNNING: {STEP_STATUS_SUCCESS, STEP_STATUS_FAILED, STEP_STATUS_RETRYING, STEP_STATUS_BLOCKED},
    STEP_STATUS_RETRYING: {STEP_STATUS_RUNNING, STEP_STATUS_FAILED},
    STEP_STATUS_FAILED: {STEP_STATUS_RETRYING, STEP_STATUS_BLOCKED},
    STEP_STATUS_BLOCKED: {STEP_STATUS_RUNNING, STEP_STATUS_SKIPPED},
    STEP_STATUS_SUCCESS: set(),
    STEP_STATUS_SKIPPED: set(),
}


def can_transition_run(current: str, new: str) -> bool:
    return new in RUN_TRANSITIONS.get(current, set())


def can_transition_step(current: str, new: str) -> bool:
    return new in STEP_TRANSITIONS.get(current, set())


def transition_run(current: str, new: str) -> str:
    if current == new:
        return new
    if not can_transition_run(current, new):
        raise ValueError(f"invalid run status transition: {current} -> {new}")
    return new


def transition_step(current: str, new: str) -> str:
    if current == new:
        return new
    if not can_transition_step(current, new):
        raise ValueError(f"invalid step status transition: {current} -> {new}")
    return new
