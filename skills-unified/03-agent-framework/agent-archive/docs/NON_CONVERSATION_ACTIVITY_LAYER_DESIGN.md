# 非对话活动层（Non-Conversation Activity Layer）设计文档

> 状态：仅设计，未实施（对应任务部分 B）。所有路径、命令可用性与体量基线均在 2026-12-24 本机只读实测核实，未验证项已显式标注。

## 1. 背景与目标

当前 `agent-archive` 仅归档对话层（`memhub_evidence` + `native`）。每日真实工作产出中，还有四类关键活动不在对话里，或在对话中被淹没：

1. **git 提交**：实际落仓的代码与知识变更（commit hash、作者、时间、提交标题、变更统计）。
2. **改动的文件**：工作树已提交变更的文件清单 + 可选的未提交脏文件快照（仅路径与状态/增删行数，不复制大文件内容）。
3. **Orca Item**：任务/需求生命周期状态、状态流转事件、关联 PR/文件引用。
4. **自动化运行记录**：Orca automations 与外部调度器的当日运行状态、触发时间、耗时/错误摘要。

目标：以**只读、幂等、可脱敏、可校验、可被 `qmd` 关键词检索**的 Markdown 落入现有按日归档目录 `~/.agent-dailogues/YYYY-MM-DD/`，补齐「聊了什么」之外的「做了什么、跑了什么、改了什么」。

---

## 2. 四类数据源与核实状态

| 类别 | 数据源 / 只读读取方式 | 核实状态 | 实测基线（2026-12-23 / Asia/Shanghai） |
| --- | --- | --- | --- |
| **git 提交** | `git -C <repo> log --all --no-merges`（或含 merge 标记）`--since=<start_utc> --until=<end_utc>`，按 `commit hash` 去重；worktree 共享同一 `git-common-dir` 时只扫一次。 | **已核实可用** | `INVESTRAG` 18 commits、`modeSkills` 4 commits、5 个业务 worktree 共 8 commits（合计去重 30 commits）。 |
| **改动的文件** | 与 commit 同源：`git -C <repo> show --numstat --name-status`（按日汇总路径、增删行、状态）；未提交脏状态可选 `git -C <repo> status --porcelain=v1 -uall`（仅当 `date == today` 或运行日快照标记为 `snapshot_at`）。 | **已核实可用**（提交级）；未提交脏快照仅能代表运行瞬间，**不能回溯历史某日**。 | 同上 30 commits 涉及的文件级变更统计；历史补跑时应明确标 `uncommitted_snapshot: not_historical`。 |
| **Orca Item** | **纠偏**：`orca bot item list --all` 在当前本机 CLI **不存在**（返回 `ok: false`）。真实只读数据源：`~/Library/Application Support/orca/bot-items.sqlite`（`mode=ro` + `PRAGMA query_only=ON`），读 `items`、`item_events`、`item_links` 三张表（必要时关联 `~/.orca/bots/*/bot.json` 映射 `owner_bot_id -> bot_name`）。 | **已核实可用**（SQLite 只读）；CLI 子命令**不可用**。 | 总库 260 items / 2,464 events / 176 links；2026-12-23：`items_touched = 11`、`item_events = 60`。 |
| **自动化运行记录** | (1) `orca automations list --json`（配置） + `orca automations runs --limit 100 --cursor <c> --json`（分页拉历史，按 `createdAt`/`startedAt`/`scheduledFor` 落入窗口）。<br>(2) 外部调度器 `~/.pi/agent/state/scheduler/tasks.json`（只读配置）。<br>(3) 辅助：`~/Library/Application Support/orca/bot-memory-history/*.json`（`at`/`by`/`change`/`id`/`undoable`）与 `~/.orca/bots/*/memory/`。 | (1) **已核实可用**（CLI JSON）。<br>(2) 配置可读（43 个任务），**历史运行日志存储位置与格式未核实**。<br>(3) `bot-memory-history` 结构已核实可读（6 文件 / 88.4 KB）；`~/.orca/bots/*/memory/` 目录存在（31 文件 / 123.6 KB，无 `2026-12-23` 命名文件）。 | Orca automations 共 24 项配置；`runs` 首页 100 条且 `nextCursor` 存在，2026-12-23 当日 **22 次运行**。 |

