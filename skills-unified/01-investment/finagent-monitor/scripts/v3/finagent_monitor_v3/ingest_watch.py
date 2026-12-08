#!/usr/bin/env python3
"""Candidate calendar-slot policy; no production source is trusted by default."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True, slots=True)
class IngestEvent:
    observed_at: datetime
    run_at: datetime  # explicit calendar slot, not an inferred start timestamp
    kind: str
    phase: str = "end"
    started_at: datetime | None = None
    source: str = "unknown"  # scheduled | manual | recovery | unknown


@dataclass(frozen=True, slots=True)
class Alert:
    reason: str
    first_at: datetime
    last_at: datetime


@dataclass(frozen=True, slots=True)
class Outcome:
    status: str  # unknown | pending | healthy | alert
    alert: Alert | None = None
    rearm_at: datetime | None = None


def assess(now: datetime, events: list[IngestEvent], *, schedule_verified: bool = False,
           interval: timedelta = timedelta(minutes=30), grace: timedelta = timedelta(minutes=5),
           max_run: timedelta = timedelta(minutes=30)) -> Outcome:
    """Assess the two most recent slots after grace, only with verified provenance.

    A caller must independently establish the schedule, continuous evidence coverage,
    and event origin. `schedule_verified` is an assertion, not a provenance mechanism.
    Running starts stay pending irrespective of duration; timeout needs separate evidence.
    """
    if not schedule_verified or now.tzinfo is None or now.utcoffset() is None:
        return Outcome("unknown")
    seconds = interval.total_seconds()
    if seconds <= 0 or grace < timedelta(0) or grace >= interval or max_run <= timedelta(0):
        return Outcome("unknown")
    now = now.astimezone(UTC)
    eligible = (now - grace).timestamp()
    last = datetime.fromtimestamp((eligible // seconds) * seconds, UTC)
    slots = (last - interval, last)
    rows = {slot: [] for slot in slots}
    for event in events:
        if (event.run_at.tzinfo is None or event.run_at.utcoffset() is None or
                event.observed_at.tzinfo is None or event.observed_at.utcoffset() is None):
            return Outcome("unknown")
        slot = event.run_at.astimezone(UTC)
        if slot not in rows:
            continue
        if event.source in {"manual", "recovery"}:
            continue
        if event.source != "scheduled" or event.phase not in {"start", "end"}:
            return Outcome("unknown")
        if event.observed_at.astimezone(UTC) > now:
            continue
        if (event.phase == "end" and event.kind not in {"success", "success_empty", "failure"}) or (
                event.phase == "start" and event.kind != "start"):
            return Outcome("unknown")
        rows[slot].append(event)
    states = []
    for slot in slots:
        ends = [event.kind for event in rows[slot] if event.phase == "end"]
        if len(set(ends)) > 1:
            return Outcome("unknown")
        if ends:
            states.append("failure" if ends[0] == "failure" else "success")
        elif rows[slot]:
            states.append("running")
        else:
            states.append("missed")
    if states == ["missed", "missed"]:
        return Outcome("alert", Alert("missed", *slots))
    if states in (["failure", "failure"], ["missed", "failure"]):
        return Outcome("alert", Alert("double_failure", *slots))
    if states[-1] == "success":
        return Outcome("healthy", rearm_at=now + interval)
    return Outcome("pending")
