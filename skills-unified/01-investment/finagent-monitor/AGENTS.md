# AGENTS.md — FinAgent Monitor 操作指南

> 写「缺口信息」与操作约束，不重复 README / SKILL 已有长文。
> **技能说明书**见 `SKILL.md`；**架构**见 `docs/ARCHITECTURE_V3.md`；**参数**见 `scripts/v3/README.md`。
>
> **交接入口**：见 [`HANDOFF.md`](HANDOFF.md)，包含当前 Dashboard 看板、INVESTRAG workflow 入库改造、8766 launchd 服务、验证结果和后续待办。

---

## 内容与入库边界（3.1）

- 形态仍为 `flash/news/essay`，用途另分研究、产业/事件观点、市场观点、行情数据和其他。
- 自动 INVESTRAG 入库仅限高质量产业/公司研究；有证据、推导和条件的原创 X 深研可以候选。模型失败、缺原文或证据不足时待审，不用 score 兜底放行。
- `scripts/finagent-content-review.py` 默认只读，`--apply` 只缓存 fact-store 摘要；请求侧只读，模型只在处理/回填时调用。
- analyzer 的 `--apply` 更新持久候选队列并调用 `finagent-workflow-runner.py`；后者复用已安装 harness 账本，显式固定 KB/runtime 根，ingest 实际保存正文。
- 完成来源处理包括身份核验/无法核验的降级理由、抽取、研究归档、知识比对、Signal/Memory 决定和日志。未核验单一来源不升格正式知识，不强造 Signal。`completed_sources` 与 `formal_promotions` 分列。
- Dashboard 四个内容任务优先展示摘要、对象、时间和出处；Trace 折叠。反馈是显式同源 POST，未评分原文用 `raw_feedback`，不伪造 signal_id。
- 本期不调整采集调度频率或新增采集源。外链旧摘要不等于全文，无法恢复的研究继续待审。

## 核心使命

FinAgent Monitor 是 NexAlpha 的 **X/多源投资情报底座**：

```
X List / Search / Authors / Timeline / RSS
        ↓
  fact-store (SQLite) + 分型 flash|news|essay
        ↓
  报告 / Dashboard / 推送
        ↓ (研究质量门，宁缺毋滥)
  fact_signal_invest_analyzer → 研究质量门 → INVESTRAG 来源全流程
                                   ↓ 独立判断
                              正式知识/记忆升格
```

Agent 目标：**可决策内容**，不是堆帖子。三类输出：

| 类型 | 代码 | 定义 |
|------|------|------|
| 消息 | `flash` | 短时效快讯、盘中爆点 |
| 新闻 | `news` | 外链正文 / RSS 资讯 |
| 小作文 | `essay` | 长帖、线程、X Article |

---

## 目录定位

```text
finagent-monitor/
├── AGENTS.md                 # 本文件：Agent 操作约束
├── SKILL.md                  # /finagent-monitor slash 技能手册
├── README.md                 # 人类入口索引
├── scripts/
│   ├── finagent-monitor-v3.py          # 主批处理
│   ├── finagent-x-fetch.py             # Agent 单次 X 拉帖
│   ├── finagent-monitor-v3-scheduler.sh # 调度默认 env
│   ├── fact_signal_invest_analyzer.py  # → INVESTRAG
│   ├── finagent-*-push*.sh             # 飞书推送链路
│   └── v3/
│       ├── finagent_monitor_v3/        # 核心 Python 包
│       ├── data/portfolio.sample.json  # 持仓 overlay 样例
│       └── tests/
├── dashboard/                # 观察台；查询只读，博主页可显式触发同步
└── references/               # launchd plist templates + 配置说明

运行时数据库、反馈权重、报告、日志、导出与归档统一放在 `$HOME/.finagent/`（目录权限 `0700`）。
```

