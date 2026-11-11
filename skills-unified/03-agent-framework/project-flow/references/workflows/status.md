# Status Workflow

Use for `$project-flow status <project-ref> [task-ref|requirement-ref]`.

## Steps

1. Resolve exactly one project.
2. If a target is provided, resolve it exactly. Without a target, intentionally report the whole project.
3. Validate files before trusting the snapshot.
4. Report facts only:
   - project goal and overall state;
   - named tasks by lifecycle status;
   - active owners and write scopes;
   - blockers, release conditions, and responsible party;
   - waiting verification;
   - next valid actions;
   - stale or missing evidence.
5. Do not mutate files during a pure status request.

## Completion Criterion

Status is complete when the report is scoped to the requested named target and every claim can be traced to current files or live repository evidence.
