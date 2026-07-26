# Douyin Monitor Hermes Synchronization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the repository-owned douyin-monitor the canonical implementation by porting the safe Hermes management backend, unifying default storage on SQLite, and idempotently merging missing local monitoring data.

**Architecture:** Preserve the tested monitoring core and `SQLiteStore`, add focused local-dashboard services plus an injected FastAPI app, and adapt the Hermes static frontend to a same-origin, loopback-only API. Import runtime data through an explicit backup-first merge utility; never copy Hermes runtime directories, cookies, logs, or bulk operational notes.

**Tech Stack:** Python 3.10+, SQLite, FastAPI, Uvicorn, Requests, vanilla HTML/CSS/JavaScript, pytest, httpx/TestClient

---

**Source design:** `docs/superpowers/specs/2026-07-26-douyin-monitor-hermes-sync-design.md`

**Implementation root:** `skills-unified/02-content-extraction/douyin-monitor`

**Reference-only source:** `/Users/yanggenxing/.hermes/skills/media/douyin-monitor`

**Worker rules:** Work only in the files assigned by each task. Other agents and the user may have changes elsewhere; do not revert or reformat unrelated files. Use `apply_patch` for edits. Stage and commit only the files listed in the task. Never copy `user-data/cookie.json`, logs, `.omc`, `.omx`, caches, or any file from Hermes `references/` in this iteration.

## File Map

- `scripts/cli.py`: select SQLite as the default CLI store while preserving explicit JSON mode.
- `scripts/douyin_client.py`: resolve `douyin-parser` through configurable and currently valid locations.
- `scripts/dashboard_db.py`: dashboard-only SQLite connection, schema initialization, CST date conversion, and query helpers.
- `scripts/scan_service.py`: thread-safe one-shot scans and per-blogger synchronization using the active Python interpreter.
- `scripts/investrag_service.py`: optional, explicitly configured transcript output and processing status.
- `scripts/video_proxy.py`: obtain and cache short-lived video playback URLs without logging cookies.
- `web/server.py`: FastAPI app factory, typed routes, loopback startup, and static-file serving.
- `web/static/index.html`, `web/static/css/styles.css`, `web/static/js/app.js`: management interface adapted from the Hermes frontend.
- `scripts/sync_from_hermes.py`: dry-run-first, backup-first SQLite merge tool.
- `scripts/start_dashboard.command`: local one-command launcher.
- `tests/test_dashboard_api.py`: API contract and live-data isolation.
- `tests/test_scan_service.py`: subprocess/thread behavior.
- `tests/test_investrag_service.py`: disabled-by-default and configured output behavior.
- `tests/test_video_proxy.py`: URL caching and failure behavior with mocked network calls.
- `tests/test_sync_from_hermes.py`: merge planning, backup, conflict, and idempotence.
- `tests/test_cli.py`: default-backend regression coverage.
- `pyproject.toml`, `uv.lock`: dashboard dependencies.
- `README.md`, `SKILL.md`, `CHANGELOG.md`, `docs/operator-runbook.md`: canonical usage, migration, and security boundaries.

### Task 1: Establish SQLite as the canonical default and fix parser discovery

**Files:**
- Modify: `skills-unified/02-content-extraction/douyin-monitor/tests/test_cli.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/tests/test_douyin_client.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/scripts/cli.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/scripts/douyin_client.py`

- [ ] **Step 1: Write a failing test for the CLI default backend**

Add a parser assertion that `build_parser().parse_args(["blogger", "list"]).backend == "sqlite"`, plus an explicit compatibility assertion for `--backend json`.

- [ ] **Step 2: Run the focused test and verify it fails**

Run: `cd skills-unified/02-content-extraction/douyin-monitor && ./.venv/bin/python -m pytest tests/test_cli.py -k default_backend -v`

Expected: FAIL because the current default is `json`.

- [ ] **Step 3: Change only the parser default and help contract**

Set `default="sqlite"` and describe JSON as the compatibility backend. Do not remove any JSON code path.

- [ ] **Step 4: Write parser-discovery tests**

Patch `Path.home()` and environment variables to prove this order:

```python
DOUYIN_PARSER_DIR
~/.hermes/skills/media/douyin-parser
~/.hermes/skills/openclaw-imports/douyin-parser
```

