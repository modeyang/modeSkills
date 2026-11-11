# Resume Workflow

Use for `$project-flow resume <project-ref> <task-ref|requirement-ref>`.

## Steps

1. Resolve one project and explicit target. Reject ambiguity.
2. Validate the existing state.
3. Reconcile referenced branches, worktrees, commits, artifacts, and blockers with live repository state.
4. Separate confirmed facts from stale or missing references.
5. Produce a compact recovery packet:
   - target name and current status;
   - completed work and evidence;
   - unresolved blocker and release condition;
   - allowed write scope;
   - next single action;
   - verification still required.
6. Continue only the next valid lifecycle action. Do not repeat completed work.
7. Append a resume event to `progress.md` if execution continues.

## Completion Criterion

Resume is complete when the target is unambiguous, live state has been reconciled, and the next action is based on evidence rather than chat history.
