# Douyin Monitor Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild `douyin-monitor` into a file-backed CLI skill for batch blogger management and deterministic monitoring output.

**Architecture:** First clean the unsafe and inconsistent parts of the current skill, then split the monolithic script into focused modules, add blogger registry management, and finish by locking the JSON contract and tests. The implementation should keep workflow integration simple by treating stdout as a stable API.

**Tech Stack:** Python 3.10+, stdlib `argparse`/`json`/`pathlib`/`dataclasses`, `requests`, `pytest`

---

### Task 1: Clean the repository boundary

**Files:**
- Modify: `.gitignore`
- Modify: `README.md`
- Modify: `SKILL.md`
- Delete or move: `DASHSCOPE_CONFIG.md`
- Delete or move: `test_asr.py`
- Stop tracking: `cookie.json`
- Stop tracking: `state.json`

- [ ] Add `.gitignore` rules for `.env`, `user-data/*.json`, `user-data/*.log`, `.pytest_cache`, and `.venv`.
- [ ] Remove all DashScope and ASR references from this skill's docs and code.
- [ ] Replace tracked `cookie.json` and `state.json` with safe examples or generated runtime paths.
- [ ] Update README and SKILL docs so the skill is documented strictly as a data-source skill.

### Task 2: Create the new runtime layout

**Files:**
- Create: `config.example.json`
- Create: `.env.example`
- Create: `user-data/.gitkeep`
- Create: `scripts/__init__.py`
- Create: `scripts/errors.py`
- Create: `scripts/logger.py`
- Create: `scripts/models.py`

- [ ] Add the new config and runtime directory structure.
- [ ] Define dataclasses or typed models for blogger records, video records, per-blogger monitor results, and run summaries.
- [ ] Add reusable error types and a logger that writes to stderr or a log file only.

### Task 3: Split configuration and persistence concerns

**Files:**
- Create: `scripts/config.py`
- Create: `scripts/registry_store.py`
- Create: `scripts/state_store.py`
- Test: `tests/test_registry_store.py`
- Test: `tests/test_state_store.py`

- [ ] Add config loading from `config.json` plus environment variables.
- [ ] Implement file-backed blogger registry operations: add, remove, list, enable, disable.
- [ ] Implement runtime state loading and update helpers with dry-run support.
- [ ] Write fixture-based tests for registry and state behavior.

### Task 4: Isolate the Douyin client

**Files:**
- Create: `scripts/douyin_client.py`
- Test: `tests/fixtures/douyin_aweme_post_success.json`
- Test: `tests/test_monitor_service.py`

- [ ] Move all request and response parsing logic into `douyin_client.py`.
- [ ] Canonicalize blogger IDs during add and fetch flows.
- [ ] Classify fetch failures into stable error codes.
- [ ] Add fixtures for successful and failed upstream responses.

### Task 5: Implement monitoring semantics

**Files:**
- Create: `scripts/video_filters.py`
- Create: `scripts/monitor_service.py`
- Test: `tests/test_video_filters.py`
- Test: `tests/test_monitor_service.py`

- [ ] Implement `latest` mode that compares fetched videos to saved state.
- [ ] Implement `date` and `range` filters that do not update state by default.
- [ ] Support `--all`, repeated `--blogger`, and `--dry-run`.
- [ ] Return one result per blogger and keep batch execution resilient when some bloggers fail.

### Task 6: Add the stable CLI contract

**Files:**
- Create: `scripts/cli.py`
- Create: `scripts/output_formatter.py`
- Create: `scripts/main.py`
- Test: `tests/test_cli.py`

- [ ] Add `blogger add/remove/list/enable/disable`.
- [ ] Add `monitor latest/date/range`.
- [ ] Ensure stdout is JSON only.
- [ ] Route all logs and warnings to stderr.
- [ ] Add CLI tests for success cases, invalid flag combinations, and exit codes.

### Task 7: Rewrite docs around the new contract

**Files:**
- Modify: `README.md`
- Modify: `SKILL.md`
- Modify: `WORKFLOW.md`
- Delete or rewrite: `TRACKING_CONFIG.md`

- [ ] Document the new registry-first workflow instead of manual file editing.
- [ ] Update examples to use the new commands and JSON schema.
- [ ] Remove any stale `--webhook` and ASR examples.
- [ ] Make downstream workflow examples consume JSON only.

### Task 8: Verification and rollout

**Files:**
- Test: `tests/`
- Verify: `scripts/`

- [ ] Run `python3 scripts/main.py --help`.
- [ ] Run `python3 -m pytest tests/ -v`.
- [ ] Run `python3 -m compileall scripts tests`.
- [ ] Manually verify `blogger add`, `blogger list`, `monitor latest --dry-run`, and `monitor range --date ...`.
- [ ] Confirm no secrets or runtime data remain tracked in Git.

---

## Phase Checklist

### Phase 0: Safety cleanup

- [ ] Remove secrets, runtime files, and ASR leftovers
- [ ] Add ignore rules
- [ ] Clarify the skill boundary in docs

### Phase 1: Internal module split

- [ ] Create config, model, logging, registry, state, client, and service modules
- [ ] Keep behavior equivalent while moving code out of the monolith

### Phase 2: Blogger registry management

- [ ] Implement add/remove/list/enable/disable
- [ ] Normalize blogger identity storage

### Phase 3: Monitoring modes

- [ ] Implement `latest`
- [ ] Implement `date`
- [ ] Implement `range`
- [ ] Add stable JSON formatting

### Phase 4: Tests and docs

- [ ] Add fixture-driven tests
- [ ] Rewrite README, SKILL, and WORKFLOW
- [ ] Verify command and output behavior end to end

---

## Suggested Execution Order

- [ ] Phase 0 first, because it removes security and contract blockers
- [ ] Phase 1 second, because the rest depends on clean module boundaries
- [ ] Phase 2 and Phase 3 next, because they deliver the user-facing redesign
- [ ] Phase 4 last, while continuously adding tests during implementation