---

## 3. 候选仓库与目录清单（不做全盘扫描）

**严禁全盘扫描**，采用显式配置白名单（如 `--activity-config` 或 `~/.config/agent-archive/activity-sources.json`）。以下为本机已核实的候选清单与活跃度：

### 3.1 第一梯队（建议默认纳入，高频活跃）
- `~/INVESTRAG`（7 天 102 commits；2026-12-23 18 commits；注意：含持仓/账户相关研究与私有记录，须严格走脱敏与隐私规则，见 §5）
- `~/opensrc/modeSkills`（7 天 5 commits；2026-12-23 4 commits；`~/orca/workspaces/modeSkills/*` 3 个 worktree 与之共享同一 git-common-dir，须按 `git rev-parse --git-common-dir` 去重）
- `~/orca/workspaces/<project>/<worktree>` 下的**显式登记项目**（实测 2026-12-23 有提交的 4 个非 modeSkills 仓库：`agent_tech` 1 commit、`business-realtime` 2 commits、`business-test-platform` 3 commits、`mgtv-data-public-api` 2 commits；其他 0 commit 项目在按需加入时再配置）

### 3.2 第二梯队（可选纳入，低频）
- `~/opensrc/` 下其余 30 个仓库：实测 2026-12-23 及近 7 天均为 **0 commits**，无需默认逐日全扫；可仅在白名单配置中按需加入（如 `invest-mono`、`memhub-triage`、`panwatch`、`personal-workbench`、`wealth-workbench`）。

### 3.3 Orca 状态目录（固定只读）
- `~/Library/Application Support/orca/bot-items.sqlite`（2.4 MB，仅 SQLite `mode=ro` + `query_only=ON`）
- `~/.orca/bots/*/bot.json`（仅读 `id`、`name`）
- `~/Library/Application Support/orca/bot-memory-history/*.json`（88.4 KB，可选）
- `orca automations runs --json`（只读 CLI，只按日期分页到早于窗口起点即停止）

---

## 4. 输出字段与现有归档对接方式

### 4.1 层级决策：新增独立 `activity` layer（不混入 `native`）

对比两种对接方式：

| 方案 | 优点 | 缺点 |
| --- | --- | --- |
| **推荐：新增 `coverage.layers.activity`**，目录 `<date>/activity_<source>_<hash>/` | 语义清晰，对话统计（`summary.records` / `summary.sessions`）不被 commit/automation 污染；checksums、atomic swap、redaction、manifest 全部复用现有 `ArchiveWriter`；`index.md` 独立小节清晰可读。 | 需给 `ArchiveWriter`、`index_markdown`、`manifest.json` 升小版本（如 `1.2.0`），并确保旧读取器忽略未知 layer 字段。 |
| 备选：塞进 `coverage.layers.native` | 零 schema 变更。 | 会把非对话事件计入 `total_conversations` 和对话条数，混淆复盘指标（如 `daily-archive-retro-guard-verified`），且 `native` 的 `conversation_id`/`role` 语义别扭。 |

### 4.2 建议的四类 Markdown 文件与字段

每类输出一个按日聚合的 Markdown 文件（而非每条 commit/run 建一个碎文件，避免文件数爆炸、也便于 `qmd` 整段检索）：

1. `activity_git_commits.md`（frontmatter：`layer: "activity"`, `source: "activity_git_commits"`, `date`, `repos_scanned`, `repos_with_commits`, `commit_count`, `redacted_derivative: true`）
   - 字段：`repo`, `git_common_dir_id`（sha256 前 12 位去重键）, `commit_hash`, `short_hash`, `author_time`（UTC + local）, `is_merge`, `subject`, `files_changed`, `insertions`, `deletions`, `changed_paths`（截断阈值如单 commit >100 文件只列前 100 + 省略计数）。
