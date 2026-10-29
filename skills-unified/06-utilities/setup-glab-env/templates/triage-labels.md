# Triage and Workflow Labels

The engineering skills speak in terms of five canonical triage roles, complemented by GitLab scoped labels for workflow progression, issue types, and priorities.

## Canonical Triage Roles

| Role in Skills    | Label in GitLab   | Color     | Meaning                                        |
| ----------------- | ----------------- | --------- | ---------------------------------------------- |
| `needs-triage`    | `needs-triage`    | `#D9534F` | Newly filed, maintainer/agent needs to evaluate|
| `needs-info`      | `needs-info`      | `#5BC0DE` | Waiting on reporter for more clarification     |
| `ready-for-agent` | `ready-for-agent` | `#428BCA` | Fully specified, ready for autonomous agent    |
| `ready-for-human` | `ready-for-human` | `#F0AD4E` | Requires human implementation or credentials   |
| `wontfix`         | `wontfix`         | `#777777` | Out of scope, rejected, or will not be fixed   |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

## GitLab Workflow Lifecycle Labels

Use labels (`workflow::*`) to track execution progress across the issue tracker and board:

| Scoped Label             | Color     | Stage Description                                            |
| ------------------------ | --------- | ------------------------------------------------------------ |
| `workflow::triage`       | `#D9534F` | Initial intake and problem statement drafting                |
| `workflow::in-progress`  | `#34495E` | Currently being actively implemented on a feature branch     |
| `workflow::review`       | `#E67E22` | Merge Request created, CI running or under peer code review  |
| `workflow::done`         | `#27AE60` | Successfully merged, verified in CI, and closed              |

## Type and Priority Labels

| Category | Label | Color | Meaning |
| -------- | ----- | ----- | ------- |
| Type | `type::feature` | `#1ABC9C` | New business logic or user-facing feature |
| Type | `type::bug` | `#E74C3C` | Defect, unexpected failure, or regression |
| Type | `type::refactor` | `#9B59B6` | Internal restructuring without behavior change |
| Type | `type::doc` | `#95A5A6` | Documentation, wiki, or guideline update |
| Priority | `priority::P0` | `#D9534F` | Blocker / immediate critical intervention |
| Priority | `priority::P1` | `#F0AD4E` | High priority / next sprint iteration |
| Priority | `priority::P2` | `#5BC0DE` | Normal priority / backlog item |

When updating an issue or MR via `glab`, apply or replace labels as:
`glab issue update <iid> --label "workflow::in-progress,ready-for-agent" --unlabel "needs-triage"`

Scoped label exclusivity requires GitLab Premium/Ultimate. On Free, remove the prior label explicitly; `::` names alone do not enforce exclusivity.
