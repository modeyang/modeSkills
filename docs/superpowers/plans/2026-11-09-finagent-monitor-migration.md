# FinAgent Monitor 迁移到 modeSkills — Git 实施计划

- 日期：2026-11-09
- 状态：**计划，未执行**。下文 2 个决策点确认后才动 DB / launchd。
- 源：`$HOME/agent_knb/skills/finagent-monitor`（agent_knb@main，162 个已跟踪文件）
- 目标：`$HOME/opensrc/modeSkills`（main，`git@github.com:modeyang/modeSkills.git`）
- 目标目录：`skills-unified/01-investment/finagent-monitor/`（投资消息中枢；若按采集管线归类可改 `02-content-extraction`）

## 现场事实（只读核查结果）

| 项 | 实测 |
|---|---|
| 生产库 | `scripts/v3/data/finagent_monitor_v3.db` **1.4 G**，WAL 模式，有 `-shm`/`-wal`，且**已被 agent_knb git 跟踪**（HEAD blob 31 MB，历史另有 15/10 MB） |
| 其它运行态 | `finagent_research_workflow.db` 84 K、`archives/*.db` 5 个、`agent_verify_*/verify.db` 608 K、`feedback_weights.json`（已跟踪、已改）、`exports/`、`reports/`（17 个已跟踪）、`logs/` 29 M |
| 库内容 | 24 表，`raw_events` 67,866 行；`fetched_at` 全部落在 2026-09-02 → 11-09（约 2 个月入库窗口）；`created_at` 早至 2023-11 |
| 路径硬编码 | 约 25 个 `.py/.sh/.md` + 4 个 `references/*.plist` + 10 个已加载的 `~/Library/LaunchAgents/com.nexalpha.*.plist`；6 个 shell 用 `$HOME/agent_knb/...` 绝对路径 |
| 全局入口 | `~/.agents/skills/finagent-monitor`、`~/.hermes/skills/media/finagent-monitor` 是指向源目录的软链；`.skillclaw/.../finagent-monitor` 是独立的 1.1 K 陈旧副本 |
| 治理 | modeSkills `control-plane/registry.json` 18 条，无 `mode/finagent-monitor`；`skills.lock.json`、`CHANGELOG.md` 必须随变更更新 |
| 敏感信息 | `references/com.nexalpha.finagent-invest-analyze.plist` 含**明文 SLOCK_API_KEY**，提交前必须脱敏 |
| 磁盘 | 仅 6.8 Gi 可用；VACUUM 需约 1.4 G 临时空间 → 只能用 `mv`，不要额外全量 `cp` |
| 既有工具 | `scripts/ops/archive_old_posts.py` 先导出 JSONL→tar.gz 校验、再事务删除、最后 VACUUM，默认 dry-run、`--days 90`；`retention_cleanup.sh` 只 VACUUM |
| 脏工作树 | 两个仓库都有他人未提交改动（agent_knb 大量 D/M；modeSkills `AGENTS.md`、to-ontology、未跟踪 docs/projects）→ 严禁 `git add .` / `git reset --hard` |

## 待确认决策（阻塞执行）

**D1 —「删除 2 个月的所有数据」口径**（数字来自只读统计）：

| | 含义 | 删除量 | VACUUM 后 | 实现 |
|---|---|---|---|---|
| **A（推荐）** | 只保留最近 2 个月，删 2 个月**前**的全部数据 | `raw_events.created_at < 2026-09-09` → 8,770 行 + 约 7.9 K 子行，约 57 MB JSON | 约 1.3 G | `archive_old_posts.py --days 60 --apply`，先归档 |
| B | 删掉这 2 个月**采到的全部数据**（等同清空 fact-store） | 59,105 行、约 1.2 G JSON | 几 MB | 需按 `fetched_at/generated_at` 清全部 24 表，或用 `schema.py` 重建空库 |

若「瘦身」指的是**项目体积**，A 已足够：1.4 G 库移出仓库即让项目瘦身；若指**库文件本身**要大幅变小，必须选 B。A 可回滚（有 tar.gz 归档），B 需先确认归档保留期。

**D2 — 目标分类**：`01-investment`（推荐，投资情报）还是 `02-content-extraction`（与 douyin-monitor / news-aggregator 同类）？影响 registry `metadata.category` 与目录路径。

---

## Git 工作流

两个仓库两条独立分支，按文件白名单提交，互不污染脏工作树。集成工作用独立 worktree，主工作树常驻 main。

### Step 1 — 建 Issue 与分支（modeSkills）

```bash
cd $HOME/opensrc/modeSkills
gh issue create --title "feat(finagent-monitor): 迁移技能并外置运行态" --body-file <plan-or-spec>.md --label "lifecycle::proposed"
git worktree add $HOME/orca/workspaces/finagent-monitor-migration -b feat/finagent-monitor-migration origin/main
```

