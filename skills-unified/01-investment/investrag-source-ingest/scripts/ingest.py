from __future__ import annotations

from dataclasses import dataclass
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from datetime import datetime, timezone

try:
    from investrag_source_ingest_executors import ExecutionPlan, ExecutionStep, build_execution_plan
    from investrag_source_ingest_models import IngestRequest, ProviderResult
    from investrag_source_ingest_providers import provider_status, resolve_provider
except ModuleNotFoundError:
    from executors import ExecutionPlan, ExecutionStep, build_execution_plan
    from models import IngestRequest, ProviderResult
    from providers import provider_status, resolve_provider

try:
    from scripts.raw_writer import render_raw_markdown
except ModuleNotFoundError:
    from raw_writer import render_raw_markdown

try:
    from scripts.cleaners import clean_content
except ModuleNotFoundError:
    from cleaners import clean_content


_LOW_SIGNAL_EXACT = {
    "公告",
    "notice",
    "loading",
    "加载中",
    "点击查看全文",
    "打开app查看",
    "open in app",
}

_DOMAIN_STRATEGY_HINTS: dict[str, tuple[str, ...]] = {
    "news.10jqka.com.cn": (
        "cli:opencli web read",
        "agent:browser",
        "cli:summarize --extract",
        "skill:jina-reader",
    ),
}

_COMMAND_TIMEOUT_DEFAULT_SEC = 90
_COMMAND_RETRY_DEFAULT = 0


@dataclass(frozen=True)
class SingleIngestResult:
    written: Path
    provider: ProviderResult
    execution_plan: ExecutionPlan

    @property
    def path(self) -> Path:
        return self.written

    def __fspath__(self) -> str:
        return str(self.written)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.written, name)


@dataclass(frozen=True)
class BatchIngestResult:
    source: IngestRequest | Mapping[str, Any] | str
    success: bool
    result: SingleIngestResult | None = None
    error: Exception | None = None

    @property
    def path(self) -> Path | None:
        return self.result.path if self.result is not None else None

    @property
    def provider(self) -> ProviderResult | None:
        return self.result.provider if self.result is not None else None


def ingest_one(
    source: IngestRequest | Mapping[str, Any] | str | None = None,
    *,
    output_root: Path | str | None = None,
    output_dir: Path | str | None = None,
    executor: Any | None = None,
    source_hint: str | None = None,
    mode: str = "single",
    write_to_investrag: bool = True,
    clean_mode: str = "light",
    context: str | None = None,
    tags: list[str] | None = None,
) -> SingleIngestResult:
    ingest_request = _coerce_request(
        source,
        source_hint=source_hint,
        mode=mode,
        write_to_investrag=write_to_investrag,
        context=context,
        tags=tags,
    )
    provider = resolve_provider(ingest_request.source, ingest_request.source_hint)
    execution_plan = build_execution_plan(provider.id)
    executor_fn = executor or default_executor
    candidate_steps = _prioritize_execution_steps(
        provider_id=provider.id,
        source=ingest_request.source,
        steps=_execution_candidates(execution_plan),
    )
    payload: dict[str, Any] | None = None
    attempted_steps: list[dict[str, Any]] = []
    last_error: Exception | None = None
    status = ""
    for step in candidate_steps:
        candidate_provider, candidate_plan, candidate_step = _execution_context(
            ingest_request,
            provider,
            execution_plan,
            step,
        )
        candidate_status = provider_status(candidate_provider.id)
        attempted_steps.append(
            {
                "provider_id": candidate_provider.id,
                "requested_step": _execution_step_descriptor(step),
                "executed_step": _execution_step_descriptor(candidate_step),
            }
        )
        try:
            raw_payload = executor_fn(
                request=ingest_request,
                provider=candidate_provider,
                execution_plan=candidate_plan,
                step=candidate_step,
            )
        except Exception as exc:  # pragma: no cover - exercised by fallback test
            last_error = exc
            continue
        try:
            payload = _normalize_payload(
                raw_payload,
                ingest_request,
                candidate_provider.id,
                candidate_status,
                candidate_plan,
            )
            _validate_payload_quality(
                payload,
                provider_id=candidate_provider.id,
                source=ingest_request.source,
                step=candidate_step,
            )
        except Exception as exc:
            last_error = exc
            attempted_steps[-1]["quality_rejected"] = str(exc)
            continue
        payload["selected_step"] = _execution_step_descriptor(candidate_step)
        payload["attempted_steps"] = attempted_steps
        _remember_successful_step(
            provider_id=candidate_provider.id,
            source=ingest_request.source,
            step=candidate_step,
        )
        provider = candidate_provider
        status = candidate_status
        execution_plan = candidate_plan
        break
    if payload is None:
        if last_error is not None:
            raise last_error
        raise RuntimeError("No execution candidates available")

    payload = _apply_content_cleaning(payload, provider.id, clean_mode)
    target_root = output_root if output_root is not None else output_dir
    path = _write_raw_markdown(payload, ingest_request, provider.id, status, execution_plan, target_root)
    provider_result = ProviderResult(
        provider_id=provider.id,
        status=status,
        payload={
            "path": str(path),
            "selected_step": payload["selected_step"],
            "attempted_steps": attempted_steps,
            "execution_plan": _execution_plan_descriptor(execution_plan),
            **payload,
        },
    )
    return SingleIngestResult(written=path, provider=provider_result, execution_plan=execution_plan)


def ingest_many(
    sources: Iterable[IngestRequest | Mapping[str, Any] | str],
    *,
    output_root: Path | str | None = None,
    output_dir: Path | str | None = None,
    executor: Any | None = None,
    source_hint: str | None = None,
    mode: str = "batch",
    write_to_investrag: bool = True,
    clean_mode: str = "light",
    context: str | None = None,
    tags: list[str] | None = None,
    fail_fast: bool = False,
) -> list[BatchIngestResult]:
    results: list[BatchIngestResult] = []
    for source in sources:
        try:
            result = ingest_one(
                source=source,
                output_root=output_root,
                output_dir=output_dir,
                executor=executor,
                source_hint=source_hint,
                mode=mode,
                write_to_investrag=write_to_investrag,
                clean_mode=clean_mode,
                context=context,
                tags=tags,
            )
        except Exception as exc:
            batch_result = BatchIngestResult(source=source, success=False, error=exc)
            results.append(batch_result)
            if fail_fast:
                raise
            continue
        results.append(BatchIngestResult(source=source, success=True, result=result))
    return results


