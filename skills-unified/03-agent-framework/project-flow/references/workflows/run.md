# Run Workflow

Use for `$project-flow run <project-ref> <task-ref|requirement-ref|--ready>`.

## Steps

1. Resolve one project and the explicit selector. Reject missing or ambiguous references.
2. Validate state before execution.
3. Expand the selector:
   - task reference: exactly one task;
   - requirement reference: its non-done tasks;
   - `--ready`: all `pending` tasks whose dependencies are `done`.
4. Exclude blocked, done, dependency-gated, or already-owned tasks and report why.
5. Detect overlapping write scopes. Put overlapping tasks into serial waves.
6. Update selected tasks to `in_progress` and record Coordinator ownership assignments in `progress.md`.
7. Build one task packet per Worker from `plan.md` and `verify.md`. Use `references/prompts/worker.md`.
8. Run independent tasks concurrently only when multi-agent tools are available and scopes do not overlap. Otherwise run sequentially.
9. Collect Worker results as evidence, never as final acceptance.
10. Move successful implementations to `awaiting_verification`; move genuine blockers to `blocked` with owner and release condition.
11. Dispatch a separate Verifier using `references/prompts/verifier.md`.
12. If accepted, append evidence in `verify.md` and mark the task `done`. If changes are requested, return it to `in_progress`; if unverifiable, mark it `blocked`.
13. Run integration checks after a wave completes.
14. Validate state and report each named task result and next action.

## Completion Criterion

The run is complete only when every selected task has a truthful terminal state for this run, evidence is recorded, integration responsibility remains with Coordinator, and validation passes.
