# Close Workflow

Use for `$project-flow close <project-ref>`.

## Steps

1. Resolve one project and validate state.
2. List every task not in `done`. Do not close while required tasks remain unresolved unless the user explicitly changes scope.
3. Confirm project-level gates in `verify.md` and the final deliverable location.
4. Produce a closure preview: delivered requirements, accepted tasks, known limitations, deferred work, and release evidence.
5. Ask for confirmation if closure changes project scope or cancels remaining work.
6. Update the project snapshot and append a closure event; preserve all history.
7. Run the validator and report the durable handoff location.

## Completion Criterion

The project is closed only when required named tasks are done, project gates pass, scope changes are confirmed, and closure evidence is durable.
