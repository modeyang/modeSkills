# Douyin Monitor Task Plan

Last updated: 2026-03-28

## Goal

Build `douyin-monitor` into a maintainable file-backed CLI skill for:

- managing tracked Douyin bloggers
- batch checking latest works or date-range works
- emitting stable JSON for downstream workflows

## Working Rules

- [x] Persist important context to disk to survive context window loss.
- [x] Use phased commits for each independent stage of work.
- [x] Keep `stdout` machine-readable and push logs to stderr or files.
- [x] Treat `scripts/main.py` as the primary interface.
- [x] Keep `task.md` and `progress.md` updated before and after each major phase.

## Completed Work

### Phase Design

- [x] Redesign spec created in `docs/superpowers/specs/2026-03-28-douyin-monitor-redesign-design.md`
- [x] Rollout plan created in `docs/superpowers/plans/2026-03-28-douyin-monitor-redesign.md`

### Phase 0

- [x] Removed tracked secrets and runtime files from source control
- [x] Removed ASR-related leftovers from this skill
- [x] Added runtime boundaries with `user-data/`

### Phase 1

- [x] Added modular runtime under `scripts/`
- [x] Added registry/state/client/filter/service layers
- [x] Added test baseline under `tests/`

### Phase 2

- [x] Migrated docs and workflow scripts to `scripts/main.py`
- [x] Added legacy compatibility via `douyin_monitor.py`

### Phase 3

- [x] Added `CHANGELOG.md`
- [x] Added `blogger import/export`
- [x] Added `state migrate`
- [x] Added fixture-driven `douyin_client` tests

### Phase 4

- [x] Added file locking and atomic writes for file-backed stores
- [x] Added import pending queue for unresolved short links
- [x] Added GitHub Actions workflow for compile checks and tests

### Phase 5: Data Consistency

- [x] Added `blogger pending list`
- [x] Added `blogger retry-pending`
- [x] Added `state normalize-keys --apply`
- [x] Added tests for pending queue retry and canonical state-key remap

## Current Snapshot

- [x] Test suite passing: `45 passed`
- [x] Current tracked blogger registry count: `12`
- [x] Current state entries count: `16`
- [x] Pending unresolved import queue exists: `user-data/import-pending.json`
- [x] Legacy state keys already migrated and partially normalized in place

## Next Tasks

### Phase 6: Stability and Recovery

- [x] Add concurrency stress tests for registry/state stores
- [x] Add corrupted JSON recovery behavior for registry/state/pending files
- [x] Add safer import/export handling for concurrent command execution

### Phase 7: Interface Cleanup

- [x] Add explicit deprecation warning path for `douyin_monitor.py`
- [x] Document timeline and migration steps to `scripts/main.py`
- [x] Decide whether to keep or remove old-style `--simple` / legacy output compatibility

### Phase 8: Operations and Release

- [x] Add operator runbook for cron usage, queue cleanup, and common recovery steps
- [x] Add release note for all completed phases
- [x] Push branch / open PR once user wants to publish changes
  - branch: `codex/douyin-monitor-phase8-release`
  - commit: `056f6c9`
  - PR: `https://github.com/modeyang/modeSkills/pull/1`

## Recommended Execution Order

- [x] Phase 5 first
- [x] Phase 6 second
- [x] Phase 7 third
- [x] Phase 8 last

## Resume Checklist

- [ ] Read `task.md`
- [ ] Read `progress.md`
- [ ] Run `uv run pytest tests -q`
- [ ] Check `user-data/import-pending.json`
- [ ] Continue from open issue handling (pending unresolved short links) or PR review feedback