2. `activity_changed_files.md`
   - 字段：按仓库聚合当日改动文件去重表：`repo`, `path`, `status`（A/M/D/R）, `touch_count`, `insertions`, `deletions`, `commits`（short hash 列表）。
   - 若显式启用 `--include-dirty-snapshot` 且运行日等于目标日，附加独立 `## Dirty Snapshot (captured_at)` 小节，绝不与历史提交混排。
3. `activity_orca_items.md`
   - 字段：`item_number`, `uid`, `owner_bot`（映射不到写 `null`）, `status`, `title`, `created_at`, `updated_at`, `closed_at`, `links`（`kind`, `ref`）, `day_events`（当日 `item_events`：`created_at`, `kind`, `actor`, `action`, 脱敏后的 `data` 摘要）。
4. `activity_automations.md`
   - 字段：`source`（`orca_automations`；未来可扩 `pi_scheduler`）, `automation_id`, `automation_name`, `run_id`, `run_number`, `status`, `trigger`, `scheduled_for`, `started_at`, `dispatched_at`, `error`（脱敏且限长）, `chat_session_id`（便于反查对话层 `orca_session_id`）, `workspace_display_name`, `usage`（token/耗时等数值字段，若存在）。
   - **重要**：明确不导出 `automation.prompt`、`outputSnapshot` 全文或仅做限长脱敏摘要（默认不存 `prompt`，避免与对话层重复及泄露）。

### 4.3 Manifest 与 `index.md` 对接

- `manifest.json` 保持向后兼容：`summary.records` / `summary.sessions` 仍仅统计对话层；新增 `summary.activity`（按 source 计数：`commits`, `changed_files`, `items_touched`, `item_events`, `automation_runs`）与 `coverage.layers.activity.sources`。
- `files[]` 沿用统一结构（`path`, `source`, `layer: "activity"`, `checksum`），自动纳入 `--verify-checksums` 和原子切换保护。
- `index.md` 新增 `## Non-conversation activity` 表格与 `[[...]]` 链接；缺失仓库、未核实日志源（如 pi scheduler 运行历史）、历史脏快照不可回溯等统一写入 `coverage.gaps`。

---

## 5. 隐私与脱敏边界

必须**不弱于**现有 `agent-archive` 规则，并针对非对话源补充硬边界：

1. **持仓 / 账户 / 凭据隔离**：
   - `INVESTRAG` 仓库提交信息或文件路径可能提及账户、持仓或私有研究。**只归档 commit 元信息与路径统计，绝不导出 `git diff` 正文、绝不归档 `portfolio.sqlite` / 券商账本 / 持仓金额**。
   - 对 `subject`、`item.title`、`item_events.data`、`automation.error`、`changed_paths` 全部经过 `writer.redact_secrets()`。
   - 建议额外增加**路径黑名单**（不输出或仅掩码记录计数）：`.env*`、`*secret*`、`*credential*`、`*cookie*`、`*token*`、`*keypair*`、`*portfolio*.sqlite*`、`bot-tool-credentials/*`。
2. **绝不读取的目录/字段**：
   - `~/.orca/bot-tool-credentials/`、`Cookies`、`agent-session-authority.key`、`orca-e2ee-keypair.json`、`webhook-host.json`。
   - `bot-items.sqlite` 中 `item_slack_intents` 的外部账户令牌字段不读取。
3. **Commit 内容中的敏感信息**：
   - 既然默认不导出 `git show` diff 正文，自然规避了误把某次提交的密钥/硬编码值再次复制进归档的风险。如未来确需 diff，必须另开开关并过独立隐私闸门。
4. **脱敏一致性**：复用 `agent_archive.writer.redact_secrets` / `redact_value`，不新增更宽松的白名单。

