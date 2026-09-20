# Changelog

All notable changes to `douyin-monitor` are documented in this file.

## 2026-09-20

### argus-signature-browser-fallback

抖音自 2026-09-20 起对 `/aweme/v1/web/aweme/post/` 启用 Argus 请求签名校验，纯 `requests`
取数全天 100% 失败（表现为 `auth_invalid`，实际是 `Blocked by ArgusSecurityPlugin`）。
本轮完成根因定位与取数层修复。

**根因（逐项剥离实测，同一 Cookie）**

- 缺 `uifid` → 403 `Uifid Not Found`；缺 `x-secsdk-web-signature` → 403 `Signature Not Found`；
  缺 `a_bogus` / `msToken` / `webid` / `timestamp` / `fp` → 403 `Sign Invalid`；全参数齐备 → 200。
- 即 **Cookie 依然有效**（同 Cookie 下 `/user/profile/other/` 正常 200），失效的只是请求层签名。
- `a_bogus` 由 `webmssdk` 在浏览器内结合整条 query string、时间戳与设备指纹生成；页面暴露的
  `window.byted_acrawler.frontierSign` 只产出旧的 `X-Bogus`，不满足该端点。UA 与签名无关
  （Chrome/120·138·152 三档均返回 21 条）。

**修复**

- 新增 `scripts/douyin_browser.py`：`BskBrowserChannel` 通过 `bsk` 驱动**用户已登录的 Chrome**
  打开博主主页，从网络缓冲中取出页面自身发出的已签名 `aweme/post` URL，再由纯 HTTP 侧原样回放。
  签名算法变更时无需改代码。
- `scripts/douyin_client.py`：新增 `fetch_mode`（`http` / `browser` / `auto`，默认 `auto`）。
  `auto` 先试 HTTP，命中 Argus 拦截后本 run 内自动切浏览器通道（`_http_blocked` 粘滞，避免重复无效请求）；
  回放与解析与 HTTP 路径共用 `_parse_aweme_items()`。
- `scripts/config.py`：新增 `fetch_mode`（`config.json` 的 `fetch_mode` 或 `DOUYIN_FETCH_MODE`）
  与 `bsk_bin`（`DOUYIN_BSK_BIN`）配置项；`cli.py` 与 `web/server.py` 透传，CLI 用 `atexit` 回收 bsk 会话。

**过程中修正的三个实现缺陷（均已实测）**

- **子进程管道死锁**：原用 `capture_output=True` 采集 bsk 输出，`navigate` 超时后 bsk 派生的孙进程
  仍持有管道，`communicate()` 永久阻塞导致 timeout 失效（实测卡死 8 分钟）。改为输出重定向到临时文件。
- **缓冲窗口竞态**：主页在 `aweme/post` 之后仍持续加载大量图片/JS，用「最近 200 条」读取会把签名请求
  挤出窗口。改为导航前取基线游标、导航后用 `--since` 增量读取；并实测该请求在 `domcontentloaded`
  后约 10~12s 才发出，首屏等待窗口设为 20s，另加有限次重试（每轮先跳 `about:blank` 丢弃 SPA 内存态）。
- **URL 截断**：`bsk network` 默认 `--max-text-chars 1000`，而签名 URL 约 1800 字符，截断即签名失效。
  显式提高到扩展上限 4096，并跳过 `truncated` 条目。

**另外两个非签名原因的真实陷阱**

- **必须带 `Referer`**：同一签名 URL 不带 Referer 回放时，抖音返回 200、`status_code=0` 但无 `aweme_list`
  （对照：带 Referer 21 条，不带 0 条）。`_replay()` 现按 `sec_user_id` 自动构造 Referer。
- **必须破缓存**：抖音 PC 端会缓存主页信息流，重复导航到同一 URL 不再发起 `aweme/post`
  （实测第二次导航 12s 内 0 条，加 `?_ts=<ts>` 后立即出现 2 条 200）。

**验证**

- 新增 `tests/test_douyin_browser.py`（25 例，全部离线桩化）：`bsk` 解析与环境、可用性判定、
  捕获过滤/去重/截断跳过/重试上限、`--since` 与 `--max-text-chars` 参数、`_navigate` 破缓存、
  以及 client 的 `http`/`auto`/`browser` 三种模式、粘滞切换、Referer、`browser_unavailable` 分支。
- 真实端到端（`monitor latest --blogger 掘金投研 --blogger 廖小爱 --dry-run`）：2/2 成功，取回 3 条新视频
  含真实 `create_time`，耗时 47s（约 23s/博主）。
