"""Workflow harness orchestrator."""

from __future__ import annotations

import os
import uuid
from typing import Dict, Optional

from .bridges.workflow_steps import WorkflowStepBridge
from .ledger import HarnessLedger
from .models import RunRequest, RunResult, WORKFLOW_STEPS
from .retry import ErrorClassifier, RetryPolicy, should_retry
from .review_queue import ReviewQueue
from .state import RUN_STATUS_RUNNING
from .state import RUN_STATUS_SUCCEEDED
from .state import STEP_STATUS_FAILED
from .state import STEP_STATUS_SKIPPED
from .state import STEP_STATUS_PENDING
from .state import STEP_STATUS_RETRYING
from .state import STEP_STATUS_RUNNING
from .state import STEP_STATUS_SUCCESS


class HarnessOrchestrator:
    def __init__(self, ledger: HarnessLedger, bridge: WorkflowStepBridge, retry_policy: Optional[RetryPolicy] = None):
        self.ledger = ledger
        self.bridge = bridge
        self.retry_policy = retry_policy or RetryPolicy()
        self.review_queue = ReviewQueue(ledger)

    def run(self, request: RunRequest, fail_step: Optional[str] = None, fail_error: str = "") -> RunResult:
        run_id = self._new_run_id()
        self.ledger.create_run(
            run_id=run_id,
            source_type=request.source_type,
            source_uri=request.source_uri,
            rating=request.rating,
        )
        self.ledger.add_event(run_id, "run_created", "run created", {"source_type": request.source_type})

        for step in WORKFLOW_STEPS:
            self.ledger.create_step(run_id, step, attempt=1, status=STEP_STATUS_PENDING)

        return self._execute_steps(
            run_id=run_id,
            source_uri=request.source_uri,
            kb_root=request.kb_root,
            start_from=None,
            fail_step=fail_step,
            fail_error=fail_error,
        )

    def retry_run(self, run_id: str, kb_root: str | None = None) -> RunResult:
        run = self.ledger.get_run(run_id)
        if not run:
            raise KeyError(f"run not found: {run_id}")

        steps = self.ledger.list_steps(run_id)
        failed_step = None
        for step in WORKFLOW_STEPS:
            detail = next((s for s in steps if s["step_name"] == step), None)
            if not detail or detail["status"] not in (STEP_STATUS_SUCCESS, STEP_STATUS_SKIPPED):
                failed_step = step
                break

        if not failed_step:
            return RunResult(run_id=run_id, status=run["status"], message="no retry needed")

        self.ledger.update_run(run_id, status=RUN_STATUS_RUNNING, current_step=failed_step, increment_retry=True)
        self.ledger.add_event(run_id, "run_retry", "retry started", {"start_step": failed_step})

        return self._execute_steps(
            run_id=run_id,
            source_uri=run["source_uri"],
            kb_root=kb_root,
            start_from=failed_step,
            fail_step=None,
            fail_error="",
        )

    def _execute_steps(
        self,
        run_id: str,
        source_uri: str,
        kb_root: str | None,
        start_from: Optional[str],
        fail_step: Optional[str],
        fail_error: str,
    ) -> RunResult:
        self.ledger.update_run(run_id, status=RUN_STATUS_RUNNING, current_step=start_from or WORKFLOW_STEPS[0])
        run_meta = self.ledger.get_run(run_id) or {}
        run_rating = run_meta.get("rating", "unknown")
        run_source_type = run_meta.get("source_type", "manual")
        runtime_root = os.path.dirname(self.ledger.db_path)

        started = False if start_from else True
        step_results: Dict[str, str] = {}
        for step in WORKFLOW_STEPS:
            if start_from and step == start_from:
                started = True
            if not started:
                continue

            attempt = self.ledger.get_step_attempt(run_id, step)
            if attempt == 0:
                attempt = 1
                self.ledger.create_step(run_id, step, attempt=attempt, status=STEP_STATUS_PENDING)
            elif start_from and step != start_from:
                attempt += 1
                self.ledger.create_step(run_id, step, attempt=attempt, status=STEP_STATUS_PENDING)
            elif start_from and step == start_from:
                attempt += 1
                self.ledger.create_step(run_id, step, attempt=attempt, status=STEP_STATUS_PENDING)

            self.ledger.update_run(run_id, status=RUN_STATUS_RUNNING, current_step=step)
            self.ledger.update_step(run_id, step, attempt=attempt, status=STEP_STATUS_RUNNING, input_ref=source_uri)
            self.ledger.add_event(run_id, "step_started", f"{step} started", {"attempt": attempt})

            try:
                output = self.bridge.execute(
                    step,
                    {
                        "run_id": run_id,
                        "step_attempt": attempt,
                        "source_uri": source_uri,
                        "source_type": run_source_type,
                        "rating": run_rating,
                        "step_results": step_results,
                        "runtime_root": runtime_root,
                        "kb_root": kb_root,
                        "fail_step": fail_step,
                        "fail_error": fail_error,
                    },
                )
                step_status = output.status or STEP_STATUS_SUCCESS
                if step_status not in (STEP_STATUS_SUCCESS, STEP_STATUS_SKIPPED):
                    step_status = STEP_STATUS_SUCCESS

                self.ledger.update_step(
                    run_id,
                    step,
                    attempt=attempt,
                    status=step_status,
                    output_ref=output.output_ref,
                )
                step_results[step] = step_status
                event_type = "step_skipped" if step_status == STEP_STATUS_SKIPPED else "step_succeeded"
                self.ledger.add_event(run_id, event_type, f"{step} {step_status}", {"attempt": attempt})
            except Exception as exc:  # noqa: BLE001 - harness must capture all step failures
                resolution = ErrorClassifier.classify(str(exc))
                self.ledger.update_step(
                    run_id,
                    step,
                    attempt=attempt,
                    status=STEP_STATUS_FAILED,
                    error_category=resolution.category,
                    error_message=str(exc),
                    resolution_mode=resolution.resolution_mode,
                    retryable=resolution.retryable,
                )
                self.ledger.add_event(
                    run_id,
                    "step_failed",
                    f"{step} failed",
                    {
                        "attempt": attempt,
                        "category": resolution.category,
                        "resolution_mode": resolution.resolution_mode,
                    },
                )

                if should_retry(resolution.category, attempt, self.retry_policy.max_attempts):
                    self.ledger.update_step(run_id, step, attempt=attempt, status=STEP_STATUS_RETRYING)
                    self.ledger.add_event(run_id, "step_retrying", f"{step} retrying", {"attempt": attempt})
                    return self._execute_steps(
                        run_id,
                        source_uri,
                        kb_root,
                        start_from=step,
                        fail_step=fail_step,
                        fail_error=fail_error,
                    )

                if resolution.category == "JudgmentRequired":
                    self.review_queue.add(run_id, step, str(exc))
                    self.ledger.update_run(
                        run_id,
                        status="needs_review",
                        current_step=step,
                        error_category=resolution.category,
                        error_message=str(exc),
                        resolution_mode=resolution.resolution_mode,
                        needs_review_reason=str(exc),
                    )
                    return RunResult(run_id=run_id, status="needs_review", message=str(exc))

                self.ledger.update_run(
                    run_id,
                    status="failed",
                    current_step=step,
                    error_category=resolution.category,
                    error_message=str(exc),
                    resolution_mode=resolution.resolution_mode,
                )
                return RunResult(run_id=run_id, status="failed", message=str(exc))

        self.ledger.update_run(run_id, status=RUN_STATUS_SUCCEEDED, current_step=WORKFLOW_STEPS[-1])
        self.ledger.add_event(run_id, "run_succeeded", "run completed")
        return RunResult(run_id=run_id, status=RUN_STATUS_SUCCEEDED, message="run completed")

    @staticmethod
    def _new_run_id() -> str:
        return f"run_{uuid.uuid4().hex[:12]}"