The resolver must reject non-existent directories with a `MonitorError` that lists checked paths without secrets.

- [ ] **Step 5: Implement a focused resolver**

Add `_resolve_douyin_parser_dir()` to `scripts/douyin_client.py` and use it from `resolve_blogger_from_video()`. Invoke `uv run video-parser ...` with that directory as `cwd`; do not hard-code only one installation layout.

- [ ] **Step 6: Run focused and full core tests**

Run: `./.venv/bin/python -m pytest tests/test_cli.py tests/test_douyin_client.py -q`

Expected: PASS.

- [ ] **Step 7: Commit the storage and resolver contract**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/scripts/cli.py \
  skills-unified/02-content-extraction/douyin-monitor/scripts/douyin_client.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_cli.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_douyin_client.py
git commit -m "fix: unify douyin monitor storage and parser discovery"
```

### Task 2: Add the injected dashboard database boundary

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/scripts/dashboard_db.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_db.py`

- [ ] **Step 1: Write failing tests for schema and time boundaries**

Use `tmp_path / "monitor.db"` and create the existing `SQLiteStore` schema. Assert that `DashboardDatabase.ensure_schema()` creates `video_processing`, enables foreign keys, and converts `2026-07-26` into Asia/Shanghai start/end timestamps.

- [ ] **Step 2: Run the test and verify import failure**

Run: `./.venv/bin/python -m pytest tests/test_dashboard_db.py -v`

Expected: FAIL because `scripts.dashboard_db` does not exist.

- [ ] **Step 3: Implement the database boundary**

Provide:

```python
class DashboardDatabase:
    def __init__(self, path: Path): ...
    def connect(self) -> sqlite3.Connection: ...
    def ensure_schema(self) -> None: ...
    def day_bounds(self, date_str: str) -> tuple[int, int]: ...
```

Use `zoneinfo.ZoneInfo("Asia/Shanghai")`, parameterized SQL, `PRAGMA foreign_keys=ON`, and explicit connections. No import-time live database mutation.

- [ ] **Step 4: Add read/query helper tests and implementation**

Cover blogger list/detail, video pagination with a hard maximum of 500, stats, and tags decoded from JSON. Invalid dates and malformed tags must return controlled defaults/errors rather than raw exceptions.

- [ ] **Step 5: Run the focused tests**

Run: `./.venv/bin/python -m pytest tests/test_dashboard_db.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/scripts/dashboard_db.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_db.py
git commit -m "feat: add douyin dashboard database boundary"
```

### Task 3: Port the management API with safe HTTP semantics

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/web/__init__.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/web/server.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_api.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_sqlite_store.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/scripts/sqlite_store.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/pyproject.toml`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/uv.lock`

- [ ] **Step 1: Add dependencies**

Add `fastapi>=0.115.0`, `uvicorn[standard]>=0.30.0`, and `httpx>=0.27.0`. Run `uv lock` from the skill directory.

- [ ] **Step 2: Write failing app-factory and read-route tests**

Construct `create_app(db_path=tmp_db, project_root=tmp_path)` and assert `/api/health`, `/api/bloggers`, `/api/blogger/{id}`, `/api/videos`, and `/api/stats` return deterministic JSON. Assert the app has no wildcard CORS headers.

- [ ] **Step 3: Implement the app factory and read routes**

`create_app()` must initialize `DashboardDatabase` in a lifespan handler and attach it to `app.state`. Route handlers obtain it from `Request.app.state`; they must never resolve the live repository database during tests.

- [ ] **Step 4: Write failing mutation-route tests**

Cover `POST /api/blogger`, `PUT /api/blogger/{id}`, and `DELETE /api/blogger/{id}` with a fake resolver. Confirm duplicate aliases return HTTP 409, unknown bloggers return 404, malformed input returns 422, and delete cascades related videos.

- [ ] **Step 5: Add and test the missing SQLite update primitive**

Add `SQLiteStore.blogger_update(blogger_id, *, alias=None, tags=None, enabled=None)`. It must fetch the current row, preserve unspecified fields, reject a duplicate alias, store tags as normalized JSON, update `updated_at`, and return the updated `BloggerRecord`. Test full and partial updates plus missing-blogger and duplicate-alias failures in `tests/test_sqlite_store.py`.

- [ ] **Step 6: Implement mutations using repository/store methods**

