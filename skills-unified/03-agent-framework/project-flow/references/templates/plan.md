---
project_id: P-{{project_slug}}
project_name: {{project_name}}
project_slug: {{project_slug}}
updated_at: {{iso_datetime}}
---

# {{project_name}} Plan

## Goal

{{goal}}

## Scope

### In Scope

- {{in_scope_item}}

### Non-Goals

- {{non_goal}}

## Constraints

- {{constraint}}

## Requirements

### R-001-{{requirement_slug}} — {{requirement_name}}

- Outcome: {{requirement_outcome}}
- Acceptance summary: {{requirement_acceptance}}

## Tasks

### T-001-{{task_slug}} — {{task_name}}

- Requirement: R-001-{{requirement_slug}}
- Depends on: none
- Owner: unassigned
- Write scope:
  - `{{write_scope}}`
- Deliverable: {{deliverable}}
- Verify: V-T-001-{{task_slug}}

## Change Log

| Date | Change | Reason | Confirmed By |
|---|---|---|---|
| {{iso_date}} | Initial confirmed plan | Project initialization | {{confirmed_by}} |
