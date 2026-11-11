# Add Requirement Workflow

Use for `$project-flow add <project-ref> "<requirement name>"`.

## Steps

1. Resolve exactly one project. Read all three state files and validate the current state before proposing changes.
2. Discuss the new requirement until its outcome, scope, non-goals, dependencies, write boundary, and acceptance criteria are clear.
3. Allocate the next unused requirement ID and task IDs. IDs are monotonic and never reused.
4. Analyze impact on existing tasks, dependencies, write scopes, and verification criteria.
5. Produce a diff-style preview of additions and modifications.
6. Wait for explicit confirmation. Do not edit files before confirmation.
7. Apply targeted edits:
   - add or amend named requirements and tasks in `plan.md`;
   - add `pending` rows and an append-only event in `progress.md`;
   - add verification sections in `verify.md`;
   - add a plan change-log row.
8. Preserve completed task history and previously accepted evidence.
9. Run the validator and report the new valid target IDs.

## Completion Criterion

The requirement is added only when the confirmed diff is represented in all affected files, existing history remains intact, and validation passes.