- 全量测试 198 通过；仅剩两个既有失败（`test_cli_initial_sync_new_blogger_window_and_save`
  日期硬编码过期、`test_user_docs_enforce_their_individual_contracts` 期望 `version: 3.0.0` 而文档为 3.1.0），
  均与本次改动无关。

**运行前提**：Chrome 需保持打开并连接 browser-skill 扩展，且 `bsk` 守护进程可用；
否则 `auto` 模式回落到纯 HTTP 并如实报错（`browser_unavailable`），不会静默失败。

## 2026-09-18

### digest-freshness-and-timestamp

- **修复综述「不再重新生成」**：`web/server.py` 的 `summary_tasks` 原先把已完成的 future 永久驻留内存，导致同一 `(kind, hours, blogger_id, tag)` 的请求此后一直返回首次结果（面板上表现为综述永远停在几天前）。现在任务记录为 `(recorded_at, future)`，并新增 `take_fresh_task()`：完成结果只在 `SUMMARY_TASK_TTL_SECONDS = 300` 秒内复用，超时即丢弃并重新构建；失败的 future 立即丢弃以便重试。
- `scripts/content_summary.py` 新增磁盘缓存时效 `_DIGEST_TTL_HOURS = 6.0`：`_read_digest()` 在 `generated_at` 距今超过 6 小时时视为未命中，重新生成；新增 `_digest_age_hours()` 解析时间戳（容错缺省时区与非法值）。
- `POST /api/content-summary/refresh` 现在会清除旧的内存任务条目并把 `force=True` 生成的新 digest / AI 综述写回 `summary_tasks`，刷新后立刻生效。
- 综述卡片时间显示改为**完整日期时间**：`生成于 2026-09-18 11:38`，超过 1 小时追加 `· N 小时前` / `· N 天前`（`web/static/js/app.js` 新增 `formatDigestTime()`，投资综述与 AI 技术综述共用）。
- 新增测试：`test_build_digest_regenerates_once_cache_expires`、`test_digest_age_hours_rejects_unusable_timestamps`、`test_summary_task_slot_drops_results_past_ttl`。

### summary-proxy-and-refresh-recovery

- **修复「刷新分析 → 分析功能不可用（502）」**：当 dashboard 从导出了 `HTTP_PROXY`/`HTTPS_PROXY` 的 shell（如托管 Agent 终端）启动时，服务会继承该代理；代理指向的 broker 端口随会话失效后，所有 LLM 分析请求报 `ProxyError: Unable to connect to proxy`，`build()` 全部降级（`llm=0, degraded=total`）→ `POST /api/content-summary/refresh` 返回 502 `summary_unavailable`「分析服务不可用，已保留本地截取结果。」
- `scripts/content_summary.py`：`DashScopeSummaryClient` 对**回环 endpoint**（`127.0.0.1` / `localhost` / `::1` / `0.0.0.0`）自动改用 `trust_env=False` 的 Session——本地 LLM 网关不再走环境代理；公网 endpoint 仍沿用环境代理；显式注入的 `session` 优先。新增 `_is_loopback_endpoint()`。
- `scripts/start_dashboard.command`：启动前 `unset` 六个代理变量与 `PYTHONPATH`/`PYTHONSTARTUP`，避免继承启动 shell 的代理与注入的 `sitecustomize` shim。
- 另修复同源的第二个故障：托管 shell 注入的 `PYTHONPATH` 会把 `sitecustomize.py`（批量删除守卫）带进服务进程，摘要缓存清理 `_prune_digests()` 触发 `SystemExit` → `GET /api/content-summary/digest` 返回 500。清除 `PYTHONPATH` 后恢复。
- 新增测试 `test_summary_client_ignores_env_proxy_for_a_loopback_gateway`。

### static-asset-revalidation

- 修复「前端改了但页面仍旧样式」：`/static/*` 与 `/` 原先只带 ETag/Last-Modified、没有新鲜度信息，浏览器可启发式缓存旧副本（表现为综述时间仍显示 `生成于 14:24` 而非 `生成于 2026-09-18 14:24`）。
- 新增 `RevalidatingStaticFiles`（`web/server.py`，覆盖 `file_response` 注入 `Cache-Control: no-cache`），`/` 返回的 index.html 加同样响应头：保留 304 条件请求快速路径，同时保证刷新页面必定运行当前构建。
- `test_root_serves_packaged_html_and_only_local_assets` 增加三个入口的 `Cache-Control: no-cache` 断言。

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