def default_executor(
    *,
    request: IngestRequest,
    provider: Any,
    execution_plan: ExecutionPlan,
    step: ExecutionStep | None = None,
) -> dict[str, Any]:
    selected_step = step or _select_execution_step(provider.id, execution_plan)
    runtime_payload = _execute_step_runtime(
        request=request,
        provider_id=provider.id,
        step=selected_step,
    )
    runtime_payload.setdefault("title", _default_title(request, provider.id))
    runtime_payload.setdefault("author", "")
    runtime_payload.setdefault("source_type", provider.id)
    runtime_payload.setdefault("source_url", request.source)
    runtime_payload.setdefault("content", request.context or request.source)
    runtime_payload.setdefault("content_kind", "text")
    runtime_payload["provider_status"] = provider_status(provider.id)
    runtime_payload["selected_step"] = _execution_step_descriptor(selected_step)
    return runtime_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ingest")
    parser.add_argument("source", nargs="?")
    parser.add_argument("--source", dest="source_opt")
    parser.add_argument("--source-hint")
    parser.add_argument("--output-root")
    parser.add_argument("--output-dir")
    parser.add_argument("--clean-mode", choices=("off", "light", "aggressive"), default="light")
    args = parser.parse_args(argv)
    source_value = args.source_opt or args.source
    if not source_value:
        parser.error("source is required (positional or --source)")

    result = ingest_one(
        source=source_value,
        source_hint=args.source_hint,
        clean_mode=args.clean_mode,
        output_root=Path(args.output_root) if args.output_root else (Path(args.output_dir) if args.output_dir else None),
    )
    print(result.path)
    return 0


def _coerce_request(
    source: IngestRequest | Mapping[str, Any] | str | None,
    *,
    source_hint: str | None,
    mode: str,
    write_to_investrag: bool,
    context: str | None,
    tags: list[str] | None,
) -> IngestRequest:
    if isinstance(source, IngestRequest):
        return source
    if isinstance(source, Mapping):
        return IngestRequest(
            source=str(source["source"]),
            source_hint=source.get("source_hint", source_hint),
            mode=source.get("mode", mode),
            write_to_investrag=_coerce_bool(source.get("write_to_investrag", write_to_investrag), write_to_investrag),
            context=source.get("context", context),
            tags=list(source.get("tags", tags or []) or []),
        )
    if source is None:
        raise TypeError("source is required")
    return IngestRequest(
        source=str(source),
        source_hint=source_hint,
        mode=mode,
        write_to_investrag=write_to_investrag,
        context=context,
        tags=list(tags or []),
    )


def _normalize_payload(
    payload: Any,
    request: IngestRequest,
    provider_id: str,
    status: str,
    execution_plan: ExecutionPlan,
) -> dict[str, Any]:
    if isinstance(payload, ProviderResult):
        normalized: dict[str, Any] = dict(payload.payload)
    elif isinstance(payload, Mapping):
        normalized = dict(payload)
    else:
        normalized = {"content": str(payload)}

    normalized.setdefault("title", _default_title(request, provider_id))
    normalized.setdefault("author", "")
    normalized.setdefault("source_type", provider_id)
    normalized.setdefault("source_url", request.source)
    normalized.setdefault("content", "")
    normalized.setdefault("content_kind", "text")
    normalized["provider_status"] = status
    normalized["execution_plan"] = _execution_plan_descriptor(execution_plan)
    if "selected_step" not in normalized:
        normalized["selected_step"] = _selected_step_descriptor(provider_id, status, execution_plan)
    return normalized


def _write_raw_markdown(
    payload: dict[str, Any],
    request: IngestRequest,
    provider_id: str,
    status: str,
    execution_plan: ExecutionPlan,
    output_dir: Path | str | None,
) -> Path:
    target_dir = Path(output_dir) if output_dir is not None else Path.cwd()
    target_dir.mkdir(parents=True, exist_ok=True)
    path = _collision_safe_path(target_dir / f"{_slugify(provider_id)}-{_slugify(request.source)}.md")
    notes = [
        f"provider_status={status}",
        f"selected_step={payload.get('selected_step') or _selected_step_descriptor(provider_id, status, execution_plan)}",
    ]
    extra_notes = payload.get("extraction_notes")
    if isinstance(extra_notes, str) and extra_notes.strip():
        notes.append(extra_notes.strip())
    elif isinstance(extra_notes, list):
        notes.extend(str(item).strip() for item in extra_notes if str(item).strip())

    markdown = render_raw_markdown(
        title=str(payload.get("title") or request.source),
        source_type=str(payload.get("source_type") or provider_id),
        source_url=str(payload.get("source_url") or request.source),
        author=str(payload.get("author") or ""),
        content=str(payload.get("content") or ""),
        provider_id=provider_id,
        ingest_mode=request.mode,
        content_kind=str(payload.get("content_kind") or "text"),
        extraction_notes=notes,
    )
    path.write_text(markdown, encoding="utf-8")
    return path


def _select_execution_step(provider_id: str, execution_plan: ExecutionPlan) -> ExecutionStep:
    if provider_status(provider_id) == "enabled":
        return execution_plan.primary
    if execution_plan.fallbacks:
        return execution_plan.fallbacks[0]
    return execution_plan.primary


def _selected_step_descriptor(provider_id: str, status: str, execution_plan: ExecutionPlan) -> dict[str, Any]:
    step = execution_plan.primary if status == "enabled" else (execution_plan.fallbacks[0] if execution_plan.fallbacks else execution_plan.primary)
    return _execution_step_descriptor(step)


def _execution_candidates(execution_plan: ExecutionPlan) -> tuple[ExecutionStep, ...]:
    return (execution_plan.primary, *execution_plan.fallbacks)


def _prioritize_execution_steps(
    *,
    provider_id: str,
    source: str,
    steps: tuple[ExecutionStep, ...],
) -> tuple[ExecutionStep, ...]:
    if provider_id != "generic_url" or len(steps) <= 1:
        return steps
    domain = _extract_domain(source)
    if not domain:
        return steps

    preferred_keys: list[str] = []
    memory = _load_domain_memory()
    learned_key = (
        (memory.get(provider_id) or {}).get(domain)
        if isinstance(memory.get(provider_id), dict)
        else None
    )
    if isinstance(learned_key, str) and learned_key:
        preferred_keys.append(learned_key)
    preferred_keys.extend(_DOMAIN_STRATEGY_HINTS.get(domain, ()))

    if not preferred_keys:
        return steps

    key_priority: dict[str, int] = {}
    for index, key in enumerate(preferred_keys):
        key_priority.setdefault(key, index)

    def sort_key(item: tuple[int, ExecutionStep]) -> tuple[int, int]:
        original_idx, step = item
        step_key = _execution_step_key(step)
        priority = key_priority.get(step_key, 10_000 + original_idx)
        return priority, original_idx

    ordered = [step for _, step in sorted(enumerate(steps), key=sort_key)]
    return tuple(ordered)


def _execution_context(
    request: IngestRequest,
    provider: Any,
    execution_plan: ExecutionPlan,
    step: ExecutionStep,
) -> tuple[Any, ExecutionPlan, ExecutionStep]:
    if step.kind == "provider" and step.target:
        candidate_provider = resolve_provider(request.source, step.target)
        candidate_plan = build_execution_plan(candidate_provider.id)
        return candidate_provider, candidate_plan, candidate_plan.primary
    return provider, execution_plan, step


def _execution_step_descriptor(step: ExecutionStep) -> dict[str, Any]:
    return {
        "kind": step.kind,
        "target": step.target,
        "command": list(step.command),
        "wrapper": step.wrapper,
        "optional": step.optional,
        "notes": step.notes,
    }


