#!/bin/sh
set -eu

base="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"

for required in \
  SKILL.md README.md .env.example .gitignore \
  references/templates/plan.md references/templates/progress.md references/templates/verify.md \
  references/workflows/init.md references/workflows/add.md references/workflows/run.md references/workflows/verify.md \
  references/workflows/resume.md references/workflows/status.md references/workflows/close.md \
  references/prompts/coordinator.md references/prompts/worker.md references/prompts/verifier.md \
  scripts/validate_project_state.py tests/README.md tests/test_validate_project_state.py \
  evals/evals.json
do
  test -f "$base/$required"
done

grep -q '\$project-flow init' "$base/SKILL.md"
grep -q '\$project-flow run' "$base/SKILL.md"
grep -q 'P-<slug>' "$base/SKILL.md"
grep -q 'R-NNN-<slug>' "$base/SKILL.md"
grep -q 'T-NNN-<slug>' "$base/SKILL.md"
grep -q 'Fail-Closed' "$base/SKILL.md"
grep -q 'Do not create or update state files before confirmation' "$base/SKILL.md"
grep -q 'Only the Coordinator updates' "$base/SKILL.md"
grep -q 'V-T-001-' "$base/references/templates/verify.md"

echo "project-flow structure OK"