Reuse `SQLiteStore.blogger_add`, `blogger_update`, and `blogger_remove` for writes. Inject the `DouyinClient` factory into `create_app()` so tests do not access Douyin. Keep tags as arrays at the HTTP boundary and JSON only inside SQLite.

- [ ] **Step 7: Add startup behavior**

`main()` accepts `--port`, `--no-open`, and `--db`. It must call Uvicorn with host exactly `127.0.0.1`; do not expose a host override in this iteration.

- [ ] **Step 8: Run tests**

Run: `uv run pytest tests/test_sqlite_store.py tests/test_dashboard_db.py tests/test_dashboard_api.py -q`

Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/web \
  skills-unified/02-content-extraction/douyin-monitor/scripts/dashboard_db.py \
  skills-unified/02-content-extraction/douyin-monitor/scripts/sqlite_store.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_sqlite_store.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_api.py \
  skills-unified/02-content-extraction/douyin-monitor/pyproject.toml \
  skills-unified/02-content-extraction/douyin-monitor/uv.lock
git commit -m "feat: add local douyin management API"
```

### Task 4: Add safe scan orchestration

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/scripts/scan_service.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_scan_service.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/web/server.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_api.py`

- [ ] **Step 1: Write failing subprocess-command tests**

Assert one-shot and per-blogger scans invoke `sys.executable scripts/main.py --backend sqlite monitor range ...`, capture stdout to completion, use a finite timeout, and never pipe through `head`/`tail`.

- [ ] **Step 2: Implement `ScanService`**

Provide a lock-protected service with `start_all(days)`, `start_blogger(blogger_id, days)`, `status()`, and internal `_run()` methods. A start call must return immediately, reject concurrent scans with a stable `already_running` status, and retain the last result/error.

- [ ] **Step 3: Write and implement route tests**

Add `POST /api/scan`, `GET /api/scan/status`, and `POST /api/blogger/{id}/sync`. Confirm `GET /api/scan` is 405 so a page view cannot trigger work.

- [ ] **Step 4: Run focused tests**

Run: `uv run pytest tests/test_scan_service.py tests/test_dashboard_api.py -q`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/scripts/scan_service.py \
  skills-unified/02-content-extraction/douyin-monitor/web/server.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_scan_service.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_api.py
git commit -m "feat: add controlled douyin scan operations"
```

### Task 5: Port video preview and opt-in INVESTRAG processing

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/scripts/video_proxy.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/scripts/investrag_service.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_video_proxy.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_investrag_service.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/web/server.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_api.py`

- [ ] **Step 1: Write failing video-preview tests**

Mock all Requests calls. Assert successful URL extraction, TTL cache reuse, unavailable-video errors, request timeout, and that cookie/header values never appear in returned errors or logs.

- [ ] **Step 2: Implement `VideoProxy`**

Use a bounded in-memory cache, configurable timeout, and the existing cookie loader. Return typed result dictionaries and stream chunks with upstream connections closed in `finally`.

- [ ] **Step 3: Write failing INVESTRAG configuration tests**

With no `DOUYIN_MONITOR_INVESTRAG_DIR`, processing must return `integration_disabled` and write nothing. With an injected temporary output directory and fake transcriber, queue one video, create one deterministic Markdown source, and mark it processed.

- [ ] **Step 4: Implement `InvestragService`**

Require an explicit output directory. Inject the transcriber command/runner, use `sys.executable` or an explicit parser executable, record queued/processing/completed/failed states in `video_processing`, and preserve errors without swallowing them.

- [ ] **Step 5: Add HTTP routes with safe methods**

Add `GET /api/video_preview/{video_id}`, `GET /api/video_stream/{video_id}`, `GET /api/process_status` with optional `video_id` query parameter, `GET /api/process_status/{video_id}`, and `POST /api/process/{video_id}`. Confirm `GET /api/process/{video_id}` returns 405.

- [ ] **Step 6: Run focused tests**

Run: `uv run pytest tests/test_video_proxy.py tests/test_investrag_service.py tests/test_dashboard_api.py -q`

Expected: PASS with no network access.

- [ ] **Step 7: Commit**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/scripts/video_proxy.py \
  skills-unified/02-content-extraction/douyin-monitor/scripts/investrag_service.py \
  skills-unified/02-content-extraction/douyin-monitor/web/server.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_video_proxy.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_investrag_service.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_api.py
