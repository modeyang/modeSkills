#!/usr/bin/env python3
"""纯函数：告警去重与自愈状态机（不发送通知、不调用 launchctl）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AlarmDecision:
    notify: bool
    reason: str


def notify_once(
    sent_at: float | None,
    now: float,
    window_seconds: float = 3600,
    clock_rollback: bool = False,
) -> AlarmDecision:
    """同一告警窗口内只通知一次；时钟回退按新告警处理。"""
    if sent_at is None or clock_rollback or now - sent_at >= window_seconds:
        return AlarmDecision(True, "send")
    return AlarmDecision(False, "suppressed")


def recovery_allowed(
    *,
    attempted: bool,
    running: bool,
    rearm_at: float | None,
    now: float,
    status: str = "unknown",
) -> tuple[bool, str]:
    """一次不健康 episode 最多尝试一次，且不得杀掉健康运行；重新武装后才允许再次自愈。"""
    if status != "alert":
        return False, "unverified_or_not_alert"
    if running:
        return False, "running"
    if rearm_at is not None and now >= rearm_at:
        return True, "rearmed"
    if attempted:
        return False, "already_attempted"
    return True, "first_attempt"
