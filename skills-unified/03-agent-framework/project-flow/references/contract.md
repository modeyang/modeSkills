# project-flow

`project-flow` turns requirement discussion into three repository-owned state files and then coordinates named tasks through implementation and verification.

It uses an internal logical planning gate. It does not require the client application's Plan mode and cannot switch application modes by itself.

## Invocation Contract

Use one of these explicit forms:

```text
$project-flow init <project-slug> "<project name>"
$project-flow add <project-ref> "<requirement name>"
$project-flow run <project-ref> <task-ref|requirement-ref|--ready>
$project-flow verify <project-ref> <task-ref>
$project-flow resume <project-ref> <task-ref|requirement-ref>
$project-flow status <project-ref> [task-ref|requirement-ref]
$project-flow close <project-ref>
```

`project-ref` is a project ID such as `P-report-export` or its unique slug. Requirement and task references are IDs such as `R-002-batch-export` and `T-004-export-api` or unique slugs.

## Naming Protocol

Every managed object must have a stable ID and a human-readable name:

| Object | Format | Example |
|---|---|---|
| Project | `P-<slug>` | `P-report-export` |
| Requirement | `R-NNN-<slug>` | `R-002-batch-export` |
| Task | `T-NNN-<slug>` | `T-004-export-api` |
| Verification | `V-<task-id>` | `V-T-004-export-api` |

Slugs use lowercase ASCII letters, numbers, and hyphens. IDs never change after confirmation. A renamed requirement or task keeps its ID and updates only its display name.

## Target Resolution Is Fail-Closed

- `run`, `verify`, and `resume` require an explicit project and target.
- `run <project> --ready` is the only explicit batch selector.
- `status <project>` intentionally returns a project-wide view; adding a target narrows it.
- If a reference matches zero or multiple objects, stop and list candidates. Never choose the most recent task implicitly.
- If the project reference is omitted, stop and show the valid invocation syntax.

## State Contract

Each managed project has exactly three files:

```text
<project-state-dir>/
├── plan.md
├── progress.md
└── verify.md
```

State directory resolution order:

1. Explicit path supplied by the user.
2. Repository rules in `AGENTS.md` or equivalent.
3. Existing directory whose frontmatter contains the requested project ID.
4. `projects/<project-slug>/`.

Single source of truth:

- `plan.md`: names, goals, scope, requirements, tasks, dependencies, write boundaries, deliverables.
- `progress.md`: current task status, ownership, blockers, evidence references, next action, append-only event log.
- `verify.md`: pre-confirmed acceptance criteria, verification methods, and verification records.

Only `progress.md` owns task status. Allowed task states are `pending`, `in_progress`, `awaiting_verification`, `blocked`, and `done`.

## Logical Planning Gate

For `init` and `add`:

1. Inspect repository context and applicable rules.
2. Discuss only unresolved goal, scope, dependency, naming, write-boundary, and acceptance questions.
3. Produce a preview containing IDs, names, planned file changes, task DAG, and verification criteria.
4. Ask for explicit confirmation.
5. Do not create or update state files before confirmation.
6. After confirmation, write the files from templates and run the validator.

If the user changes the proposal, revise the preview and ask for confirmation again. Confirmation applies only to the displayed version.

## Action Router

Before performing an action, read its complete workflow file:

| Action | Required workflow |
|---|---|
| `init` | `references/workflows/init.md` |
| `add` | `references/workflows/add.md` |
| `run` | `references/workflows/run.md` and all files under `references/prompts/` |
| `verify` | `references/workflows/verify.md` and `references/prompts/verifier.md` |
| `resume` | `references/workflows/resume.md` |
| `status` | `references/workflows/status.md` |
| `close` | `references/workflows/close.md` |

Read only the templates needed for the current action.

## Multi-Agent Execution Rules

- The root agent is Coordinator and remains accountable for integration and final reporting.
- Only the Coordinator updates `plan.md`, `progress.md`, and `verify.md`.
- A Worker owns exactly one named task and receives its full task packet, allowed files, exclusions, and verification method.
- Independent tasks may run concurrently only when dependencies are satisfied and write scopes do not overlap.
- An independent Verifier checks acceptance evidence. Worker self-review cannot mark a task `done`.
- A task becomes `done` only when its latest record in the Verification Log is `accepted` with non-empty evidence; records are ordered by their position in the log.
- Each task’s Requirement and Verify fields must occur in its own task section, before the next task heading or level-two heading.
- If subagents are unavailable, preserve the same roles sequentially and clearly separate implementation from verification.
- Optional external workflows such as Superpowers are never invoked automatically; use them only when the user explicitly requests them.

## Safe Updates

- Preserve confirmed IDs and prior event/verification history.
- Update existing sections with targeted edits; do not rewrite whole files when appending one requirement.
- `progress.md` and verification logs are append-only except for the current snapshot tables.
- Requirement changes must show their impact before confirmation.
- Destructive, production, external-send, financial, or credential-bearing actions require their normal explicit approvals even after a task is confirmed.

## Validation

After every confirmed write, run the validator from the installed skill directory:

```bash
python3 scripts/validate_project_state.py path/to/project-state
```

Do not report the state update as complete if validation fails.

## Completion Criteria

An action is complete only when:

- every referenced project, requirement, task, and verification object is named;
- target resolution was unambiguous;
- the logical planning gate was honored for `init` or `add`;
- the three state files remain internally consistent;
- validation passed;
- any execution result includes evidence and a next action.