git commit -m "feat: add douyin preview and optional investrag processing"
```

### Task 6: Port and adapt the browser management interface

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/web/static/index.html`
- Create: `skills-unified/02-content-extraction/douyin-monitor/web/static/css/styles.css`
- Create: `skills-unified/02-content-extraction/douyin-monitor/web/static/js/app.js`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/web/server.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_static.py`

- [ ] **Step 1: Write failing static-surface tests**

Assert `/` serves HTML and the HTML references local CSS/JS only. Assert the JavaScript uses `POST` for scan/process, renders blogger/video values via DOM text APIs rather than raw `innerHTML`, and contains no absolute `/Users/...` path.

- [ ] **Step 2: Port the Hermes assets as a reviewed baseline**

Copy only the three functional assets from `web/static/`. Exclude all nested `CLAUDE.md` files. Immediately adapt endpoint methods and payload formats to Tasks 3–5.

- [ ] **Step 3: Harden rendering and errors**

Use `textContent`/element creation for API-sourced alias, title, tags, and error strings. Add loading, empty, and error states. Keep browser requests same-origin.

- [ ] **Step 4: Verify management workflows**

Cover list/add/edit/enable/disable/delete blogger, date/tag filtering, page navigation, one/all sync, video preview, and optional process status. Destructive deletion must require an explicit browser confirmation.

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_dashboard_static.py tests/test_dashboard_api.py -q`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/web/static \
  skills-unified/02-content-extraction/douyin-monitor/web/server.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_dashboard_static.py
git commit -m "feat: add douyin monitor management interface"
```

### Task 7: Build and run the backup-first Hermes data merge

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/scripts/sync_from_hermes.py`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_sync_from_hermes.py`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/.gitignore`

- [ ] **Step 1: Write failing plan-mode tests**

Create source/destination temporary databases with shared, source-only, destination-only, unique-alias-owned, orphan-owned, and conflicting rows. Assert the default command reports counts and changes neither file.

- [ ] **Step 2: Write failing apply and idempotence tests**

Assert `--apply` creates a consistent `.backup-<timestamp>.db`, inserts source-only bloggers/state and videos owned by an exact blogger ID or unique exact alias, preserves destination conflicts, reports empty/unknown/orphan/ambiguous owners without guessing, copies processed metadata for inserted videos, and a second run plans zero resolvable insertions.

- [ ] **Step 3: Implement merge planning and application**

Use SQLite transactions and the SQLite backup API. Validate both schemas before mutation. Resolve video owners first by exact blogger ID and then by a unique exact alias; do not use fuzzy matching. Use `INSERT ... ON CONFLICT DO NOTHING`; collect conflicts by comparing normalized row dictionaries. Never attach or read `cookie.json`.

- [ ] **Step 4: Ignore backup/runtime products**

Add `user-data/*.backup-*.db`, `user-data/*.db-wal`, `user-data/*.db-shm`, reports, cookies, logs, and lock files to `.gitignore` without weakening tracked-source coverage.

- [ ] **Step 5: Run focused tests**

Run: `./.venv/bin/python -m pytest tests/test_sync_from_hermes.py -q`

Expected: PASS.

- [ ] **Step 6: Run a real dry run and inspect the plan**

Run:

```bash
./.venv/bin/python scripts/sync_from_hermes.py \
  --source /Users/yanggenxing/.hermes/skills/media/douyin-monitor/user-data/monitor.db \
  --destination user-data/monitor.db
```

Expected before apply: three source-only bloggers, a non-negative resolvable source-only video count, explicit conflict counts for unresolved legacy ownership, and zero destination writes.

- [ ] **Step 7: Apply once, then verify idempotence**

Run the same command with `--apply`, then run it again without `--apply`.

Expected: a backup path is reported; the second plan reports zero resolvable pending inserts. Verify destination blogger count is 21, shared destination values were preserved, and unresolved legacy videos remain explicitly reported rather than guessed.

- [ ] **Step 8: Commit source and tests only**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/scripts/sync_from_hermes.py \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_sync_from_hermes.py \
  skills-unified/02-content-extraction/douyin-monitor/.gitignore
