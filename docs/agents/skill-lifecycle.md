# Skill Lifecycle Management SOP

This document defines the authoritative 6-stage lifecycle for all Skills inside **modeSkills**. Every AI agent and developer creating or maintaining skills must adhere to this state machine.

```
┌─────────────────────────────────────────────────────────────┐
│ 1. Proposal (RFC)      ── gh issue create [lifecycle::proposed]
└──────────────┬──────────────────────────────────────────────┘
               ▼
┌─────────────────────────────────────────────────────────────┐
│ 2. Specification       ── gh issue create [lifecycle::specified]
└──────────────┬──────────────────────────────────────────────┘
               ▼
┌─────────────────────────────────────────────────────────────┐
│ 3. In-Development      ── Branch feat/<skill-id>, code & tests
│                           [lifecycle::in-progress]
└──────────────┬──────────────────────────────────────────────┘
               ▼
┌─────────────────────────────────────────────────────────────┐
│ 4. Verification & Lock ── CI, tests, registry validation
│                           PR opened [lifecycle::verified]
└──────────────┬──────────────────────────────────────────────┘
               ▼
┌─────────────────────────────────────────────────────────────┐
│ 5. Active & Deploy     ── Merged to main, deployed to harness
│                           [lifecycle::active]
└──────────────┬──────────────────────────────────────────────┘
               ▼
┌─────────────────────────────────────────────────────────────┐
│ 6. Deprecation         ── Quarantined, uninstalled safely
│                           [lifecycle::deprecated]
└─────────────────────────────────────────────────────────────┘
```

---

## Stage 1: Proposal (RFC)

- **Objective**: Establish the need, target harness, trigger words, and token budget before writing code.
- **Action**:
  - Open a GitHub Issue using `.github/ISSUE_TEMPLATE/01_skill_proposal.yml`.
  - Apply labels: `lifecycle::proposed`, `type::skill`, `cat::<category>`, `needs-triage`.
- **Exit Criteria**: Maintainer or project architect approves the problem statement and assigns priority.

---

## Stage 2: Specification & Seam Design

- **Objective**: Produce an unambiguous, deterministic design specification and vertical slice tasks.
- **Action**:
  - Open a GitHub Issue using `.github/ISSUE_TEMPLATE/02_skill_spec.yml` (or convert the proposal).
  - Define:
    - Frontmatter schema (name, description, invocation mode).
    - Step-by-step workflow and failure modes.
    - Seams for testing (unit tests, fixtures, acceptance criteria).
    - Control-plane registration target (`control-plane/registry.json`).
    - Tracer-bullet ticket graph with blocking edges.
  - Apply labels: `lifecycle::specified`, `ready-for-agent`.
- **Exit Criteria**: Specification reviewed and marked `ready-for-agent`.

---

## Stage 3: Development & Registration

- **Objective**: Implement the skill cleanly according to repository standards.
- **Action**:
  - Create a dedicated feature branch from `main`:
    `git checkout -b feat/<skill-id> origin/main`
  - Update issue: `gh issue edit <issue_number> --add-label "lifecycle::in-progress" --remove-label "lifecycle::specified" --add-assignee "@me"`.
  - Place code under `skills-unified/<category>/<skill-id>/`:
    - `SKILL.md`: Main instructions and triggers.
    - `scripts/`: Helper Python/Bash scripts.
    - `tests/`: Automated unit and integration tests.
    - `pyproject.toml` or `requirements.txt`: Minimal runtime dependencies.
  - Register in `control-plane/registry.json`:
    - Define unique ID: `mode/<skill-id>`.
    - Provide paths, license, profiles, and description.
  - For each new skill, feature, behavior change, fix, or deprecation, update the repository-root [CHANGELOG.md](../../CHANGELOG.md) in the same change. Record the skill, requirement or problem, implemented behavior, verification and known limitations, and link the Issue/PR and relevant skill documentation when available. Mark work that is not yet implemented or verified explicitly; do not include secrets or private data. If the skill already has its own changelog, update it as well for skill-specific detail.

---

## Stage 4: Verification & Lock Update

- **Objective**: Ensure complete schema compliance, zero lock drift, and passing tests.
- **Action**:
  1. Validate registry schema:
     ```bash
     python3 scripts/skill_harness.py registry validate
     ```
  2. Update the lockfile:
     ```bash
     python3 scripts/skill_harness.py lock update --write
     ```
  3. Verify lock check passes:
     ```bash
     python3 scripts/skill_harness.py lock check
     ```
  4. Run skill unit tests and harness test suite:
     ```bash
     python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v
     ```
  5. Check token budgets:
     ```bash
     python3 scripts/skill_harness.py profile show --profile project/modeskills
     ```
  6. Review the changelog entry against the final implementation and actual test results; include it in the same PR. For changes that do not affect a skill's functionality, explain why no entry is needed in the PR checklist.
  7. Push branch and open a Pull Request using `.github/PULL_REQUEST_TEMPLATE.md`:
     `gh pr create --base main --title "feat(<skill-id>): implement <name>" --label "lifecycle::verified"`

---

## Stage 5: Active & Deployment

- **Objective**: Merge to `main` and deploy to agent harnesses.
- **Action**:
  - Pull Request is merged into `main` (Squash merge).
  - Issue is automatically closed via `Closes #<issue_number>`.
  - Issue label transitions to `lifecycle::active`.
  - Run harness deployment planning and application:
    ```bash
    python3 scripts/skill_harness.py deploy plan --target default
    python3 scripts/skill_harness.py deploy apply --target default
    ```

---

## Stage 6: Deprecation & Retirement

- **Objective**: Decommission obsolete or superseded skills without breaking agent workspaces.
- **Action**:
  - Open a Deprecation Issue using `.github/ISSUE_TEMPLATE/04_deprecation.yml` (`lifecycle::deprecated`).
  - Update `control-plane/registry.json` status to `"deprecated"`.
  - Generate an uninstall plan to remove symlinks from `~/.agents/skills/` and other harness directories.
  - Archive obsolete skill files or move to `archives/`.
  - Record the reason, replacement or migration path, and retirement status in the project changelog.