def _execution_step_key(step: ExecutionStep) -> str:
    if step.kind == "cli":
        if step.command[:3] == ("opencli", "web", "read"):
            return "cli:opencli web read"
        if step.command[:2] == ("summarize", "--extract"):
            return "cli:summarize --extract"
        return f"cli:{' '.join(step.command)}".strip()
    if step.kind == "agent":
        return f"agent:{step.target or ''}".strip(":")
    if step.kind == "skill":
        return f"skill:{step.target or ''}".strip(":")
    if step.kind == "provider":
        return f"provider:{step.target or ''}".strip(":")
    return step.kind


def _execution_plan_descriptor(execution_plan: ExecutionPlan) -> dict[str, Any]:
    return {
        "provider_id": execution_plan.provider_id,
        "primary": _execution_step_descriptor(execution_plan.primary),
        "fallbacks": [_execution_step_descriptor(step) for step in execution_plan.fallbacks],
        "optional_followups": [_execution_step_descriptor(step) for step in execution_plan.optional_followups],
    }


def _default_title(request: IngestRequest, provider_id: str) -> str:
    if request.context:
        stripped = request.context.strip()
        if stripped:
            first_line = stripped.splitlines()[0].strip()
            if first_line:
                return first_line
    return provider_id.replace("_", " ").title()


def _slugify(value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return slug or "source"


def _collision_safe_path(path: Path) -> Path:
    if not path.exists():
        return path
    suffix = path.suffix
    stem = path.stem
    parent = path.parent
    index = 2
    while True:
        candidate = parent / f"{stem}-{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _coerce_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
    return bool(value)


def _validate_payload_quality(
    payload: dict[str, Any],
    *,
    provider_id: str,
    source: str,
    step: ExecutionStep,
) -> None:
    content = str(payload.get("content") or "")
    stripped = content.strip()
    notes: list[str] = []
    if stripped:
        line_count = len([line for line in stripped.splitlines() if line.strip()])
    else:
        line_count = 0
    notes.append(f"content_chars={len(stripped)}")
    notes.append(f"content_lines={line_count}")
    notes.append(f"step_key={_execution_step_key(step)}")

    if provider_id == "generic_url":
        collapsed = " ".join(stripped.split()).lower()
        if not stripped:
            raise RuntimeError("quality gate rejected generic_url content: empty output")
        if len(collapsed) <= 20 and collapsed in _LOW_SIGNAL_EXACT:
            raise RuntimeError(f"quality gate rejected generic_url content: low-signal marker ({collapsed})")
        if len(stripped) < 8:
            raise RuntimeError("quality gate rejected generic_url content: too short")

    payload.setdefault("extraction_notes", [])
    if isinstance(payload["extraction_notes"], list):
        payload["extraction_notes"].extend(notes)
    else:
        payload["extraction_notes"] = notes


def _remember_successful_step(*, provider_id: str, source: str, step: ExecutionStep) -> None:
    if provider_id != "generic_url":
        return
    domain = _extract_domain(source)
    if not domain:
        return
    memory = _load_domain_memory()
    provider_bucket = memory.setdefault(provider_id, {})
    if not isinstance(provider_bucket, dict):
        provider_bucket = {}
        memory[provider_id] = provider_bucket
    provider_bucket[domain] = _execution_step_key(step)
    provider_bucket[f"{domain}__updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_domain_memory(memory)


def _extract_domain(source: str) -> str:
    parsed = urlparse(source)
    host = (parsed.netloc or "").strip().lower()
    if not host:
        return ""
    if "@" in host:
        host = host.split("@", 1)[1]
    if ":" in host:
        host = host.split(":", 1)[0]
    return host


def _domain_memory_file() -> Path:
    custom = os.getenv("INVESTRAG_SOURCE_INGEST_MEMORY_FILE", "").strip()
    if custom:
        return Path(custom)
    return Path.home() / ".hermes" / "runtime" / "investrag-source-ingest-domain-memory.json"


def _load_domain_memory() -> dict[str, Any]:
    path = _domain_memory_file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if isinstance(data, dict):
        return data
    return {}


def _save_domain_memory(memory: dict[str, Any]) -> None:
    path = _domain_memory_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(path)


def _apply_content_cleaning(payload: dict[str, Any], provider_id: str, clean_mode: str) -> dict[str, Any]:
    original_content = str(payload.get("content") or "")
    cleaned_content, notes = clean_content(provider_id, original_content, mode=clean_mode)
    payload["content"] = cleaned_content
    if cleaned_content != original_content and original_content:
        payload["raw_content"] = original_content
    if notes:
        payload.setdefault("extraction_notes", [])
        if isinstance(payload["extraction_notes"], list):
            payload["extraction_notes"].extend(notes)
        else:
            payload["extraction_notes"] = notes
    return payload


def _execute_step_runtime(*, request: IngestRequest, provider_id: str, step: ExecutionStep) -> dict[str, Any]:
    if step.kind == "cli":
        if step.command[:3] == ("opencli", "web", "read"):
            return _run_opencli_web_read(request.source, provider_id, request)
        if step.command[:1] == ("blogwatcher-cli",) or step.command[:1] == ("blogwatcher",):
            return _run_rss_feed(request.source, provider_id, request)
        command = _build_cli_command(step, request, provider_id)
        result = _run_command(command)
        content = _extract_content_from_command_output(command, result.stdout)
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": content,
            "content_kind": "text",
            "execution_command": command,
        }
    if step.kind == "skill":
        return _execute_skill_adapter(request=request, provider_id=provider_id, step=step)
    if step.kind == "agent":
        return _execute_agent_step(request=request, provider_id=provider_id, step=step)
    if step.kind == "provider":
        return _execute_provider_adapter(request=request, provider_id=provider_id, step=step)
    raise RuntimeError(f"Unsupported execution step kind: {step.kind}")


def _execute_agent_step(*, request: IngestRequest, provider_id: str, step: ExecutionStep) -> dict[str, Any]:
    """Execute browser-based extraction via mcp_delegate_task subagent.
    
    The subagent calls mcp_browser_navigate + mcp_browser_snapshot (full) and returns
    a JSON payload with title, content, and url.
    
    Falls back to summarize if the agent runtime is unavailable (e.g. running in a
    subprocess without MCP tool access).
    """
    import json
    try:
        from mcp_delegate_task import mcp_delegate_task
    except ImportError:
        # Not in MCP runtime context — fall back to summarize
        command = ("summarize", "--extract", "--format", "md", request.source)
        result = _run_command(command)
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": _extract_content_from_command_output(command, result.stdout),
            "content_kind": "text",
            "execution_command": command,
        }

    target = step.target or ""
    if target == "browser":
        browser_prompt = (
            "You are a browser extraction agent. Perform the following steps and respond ONLY with a JSON object (no markdown, no explanation):\n\n"
            "1. Navigate to this URL: " + request.source + "\n"
            "2. Wait for page to fully load (networkidle)\n"
            "3. Take a full snapshot (mcp_browser_snapshot with full=true)\n"
            "4. Extract ALL text content from the snapshot — walk every element, collect text/paragraph/heading/content from every node\n"
            "5. Return ONLY this JSON structure:\n"
            '   {"title": "<page title>", "content": "<full extracted text>", "url": "<final URL>"}\n\n'
            "Rules:\n"
            "- content should be multi-line plain text, NOT truncated\n"
            "- include all headings, paragraphs, table text, list items\n"
            "- deduplicate obvious noise (single chars, empty lines)\n"
            "- Do NOT use markdown formatting in your response\n"
            "- Do NOT include any explanation or commentary — only the JSON object"
        )
        try:
            result = mcp_delegate_task(
                goal=browser_prompt,
                toolsets=["web"],
            )
            # result is a list of result dicts; grab the first one
            if isinstance(result, list) and result:
                result = result[0]
            if isinstance(result, dict):
                # Support both {"text": "..."} and direct JSON string
                raw = result.get("text", "") or str(result)
                if raw.startswith("```"):
                    # Strip markdown code fences
                    lines = raw.strip().splitlines()
                    raw = "\n".join(line for line in lines if not line.startswith("```"))
                parsed = json.loads(raw.strip())
                return {
                    "title": parsed.get("title") or _default_title(request, provider_id),
                    "content": parsed.get("content", ""),
                    "content_kind": "text",
                    "execution_command": ("_agent", "browser"),
                }
        except Exception as exc:
            raise RuntimeError(f"agent browser step failed: {exc}")
    raise RuntimeError(f"Agent step target not implemented: {target}")