`gh issue create` 用 `--body-file`，不要 heredoc（反引号会被 shell 执行）。

### Step 2 — 提交 1：导入技能源码（脱敏、无运行态）

源清单 = `agent_knb` 的 `git ls-files skills/finagent-monitor`（162 个），**排除**：

- `*.db*` / `feedback_weights.json` / `archives/` / `exports/` / `logs/` / `scripts/v3/reports/`
- `.omx/`、`.workbuddy/`、`.pi/`、`__pycache__/`、`.DS_Store`、`.env`
- 保留 `portfolio.sample.json` 作为模板；`SKILL.md`、`README.md`、`AGENTS.md`、`HANDOFF*.md`、`docs/`、`dashboard/`、30 个测试文件全部带入

4 个 `references/*.plist`：绝对路径改成 `<SKILL_DIR>` 占位/说明；**删除 SLOCK_API_KEY 明文**，改为「运行时从环境变量注入」。`docs/superpowers/plans/*` 属历史文档，不改内容、只随迁移保留。

```bash
git add skills-unified/01-investment/finagent-monitor/... # 显式白名单，逐路径
git commit -m "feat(finagent-monitor): import skill from agent_knb (runtime state excluded, secrets redacted)"
```

### Step 3 — 提交 2：运行态外置到 `~/.finagent`

新建目录（含敏感原文，权限 700）：

```
~/.finagent/
├── finagent_monitor_v3.db            # mv 过来，不 cp
├── finagent_research_workflow.db
├── feedback_weights.json
├── portfolio.json                    # 若存在
├── archives/  reports/  logs/  exports/
```

**单一路径约定**：保留 `FINAGENT_DB_PATH` / `FINAGENT_WORKFLOW_DB` / `FINAGENT_REPORT_DIR` 覆盖能力，默认值统一为 `~/.finagent/...`（Python 用 `Path.home()/".finagent"`，shell 用 `${FINAGENT_DB_PATH:-$HOME/.finagent/finagent_monitor_v3.db}`）。改动文件清单：

- `scripts/v3/finagent_monitor_v3/config.py`（`DEFAULT_DB_PATH`、`DEFAULT_REPORT_DIR`、`DEFAULT_FEEDBACK_WEIGHTS_PATH`、`from_env()`）
- `dashboard/app.py:578` `_default_db_path()`
- `scripts/finagent_daily_report.py`、`finagent-feedback-v3.py`、`fact_signal_invest_analyzer.py`（DB + WORKFLOW_DB）、`finagent-entity-extract.py`
- `scripts/v3/ops/{retry_dlq,export_pipeline_events,content_audit,backlog_alert,acceptance_report}.py`
- `scripts/ops/{archive_old_posts.py,retention_cleanup.sh,pre_release_check.sh,observe_72h.sh,finagent-monitor-v3-backfill.sh}`、`scripts/finagent-monitor-v3-healthcheck.sh`
- 6 个绝对路径 shell：`finagent-daily-report.sh`、`finagent-tiered-push*.sh`、`finagent-flash-push.sh`、`finagent-feed-push.sh`（另核对 `finagent-report-push.sh`）
- 文档：`SKILL.md`、`README.md`、`AGENTS.md`、`HANDOFF.md`、`docs/ARCHITECTURE_V3.md`、`scripts/v3/README.md`、`references/配置说明.md`、`.env.example`

新增 `.gitignore`（技能级，防御性）：`*.db*`、`data/`、`logs/`、`reports/`、`exports/`、`archives/`。

新增 1 个小测试 `scripts/v3/tests/test_paths.py`：断言 `PipelineConfig.from_env()` 默认落在 `~/.finagent`，且 `FINAGENT_DB_PATH` 覆盖生效。

验收 grep：`grep -rn "agent_knb/skills/finagent-monitor\|v3/data/finagent_monitor_v3.db" <技能目录>` 应为 0（历史文档除外并注明）。

### Step 4 — 提交 3：DB 瘦身（独立维护窗口，最后做）

