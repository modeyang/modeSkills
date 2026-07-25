from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


STATE_DIRNAME = ".skill-harness"
DEFAULT_CONTROL_PLANE_DIR = Path("control-plane")
DEFAULT_LOCK_PATH = DEFAULT_CONTROL_PLANE_DIR / "skills.lock.json"
DEFAULT_OBSERVATIONS_JSONL = "observations.jsonl"
DEFAULT_EVENT_DB = "state.sqlite3"
DEFAULT_DEPLOYMENTS_JSONL = "deployments.jsonl"
DEFAULT_AUDITS_JSONL = "audits.jsonl"
DEFAULT_OPTIMIZATIONS_JSONL = "optimizations.jsonl"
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
    "node_modules",
    "user-data",
}
SKILL_EVENT_PATH_RE = re.compile(r"(?P<path>[^\s\"']*SKILL\.md)")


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
    if "entries" in raw and "skills" not in raw:
        return {"skills": raw["entries"], **raw}, path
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
    skills_raw = raw.get("skills", raw.get("registry", raw))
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


def _iter_source_files(skill_dir: Path) -> list[Path]:
    files: list[Path] = []
    for root, dirnames, filenames in os.walk(skill_dir):
        dirnames[:] = sorted([name for name in dirnames if name not in IGNORED_DIR_NAMES and not name.startswith(".tmp")])
        root_path = Path(root)
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            file_path = root_path / name
            if file_path.suffix.lower() not in SOURCE_EXTENSIONS and file_path.name not in {"SKILL.md", "skill.json"}:
                continue
            files.append(file_path)
    return files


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
        "registry_hash": stable_hash_object({key: _serialize_skill_record(value) for key, value in normalized.items()}),
    }


def _serialize_skill_record(record: dict[str, Any]) -> dict[str, Any]:
    payload = dict(record)
    if isinstance(payload.get("path"), Path):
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


def emit_json(payload: dict[str, Any], *, stream: Any = None) -> None:
    destination = stream or sys.stdout
    destination.write(json.dumps(json_ready(payload), ensure_ascii=False, indent=2, sort_keys=True))
    destination.write("\n")
