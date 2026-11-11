---
project_id: P-{{project_slug}}
project_name: {{project_name}}
project_slug: {{project_slug}}
updated_at: {{iso_datetime}}
---

# {{project_name}} Verification

## Project Gates

| Gate | Method | Expected | Required |
|---|---|---|---|
| Project structure | {{structure_check}} | Exit code 0 | yes |

## V-T-001-{{task_slug}} — {{task_name}}

- Task: T-001-{{task_slug}}
- Requirement: R-001-{{requirement_slug}}
- Verifier: unassigned

| Criterion | Method | Expected | Required |
|---|---|---|---|
| {{criterion}} | `{{verification_command}}` | {{expected_result}} | yes |

## Verification Log

No verification runs recorded.
