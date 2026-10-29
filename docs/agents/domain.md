# Domain Docs & Architecture Conventions

How AI agents and contributors consume and record domain decisions in **modeSkills**.

## Before Starting Work, Read:

1. **`AGENTS.md` and `CLAUDE.md`** at the repo root.
2. **`docs/skill-harness-handoff.md`** for harness baselines and safety boundaries.
3. **`docs/agents/skill-lifecycle.md`** for the 6-stage lifecycle SOP.
4. **`docs/adr/`**: Read any ADRs touching the components you plan to modify.

---

## Architecture Decision Records (ADRs)

Key architectural decisions (e.g., registry schemas, lockfile algorithms, token budgeting, multi-harness deployment) are recorded as ADRs in `docs/adr/`.

- Format: `docs/adr/000X-<short-slug>.md`
- Template: MADR (Context, Decision, Consequences)

If your implementation contradicts an existing ADR, flag it explicitly in your PR description.
