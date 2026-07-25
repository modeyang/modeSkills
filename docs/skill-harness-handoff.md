# ModeSkills Harness Handoff

## Purpose

Continue the ModeSkills unified distribution, audit, and prompt-token optimization work. The current scope is the management-and-audit phase; global deployment and automatic disabling have deliberately not been performed.

## Current state

- The first Harness implementation is committed and pushed to GitHub `main` as `36e9758`.
- The authoritative design artifacts are under `control-plane/`; see `registry.json`, `policies.json`, `deployments.json`, `optimization.json`, profiles, schemas, and `skills.lock.json`.
- The operational entry point is `scripts/skill_harness.py`; `deploy_skills.py` is a dry-run-by-default compatibility wrapper.
- The persistent management Skill is `skills-unified/03-agent-framework/skill-harness/SKILL.md`.
- Runtime observations, deployment receipts, backups, and overlays belong in the ignored `.skill-harness/` directory. Do not commit them.

## Verified baseline

- Registry validation succeeds with no errors or warnings.
- Lockfile check succeeds with no drift.
- The `project/modeskills` Profile resolves deterministically to six Skills / 3,634 metadata-token estimate, below the 80 / 4,000 limits.
- `python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v` passes (19 tests).
- The Skill Creator quick validator accepts the `skill-harness` Skill.
- Read-only discovery of current Codex, agents, and plugin roots found 425 Skills and 64 duplicate-name groups. Treat this as the phase-two input, not a reason to mass-delete or overwrite.

## Safety findings

- Existing unmanaged `MX_FinSearch` copies in user-level Codex and Claude locations are reported as deployment conflicts. The harness intentionally refuses to overwrite them.
- The compatibility wrapper's default target is `~/.agents/skills`; it currently plans only the `skill-harness` link and is safe in dry-run mode.
- Project target plans (`codex-project`, `claude-project`, `openclaw-project`) are available but have not been applied.

## Next work

1. Review the generated `control-plane/registry.json` defaults and enrich individual records where a real license, source URI/ref, owner, aliases, dependencies, commands, or environment-variable names are known.
2. Build a reviewed registry-import workflow for the 425 externally discovered Skills. Third-party, plugin, and system records should be recorded/audited without copying plugin caches; unknown license or integrity information should be quarantined.
3. Add end-to-end CLI tests using a temporary HOME/control-plane for managed apply, partial failure, rollback, unmanaged-file protection, path traversal, and symlink escape.
4. Start a 60-day observation window. Do not run `optimize apply --execute` without a freshly generated plan and matching baseline hash. Preserve recovery/security exceptions before any canary disablement.
5. For a project deployment canary, first run `python3 scripts/skill_harness.py deploy plan --target codex-project`; apply only after inspecting conflicts and backup behavior.

## Suggested skills

- `skill-harness` for Registry/Profile/audit/deploy operations.
- `skill-creator` when changing the persistent management Skill.
- `harness-creator` when extending lifecycle, state, verification, or safety boundaries.
- `code-review` before enabling real deployment or phase-two cleanup.
- `security-review` for source trust, cache integrity, and symlink/path handling.
