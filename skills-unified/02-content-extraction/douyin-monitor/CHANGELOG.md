# Changelog

All notable changes to `douyin-monitor` are documented in this file.

## 2026-03-28

### phase-design (`de31a51`)

- Added redesign spec and implementation plan documents under `docs/superpowers/`.
- Defined modular architecture, rollout phases, and testing strategy.

### phase-0 (`5965573`)

- Removed tracked secrets/runtime data and deleted ASR-related leftovers.
- Added `.gitignore`, `.env.example`, `config.example.json`, and `user-data/` runtime boundaries.

### phase-1 (`94ec024`)

- Introduced modular runtime under `scripts/` (`config`, `registry`, `state`, `client`, `service`, `cli`).
- Added initial automated tests under `tests/` and updated dependencies for pytest.

### phase-2 (`7d77706`)

- Migrated docs and workflow scripts to the new `scripts/main.py` CLI.
- Added legacy compatibility behavior via `douyin_monitor.py`.

### phase-3 (`fb56278`)

- Added this changelog plus stronger import/export and state migration support.
- Added fixture-driven `douyin_client` tests and expanded CLI/state test coverage.

### phase-4 (current)

- Added file-lock + atomic write helpers and applied them to registry/state stores.
- Added import pending queue support for unresolved short links.
- Added GitHub Actions workflow for compile checks and tests.
