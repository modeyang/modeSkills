---
name: project-flow
description: User-invoked project lifecycle coordinator for explicitly requested $project-flow init, add, run, verify, resume, status, or close actions.
disable-model-invocation: true
license: MIT
---

# project-flow

Invoke explicitly: `$project-flow init <slug> "<name>"`, `$project-flow add <project> "<requirement>"`, `$project-flow run <project> <task|requirement|--ready>`, `$project-flow verify <project> <task>`, `$project-flow resume <project> <task|requirement>`, `$project-flow status <project> [task|requirement]`, or `$project-flow close <project>`.

Read `references/contract.md` for the full state and safety contract and `references/workflows/<action>.md` before acting; for run also read all `references/prompts/`, and for verify read `references/prompts/verifier.md`. Read only needed `references/templates/`. Paths here are relative to this skill directory; project state paths are relative to the user's project.

IDs are stable: `P-<slug>`, `R-NNN-<slug>`, `T-NNN-<slug>`, and `V-<task-id>`; slugs use lowercase ASCII letters, digits and hyphens. Renames retain IDs. **Fail-Closed**: resolve project and target explicitly; stop on missing, ambiguous or unmatched references and list candidates. Only `run --ready` selects a batch; `status <project>` permits a project-wide view.

Resolve the state directory in order: user-specified path, repository rules, existing directory with matching project ID, then `projects/<slug>/`. Maintain `plan.md` for scope, tasks and dependencies, `progress.md` for status and append-only events, and `verify.md` for criteria and evidence. Only progress owns status: pending, in_progress, awaiting_verification, blocked, done.

For init and add, inspect context, resolve open questions, preview IDs, scope, file changes, task DAG and acceptance criteria, then obtain explicit confirmation. Do not create or update state files before confirmation. Reconfirm a changed proposal. This logical gate does not require application Plan mode.

Only the Coordinator updates state files. Workers each own one named task with explicit scope and verification; parallelize only independent tasks with disjoint write scopes. An independent Verifier must record accepted with non-empty evidence before a task is done. If subagents are unavailable, separate the roles sequentially. Never invoke optional external workflows automatically. Preserve IDs and history, use targeted edits, and show requirement-change impact before confirmation. Destructive, production, external-send, financial and credential-bearing actions require their normal approvals.

After every confirmed write, run `python3 scripts/validate_project_state.py path/to/project-state` from the installed skill directory. Do not report completion if validation fails. Completion requires named objects, unambiguous targets, the planning gate, consistent state, validation, and evidence and next action for execution.
