#!/usr/bin/env python3
"""纯函数：判定两周期内 FinAgent ingest 的计划未运行与连续失败。

不读生产状态、不发通知、不执行 launchctl；仅供独立巡检模块调用与隔离测试。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True, slots=True)
class IngestEvent:
    observed_at: datetime
    run_at: datetime
    kind: str
    phase: str = "end"  # start | end
    started_at: datetime | None = None  # 长运行结束事件保留原始计划启动时刻


@dataclass(frozen=True, slots=True)
class Alert:
    reason: str
    first_at: datetime
    last_at: datetime


@dataclass(frozen=True, slots=True)
class Outcome:
    alert: Alert | None
    rearm_at: datetime | None


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def assess(
    now: datetime,
    events: list[IngestEvent],
    *,
    interval: timedelta = timedelta(minutes=30),
    grace: timedelta = timedelta(minutes=5),
    max_run: timedelta = timedelta(minutes=30),
) -> Outcome:
    """在 now 处按最晚两个计划点判定断流。

    event 的 run_at 必须来自计划启动记录；成功空批 kind='success_empty' 与
    kind='success' 同样算成功。manual kickstart、补采等 run_at 不落在计划点的
    记录必须排除，否则人工补采会掩盖计划未运行。
    """
    current = _aware(now)
    expected = current - grace
    slots = [expected - interval, expected]
    started: dict[datetime, list[IngestEvent]] = defaultdict(list)
    ended: dict[datetime, list[IngestEvent]] = defaultdict(list)
    for event in events:
        run_at = _aware(event.run_at)
        for slot in slots:
            # 只接受启动时刻落在计划容差内的记录，人工补采必须显式排除。
            if abs((run_at - slot).total_seconds()) <= grace.total_seconds():
                (started if event.phase == "start" else ended)[slot].append(event)
                break
        else:
            # 长运行结束时间可能晚于本轮窗口；只有提供原始启动时刻的事件可归因。
            if event.phase != "end" or event.started_at is None:
                raise ValueError("manual backfill or long-running event lacks planned run identity")
            origin = _aware(event.started_at)
            if origin > run_at or run_at - origin > max_run:
                raise ValueError("manual backfill or long-running event lacks planned run identity")
            match = next((slot for slot in slots if abs((origin - slot).total_seconds()) <= grace.total_seconds()), None)
            if match is None:
                raise ValueError("manual backfill or long-running event lacks planned run identity")
            ended[match].append(event)
    long_running: dict[datetime, bool] = {}
    for slot in slots:
        ends = ended[slot]
        long_running[slot] = any(
            _aware(end.observed_at) - _aware(end.started_at or end.run_at) > max_run for end in ends
        )
    grouped: dict[str, list[IngestEvent]] = {kind: [] for kind in ("missed", "double_failure")}
    for slot in slots:
        if long_running[slot]:
            continue
        matches = started[slot] or ended[slot]
        if not matches:
            grouped["missed"].append(IngestEvent(current, slot, "missed"))
        elif not any(event.kind in {"success", "success_empty"} for event in matches):
            grouped["double_failure"].append(IngestEvent(current, slot, "double_failure"))
    for reason, rows in grouped.items():
        if len(rows) >= 2 or (reason == "double_failure" and grouped["missed"] and rows):
            return Outcome(Alert(reason, rows[0].observed_at, rows[-1].observed_at), None)
    if not any(long_running.values()) and any(event.kind in {"success", "success_empty"} for event in events):
        return Outcome(None, current + interval)
    return Outcome(None, None)
