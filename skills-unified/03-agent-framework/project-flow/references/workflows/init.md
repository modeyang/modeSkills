# Init Workflow

Use for `$project-flow init <project-slug> "<project name>"`.

## Steps

1. Validate and normalize the project slug. Set project ID to `P-<slug>`.
2. Resolve the future state directory without creating it.
3. Inspect repository rules, structure, relevant code, tests, and existing project artifacts.
4. Discuss unresolved goal, scope, non-goals, constraints, and success criteria.
5. Assign stable requirement and task IDs with descriptive slugs.
6. Define each task's requirement, dependencies, write scope, deliverable, and verification ID.
7. Produce a confirmation preview containing:
   - project ID, name, and state directory;
   - named requirements and tasks;
   - task dependency graph;
   - write-scope conflicts and proposed serialization;
   - verification criteria;
   - exact files that will be created.
8. Wait for explicit confirmation. Do not write before confirmation.
9. Render `references/templates/plan.md`, `references/templates/progress.md`, and `references/templates/verify.md` with no unresolved placeholders.
10. Run the state validator.
11. Report paths, project ID, named ready tasks, validation result, and the next valid commands.

## Completion Criterion

The project is initialized only when all three files exist, every object is named, the validator passes, and `progress.md` contains the initial `pending` task rows.
