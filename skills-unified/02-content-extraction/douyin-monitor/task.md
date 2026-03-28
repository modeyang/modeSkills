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
- [ ] Keep `task.md` and `progress.md` updated before and after each major phase.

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

## Current Snapshot

- [x] Test suite passing: `24 passed`
- [x] Current tracked blogger registry count: `12`
- [x] Current state entries count: `18`
- [x] Pending unresolved import queue exists: `user-data/import-pending.json`
- [x] Legacy state keys already migrated in place

## Next Tasks

### Phase 5: Data Consistency

- [ ] Add `blogger retry-pending` to retry unresolved short links from `user-data/import-pending.json`
- [ ] Add `blogger pending list` to inspect unresolved queue without opening JSON manually
- [ ] Add state-key normalization command to remap short-link keys to canonical `blogger_id`
- [ ] Add tests for pending-queue retry and canonical state-key remap

### Phase 6: Stability and Recovery

- [ ] Add concurrency stress tests for registry/state stores
- [ ] Add corrupted JSON recovery behavior for registry/state/pending files
- [ ] Add safer import/export handling for concurrent command execution

### Phase 7: Interface Cleanup

- [ ] Add explicit deprecation warning path for `douyin_monitor.py`
- [ ] Document timeline and migration steps to `scripts/main.py`
- [ ] Decide whether to keep or remove old-style `--simple` / legacy output compatibility

### Phase 8: Operations and Release

- [ ] Add operator runbook for cron usage, queue cleanup, and common recovery steps
- [ ] Add release note for all completed phases
- [ ] Push branch / open PR once user wants to publish changes

## Recommended Execution Order

- [ ] Phase 5 first
- [ ] Phase 6 second
- [ ] Phase 7 third
- [ ] Phase 8 last

## Resume Checklist

- [ ] Read `task.md`
- [ ] Read `progress.md`
- [ ] Run `uv run pytest tests -q`
- [ ] Check `user-data/import-pending.json`
- [ ] Continue from the first unchecked item in Phase 5
