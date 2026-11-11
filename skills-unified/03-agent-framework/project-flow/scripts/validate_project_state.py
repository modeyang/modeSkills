#!/usr/bin/env python3
"""Validate the three-file project-flow state contract using the standard library."""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path


PROJECT_ID_RE = re.compile(r"^P-[a-z0-9]+(?:-[a-z0-9]+)*$")
REQUIREMENT_ID_RE = re.compile(r"^R-\d{3}-[a-z0-9]+(?:-[a-z0-9]+)*$")
TASK_ID_RE = re.compile(r"^T-\d{3}-[a-z0-9]+(?:-[a-z0-9]+)*$")
REQUIREMENT_HEADING_RE = re.compile(
    r"^###\s+(R-\d{3}-[a-z0-9]+(?:-[a-z0-9]+)*)\s+[—-]\s+(.+?)\s*$",
    re.MULTILINE,
)
TASK_HEADING_RE = re.compile(
    r"^###\s+(T-\d{3}-[a-z0-9]+(?:-[a-z0-9]+)*)\s+[—-]\s+(.+?)\s*$",
    re.MULTILINE,
)
VERIFY_HEADING_RE = re.compile(
    r"^##\s+V-(T-\d{3}-[a-z0-9]+(?:-[a-z0-9]+)*)\s+[—-]\s+(.+?)\s*$",
    re.MULTILINE,
)
ALLOWED_STATUSES = {
    "pending",
    "in_progress",
    "awaiting_verification",
    "blocked",
    "done",
}
EMPTY_EVIDENCE = {"", "-", "none", "pending", "n/a", "unknown"}


@dataclass(frozen=True)
class TaskDefinition:
    task_id: str
    name: str
    requirement_id: str | None
    verification_id: str | None


@dataclass(frozen=True)
class ProgressRow:
    task_id: str
    name: str
    requirement_id: str
    owner: str
    status: str
    evidence: str
    next_action: str


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}
    values: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip()
    return values


def section(text: str, heading: str) -> str:
    marker = f"## {heading}"
    match = re.search(r"^" + re.escape(marker) + r"$", text, re.MULTILINE)
    if not match:
        return ""
    body_start = text.find("\n", match.start())
    if body_start == -1:
        return ""
    next_heading = text.find("\n## ", body_start + 1)
    if next_heading == -1:
        next_heading = len(text)
    return text[body_start + 1 : next_heading]


def parse_tasks(plan_text: str) -> dict[str, TaskDefinition]:
    matches = list(TASK_HEADING_RE.finditer(plan_text))
    tasks: dict[str, TaskDefinition] = {}
    for index, match in enumerate(matches):
        task_id, name = match.groups()
        block_end = matches[index + 1].start() if index + 1 < len(matches) else len(plan_text)
        next_section = re.search(r"^##\s+", plan_text[match.end() : block_end], re.MULTILINE)
        if next_section:
            block_end = match.end() + next_section.start()
        block = plan_text[match.end() : block_end]
        requirement = re.search(r"^- Requirement:\s*(R-\d{3}-[a-z0-9][a-z0-9-]*)\s*$", block, re.MULTILINE)
        verification = re.search(r"^- Verify:\s*(V-T-\d{3}-[a-z0-9][a-z0-9-]*)\s*$", block, re.MULTILINE)
        tasks[task_id] = TaskDefinition(
            task_id=task_id,
            name=name.strip(),
            requirement_id=requirement.group(1) if requirement else None,
            verification_id=verification.group(1) if verification else None,
        )
    return tasks


def parse_progress_rows(progress_text: str) -> tuple[list[ProgressRow], list[str]]:
    rows: list[ProgressRow] = []
    errors: list[str] = []
    body = section(progress_text, "Task Status")
    if not body:
        return rows, ["progress.md is missing the '## Task Status' section"]
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells or cells[0] in {"Task", "---"} or set(cells[0]) == {"-"}:
            continue
        if not cells[0].startswith("T-"):
            continue
        if len(cells) != 7:
            errors.append(f"progress row for {cells[0]} must have 7 columns, found {len(cells)}")
            continue
        rows.append(ProgressRow(*cells))
    return rows, errors


def duplicates(values: list[str]) -> set[str]:
    seen: set[str] = set()
    repeated: set[str] = set()
    for value in values:
        if value in seen:
            repeated.add(value)
        seen.add(value)
    return repeated


def parse_accepted_tasks(verify_text: str) -> set[str]:
    accepted: set[str] = set()
    log = section(verify_text, "Verification Log")
    if not log:
        return accepted
    record_starts = list(re.finditer(r"^###\s+.+$", log, re.MULTILINE))
    for index, match in enumerate(record_starts):
        record_end = record_starts[index + 1].start() if index + 1 < len(record_starts) else len(log)
        record = log[match.end() : record_end]
        task = re.search(r"^- Task:\s*(T-\d{3}-[a-z0-9][a-z0-9-]*)\s*$", record, re.MULTILINE)
        decision = re.search(r"^- Decision:\s*([a-z_]+)\s*$", record, re.MULTILINE)
        evidence = re.search(r"^- Evidence:\s*(.+?)\s*$", record, re.MULTILINE)
        if task:
            accepted.discard(task.group(1))
        if (
            task
            and decision
            and decision.group(1) == "accepted"
            and evidence
            and evidence.group(1).strip().lower() not in EMPTY_EVIDENCE
        ):
            accepted.add(task.group(1))
    return accepted


