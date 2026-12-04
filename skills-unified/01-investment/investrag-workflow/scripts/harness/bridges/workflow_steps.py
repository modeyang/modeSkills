"""Bridge layer that wraps external workflow executors with runtime observability.

This bridge is intentionally thin:
- It does not implement workflow business semantics.
- It only executes configured step commands and captures artifacts/metrics.
- When no step command is configured, it falls back to passive observation.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..models import StepResult
from ..skills.observer import SkillObserver

STEP_SKILL_MAP = {
    "ingest": "investrag-source-ingest",
    "verify": "MX_FinData",
    "extract": "investrag-extractor",
    "knowledge": "investrag-knowledge-writer",
    "signal": "investment-memory",
    "signal_push": "feishu-signal-pusher",
    "memory": "investment-memory",
    "log": "investrag-log-writer",
}

STEP_OUTPUT_FILE = {
    "ingest": "step1_ingest.json",
    "verify": "step2_verify.json",
    "extract": "step3_extract.json",
    "knowledge": "step4_knowledge.json",
    "signal": "step5_signal.json",
    "signal_push": "step6_signal_push.json",
    "memory": "step7_memory.json",
    "log": "step8_log.json",
}


class WorkflowStepBridge:
    def __init__(self, observer: SkillObserver):
        self.observer = observer

    def execute(self, step_name: str, context: Dict[str, Any]) -> StepResult:
        run_id = str(context["run_id"])
        step_attempt = int(context.get("step_attempt", 1))
        fail_step = context.get("fail_step")
        fail_error = str(context.get("fail_error", "deterministic failure"))
        source_uri = str(context.get("source_uri", ""))
        source_type = str(context.get("source_type", "manual"))
        rating = str(context.get("rating", "unknown")).upper()
        skill_name = STEP_SKILL_MAP.get(step_name, "unknown-skill")
        run_dir = self._run_dir(context)
        kb_root = self._resolve_kb_root(source_type, source_uri, run_dir, context)

        if fail_step == step_name:
            self.observer.record(
                run_id=run_id,
                step_name=step_name,
                step_attempt=step_attempt,
                skill_name=skill_name,
                status="failed",
                input_summary=source_uri,
                error_type="RuntimeError",
                error_message=fail_error,
                quality_flag="injected_failure",
            )
            raise RuntimeError(fail_error)

        if step_name == "ingest":
            return self._run_ingest(
                run_id=run_id,
                step_name=step_name,
                step_attempt=step_attempt,
                source_uri=source_uri,
                run_dir=run_dir,
                kb_root=kb_root,
                skill_name=skill_name,
            )

        command = self._resolve_step_command(step_name, context)
        if command:
            return self._run_external_step(
                run_id=run_id,
                step_name=step_name,
                step_attempt=step_attempt,
                source_uri=source_uri,
                rating=rating,
                run_dir=run_dir,
                kb_root=kb_root,
                skill_name=skill_name,
                command=command,
            )

        return self._run_passive_step(
            run_id=run_id,
            step_name=step_name,
            step_attempt=step_attempt,
            source_uri=source_uri,
            run_dir=run_dir,
            kb_root=kb_root,
            skill_name=skill_name,
        )

    def _run_ingest(
        self,
        *,
        run_id: str,
        step_name: str,
        step_attempt: int,
        source_uri: str,
        run_dir: Path,
        kb_root: Path,
        skill_name: str,
    ) -> StepResult:
        payload = {
            "status": "success",
            "source_uri": source_uri,
            "source_path": str(self._resolve_source_path(source_uri) or ""),
            "kb_root": str(kb_root),
            "mode": "metadata_only",
        }
        out = run_dir / STEP_OUTPUT_FILE[step_name]
        self._write_json(out, payload)
        self.observer.record(
            run_id=run_id,
            step_name=step_name,
            step_attempt=step_attempt,
            skill_name=skill_name,
            status="success",
            call_role="observer",
            input_summary=source_uri,
            output_summary="ingest-metadata-captured",
            output_artifact_path=str(out),
            quality_flag="passive_observation",
        )
        return StepResult(status="success", output_ref=str(out))

    def _run_external_step(
        self,
        *,
        run_id: str,
        step_name: str,
        step_attempt: int,
        source_uri: str,
        rating: str,
        run_dir: Path,
        kb_root: Path,
        skill_name: str,
        command: str,
    ) -> StepResult:
        env = os.environ.copy()
        env["INVESTRAG_RUN_ID"] = run_id
        env["INVESTRAG_STEP_NAME"] = step_name
        env["INVESTRAG_STEP_ATTEMPT"] = str(step_attempt)
        env["INVESTRAG_SOURCE_URI"] = source_uri
        env["INVESTRAG_RATING"] = rating
        env["INVESTRAG_RUN_DIR"] = str(run_dir)
        env["INVESTRAG_RUNTIME_ROOT"] = str(run_dir.parent.parent)
        env["INVESTRAG_KB_ROOT"] = str(kb_root)

        process = subprocess.run(
            shlex.split(command),
            text=True,
            capture_output=True,
            env=env,
            cwd=str(kb_root if kb_root.exists() else run_dir),
        )
        stdout = (process.stdout or "").strip()
        stderr = (process.stderr or "").strip()

        if process.returncode != 0:
            err = stderr or stdout or f"step command failed: {step_name}"
            self.observer.record(
                run_id=run_id,
                step_name=step_name,
                step_attempt=step_attempt,
                skill_name=skill_name,
                status="failed",
                call_role="primary",
                input_summary=source_uri,
                error_type="RuntimeError",
                error_message=err[:1000],
                quality_flag="executor_failed",
            )
            raise RuntimeError(err)

        parsed = self._parse_step_stdout(stdout)
        status = str(parsed.get("status", "success")).lower()
        if status not in ("success", "skipped"):
            status = "success"

        out = run_dir / STEP_OUTPUT_FILE[step_name]
        payload = {
            "status": status,
            "mode": "external_command",
            "command": command,
            "summary": str(parsed.get("summary") or parsed.get("message") or stdout[:500]),
            "output_ref": str(parsed.get("output_ref", "")),
            "artifacts": parsed.get("artifacts", []),
            "raw_stdout": stdout[:2000],
            "raw_stderr": stderr[:2000],
        }
        self._write_json(out, payload)

        observed_skill = str(parsed.get("skill_name", skill_name))
        output_artifact = str(parsed.get("output_ref", "") or out)
        output_summary = str(payload["summary"] or f"{step_name}-{status}")
        self.observer.record(
            run_id=run_id,
            step_name=step_name,
            step_attempt=step_attempt,
            skill_name=observed_skill,
            status=status,
            call_role="primary",
            input_summary=source_uri,
            output_summary=output_summary,
            output_artifact_path=output_artifact,
            quality_flag=str(parsed.get("quality_flag", "ok")),
        )
        return StepResult(status=status, output_ref=str(out))

    def _run_passive_step(
        self,
        *,
        run_id: str,
        step_name: str,
        step_attempt: int,
        source_uri: str,
        run_dir: Path,
        kb_root: Path,
        skill_name: str,
    ) -> StepResult:
        observed = self._observe_step_output(step_name, source_uri=source_uri, run_dir=run_dir, kb_root=kb_root)
        out = run_dir / STEP_OUTPUT_FILE[step_name]
        self._write_json(out, observed)

        status = str(observed.get("status", "skipped"))
        output_summary = str(observed.get("summary", "adapter-not-configured"))
        output_artifact = str(observed.get("output_ref", "") or out)
        self.observer.record(
            run_id=run_id,
            step_name=step_name,
            step_attempt=step_attempt,
            skill_name=skill_name,
            status=status,
            call_role="observer",
            input_summary=source_uri,
            output_summary=output_summary,
            output_artifact_path=output_artifact,
            quality_flag=str(observed.get("quality_flag", "adapter_not_configured")),
        )
        return StepResult(status=status, output_ref=str(out))

    def _observe_step_output(self, step_name: str, *, source_uri: str, run_dir: Path, kb_root: Path) -> Dict[str, Any]:
        if step_name == "extract":
            source_path = self._resolve_source_path(source_uri)
            extracted_path = self._resolve_extracted_path(source_path, kb_root, run_dir)
            if extracted_path.exists():
                return {
                    "status": "success",
                    "mode": "passive_observation",
                    "summary": f"observed-extracted:{extracted_path}",
                    "output_ref": str(extracted_path),
                    "artifacts": [str(extracted_path)],
                    "quality_flag": "observed_existing_artifact",
                }
            return {
                "status": "skipped",
                "mode": "passive_observation",
                "summary": "extract-command-not-configured",
                "output_ref": "",
                "artifacts": [],
                "quality_flag": "adapter_not_configured",
            }

        inferred = run_dir / STEP_OUTPUT_FILE[step_name]
        if inferred.exists():
            return {
                "status": "success",
                "mode": "passive_observation",
                "summary": f"observed-step-output:{inferred}",
                "output_ref": str(inferred),
                "artifacts": [str(inferred)],
                "quality_flag": "observed_existing_artifact",
            }

        return {
            "status": "skipped",
            "mode": "passive_observation",
            "summary": f"{step_name}-command-not-configured",
            "output_ref": "",
            "artifacts": [],
            "quality_flag": "adapter_not_configured",
        }

    def _resolve_step_command(self, step_name: str, context: Dict[str, Any]) -> Optional[str]:
        commands = context.get("step_commands")
        if isinstance(commands, dict):
            candidate = commands.get(step_name)
            if candidate:
                return str(candidate)
        env_key = f"INVESTRAG_STEP_CMD_{step_name.upper()}"
        value = os.environ.get(env_key, "").strip()
        return value or None

    def _run_dir(self, context: Dict[str, Any]) -> Path:
        run_id = str(context.get("run_id", "run_unknown"))
        runtime_root = Path(str(context.get("runtime_root", ""))).resolve() if context.get("runtime_root") else None
        if runtime_root is None:
            raise ValueError("runtime_root is required in step context")
        run_dir = runtime_root / "exports" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _resolve_kb_root(self, source_type: str, source_uri: str, run_dir: Path, context: Dict[str, Any]) -> Path:
        override = context.get("kb_root")
        if override:
            return Path(str(override))
        if source_type == "manual" or source_uri.startswith("manual://"):
            mock_root = run_dir / "mock_investrag"
            mock_root.mkdir(parents=True, exist_ok=True)
            return mock_root
        # Isolation guard: a non-manual run without an explicit kb_root used to fall
        # back to the production KNOWLEDGE_BASE_ROOT, letting validation runs with
        # external step commands (e.g. log_writer.py) write production log.md.
        # Fail closed instead — callers must state the KB root explicitly.
        raise ValueError(
            "kb_root override is required for non-manual runs; refusing to fall back "
            "to the production knowledge base (isolation guard)"
        )

    def _resolve_source_path(self, source_uri: str) -> Optional[Path]:
        if source_uri.startswith("file://"):
            candidate = Path(source_uri[7:])
            return candidate if candidate.exists() else None
        if source_uri.startswith("manual://"):
            return None
        candidate = Path(source_uri)
        if candidate.exists():
            return candidate
        return None

    def _resolve_extracted_path(self, source_path: Optional[Path], kb_root: Path, run_dir: Path) -> Path:
        if source_path and "01_sources/extracted" in source_path.as_posix():
            return source_path
        if source_path and "01_sources/raw/transcripts" in source_path.as_posix():
            return kb_root / "01_sources" / "extracted" / f"{source_path.stem}_extracted.md"
        return run_dir / "step3_extracted.md"

    def _parse_step_stdout(self, stdout: str) -> Dict[str, Any]:
        if not stdout:
            return {}
        try:
            parsed = json.loads(stdout)
            if isinstance(parsed, dict):
                return parsed
            return {"summary": str(parsed)}
        except json.JSONDecodeError:
            return {"summary": stdout}

    def _write_json(self, path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=True, indent=2)
