# Douyin Monitor Skill Redesign

## Goal

Turn `douyin-monitor` into a deterministic skill that manages a batch listener list of Douyin bloggers, fetches either the latest works or works within a requested date range, and returns stable JSON for downstream workflows.

## Problem Summary

The current skill mixes configuration, runtime state, fetching, logging, and leftover ASR artifacts in a single script. Its command contract is inconsistent with the docs, and its output is not safe for workflow consumers because logs and JSON share stdout.

## Scope

V1 of the redesign includes:

- Add, remove, enable, disable, and list tracked Douyin bloggers
- Batch fetch works for one or many tracked bloggers
- Support two query modes:
  - `latest`: compare against saved state and report newly published works
  - `date` / `range`: return works that fall within a requested date or date range
- Keep blogger configuration and runtime state separate
- Emit stable JSON only on stdout
- Leave all notification, workflow orchestration, and follow-up processing to downstream tools

V1 excludes:

- Webhook pushing
- Feishu or OpenClaw `message` integration
- ASR or any DashScope-related logic
- Persistent service mode or daemon
- Browser automation
- Historical backfill beyond the fetched page window

## Functional Requirements

1. The user can add a blogger by Douyin share URL or `sec_user_id`.
2. The user can remove a blogger without touching other state entries.
3. The user can disable a blogger without deleting its metadata.
4. The user can run batch monitoring against all enabled bloggers or a selected subset.
5. `latest` mode returns newly detected works relative to stored state.
6. `date` and `range` modes return works within the requested time window without updating state by default.
7. The skill returns per-blogger success or failure details without aborting the whole batch.
8. The skill supports dry-run execution that never mutates runtime state.

## Non-Functional Requirements

- Output must be machine-readable and stable across runs.
- Sensitive values must not be committed to the repository.
- Logging must never pollute stdout.
- The implementation should stay lightweight and callable from cron, agent workflows, or shell scripts.
- Core logic should be unit-testable without live network access.

## Recommended Architecture

Use a file-backed CLI architecture with clear module boundaries.

```mermaid
flowchart LR
    CLI["CLI entrypoint"] --> Registry["Registry service"]
    CLI --> Monitor["Monitor service"]
    Monitor --> Client["Douyin client"]
    Monitor --> Filters["Video filters"]
    Monitor --> State["State store"]
    Registry --> Bloggers["bloggers.json"]
    State --> Runtime["state.json"]
    Monitor --> Formatter["JSON formatter"]
    CLI --> Logger["stderr/file logger"]
```

### Why this approach

- It preserves the current lightweight skill shape.
- It keeps the contract simple for downstream workflows.
- It avoids over-engineering with SQLite or a daemon before those are justified.
- It allows a later migration from JSON files to SQLite behind the same service interfaces.

## Key Design Decisions

### ADR-1: Keep the skill as a CLI tool

Reasoning:

- The dominant use case is scheduled batch execution.
- A CLI is easier to debug, test, and compose with workflows.
- A daemon adds operational complexity without solving a current bottleneck.

### ADR-2: Separate configuration from runtime state

Reasoning:

- Blogger registration and runtime monitoring state have different lifecycles.
- Splitting them avoids accidental data corruption and makes add/remove operations clearer.
- It also makes environment migration and debugging much easier.

### ADR-3: Standardize stdout as JSON only

Reasoning:

- Downstream workflows are the primary consumer of this skill.
- Logs mixed into stdout break `jq`, agent parsing, and shell pipelines.
- The skill should treat stdout as an API surface.

### ADR-4: Split `latest` and `date_range` semantics

Reasoning:

- `latest` answers "what is new since last time?"
- `date` / `range` answers "what exists in this window?"
- They should not reuse one ambiguous boolean contract.

## Proposed Directory Layout

