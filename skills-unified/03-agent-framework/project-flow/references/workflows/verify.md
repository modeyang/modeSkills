# Verify Workflow

Use for `$project-flow verify <project-ref> <task-ref>`.

## Steps

1. Resolve exactly one project and task.
2. Reject tasks without a matching `V-<task-id>` section.
3. Read the predefined criteria before looking at the Worker's conclusion.
4. Use an independent Verifier context where available.
5. Execute or inspect every required verification method and record pass, fail, or not-verifiable with evidence.
6. Decide one result:
   - `accepted`: all required criteria pass;
   - `changes_requested`: an implementation defect is actionable;
   - `blocked`: required environment, permission, or evidence is unavailable.
7. Append the verification record to `verify.md`.
8. Update only `progress.md` status and evidence snapshot.
9. Validate state.

## Completion Criterion

Verification is complete only when the decision is evidence-backed, recorded under the correct named task, reflected in progress, and state validation passes.

## Verification Record Format

Append records under `## Verification Log` without rewriting older records:

```markdown
### <ISO datetime> — <task-id> — <decision>

- Task: <task-id>
- Verifier: <agent-or-human-id>
- Decision: accepted | changes_requested | blocked
- Evidence: <command, artifact, commit, or direct observation>
- Notes: <concise factual conclusion>
```