| 路径                                       | 可写？       | 说明                                 |
| ---------------------------------------- | --------- | ---------------------------------- |
| `scripts/v3/finagent_monitor_v3/**`      | ✅ 代码改动主战场 | adapter / scoring / reports        |
| `scripts/v3/data/portfolio.sample.json`  | ❌ 示例模板   | 可提交；不得放入真实持仓或运行态数据             |
| `$HOME/.finagent/finagent_monitor_v3.db` | ⚠️ 生产库    | 勿随意 `rm`；实验用独立 `FINAGENT_DB_PATH`  |
| `$HOME/.finagent/reports/`               | ✅ 运行生成    | 体量大；清理走 `ops/retention_cleanup.sh` |
| `$HOME/.finagent/logs/`                  | ✅ 自动写     | 勿手改当状态机                            |
| `$HOME/.finagent/archives/`              | ❌ 只读归档    | 归档和恢复依据                           |
| `dashboard/`                             | ✅ 受控 UI   | 查询只读；仅博主同步按钮通过现有 x-authors 管线写入 fact-store |

30 分钟 `com.nexalpha.finagent-monitor.v3-ingest` 只负责入库，必须通过 `--no-report` 禁止生成盘中 Markdown；盘中报告使用增量水位线，非新增或非事件更新不得重复展示。

---

## 硬约束（必须遵守）

| 规则                                  | 说明                                                                                                        |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------- |
| ❌ 禁止 opencli **写操作**                | 不 post / like / follow / reply；本 skill 只读 X                                                               |
| ❌ 禁止当生产库做破坏性实验                      | 验证必须 `FINAGENT_DB_PATH` / `FINAGENT_REPORT_DIR` 指到独立目录                                                    |
| ❌ 禁止把 `reports/` 全量 commit          | 只提交代码/配置/小样本 fixture                                                                                      |
| ❌ 禁止把 `$HOME/.finagent/archives/` 当活数据 | 只作为可恢复的历史归档                                                                                          |
| ⚠️ `FINAGENT_BIRD_BIN` list-wrapper | `finagent-bird-wrapper.sh` **只翻译 list-timeline**；search/user/thread 必须走真实 bird 或 opencli（`x_runtime` 已处理） |
| ⚠️ 跨通道去重                            | X 帖按 `source_post_id` 跨 `bird`/`x-*` 去重，勿关掉除非排障                                                           |
| ✅ 精选研究才沉淀 | `fact_signal_invest_analyzer.py --apply` 执行研究门与来源全流程；分数/关键词不授予资格 |
| ✅ 飞书只发终态                            | 推送脚本/分析器输出终态摘要；中间思考不推                                                                                     |

---

## 默认 X 配置（调度已内置）

来源：2026-07-25 实机验证（List + Following）。
定义位置：`scripts/finagent-monitor-v3-scheduler.sh` + `references/com.nexalpha.finagent-monitor.v3.plist`。

| 变量 | 默认 |
|------|------|
| `FINAGENT_SOURCES` | `x-list,x-search,x-authors,x-timeline` |
| `FINAGENT_LIST_ID` | `2002410599381393796` |
| `FINAGENT_X_PRIORITY_AUTHORS` | `livermoerR,cnfinancewatch,Deelu179242,tiany221` |
| `FINAGENT_X_AUTHOR_LIMIT` | `100` |
| `FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS` | `72` |
| `FINAGENT_X_AUTHOR_SYNC_MAX_PAGES` | `3` |
| `FINAGENT_ENABLE_AUTHOR_SYNC` | `true` |
| `FINAGENT_AUTHOR_SYNC_LIMIT` | `30` |
| `FINAGENT_X_SEARCH_QUERIES` | `半导体设备,光模块,PCB,覆铜板,英伟达,台积电,AI算力` |
| `FINAGENT_X_TIMELINE` | `following` |
| `FINAGENT_X_BACKEND` | `auto` |
| `FINAGENT_LONGFORM_MAX_PER_RUN` | `15` |

**改默认作者/搜索词**：先改 scheduler + plist，再同步本文件与 `SKILL.md` 表格，勿只改一处。

**Search 词原则**
- 用中文投研实体；避免裸英文 `PCB OR ...`（噪声大）
- 可叠加 X 运算符，但先在 `finagent-x-fetch.py --mode search` 试跑再写进默认

