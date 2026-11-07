## Summary

<!-- Briefly describe the problem and solution implemented in this PR -->

Closes #<!-- Issue number, e.g. #42 -->

---

## Skill Lifecycle Impact

- [ ] **New Skill**: Introduces a new skill to `skills-unified/<category>/`
- [ ] **Skill Enhancement**: Improves prompts, scripts, or performance of an existing skill
- [ ] **Harness / Control-Plane**: Modifies `scripts/skill_harness.py`, schemas, or policies
- [ ] **Bug Fix / Refactor**: Fixes an issue without changing core skill contracts
- [ ] **Deprecation**: Marks a skill as deprecated in `control-plane/registry.json`

**Lifecycle Transition**:
`lifecycle::<from>` ➔ `lifecycle::<to>` (e.g., `lifecycle::specified` ➔ `lifecycle::verified`)

---

## Control-Plane & Safety Checklist

- [ ] Skill functionality changes are recorded in the root `CHANGELOG.md` with the requirement, implementation and verification; existing skill-level changelogs are updated where applicable (or explain why not applicable)
- [ ] `python3 scripts/skill_harness.py registry validate` passed with 0 errors
- [ ] `python3 scripts/skill_harness.py lock check` passed (or updated via `lock update --write`)
- [ ] Token budget verified (< 1,000 metadata tokens for standalone skills, profile limits respected)
- [ ] No hardcoded secrets, API keys, or private tokens in repo
- [ ] Path safety verified (no path traversal, symlink escapes, or unmanaged file deletion)
- [ ] All unit and harness tests pass: `python3 -m unittest discover -s tests/skill_harness -p 'test_*.py'`

---

## Evidence & Verification

```shell
# Paste output of test run and validation checks here
python3 scripts/skill_harness.py registry validate
python3 scripts/skill_harness.py lock check
```

---

## Merge Danger & Reversibility

**Door**: <One-way or Two-way>
<!-- Two-way: fully reversible via git revert. One-way: schema migration, irreversible deployment changes -->