1. 停 10 个 launchd 任务（`launchctl bootout gui/$UID/com.nexalpha.*`）；其中 3 个当前已 127 退出（INFRASTRUCTURE 脚本缺失），属既有故障，本次不修。
2. `sqlite3 ~/.finagent/finagent_monitor_v3.db "PRAGMA wal_checkpoint(TRUNCATE)"` 后再 `mv` 所有 DB 到 `~/.finagent`。
3. dry-run：`python3 scripts/ops/archive_old_posts.py --db ~/.finagent/finagent_monitor_v3.db --days 60 --out ~/.finagent/archives`（A 口径；B 口径需扩展该脚本到全部 24 表或按 schema 重建）。
4. `--apply`：归档 → 事务删除 → VACUUM；记录前后 `du -h`、`PRAGMA page_count/freelist_count`、`PRAGMA integrity_check`、各表行数。
5. 已知限制：删 `raw_events` 会丢 `UNIQUE(source, source_post_id)` 去重标记，重扫同一时间窗可能重复插入（脚本 docstring 已说明）；`pipeline_events`/`ingestion_runs`/`source_cursors` 等表不在现有 TABLES 白名单内，口径 B 必须显式覆盖。

### Step 5 — 提交 4：治理收尾（**最后合入**，避免 hash 反复失效）

- `control-plane/registry.json` 新增 `mode/finagent-monitor`（`kind=skill`、`source.path=.../SKILL.md`、`status=active`、`trust=first_party`、`load_policy=on_demand`、`metadata.category` 按 D2、`metadata_hash` 由 harness 生成）
- 该技能是 launchd 常驻服务且 `disable-model-invocation: true`，**不加入** `agent/global` profile（避免 4000 token 预算被 10.8 KB SKILL.md 挤爆）；软链手工重指
- `python3 scripts/skill_harness.py registry validate` → `lock update --write` → `lock check`
- `python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v`
- 根 `CHANGELOG.md` 增加「未发布」条目（需求/实现/验证/限制/Issue-PR 链接）；若新增 HANDOFF 文档，同步 `AGENTS.md` 的 Handoff 索引表

### Step 6 — 切换运行入口（本地，不进 git）

- 重指软链：`~/.agents/skills/finagent-monitor`、`~/.hermes/skills/media/finagent-monitor` → modeSkills 新目录（harness 对「unmanaged_symlink」会跳过，先 `ln -sfn` 再跑 `deploy plan --target default` 核对）
- 更新 10 个 LaunchAgents plist：`ProgramArguments` / `WorkingDirectory` / `StandardOutPath` / `StandardErrorPath` 到新路径与 `~/.finagent/logs`（launchd 不展开 `~`，用绝对路径）；在 `EnvironmentVariables` 里设 `FINAGENT_DB_PATH`
- `launchctl bootstrap` 后验证：`launchctl list | grep finagent`、dashboard `127.0.0.1:8766`、一次 `--no-report` ingest 探针、healthcheck
- crontab 里 `x-finagent-morning-summary.sh` 行是注释且脚本不存在，不动

### Step 7 — 源仓库清理（agent_knb，独立分支 + PR）

```bash
git checkout -b chore/remove-finagent-monitor   # 在独立 worktree
git rm --cached skills/finagent-monitor/scripts/v3/data/finagent_monitor_v3.db
git rm -r skills/finagent-monitor/...          # 仅白名单路径
git commit -m "chore(finagent-monitor): remove migrated skill and untrack 1.4G db"
```

未跟踪运行态（logs/.omx/.workbuddy 等）先 `mv` 到 macOS 废纸篓，不 `rm -rf`。**注意**：`git rm --cached` 只从 HEAD 移除，历史里仍有约 57 MB DB blob（.git pack 已 778 MB）；历史重写需 `git filter-repo` + 强推并协调其他协作者，本计划**不做**，单列后续任务。

### Step 8 — PR 与验收

两个仓库分别 `git push` + `gh pr create --base main`，modeSkills PR 打 `lifecycle::verified` 并在 body 写 `Closes #<issue>`。验收清单：

- `git ls-files | grep '\.db$'` 在 modeSkills 为 0；新技能目录无 logs/reports/exports
- `python3 -m pytest scripts/v3/tests dashboard/tests -q`（注意本机 python 3.14，dashboard plist 用 3.11，需确认兼容）
- `registry validate` / `lock check` / harness 单测通过
- `PRAGMA integrity_check = ok`，VACUUM 前后体积与行数有记录
- 10 个 launchd 任务状态正常、无 127；软链 `readlink` 指向新目录
- 两个仓库 `git status` 中他人改动完好无损

**回滚**：Step 6 之前保留源目录与旧 plist 备份；`~/.finagent/archives/*.tar.gz` 为删除数据归档；软链与 plist 可一键指回源路径。

## 不做的事

- 不重写 git 历史、不 `git reset --hard`、不动任何未列入白名单的脏文件
- 不修 3 个既有 127 故障任务、不清理 `.skillclaw` 陈旧副本（另案）
- 不新建框架、不引入依赖；路径解析复用现有 `FINAGENT_DB_PATH` 环境变量机制
- 不在本次改采集频率、内容评级或 INVESTRAG 入库规则
