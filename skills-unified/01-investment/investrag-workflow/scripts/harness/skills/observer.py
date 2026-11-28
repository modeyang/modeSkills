"""Skill invocation observer for step sidecar metrics."""

from __future__ import annotations

import uuid
from typing import Optional

from ..ledger import HarnessLedger
from ..models import utc_now_iso


class SkillObserver:
    def __init__(self, ledger: HarnessLedger):
        self.ledger = ledger

    def record(
        self,
        run_id: str,
        step_name: str,
        step_attempt: int,
        skill_name: str,
        status: str,
        call_role: str = "primary",
        skill_version: str = "v1",
        input_summary: Optional[str] = None,
        output_summary: Optional[str] = None,
        output_artifact_path: Optional[str] = None,
        error_type: Optional[str] = None,
        error_message: Optional[str] = None,
        retryable: bool = False,
        quality_flag: Optional[str] = None,
        started_at: Optional[str] = None,
        finished_at: Optional[str] = None,
    ) -> str:
        started = started_at or utc_now_iso()
        finished = finished_at or utc_now_iso()
        invocation_id = uuid.uuid4().hex
        duration_ms = _duration_ms(started, finished)
        self.ledger.record_skill_invocation(
            invocation_id=invocation_id,
            run_id=run_id,
            step_name=step_name,
            step_attempt=step_attempt,
            skill_name=skill_name,
            skill_version=skill_version,
            call_role=call_role,
            status=status,
            started_at=started,
            finished_at=finished,
            duration_ms=duration_ms,
            input_summary=input_summary,
            output_summary=output_summary,
            output_artifact_path=output_artifact_path,
            error_type=error_type,
            error_message=error_message,
            retryable=retryable,
            quality_flag=quality_flag,
        )
        return invocation_id


def _duration_ms(started_at: str, finished_at: str) -> int:
    import datetime as _dt

    start = _dt.datetime.fromisoformat(started_at)
    finish = _dt.datetime.fromisoformat(finished_at)
    return max(int((finish - start).total_seconds() * 1000), 0)
