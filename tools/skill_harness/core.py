from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any, Iterable


STATE_DIRNAME = ".skill-harness"
DEFAULT_CONTROL_PLANE_DIR = Path("control-plane")
DEFAULT_LOCK_PATH = DEFAULT_CONTROL_PLANE_DIR / "skills.lock.json"
DEFAULT_OBSERVATIONS_JSONL = "observations.jsonl"
DEFAULT_EVENT_DB = "state.sqlite3"
DEFAULT_DEPLOYMENTS_JSONL = "deployments.jsonl"
DEFAULT_AUDITS_JSONL = "audits.jsonl"
DEFAULT_OPTIMIZATIONS_JSONL = "optimizations.jsonl"
DEFAULT_EVALUATIONS_JSONL = "evaluations.jsonl"
DEFAULT_GOVERNANCE_JSONL = "governance.jsonl"
DEFAULT_EXTERNAL_DISCOVERIES_JSONL = "external-discoveries.jsonl"
DEFAULT_TELEMETRY_JSONL = "telemetry-events.jsonl"
DEFAULT_TEST_PLANS_JSONL = "test-plans.jsonl"
DEFAULT_ASSESSMENTS_JSONL = "assessment-results.jsonl"
DEFAULT_TAXONOMY_OVERRIDES = "taxonomy-overrides.json"
TEST_PLAN_DIRNAME = "test-plans"
EXTERNAL_REGISTRY_FILENAME = "external-registry.json"
OVERLAYS_DIRNAME = "overlays"
BACKUPS_DIRNAME = "backups"
TARGET_MARKER = ".skill-harness-target.json"
DEFAULT_MAX_SKILL_COUNT = 20
DEFAULT_MAX_METADATA_TOKENS = 20000
SOURCE_EXTENSIONS = {
    ".json",
    ".js",
    ".md",
    ".py",
    ".sh",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}
IGNORED_DIR_NAMES = {
    ".git",
    ".omc",
    ".omx",
    ".venv",
    "__pycache__",
    "dist",
    "node_modules",
    "user-data",
    "workspace",
}
SKILL_EVENT_PATH_RE = re.compile(r"(?P<path>[^\s\"']*SKILL\.md)")
SKILL_ID_RE = re.compile(r"^(?:mode|external)/[a-z0-9][a-z0-9._-]*$")
SKILL_EVENT_TYPES = {"selected", "started", "succeeded", "failed", "inferred_read"}
SKILL_EVENT_TERMINAL_TYPES = {"succeeded", "failed"}
MANAGED_GOVERNANCE_ACTIONS = {"create", "update", "soft-delete", "restore", "status"}
PEER_GROUP_PREFIX = "peer/"
SKILL_HARNESS_API_VERSION = "2.0.0"


class HarnessError(Exception):
    """Structured CLI-safe exception."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        exit_code: int = 1,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.exit_code = exit_code

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            },
        }


@dataclass(frozen=True)
class HarnessContext:
    repo_root: Path
    state_dir: Path
    control_plane_dir: Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_ready(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(key): json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_ready(item) for item in value]
    return value


def canonical_json(value: Any) -> str:
    return json.dumps(json_ready(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def stable_hash_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def stable_hash_object(value: Any) -> str:
    return stable_hash_bytes(canonical_json(value).encode("utf-8"))


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_state(context: HarnessContext) -> None:
    ensure_directory(context.state_dir)
    ensure_directory(context.state_dir / OVERLAYS_DIRNAME)
    ensure_directory(context.state_dir / BACKUPS_DIRNAME)
    _ensure_database(context)


def build_context(
    repo_root: Path | str,
    *,
    state_dir: Path | str | None = None,
    control_plane_dir: Path | str | None = None,
) -> HarnessContext:
    repo_path = Path(repo_root).resolve()
    chosen_state = Path(state_dir).resolve() if state_dir else (repo_path / STATE_DIRNAME).resolve()
    chosen_control_plane = (
        Path(control_plane_dir).resolve()
        if control_plane_dir
        else (repo_path / DEFAULT_CONTROL_PLANE_DIR).resolve()
    )
    return HarnessContext(
        repo_root=repo_path,
        state_dir=chosen_state,
        control_plane_dir=chosen_control_plane,
    )


def _ensure_database(context: HarnessContext) -> Path:
    db_path = context.state_dir / DEFAULT_EVENT_DB
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_hash TEXT NOT NULL UNIQUE,
                source_path TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                event_timestamp TEXT,
                skill_id TEXT NOT NULL,
                skill_path TEXT NOT NULL,
                skill_md_path TEXT NOT NULL,
                confidence REAL NOT NULL,
                raw_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS deployment_runs (
                run_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                action TEXT NOT NULL,
                target_name TEXT NOT NULL,
                target_path TEXT NOT NULL,
                dry_run INTEGER NOT NULL,
                status TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audits (
                audit_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS optimizations (
                optimization_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                profile_name TEXT NOT NULL,
                dry_run INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS evaluations (
                evaluation_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS governance_runs (
                run_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                action TEXT NOT NULL,
                dry_run INTEGER NOT NULL,
                status TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS external_discoveries (
                discovery_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS skill_events (
                event_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                skill_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                event_time TEXT NOT NULL,
                platform TEXT NOT NULL,
                source TEXT NOT NULL,
                session_id TEXT,
                correlation_id TEXT,
                capture_method TEXT NOT NULL,
                confidence REAL NOT NULL,
                duration_ms INTEGER,
                input_tokens INTEGER,
                output_tokens INTEGER,
                cost REAL,
                error_class TEXT,
                target_name TEXT,
                profile_name TEXT,
                status TEXT NOT NULL,
                anomaly_code TEXT,
                raw_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_skill_events_skill_time
                ON skill_events(skill_id, event_time);
            CREATE INDEX IF NOT EXISTS idx_skill_events_session
                ON skill_events(session_id, correlation_id);
            CREATE TABLE IF NOT EXISTS test_plans (
                plan_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                skill_id TEXT NOT NULL,
                peer_group_id TEXT,
                baseline_hash TEXT NOT NULL,
                plan_hash TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_test_plans_skill
                ON test_plans(skill_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS assessment_results (
                result_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                skill_id TEXT NOT NULL,
                plan_id TEXT NOT NULL,
                case_id TEXT NOT NULL,
                baseline_hash TEXT NOT NULL,
                stale INTEGER NOT NULL,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_assessment_results_skill
                ON assessment_results(skill_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS v2_governance_plans (
                plan_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                baseline_hash TEXT NOT NULL,
                approval_token TEXT,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_v2_governance_plans_status
                ON v2_governance_plans(status, created_at DESC);
            """
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    ensure_directory(path.parent)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(json_ready(payload), ensure_ascii=False, sort_keys=True))
        handle.write("\n")


