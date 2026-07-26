# Douyin Monitor Hermes Synchronization Design

## Context

`skills-unified/02-content-extraction/douyin-monitor` is the repository-owned copy of the skill. It contains the tested monitoring core, JSON and SQLite stores, 18 bloggers and 230 videos in the local SQLite database, but no interactive management backend.

`/Users/yanggenxing/.hermes/skills/media/douyin-monitor` contains a newer local derivative with a FastAPI dashboard, 21 bloggers and 529 videos, INVESTRAG processing helpers, video preview support, and roughly 200 operational reference notes. It also contains runtime state, local tool metadata, cookies/logs, hard-coded machine paths, permissive CORS, state-changing GET endpoints, and reference material with secret-like values. It must not be copied wholesale.

## Goals

1. Make the repository copy the canonical, maintainable implementation.
2. Port the useful local dashboard capabilities behind a loopback-only FastAPI service.
3. Use SQLite as the default authoritative store while retaining explicit `--backend json` compatibility.
4. Merge missing Hermes bloggers, videos, and non-conflicting state into the repository-local SQLite database with an idempotent, backup-first tool.
5. Keep INVESTRAG processing optional and disabled unless its output directory is configured explicitly.
6. Add automated tests, startup documentation, and one-command local dashboard startup.

## Non-goals

- Do not copy `.omc/`, `.omx/`, `.pytest_cache/`, `.venv/`, `__pycache__/`, `user-data/cookie.json`, logs, WAL/SHM files, or Hermes runtime metadata.
- Do not copy any file from the Hermes `references/` directory in this iteration. Only restate a small number of implementation-critical, durable rules in repository-owned `SKILL.md` or operator documentation after review.
- Do not copy or preserve secret-like values from Hermes reference material.
- Do not publish the dashboard beyond `127.0.0.1` or add remote authentication in this iteration.
- Do not scan historical INVESTRAG Signals or send notifications.
- Do not alter files outside the douyin-monitor skill, its root plan/spec, and dependency lockfile.

## Architecture

The existing monitor core and `SQLiteStore` remain authoritative. A small dashboard layer exposes query and mutation APIs using an injected database path so tests never touch live data. Long-running scan, preview, and INVESTRAG functions live in focused service modules rather than in the route file. The browser frontend is ported from Hermes and adjusted to the secured API contract.

The CLI default changes from JSON to SQLite; JSON remains available by passing `--backend json`. A dedicated `sync_from_hermes.py` utility performs a dry run by default, creates a SQLite backup before `--apply`, inserts missing records only, and reports conflicts without overwriting repository-local values.

## API Contract

- Read-only: `GET /api/health`, `/api/bloggers`, `/api/blogger/{id}`, `/api/videos`, `/api/stats`, `/api/scan/status`, `/api/process_status`, `/api/video_preview/{id}`, `/api/video_stream/{id}`.
- Mutating: `POST /api/blogger`, `PUT /api/blogger/{id}`, `DELETE /api/blogger/{id}`, `POST /api/scan`, `POST /api/blogger/{id}/sync`, `POST /api/process/{video_id}`.
- The service binds to `127.0.0.1` only and uses same-origin browser requests. No wildcard CORS middleware is installed.
- Date filters use Asia/Shanghai day boundaries.
- Query limits are capped to prevent accidental unbounded reads.

## Data Merge Contract

- Source defaults to `/Users/yanggenxing/.hermes/skills/media/douyin-monitor/user-data/monitor.db` but is overrideable.
- Destination defaults to the repository skill's `user-data/monitor.db` but is overrideable.
- Default behavior is read-only planning.
- `--apply` first creates a consistent SQLite backup next to the destination.
- Insert missing bloggers, state rows, and videos whose blogger ownership resolves deterministically by ID or unique exact alias; never overwrite destination rows automatically.
- Report unresolved or ambiguous legacy video ownership as explicit conflicts. Do not invent or guess blogger relationships merely to increase the imported count.
- Copy `processed`/`processed_at` from source videos when inserting missing videos.
- Report source-only, destination-only, shared, inserted, and conflicting counts.
- A second dry run after apply must report zero insertions.

## Acceptance Criteria

- Existing tests continue to pass.
- New API, scan, optional INVESTRAG, video-preview, and sync tests pass without network access or live-data writes.
- CLI default `blogger list` reads SQLite and reports the repository database contents.
- The merge imports the three source-only bloggers identified during audit (`updated_name`, `投知君君`, `芭菲圆`) and all source-only videos with deterministic blogger ownership without overwriting shared rows. Legacy rows with empty, `unknown`, ambiguous, or orphaned ownership remain reported conflicts.
- The dashboard starts locally, `/api/health` succeeds, and its browser page lists the merged bloggers.
- Secret scanning of newly tracked douyin-monitor files finds no literal cookie, bearer token, or API key values.
- Full test suite and Python compilation pass.
