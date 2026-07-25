Standalone `unittest` coverage for the planned Skill Harness lives here.

Assumptions:

- Public modules are imported from `tools.skill_harness`.
- The harness may choose slightly different function names, so tests accept a small set of candidate callables per behavior.
- Deterministic hashing is expected to use SHA-256 over file bytes and stable path ordering.
- Managed deployment tests assume plan/apply/rollback are exposed as module-level functions.

If the final public API differs materially from those assumptions, update the adapters in `_api.py` instead of weakening behavior assertions.