def _execute_provider_adapter(*, request: IngestRequest, provider_id: str, step: ExecutionStep) -> dict[str, Any]:
    """Execute provider-specific adapter for built-in sources like finagent_db."""
    target = step.target or ""
    if target == "finagent_db":
        return _run_finagent_db_adapter(request)
    raise RuntimeError(f"Provider adapter not implemented: {target}")


def _run_finagent_db_adapter(request: IngestRequest) -> dict[str, Any]:
    """Query finagent-monitor SQLite DB and return signal posts as structured content.

    Request.source format (uses context/tags as query params):
      - "finagent://recent"          → recent signals (default: last 24h, min_score 60)
      - "finagent://recent?hours=12"  → signals from last N hours
      - "finagent://recent?score=70"  → minimum signal score
      - "finagent://signal/{id}"     → single signal by DB id
      - "finagent://event/{key}"     → all signals for an event key

    Output is a single merged markdown doc with all matched posts.
    """
    import json as _json
    import sqlite3 as _sqlite3
    from pathlib import Path as _Path
    from urllib.parse import urlparse as _urlparse, parse_qs as _parse_qs

    # Resolve DB path
    db_path_env = os.getenv("FINAGENT_DB_PATH", "").strip()
    if db_path_env:
        db_path = _Path(db_path_env).expanduser()
    else:
        skill_db_default = (
            _Path.home()
            / "agent_knb"
            / "skills"
            / "finagent-monitor"
            / "scripts"
            / "v3"
            / "data"
            / "finagent_monitor_v3.db"
        )
        if skill_db_default.exists():
            db_path = skill_db_default
        else:
            db_path = _Path.home() / ".hermes" / "skills" / "finagent-monitor" / "scripts" / "v3" / "data" / "finagent_monitor_v3.db"

    if not db_path.exists():
        raise FileNotFoundError(f"finagent DB not found: {db_path}")

    conn = _sqlite3.connect(str(db_path))
    conn.row_factory = _sqlite3.Row

    source = request.source
    mode = "recent"
    signal_id: str | None = None
    event_key: str | None = None
    if source.startswith("finagent://"):
        parsed = _urlparse(source)
        path = parsed.path.rstrip("/")
        params = {k: v[0] for k, v in _parse_qs(parsed.query).items()}
        if path == "/recent" or path == "":
            mode = "recent"
        elif path.startswith("/signal/"):
            mode = "signal"
            signal_id = path.split("/")[-1]
        elif path.startswith("/event/"):
            mode = "event"
            event_key = path.split("/")[-1]
        else:
            mode = "recent"
    else:
        # context tag format: "hours=12,score=70" or plain context string
        mode = "recent"
        raw_context = (request.context or "").strip()
        if raw_context:
            for part in raw_context.replace(",", " ").split():
                if "=" in part:
                    k, v = part.split("=", 1)
                    params[k.strip()] = v.strip()

    hours = int(params.get("hours", params.get("h", "24")))
    min_score = float(params.get("score", params.get("s", "60")))
    limit = int(params.get("limit", params.get("l", "50")))
    if params.get("id"):
        signal_id = params["id"]
    if params.get("event_key"):
        event_key = params["event_key"]

    cutoff = f"1970-01-01T00:00:00"
    try:
        from .finagent_db_utils import utc_cutoff as _utc_cutoff
        cutoff = _utc_cutoff(hours)
    except ImportError:
        import time as _time
        cutoff = _time.strftime("%Y-%m-%dT%H:%M:%S", _time.gmtime(_time.time() - hours * 3600))

    sections: list[str] = []
    total_count = 0

    if mode == "signal" and signal_id:
        rows = conn.execute(
            """
            SELECT re.id, re.source, re.source_post_id, re.author_username, re.author_name,
                   re.created_at, re.raw_json,
                   np.canonical_text, np.links_json, np.image_urls_json,
                   fs.signal_type, fs.sentiment, fs.score, fs.confidence,
                   fs.categories_json, fs.tags_json, fs.evidence_json,
                   ce.link_meta_json, ce.image_ocr_json
            FROM raw_events re
            JOIN normalized_posts np ON np.raw_event_id = re.id
            JOIN fact_signals fs ON fs.raw_event_id = re.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = re.id
            WHERE re.id = ?
            """,
            (int(signal_id),),
        ).fetchall()
    elif mode == "event" and event_key:
        rows = conn.execute(
            """
            SELECT re.id, re.source, re.source_post_id, re.author_username, re.author_name,
                   re.created_at, re.raw_json,
                   np.canonical_text, np.links_json, np.image_urls_json,
                   fs.signal_type, fs.sentiment, fs.score, fs.confidence,
                   fs.categories_json, fs.tags_json, fs.evidence_json,
                   ce.link_meta_json, ce.image_ocr_json
            FROM fact_signals fs
            JOIN raw_events re ON re.id = fs.raw_event_id
            JOIN normalized_posts np ON np.raw_event_id = re.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = re.id
            WHERE fs.event_key = ?
            ORDER BY fs.generated_at DESC
            LIMIT ?
            """,
            (event_key, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT re.id, re.source, re.source_post_id, re.author_username, re.author_name,
                   re.created_at, re.raw_json,
                   np.canonical_text, np.links_json, np.image_urls_json,
                   fs.signal_type, fs.sentiment, fs.score, fs.confidence,
                   fs.categories_json, fs.tags_json, fs.evidence_json,
                   ce.link_meta_json, ce.image_ocr_json
            FROM fact_signals fs
            JOIN raw_events re ON re.id = fs.raw_event_id
            JOIN normalized_posts np ON np.raw_event_id = re.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id = re.id
            WHERE fs.generated_at >= ?
              AND fs.score >= ?
            ORDER BY fs.score DESC, fs.generated_at DESC
            LIMIT ?
            """,
            (cutoff, min_score, limit),
        ).fetchall()

    if not rows:
        sections.append("## Signals\n\n(No signals found for the specified criteria)")
    else:
        for row in rows:
            total_count += 1
            author = row["author_name"] or row["author_username"] or "unknown"
            created = row["created_at"] or ""
            score = row["score"] or 0
            sentiment = row["sentiment"] or ""
            signal_type = row["signal_type"] or ""
            categories = _json.loads(row["categories_json"] or "[]")
            tags = _json.loads(row["tags_json"] or "[]")
            evidence = _json.loads(row["evidence_json"] or "{}")
            links = _json.loads(row["links_json"] or "[]")
            image_ocr_raw = row["image_ocr_json"] or "[]"
            link_meta_raw = row["link_meta_json"] or "[]"
            link_meta = _json.loads(link_meta_raw)

            # Parse image OCR results — only include if Chinese characters detected
            def _has_chinese(text: str) -> bool:
                return any("\u4e00" <= c <= "\u9fff" for c in text)

            ocr_texts: list[str] = []
            try:
                ocr_items = _json.loads(image_ocr_raw) or []
                for item in ocr_items:
                    if isinstance(item, dict) and item.get("status") == "ok" and item.get("text"):
                        text = item["text"].strip()
                        # Only include if Chinese chars present (filters out English-only/B garbled)
                        if text and len(text) > 5 and _has_chinese(text):
                            ocr_texts.append(text)
            except Exception:
                pass

            # Build link summary (best non-twitter summary)
            link_summary_parts: list[str] = []
            for lm in link_meta:
                if isinstance(lm, dict) and not lm.get("low_quality_summary"):
                    domain = str(lm.get("domain") or "")
                    if domain and not domain.endswith(("twitter.com", "x.com", "t.co")):
                        summary = lm.get("summary") or lm.get("content_excerpt") or ""
                        if summary:
                            link_summary_parts.append(f"[{domain}] {summary[:200]}")

            post_url = f"https://x.com/{row['author_username']}/status/{row['source_post_id']}" if row["source"] == "bird" and row["source_post_id"] else ""

            header = f"### @{author} | score={score} | {sentiment} {signal_type}"
            if post_url:
                header += f" | [🔗]({post_url})"
            sections.append(header)
            sections.append("")
            text = row["canonical_text"] or ""
            if text:
                sections.append(f"> {text}")
                sections.append("")
            if link_summary_parts:
                sections.append("**Link summaries:**")
                for part in link_summary_parts[:3]:
                    sections.append(f"- {part}")
                sections.append("")
            if ocr_texts:
                sections.append("**Image OCR:**")
                for ot in ocr_texts[:2]:  # max 2 OCR entries
                    sections.append(f"> {ot[:500]}")
                sections.append("")
            if categories:
                sections.append(f"**Categories:** {', '.join(categories[:5])}")
            if tags:
                sections.append(f"**Tags:** {', '.join(tags[:8])}")
            if evidence and isinstance(evidence, dict) and evidence.get("tickers"):
                tickers = evidence.get("tickers", [])
                sections.append(f"**Tickers:** {', '.join(tickers[:10])}")
            sections.append(f"*{created}*")
            sections.append("")
            sections.append("---")
            sections.append("")

    conn.close()

    # Build title
    mode_label = f"{mode.upper()}"
    title = f"FinAgent Signals — {mode_label} (n={total_count}, score≥{min_score}, {hours}h)"

    # Also capture the query params for traceability
    query_meta = f"hours={hours}, score≥{min_score}, limit={limit}"
    if signal_id:
        query_meta = f"signal_id={signal_id}"
    elif event_key:
        query_meta = f"event_key={event_key}"

    content = "\n".join(sections)

    return {
        "title": title,
        "author": "finagent-monitor",
        "content": content,
        "content_kind": "text",
        "source_type": "finagent_db",
        "execution_command": ("finagent_db", source, query_meta),
        "extraction_notes": [
            f"finagent_db_mode={mode}",
            f"query={query_meta}",
            f"posts_returned={total_count}",
            f"db_path={db_path.name}",
            f"image_ocr=enabled",
        ],
    }


def _execute_skill_adapter(*, request: IngestRequest, provider_id: str, step: ExecutionStep) -> dict[str, Any]:
    target = step.target or ""
    if target == "weixin-article":
        return _run_opencli_weixin_download(request.source, provider_id, request)
    if target == "youtube-content":
        script_path = _youtube_content_script_path()
        command = (
            "uv",
            "run",
            "--with",
            "youtube-transcript-api",
            "python3",
            str(script_path),
            request.source,
            "--text-only",
            "--timestamps",
        )
        result = _run_command(command)
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": _extract_content_from_command_output(command, result.stdout),
            "content_kind": "text",
            "execution_command": command,
        }
    if target == "youtube-asr-local":
        return _run_youtube_asr_local(request.source, provider_id, request)
    if target == "xueqiu-article-extract":
        xcrawl_markdown = _extract_xueqiu_markdown_via_xcrawl(request.source)
        if xcrawl_markdown:
            return {
                "title": _default_title(request, provider_id),
                "content": xcrawl_markdown,
                "content_kind": "text",
                "execution_command": ("xcrawl", "scrape"),
            }
        command = ("summarize", "--extract", "--format", "md", request.source)
        result = _run_command(command)
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": _extract_content_from_command_output(command, result.stdout),
            "content_kind": "text",
            "execution_command": command,
        }
    if target == "douyin-parser":
        skill_dir = Path.home() / ".hermes" / "skills" / "media" / "douyin-parser"
        if skill_dir.exists():
            credentials_file = Path.home() / ".config" / "openclaw" / "env"
            dashscope_key = _load_env_value(credentials_file, "DASHSCOPE_API_KEY")
            if not dashscope_key:
                raise RuntimeError("DASHSCOPE_API_KEY missing from ~/.config/openclaw/env")

            command = ("uv", "run", "video-parser", "transcribe", "douyin", request.source)
            command_env = os.environ.copy()
            command_env["DASHSCOPE_API_KEY"] = dashscope_key
            try:
                result = _run_command(command, cwd=skill_dir, env=command_env)
            except RuntimeError as exc:
                safe_error = str(exc).replace(dashscope_key, "[REDACTED]")
                meta = _try_douyin_parse_meta(request.source, skill_dir)
                _record_douyin_failure(
                    url=request.source,
                    error=safe_error,
                    title=meta.get("title", ""),
                    author=meta.get("author", ""),
                )
                raise RuntimeError(
                    f"Douyin transcribe failed for {request.source}: {safe_error}. "
                    f"No fallback available (parse/web_search produce unreliable content). "
                    f"Failure recorded to failed_douyin.json for retry."
                ) from None

            return {
                "title": _derive_title_from_output(result.stdout, provider_id, request),
                "content": _extract_content_from_command_output(command, result.stdout),
                "content_kind": "text",
                "execution_command": command,
            }

        command = (
            "summarize",
            "--extract",
            "--format",
            "md",
            "--video-mode",
            "transcript",
            request.source,
        )
        result = _run_command(command)
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": _extract_content_from_command_output(command, result.stdout),
            "content_kind": "text",
            "execution_command": command,
        }
    if target == "jina-reader":
        command = ("summarize", "--extract", "--format", "md", "--firecrawl", "always", request.source)
        result = _run_command(command)
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": _extract_content_from_command_output(command, result.stdout),
            "content_kind": "text",
            "execution_command": command,
        }
    if target == "ocr-and-documents":
        path = Path(request.source)
        if not path.exists():
            raise RuntimeError(f"local file not found: {request.source}")
        if _looks_like_image_file(path):
            content = _extract_text_from_image(path)
            return {
                "title": _default_title(request, provider_id),
                "content": content,
                "content_kind": "text",
                "execution_command": ("skill-adapter", target),
                "extraction_notes": ["local_image_backend=ocr"],
            }
        return {
            "title": _default_title(request, provider_id),
            "content": path.read_text(encoding="utf-8", errors="ignore") if _looks_like_text_file(path) else request.source,
            "content_kind": "text",
            "execution_command": ("skill-adapter", target),
        }
    raise RuntimeError(f"Skill step is not executable in runtime adapter: {target or 'unknown'}")


def _build_cli_command(step: ExecutionStep, request: IngestRequest, provider_id: str) -> tuple[str, ...]:
    command = step.command
    if not command:
        raise RuntimeError("Empty CLI command")
    if command[0] == "summarize":
        base = list(command)
        if "--format" not in base:
            base.extend(["--format", "md"])
        base.append(request.source)
        return tuple(base)
    if command[:3] == ("opencli", "youtube", "transcript"):
        return (*command, request.source, "-f", "json")
    if command[:3] == ("opencli", "bloomberg", "news"):
        return (*command, request.source, "-f", "json")
    if command[:2] == ("opencli", "twitter"):
        tweet_id = _extract_tweet_id(request.source)
        if tweet_id:
            return ("opencli", "twitter", "article", tweet_id, "-f", "json")
        return ("opencli", "twitter", "search", request.source, "-f", "json")
    if command[:2] == ("opencli", "xiaohongshu"):
        note_id = _extract_xiaohongshu_note_id(request.source)
        if note_id:
            return ("opencli", "xiaohongshu", "note", note_id, "-f", "json")
        return ("opencli", "xiaohongshu", "note", request.source, "-f", "json")
    if command[:2] == ("opencli", "bilibili"):
        bvid = _extract_bilibili_bvid(request.source)
        if bvid:
            return ("opencli", "bilibili", "subtitle", bvid, "-f", "json")
        return ("opencli", "bilibili", "search", request.source, "-f", "json")
    if command[:2] == ("opencli", "douyin"):
        sec_uid = _extract_douyin_sec_uid(request.source)
        if sec_uid:
            return ("opencli", "douyin", "user-videos", sec_uid, "-f", "json")
        return ("opencli", "douyin", "videos", "-f", "json")
    if command[:2] == ("opencli", "xueqiu"):
        if provider_id == "xueqiu_article":
            symbol = _extract_xueqiu_symbol(request.source)
            if symbol:
                return ("opencli", "xueqiu", "comments", symbol, "-f", "json")
            return ("opencli", "xueqiu", "search", request.source, "-f", "json")
        return (*command, "-f", "json")
    if command[0] == "bird":
        return ("bird", "read", request.source, "--json")
    return (*command, request.source)


def _run_opencli_weixin_download(source: str, provider_id: str, request: IngestRequest) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="investrag-weixin-") as tmpdir:
        command = (
            "opencli",
            "weixin",
            "download",
            "--url",
            source,
            "--output",
            tmpdir,
            "-f",
            "json",
        )
        result = _run_command(command)
        output_dir = Path(tmpdir)
        markdown_files = sorted(output_dir.rglob("*.md"))
        if not markdown_files:
            raise RuntimeError("weixin download succeeded but no markdown output found")
        content = markdown_files[0].read_text(encoding="utf-8", errors="ignore")
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": content.strip() or source,
            "content_kind": "text",
            "execution_command": command,
        }


def _run_opencli_web_read(source: str, provider_id: str, request: IngestRequest) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="investrag-web-read-") as tmpdir:
        command = (
            "opencli",
            "web",
            "read",
            "--url",
            source,
            "--output",
            tmpdir,
            "--wait",
            "6",
            "-f",
            "json",
        )
        result = _run_command(command)
        output_dir = Path(tmpdir)
        markdown_files = sorted(output_dir.rglob("*.md"))
        if markdown_files:
            content = markdown_files[0].read_text(encoding="utf-8", errors="ignore")
            title = _title_from_markdown(content) or _derive_title_from_output(result.stdout, provider_id, request)
            return {
                "title": title,
                "content": content.strip() or source,
                "content_kind": "text",
                "execution_command": command,
            }
        return {
            "title": _derive_title_from_output(result.stdout, provider_id, request),
            "content": _extract_content_from_command_output(command, result.stdout),
            "content_kind": "text",
            "execution_command": command,
        }


def _run_rss_feed(source: str, provider_id: str, request: IngestRequest) -> dict[str, Any]:
    rss_url = _normalize_rss_url(source)
    try:
        payload = _run_rss_feed_via_blogwatcher(rss_url, provider_id, request)
        payload.setdefault("extraction_notes", []).append("rss_backend=blogwatcher")
        return payload
    except Exception as exc:
        payload = _run_rss_feed_via_http(rss_url, provider_id, request)
        payload.setdefault("extraction_notes", []).append(f"rss_blogwatcher_fallback={_one_line_error(exc)}")
        payload.setdefault("extraction_notes", []).append("rss_backend=http")
        return payload


def _run_rss_feed_via_blogwatcher(source: str, provider_id: str, request: IngestRequest) -> dict[str, Any]:
    executable = _resolve_blogwatcher_executable()
    if executable is None:
        raise RuntimeError("blogwatcher executable is not available")

    blog_name = f"investrag-rss-{int(time.time())}-{os.getpid()}"
    blog_url = _rss_feed_to_blog_url(source)
    add_command = (
        executable,
        "add",
        blog_name,
        blog_url,
        "--feed-url",
        source,
    )
    scan_command = (executable, "scan", blog_name, "-s")
    list_command = (executable, "articles", "--all", "--blog", blog_name)
    remove_command = (executable, "remove", blog_name, "-y")

    _run_command(add_command, timeout_sec=90, retries=0)
    try:
        _run_command(scan_command, timeout_sec=120, retries=0)
        listed = _run_command(list_command, timeout_sec=120, retries=0)
    finally:
        try:
            _run_command(remove_command, timeout_sec=30, retries=0)
        except Exception:
            pass

    content = listed.stdout.strip()
    if not content:
        raise RuntimeError("blogwatcher returned empty article list")
    return {
        "title": _default_title(request, provider_id),
        "content": content,
        "content_kind": "text",
        "execution_command": list_command,
    }


def _run_rss_feed_via_http(source: str, provider_id: str, request: IngestRequest) -> dict[str, Any]:
    http_request = Request(
        source,
        headers={"User-Agent": "Mozilla/5.0 (investrag-source-ingest)"},
    )
    with urlopen(http_request, timeout=45) as response:
        raw = response.read().decode("utf-8", errors="ignore")
    content = raw.strip()
    if not content:
        raise RuntimeError("RSS HTTP fetch returned empty content")
    return {
        "title": _default_title(request, provider_id),
        "content": content,
        "content_kind": "text",
        "execution_command": ("http", "GET", source),
    }


def _resolve_blogwatcher_executable() -> str | None:
    for candidate in ("blogwatcher-cli", "blogwatcher"):
        if shutil.which(candidate):
            return candidate
    return None


def _rss_feed_to_blog_url(source: str) -> str:
    parsed = urlparse(source)
    if not parsed.scheme or not parsed.netloc:
        return source
    path = parsed.path
    if path.lower().endswith("/rss"):
        path = path[:-4]
    if path.lower().endswith(".rss"):
        path = path[:-4]
    return f"{parsed.scheme}://{parsed.netloc}{path or '/'}"


def _normalize_rss_url(source: str) -> str:
    if source.startswith(("http://", "https://")):
        return source
    match = re.search(r"https?://[^\s<>'\"]+", source)
    if match:
        return match.group(0)
    return source


def _one_line_error(exc: Exception) -> str:
    return " ".join(str(exc).split())[:180]


def _run_youtube_asr_local(source: str, provider_id: str, request: IngestRequest) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="investrag-youtube-asr-") as tmpdir:
        tmp_path = Path(tmpdir)
        audio_template = str(tmp_path / "audio.%(ext)s")
        download_cmd = (
            "yt-dlp",
            "--no-playlist",
            "--extract-audio",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "-o",
            audio_template,
            source,
        )
        _run_command(download_cmd, timeout_sec=300, retries=1)
        audio_files = sorted(tmp_path.glob("audio.*"))
        if not audio_files:
            raise RuntimeError("youtube-asr-local failed: no audio file downloaded")
        audio_file = audio_files[0]

        whisper_cmd = (
            "python3",
            "-m",
            "whisper",
            str(audio_file),
            "--model",
            "turbo",
            "--task",
            "transcribe",
            "--language",
            "zh",
            "--output_format",
            "txt",
            "--output_dir",
            tmpdir,
            "--fp16",
            "False",
        )
        try:
            _run_command(whisper_cmd, timeout_sec=1200, retries=0)
        except RuntimeError:
            whisper_cmd_auto_lang = tuple(
                token for token in whisper_cmd if token not in {"--language", "zh"}
            )
            _run_command(whisper_cmd_auto_lang, timeout_sec=1200, retries=0)

        transcript = _read_whisper_output(tmp_path, audio_file)
        if len(transcript.strip()) < 20:
            raise RuntimeError("youtube-asr-local failed: transcript too short")
        return {
            "title": _default_title(request, provider_id),
            "content": transcript.strip(),
            "content_kind": "text",
            "execution_command": ("python3", "-m", "whisper"),
            "extraction_notes": ["youtube_asr_backend=local_whisper"],
        }


def _read_whisper_output(work_dir: Path, audio_file: Path) -> str:
    direct = work_dir / f"{audio_file.stem}.txt"
    if direct.exists():
        return direct.read_text(encoding="utf-8", errors="ignore")
    txt_files = sorted(work_dir.glob("*.txt"))
    if txt_files:
        return txt_files[0].read_text(encoding="utf-8", errors="ignore")
    return ""


def _extract_text_from_image(path: Path) -> str:
    tesseract_output = _extract_text_from_image_via_tesseract(path)
    if tesseract_output.strip():
        return tesseract_output
    mmx_output = _extract_text_from_image_via_mmx(path)
    if mmx_output.strip():
        return mmx_output
    raise RuntimeError(f"local image OCR failed: {path}")


def _extract_text_from_image_via_tesseract(path: Path) -> str:
    if shutil.which("tesseract") is None:
        return ""
    with tempfile.TemporaryDirectory(prefix="investrag-image-ocr-") as tmpdir:
        out_base = Path(tmpdir) / "ocr_result"
        candidate_langs = ("chi_sim+eng", "eng")
        for lang in candidate_langs:
            try:
                _run_command(
                    ("tesseract", str(path), str(out_base), "-l", lang),
                    timeout_sec=120,
                    retries=0,
                )
            except RuntimeError:
                continue
            txt_path = out_base.with_suffix(".txt")
            if txt_path.exists():
                text = txt_path.read_text(encoding="utf-8", errors="ignore").strip()
                if text:
                    return text
    return ""


def _extract_text_from_image_via_mmx(path: Path) -> str:
    if shutil.which("mmx") is None:
        return ""
    command = (
        "mmx",
        "vision",
        "describe",
        "--image",
        str(path),
        "--prompt",
        "Extract all visible text from this image. Output plain text only.",
        "--output",
        "json",
        "--quiet",
        "--non-interactive",
    )
    result = _run_command(command, timeout_sec=120, retries=0)
    return _extract_content_from_command_output(command, result.stdout)


def _run_command(
    command: tuple[str, ...],
    *,
    cwd: Path | None = None,
    timeout_sec: int | None = None,
    retries: int | None = None,
    retry_backoff_sec: float = 1.5,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    configured_timeout, configured_retries = _command_policy(
        command,
        timeout_override=timeout_sec,
        retries_override=retries,
    )
    attempts = max(0, configured_retries) + 1
    last_error: RuntimeError | None = None
    for attempt in range(attempts):
        try:
            run_options: dict[str, Any] = {}
            if env is not None:
                run_options["env"] = dict(env)
            process = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                cwd=str(cwd) if cwd is not None else None,
                timeout=configured_timeout,
                **run_options,
            )
        except subprocess.TimeoutExpired:
            last_error = RuntimeError(
                f"command timeout ({configured_timeout}s): {' '.join(command)}"
            )
        else:
            if process.returncode == 0:
                return process
            stderr = (process.stderr or "").strip()
            last_error = RuntimeError(
                f"command failed ({process.returncode}): {' '.join(command)}; {stderr}"
            )
        if attempt < attempts - 1:
            time.sleep(retry_backoff_sec * (attempt + 1))
    raise last_error or RuntimeError(f"command failed: {' '.join(command)}")


def _command_policy(
    command: tuple[str, ...],
    *,
    timeout_override: int | None = None,
    retries_override: int | None = None,
) -> tuple[int, int]:
    if timeout_override is not None:
        timeout = timeout_override
    elif command[:3] == ("opencli", "web", "read"):
        timeout = 180
    elif command[0] == "yt-dlp":
        timeout = 300
    elif command[:3] == ("python3", "-m", "whisper"):
        timeout = 1200
    elif command[0] == "opencli":
        timeout = 90
    elif command[0] == "summarize":
        timeout = 120
    else:
        timeout = _COMMAND_TIMEOUT_DEFAULT_SEC

    if retries_override is not None:
        retries = retries_override
    elif command[0] in {"opencli", "summarize", "yt-dlp"}:
        retries = 1
    else:
        retries = _COMMAND_RETRY_DEFAULT
    return timeout, retries


def _extract_content_from_command_output(command: tuple[str, ...], stdout: str) -> str:
    output = stdout.strip()
    if not output:
        raise RuntimeError(f"command returned empty output: {' '.join(command)}")
    if output.startswith("Usage: opencli") or output.startswith("Usage: bird"):
        raise RuntimeError(f"command produced help output, not content: {' '.join(command)}")
    if _looks_like_command_error(command, output):
        raise RuntimeError(f"command returned error output: {' '.join(command)}; {output}")
    parsed = _try_parse_json_payload(output)
    if parsed is not None:
        content = _extract_text_from_json(parsed)
        if content:
            return content
    return output


def _derive_title_from_output(stdout: str, provider_id: str, request: IngestRequest) -> str:
    parsed = _try_parse_json_payload(stdout.strip())
    if isinstance(parsed, dict):
        for key in ("title", "name", "headline"):
            value = parsed.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        data = parsed.get("data")
        if isinstance(data, dict):
            for key in ("title", "name", "headline"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return _default_title(request, provider_id)


def _title_from_markdown(markdown: str) -> str | None:
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            if title:
                return title
    return None


def _try_parse_json_payload(text: str) -> Any | None:
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
    if match is None:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _extract_text_from_json(payload: Any) -> str:
    if isinstance(payload, str):
        return payload.strip()
    if isinstance(payload, dict):
        candidate_keys = (
            "content",
            "text",
            "summary",
            "article",
            "transcript",
            "body",
            "markdown",
            "md",
        )
        parts: list[str] = []
        for key in candidate_keys:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
        data = payload.get("data")
        if data is not None:
            nested = _extract_text_from_json(data)
            if nested:
                parts.append(nested)
        if parts:
            return "\n\n".join(dict.fromkeys(parts))
        return json.dumps(payload, ensure_ascii=False)
    if isinstance(payload, list):
        parts = [_extract_text_from_json(item) for item in payload]
        parts = [part for part in parts if part]
        if parts:
            return "\n\n".join(parts)
        return json.dumps(payload, ensure_ascii=False)
    return str(payload)


def _looks_like_command_error(command: tuple[str, ...], output: str) -> bool:
    lowered = output.lower()
    if output.startswith("💥"):
        return True
    if command[:3] == ("opencli", "youtube", "transcript"):
        if "no captions available" in lowered:
            return True
    return False


def _youtube_content_script_path() -> Path:
    return Path.home() / ".hermes" / "skills" / "media" / "youtube-content" / "scripts" / "fetch_transcript.py"


def _extract_tweet_id(source: str) -> str | None:
    parsed = urlparse(source)
    if parsed.netloc and "x.com" not in parsed.netloc and "twitter.com" not in parsed.netloc:
        return None
    match = re.search(r"/status/(\d+)", source)
    if match:
        return match.group(1)
    if source.isdigit():
        return source
    return None


def _extract_xiaohongshu_note_id(source: str) -> str | None:
    match = re.search(r"/(?:explore|discovery/item)/([A-Za-z0-9]+)", source)
    if match:
        return match.group(1)
    return None


def _extract_bilibili_bvid(source: str) -> str | None:
    match = re.search(r"(BV[0-9A-Za-z]{10})", source)
    if match:
        return match.group(1)
    return None


def _extract_douyin_sec_uid(source: str) -> str | None:
    parsed = urlparse(source)
    query = parsed.query
    match = re.search(r"(?:^|&)sec_uid=([^&]+)", query)
    if match:
        return match.group(1)
    match = re.search(r"/user/([A-Za-z0-9_\-]+)", parsed.path)
    if match:
        return match.group(1)
    return None


def _extract_xueqiu_symbol(source: str) -> str | None:
    match = re.search(r"/S/([A-Z0-9.]+)", source)
    if match:
        return match.group(1)
    match = re.search(r"\b([A-Z]{2,6}\d{0,6})\b", source)
    if match:
        return match.group(1)
    return None


def _extract_xueqiu_markdown_via_xcrawl(source: str) -> str | None:
    config_path = Path.home() / ".xcrawl" / "config.json"
    if not config_path.exists():
        return None
    try:
        config_data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    api_key = str(config_data.get("apiKey", "")).strip()
    if not api_key:
        return None
    payload = {
        "url": source,
        "mode": "sync",
        "output": {"formats": ["markdown"]},
        "js_render": {"enabled": True, "wait_until": "networkidle"},
    }
    process = subprocess.run(
        (
            "curl",
            "-sS",
            "-X",
            "POST",
            "https://run.xcrawl.com/v1/scrape",
            "-H",
            "Content-Type: application/json",
            "-H",
            f"Authorization: Bearer {api_key}",
            "-d",
            json.dumps(payload, ensure_ascii=False),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=90,
    )
    if process.returncode != 0:
        return None
    try:
        response = json.loads(process.stdout or "{}")
    except json.JSONDecodeError:
        return None
    markdown = ((response.get("data") or {}).get("markdown") or "").strip()
    if len(markdown) < 200:
        return None
    return markdown


def _looks_like_text_file(path: Path) -> bool:
    return path.suffix.lower() in {".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".log"}


def _looks_like_image_file(path: Path) -> bool:
    return path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".avif"}


def _load_env_value(env_file: Path, key: str) -> str:
    """Read a single KEY=VALUE from a .env file."""
    if not env_file.exists():
        return ""
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'")
    return ""


def _record_douyin_failure(*, url: str, error: str, title: str = "", author: str = "") -> None:
    """Record douyin transcribe failure as structured JSON for agent audit and retry."""
    import json as _json
    skill_dir = Path(__file__).resolve().parent.parent
    log_file = skill_dir / "failed_douyin.json"

    records: list[dict] = []
    if log_file.exists():
        try:
            records = _json.loads(log_file.read_text(encoding="utf-8"))
        except Exception:
            records = []

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    record = {
        "url": url,
        "title": title,
        "author": author,
        "error": error[:500],
        "failed_at": now,
        "retry_count": 0,
        "last_retry_at": None,
        "status": "pending",
    }
    records.append(record)
    log_file.write_text(_json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def _try_douyin_parse_meta(source: str, skill_dir: Path) -> dict:
    """Try quick parse for title/author metadata (no API key needed)."""
    try:
        cmd = ("bash", "-c", f"uv run video-parser parse douyin '{source}'")
        result = _run_command(cmd, cwd=skill_dir, timeout_sec=30, retries=0)
        title = _derive_title_from_output(result.stdout, "douyin", None)
        return {"title": title, "author": ""}
    except Exception:
        return {"title": "", "author": ""}


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    raise SystemExit(main())