def validate_project(project_dir: Path) -> list[str]:
    errors: list[str] = []
    required = {name: project_dir / name for name in ("plan.md", "progress.md", "verify.md")}
    for name, path in required.items():
        if not path.is_file():
            errors.append(f"missing required file: {name}")
    if errors:
        return errors

    texts = {name: read_text(path) for name, path in required.items()}
    frontmatter = {name: parse_frontmatter(text) for name, text in texts.items()}

    project_ids = {meta.get("project_id", "") for meta in frontmatter.values()}
    if "" in project_ids:
        missing = sorted(name for name, meta in frontmatter.items() if not meta.get("project_id"))
        errors.append(f"missing project_id frontmatter in: {', '.join(missing)}")
    nonempty_ids = {value for value in project_ids if value}
    if len(nonempty_ids) > 1:
        errors.append(f"project_id mismatch across files: {', '.join(sorted(nonempty_ids))}")
    for project_id in nonempty_ids:
        if not PROJECT_ID_RE.fullmatch(project_id):
            errors.append(f"invalid project_id: {project_id}")

    project_names = {meta.get("project_name", "") for meta in frontmatter.values()}
    if "" in project_names:
        errors.append("project_name must be present in all three files")
    if len({name for name in project_names if name}) > 1:
        errors.append("project_name mismatch across files")

    requirements = {
        requirement_id: name.strip()
        for requirement_id, name in REQUIREMENT_HEADING_RE.findall(texts["plan.md"])
    }
    requirement_ids = [item[0] for item in REQUIREMENT_HEADING_RE.findall(texts["plan.md"])]
    for repeated in sorted(duplicates(requirement_ids)):
        errors.append(f"duplicate requirement ID: {repeated}")
    if not requirements:
        errors.append("plan.md must contain at least one named requirement")
    for requirement_id, name in requirements.items():
        if not REQUIREMENT_ID_RE.fullmatch(requirement_id) or not name:
            errors.append(f"invalid or unnamed requirement: {requirement_id}")

    task_matches = TASK_HEADING_RE.findall(texts["plan.md"])
    task_ids = [item[0] for item in task_matches]
    for repeated in sorted(duplicates(task_ids)):
        errors.append(f"duplicate task ID: {repeated}")
    tasks = parse_tasks(texts["plan.md"])
    if not tasks:
        errors.append("plan.md must contain at least one named task")

    for task_id, task in tasks.items():
        if not TASK_ID_RE.fullmatch(task_id) or not task.name:
            errors.append(f"invalid or unnamed task: {task_id}")
        if not task.requirement_id:
            errors.append(f"{task_id} is missing a named Requirement reference")
        elif task.requirement_id not in requirements:
            errors.append(f"{task_id} references unknown requirement {task.requirement_id}")
        expected_verify = f"V-{task_id}"
        if task.verification_id != expected_verify:
            errors.append(f"{task_id} must reference verification {expected_verify}")

    verification_tasks = [item[0] for item in VERIFY_HEADING_RE.findall(texts["verify.md"])]
    for repeated in sorted(duplicates(verification_tasks)):
        errors.append(f"duplicate verification section: V-{repeated}")
    verification_set = set(verification_tasks)
    accepted_tasks = parse_accepted_tasks(texts["verify.md"])
    for task_id in tasks:
        if task_id not in verification_set:
            errors.append(f"verify.md is missing V-{task_id}")
    for task_id in sorted(verification_set - set(tasks)):
        errors.append(f"verify.md references unknown task {task_id}")

    progress_rows, progress_errors = parse_progress_rows(texts["progress.md"])
    errors.extend(progress_errors)
    progress_ids = [row.task_id for row in progress_rows]
    for repeated in sorted(duplicates(progress_ids)):
        errors.append(f"duplicate progress row: {repeated}")
    progress_by_id = {row.task_id: row for row in progress_rows}

    for task_id, task in tasks.items():
        row = progress_by_id.get(task_id)
        if not row:
            errors.append(f"progress.md is missing task row {task_id}")
            continue
        if row.name != task.name:
            errors.append(f"name mismatch for {task_id}: plan='{task.name}' progress='{row.name}'")
        if row.requirement_id != task.requirement_id:
            errors.append(f"requirement mismatch for {task_id}")
        if row.status not in ALLOWED_STATUSES:
            errors.append(f"invalid status for {task_id}: {row.status}")
        if row.status in {"awaiting_verification", "done"} and row.evidence.strip().lower() in EMPTY_EVIDENCE:
            errors.append(f"{row.status} task {task_id} must have non-empty evidence")
        if row.status == "done" and task_id not in accepted_tasks:
            errors.append(f"done task {task_id} must have an accepted record in verify.md")
        if row.status in {"in_progress", "awaiting_verification", "done"} and row.owner.strip().lower() in {"", "-", "unassigned"}:
            errors.append(f"{row.status} task {task_id} must have an assigned owner")
        if not row.next_action:
            errors.append(f"{task_id} must have a next action")
    for task_id in sorted(set(progress_by_id) - set(tasks)):
        errors.append(f"progress.md references unknown task {task_id}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_dir", type=Path, help="Directory containing plan.md, progress.md, verify.md")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit machine-readable output")
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    errors = validate_project(project_dir)
    payload = {
        "project_dir": str(project_dir),
        "valid": not errors,
        "errors": errors,
    }
    if args.json_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif errors:
        print("project-flow state INVALID", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
    else:
        print(f"project-flow state OK: {project_dir}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
