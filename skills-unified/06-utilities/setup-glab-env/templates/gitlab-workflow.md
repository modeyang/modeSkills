# GitLab Development Workflow (SOP)

This document prescribes the standard engineering workflow for internal GitLab projects. All AI agents and developers operating in this repo must adhere to these steps.

```
[Requirement / Idea]
         │
         ▼
[1. Issue & Spec]  ── glab issue create (labeled: ready-for-agent)
         │
         ▼
[2. Branch Out]    ── git checkout -b feature/<iid>-<slug> origin/<default-branch>
         │            glab issue update <iid> --label "workflow::in-progress"
         ▼
[3. TDD & Code]    ── Red-Green-Refactor, local test suites passing
         │
         ▼
[4. Open Draft MR] ── git push -u origin <branch>
         │            glab mr create --draft (Closes #<iid>)
         ▼
[5. CI/CD Check]   ── glab ci status (Inspect failures with glab ci trace)
         │
         ▼
[6. Code Review]   ── glab mr view --comments, address review feedback
         │
         ▼
[7. Mark Ready]    ── glab mr update <mr_iid> --ready
         │
         ▼
[8. Merge & Close] ── glab mr merge --squash --remove-source-branch
```

---

## Stage 1: Demand Intake & Issue Specification

1. **Intake**: For any non-trivial requirement, bug fix, or refactor, first check if a GitLab Issue exists. If not, synthesize a specification and create one:
   ```bash
   glab issue create \
     --title "feat(scope): concise imperative title" \
     --description "## Problem Statement\n...\n\n## Acceptance Criteria\n- [ ] ..." \
     --label "type::feature,workflow::triage,ready-for-agent"
   ```
2. **Decomposition (Tracer Bullets)**:
   - For multi-session or complex builds, break the spec into self-contained vertical slices using `/to-tickets`.
   - Publish child issues with `Part of #<parent_iid>`.
   - GitLab Premium/Ultimate: declare blocking relationships using `/blocked_by #<blocker_iid>`. On Free, record `Blocked by: #<iid>` in the issue body and verify manually.

---

## Stage 2: Branch Strategy & Claiming

1. **Sync Base Branch**:
   Always branch off the latest remote default branch (`main` or `master`):
   ```bash
   git fetch origin
   git checkout -b feature/<issue_iid>-<short-slug> origin/<default-branch>
   ```
2. **Naming Conventions**:
   - Features: `feature/<issue_iid>-<short-slug>`
   - Bug fixes: `fix/<issue_iid>-<short-slug>`
   - Refactoring: `refactor/<issue_iid>-<short-slug>`
   - Documentation: `docs/<issue_iid>-<short-slug>`
3. **Claim Issue**:
   Update tracker status so team and other agents know work has started:
   ```bash
   glab issue update <issue_iid> \
     --assignee @me \
     --label "workflow::in-progress" \
     --unlabel "ready-for-agent"
   ```

---

## Stage 3: Implementation & Local Validation

1. **Follow TDD (Test-Driven Development)**:
   - Write a failing unit or integration test reproducing the requirement or bug.
   - Implement the minimum code to pass the test.
   - Refactor while preserving green tests.
2. **Domain & Architecture Alignment**:
   - Use definitions from `GLOSSARY.md`.
   - Consult relevant ADRs in `docs/adr/`. Record any architectural change as a new ADR before finishing.
3. **Commit Hygiene**:
   - Write conventional commits: `feat: ...`, `fix: ...`, `test: ...`, `refactor: ...`.
   - Before a task commit, invoke `/skill:git-task-sync`, add the requirement, implementation, verification, limitations and changed paths to the root `CHANGELOG.md` Unreleased section, and include that file in the explicit manifest. Retries must reuse the original manifest without adding another entry.
   - Do not commit secrets, environment overrides, or build artifacts.

---

## Stage 4: Push & Open Merge Request

1. **Push Branch**:
   ```bash
   git push -u origin feature/<issue_iid>-<short-slug>
   ```
2. **Create Draft MR**:
   Open the MR early in draft mode to trigger CI early and provide visibility:
   ```bash
   glab mr create \
     --title "Draft: feat(scope): brief summary" \
     --target-branch <default-branch> \
     --remove-source-branch \
     --squash-before-merge \
     --description "$(cat <<'EOF'
   Closes #<issue_iid>

   ## Summary
   Brief overview of what was implemented.

   ## Changes
   - Component A: ...
   - Tests: ...

   ## Evidence
   - Unit tests: passing (X tests passed)
   - Linter: clean
   EOF
   )"
   ```
   *Crucial*: The description must contain `Closes #<issue_iid>` so GitLab links and auto-closes the issue upon merge.

---

## Stage 5: CI/CD Quality Gate

1. **Monitor Pipeline**:
   ```bash
   glab ci status
   ```
2. **Diagnose Failures**:
   If the pipeline is failing, inspect the logs of the failed job:
   ```bash
   glab ci trace <failed_job_id>
   ```
   Fix the issue locally, commit, and push. If no pipeline exists, report CI as absent or unverified; do not claim it passed.

---

## Stage 6: Code Review & Iteration

1. **Fetch Review Feedback**:
   ```bash
   glab mr view <mr_iid> --comments
   ```
2. **Address Discussion Threads**:
   Implement requested changes, push commits, and post clarifying notes:
   ```bash
   glab mr note <mr_iid> --message "Addressed comment regarding error handling in commit <hash>."
   ```
3. **Mark Ready**:
   When all tests pass, CI is green, and reviews are addressed, remove the Draft prefix:
   ```bash
   glab mr update <mr_iid> --ready --label "workflow::review"
   ```

---

## Stage 7: Merge & Housekeeping

1. **Merge only with explicit user authorization**:
   Depending on project policy (maintainer merge or auto-merge):
   ```bash
   glab mr merge <mr_iid> --squash --remove-source-branch
   ```
2. **Post-Merge Cleanup**:
   - Switch back to main and pull latest:
     ```bash
     git checkout <default-branch>
     git pull origin <default-branch>
     ```
   - Delete local tracking branch:
     ```bash
     git branch -d feature/<issue_iid>-<short-slug>
     ```
   - Verify associated issue has transitioned to closed. If not, run:
     ```bash
     glab issue update <issue_iid> --label "workflow::done"
     glab issue close <issue_iid>
     ```