git commit -m "feat: add safe Hermes douyin data synchronization"
```

Do not stage `user-data/monitor.db` or its backup.

### Task 8: Document and package the canonical skill

**Files:**
- Create: `skills-unified/02-content-extraction/douyin-monitor/scripts/start_dashboard.command`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/README.md`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/SKILL.md`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/CHANGELOG.md`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/docs/operator-runbook.md`
- Modify: `skills-unified/02-content-extraction/douyin-monitor/.env.example`
- Create: `skills-unified/02-content-extraction/douyin-monitor/tests/test_start_dashboard.py`

- [ ] **Step 1: Write a failing launcher test**

Assert the launcher resolves its own directory, uses `uv run python web/server.py`, binds only through the server's fixed loopback configuration, and does not embed user-specific absolute paths.

- [ ] **Step 2: Add the launcher**

The launcher must `cd` to the skill directory, verify `uv` is available, and `exec uv run python web/server.py "$@"`. Do not start it with `nohup` or hide logs.

- [ ] **Step 3: Mark the launcher executable**

Run: `chmod +x scripts/start_dashboard.command`

Verify: `test -x scripts/start_dashboard.command`

Expected: exit code 0, and Git records mode `100755`.

- [ ] **Step 4: Update user-facing documentation**

Document:

- SQLite as the default and `--backend json` as compatibility mode.
- `uv run python web/server.py` and the launcher.
- Loopback-only access and the mutation API semantics.
- `DOUYIN_PARSER_DIR` and optional `DOUYIN_MONITOR_INVESTRAG_DIR`.
- Dry-run/apply data merge commands and backup behavior.
- Explicit exclusions: cookies, runtime metadata, bulk Hermes references, notification and historical Signal workflows.

- [ ] **Step 5: Keep SKILL.md concise**

Update the version and core workflow without copying any Hermes `references/` file. Restate only these reviewed durable rules in repository-owned documentation: stdout must remain JSON, large results go to files, WAF failures are reported, and parser paths are discovered.

- [ ] **Step 6: Run docs and launcher tests**

Run: `uv run pytest tests/test_start_dashboard.py -q`

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add skills-unified/02-content-extraction/douyin-monitor/scripts/start_dashboard.command \
  skills-unified/02-content-extraction/douyin-monitor/README.md \
  skills-unified/02-content-extraction/douyin-monitor/SKILL.md \
  skills-unified/02-content-extraction/douyin-monitor/CHANGELOG.md \
  skills-unified/02-content-extraction/douyin-monitor/docs/operator-runbook.md \
  skills-unified/02-content-extraction/douyin-monitor/.env.example \
  skills-unified/02-content-extraction/douyin-monitor/tests/test_start_dashboard.py
git commit -m "docs: establish canonical douyin monitor management workflow"
```

### Task 9: Full verification and local management handoff

**Files:**
- Modify only if failures reveal scoped defects in files from Tasks 1–8.

- [ ] **Step 1: Run all tests**

Run: `cd skills-unified/02-content-extraction/douyin-monitor && uv run pytest tests -q`

Expected: all tests pass; the real-network integration test remains explicitly skipped unless its opt-in environment variable is set.

- [ ] **Step 2: Compile Python sources**

Run: `uv run python -m compileall -q scripts web tests douyin_monitor.py`

Expected: exit code 0.

- [ ] **Step 3: Check the working diff**

Run: `git diff --check -- skills-unified/02-content-extraction/douyin-monitor docs/superpowers`

Expected: no whitespace errors.

- [ ] **Step 4: Run a scoped secret scan**

Run a filename/content scan over newly tracked douyin-monitor files for literal `sessionid=`, bearer tokens, and assigned API keys. Expected: no secret values. Documentation may contain environment-variable names and redacted examples only.

- [ ] **Step 5: Start and smoke-test the dashboard**

Run the launcher on a free local port with `--no-open`, then request `/api/health`, `/api/bloggers`, and `/`.

Expected: health is OK, the merged database reports 21 bloggers, and HTML loads local CSS/JS successfully.

- [ ] **Step 6: Review repository status**

Confirm only the scoped files and pre-existing unrelated user changes remain. Do not stage generated reports, databases, backups, or other users' work.

- [ ] **Step 7: Final verification commit if needed**

If verification required scoped fixes, commit only those files with `fix: harden douyin monitor management integration`. Otherwise create no empty commit.