---

## 6. 与 `qmd` 的关系及体量估计

- **检索友好性**：四类产物均为带标准 YAML frontmatter 的结构化 Markdown，包含稳定实体词（仓库名、short hash、文件路径、Item `#number`、bot 名、automation 名、状态枚举、`orca_session_id`），可直接被 `qmd` 按关键词/BM25 索引检索，且可通过 `chat_session_id` / `conversation_id` 与对话层互相跳转。
- **每日体量估计**（以 2026-12-23 为基准）：
  - `activity_git_commits.md`（~30 commits）：约 8–20 KB
  - `activity_changed_files.md`（~60–200 文件行）：约 10–40 KB
  - `activity_orca_items.md`（11 items / 60 events）：约 15–40 KB
  - `activity_automations.md`（22 runs）：约 10–25 KB
  - **日合计：约 45–125 KB**（对比 2026-12-23 对话层 47.98 MB + 新增 `orca` 12.65 MB = 60.63 MB，占比 **< 0.2%**；一年仅 ~16–45 MB）。

---

## 7. 推荐方案、备选方案与不做什么

### 推荐方案（分两步渐进落地）
- **Phase 1（低风险、高收益）**：新增 `coverage.layers.activity` 与 `--activity-config` 白名单开关，先接入：
  1. `git_commits` + `changed_files`（白名单仓库，`git-common-dir` 去重，不含 diff）；
  2. `orca_items`（只读 `bot-items.sqlite`）；
  3. `orca_automations`（只读 `orca automations runs --json` 分页）。
- **Phase 2（按需）**：在确认外部 pi scheduler 历史运行日志真实位置后接入 `pi_scheduler`；按需评估 `bot-memory-history`。

### 备选方案
- **独立 CLI / 独立归档目录**（如 `~/.agent-activity/YYYY-MM-DD/`）：与 `agent-archive` 解耦，零 manifest 变更；但会导致 `verify-checksums`、定时任务、`qmd` 检索入口分裂为两套，维护成本更高，**不推荐**。
- **复用 `native` layer**：见 §4.1，污染对话指标，**不推荐**。

### 明确不做什么
- 不做全盘 git 仓库发现或扫描（避免慢扫描、误扫无关仓库或临时测试目录）。
- 不导出 `git diff` / 文件正文内容（防敏感信息扩散与体量膨胀）。
- 不把运行瞬间的未提交脏工作树伪装成历史某一天的文件改动。
- 不读取 `agent-session-domain.db` 的 `journal_items`（226k 行，与对话层重复）或任何凭据/cookie 文件。
- 不自动修改 `~/.pi/agent/state/scheduler/tasks.json` 或任何定时任务。
- 不在没有核实外部调度器运行日志格式前编造 `pi_scheduler` 解析逻辑。

---

## 8. 需 owner 决策的事项

1. **默认仓库白名单**：是否确认以 `~/INVESTRAG` + `~/opensrc/modeSkills` + 当前活跃 Orca worktree 作为 Phase 1 范围，以及是否要加入其他仓库（如 `invest-mono`、`wealth-workbench`）？
2. **INVESTRAG 隐私等级**：`activity_git_commits.md` 记录 `INVESTRAG` 的 commit subject 和路径是否可接受，还是只记录提交数/hash 而不记录文件路径与标题？
3. **是否包含 `bot-memory-history`**：是否把 `bot-memory-history/*.json` 的当日变更摘要纳入 Phase 1？
4. **manifest 版本升级**：是否接受新增 `coverage.layers.activity` 与 `version: "1.2.0"`，下游（如 `daily-archive-retro-guard-verified`）是否只依赖既有字段？
5. **定时任务接线时机**：待上述确认及部分 A 合并后，是否由 owner 决定在 `~/.pi/agent/state/scheduler/tasks.json` 追加 `--native-root "orca=..."` 及后续 `--activity-config`。
