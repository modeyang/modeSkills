from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "validate_project_state.py"
SPEC = importlib.util.spec_from_file_location("project_flow_validator", SCRIPT)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = VALIDATOR
SPEC.loader.exec_module(VALIDATOR)


PLAN = """---
project_id: P-report-export
project_name: Report Export
project_slug: report-export
updated_at: 2026-07-27T09:00:00+08:00
---

# Report Export Plan

## Goal

Export reports.

## Requirements

### R-001-batch-export — Batch export

- Outcome: Export several reports.

## Tasks

### T-001-export-api — Export API

- Requirement: R-001-batch-export
- Depends on: none
- Owner: unassigned
- Write scope:
  - `src/export/`
- Deliverable: API endpoint
- Verify: V-T-001-export-api
"""

PROGRESS = """---
project_id: P-report-export
project_name: Report Export
project_slug: report-export
updated_at: 2026-07-27T09:00:00+08:00
---

# Report Export Progress

## Task Status

| Task | Name | Requirement | Owner | Status | Evidence | Next Action |
|---|---|---|---|---|---|---|
| T-001-export-api | Export API | R-001-batch-export | unassigned | pending | - | Start implementation |

## Event Log

Initialized.
"""

VERIFY = """---
project_id: P-report-export
project_name: Report Export
project_slug: report-export
updated_at: 2026-07-27T09:00:00+08:00
---

# Report Export Verification

## V-T-001-export-api — Export API

- Task: T-001-export-api

| Criterion | Method | Expected | Required |
|---|---|---|---|
| API works | `pytest` | pass | yes |
"""


class ValidatorTests(unittest.TestCase):
    def write_project(self, root: Path, progress: str = PROGRESS, plan: str = PLAN, verify: str = VERIFY) -> Path:
        project = root / "report-export"
        project.mkdir()
        (project / "plan.md").write_text(plan, encoding="utf-8")
        (project / "progress.md").write_text(progress, encoding="utf-8")
        (project / "verify.md").write_text(verify, encoding="utf-8")
        return project

    def test_valid_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self.write_project(Path(tmp))
            self.assertEqual([], VALIDATOR.validate_project(project))

    def test_done_requires_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalid_progress = PROGRESS.replace("| pending | - |", "| done | - |")
            project = self.write_project(Path(tmp), progress=invalid_progress)
            errors = VALIDATOR.validate_project(project)
            self.assertTrue(any("must have non-empty evidence" in error for error in errors))

    def test_done_requires_accepted_verification_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalid_progress = PROGRESS.replace(
                "| unassigned | pending | - |",
                "| Worker-A | done | commit abc123 |",
            )
            project = self.write_project(Path(tmp), progress=invalid_progress)
            errors = VALIDATOR.validate_project(project)
            self.assertTrue(any("must have an accepted record" in error for error in errors))

    def test_done_with_accepted_record_is_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            done_progress = PROGRESS.replace(
                "| unassigned | pending | - |",
                "| Worker-A | done | commit abc123 |",
            )
            accepted_verify = VERIFY + """

## Verification Log

### 2026-07-27T10:00:00+08:00 — T-001-export-api — accepted

- Task: T-001-export-api
- Verifier: Verifier-A
- Decision: accepted
- Evidence: pytest passed; commit abc123
- Notes: All required criteria passed.
"""
            project = self.write_project(Path(tmp), progress=done_progress, verify=accepted_verify)
            self.assertEqual([], VALIDATOR.validate_project(project))

    def test_archive_cannot_authorize_done_when_current_log_requests_changes(self) -> None:
        done = PROGRESS.replace("| unassigned | pending | - |", "| Worker-A | done | commit abc123 |")
        logs = """
## Verification Log Archive

### archived
- Task: T-001-export-api
- Decision: accepted
- Evidence: old tests passed

## Verification Log

### current
- Task: T-001-export-api
- Decision: changes_requested
- Evidence: tests failed
"""
        with tempfile.TemporaryDirectory() as tmp:
            project = self.write_project(Path(tmp), progress=done, verify=VERIFY + logs)
            self.assertIn(
                "done task T-001-export-api must have an accepted record in verify.md",
                VALIDATOR.validate_project(project),
            )

    def test_latest_verification_is_authoritative(self) -> None:
        done = PROGRESS.replace("| unassigned | pending | - |", "| Worker-A | done | commit abc123 |")
        first = "\n## Verification Log\n\n### first\n- Task: T-001-export-api\n- Decision: accepted\n- Evidence: tests passed\n"
        for fields in ("- Decision: changes_requested\n- Evidence: failed", "- Decision: blocked\n- Evidence: blocked", "- Decision: ???\n- Evidence: tests", "- Decision: accepted\n- Evidence: pending", "- Decision: accepted"):
            with self.subTest(fields=fields), tempfile.TemporaryDirectory() as tmp:
                log = first + "\n### latest\n- Task: T-001-export-api\n" + fields + "\n"
                project = self.write_project(Path(tmp), progress=done, verify=VERIFY + log)
                self.assertTrue(any("must have an accepted record" in error for error in VALIDATOR.validate_project(project)))
        with tempfile.TemporaryDirectory() as tmp:
            log = first + "\n### latest\n- Task: T-001-export-api\n- Decision: accepted\n- Evidence: new tests\n"
            project = self.write_project(Path(tmp), progress=done, verify=VERIFY + log)
            self.assertEqual([], VALIDATOR.validate_project(project))

    def test_task_fields_cannot_come_from_later_sections(self) -> None:
        for field in ("- Requirement: R-001-batch-export\n", "- Verify: V-T-001-export-api\n"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                plan = PLAN.replace(field, "") + "\n## Later section\n" + field
                project = self.write_project(Path(tmp), plan=plan)
                self.assertTrue(VALIDATOR.validate_project(project))

    def test_task_fields_cannot_come_from_next_task(self) -> None:
        plan = PLAN.replace("- Verify: V-T-001-export-api\n", "") + "\n### T-002-other — Other\n- Verify: V-T-001-export-api\n"
        self.assertIsNone(VALIDATOR.parse_tasks(plan)["T-001-export-api"].verification_id)

    def test_project_id_mismatch_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalid_verify = VERIFY.replace("P-report-export", "P-other-project", 1)
            project = self.write_project(Path(tmp), verify=invalid_verify)
            errors = VALIDATOR.validate_project(project)
            self.assertTrue(any("project_id mismatch" in error for error in errors))

    def test_unnamed_task_reference_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            invalid_progress = PROGRESS.replace("T-001-export-api", "T-001", 1)
            project = self.write_project(Path(tmp), progress=invalid_progress)
            errors = VALIDATOR.validate_project(project)
            self.assertTrue(any("missing task row" in error or "unknown task" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
