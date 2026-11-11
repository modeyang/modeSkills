---
project_id: P-{{project_slug}}
project_name: {{project_name}}
project_slug: {{project_slug}}
updated_at: {{iso_datetime}}
---

# {{project_name}} Progress

## Current Summary

- Project state: active
- Active target: none
- Next action: run T-001-{{task_slug}}
- Human decision required: none

## Task Status

| Task | Name | Requirement | Owner | Status | Evidence | Next Action |
|---|---|---|---|---|---|---|
| T-001-{{task_slug}} | {{task_name}} | R-001-{{requirement_slug}} | unassigned | pending | - | Start implementation |

## Active Work

| Agent | Task | Write Scope | Started At |
|---|---|---|---|

## Blockers

- None.

## Event Log

### {{iso_datetime}} — project initialized

- Confirmed by: {{confirmed_by}}
- Created initial named requirement and task.
- Validation: pending initial validator run.