**博主时间线回补原则**
- `x-authors` 每轮重扫重点博主最近 `72` 小时的推文列表，不能将本地推文 ID 当 bird 的 opaque pagination cursor。
- 调度另从本地已观测的 FinAgent List 博主池中轮转 30 位、最久未成功同步优先；这让全部已知博主在约一个调度日内得到一次独立核对，而非仅同步四位重点账号。
- 依赖全 X 通道 `source_post_id` 去重；网络故障后的漏帖在回补窗口内会自动补入。
- `author_timeline_sync_state` 记录每位博主的最近成功、获取量、高水位和错误；发生持续故障先查该表或对应 ingestion run。
- 高发博主或更长故障期，需要同时提高 `FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS`、`FINAGENT_X_AUTHOR_LIMIT`、`FINAGENT_AUTHOR_SYNC_LIMIT` 与分页上限，避免只扩大时间窗却拉取不足。
- `v3-ingest` 独立非交易时段白名单回补：`FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL=true` + `FINAGENT_AUTHOR_BACKFILL_LIST=livermoerR,...`（默认关闭；每轮最多 2 位/每人 50 条，冷却 ≥3600s，锁与连续失败熔断；长文仍关闭，失败不拖挂主退出码）。

---

## Agent 工作流（何时跑什么）

| 意图        | 入口                                                                  | 备注                         |
| --------- | ------------------------------------------------------------------- | -------------------------- |
| 定时/全通道    | `bash scripts/finagent-monitor-v3-scheduler.sh auto\|intraday\|…`   | 带默认 env                    |
| 手动批处理     | `python3 scripts/finagent-monitor-v3.py --sources … --mode …`       | CLI 覆盖 env                 |
| 单帖/搜索/账号  | `python3 scripts/finagent-x-fetch.py --mode …`                      | Agent ad-hoc；`--ingest` 入库 |
| 反馈校准      | `python3 scripts/finagent-feedback-v3.py …`                         | useful/useless             |
| → 知识库 | `python3 scripts/fact_signal_invest_analyzer.py [--apply] [--push]` | 内容实质门；来源完成与正式升格分列 |
| L1 实体抽取  | `FINAGENT_ENABLE_ENTITY_EXTRACTION=true python3 scripts/finagent-monitor-v3.py ...`；回填用 `python3 scripts/finagent-entity-extract.py --since-hours 24 --min-score 60` | 主管线可选异步语义层；无 LLM key 时安全跳过，回填 CLI 仍可独立运行 |
| 博主专业度    | `python3 scripts/finagent-author-score.py [--scope all\|list]` | 落 `author_professionalism` 表 |
| 健康检查      | `bash scripts/finagent-monitor-v3-healthcheck.sh`                   | 调度失败先看这个                   |
| 归档/瘦身     | `python3 scripts/ops/archive_old_posts.py [--apply]` | 默认保留 60 天；dry-run → 归档校验 → 事务删除 → VACUUM |
| Dashboard | `cd skills-unified/01-investment/finagent-monitor && python3 dashboard/app.py` | 默认投资讯息视图，可按 flash/news/essay 筛选；博主详情可同步最新推文 |

工作目录约定：

```bash
cd skills-unified/01-investment/finagent-monitor
```

PATH 需能找到 `bird` / `opencli`（launchd 模板安装时注入当前 Node bin 路径）。opencli 需已 login：`opencli twitter whoami`。

---

## 内容管线要点（改代码时）

1. **Adapter 层**：新 X 能力进 `adapters/x_runtime.py` + `x_twitter.py`，勿在 `bird.py` 再散落 opencli。
2. **分型**：`analysis/content_genre.py` → `flash|news|essay`；`should_longform` 触发深取。
3. **小作文深取**：`analysis/longform.py` — bird thread 优先，opencli article/thread 降级；失败 `partial/error`，不阻断入库。
4. **打分**：`signal_type` 保持 `alpha_candidate|watchlist`（兼容 invest analyzer）；genre 放 `evidence.content_genre`。
5. **报告**：`output/reports.py` 分栏「及时消息 / 新闻 / 小作文」；改文案勿拆掉分栏标题（下游/人眼检索依赖）。
6. **Longform 持久化**：无新表字段时，longform 进 enrichment + `video_meta` 的 `_longform` 标记；读报告时从 evidence/video_meta 还原。