```text
douyin-monitor/
├── SKILL.md
├── README.md
├── pyproject.toml
├── .env.example
├── config.example.json
├── .gitignore
├── scripts/
│   ├── main.py
│   ├── cli.py
│   ├── config.py
│   ├── models.py
│   ├── errors.py
│   ├── logger.py
│   ├── registry_store.py
│   ├── state_store.py
│   ├── douyin_client.py
│   ├── video_filters.py
│   ├── monitor_service.py
│   └── output_formatter.py
├── user-data/
│   ├── bloggers.json
│   ├── state.json
│   └── monitor.log
└── tests/
    ├── fixtures/
    ├── test_cli.py
    ├── test_registry_store.py
    ├── test_state_store.py
    ├── test_video_filters.py
    └── test_monitor_service.py
```

## Module Boundaries

### `scripts/cli.py`

- Parse commands and arguments
- Validate incompatible flags
- Dispatch to services
- Never perform business logic directly

### `scripts/config.py`

- Load non-secret config from `config.json`
- Load secrets from environment variables
- Resolve default data paths
- Validate required runtime settings

### `scripts/models.py`

- Define structured models for blogger records, videos, run summary, and monitor results
- Centralize field names and shape validation

### `scripts/registry_store.py`

- Add, remove, list, enable, and disable tracked bloggers
- Canonicalize blogger identity before writing
- Keep durable blogger metadata in `user-data/bloggers.json`

### `scripts/state_store.py`

- Read and write per-blogger monitoring state
- Support safe updates and dry-run mode
- Keep runtime-only monitoring checkpoints in `user-data/state.json`

### `scripts/douyin_client.py`

- Call the Douyin web endpoint
- Normalize raw API data into `VideoRecord`
- Handle network failures, auth failures, and malformed responses

### `scripts/video_filters.py`

- Filter works by requested date or range
- Derive the set of newly detected works for `latest` mode

### `scripts/monitor_service.py`

- Combine registry lookup, fetching, filtering, and state updates
- Produce one result object per blogger
- Continue processing even when one blogger fails

### `scripts/output_formatter.py`

- Convert service results into the published JSON schema
- Ensure a single stable contract for downstream workflows

### `scripts/logger.py`

- Send logs to stderr and optional log file only
- Redact sensitive values from error messages

## CLI Contract

### Blogger management

```bash
python scripts/main.py blogger add "<url_or_sec_user_id>" --alias techalpha
python scripts/main.py blogger remove techalpha
python scripts/main.py blogger list --json
python scripts/main.py blogger enable techalpha
python scripts/main.py blogger disable techalpha
```

### Monitoring

```bash
python scripts/main.py monitor latest --all
python scripts/main.py monitor latest --blogger techalpha --blogger macroview
python scripts/main.py monitor date --date 2026-03-27 --all
python scripts/main.py monitor range --start 2026-03-20 --end 2026-03-27 --all
python scripts/main.py monitor latest --all --dry-run
```

## Data Model

### Blogger registry

Path: `user-data/bloggers.json`

```json
[
  {
    "blogger_id": "MS4wLjABAAAAxxx",
    "alias": "techalpha",
    "source_ref": "https://v.douyin.com/xxx/",
    "enabled": true,
    "tags": ["ai", "finance"],
    "added_at": "2026-03-28T10:00:00+08:00",
    "updated_at": "2026-03-28T10:00:00+08:00"
  }
]
```

### Runtime state

Path: `user-data/state.json`

```json
{
  "MS4wLjABAAAAxxx": {
    "last_seen_video_id": "7621501044140363046",
    "last_seen_create_time": 1772700060,
    "last_checked_at": "2026-03-28T10:30:00+08:00",
    "last_success_at": "2026-03-28T10:30:00+08:00"
  }
}
```

## Output Contract

Published stdout schema:

