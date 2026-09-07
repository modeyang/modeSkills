# Changelog

All notable changes to `douyin-monitor` are documented in this file.

## 2026-08-23

### extract-fail-retry-limit

- 新增**提取失败重试上限**机制：同一视频作品提取失败达到 **3 次**（`DEFAULT_MAX_EXTRACT_FAIL=3`，定义于 `scripts/sqlite_store.py`）后停止解析，不再进入重试队列，节省 token。
- `videos` 表新增 `extract_fail_count` 字段（SQLite 迁移自动 ALTER 补列）：`error`/`partial_success` 提取失败计数 +1（partial_success 虽解析成功但转写失败且未产出 transcript，同样消耗 token 计入失败）；`success`/`skipped` 重置为 0。
- `unprocessed_videos()` 新增 `max_fail_count` 参数（默认 3）：失败计数达到上限的视频被排除在提取队列之外；达到上限时该视频被标记 processed（放弃）并在结果中标注 `stopped: true`。
- `reconcile_processed()` 行为修正：仅当磁盘 metadata 为**成功**提取（parse=success 且 transcribe≠error）时才标记 processed；失败尝试不再被误标为已处理，保证失败计数机制生效（to_unmark 仍按磁盘 metadata 存在性判断，避免已放弃的失败 backlog 被重新拉回队列）。
- 新增 `video_init_extract_fail_counts()`：迁移期回填——磁盘上已有失败 metadata 的未处理视频失败计数记为 ≥1，使历史失败计入重试上限。
- Web 端两处提取端点（`POST /api/video/{id}/extract`、`POST /api/extract`）与 CLI 共享 `_apply_extract_outcome()`，失败计数/停止逻辑全局一致。
- 显式指定 `--video <id>` 重试不受队列过滤限制（用户主动操作可越过上限），但失败计数照常累计。

### new-blogger-initial-sync-30d

- `blogger add` 与 `blogger parse-ref --add` 新增 `--sync-days` 参数（默认 **30**，`0` 表示不自动同步）：添加新博主成功后，自动对该博主同步最近 N 天作品并入库（SQLite 后端 upsert 到 videos 表），窗口为 `[今天-(N-1)天, 明天)` 含今天。
- Web 端 `POST /api/blogger` 的 `sync_days` 默认值从 `3` 调整为 `30`，与 CLI 默认行为一致；前端 `web/static/index.html` 添加博主表单的"同步天数"输入默认值同步改为 `30`（先前仅改了后端 Pydantic 模型导致前端遗漏，16:11 补回）。
- 初始同步失败不阻塞添加：`initial_sync` 字段附带 `error` 信息与 `synced_videos=0`。
- 说明：`blogger import`（批量导入）不触发初始同步，保持原有行为。

## 2026-08-20

### invest-tag-extract-filter

- `monitor extract --all` 现在按博主标签过滤：仅提取**投资/财经相关标签**博主的未处理视频；博主 tags 全部命中非投资标签集合（`ai`/`agent`/`ai理论`/`ai应用`/`深度研究`/`人工智能`/`ai科普`）则跳过提取（仅同步不提取）。
- 同步（`monitor latest --all`）行为不变：仍覆盖全部启用博主（含 AI/技术类标签博主）。
- 说明：该过滤在 `_handle_extract` 的 `--all` 分支内实现，`--video`/`--blogger <alias>` 显式指定时不过滤。

### three-day-freshness-window

- `monitor extract --all` 只处理**3 天内发布**（`create_time >= now - 3*86400`）的未处理视频；超过 3 天的历史作品不再解析入库，历史 backlog 自然跳过。
- 与标签过滤叠加，均在 `_handle_extract` 的 `--all` 分支内实现。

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