---

## 与 INVESTRAG / 推送的边界

| 层 | 职责 | Agent 勿混用 |
|----|------|----------------|
| fact-store | 全量原始+信号 | 默认停在这里 |
| invest analyzer | 精选研究 → 完整来源处理及明确的知识/记忆决定 | `--apply` 才写，单一来源不自动升格 |
| tiered/feed/report push | 飞书频道 | 独立 shell；改推送逻辑先读对应 `finagent-*-push*.sh` |

父仓库规则仍生效；FinAgent 自动采集适用本次用户确认的精选研究例外。来源处理完成不代表正式知识已更新；不生成 Signal/Memory 必须有理由和产物。

---

## 测试与验证

```bash
# 单元测试（改 adapter/genre/longform/report 后必跑）
python3 -m unittest discover -s scripts/v3/tests -p "test_*.py"

# CLI、入库及 Dashboard 回归（隔离临时数据）
python3 -m unittest discover -s tests -p "test_*.py"
python3 -m unittest discover -s scripts/tests -p "test_*.py"
python3 -m unittest discover -s dashboard/tests -p "test_*.py"
node --check dashboard/static/dashboard.js

# 隔离实机验证（勿写生产库）
export FINAGENT_DB_PATH=/tmp/finagent_verify.db
export FINAGENT_REPORT_DIR=/tmp/finagent_verify_reports
python3 scripts/finagent-monitor-v3.py --sources bird --mode intraday --fetch-limit 20
```

历史完整验证包：`scripts/v3/data/agent_verify_20260725_184042/`（含 `VERIFICATION_REPORT.md`）。

---

## 排障速查

| 现象                     | 先查                                                                                             |
| ---------------------- | ---------------------------------------------------------------------------------------------- |
| list 有数据、search/user 挂 | 是否误设 list-only `FINAGENT_BIRD_BIN` wrapper；看 `x_runtime.resolve_bird_binary(prefer_real=True)` |
| opencli 空结果            | `opencli twitter whoami`；Chrome 登录态；PATH 是否含 node opencli                                      |
| 小作文不展开                 | `FINAGENT_ENABLE_LONGFORM`；`LONGFORM_MAX_PER_RUN`；日志里 longform WARN                            |
| 报告无 news 栏内容           | 是否 `--disable-link-fetch`；外链 enrich 是否失败                                                       |
| 调度无作者/搜索               | 是否外部空字符串覆盖了默认；看 `logs/finagent-monitor-v3-scheduler.log` 启动行                                   |
| 重复帖                    | `FINAGENT_X_CROSS_CHANNEL_DEDUP`；库内同 `source_post_id`                                          |

---

## 改动优先级（给实现 Agent）

1. **行为/默认配置** → scheduler + plist + 本 AGENTS + SKILL 同步
2. **X 采集** → `x_runtime` / `x_twitter` + tests
   - 作者补同步必须保持“重扫窗口 + DB 去重 + 逐博主状态”三件套，禁止恢复按本地 ID 截断。
3. **分型/小作文** → `content_genre` / `longform` + tests
4. **打分/报告** → 保持 invest-analyzer 兼容
5. **Dashboard** → 查询保持只读；同步动作只能复用现有 ingestion 管线，先保证 SQL/trace 能读到

---

## 快速启动清单

```
1. 读本 AGENTS.md（约束 + 默认 env）
2. 读 SKILL.md（slash 工作流与输出契约）
3. 需要改架构时读 docs/ARCHITECTURE_V3.md
4. opencli twitter whoami / bird --version
5. 调度或 finagent-monitor-v3.py / finagent-x-fetch.py
6. 改代码后：unittest discover
```

---

**版本**: 3.1.0
**更新**: 2026-10-25
**范围**: `skills/finagent-monitor` v3 主线