```json
{
  "schema_version": "1.0",
  "mode": "latest",
  "requested_at": "2026-03-28T10:30:00+08:00",
  "summary": {
    "total_bloggers": 3,
    "succeeded": 3,
    "failed": 0,
    "matched_videos": 2,
    "new_videos": 1,
    "state_updated": 1
  },
  "bloggers": [
    {
      "blogger_id": "MS4wLjABAAAAxxx",
      "alias": "techalpha",
      "status": "success",
      "error": null,
      "matched_videos": [],
      "new_videos": [],
      "state": {
        "previous_last_seen_video_id": "7621400000000000000",
        "current_last_seen_video_id": "7621501044140363046",
        "updated": true
      }
    }
  ]
}
```

### Contract rules

- `stdout` contains JSON only
- `status` is per blogger, not only global
- `matched_videos` means "videos satisfying the query"
- `new_videos` is only populated in `latest` mode
- `date` and `range` mode should leave `new_videos` empty unless explicitly requested in a future version

## Configuration and Secrets

### Non-secret config

Store in `config.json` or `config.example.json`:

```json
{
  "request_timeout_seconds": 15,
  "max_videos_per_blogger": 20,
  "min_check_interval_minutes": 30,
  "log_level": "INFO",
  "schema_version": "1.0"
}
```

### Secrets

Store in environment variables only:

```bash
DOUYIN_COOKIE=...
DOUYIN_USER_AGENT=...
```

## Security Requirements

- Remove all hardcoded API keys and cookie files from tracked source files
- Move runtime files under `user-data/`
- Add `.gitignore` rules for:
  - `.env`
  - `user-data/*.json`
  - `user-data/*.log`
- Never log cookies or full request headers
- Classify request errors into auth, rate-limit, network, and parse failures

## Error Handling

Per-blogger failures should be non-fatal for the batch. Each blogger result should contain:

- `status`
- `error.code`
- `error.message`

Recommended error codes:

- `auth_invalid`
- `network_error`
- `rate_limited`
- `parse_error`
- `not_found`
- `invalid_input`

## Testing Strategy

Use fixture-driven tests with no live Douyin dependency by default.

### Required tests

- `test_registry_store.py`
  - add/remove/list/enable/disable
- `test_state_store.py`
  - load/save/update/dry-run
- `test_video_filters.py`
  - latest/date/range semantics
- `test_monitor_service.py`
  - batch success/failure handling
  - state updates only in `latest` mode
- `test_cli.py`
  - argument parsing
  - exit codes
  - stdout JSON contract

### Verification commands

- `python3 scripts/main.py --help`
- `python3 -m pytest tests/ -v`
- `python3 -m compileall scripts tests`

## Migration Plan

### Phase 0: Safety and contract cleanup

- Remove DashScope and ASR artifacts from this skill
- Untrack secrets and runtime files
- Add `.gitignore`
- Introduce stderr-only logging

### Phase 1: Structure split

- Split the monolithic script into focused modules
- Preserve existing fetch behavior while improving internal boundaries

### Phase 2: Registry and state redesign

- Add blogger management commands
- Move blogger configuration into `user-data/bloggers.json`
- Normalize state handling and dry-run behavior

### Phase 3: Monitoring modes and JSON contract

- Implement `latest`, `date`, and `range`
- Standardize batch output
- Update docs and workflow examples

### Phase 4: Test and verification

- Add fixture-based tests
- Validate command behavior and state mutation rules

## Risks and Mitigations

- Douyin web responses may change.
  - Mitigation: isolate parsing in `douyin_client.py` and cover with fixtures.
- Share links may not always resolve cleanly.
  - Mitigation: canonicalize blogger IDs on add and store the canonical ID.
- A file-backed registry may become clumsy at high scale.
  - Mitigation: keep store interfaces narrow so a later SQLite migration is internal.

## Success Criteria

The redesign is complete when:

- The user can manage tracked bloggers without editing JSON by hand.
- Batch monitoring works for both `latest` and date-based queries.
- Downstream workflows can parse stdout without log contamination.
- No secrets or runtime files remain tracked in Git.
- The core behavior is covered by repeatable tests.