def write_json(path: Path, payload: Any) -> None:
    ensure_directory(path.parent)
    path.write_text(json.dumps(json_ready(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_json_atomic(path: Path, payload: Any) -> None:
    """Write a JSON control-plane document without leaving a partial file behind."""
    ensure_directory(path.parent)
    temporary = path.parent / f".{path.name}.tmp-{uuid.uuid4().hex}"
    try:
        temporary.write_text(
            json.dumps(json_ready(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def read_json(path: Path, *, required: bool = True) -> Any:
    if not path.exists():
        if required:
            raise HarnessError(
                "missing_file",
                f"Required JSON file does not exist: {path}",
                details={"path": str(path)},
            )
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HarnessError(
            "invalid_json",
            f"Invalid JSON in {path}: {exc}",
            details={"path": str(path), "line": exc.lineno, "column": exc.colno},
        ) from exc


def _list_control_plane_files(control_plane_dir: Path) -> list[Path]:
    if not control_plane_dir.exists():
        return []
    return sorted(
        [
            path
            for path in control_plane_dir.rglob("*.json")
            if path.is_file()
        ]
    )


def _doc_lookup(control_plane_dir: Path) -> dict[str, Path]:
    explicit = {
        "registry": ["registry.json", "skills.json"],
        "profiles": ["profiles.json"],
        "targets": ["deployments.json", "targets.json"],
        "optimize": ["optimize.json", "optimization.json"],
    }
    files = _list_control_plane_files(control_plane_dir)
    lookup: dict[str, Path] = {}
    by_name = {path.name: path for path in files}
    for key, names in explicit.items():
        for name in names:
            if name in by_name:
                lookup[key] = by_name[name]
                break
    for path in files:
        if len(lookup) == 4:
            break
        raw = read_json(path, required=False)
        if not isinstance(raw, dict):
            continue
        keys = set(raw.keys())
        if "registry" not in lookup and ("skills" in keys or "registry" in keys):
            lookup["registry"] = path
        if (
            "profiles" not in lookup
            and "profiles" in keys
            and "registry_hash" not in keys
            and path.name not in {"optimization.json", "optimize.json"}
        ):
            lookup["profiles"] = path
        if "targets" not in lookup and ("targets" in keys or "deployments" in keys):
            lookup["targets"] = path
        if "optimize" not in lookup and ("optimize" in keys or "optimization" in keys or "weights" in keys):
            lookup["optimize"] = path
    return lookup


def control_plane_summary(context: HarnessContext) -> dict[str, Any]:
    lookup = _doc_lookup(context.control_plane_dir)
    return {
        "control_plane_dir": context.control_plane_dir,
        "exists": context.control_plane_dir.exists(),
        "documents": {key: str(path) for key, path in lookup.items()},
        "available_files": [str(path) for path in _list_control_plane_files(context.control_plane_dir)],
    }


def _resolve_doc(context: HarnessContext, key: str, *, required: bool) -> Path | None:
    lookup = _doc_lookup(context.control_plane_dir)
    found = lookup.get(key)
    if found:
        return found
    if required:
        raise HarnessError(
            "missing_control_plane",
            f"Missing control-plane document for {key}",
            details=control_plane_summary(context),
        )
    return None


def _load_registry_document(context: HarnessContext, *, required: bool = True) -> tuple[dict[str, Any], Path | None]:
    path = _resolve_doc(context, "registry", required=required)
    if path is None:
        return {}, None
    raw = read_json(path)
    if isinstance(raw, list):
        return {"skills": raw}, path
    if not isinstance(raw, dict):
        raise HarnessError(
            "invalid_registry",
            f"Registry document must be an object or list: {path}",
            details={"path": str(path), "type": type(raw).__name__},
        )
    return raw, path


def _load_profiles_document(context: HarnessContext, *, required: bool = True) -> tuple[dict[str, Any], Path | None]:
    path = _resolve_doc(context, "profiles", required=False)
    if path is None:
        profile_dir = context.control_plane_dir / "profiles"
        if profile_dir.exists():
            profiles: list[dict[str, Any]] = []
            for profile_path in sorted(profile_dir.rglob("*.json")):
                raw = read_json(profile_path)
                if isinstance(raw, dict):
                    item = dict(raw)
                    item.setdefault("name", item.get("profile_id", profile_path.stem))
                    profiles.append(item)
            return {"profiles": profiles}, None
        if required:
            raise HarnessError(
                "missing_control_plane",
                "Missing control-plane document for profiles",
                details=control_plane_summary(context),
            )
        return {"profiles": {}}, None
    raw = read_json(path)
    if isinstance(raw, list):
        return {"profiles": raw}, path
    if not isinstance(raw, dict):
        raise HarnessError(
            "invalid_profiles",
            f"Profiles document must be an object or list: {path}",
            details={"path": str(path), "type": type(raw).__name__},
        )
    return raw, path


def _load_targets_document(context: HarnessContext, *, required: bool = False) -> tuple[dict[str, Any], Path | None]:
    path = _resolve_doc(context, "targets", required=required)
    if path is None:
        return {"targets": {}}, None
    raw = read_json(path)
    if isinstance(raw, list):
        return {"targets": raw}, path
    if not isinstance(raw, dict):
        raise HarnessError(
            "invalid_targets",
            f"Targets document must be an object or list: {path}",
            details={"path": str(path), "type": type(raw).__name__},
        )
    return raw, path


def _load_policies_document(context: HarnessContext) -> tuple[dict[str, Any], Path | None]:
    policy_path = context.control_plane_dir / "policies.json"
    raw = read_json(policy_path, required=False)
    if raw is None:
        return {}, None
    if not isinstance(raw, dict):
        raise HarnessError(
            "invalid_policies",
            f"Policies document must be an object: {policy_path}",
            details={"path": str(policy_path), "type": type(raw).__name__},
        )
    return raw, policy_path


def _load_optimize_document(context: HarnessContext) -> tuple[dict[str, Any], Path | None]:
    path = _resolve_doc(context, "optimize", required=False)
    if path is None:
        return {}, None
    raw = read_json(path)
    if not isinstance(raw, dict):
        raise HarnessError(
            "invalid_optimize",
            f"Optimize document must be an object: {path}",
            details={"path": str(path), "type": type(raw).__name__},
        )
    return raw, path


def _normalize_skill_records(raw: dict[str, Any], repo_root: Path) -> dict[str, dict[str, Any]]:
    # `entries` is the canonical registry field.  Do not synthesize a second
    # `skills` field while loading: callers may atomically write the document
    # back after a lifecycle change, and two copies would inevitably drift.
    skills_raw = raw.get("skills", raw.get("entries", raw.get("registry", raw)))
    defaults = raw.get("defaults", {}) if isinstance(raw.get("defaults"), dict) else {}
    if isinstance(skills_raw, dict):
        iterable = []
        for skill_id, payload in skills_raw.items():
            if isinstance(payload, dict):
                item = dict(payload)
            else:
                item = {"path": payload}
            item.setdefault("id", skill_id)
            iterable.append(item)
    elif isinstance(skills_raw, list):
        iterable = []
        for item in skills_raw:
            if not isinstance(item, dict):
                raise HarnessError(
                    "invalid_registry",
                    "Registry list entries must be objects",
                    details={"entry": item},
                )
            iterable.append(dict(item))
    else:
        raise HarnessError(
            "invalid_registry",
            "Registry payload must contain a list or map of skills",
            details={"type": type(skills_raw).__name__},
        )

    normalized: dict[str, dict[str, Any]] = {}
    for item in iterable:
        item = {**defaults, **item}
        if isinstance(defaults.get("metadata"), dict) or isinstance(item.get("metadata"), dict):
            item["metadata"] = {
                **(defaults.get("metadata", {}) if isinstance(defaults.get("metadata"), dict) else {}),
                **(item.get("metadata", {}) if isinstance(item.get("metadata"), dict) else {}),
            }
        if isinstance(defaults.get("source"), dict) or isinstance(item.get("source"), dict):
            item["source"] = {
                **(defaults.get("source", {}) if isinstance(defaults.get("source"), dict) else {}),
                **(item.get("source", {}) if isinstance(item.get("source"), dict) else {}),
            }
        metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        if not str(item.get("name") or "").strip():
            item["name"] = metadata.get("display_name") or metadata.get("skill_name") or item.get("id") or ""
        skill_id = str(item.get("id") or item.get("name") or "").strip()
        if not skill_id:
            raise HarnessError("invalid_registry", "Registry entry is missing an id", details={"entry": item})
        if skill_id in normalized:
            raise HarnessError(
                "duplicate_skill_id",
                f"Duplicate registry skill id: {skill_id}",
                details={"skill_id": skill_id},
            )
        source_value = item.get("source")
        if isinstance(source_value, dict):
            source_path = source_value.get("path")
        else:
            source_path = source_value
        path_value = item.get("path") or source_path or item.get("dir") or item.get("relative_path")
        normalized_path = (repo_root / Path(path_value)).resolve() if path_value else None
        if normalized_path and normalized_path.name == "SKILL.md":
            normalized_path = normalized_path.parent
        skill_name = metadata.get("skill_name") or metadata.get("display_name")
        disabled = bool(item.get("disabled", False)) or item.get("status") == "disabled"
        quarantined = bool(item.get("quarantined", False)) or item.get("status") == "quarantined"
        normalized[skill_id] = {
            **item,
            "id": skill_id,
            "skill_name": skill_name,
            "path": normalized_path,
            "path_input": path_value,
            "disabled": disabled,
            "quarantined": quarantined,
            "core": bool(item.get("core", False)),
            "active_core": bool(item.get("active_core", item.get("core_active", False))),
            "token_estimate": _to_int(item.get("token_estimate", item.get("tokens"))),
            "tree_sha256": str(item.get("tree_sha256") or hash_skill_tree(normalized_path)) if normalized_path and normalized_path.exists() else None,
        }
    return normalized


def _normalize_profiles(raw: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    profiles_raw = raw.get("profiles", raw)
    defaults_active_core = raw.get("active_core", [])
    if isinstance(profiles_raw, dict):
        iterable = []
        for profile_name, payload in profiles_raw.items():
            if isinstance(payload, dict):
                item = dict(payload)
            else:
                item = {"includes": payload}
            item.setdefault("name", profile_name)
            iterable.append(item)
    elif isinstance(profiles_raw, list):
        iterable = []
        for item in profiles_raw:
            if not isinstance(item, dict):
                raise HarnessError("invalid_profiles", "Profile entries must be objects", details={"entry": item})
            iterable.append(dict(item))
    else:
        raise HarnessError(
            "invalid_profiles",
            "Profiles payload must be a map or list",
            details={"type": type(profiles_raw).__name__},
        )

    normalized: dict[str, dict[str, Any]] = {}
    for item in iterable:
        name = str(item.get("profile_id") or item.get("name") or item.get("id") or "").strip()
        if not name:
            raise HarnessError("invalid_profiles", "Profile entry is missing a name", details={"entry": item})
        normalized[name] = item
        alternate_name = str(item.get("name") or "").strip()
        if alternate_name and alternate_name not in normalized:
            normalized[alternate_name] = item
    active_core = _coerce_string_list(defaults_active_core)
    return normalized, active_core


def _normalize_targets(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    targets_raw = raw.get("targets", raw.get("deployments", raw))
    if isinstance(targets_raw, dict):
        iterable = []
        for name, payload in targets_raw.items():
            if isinstance(payload, dict):
                item = dict(payload)
            else:
                item = {"path": payload}
            item.setdefault("name", name)
            iterable.append(item)
    elif isinstance(targets_raw, list):
        iterable = []
        for item in targets_raw:
            if not isinstance(item, dict):
                raise HarnessError("invalid_targets", "Target entries must be objects", details={"entry": item})
            iterable.append(dict(item))
    else:
        raise HarnessError(
            "invalid_targets",
            "Targets payload must be a map or list",
            details={"type": type(targets_raw).__name__},
        )
    normalized: dict[str, dict[str, Any]] = {}
    for item in iterable:
        name = str(item.get("name") or item.get("id") or "").strip()
        if not name:
            raise HarnessError("invalid_targets", "Target entry is missing a name", details={"entry": item})
        normalized[name] = item
    return normalized


def _coerce_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return [str(value)]


def _to_int(value: Any) -> int | None:
    if value in (None, "", False):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise HarnessError("invalid_integer", f"Expected integer-like value, got {value!r}")


def _estimate_tokens_for_text(payload: str) -> int:
    if not payload:
        return 0
    return max(1, len(payload) // 4)


def _to_float(value: Any, *, default: float = 0.0) -> float:
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _normalize_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes", "y", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    return False


def _parse_scalar(value: str) -> Any:
    stripped = value.strip()
    if not stripped:
        return ""
    if stripped.isdigit():
        return int(stripped)
    if stripped.lower() in {"true", "false"}:
        return stripped.lower() == "true"
    return stripped


def _parse_skill_frontmatter(skill_md_path: Path) -> dict[str, Any]:
    text = skill_md_path.read_text(encoding="utf-8", errors="ignore")
    if not text.startswith("---\n"):
        return {}
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        return {}
    block = parts[0].splitlines()[1:]
    data: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in block:
        line = raw_line.rstrip()
        if not line:
            continue
        if line.startswith("  - ") and current_key:
            data.setdefault(current_key, []).append(_parse_scalar(line[4:]))
            continue
        if ":" not in line:
            current_key = None
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value:
            data[key] = _parse_scalar(value)
            current_key = None
        else:
            data[key] = []
            current_key = key
    return data


def _skill_body_summary(skill_md_path: Path) -> str:
    text = skill_md_path.read_text(encoding="utf-8", errors="ignore")
    if text.startswith("---\n") and "\n---\n" in text:
        text = text.split("\n---\n", 1)[1]
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    return lines[0] if lines else ""


def _resolve_skill_dir(path_value: Any, repo_root: Path) -> Path | None:
    if not path_value:
        return None
    path = Path(str(path_value))
    resolved = (repo_root / path).resolve() if not path.is_absolute() else path.resolve()
    if resolved.name == "SKILL.md":
        return resolved.parent
    return resolved


def _relative_to_repo(path: Path | None, repo_root: Path) -> str | None:
    if path is None:
        return None
    try:
        return str(path.relative_to(repo_root))
    except ValueError:
        return str(path)


def _slugify(value: str) -> str:
    lowered = re.sub(r"[^a-z0-9._-]+", "-", value.casefold()).strip("-")
    return lowered or "skill"


def _canonical_skill_id(namespace: str, value: str) -> str:
    candidate = f"{namespace}/{_slugify(value)}"
    if not SKILL_ID_RE.match(candidate):
        raise HarnessError("invalid_skill_id", "Skill id must normalize to a canonical namespace/id form", details={"skill_id": candidate})
    return candidate


def _normalize_skill_status(value: Any, *, external: bool = False) -> str:
    fallback = "quarantined" if external else "active"
    status = str(value or fallback).strip().casefold()
    allowed = {"discovered", "quarantined", "reviewed", "rejected"} if external else {"active", "deprecated", "disabled"}
    if status not in allowed:
        raise HarnessError("invalid_status", "Unsupported skill status", details={"status": value, "allowed": sorted(allowed)})
    return status


def _derive_skill_metadata(skill_dir: Path, repo_root: Path) -> dict[str, Any]:
    skill_md_path = skill_dir / "SKILL.md"
    manifest_path = skill_dir / "skill.json"
    frontmatter = _parse_skill_frontmatter(skill_md_path) if skill_md_path.exists() else {}
    manifest = read_json(manifest_path, required=False) if manifest_path.exists() else None
    if manifest is not None and not isinstance(manifest, dict):
        manifest = {}
    manifest = manifest or {}
    declared_name = str(frontmatter.get("name") or manifest.get("name") or skill_dir.name)
    description = str(
        frontmatter.get("description")
        or manifest.get("description")
        or _skill_body_summary(skill_md_path)
        or ""
    ).strip()
    owner = str(frontmatter.get("owner") or manifest.get("owner") or "")
    tags = _coerce_string_list(frontmatter.get("tags") or manifest.get("tags"))
    category = str(frontmatter.get("category") or manifest.get("category") or skill_dir.parent.name)
    dependencies = _coerce_string_list(
        frontmatter.get("skill_dependencies")
        or manifest.get("skill_dependencies")
        or manifest.get("dependencies")
    )
    risk_markers = sorted(
        {
            marker
            for marker in tags
            if marker.casefold() in {"network", "credentials", "paid", "write", "filesystem", "security", "recovery"}
        }
    )
    metadata_hash = f"sha256:{hash_skill_tree(skill_dir)}" if skill_dir.exists() else None
    return {
        "display_name": declared_name,
        "skill_name": declared_name,
        "description": description,
        "owner": owner,
        "tags": tags,
        "category": category,
        "dependencies": dependencies,
        "risk_markers": risk_markers,
        "skill_dir": skill_dir,
        "skill_md_path": skill_md_path if skill_md_path.exists() else None,
        "manifest_path": manifest_path if manifest_path.exists() else None,
        "metadata_hash": metadata_hash,
        "path": _relative_to_repo(skill_dir, repo_root),
    }


def _entry_source_path(entry: dict[str, Any]) -> Any:
    source = entry.get("source")
    if isinstance(source, dict):
        return source.get("path") or source.get("locator")
    return entry.get("path")


def _trust_level(record: dict[str, Any]) -> str:
    trust = record.get("trust")
    if isinstance(trust, dict):
        return str(trust.get("level") or "")
    return str(trust or "")


def _license_status(record: dict[str, Any]) -> str:
    license_value = record.get("license")
    if isinstance(license_value, dict):
        return str(license_value.get("status") or "")
    if license_value:
        return "declared"
    return "unknown"


def _integrity_status(record: dict[str, Any]) -> str:
    integrity = record.get("integrity")
    if isinstance(integrity, dict):
        return str(integrity.get("status") or "")
    metadata_hash = str(record.get("metadata_hash") or "")
    return "verified" if metadata_hash.startswith("sha256:") else "unknown"


def _iter_source_files(skill_dir: Path) -> list[Path]:
    """Return committed or untracked-but-not-ignored source files.

    Hashing must not depend on runtime artifacts such as workspace/*.txt or
    dist/*.html. Those are gitignored, so ask git for the visible file set and
    fall back to a filesystem walk when git is unavailable.
    """
    try:
        root_text = subprocess.run(
            ["git", "-C", str(skill_dir), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        repo_root = Path(root_text).resolve()
        relative = skill_dir.resolve().relative_to(repo_root)
        listed = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", str(relative)],
            capture_output=True, check=True,
        ).stdout.decode("utf-8")
        files = [repo_root / item for item in listed.split("\0") if item]
    except (OSError, subprocess.SubprocessError, ValueError):
        files = []
        for root, dirnames, filenames in os.walk(skill_dir):
            dirnames[:] = sorted([name for name in dirnames if name not in IGNORED_DIR_NAMES and not name.startswith(".tmp")])
            root_path = Path(root)
            for name in sorted(filenames):
                if not name.startswith("."):
                    files.append(root_path / name)
    selected: list[Path] = []
    for file_path in sorted(files):
        if file_path.name.startswith(".") or not file_path.is_file():
            continue
        relative_parts = file_path.relative_to(skill_dir).parts[:-1]
        if any(part in IGNORED_DIR_NAMES or part.startswith(".") for part in relative_parts):
            continue
        if file_path.suffix.lower() not in SOURCE_EXTENSIONS and file_path.name not in {"SKILL.md", "skill.json"}:
            continue
        selected.append(file_path)
    return selected


def hash_skill_tree(skill_dir: Path) -> str:
    if not skill_dir.exists():
        raise HarnessError("missing_skill_path", f"Skill path does not exist: {skill_dir}", details={"path": str(skill_dir)})
    digest = hashlib.sha256()
    for file_path in _iter_source_files(skill_dir):
        digest.update(str(file_path.relative_to(skill_dir)).encode("utf-8"))
        digest.update(b"\x00")
        digest.update(file_path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def scan_inventory(context: HarnessContext) -> dict[str, Any]:
    skills_root = context.repo_root / "skills-unified"
    if not skills_root.exists():
        raise HarnessError(
            "missing_skills_root",
            f"Skills root does not exist: {skills_root}",
            details={"path": str(skills_root)},
        )
    skills: list[dict[str, Any]] = []
    for category_dir in sorted(path for path in skills_root.iterdir() if path.is_dir() and not path.name.startswith(".")):
        for skill_dir in sorted(path for path in category_dir.iterdir() if path.is_dir() and not path.name.startswith(".")):
            skill_md = skill_dir / "SKILL.md"
            manifest = skill_dir / "skill.json"
            if not skill_md.exists() and not manifest.exists():
                continue
            token_estimate = 0
            if skill_md.exists():
                token_estimate += _estimate_tokens_for_text(skill_md.read_text(encoding="utf-8", errors="ignore"))
            if manifest.exists():
                token_estimate += _estimate_tokens_for_text(manifest.read_text(encoding="utf-8", errors="ignore"))
            record = {
                "id": skill_dir.name,
                "category": category_dir.name,
                "path": str(skill_dir.relative_to(context.repo_root)),
                "skill_md_path": str(skill_md.relative_to(context.repo_root)) if skill_md.exists() else None,
                "manifest_path": str(manifest.relative_to(context.repo_root)) if manifest.exists() else None,
                "file_count": len(_iter_source_files(skill_dir)),
                "token_estimate": token_estimate,
                "hash": hash_skill_tree(skill_dir),
            }
            skills.append(record)
    inventory_payload = {
        "ok": True,
        "command": "inventory.scan",
        "generated_at": utc_now(),
        "repo_root": context.repo_root,
        "skills_root": skills_root,
        "count": len(skills),
        "hash": stable_hash_object(skills),
        "skills": skills,
    }
    return inventory_payload


def scan_source_roots(context: HarnessContext, source_roots: list[Path | str]) -> dict[str, Any]:
    """Inspect arbitrary discovered-skill roots without importing them into the registry."""
    records: list[dict[str, Any]] = []
    missing_roots: list[str] = []
    for raw_root in source_roots:
        root = Path(raw_root).expanduser().resolve()
        if not root.exists():
            missing_roots.append(str(root))
            continue
        if "/plugins/" in str(root):
            source_type = "plugin"
        elif str(root).startswith(str(context.repo_root)):
            source_type = "local"
        elif "/.codex/skills" in str(root):
            source_type = "system"
        else:
            source_type = "external"
        manifests = [root] if root.name == "SKILL.md" else sorted(root.rglob("SKILL.md"))
        for skill_md in manifests:
            if skill_md.name != "SKILL.md" or any(part in IGNORED_DIR_NAMES for part in skill_md.parts):
                continue
            skill_dir = skill_md.parent
            try:
                relative_path = str(skill_dir.relative_to(context.repo_root))
            except ValueError:
                relative_path = str(skill_dir)
            records.append(
                {
                    "inventory_key": stable_hash_object(str(skill_dir))[:16],
                    "id": skill_dir.name,
                    "path": relative_path,
                    "source_root": str(root),
                    "source_type": source_type,
                    "skill_md_path": str(skill_md),
                    "token_estimate": _estimate_tokens_for_text(skill_md.read_text(encoding="utf-8", errors="ignore")),
                    "hash": hash_skill_tree(skill_dir),
                }
            )
    records.sort(key=lambda item: (item["id"].casefold(), item["path"]))
    duplicate_names = {
        name: [item["inventory_key"] for item in records if item["id"] == name]
        for name in sorted({item["id"] for item in records})
        if sum(1 for item in records if item["id"] == name) > 1
    }
    return {
        "ok": not missing_roots,
        "command": "inventory.scan",
        "generated_at": utc_now(),
        "scope": "discovered_sources",
        "count": len(records),
        "missing_roots": missing_roots,
        "duplicate_names": duplicate_names,
        "skills": records,
        "hash": stable_hash_object(records),
    }


def _inventory_map(inventory_payload: dict[str, Any], repo_root: Path) -> dict[str, dict[str, Any]]:
    mapping: dict[str, dict[str, Any]] = {}
    for item in inventory_payload.get("skills", []):
        item_copy = dict(item)
        item_copy["path"] = (repo_root / Path(item["path"])).resolve()
        skill_md_path = item.get("skill_md_path")
        item_copy["skill_md_path"] = (repo_root / Path(skill_md_path)).resolve() if skill_md_path else None
        mapping[item["id"]] = item_copy
    return mapping


def _inventory_index(inventory_payload: dict[str, Any], repo_root: Path) -> dict[str, dict[str, dict[str, Any]]]:
    by_id = _inventory_map(inventory_payload, repo_root)
    by_name: dict[str, dict[str, Any]] = {}
    by_path: dict[str, dict[str, Any]] = {}
    for item in by_id.values():
        by_name[item["id"]] = item
        by_path[str(item["path"])] = item
        skill_md_path = item.get("skill_md_path")
        if skill_md_path is not None:
            by_path[str(skill_md_path)] = item
    return {"by_id": by_id, "by_name": by_name, "by_path": by_path}


def _taxonomy_overrides_path(context: HarnessContext) -> Path:
    return context.state_dir / DEFAULT_TAXONOMY_OVERRIDES


def _load_taxonomy_overrides(context: HarnessContext) -> dict[str, Any]:
    raw = read_json(_taxonomy_overrides_path(context), required=False)
    if raw is None:
        return {"version": 1, "groups": {}}
    if not isinstance(raw, dict):
        raise HarnessError("invalid_taxonomy_overrides", "Taxonomy overrides must be an object")
    groups = raw.get("groups")
    if not isinstance(groups, dict):
        raw["groups"] = {}
    raw.setdefault("version", 1)
    return raw


def _base_peer_group(view: dict[str, Any]) -> str:
    category = _slugify(str(view.get("category") or "uncategorized"))
    tags = sorted({_slugify(item) for item in _coerce_string_list(view.get("tags")) if item})
    tag_suffix = "-".join(tags[:3]) if tags else "generic"
    return f"{PEER_GROUP_PREFIX}{category}/{tag_suffix}"


def _apply_taxonomy_overrides(view: dict[str, Any], overrides: dict[str, Any]) -> str:
    skill_id = str(view["skill_id"])
    base_group = _base_peer_group(view)
    groups = overrides.get("groups", {}) if isinstance(overrides.get("groups"), dict) else {}
    assigned_group = base_group
    for group_id, rule in groups.items():
        if not isinstance(rule, dict):
            continue
        include = set(_coerce_string_list(rule.get("include")))
        exclude = set(_coerce_string_list(rule.get("exclude")))
        if skill_id in exclude:
            continue
        if skill_id in include:
            assigned_group = group_id
            break
    return assigned_group


def _recent_discovery_candidates(context: HarnessContext, *, limit: int = 200) -> list[dict[str, Any]]:
    db_path = context.state_dir / DEFAULT_EVENT_DB
    if not db_path.exists():
        return []
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    candidates: dict[str, dict[str, Any]] = {}
    try:
        rows = conn.execute(
            "SELECT payload_json FROM external_discoveries ORDER BY created_at DESC LIMIT ?",
            (max(1, limit),),
        ).fetchall()
    finally:
        conn.close()
    for row in rows:
        payload = json.loads(row["payload_json"])
        for candidate in payload.get("candidates", []):
            if candidate.get("id") not in candidates:
                candidates[str(candidate["id"])] = dict(candidate)
    return list(candidates.values())


def _build_registry_record_by_path(registry: dict[str, dict[str, Any]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for skill_id, record in registry.items():
        path = record.get("path")
        if isinstance(path, Path):
            mapping[str(path)] = skill_id
        source_path = _entry_source_path(record)
        if source_path:
            mapping[str(source_path)] = skill_id
    return mapping


def _build_skill_view(
    *,
    repo_root: Path,
    skill_id: str,
    source_kind: str,
    status: str,
    record: dict[str, Any] | None,
    inventory_item: dict[str, Any] | None,
    discovery_candidate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source_path = _resolve_skill_dir(
        _entry_source_path(record or discovery_candidate or {}) or (inventory_item or {}).get("skill_md_path") or (inventory_item or {}).get("path"),
        repo_root,
    )
    derived = _derive_skill_metadata(source_path, repo_root) if source_path and source_path.exists() else {}
    metadata = record.get("metadata") if isinstance((record or {}).get("metadata"), dict) else {}
    display_name = str(
        metadata.get("display_name")
        or metadata.get("skill_name")
        or (record or {}).get("name")
        or (discovery_candidate or {}).get("name")
        or derived.get("display_name")
        or (inventory_item or {}).get("id")
        or skill_id
    )
    tags = sorted(
        {
            *(_coerce_string_list((record or {}).get("tags"))),
            *(_coerce_string_list(metadata.get("tags"))),
            *(_coerce_string_list((discovery_candidate or {}).get("tags"))),
            *(_coerce_string_list(derived.get("tags"))),
        }
    )
    dependencies = sorted(
        {
            *(_coerce_string_list((record or {}).get("skill_dependencies"))),
            *(_coerce_string_list((record or {}).get("dependencies"))),
            *(_coerce_string_list(derived.get("dependencies"))),
        }
    )
    view = {
        "skill_id": skill_id,
        "display_name": display_name,
        "canonical_id": skill_id,
        "source_kind": source_kind,
        "status": status,
        "category": str(
            (record or {}).get("category")
            or metadata.get("category")
            or (discovery_candidate or {}).get("category")
            or derived.get("category")
            or "uncategorized"
        ),
        "description": str(
            (record or {}).get("description")
            or metadata.get("description")
            or (discovery_candidate or {}).get("description")
            or derived.get("description")
            or ""
        ).strip(),
        "description_source": "registry"
        if str((record or {}).get("description") or metadata.get("description") or "").strip()
        else ("derived" if derived.get("description") else "missing"),
        "owner": str((record or {}).get("owner") or derived.get("owner") or ""),
        "tags": tags,
        "dependencies": dependencies,
        "risk_markers": sorted(
            {
                *(_coerce_string_list((record or {}).get("risk_markers"))),
                *(_coerce_string_list(derived.get("risk_markers"))),
            }
        ),
        "path": _relative_to_repo(source_path, repo_root),
        "skill_md_path": _relative_to_repo(derived.get("skill_md_path"), repo_root),
        "manifest_path": _relative_to_repo(derived.get("manifest_path"), repo_root),
        "inventory_id": (inventory_item or {}).get("id"),
        "inventory_hash": (inventory_item or {}).get("hash"),
        "token_estimate": _to_int((record or {}).get("token_estimate") or (inventory_item or {}).get("token_estimate") or 0) or 0,
        "metadata_hash": (record or {}).get("metadata_hash") or derived.get("metadata_hash"),
        "trust_level": _trust_level(record or {}),
        "license_status": _license_status(record or {}),
        "integrity_status": _integrity_status(record or {}),
        "distribution": dict((record or {}).get("distribution") or {}),
        "governance": {
            "deleted": _normalize_bool(((record or {}).get("tombstone") or {}).get("deleted")),
            "tombstone": dict((record or {}).get("tombstone") or {}),
            "quarantined": _normalize_bool((record or {}).get("quarantined") or (discovery_candidate or {}).get("status") == "quarantined"),
            "disabled": _normalize_bool((record or {}).get("disabled") or status == "disabled"),
        },
        "raw_record": _serialize_skill_record(record or {}),
        "discovery_candidate": json_ready(discovery_candidate) if discovery_candidate else None,
    }
    return view


def skill_catalog(
    context: HarnessContext,
    *,
    source: str | None = None,
    status: str | None = None,
    category: str | None = None,
    peer_group: str | None = None,
    distribution_status: str | None = None,
    query: str | None = None,
    page: int = 1,
    page_size: int = 100,
) -> dict[str, Any]:
    ensure_state(context)
    inventory = scan_inventory(context)
    registry_raw, _ = _load_registry_document(context, required=False)
    registry = _normalize_skill_records(registry_raw or {"skills": []}, context.repo_root)
    registry_by_path = _build_registry_record_by_path(registry)
    external_raw = read_json(_external_registry_path(context), required=False) or {"entries": []}
    external_entries = external_raw.get("entries", []) if isinstance(external_raw, dict) else []
    inventory_index = _inventory_index(inventory, context.repo_root)
    discovery_candidates = _recent_discovery_candidates(context)
    views: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for skill_id, record in registry.items():
        inventory_item = None
        path = record.get("path")
        if isinstance(path, Path):
            inventory_item = inventory_index["by_path"].get(str(path)) or inventory_index["by_path"].get(str(path / "SKILL.md"))
        views.append(
            _build_skill_view(
                repo_root=context.repo_root,
                skill_id=skill_id,
                source_kind="managed",
                status=_normalize_skill_status(record.get("status")),
                record=record,
                inventory_item=inventory_item,
            )
        )
        seen_ids.add(skill_id)
    for entry in external_entries:
        if not isinstance(entry, dict):
            continue
        skill_id = str(entry.get("id") or "").strip()
        if not skill_id:
            continue
        views.append(
            _build_skill_view(
                repo_root=context.repo_root,
                skill_id=skill_id,
                source_kind="external-registry",
                status=_normalize_skill_status(entry.get("status"), external=True),
                record=entry,
                inventory_item=None,
            )
        )
        seen_ids.add(skill_id)
    for item in inventory.get("skills", []):
        inventory_path = str((context.repo_root / item["path"]).resolve())
        if inventory_path in registry_by_path:
            continue
        skill_id = _canonical_skill_id("mode", str(item["id"]))
        if skill_id in seen_ids:
            continue
        views.append(
            _build_skill_view(
                repo_root=context.repo_root,
                skill_id=skill_id,
                source_kind="recent-discovery",
                status="discovered",
                record=None,
                inventory_item=item,
            )
        )
        seen_ids.add(skill_id)
    for candidate in discovery_candidates:
        skill_id = str(candidate.get("id") or "")
        if not skill_id or skill_id in seen_ids:
            continue
        views.append(
            _build_skill_view(
                repo_root=context.repo_root,
                skill_id=skill_id,
                source_kind="recent-discovery",
                status=_normalize_skill_status(candidate.get("status"), external=True),
                record=None,
                inventory_item=None,
                discovery_candidate=candidate,
            )
        )
        seen_ids.add(skill_id)
    overrides = _load_taxonomy_overrides(context)
    for view in views:
        view["peer_group"] = _apply_taxonomy_overrides(view, overrides)
    filtered = []
    query_tokens = [token for token in re.split(r"\s+", (query or "").strip().casefold()) if token]
    for view in views:
        if source and view["source_kind"] != source:
            continue
        if status and view["status"] != status:
            continue
        if category and view["category"] != category:
            continue
        if peer_group and view["peer_group"] != peer_group:
            continue
        if distribution_status and str(view.get("distribution", {}).get("status") or "") != distribution_status:
            continue
        haystack = " ".join(
            [
                str(view.get("skill_id") or ""),
                str(view.get("display_name") or ""),
                str(view.get("description") or ""),
                str(view.get("category") or ""),
                " ".join(view.get("tags") or []),
            ]
        ).casefold()
        if query_tokens and not all(token in haystack for token in query_tokens):
            continue
        filtered.append(view)
    filtered.sort(key=lambda item: (item["source_kind"], item["category"], item["display_name"].casefold(), item["skill_id"]))
    page = max(1, page)
    page_size = max(1, min(page_size, 500))
    start = (page - 1) * page_size
    items = filtered[start : start + page_size]
    return {
        "ok": True,
        "command": "skills.list",
        "generated_at": utc_now(),
        "version": SKILL_HARNESS_API_VERSION,
        "count": len(items),
        "total": len(filtered),
        "page": page,
        "page_size": page_size,
        "control_plane_hash": _control_plane_hash(context),
        "items": items,
    }


def skill_detail(context: HarnessContext, skill_id: str) -> dict[str, Any]:
    catalog = skill_catalog(context, page_size=1000)
    for view in catalog["items"]:
        if view["skill_id"] == skill_id:
            usage = skill_usage_snapshot(context, skill_ids=[skill_id]).get("items", [])
            test_plans = list_test_plans(context, skill_id=skill_id).get("items", [])
            assessments = list_assessment_results(context, skill_id=skill_id).get("items", [])
            scorecard = skill_governance_scorecard(context, skill_id=skill_id)
            return {
                "ok": True,
                "command": "skills.get",
                "generated_at": utc_now(),
                "skill": view,
                "usage": usage[0] if usage else None,
                "test_plans": test_plans,
                "assessment_results": assessments,
                "scorecard": scorecard,
            }
    raise HarnessError("unknown_skill", "Unknown skill id", details={"skill_id": skill_id})


def _policy_violations(
    record: dict[str, Any],
    policies: dict[str, Any],
    *,
    repo_root: Path,
) -> list[str]:
    """Return deterministic policy violations for a normalized registry record."""
    violations: list[str] = []
    source = record.get("source") if isinstance(record.get("source"), dict) else {}
    source_type = str(source.get("type") or source.get("kind") or "local")
    allowed_types = set(_coerce_string_list(policies.get("allowed_source_types")))
    if allowed_types and source_type not in allowed_types:
        violations.append("source_type")

    trust = str(record.get("trust") or policies.get("default_trust") or "first_party")
    allowed_trust = set(_coerce_string_list(policies.get("allowed_trust_levels")))
    if allowed_trust and trust not in allowed_trust:
        violations.append("trust")

    status = str(record.get("status") or policies.get("default_status") or "active")
    allowed_statuses = set(_coerce_string_list(policies.get("allowed_statuses")))
    if allowed_statuses and status not in allowed_statuses:
        violations.append("status")

    path = record.get("path")
    allowed_roots = [
        (repo_root / Path(item)).resolve()
        for item in _coerce_string_list(policies.get("allowed_source_roots"))
    ]
    if allowed_roots:
        if not isinstance(path, Path) or not any(root == path or root in path.parents for root in allowed_roots):
            violations.append("source_root")
    return violations


def validate_registry(context: HarnessContext) -> dict[str, Any]:
    registry_raw, registry_path = _load_registry_document(context)
    policies_raw, _ = _load_policies_document(context)
    inventory = scan_inventory(context)
    inventory_index = _inventory_index(inventory, context.repo_root)
    inventory_by_id = inventory_index["by_id"]
    normalized = _normalize_skill_records(registry_raw, context.repo_root)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen_paths: dict[str, str] = {}
    seen_aliases: dict[str, str] = {}
    matched_inventory_ids: set[str] = set()
    for skill_id, record in normalized.items():
        for required_key in ("name", "description", "category", "tags", "license", "owner", "platforms", "aliases"):
            if required_key not in record:
                errors.append({"code": "missing_required_metadata", "skill_id": skill_id, "field": required_key})
        aliases = _coerce_string_list(record.get("aliases")) + _coerce_string_list(record.get("name"))
        for alias in aliases:
            normalized_alias = alias.casefold()
            owner = seen_aliases.get(normalized_alias)
            if owner and owner != skill_id:
                errors.append({"code": "alias_conflict", "skill_id": skill_id, "other_skill_id": owner, "alias": alias})
            else:
                seen_aliases[normalized_alias] = skill_id
        path = record.get("path")
        skill_name = record.get("skill_name")
        if path is None:
            inventory_item = inventory_by_id.get(skill_id) or inventory_index["by_name"].get(str(skill_name or ""))
            if inventory_item:
                inferred_path = inventory_item["path"]
                record["path"] = inferred_path
                matched_inventory_ids.add(inventory_item["id"])
                warnings.append(
                    {
                        "code": "registry_path_inferred",
                        "skill_id": skill_id,
                        "path": str(inferred_path),
                    }
                )
            else:
                errors.append({"code": "missing_path", "skill_id": skill_id})
                continue
        path_str = str(record["path"])
        if path_str in seen_paths:
            errors.append(
                {
                    "code": "duplicate_path",
                    "skill_id": skill_id,
                    "other_skill_id": seen_paths[path_str],
                    "path": path_str,
                }
            )
        else:
            seen_paths[path_str] = skill_id
        if not Path(record["path"]).exists():
            errors.append({"code": "missing_skill_path", "skill_id": skill_id, "path": path_str})
        else:
            inventory_item = (
                inventory_by_id.get(skill_id)
                or inventory_index["by_name"].get(str(skill_name or ""))
                or inventory_index["by_path"].get(path_str)
            )
            if inventory_item is not None:
                matched_inventory_ids.add(inventory_item["id"])
        violations = _policy_violations(record, policies_raw, repo_root=context.repo_root)
        if violations:
            errors.append({"code": "policy_violation", "skill_id": skill_id, "violations": violations})
    for skill_id, item in inventory_by_id.items():
        if skill_id not in matched_inventory_ids:
            warnings.append({"code": "unregistered_inventory_skill", "skill_id": skill_id, "path": str(item["path"])})
    return {
        "ok": not errors,
        "command": "registry.validate",
        "generated_at": utc_now(),
        "registry_path": registry_path,
        "control_plane": control_plane_summary(context),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "registry_hash": stable_hash_object({key: _serialize_skill_record(value, portable=True) for key, value in normalized.items()}),
    }


def _serialize_skill_record(record: dict[str, Any], *, portable: bool = False) -> dict[str, Any]:
    payload = dict(record)
    if isinstance(payload.get("path"), Path):
        if portable:
            # Registry integrity must not depend on the checkout location.
            payload["path"] = str(payload.get("path_input") or payload["path"].name)
        else:
            payload["path"] = str(payload["path"])
    return payload


def _load_profile_overlay(context: HarnessContext, profile_name: str) -> dict[str, Any]:
    overlay_path = context.state_dir / OVERLAYS_DIRNAME / f"{profile_name}.json"
    overlay = read_json(overlay_path, required=False)
    if overlay is None:
        return {}
    if not isinstance(overlay, dict):
        raise HarnessError(
            "invalid_overlay",
            f"Profile overlay must be an object: {overlay_path}",
            details={"path": str(overlay_path)},
        )
    return overlay


def _canonical_profile_name(profile: dict[str, Any]) -> str:
    return str(profile.get("profile_id") or profile.get("name") or profile.get("id") or "").strip()


def _merge_profile_definition(
    profile_name: str,
    profiles: dict[str, dict[str, Any]],
    *,
    seen: set[str] | None = None,
) -> dict[str, Any]:
    if profile_name not in profiles:
        raise HarnessError("unknown_profile", f"Unknown profile: {profile_name}", details={"profile": profile_name})
    seen = set() if seen is None else seen
    if profile_name in seen:
        raise HarnessError("cyclic_profile", f"Cyclic profile include detected for {profile_name}", details={"profile": profile_name})
    seen.add(profile_name)
    profile = dict(profiles[profile_name])
    merged: dict[str, Any] = {}
    merged_defaults: dict[str, Any] = {}
    merged_constraints: dict[str, Any] = {}
    merged_includes: list[Any] = []
    for parent_name in _coerce_string_list(profile.get("extends")):
        parent = _merge_profile_definition(parent_name, profiles, seen=seen)
        merged.update({key: value for key, value in parent.items() if key not in {"defaults", "constraints", "includes"}})
        merged_defaults.update(parent.get("defaults", {}))
        merged_constraints.update(parent.get("constraints", {}))
        merged_includes.extend(parent.get("includes", []))
    merged.update({key: value for key, value in profile.items() if key not in {"defaults", "constraints", "includes"}})
    merged_defaults.update(profile.get("defaults", {}))
    merged_constraints.update(profile.get("constraints", {}))
    merged_includes.extend(profile.get("includes", []))
    merged["defaults"] = merged_defaults
    merged["constraints"] = merged_constraints
    merged["includes"] = merged_includes
    seen.remove(profile_name)
    return merged


def _registry_skill_candidates(
    profile: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    *,
    policies: dict[str, Any],
    repo_root: Path,
) -> list[str]:
    skills_root = profile.get("skills_root")
    if not skills_root:
        return []
    skills_root_path = (repo_root / Path(str(skills_root))).resolve()
    selected: list[str] = []
    for skill_id, record in registry.items():
        path = record.get("path")
        if not isinstance(path, Path):
            continue
        if path != skills_root_path and skills_root_path not in path.parents:
            continue
        if _policy_violations(record, policies, repo_root=repo_root):
            continue
        status = str(record.get("status") or policies.get("default_status") or "active")
        if status != "active":
            continue
        selected.append(skill_id)
    return selected


def _resolve_registry_record(
    registry: dict[str, dict[str, Any]],
    inventory_index: dict[str, dict[str, dict[str, Any]]],
    skill_id: str,
) -> dict[str, Any] | None:
    record = registry.get(skill_id)
    if record is not None:
        return record
    inventory_item = inventory_index["by_id"].get(skill_id) or inventory_index["by_name"].get(skill_id)
    if inventory_item is None:
        return None
    return {
        "id": inventory_item["id"],
        "path": inventory_item["path"],
        "token_estimate": inventory_item["token_estimate"],
        "disabled": False,
        "quarantined": False,
        "core": False,
        "active_core": False,
    }


def _profile_budget_limits(profile: dict[str, Any]) -> tuple[int, int]:
    defaults = profile.get("defaults", {}) if isinstance(profile.get("defaults"), dict) else {}
    max_skills = _to_int(
        profile.get("max_skill_count", profile.get("max_skills", profile.get("count_budget", profile.get("skill_budget"))))
        or defaults.get("max_skill_count")
        or defaults.get("max_skills")
    )
    max_tokens = _to_int(
        profile.get("max_metadata_tokens", profile.get("max_tokens", profile.get("token_budget")))
        or defaults.get("max_metadata_tokens")
        or defaults.get("max_tokens")
        or defaults.get("token_budget")
    )
    return max_skills or DEFAULT_MAX_SKILL_COUNT, max_tokens or DEFAULT_MAX_METADATA_TOKENS


def _trim_profile_budget(
    resolved: list[dict[str, Any]],
    *,
    max_skills: int,
    max_tokens: int,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    def totals(items: list[dict[str, Any]]) -> tuple[int, int]:
        return len(items), sum(int(item["token_estimate"]) for item in items)

    count, tokens = totals(resolved)
    if count > max_skills or tokens > max_tokens:
        candidates = [item["id"] for item in reversed(resolved) if not item.get("active_core")]
        raise HarnessError(
            "profile_budget_exceeded",
            "Profile exceeds its skill or metadata-token budget",
            details={
                "count": count,
                "token_total": tokens,
                "max_skill_count": max_skills,
                "max_metadata_tokens": max_tokens,
                "cleanup_candidates": candidates,
            },
        )
    return list(resolved), {"budget": []}


def _resolve_profile_tree(
    profile_name: str,
    profiles: dict[str, dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    *,
    policies: dict[str, Any],
    repo_root: Path,
    seen: set[str] | None = None,
) -> tuple[list[str], set[str], list[str], dict[str, Any]]:
    profile = _merge_profile_definition(profile_name, profiles, seen=seen)
    seen = set() if seen is None else seen
    canonical_name = _canonical_profile_name(profile) or profile_name
    if canonical_name in seen:
        raise HarnessError("cyclic_profile", f"Cyclic profile include detected for {profile_name}", details={"profile": profile_name})
    seen.add(canonical_name)

    includes: list[str] = []
    excludes: set[str] = set()
    active_core: list[str] = []

    parent_profiles = (
        _coerce_string_list(profile.get("extends"))
        + _coerce_string_list(profile.get("include_profiles"))
    )
    for item in parent_profiles:
        child_includes, child_excludes, child_core, _ = _resolve_profile_tree(
            item,
            profiles,
            registry,
            policies=policies,
            repo_root=repo_root,
            seen=seen,
        )
        includes.extend(child_includes)
        excludes.update(child_excludes)
        active_core.extend(child_core)

    for raw_item in profile.get("includes", []):
        if isinstance(raw_item, dict):
            if "profile" in raw_item:
                child_name = str(raw_item["profile"])
                child_includes, child_excludes, child_core, _ = _resolve_profile_tree(
                    child_name,
                    profiles,
                    registry,
                    policies=policies,
                    repo_root=repo_root,
                    seen=seen,
                )
                includes.extend(child_includes)
                excludes.update(child_excludes)
                active_core.extend(child_core)
            elif "skill" in raw_item:
                includes.append(str(raw_item["skill"]))
            elif "skills" in raw_item:
                includes.extend(_coerce_string_list(raw_item["skills"]))
        else:
            item = str(raw_item)
            if item in profiles:
                child_includes, child_excludes, child_core, _ = _resolve_profile_tree(
                    item,
                    profiles,
                    registry,
                    policies=policies,
                    repo_root=repo_root,
                    seen=seen,
                )
                includes.extend(child_includes)
                excludes.update(child_excludes)
                active_core.extend(child_core)
            else:
                includes.append(item)

    includes.extend(_coerce_string_list(profile.get("skills")))
    includes.extend(_coerce_string_list(profile.get("include_skills")))
    if profile.get("skills_root"):
        includes.extend(_registry_skill_candidates(profile, registry, policies=policies, repo_root=repo_root))
    excludes.update(_coerce_string_list(profile.get("exclude_skills")))
    excludes.update(_coerce_string_list(profile.get("excludes")))
    active_core.extend(_coerce_string_list(profile.get("active_core")))
    seen.remove(canonical_name)
    return includes, excludes, active_core, profile


def resolve_profile(context: HarnessContext, profile_name: str) -> dict[str, Any]:
    registry_raw, registry_path = _load_registry_document(context)
    profiles_raw, profiles_path = _load_profiles_document(context)
    policies_raw, policies_path = _load_policies_document(context)
    inventory = scan_inventory(context)
    inventory_index = _inventory_index(inventory, context.repo_root)
    inventory_by_id = inventory_index["by_id"]
    registry = _normalize_skill_records(registry_raw, context.repo_root)
    profiles, global_active_core = _normalize_profiles(profiles_raw)
    overlay = _load_profile_overlay(context, profile_name)
    includes, excludes, active_core, profile = _resolve_profile_tree(
        profile_name,
        profiles,
        registry,
        policies=policies_raw,
        repo_root=context.repo_root,
    )

    ordered_ids: list[str] = []
    seen: set[str] = set()
    dropped: dict[str, list[str]] = {
        "excluded": [],
        "policy": [],
        "disabled": [],
        "quarantined": [],
        "missing_registry": [],
        "missing_path": [],
    }

    overlay_excludes = set(_coerce_string_list(overlay.get("extra_excludes")))
    excludes.update(overlay_excludes)

    for skill_id in includes:
        if skill_id in seen:
            continue
        seen.add(skill_id)
        if skill_id in excludes:
            dropped["excluded"].append(skill_id)
            continue
        record = _resolve_registry_record(registry, inventory_index, skill_id)
        if record is None:
            dropped["missing_registry"].append(skill_id)
            continue
        if _policy_violations(record, policies_raw, repo_root=context.repo_root):
            dropped["policy"].append(skill_id)
            continue
        if record.get("disabled"):
            dropped["disabled"].append(skill_id)
            continue
        if record.get("quarantined"):
            dropped["quarantined"].append(skill_id)
            continue
        if not record.get("path") or not Path(record["path"]).exists():
            dropped["missing_path"].append(skill_id)
            continue
        ordered_ids.append(skill_id)

    preferred_order = _coerce_string_list(overlay.get("preferred_order"))
    if preferred_order:
        preferred = [skill_id for skill_id in preferred_order if skill_id in ordered_ids]
        remaining = [skill_id for skill_id in ordered_ids if skill_id not in set(preferred)]
        ordered_ids = preferred + remaining

    tail_core_candidates = global_active_core + active_core
    for skill_id, record in registry.items():
        if record.get("core") and record.get("active_core"):
            tail_core_candidates.append(skill_id)

    for skill_id in tail_core_candidates:
        if skill_id in excludes or skill_id in ordered_ids:
            continue
        record = _resolve_registry_record(registry, inventory_index, skill_id)
        if record is None:
            continue
        if _policy_violations(record, policies_raw, repo_root=context.repo_root):
            dropped["policy"].append(skill_id)
            continue
        if record.get("disabled") or record.get("quarantined"):
            continue
        if not record.get("path") or not Path(record["path"]).exists():
            continue
        ordered_ids.append(skill_id)

    resolved: list[dict[str, Any]] = []
    total_tokens = 0
    for skill_id in ordered_ids:
        record = _resolve_registry_record(registry, inventory_index, skill_id)
        if record is None:
            continue
        token_estimate = record.get("token_estimate")
        inventory_item = (
            inventory_by_id.get(skill_id)
            or inventory_index["by_name"].get(str(record.get("skill_name") or ""))
            or inventory_index["by_path"].get(str(record["path"]))
        )
        if token_estimate is None and inventory_item is not None:
            token_estimate = inventory_item["token_estimate"]
        if token_estimate is None:
            skill_md_path = Path(record["path"]) / "SKILL.md"
            token_estimate = (
                _estimate_tokens_for_text(skill_md_path.read_text(encoding="utf-8", errors="ignore"))
                if skill_md_path.exists()
                else 0
            )
        total_tokens += token_estimate
        resolved.append(
            {
                "id": skill_id,
                "install_name": str(record.get("skill_name") or skill_id.rsplit("/", 1)[-1]),
                "path": str(Path(record["path"]).relative_to(context.repo_root)),
                "token_estimate": token_estimate,
                "hash": hash_skill_tree(Path(record["path"])),
                "tree_sha256": hash_skill_tree(Path(record["path"])),
                "core": bool(record.get("core")),
                "active_core": bool(record.get("active_core")),
            }
        )

    max_skills, max_tokens = _profile_budget_limits(profile)
    resolved, budget_dropped = _trim_profile_budget(
        resolved,
        max_skills=max_skills,
        max_tokens=max_tokens,
    )
    dropped.update(budget_dropped)
    total_tokens = sum(int(item["token_estimate"]) for item in resolved)

    payload = {
        "ok": True,
        "command": "profile.resolve",
        "generated_at": utc_now(),
        "profile": profile_name,
        "profile_path": profiles_path,
        "policies_path": policies_path,
        "registry_path": registry_path,
        "overlay_applied": bool(overlay),
        "budgets": {
            "max_skill_count": max_skills,
            "max_metadata_tokens": max_tokens,
            "max_skills": max_skills,
            "max_tokens": max_tokens,
        },
        "selected_count": len(resolved),
        "total_tokens": total_tokens,
        "dropped": dropped,
        "skills": resolved,
    }
    payload["hash"] = stable_hash_object(payload["skills"])
    return payload


def build_lock(context: HarnessContext, profile_names: list[str] | None = None) -> dict[str, Any]:
    profiles_raw, _ = _load_profiles_document(context)
    profiles, _ = _normalize_profiles(profiles_raw)
    canonical_profiles = sorted({_canonical_profile_name(profile) for profile in profiles.values() if _canonical_profile_name(profile)})
    chosen_profiles = sorted(profile_names or canonical_profiles)
    resolved_profiles = {name: resolve_profile(context, name) for name in chosen_profiles}
    registry_validation = validate_registry(context)
    control_plane = control_plane_summary(context)
    lock = {
        "version": 1,
        "registry_hash": registry_validation["registry_hash"],
        "profiles": {
            name: {
                "hash": resolved["hash"],
                "selected_count": resolved["selected_count"],
                "total_tokens": resolved["total_tokens"],
                "skills": resolved["skills"],
            }
            for name, resolved in resolved_profiles.items()
        },
    }
    lock["hash"] = stable_hash_object(lock["profiles"])
    return lock


def lock_update(
    context: HarnessContext,
    *,
    profile_names: list[str] | None = None,
    write: bool = False,
    lock_path: Path | None = None,
) -> dict[str, Any]:
    ensure_state(context)
    destination = lock_path or (context.repo_root / DEFAULT_LOCK_PATH)
    payload = build_lock(context, profile_names)
    result = {
        "ok": True,
        "command": "lock.update",
        "generated_at": utc_now(),
        "dry_run": not write,
        "lock_path": destination,
        "lock": payload,
    }
    if write:
        write_json(destination, payload)
    return result


def _load_existing_lock(path: Path) -> dict[str, Any]:
    existing = read_json(path)
    if not isinstance(existing, dict):
        raise HarnessError("invalid_lock", f"Lock file must contain an object: {path}", details={"path": str(path)})
    return existing


def lock_check(
    context: HarnessContext,
    *,
    profile_names: list[str] | None = None,
    lock_path: Path | None = None,
) -> dict[str, Any]:
    destination = lock_path or (context.repo_root / DEFAULT_LOCK_PATH)
    existing = _load_existing_lock(destination)
    current = build_lock(context, profile_names)
    diffs: list[dict[str, Any]] = []
    existing_profiles = existing.get("profiles", {})
    current_profiles = current.get("profiles", {})
    for profile_name in sorted(set(existing_profiles) | set(current_profiles)):
        if profile_name not in existing_profiles:
            diffs.append({"profile": profile_name, "status": "missing_in_lock"})
            continue
        if profile_name not in current_profiles:
            diffs.append({"profile": profile_name, "status": "missing_current"})
            continue
        if existing_profiles[profile_name].get("hash") != current_profiles[profile_name].get("hash"):
            diffs.append(
                {
                    "profile": profile_name,
                    "status": "hash_mismatch",
                    "expected": existing_profiles[profile_name].get("hash"),
                    "actual": current_profiles[profile_name].get("hash"),
                }
            )
    if existing.get("registry_hash") != current.get("registry_hash"):
        diffs.append(
            {
                "status": "registry_hash_mismatch",
                "expected": existing.get("registry_hash"),
                "actual": current.get("registry_hash"),
            }
        )
    return {
        "ok": not diffs,
        "command": "lock.check",
        "generated_at": utc_now(),
        "lock_path": destination,
        "diff_count": len(diffs),
        "diffs": diffs,
        "current_hash": current["hash"],
        "expected_hash": existing.get("hash"),
    }


def _default_target(profile_name: str | None = None) -> dict[str, Any]:
    return {
        "name": "default",
        "path": str(Path.home() / ".agents" / "skills"),
        "profile": profile_name or "project/modeskills",
        "strategy": "symlink",
    }


def _target_path(context: HarnessContext, raw_path: str) -> Path:
    """Resolve a target path without interpreting a relative path from the caller's shell."""
    expanded = Path(os.path.expanduser(raw_path))
    return expanded.resolve() if expanded.is_absolute() else (context.repo_root / expanded).resolve()


def _resolve_target(context: HarnessContext, target_name: str | None, profile_name: str | None) -> dict[str, Any]:
    raw_targets, _ = _load_targets_document(context, required=False)
    targets = _normalize_targets(raw_targets)
    if target_name:
        if target_name not in targets:
            raise HarnessError(
                "unknown_target",
                f"Unknown deployment target: {target_name}",
                details={"available_targets": sorted(targets)},
            )
        target = dict(targets[target_name])
    elif targets:
        if "default" in targets:
            target = dict(targets["default"])
        else:
            first_key = sorted(targets)[0]
            target = dict(targets[first_key])
    else:
        target = _default_target(profile_name)
    if profile_name:
        target["profile"] = profile_name
    if not target.get("profile"):
        raise HarnessError(
            "missing_target_profile",
            "Deployment target does not declare a profile and no --profile was provided",
            details={"target": target},
        )
    target.setdefault("name", target_name or "default")
    target.setdefault("adapter", "generic")
    return target


def _read_target_marker(target_path: Path) -> dict[str, Any]:
    marker_path = target_path / TARGET_MARKER
    marker = read_json(marker_path, required=False)
    if marker is None:
        return {}
    if not isinstance(marker, dict):
        raise HarnessError("invalid_target_marker", f"Invalid marker file: {marker_path}", details={"path": str(marker_path)})
    return marker


def build_deploy_plan(
    context: HarnessContext,
    *,
    profile_name: str | None = None,
    target_name: str | None = None,
) -> dict[str, Any]:
    target = _resolve_target(context, target_name, profile_name)
    resolved = resolve_profile(context, str(target["profile"]))
    target_path = _target_path(context, str(target["path"]))
    desired = {
        item["id"]: {
            "source": (context.repo_root / item["path"]).resolve(),
            "install_name": item["install_name"],
        }
        for item in resolved["skills"]
    }
    marker = _read_target_marker(target_path) if target_path.exists() and target_path.is_dir() else {}
    managed_entries = marker.get("managed_entries", {})

    actions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for skill_id, desired_entry in desired.items():
        seen_ids.add(skill_id)
        source_path = desired_entry["source"]
        install_name = desired_entry["install_name"]
        target_entry = target_path / install_name
        if not target_entry.exists() and not target_entry.is_symlink():
            actions.append({"action": "link", "skill_id": skill_id, "install_name": install_name, "source": str(source_path), "target": str(target_entry)})
            continue
        if target_entry.is_symlink():
            current_target = target_entry.resolve()
            if current_target == source_path:
                actions.append({"action": "noop", "skill_id": skill_id, "install_name": install_name, "source": str(source_path), "target": str(target_entry)})
                continue
            if managed_entries.get(skill_id):
                actions.append({"action": "update", "skill_id": skill_id, "install_name": install_name, "source": str(source_path), "target": str(target_entry), "current": str(current_target)})
            else:
                conflicts.append(
                    {
                        "action": "conflict",
                        "skill_id": skill_id,
                        "target": str(target_entry),
                        "reason": "unmanaged_symlink",
                        "current": str(current_target),
                    }
                )
            continue
        conflicts.append(
            {
                "action": "conflict",
                "skill_id": skill_id,
                "target": str(target_entry),
                "reason": "unmanaged_existing_path",
            }
        )

    for skill_id, managed_entry in managed_entries.items():
        if skill_id not in seen_ids:
            if isinstance(managed_entry, dict):
                install_name = str(managed_entry.get("install_name") or skill_id.rsplit("/", 1)[-1])
                source = str(managed_entry.get("source", ""))
            else:
                install_name = skill_id.rsplit("/", 1)[-1]
                source = str(managed_entry)
            actions.append({"action": "remove", "skill_id": skill_id, "install_name": install_name, "source": source, "target": str(target_path / install_name)})

    plan = {
        "ok": not conflicts,
        "command": "deploy.plan",
        "generated_at": utc_now(),
        "profile": resolved["profile"],
        "target": {
            "name": target["name"],
            "adapter": target["adapter"],
            "path": str(target_path),
            "marker_path": str(target_path / TARGET_MARKER),
        },
        "selected_count": resolved["selected_count"],
        "hash": resolved["hash"],
        "actions": actions,
        "conflicts": conflicts,
    }
    plan["action_count"] = len(actions)
    plan["conflict_count"] = len(conflicts)
    return plan


def _create_symlink(source: Path, target: Path) -> None:
    ensure_directory(target.parent)
    temp = target.parent / f".{target.name}.tmp-{uuid.uuid4().hex}"
    os.symlink(source, temp)
    os.replace(temp, target)


def _record_deployment(context: HarnessContext, payload: dict[str, Any], *, action: str, status: str, dry_run: bool) -> None:
    ensure_state(context)
    run_id = payload["run_id"]
    db_path = context.state_dir / DEFAULT_EVENT_DB
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO deployment_runs (run_id, created_at, action, target_name, target_path, dry_run, status, payload_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                payload["generated_at"],
                action,
                payload["target"]["name"],
                payload["target"]["path"],
                1 if dry_run else 0,
                status,
                canonical_json(payload),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_DEPLOYMENTS_JSONL, payload)


def _write_target_marker(target_path: Path, marker: dict[str, Any]) -> None:
    write_json(target_path / TARGET_MARKER, marker)


def deploy_apply(
    context: HarnessContext,
    *,
    profile_name: str | None = None,
    target_name: str | None = None,
    execute: bool = False,
) -> dict[str, Any]:
    plan = build_deploy_plan(context, profile_name=profile_name, target_name=target_name)
    run_id = uuid.uuid4().hex
    payload = {
        **plan,
        "command": "deploy.apply",
        "run_id": run_id,
        "dry_run": not execute,
    }
    if plan["conflicts"]:
        payload["ok"] = False
        _record_deployment(context, payload, action="deploy.apply", status="rejected", dry_run=not execute)
        return payload
    target_path = Path(plan["target"]["path"])
    marker_before = _read_target_marker(target_path) if target_path.exists() and target_path.is_dir() else {}
    managed_entries = dict(marker_before.get("managed_entries", {}))
    backup_payload = {
        "run_id": run_id,
        "generated_at": payload["generated_at"],
        "target": plan["target"],
        "marker_before": marker_before,
        "entries_before": {},
    }
    for action in plan["actions"]:
        target_entry = Path(action["target"])
        backup_payload["entries_before"][action["skill_id"]] = {
            "exists": target_entry.exists() or target_entry.is_symlink(),
            "is_symlink": target_entry.is_symlink(),
            "target": str(target_entry.resolve()) if target_entry.is_symlink() else None,
            "install_name": action.get("install_name", action["skill_id"].rsplit("/", 1)[-1]),
        }
    if execute:
        ensure_directory(target_path)
        backup_path = context.state_dir / BACKUPS_DIRNAME / f"{run_id}.json"
        write_json(backup_path, backup_payload)
        for action in plan["actions"]:
            skill_id = action["skill_id"]
            target_entry = Path(action["target"])
            if action["action"] == "noop":
                managed_entries[skill_id] = {"source": action["source"], "install_name": action["install_name"]}
                continue
            if action["action"] == "remove":
                if target_entry.is_symlink():
                    target_entry.unlink()
                managed_entries.pop(skill_id, None)
                continue
            if action["action"] in {"link", "update"}:
                if target_entry.exists() or target_entry.is_symlink():
                    target_entry.unlink()
                _create_symlink(Path(action["source"]), target_entry)
                managed_entries[skill_id] = {"source": action["source"], "install_name": action["install_name"]}
        marker = {
            "managed_by": "skill-harness",
            "target_name": payload["target"]["name"],
            "updated_at": utc_now(),
            "run_id": run_id,
            "managed_entries": managed_entries,
        }
        _write_target_marker(target_path, marker)
    payload["backup_path"] = str(context.state_dir / BACKUPS_DIRNAME / f"{run_id}.json") if execute else None
    _record_deployment(context, payload, action="deploy.apply", status="applied" if execute else "planned", dry_run=not execute)
    return payload


def _latest_deployment_payload(context: HarnessContext, target_name: str | None = None) -> dict[str, Any]:
    ensure_state(context)
    db_path = context.state_dir / DEFAULT_EVENT_DB
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        if target_name:
            row = conn.execute(
                """
                SELECT payload_json
                FROM deployment_runs
                WHERE dry_run = 0 AND status = 'applied' AND target_name = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (target_name,),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT payload_json
                FROM deployment_runs
                WHERE dry_run = 0 AND status = 'applied'
                ORDER BY created_at DESC
                LIMIT 1
                """
            ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HarnessError("missing_deployment", "No applied deployment found for rollback")
    return json.loads(row["payload_json"])


def deploy_rollback(
    context: HarnessContext,
    *,
    run_id: str | None = None,
    target_name: str | None = None,
    execute: bool = False,
) -> dict[str, Any]:
    ensure_state(context)
    deployment = _latest_deployment_payload(context, target_name)
    if run_id and deployment.get("run_id") != run_id:
        backup_path = context.state_dir / BACKUPS_DIRNAME / f"{run_id}.json"
    else:
        backup_path = context.state_dir / BACKUPS_DIRNAME / f"{deployment['run_id']}.json"
    backup = read_json(backup_path)
    target_path = Path(deployment["target"]["path"])
    actions: list[dict[str, Any]] = []
    for skill_id, previous in backup.get("entries_before", {}).items():
        target_entry = target_path / str(previous.get("install_name") or skill_id.rsplit("/", 1)[-1])
        if previous["exists"] and previous["is_symlink"]:
            actions.append(
                {
                    "action": "restore_symlink",
                    "skill_id": skill_id,
                    "target": str(target_entry),
                    "source": previous["target"],
                }
            )
        elif not previous["exists"]:
            actions.append({"action": "remove", "skill_id": skill_id, "target": str(target_entry)})
    payload = {
        "ok": True,
        "command": "deploy.rollback",
        "generated_at": utc_now(),
        "run_id": uuid.uuid4().hex,
        "dry_run": not execute,
        "target": deployment["target"],
        "restoring_from_run_id": deployment["run_id"],
        "backup_path": str(backup_path),
        "actions": actions,
    }
    if execute:
        for action in actions:
            target_entry = Path(action["target"])
            if target_entry.exists() or target_entry.is_symlink():
                if not target_entry.is_symlink():
                    raise HarnessError(
                        "rollback_conflict",
                        f"Rollback would overwrite unmanaged path: {target_entry}",
                        details={"path": str(target_entry)},
                    )
                target_entry.unlink()
            if action["action"] == "restore_symlink":
                _create_symlink(Path(action["source"]), target_entry)
        marker_before = backup.get("marker_before", {})
        if marker_before:
            _write_target_marker(target_path, marker_before)
        elif (target_path / TARGET_MARKER).exists():
            (target_path / TARGET_MARKER).unlink()
    _record_deployment(context, payload, action="deploy.rollback", status="applied" if execute else "planned", dry_run=not execute)
    return payload


def _extract_path_candidates(record: Any) -> list[str]:
    candidates: list[str] = []
    if isinstance(record, dict):
        for key, value in record.items():
            if isinstance(value, str) and (key.endswith("path") or key in {"path", "file", "file_path", "uri"}):
                candidates.append(value)
            else:
                candidates.extend(_extract_path_candidates(value))
    elif isinstance(record, list):
        for item in record:
            candidates.extend(_extract_path_candidates(item))
    elif isinstance(record, str):
        matches = SKILL_EVENT_PATH_RE.findall(record)
        candidates.extend(matches)
    return candidates


def _coerce_timestamp(record: dict[str, Any]) -> str | None:
    for key in ("timestamp", "time", "created_at", "ts"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _match_skill_from_path(path_value: str, inventory_by_id: dict[str, dict[str, Any]], repo_root: Path) -> tuple[str | None, Path | None, float]:
    raw_path = path_value.strip().replace("\\", "/")
    if not raw_path:
        return None, None, 0.0
    if raw_path.startswith("file://"):
        raw_path = raw_path[7:]
    if raw_path.startswith("@skills/"):
        raw_path = "skills-unified/" + raw_path[len("@skills/") :]
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = (repo_root / candidate).resolve()
    else:
        candidate = candidate.resolve()
    for skill_id, item in inventory_by_id.items():
        skill_md_path = item.get("skill_md_path")
        if skill_md_path and candidate == skill_md_path:
            return skill_id, candidate, 1.0
        if item["path"] in candidate.parents or candidate == item["path"]:
            confidence = 0.95 if candidate.name == "SKILL.md" else 0.8
            return skill_id, candidate, confidence
    return None, candidate, 0.0


def ingest_observations(
    context: HarnessContext,
    *,
    sources: list[Path],
    write: bool = False,
) -> dict[str, Any]:
    ensure_state(context)
    inventory = scan_inventory(context)
    inventory_by_id = _inventory_map(inventory, context.repo_root)
    registry_raw, _ = _load_registry_document(context)
    registry = _normalize_skill_records(registry_raw, context.repo_root)
    canonical_ids_by_inventory_id: dict[str, str] = {}
    for inventory_id, inventory_item in inventory_by_id.items():
        for registry_id, registry_item in registry.items():
            if registry_item.get("path") == inventory_item.get("path"):
                canonical_ids_by_inventory_id[inventory_id] = registry_id
                break
    preview: list[dict[str, Any]] = []
    inserted = 0
    duplicates = 0
    parse_errors: list[dict[str, Any]] = []
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        for source in sources:
            with source.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, start=1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError as exc:
                        parse_errors.append(
                            {"source": str(source), "line": line_number, "error": str(exc)}
                        )
                        continue
                    if not isinstance(record, dict):
                        continue
                    skill_id = None
                    inventory_skill_id = None
                    matched_path = None
                    confidence = 0.0
                    for path_value in _extract_path_candidates(record):
                        found_skill, found_path, found_confidence = _match_skill_from_path(path_value, inventory_by_id, context.repo_root)
                        if found_skill:
                            inventory_skill_id = found_skill
                            skill_id = canonical_ids_by_inventory_id.get(found_skill, found_skill)
                            matched_path = found_path
                            confidence = max(confidence, found_confidence)
                            break
                    if skill_id is None:
                        continue
                    explicit_confidence = record.get("confidence")
                    if explicit_confidence is not None:
                        try:
                            confidence = max(confidence, float(explicit_confidence))
                        except (TypeError, ValueError):
                            pass
                    event_hash = stable_hash_object(
                        {
                            "source": str(source.resolve()),
                            "line": line_number,
                            "skill_id": skill_id,
                            "record": record,
                        }
                    )
                    observation = {
                        "event_hash": event_hash,
                        "source_path": str(source.resolve()),
                        "event_timestamp": _coerce_timestamp(record),
                        "ingested_at": utc_now(),
                        "skill_id": skill_id,
                        "skill_path": str(inventory_by_id[inventory_skill_id]["path"].relative_to(context.repo_root)),
                        "skill_md_path": str(matched_path.relative_to(context.repo_root)) if matched_path and matched_path.is_relative_to(context.repo_root) else str(matched_path),
                        "confidence": round(confidence, 4),
                    }
                    preview.append(observation)
                    if write:
                        try:
                            conn.execute(
                                """
                                INSERT INTO observations (
                                    event_hash, source_path, ingested_at, event_timestamp, skill_id,
                                    skill_path, skill_md_path, confidence, raw_json
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    observation["event_hash"],
                                    observation["source_path"],
                                    observation["ingested_at"],
                                    observation["event_timestamp"],
                                    observation["skill_id"],
                                    observation["skill_path"],
                                    observation["skill_md_path"],
                                    observation["confidence"],
                                    canonical_json(record),
                                ),
                            )
                            inserted += 1
                            append_jsonl(context.state_dir / DEFAULT_OBSERVATIONS_JSONL, observation)
                        except sqlite3.IntegrityError:
                            duplicates += 1
        if write:
            conn.commit()
    finally:
        conn.close()
    return {
        "ok": not parse_errors,
        "command": "observe.ingest",
        "generated_at": utc_now(),
        "dry_run": not write,
        "source_count": len(sources),
        "matched_count": len(preview),
        "inserted_count": inserted,
        "duplicate_count": duplicates,
        "parse_error_count": len(parse_errors),
        "parse_errors": parse_errors,
        "observations": preview[:200],
    }


def _fetch_observation_stats(context: HarnessContext, *, days: int = 30) -> list[dict[str, Any]]:
    ensure_state(context)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT skill_id,
                   skill_path,
                   COUNT(*) AS event_count,
                   ROUND(SUM(confidence), 4) AS confidence_total,
                   MAX(COALESCE(event_timestamp, ingested_at)) AS last_seen
            FROM observations
            WHERE COALESCE(event_timestamp, ingested_at) >= ?
            GROUP BY skill_id, skill_path
            """,
            (cutoff,),
        ).fetchall()
    finally:
        conn.close()
    registry_raw, _ = _load_registry_document(context)
    registry = _normalize_skill_records(registry_raw, context.repo_root)
    canonical_ids_by_path = {
        str(record["path"].relative_to(context.repo_root)): skill_id
        for skill_id, record in registry.items()
        if isinstance(record.get("path"), Path) and record["path"].is_relative_to(context.repo_root)
    }
    aggregated: dict[str, dict[str, Any]] = {}
    for row in rows:
        raw = dict(row)
        skill_id = canonical_ids_by_path.get(raw["skill_path"], raw["skill_id"])
        current = aggregated.setdefault(
            skill_id,
            {"skill_id": skill_id, "event_count": 0, "confidence_total": 0.0, "last_seen": None},
        )
        current["event_count"] += int(raw["event_count"])
        current["confidence_total"] += float(raw["confidence_total"])
        if current["last_seen"] is None or raw["last_seen"] > current["last_seen"]:
            current["last_seen"] = raw["last_seen"]
    return sorted(
        aggregated.values(),
        key=lambda item: (-item["confidence_total"], -item["event_count"], item["skill_id"]),
    )


def run_audit(context: HarnessContext, *, profile_name: str | None = None) -> dict[str, Any]:
    ensure_state(context)
    issues: list[dict[str, Any]] = []
    registry_report = validate_registry(context)
    for error in registry_report["errors"]:
        issues.append({"severity": "error", "kind": "registry", **error})
    for warning in registry_report["warnings"]:
        issues.append({"severity": "warning", "kind": "registry", **warning})
    if profile_name:
        try:
            resolve_profile(context, profile_name)
        except HarnessError as exc:
            issues.append({"severity": "error", "kind": "profile", "code": exc.code, "message": exc.message, "details": exc.details})
    lock_path = context.repo_root / DEFAULT_LOCK_PATH
    if lock_path.exists():
        lock_report = lock_check(context, lock_path=lock_path)
        for diff in lock_report["diffs"]:
            issues.append({"severity": "warning", "kind": "lock", **diff})
    else:
        issues.append({"severity": "warning", "kind": "lock", "code": "missing_lock", "path": str(lock_path)})

    raw_targets, _ = _load_targets_document(context, required=False)
    targets = _normalize_targets(raw_targets) if raw_targets else {}
    target_names = sorted(targets) if targets else ["default"]
    for target_name in target_names:
        try:
            plan = build_deploy_plan(context, target_name=None if target_name == "default" and not targets else target_name, profile_name=profile_name)
            for conflict in plan["conflicts"]:
                issues.append({"severity": "error", "kind": "deploy", **conflict})
        except HarnessError as exc:
            issues.append({"severity": "error", "kind": "deploy", "code": exc.code, "message": exc.message, "details": exc.details})

    observations = _fetch_observation_stats(context)
    observed_registered = {item["skill_id"] for item in observations}
    if profile_name:
        resolved = resolve_profile(context, profile_name)
        selected_ids = {item["id"] for item in resolved["skills"]}
        cold = [item["id"] for item in resolved["skills"] if item["id"] not in observed_registered]
        for skill_id in cold:
            issues.append({"severity": "info", "kind": "observability", "code": "no_recent_reads", "skill_id": skill_id})
        for skill_id in sorted(observed_registered - selected_ids):
            issues.append({"severity": "info", "kind": "observability", "code": "observed_outside_profile", "skill_id": skill_id})

    payload = {
        "ok": not any(issue["severity"] == "error" for issue in issues),
        "command": "audit",
        "generated_at": utc_now(),
        "profile": profile_name,
        "issue_count": len(issues),
        "issues": issues,
        "observation_window_days": 30,
        "top_observed": observations[:25],
    }
    audit_id = uuid.uuid4().hex
    db_path = context.state_dir / DEFAULT_EVENT_DB
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO audits (audit_id, created_at, payload_json) VALUES (?, ?, ?)",
            (audit_id, payload["generated_at"], canonical_json(payload)),
        )
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_AUDITS_JSONL, payload)
    return payload


def build_optimization_plan(context: HarnessContext, profile_name: str) -> dict[str, Any]:
    resolved = resolve_profile(context, profile_name)
    optimize_raw, optimize_path = _load_optimize_document(context)
    optimize_profiles = optimize_raw.get("profiles", {}) if isinstance(optimize_raw.get("profiles"), dict) else {}
    rules = dict(optimize_profiles.get(profile_name, {}))
    stats = _fetch_observation_stats(context, days=_to_int(rules.get("days")) or 30)
    stat_map = {item["skill_id"]: item for item in stats}
    selected_ids = [item["id"] for item in resolved["skills"]]
    active_core = {item["id"] for item in resolved["skills"] if item.get("active_core")}
    max_skills = resolved["budgets"]["max_skills"]
    max_tokens = resolved["budgets"]["max_tokens"]

    ranked = []
    for item in resolved["skills"]:
        stat = stat_map.get(item["id"], {})
        ranked.append(
            {
                "id": item["id"],
                "token_estimate": item["token_estimate"],
                "score": stat.get("confidence_total", 0.0),
                "events": stat.get("event_count", 0),
                "last_seen": stat.get("last_seen"),
                "active_core": item.get("active_core", False),
            }
        )

    removable = [item for item in ranked if item["id"] not in active_core]
    removable.sort(key=lambda item: (item["score"], item["events"], -item["token_estimate"], item["id"]))
    recommended_excludes: list[str] = []
    projected_ids = list(selected_ids)
    projected_tokens = resolved["total_tokens"]
    while max_skills is not None and len(projected_ids) > max_skills and removable:
        item = removable.pop(0)
        if item["id"] in projected_ids:
            projected_ids.remove(item["id"])
            projected_tokens -= item["token_estimate"]
            recommended_excludes.append(item["id"])
    while max_tokens is not None and projected_tokens > max_tokens and removable:
        item = removable.pop(0)
        if item["id"] in projected_ids:
            projected_ids.remove(item["id"])
            projected_tokens -= item["token_estimate"]
            recommended_excludes.append(item["id"])

    if rules.get("prune_zero_usage", False):
        for item in list(removable):
            if item["score"] == 0 and item["id"] in projected_ids:
                projected_ids.remove(item["id"])
                projected_tokens -= item["token_estimate"]
                recommended_excludes.append(item["id"])

    max_batch_size = _to_int(rules.get("max_batch_size")) or 20
    recommended_excludes = recommended_excludes[:max_batch_size]

    preferred_order = [
        item["id"]
        for item in sorted(ranked, key=lambda entry: (-entry["score"], -entry["events"], entry["id"]))
        if item["id"] in projected_ids and item["id"] not in active_core
    ]
    payload = {
        "ok": True,
        "command": "optimize.plan",
        "generated_at": utc_now(),
        "profile": profile_name,
        "baseline_hash": resolved["hash"],
        "optimize_path": optimize_path,
        "observation_window_days": _to_int(rules.get("days")) or 30,
        "recommended_excludes": recommended_excludes,
        "preferred_order": preferred_order,
        "projected_count": len(projected_ids),
        "projected_tokens": projected_tokens,
        "ranked": ranked,
    }
    payload["hash"] = stable_hash_object(
        {
            "profile": profile_name,
            "recommended_excludes": recommended_excludes,
            "preferred_order": preferred_order,
        }
    )
    return payload


def optimize_apply(
    context: HarnessContext,
    *,
    profile_name: str,
    plan_path: Path,
    baseline_hash: str,
    execute: bool = False,
) -> dict[str, Any]:
    ensure_state(context)
    plan = read_json(plan_path)
    if not isinstance(plan, dict) or plan.get("command") != "optimize.plan":
        raise HarnessError("invalid_optimization_plan", "Optimization apply requires a generated optimize.plan JSON artifact")
    if plan.get("profile") != profile_name:
        raise HarnessError(
            "optimization_profile_mismatch",
            "Optimization plan profile does not match the requested profile",
            details={"plan_profile": plan.get("profile"), "profile": profile_name},
        )
    if plan.get("baseline_hash") != baseline_hash:
        raise HarnessError(
            "optimization_baseline_mismatch",
            "The supplied baseline hash does not match the optimization plan",
            details={"plan_baseline_hash": plan.get("baseline_hash"), "baseline_hash": baseline_hash},
        )
    current_baseline = resolve_profile(context, profile_name)["hash"]
    if current_baseline != baseline_hash:
        raise HarnessError(
            "optimization_state_changed",
            "Profile state changed after the optimization plan was generated",
            details={"planned_baseline_hash": baseline_hash, "current_baseline_hash": current_baseline},
        )
    overlay_path = context.state_dir / OVERLAYS_DIRNAME / f"{profile_name}.json"
    overlay = {
        "profile": profile_name,
        "generated_at": utc_now(),
        "hash": plan["hash"],
        "baseline_hash": baseline_hash,
        "source_plan_path": str(plan_path),
        "extra_excludes": plan["recommended_excludes"],
        "preferred_order": plan["preferred_order"],
    }
    payload = {
        "ok": True,
        "command": "optimize.apply",
        "generated_at": utc_now(),
        "profile": profile_name,
        "dry_run": not execute,
        "overlay_path": overlay_path,
        "overlay": overlay,
        "plan_path": plan_path,
        "plan": plan,
    }
    if execute:
        write_json(overlay_path, overlay)
    optimization_id = uuid.uuid4().hex
    db_path = context.state_dir / DEFAULT_EVENT_DB
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO optimizations (optimization_id, created_at, profile_name, dry_run, payload_json) VALUES (?, ?, ?, ?, ?)",
            (optimization_id, payload["generated_at"], profile_name, 0 if execute else 1, canonical_json(payload)),
        )
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_OPTIMIZATIONS_JSONL, payload)
    return payload


def build_report(context: HarnessContext, *, profile_name: str | None = None) -> dict[str, Any]:
    ensure_state(context)
    inventory = scan_inventory(context)
    control_plane = control_plane_summary(context)
    report: dict[str, Any] = {
        "ok": True,
        "command": "report",
        "generated_at": utc_now(),
        "repo_root": context.repo_root,
        "state_dir": context.state_dir,
        "control_plane": control_plane,
        "inventory": {
            "count": inventory["count"],
            "hash": inventory["hash"],
        },
        "state_files": {
            "database": str(context.state_dir / DEFAULT_EVENT_DB),
            "observations_jsonl": str(context.state_dir / DEFAULT_OBSERVATIONS_JSONL),
            "deployments_jsonl": str(context.state_dir / DEFAULT_DEPLOYMENTS_JSONL),
            "audits_jsonl": str(context.state_dir / DEFAULT_AUDITS_JSONL),
            "optimizations_jsonl": str(context.state_dir / DEFAULT_OPTIMIZATIONS_JSONL),
            "evaluations_jsonl": str(context.state_dir / DEFAULT_EVALUATIONS_JSONL),
            "governance_jsonl": str(context.state_dir / DEFAULT_GOVERNANCE_JSONL),
        },
        "observations": {
            "top": _fetch_observation_stats(context, days=30)[:10],
        },
    }
    db_path = context.state_dir / DEFAULT_EVENT_DB
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        counts = {
            "observations": conn.execute("SELECT COUNT(*) AS value FROM observations").fetchone()["value"],
            "deployments": conn.execute("SELECT COUNT(*) AS value FROM deployment_runs").fetchone()["value"],
            "audits": conn.execute("SELECT COUNT(*) AS value FROM audits").fetchone()["value"],
            "optimizations": conn.execute("SELECT COUNT(*) AS value FROM optimizations").fetchone()["value"],
            "evaluations": conn.execute("SELECT COUNT(*) AS value FROM evaluations").fetchone()["value"],
            "governance_runs": conn.execute("SELECT COUNT(*) AS value FROM governance_runs").fetchone()["value"],
            "external_discoveries": conn.execute("SELECT COUNT(*) AS value FROM external_discoveries").fetchone()["value"],
        }
        last_deployment_row = conn.execute(
            "SELECT payload_json FROM deployment_runs ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    report["database_counts"] = counts
    if last_deployment_row is not None:
        last_deployment = json.loads(last_deployment_row["payload_json"])
        report["last_deployment"] = {
            "run_id": last_deployment.get("run_id"),
            "target": last_deployment.get("target"),
            "dry_run": last_deployment.get("dry_run"),
            "generated_at": last_deployment.get("generated_at"),
        }
    if profile_name:
        report["profile"] = resolve_profile(context, profile_name)
        report["audit"] = run_audit(context, profile_name=profile_name)
    return report


def _control_plane_hash(context: HarnessContext) -> str:
    """Hash every versioned control-plane JSON document in a deterministic order."""
    digest = hashlib.sha256()
    for path in _list_control_plane_files(context.control_plane_dir):
        digest.update(str(path.relative_to(context.control_plane_dir)).encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    return f"sha256:{digest.hexdigest()}"


def _external_registry_path(context: HarnessContext) -> Path:
    policies, _ = _load_policies_document(context)
    external_rules = policies.get("external_registry", {}) if isinstance(policies.get("external_registry"), dict) else {}
    configured = str(external_rules.get("path") or (DEFAULT_CONTROL_PLANE_DIR / EXTERNAL_REGISTRY_FILENAME))
    path = (context.repo_root / configured).resolve()
    if context.control_plane_dir not in path.parents:
        raise HarnessError("unsafe_external_registry_path", "External registry must be inside the control plane", details={"path": str(path)})
    return path


def _load_external_registry(context: HarnessContext) -> tuple[dict[str, Any], Path]:
    path = _external_registry_path(context)
    raw = read_json(path)
    if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list):
        raise HarnessError("invalid_external_registry", "External registry must contain an entries array", details={"path": str(path)})
    return raw, path


def _redact_secret_evidence(line: str) -> str:
    if "=" not in line:
        return "Potential secret-like value detected"
    key, _, _ = line.partition("=")
    return f"{key.strip()} = [REDACTED]"


def _looks_like_secret_placeholder(line: str) -> bool:
    normalized = line.casefold()
    return any(marker in normalized for marker in ("your-", "your_", "<api", "<token", "placeholder", "replace-me", "example-key"))


def external_scan(context: HarnessContext, source_roots: list[Path | str]) -> dict[str, Any]:
    """Discover external Skills by reference; discovery never copies or enables sources."""
    ensure_state(context)
    discovery = scan_source_roots(context, source_roots)
    candidates: list[dict[str, Any]] = []
    for item in discovery["skills"]:
        source_type = str(item["source_type"])
        candidate_id = f"external/{stable_hash_object([source_type, item['path']])[:20]}"
        candidates.append(
            {
                "id": candidate_id,
                "name": item["id"],
                "path": item["path"],
                "source_type": source_type if source_type in {"plugin", "system", "local", "git"} else "third_party",
                "source_hash": f"sha256:{item['hash']}",
                "discovered_at": discovery["generated_at"],
                "status": "quarantined",
                "reason": "External skills remain quarantined until a reviewed governance plan is applied.",
                "copy_mode": "reference_only",
            }
        )
    payload = {
        "ok": discovery["ok"],
        "command": "external.scan",
        "generated_at": discovery["generated_at"],
        "count": len(candidates),
        "missing_roots": discovery["missing_roots"],
        "candidates": candidates,
        "hash": stable_hash_object(candidates),
        "copy_mode": "reference_only",
    }
    discovery_id = uuid.uuid4().hex
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        conn.execute(
            "INSERT INTO external_discoveries (discovery_id, created_at, payload_json) VALUES (?, ?, ?)",
            (discovery_id, payload["generated_at"], canonical_json(payload)),
        )
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / "external-discoveries.jsonl", payload)
    return payload


def evaluate_skills(context: HarnessContext, *, profile_name: str | None = None) -> dict[str, Any]:
    """Run deterministic compliance and runnability checks without executing Skills."""
    ensure_state(context)
    issues: list[dict[str, Any]] = []
    registry = validate_registry(context)
    for issue in registry["errors"]:
        issues.append({"rule_id": "registry.valid", "severity": "error", "evidence": issue, "remediation": "Correct the managed registry entry."})
    for issue in registry["warnings"]:
        issues.append({"rule_id": "registry.coverage", "severity": "warning", "evidence": issue, "remediation": "Review the discovered skill and register it if it is managed."})
    lock_path = context.repo_root / DEFAULT_LOCK_PATH
    if lock_path.exists():
        lock = lock_check(context, lock_path=lock_path)
        for diff in lock["diffs"]:
            issues.append({"rule_id": "lock.drift", "severity": "warning", "evidence": diff, "remediation": "Review then regenerate the lockfile."})
    inventory = scan_inventory(context)
    secret_pattern = re.compile(
        r"(?:api[_-]?key|secret|token|password)\s*=\s*['\"][A-Za-z0-9_./+=-]{16,}['\"]"
        r"|(?:os\.environ\.get|os\.getenv)\(\s*['\"](?:api[_-]?key|secret|token|password)['\"]\s*,\s*['\"][A-Za-z0-9_./+=-]{16,}['\"]",
        re.IGNORECASE,
    )
    for skill in inventory["skills"]:
        skill_dir = context.repo_root / skill["path"]
        for file_path in _iter_source_files(skill_dir):
            if file_path.suffix.lower() not in {".md", ".py", ".json", ".yaml", ".yml", ".toml", ".txt"}:
                continue
            for line_number, line in enumerate(file_path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                if secret_pattern.search(line) and not _looks_like_secret_placeholder(line):
                    issues.append(
                        {
                            "rule_id": "security.secret_literal",
                            "severity": "error",
                            "skill_id": skill["id"],
                            "evidence": {"path": str(file_path.relative_to(context.repo_root)), "line": line_number, "text": _redact_secret_evidence(line)},
                            "remediation": "Move the value to an environment variable or secret store.",
                        }
                    )
    target_raw, _ = _load_targets_document(context, required=False)
    for target_name, target in _normalize_targets(target_raw).items() if target_raw else []:
        try:
            resolve_profile(context, str(target["profile"]))
        except HarnessError as exc:
            issues.append({"rule_id": "deploy.profile_compatibility", "severity": "error", "target": target_name, "evidence": exc.to_payload()["error"], "remediation": "Fix the target profile before planning deployment."})
    if profile_name:
        try:
            resolve_profile(context, profile_name)
        except HarnessError as exc:
            issues.append({"rule_id": "profile.resolution", "severity": "error", "profile": profile_name, "evidence": exc.to_payload()["error"], "remediation": "Fix profile inheritance or budget constraints."})
    payload = {
        "ok": not any(item["severity"] == "error" for item in issues),
        "command": "evaluate.run",
        "generated_at": utc_now(),
        "profile": profile_name,
        "baseline_hash": _control_plane_hash(context),
        "issue_count": len(issues),
        "issues": issues,
    }
    evaluation_id = uuid.uuid4().hex
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        conn.execute("INSERT INTO evaluations (evaluation_id, created_at, payload_json) VALUES (?, ?, ?)", (evaluation_id, payload["generated_at"], canonical_json(payload)))
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_EVALUATIONS_JSONL, payload)
    return payload


def governance_plan(
    context: HarnessContext,
    *,
    action: str,
    skill_id: str | None = None,
    status: str | None = None,
    external_candidate: dict[str, Any] | None = None,
    target_name: str | None = None,
    profile_name: str | None = None,
) -> dict[str, Any]:
    """Create a reviewable, hash-bound governance plan; it does not mutate anything."""
    baseline_hash = _control_plane_hash(context)
    actions: list[dict[str, Any]] = []
    risks: list[str] = []
    if action == "status":
        if status not in {"active", "deprecated", "disabled"} or not skill_id:
            raise HarnessError("invalid_status_change", "Status changes require a managed skill id and allowed status")
        registry, _ = _load_registry_document(context)
        if not any(entry.get("id") == skill_id for entry in registry.get("entries", [])):
            raise HarnessError("unknown_managed_skill", "Status changes only apply to managed registry entries", details={"skill_id": skill_id})
        actions.append({"action": "set_managed_status", "skill_id": skill_id, "status": status})
    elif action == "external-register":
        candidate = dict(external_candidate or {})
        if not candidate.get("id") or not candidate.get("name") or not candidate.get("source_hash"):
            raise HarnessError("invalid_external_candidate", "External registration requires a scanned candidate id, name, and source hash")
        actions.append({"action": "append_external_candidate", "candidate": candidate})
        risks.append("External records remain quarantined and cannot be distributed from this plan.")
    elif action in {"deploy", "rollback"}:
        deployment = build_deploy_plan(context, profile_name=profile_name, target_name=target_name) if action == "deploy" else deploy_rollback(context, target_name=target_name, execute=False)
        actions.append({"action": f"{action}_preview", "plan": deployment})
        risks.append("This portal plan is informational; environment changes require the dedicated deploy CLI with --execute.")
    else:
        raise HarnessError("unknown_governance_action", "Unsupported governance action", details={"action": action})
    payload = {
        "ok": True,
        "command": "governance.plan",
        "version": "1.0.0",
        "generated_at": utc_now(),
        "expires_on_control_plane_change": True,
        "baseline_hash": baseline_hash,
        "action": action,
        "actions": actions,
        "risks": risks,
    }
    payload["plan_hash"] = stable_hash_object({key: value for key, value in payload.items() if key != "generated_at"})
    return payload


def _record_governance(context: HarnessContext, payload: dict[str, Any], *, status: str, dry_run: bool) -> None:
    ensure_state(context)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        conn.execute(
            "INSERT INTO governance_runs (run_id, created_at, action, dry_run, status, payload_json) VALUES (?, ?, ?, ?, ?, ?)",
            (payload["run_id"], payload["generated_at"], payload["action"], 1 if dry_run else 0, status, canonical_json(payload)),
        )
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_GOVERNANCE_JSONL, payload)


def governance_apply(context: HarnessContext, *, plan_path: Path, execute: bool = False) -> dict[str, Any]:
    plan = read_json(plan_path)
    if not isinstance(plan, dict) or plan.get("command") != "governance.plan":
        raise HarnessError("invalid_governance_plan", "Governance apply requires a generated governance.plan JSON artifact")
    expected_hash = stable_hash_object({key: value for key, value in plan.items() if key not in {"generated_at", "plan_hash"}})
    if plan.get("plan_hash") != expected_hash:
        raise HarnessError("governance_plan_tampered", "Governance plan hash is invalid")
    current_hash = _control_plane_hash(context)
    if plan.get("baseline_hash") != current_hash:
        raise HarnessError("governance_state_changed", "Control-plane changed after plan generation", details={"planned": plan.get("baseline_hash"), "current": current_hash})
    if plan.get("action") in {"deploy", "rollback"}:
        raise HarnessError("environment_execution_forbidden", "Governance apply cannot execute environment deployment; use deploy apply/rollback --execute")
    payload = {**plan, "command": "governance.apply", "run_id": uuid.uuid4().hex, "dry_run": not execute, "applied_at": utc_now()}
    if execute:
        for planned_action in plan["actions"]:
            if planned_action["action"] == "set_managed_status":
                registry, registry_path = _load_registry_document(context)
                for entry in registry["entries"]:
                    if entry.get("id") == planned_action["skill_id"]:
                        entry["status"] = planned_action["status"]
                        break
                write_json_atomic(registry_path, registry)
            elif planned_action["action"] == "append_external_candidate":
                external, external_path = _load_external_registry(context)
                candidate = dict(planned_action["candidate"])
                candidate.update(
                    {
                        "description": candidate.get("description") or "External skill discovered by Skill Harness.",
                        "category": candidate.get("category") or "external",
                        "tags": candidate.get("tags") or ["external", "quarantined"],
                        "kind": "skill",
                        "source": {
                            "type": candidate.get("source_type", "third_party"),
                            "locator": candidate.get("path", ""),
                            "copy_mode": "reference_only",
                            "discovered_at": candidate.get("discovered_at", utc_now()),
                            "discovered_by": "skill-harness",
                            "source_hash": {"algorithm": "sha256", "value": str(candidate["source_hash"]).removeprefix("sha256:")},
                        },
                        "version": candidate.get("version", "0.0.0+external"),
                        "status": "quarantined",
                        "load_policy": "manual_review",
                        "license": {"status": "unknown", "expression": "NOASSERTION"},
                        "integrity": {"status": "unknown", "verified_at": None},
                        "trust": {"level": "unreviewed", "reviewed": False},
                        "isolation": {"mode": "quarantined", "copied": False, "reason": "Awaiting manual review"},
                        "metadata_hash": candidate["source_hash"],
                        "metadata": {"display_name": candidate["name"], "skill_name": candidate["name"]},
                    }
                )
                if any(item.get("id") == candidate["id"] for item in external["entries"]):
                    raise HarnessError("external_candidate_exists", "External candidate already exists", details={"id": candidate["id"]})
                external["entries"].append(candidate)
                write_json_atomic(external_path, external)
    payload["generated_at"] = payload.pop("applied_at")
    _record_governance(context, payload, status="applied" if execute else "planned", dry_run=not execute)
    return payload


def event_history(
    context: HarnessContext,
    *,
    limit: int = 100,
    offset: int = 0,
    skill_id: str | None = None,
    event_type: str | None = None,
    profile_name: str | None = None,
    target_name: str | None = None,
    source: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    ensure_state(context)
    tables = ("audits", "evaluations", "governance_runs", "deployment_runs", "external_discoveries", "optimizations")
    events: list[dict[str, Any]] = []
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        for table in tables:
            rows = conn.execute(f"SELECT created_at, payload_json FROM {table} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
            for row in rows:
                payload = json.loads(row["payload_json"])
                events.append({"created_at": row["created_at"], "kind": table, "payload": payload})
        for row in conn.execute("SELECT created_at, raw_json FROM skill_events ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall():
            events.append({"created_at": row["created_at"], "kind": "skill_events", "payload": json.loads(row["raw_json"])})
        for row in conn.execute("SELECT created_at, payload_json FROM v2_governance_plans ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall():
            events.append({"created_at": row["created_at"], "kind": "governance_plans", "payload": json.loads(row["payload_json"])})
    finally:
        conn.close()
    def matches(event: dict[str, Any]) -> bool:
        payload = event["payload"] if isinstance(event.get("payload"), dict) else {}
        if skill_id and payload.get("skill_id") != skill_id:
            return False
        if event_type and payload.get("event_type") != event_type:
            return False
        if profile_name and payload.get("profile_name") != profile_name:
            return False
        if target_name and payload.get("target_name") != target_name:
            return False
        if source and payload.get("source") != source:
            return False
        if since and str(event["created_at"]) < since:
            return False
        return not (until and str(event["created_at"]) > until)

    events = [event for event in events if matches(event)]
    events.sort(key=lambda event: event["created_at"], reverse=True)
    total = len(events)
    safe_offset = max(0, offset)
    safe_limit = min(max(1, limit), 500)
    return {
        "ok": True,
        "command": "events.list",
        "total": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "events": events[safe_offset:safe_offset + safe_limit],
    }


def _registry_entry_for_id(context: HarnessContext, skill_id: str) -> tuple[dict[str, Any], dict[str, Any], Path]:
    registry, path = _load_registry_document(context)
    if path is None:
        raise HarnessError("missing_registry", "Managed registry is required")
    for entry in registry.get("entries", []):
        if entry.get("id") == skill_id:
            return entry, registry, path
    raise HarnessError("unknown_managed_skill", "Unknown managed skill", details={"skill_id": skill_id})


def _safe_skill_slug(value: str) -> str:
    slug = value.strip().lower().replace("_", "-")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise HarnessError("invalid_skill_slug", "Skill slug must contain lowercase letters, digits, and hyphens")
    return slug


def _skill_description(skill_dir: Path | None) -> tuple[str, str]:
    if skill_dir is None:
        return "", "missing"
    skill_md = skill_dir if skill_dir.name == "SKILL.md" else skill_dir / "SKILL.md"
    if not skill_md.exists():
        return "", "missing"
    lines = skill_md.read_text(encoding="utf-8", errors="ignore").splitlines()
    for index, line in enumerate(lines):
        if line.strip().startswith("description:"):
            return line.split(":", 1)[1].strip().strip('"\''), "derived"
        if line.strip() == "---" and index > 0:
            break
    for line in lines:
        if line.strip() and not line.startswith("#") and line.strip() != "---":
            return line.strip()[:240], "derived"
    return "", "missing"


def _load_taxonomy(context: HarnessContext) -> dict[str, Any]:
    raw = read_json(context.control_plane_dir / "taxonomy.json", required=False)
    return raw if isinstance(raw, dict) else {"groups": []}


def _peer_group_for(record: dict[str, Any], taxonomy: dict[str, Any]) -> str | None:
    skill_id = str(record.get("id", ""))
    category = str(record.get("category") or record.get("metadata", {}).get("category") or "")
    tags = set(_coerce_string_list(record.get("tags")))
    explicit = str(record.get("capability_group") or "").strip()
    if explicit:
        return explicit
    for group in taxonomy.get("groups", []):
        if not isinstance(group, dict):
            continue
        if skill_id in _coerce_string_list(group.get("exclude")):
            continue
        if skill_id in _coerce_string_list(group.get("include")):
            return str(group.get("id"))
        match = group.get("match", {}) if isinstance(group.get("match"), dict) else {}
        categories = set(_coerce_string_list(match.get("categories")))
        required_tags = set(_coerce_string_list(match.get("tags")))
        if (not categories or category in categories) and required_tags.issubset(tags):
            return str(group.get("id"))
    return None


def _usage_rows(context: HarnessContext, skill_id: str | None = None, *, days: int = 30) -> list[dict[str, Any]]:
    ensure_state(context)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    query = "SELECT * FROM skill_events WHERE event_time >= ?"
    params: list[Any] = [cutoff]
    if skill_id:
        query += " AND skill_id = ?"
        params.append(skill_id)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(query, params).fetchall()]
    finally:
        conn.close()


def usage_summary(context: HarnessContext, skill_id: str, *, days: int = 30) -> dict[str, Any]:
    rows = _usage_rows(context, skill_id, days=days)
    explicit = [row for row in rows if row["capture_method"] == "explicit"]
    inferred = [row for row in rows if row["event_type"] == "inferred_read"]
    started = sum(row["event_type"] == "started" for row in explicit)
    succeeded = sum(row["event_type"] == "succeeded" for row in explicit)
    failed = sum(row["event_type"] == "failed" for row in explicit)
    timestamps = [row["event_time"] for row in rows]
    return {
        "window_days": days,
        "selected": sum(row["event_type"] == "selected" for row in explicit),
        "started": started,
        "succeeded": succeeded,
        "failed": failed,
        "inferred_reads": len(inferred),
        "weighted_references": round(sum(float(row["confidence"]) * 0.25 for row in inferred), 4),
        "success_rate": round(succeeded / started, 4) if started else None,
        "unique_sessions": len({row["session_id"] for row in explicit if row.get("session_id")}),
        "last_called_at": max(timestamps) if timestamps else None,
        "data_quality": "measured" if explicit else ("inferred" if inferred else "insufficient_data"),
    }


def list_skill_views(
    context: HarnessContext,
    *,
    status: str | None = None,
    source: str | None = None,
    category: str | None = None,
    query: str | None = None,
    include_deleted: bool = False,
    limit: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    inventory = scan_inventory(context)
    inventory_by_path = {item["path"]: item for item in inventory["skills"]}
    registry_raw, _ = _load_registry_document(context)
    records = _normalize_skill_records(registry_raw, context.repo_root)
    taxonomy = _load_taxonomy(context)
    views: list[dict[str, Any]] = []
    for skill_id, record in records.items():
        source_path = record.get("path")
        relative = str(source_path.relative_to(context.repo_root)) if isinstance(source_path, Path) and source_path.is_relative_to(context.repo_root) else ""
        inventory_key = relative[:-9] if relative.endswith("/SKILL.md") else relative
        inventory_item = inventory_by_path.get(inventory_key, {})
        lifecycle = record.get("lifecycle", {}) if isinstance(record.get("lifecycle"), dict) else {}
        if lifecycle.get("deleted_at") and not include_deleted:
            continue
        derived_description, description_source = _skill_description(source_path if isinstance(source_path, Path) else None)
        configured_description = str(record.get("description") or "")
        description = derived_description if configured_description == "ModeSkills-managed skill." else (configured_description or derived_description)
        configured_category = str(record.get("category") or "")
        resolved_category = record.get("metadata", {}).get("category") if configured_category in {"", "uncategorized"} else configured_category
        record_for_group = {**record, "category": resolved_category}
        view = {
            "skill_id": skill_id,
            "display_name": record.get("name") or skill_id,
            "description": description,
            "description_source": "managed" if description == configured_description and configured_description else description_source,
            "category": resolved_category,
            "tags": _coerce_string_list(record.get("tags")),
            "owner": record.get("owner"),
            "risk_level": record.get("risk_level", "medium"),
            "status": record.get("status"),
            "source": {"type": record.get("source", {}).get("type"), "path": relative},
            "version": record.get("version"),
            "metadata_hash": record.get("metadata_hash"),
            "lifecycle": lifecycle,
            "peer_group": _peer_group_for(record_for_group, taxonomy),
            "inventory": inventory_item,
            "usage": usage_summary(context, skill_id),
        }
        if status and view["status"] != status:
            continue
        if source and view["source"]["type"] != source:
            continue
        if category and view["category"] != category:
            continue
        haystack = " ".join([str(view["display_name"]), str(view["description"]), str(view["category"]), " ".join(view["tags"])]).casefold()
        if query and query.casefold() not in haystack:
            continue
        views.append(view)
    external, _ = _load_external_registry(context)
    for record in external.get("entries", []):
        if not isinstance(record, dict):
            continue
        if source and source != "external":
            continue
        if status and record.get("status") != status:
            continue
        views.append({
            "skill_id": record.get("id"), "display_name": record.get("name"),
            "description": record.get("description", ""), "description_source": "managed",
            "category": record.get("category"), "tags": _coerce_string_list(record.get("tags")),
            "owner": record.get("owner"), "risk_level": record.get("risk_level", "high"),
            "status": record.get("status"), "source": record.get("source", {}),
            "version": record.get("version"), "metadata_hash": record.get("metadata_hash"),
            "lifecycle": {}, "peer_group": _peer_group_for(record, taxonomy),
            "inventory": {}, "usage": usage_summary(context, str(record.get("id"))),
        })
    views.sort(key=lambda item: (str(item.get("category") or ""), str(item.get("display_name") or "").casefold()))
    total = len(views)
    safe_offset = max(0, offset)
    safe_limit = min(max(1, limit), 500) if limit is not None else total
    return {
        "ok": True,
        "command": "skills.list",
        "baseline_hash": _control_plane_hash(context),
        "count": len(views[safe_offset:safe_offset + safe_limit]),
        "total": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "skills": views[safe_offset:safe_offset + safe_limit],
    }


def record_skill_event(context: HarnessContext, event: dict[str, Any]) -> dict[str, Any]:
    ensure_state(context)
    event_id = str(event.get("event_id") or uuid.uuid4().hex)
    skill_id = str(event.get("skill_id") or "")
    event_type = str(event.get("event_type") or "")
    if not SKILL_ID_RE.fullmatch(skill_id) or event_type not in SKILL_EVENT_TYPES:
        raise HarnessError("invalid_skill_event", "Skill events require a canonical skill id and supported event type")
    capture_method = str(event.get("capture_method") or ("inferred" if event_type == "inferred_read" else "explicit"))
    if capture_method not in {"explicit", "inferred", "manual"}:
        raise HarnessError("invalid_capture_method", "Unsupported capture method")
    if event_type in {"succeeded", "failed"} and capture_method == "explicit":
        correlation_id = event.get("correlation_id") or event.get("session_id")
        if correlation_id:
            prior = _usage_rows(context, skill_id, days=3650)
            if not any(row.get("correlation_id") == correlation_id and row["event_type"] == "started" for row in prior):
                raise HarnessError("terminal_event_without_start", "Explicit succeeded/failed event requires a matching started event")
    payload = {
        "event_id": event_id, "created_at": utc_now(), "skill_id": skill_id, "event_type": event_type,
        "event_time": str(event.get("event_time") or utc_now()), "platform": str(event.get("platform") or "unknown"),
        "source": str(event.get("source") or "unknown"), "session_id": event.get("session_id"),
        "correlation_id": event.get("correlation_id"), "capture_method": capture_method,
        "confidence": float(event.get("confidence", 1.0 if capture_method == "explicit" else 0.5)),
        "duration_ms": event.get("duration_ms"), "input_tokens": event.get("input_tokens"),
        "output_tokens": event.get("output_tokens"), "cost": event.get("cost"),
        "error_class": event.get("error_class"), "target_name": event.get("target_name"),
        "profile_name": event.get("profile_name"), "status": "accepted", "anomaly_code": None,
    }
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        try:
            conn.execute("""INSERT INTO skill_events (event_id, created_at, skill_id, event_type, event_time, platform, source, session_id, correlation_id, capture_method, confidence, duration_ms, input_tokens, output_tokens, cost, error_class, target_name, profile_name, status, anomaly_code, raw_json) VALUES (:event_id,:created_at,:skill_id,:event_type,:event_time,:platform,:source,:session_id,:correlation_id,:capture_method,:confidence,:duration_ms,:input_tokens,:output_tokens,:cost,:error_class,:target_name,:profile_name,:status,:anomaly_code,:raw_json)""", {**payload, "raw_json": canonical_json(event)})
            conn.commit()
        except sqlite3.IntegrityError:
            payload["status"] = "duplicate"
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_TELEMETRY_JSONL, payload)
    return {"ok": True, "command": "telemetry.record", "event": payload}


def _persist_v2_plan(context: HarnessContext, plan: dict[str, Any], *, status: str = "draft", approval_token: str | None = None) -> None:
    ensure_state(context)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO v2_governance_plans (plan_id, created_at, action, status, baseline_hash, approval_token, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (plan["plan_id"], plan["created_at"], plan["action"], status, plan["baseline_hash"], approval_token, canonical_json(plan)),
        )
        conn.commit()
    finally:
        conn.close()


def create_governance_change_plan(context: HarnessContext, *, action: str, payload: dict[str, Any], actor: str = "local-user") -> dict[str, Any]:
    """Create a persisted, reviewable CRUD or distribution plan without changing source state."""
    if action not in {"create", "update", "soft-delete", "restore", "distribute", "rollback"}:
        raise HarnessError("unsupported_governance_action", "Unsupported governance action", details={"action": action})
    baseline_hash = _control_plane_hash(context)
    actions: list[dict[str, Any]] = []
    risks: list[str] = []
    if action == "create":
        slug = _safe_skill_slug(str(payload.get("slug") or ""))
        category = str(payload.get("category") or "uncategorized")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", category):
            raise HarnessError("invalid_category", "Category contains unsupported path characters")
        skill_id = f"mode/{slug}"
        registry, _ = _load_registry_document(context)
        if any(item.get("id") == skill_id for item in registry.get("entries", [])):
            raise HarnessError("duplicate_skill_id", "Managed skill already exists", details={"skill_id": skill_id})
        actions.append({"type": "create_managed_skill", "skill_id": skill_id, "slug": slug, "category": category, "metadata": dict(payload)})
    elif action in {"update", "soft-delete", "restore"}:
        skill_id = str(payload.get("skill_id") or "")
        entry, _, _ = _registry_entry_for_id(context, skill_id)
        if action == "update":
            allowed = {"description", "owner", "tags", "risk_level", "capability_group", "status"}
            patch = {key: value for key, value in payload.get("patch", {}).items() if key in allowed}
            if not patch:
                raise HarnessError("empty_update", "No supported metadata fields were supplied")
            actions.append({"type": "update_managed_skill", "skill_id": skill_id, "before": {key: entry.get(key) for key in patch}, "patch": patch})
        elif action == "soft-delete":
            actions.append({"type": "soft_delete_managed_skill", "skill_id": skill_id, "reason": str(payload.get("reason") or "No reason supplied")})
            risks.append("Soft deletion disables distribution but retains source files for recovery.")
        else:
            actions.append({"type": "restore_managed_skill", "skill_id": skill_id})
    elif action == "distribute":
        target_name = str(payload.get("target_name") or "") or None
        profile_name = str(payload.get("profile_name") or "") or None
        preview = build_deploy_plan(context, target_name=target_name, profile_name=profile_name)
        actions.append({"type": "deploy", "preview": preview, "target_name": target_name, "profile_name": profile_name})
        risks.append("Distribution can change the selected local target only after approval and a second conflict check.")
    else:
        target_name = str(payload.get("target_name") or "") or None
        preview = deploy_rollback(context, target_name=target_name, execute=False)
        actions.append({"type": "rollback", "preview": preview, "target_name": target_name})
    plan = {
        "ok": True, "command": "governance.v2.plan", "version": "2.0.0", "plan_id": uuid.uuid4().hex,
        "created_at": utc_now(), "actor": actor, "action": action, "baseline_hash": baseline_hash,
        "actions": actions, "risks": risks, "status": "draft",
    }
    plan["plan_hash"] = stable_hash_object({key: value for key, value in plan.items() if key not in {"created_at", "plan_hash", "status"}})
    _persist_v2_plan(context, plan)
    append_jsonl(context.state_dir / DEFAULT_GOVERNANCE_JSONL, plan)
    return plan


def list_governance_change_plans(context: HarnessContext, *, limit: int = 100) -> dict[str, Any]:
    ensure_state(context)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT status, payload_json FROM v2_governance_plans ORDER BY created_at DESC LIMIT ?", (min(limit, 500),)).fetchall()
    finally:
        conn.close()
    plans = []
    for row in rows:
        payload = json.loads(row["payload_json"])
        payload["status"] = row["status"]
        plans.append(payload)
    return {"ok": True, "command": "governance.v2.list", "plans": plans}


def approve_governance_change_plan(context: HarnessContext, plan_id: str, *, actor: str = "local-user") -> dict[str, Any]:
    ensure_state(context)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT payload_json, status FROM v2_governance_plans WHERE plan_id = ?", (plan_id,)).fetchone()
        if row is None:
            raise HarnessError("unknown_governance_plan", "Governance plan does not exist", details={"plan_id": plan_id})
        if row["status"] != "draft":
            raise HarnessError("invalid_governance_plan_state", "Only draft plans may be approved", details={"status": row["status"]})
        token = uuid.uuid4().hex
        conn.execute("UPDATE v2_governance_plans SET status = ?, approval_token = ? WHERE plan_id = ?", ("approved", token, plan_id))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "command": "governance.v2.approve", "plan_id": plan_id, "approved_by": actor, "approval_token": token}


def execute_governance_change_plan(context: HarnessContext, plan_id: str, *, approval_token: str, actor: str = "local-user") -> dict[str, Any]:
    ensure_state(context)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT payload_json, status, approval_token FROM v2_governance_plans WHERE plan_id = ?", (plan_id,)).fetchone()
        if row is None or row["status"] != "approved" or row["approval_token"] != approval_token:
            raise HarnessError("invalid_plan_approval", "A matching one-time approval is required")
        plan = json.loads(row["payload_json"])
        if plan.get("baseline_hash") != _control_plane_hash(context):
            raise HarnessError("governance_state_changed", "Control-plane changed after plan creation")
        result: dict[str, Any] = {"plan_id": plan_id, "action": plan["action"], "actor": actor, "executed_at": utc_now()}
        for item in plan["actions"]:
            action_type = item["type"]
            if action_type == "create_managed_skill":
                metadata = item["metadata"]
                skill_dir = context.repo_root / "skills-unified" / item["category"] / item["slug"]
                if skill_dir.exists():
                    raise HarnessError("skill_path_exists", "Skill directory already exists", details={"path": str(skill_dir)})
                registry, registry_path = _load_registry_document(context)
                if registry_path is None:
                    raise HarnessError("missing_registry", "Registry is missing")
                content = f"---\nname: {metadata.get('display_name') or item['slug']}\ndescription: {metadata.get('description') or 'Managed skill.'}\n---\n"
                ensure_directory(skill_dir)
                try:
                    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
                    source_path = str(skill_dir.relative_to(context.repo_root) / "SKILL.md")
                    entry = {
                        "id": item["skill_id"], "kind": "skill", "source": {"type": "local", "path": source_path},
                        "version": "0.0.0+local", "trust": "first_party", "status": "active", "load_policy": "on_demand",
                        "metadata_hash": f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}",
                        "metadata": {"category": item["category"], "display_name": metadata.get("display_name") or item["slug"], "skill_name": item["slug"]},
                        "description": metadata.get("description") or "Managed skill.", "owner": metadata.get("owner") or "modeSkills",
                        "tags": _coerce_string_list(metadata.get("tags")), "risk_level": metadata.get("risk_level") or "medium",
                        "capability_group": metadata.get("capability_group") or None,
                    }
                    registry["entries"].append(entry)
                    write_json_atomic(registry_path, registry)
                except Exception:
                    if skill_dir.exists():
                        for candidate in skill_dir.iterdir():
                            candidate.unlink()
                        skill_dir.rmdir()
                    raise
            elif action_type in {"update_managed_skill", "soft_delete_managed_skill", "restore_managed_skill"}:
                entry, registry, registry_path = _registry_entry_for_id(context, item["skill_id"])
                if action_type == "update_managed_skill":
                    entry.update(item["patch"])
                elif action_type == "soft_delete_managed_skill":
                    entry["status"] = "disabled"
                    entry["lifecycle"] = {"deleted_at": utc_now(), "deleted_reason": item["reason"], "deleted_by": actor}
                else:
                    entry["status"] = "active"
                    entry.pop("lifecycle", None)
                write_json_atomic(registry_path, registry)
            elif action_type == "deploy":
                result["deployment"] = deploy_apply(context, target_name=item.get("target_name"), profile_name=item.get("profile_name"), execute=True)
            elif action_type == "rollback":
                result["rollback"] = deploy_rollback(context, target_name=item.get("target_name"), execute=True)
        conn.execute("UPDATE v2_governance_plans SET status = ?, approval_token = NULL WHERE plan_id = ?", ("executed", plan_id))
        conn.commit()
    finally:
        conn.close()
    receipt = {"ok": True, "command": "governance.v2.execute", **result, "plan_hash": plan["plan_hash"]}
    _record_governance(context, {"run_id": uuid.uuid4().hex, "generated_at": utc_now(), "action": plan["action"], "plan": plan, "receipt": receipt}, status="applied", dry_run=False)
    return receipt


def generate_test_plan(context: HarnessContext, *, skill_id: str, actor: str = "local-user") -> dict[str, Any]:
    views = list_skill_views(context, include_deleted=True)["skills"]
    skill = next((item for item in views if item["skill_id"] == skill_id), None)
    if skill is None:
        raise HarnessError("unknown_skill", "Cannot generate a test plan for an unknown skill", details={"skill_id": skill_id})
    group = skill.get("peer_group")
    peer_count = sum(item.get("peer_group") == group for item in views) if group else 1
    cases = [
        {
            "id": "governance.metadata", "layer": "governance",
            "objective": "Validate metadata, source path, lifecycle and secret-safety.",
            "preconditions": ["Control-plane snapshot is available"],
            "input": "Managed registry entry and skill source tree",
            "expected_result": "Schema-valid, in-bound source, declared lifecycle and no unredacted secret evidence.",
            "assertion": "All mandatory governance rules pass; evidence contains locations only.",
            "failure_modes": ["schema_error", "path_escape", "secret_evidence"],
            "requires_network": False, "requires_credentials": False, "requires_paid_service": False,
            "side_effect": "none", "risk": "low", "evidence_source": ["registry", "SKILL.md", "audit"],
        },
        {
            "id": "group.capability", "layer": "peer_group",
            "objective": f"Compare declared behavior with the {group or 'ungrouped'} peer template.",
            "preconditions": ["Peer-group taxonomy has been reviewed"],
            "input": "Representative family inputs and declared capability boundary",
            "expected_result": "Output meets the family contract without crossing documented boundaries.",
            "assertion": "Evaluator records pass/fail against the shared output and boundary criteria.",
            "failure_modes": ["unsupported_input", "contract_mismatch", "boundary_escape"],
            "requires_network": False, "requires_credentials": False, "requires_paid_service": False,
            "side_effect": "none", "risk": "medium", "evidence_source": ["taxonomy", "skill_description"],
        },
        {
            "id": "skill.contract", "layer": "skill",
            "objective": "Exercise declared inputs, expected output shape and documented failure handling.",
            "preconditions": ["Use isolated test data", "Review credentials and external side effects before running"],
            "input": "Skill-specific representative request derived from documentation",
            "expected_result": "Declared output shape or a documented, redacted failure response.",
            "assertion": "External evaluator compares observed output with the documented contract.",
            "failure_modes": ["dependency_missing", "credential_required", "external_service_error"],
            "requires_network": True, "requires_credentials": bool(skill.get("inventory", {}).get("file_count", 0)), "requires_paid_service": False,
            "side_effect": "review_before_run", "risk": skill.get("risk_level", "medium"), "evidence_source": ["SKILL.md", "dependency_declarations"],
        },
    ]
    plan = {"ok": True, "command": "test-plan.generate", "plan_id": uuid.uuid4().hex, "created_at": utc_now(), "actor": actor, "skill_id": skill_id, "peer_group": group, "peer_count": peer_count, "baseline_hash": _control_plane_hash(context), "status": "draft", "cases": cases}
    plan["plan_hash"] = stable_hash_object({key: value for key, value in plan.items() if key not in {"created_at", "plan_hash"}})
    ensure_state(context)
    write_json_atomic(context.state_dir / TEST_PLAN_DIRNAME / f"{plan['plan_id']}.json", plan)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        conn.execute("INSERT INTO test_plans (plan_id, created_at, skill_id, peer_group_id, baseline_hash, plan_hash, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?)", (plan["plan_id"], plan["created_at"], skill_id, group, plan["baseline_hash"], plan["plan_hash"], canonical_json(plan)))
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_TEST_PLANS_JSONL, plan)
    return plan


def list_test_plans(context: HarnessContext, *, skill_id: str | None = None, limit: int = 100) -> dict[str, Any]:
    ensure_state(context)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        if skill_id:
            rows = conn.execute("SELECT payload_json FROM test_plans WHERE skill_id = ? ORDER BY created_at DESC LIMIT ?", (skill_id, min(limit, 500))).fetchall()
        else:
            rows = conn.execute("SELECT payload_json FROM test_plans ORDER BY created_at DESC LIMIT ?", (min(limit, 500),)).fetchall()
    finally:
        conn.close()
    return {"ok": True, "command": "test-plan.list", "plans": [json.loads(row["payload_json"]) for row in rows]}


def import_assessment_result(context: HarnessContext, result: dict[str, Any]) -> dict[str, Any]:
    ensure_state(context)
    required = {"skill_id", "plan_id", "case_id", "outcome"}
    if not required.issubset(result) or result["outcome"] not in {"passed", "failed", "skipped"}:
        raise HarnessError("invalid_assessment_result", "Assessment result requires skill_id, plan_id, case_id, and passed/failed/skipped outcome")
    plan_path = context.state_dir / TEST_PLAN_DIRNAME / f"{result['plan_id']}.json"
    plan = read_json(plan_path)
    if plan.get("skill_id") != result["skill_id"] or not any(case["id"] == result["case_id"] for case in plan.get("cases", [])):
        raise HarnessError("assessment_plan_mismatch", "Assessment result does not match the generated plan")
    payload = {"result_id": str(result.get("result_id") or uuid.uuid4().hex), "created_at": utc_now(), **result, "baseline_hash": plan["baseline_hash"], "stale": plan["baseline_hash"] != _control_plane_hash(context)}
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    try:
        conn.execute("INSERT OR IGNORE INTO assessment_results (result_id, created_at, skill_id, plan_id, case_id, baseline_hash, stale, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (payload["result_id"], payload["created_at"], payload["skill_id"], payload["plan_id"], payload["case_id"], payload["baseline_hash"], 1 if payload["stale"] else 0, canonical_json(payload)))
        conn.commit()
    finally:
        conn.close()
    append_jsonl(context.state_dir / DEFAULT_ASSESSMENTS_JSONL, payload)
    return {"ok": True, "command": "assessment.import", "result": payload}


def skill_capability_profile(context: HarnessContext, skill_id: str) -> dict[str, Any]:
    view = next((item for item in list_skill_views(context, include_deleted=True)["skills"] if item["skill_id"] == skill_id), None)
    if view is None:
        raise HarnessError("unknown_skill", "Unknown skill", details={"skill_id": skill_id})
    usage = usage_summary(context, skill_id, days=30)
    conn = sqlite3.connect(context.state_dir / DEFAULT_EVENT_DB)
    conn.row_factory = sqlite3.Row
    try:
        results = [json.loads(row["payload_json"]) for row in conn.execute("SELECT payload_json FROM assessment_results WHERE skill_id = ? AND stale = 0", (skill_id,)).fetchall()]
    finally:
        conn.close()
    audit = evaluate_skills(context)
    errors = sum(item["severity"] == "error" and item.get("skill_id") in {None, skill_id, skill_id.rsplit("/", 1)[-1]} for item in audit["issues"])
    warnings = sum(item["severity"] == "warning" and item.get("skill_id") in {None, skill_id, skill_id.rsplit("/", 1)[-1]} for item in audit["issues"])
    plan_count = len(list_test_plans(context, skill_id=skill_id)["plans"])
    outcome_rows = [item for item in results if item["outcome"] in {"passed", "failed"}]
    external_unreviewed = view.get("source", {}).get("type") not in {"local", None} and view.get("status") in {"discovered", "quarantined", "rejected"}
    security_score = 0 if external_unreviewed else max(0, 100 - errors * 25 - warnings * 5)
    dimensions: dict[str, dict[str, Any]] = {
        "task_effectiveness": {"score": round(100 * sum(item["outcome"] == "passed" for item in outcome_rows) / len(outcome_rows), 2) if outcome_rows else None, "source": "measured", "sample_size": len(outcome_rows)},
        "stability": {"score": round(100 * usage["succeeded"] / usage["started"], 2) if usage["started"] >= 10 else None, "source": "measured", "sample_size": usage["started"]},
        "efficiency_cost": {"score": None, "source": "insufficient_data", "sample_size": 0},
        "security_compliance": {"score": security_score, "source": "inferred" if external_unreviewed else "measured", "sample_size": errors + warnings, "confidence": "low" if external_unreviewed else "high"},
        "usage_value": {"score": min(100, round(usage["started"] * 5 + usage["unique_sessions"] * 10 + (20 if usage["last_called_at"] else 0), 2)) if usage["data_quality"] != "insufficient_data" else None, "source": usage["data_quality"], "sample_size": usage["started"] + usage["inferred_reads"]},
        "maintainability": {"score": min(100, 40 + (20 if view["description"] else 0) + (20 if view["tags"] else 0) + (20 if plan_count else 0)), "source": "measured", "sample_size": plan_count},
    }
    recommendations: list[dict[str, Any]] = []
    if external_unreviewed or dimensions["security_compliance"]["score"] < 60:
        recommendations.append({"type": "block_distribution", "reason": "External integrity/license is not reviewed" if external_unreviewed else "Security/compliance score is below 60", "requires_review": True})
    for key, value in dimensions.items():
        if value["score"] is not None and value["score"] < 60 and key != "security_compliance":
            recommendations.append({"type": "review_optimize", "dimension": key, "reason": f"{key} score is below 60", "requires_review": True})
    if dimensions["stability"]["score"] is not None and dimensions["stability"]["score"] < 50:
        recommendations.append({"type": "review_disable", "reason": "Stability is below 50 with sufficient samples", "requires_review": True})
    return {"ok": True, "command": "capability.profile", "skill_id": skill_id, "dimensions": dimensions, "recommendations": recommendations, "usage": usage, "baseline_hash": _control_plane_hash(context)}


def emit_json(payload: dict[str, Any], *, stream: Any = None) -> None:
    destination = stream or sys.stdout
    destination.write(json.dumps(json_ready(payload), ensure_ascii=False, indent=2, sort_keys=True))
    destination.write("\n")
