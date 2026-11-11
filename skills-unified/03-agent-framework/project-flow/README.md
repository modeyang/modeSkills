# project-flow

`project-flow` is a user-invoked Skill for lightweight, persistent project coordination. It converts confirmed requirement discussions into `plan.md`, `progress.md`, and `verify.md`, then uses those files to coordinate named Worker and Verifier tasks.

## Why It Exists

Humans should confirm requirements and consequential decisions, not manually maintain project-state templates. The Skill owns file generation, requirement additions, status updates, task routing, verification records, and session recovery.

## Commands

```text
$project-flow init report-export "Report Export"
$project-flow add P-report-export "Batch export"
$project-flow run P-report-export T-004-export-api
$project-flow run P-report-export --ready
$project-flow verify P-report-export T-004-export-api
$project-flow resume P-report-export T-004-export-api
$project-flow status P-report-export
$project-flow status P-report-export R-002-batch-export
$project-flow close P-report-export
```

Every project, requirement, and task is named. Execution commands fail instead of guessing when a target is missing or ambiguous.

## Generated State

```text
projects/report-export/
├── plan.md
├── progress.md
└── verify.md
```

The project directory can be overridden explicitly or by repository rules.

## Planning Without App Plan Mode

`init` and `add` use a logical planning gate:

1. discuss and inspect;
2. preview exact IDs, tasks, boundaries, and acceptance criteria;
3. wait for explicit confirmation;
4. write files and validate.

This works across clients and does not rely on switching the application mode.

## Multi-Agent Model

- Coordinator: resolves targets, owns state files, integrates results.
- Worker: implements one named task inside an exclusive write scope.
- Verifier: independently evaluates predefined acceptance criteria.

Workers never edit project-flow state files and never mark themselves done.

## Validation

From the installed skill directory, validate a managed project:

```bash
python3 scripts/validate_project_state.py path/to/project-state
```

Run the Skill tests from that directory:

```bash
sh tests/check_structure.sh
python3 -m unittest discover -s tests -p 'test_*.py'
```

## Boundaries

- No automatic production deploys, external sends, deletion, or credential handling.
- No automatic invocation of optional external development workflows.
- No implicit target selection when several tasks or projects exist.
- Not a replacement for full portfolio or cross-organization project management.
