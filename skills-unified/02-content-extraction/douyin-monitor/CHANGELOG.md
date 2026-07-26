# Changelog

All notable changes to `douyin-monitor` are documented in this file.

## 2026-07-26

### canonical-sqlite-dashboard

- Made SQLite the default CLI backend while preserving explicit `--backend json` compatibility.
- Added a loopback-only FastAPI management service and local dashboard launcher.
- Added configurable `douyin-parser` discovery through `DOUYIN_PARSER_DIR` and supported local layouts.
- Added a dry-run-first, backup-first, insert-only database synchronization workflow.
- Documented HTTP mutation semantics and the exclusion of cookies, runtime metadata, bulk Hermes references, notifications, historical Signal workflows, and INVESTRAG processing.
- Consolidated the repository-owned durable workflow rules: JSON on `stdout`, large outputs written to files, explicit WAF failure reporting, and parser-path discovery.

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

### phase-5 (`d64cbbb`)

- Added `task.md` and `progress.md` as persistent on-disk working memory.
- Documented current project status, next tasks, and resume steps.

### phase-6 (current)

- Added corrupted JSON auto-recovery for file-backed store reads:
  - corrupted `registry/state/pending` files are backed up as `*.corrupt.*`
  - affected files are restored atomically to safe defaults.
- Hardened store read paths to self-heal invalid JSON structures (wrong top-level type or invalid item shape).
- Added `RegistryStore.import_batch(...)` and switched CLI import to batch commit mode for safer concurrent execution, especially with `--replace`.
- Switched CLI export file writing to atomic writes.
- Reduced pending retry race windows by merging with latest pending queue contents before final writeback.
- Expanded tests with:
  - registry/state concurrency stress coverage
  - corrupted JSON recovery coverage for registry/state/pending
  - concurrent pending retry preservation and atomic export path assertions.

### phase-7 (current)

- Added explicit `stderr` deprecation warning path in `douyin_monitor.py` while keeping `stdout` strictly machine-readable JSON.
- Added migration hints and dated timeline in the legacy entrypoint:
  - deprecation start: `2026-03-28`
  - `--simple` / `--json` compatibility window target end: `2026-06-30`
  - legacy entrypoint sunset target: `2026-09-30`
- Kept old-style `--simple` / `--json` temporarily for backward compatibility, but marked both as deprecated.
- Updated `README.md` and `SKILL.md` with migration steps and command mapping examples to `scripts/main.py`.
- Added legacy CLI tests to verify:
  - deprecation notices are emitted on `stderr`
  - `stdout` remains valid JSON payloads.

### phase-8 (current)

- Added operator runbook at `docs/operator-runbook.md`, including:
  - cron deployment recommendations and ready-to-use examples
  - pending queue daily checks, retry flow, and manual cleanup guardrails
  - corrupted JSON recovery handling for `*.corrupt.*` backups
  - troubleshooting playbook for cookie/network/partial blogger failures
  - safe rollback and restore steps for operations teams.
- Added consolidated release notes at `docs/release-notes-2026-03-28.md` covering:
  - phase-design and phase-0..phase-7 outcomes
  - compatibility strategy and deprecation timeline
  - known limitations and upgrade recommendations.
- Added cookie automation integration with `browser-cookie-helper`:
  - when `DOUYIN_COOKIE` is missing, config auto-loads `douyin.com` cookies via helper by default
  - helper output is normalized into HTTP Cookie header format and cached to `user-data/cookie.json`
  - supports runtime toggles: `DOUYIN_COOKIE_AUTO`, `DOUYIN_COOKIE_HELPER_DIR`, `DOUYIN_COOKIE_BROWSER`, `DOUYIN_COOKIE_FORCE_REFRESH`.
- Added config-layer tests for cookie source priority and helper integration.
