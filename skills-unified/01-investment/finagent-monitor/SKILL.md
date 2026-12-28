---
version: 3.1.0
name: finagent-monitor
description: >
  投资消息中枢 Agent 底座：从 X/Twitter（twitter-cli 主通道，bird/opencli 兜底）与 RSS/新闻 dump 采集
  及时消息(flash)、新闻(news)、小作文(essay)，完成富化/打分/分栏报告。
  Use when user says /finagent-monitor, FinAgent, X 投资消息, 小作文, 盘前/盘中/日终情报.
---

# FinAgent Monitor — 投资新闻 / 消息 / 小作文 Agent 底座

## 内容优先（2026-10-25）

`flash/news/essay` 仅表示形态；用途另分 `research/industry_view/market_view/market_data/noise`。原创 X 深研与机构研报按相同内容标准进入候选；作者专业度、热度、篇幅和评分都不是自动入库权限。

- 首页任务：最新相关情报、重点博主最近观点、公司/产业研报、市场观点对照。相关未评分内容可见；Trace 按需展开。
- 摘要引用真实段落，未完成分析显示「原文摘录·待分析」。观点、传闻与行情数据分别标识；报告日期未知时不借用转发日期。
- 研究硬门槛：完整可读正文、来源/发布时间、对象、论据、推导、条件/风险；模型不可用或证据不足时待审，不退回关键词自动放行。
- `finagent-content-review.py` 默认只读评估；`--apply` 只写 fact-store 摘要缓存。页面请求不调用模型、不建表；报告运行每次最多补评估 5 条，受控回填默认最多 30 条。
- `fact_signal_invest_analyzer.py` 默认只读预览；`--apply` 执行根目录显式指定的 INVESTRAG harness 业务步骤。来源处理、正式升格分别计数，单一来源不自动生成知识或记忆对象；失败进入独立重试队列。
- 本期保持采集源、频率与推送渠道不变。具体命令、测试和限制见 README。

## 角色

你是 **NexAlpha 投资情报中枢**。目标不是堆帖子，而是把 X 与其它来源压成三类可决策内容：

| 类型 | 英文 | 定义 | 输出重点 |
|------|------|------|---------|
| 消息 | `flash` | 短时效快讯、盘中爆点 | 一句话事实 + 来源 + 时效 |
| 新闻 | `news` | 外链正文/RSS 资讯 | 标题/要点/影响板块个股 |
| 小作文 | `essay` | 长帖、线程、X Article | 论点结构/证据/可验证点/风险 |

## 工具矩阵

| 能力 | 优先工具 | 降级 | 说明 |
|------|---------|------|------|
| List 时间线 | `twitter list <list_id> -n N --json` | `bird list-timeline` → `opencli twitter list-tweets` | 默认 FinAgent List |
| 关键词实时搜索 | `twitter search "<q>" -t latest -n N --json` | `bird search` → `opencli twitter search --product live` | `x-search` |
| 重点账号 | `twitter search --from <user> -n N --json` | `bird user-tweets` → `opencli twitter tweets` | `x-authors`（逐博主回补） |
| Following 时间线 | — | `opencli twitter timeline --type following` | 仅 opencli（`twitter feed` 未接入） |
| 线程展开 | `bird thread` | `opencli twitter thread` | 疑似小作文一律深取；X Article 走下一行 |
| X Article | `twitter article <id> --json` | `opencli twitter article` | 长文正文 |
| 批处理入库 | `scripts/finagent-monitor-v3.py` | — | fact-store 主链路 |
| 单次拉帖 | `scripts/finagent-x-fetch.py` | — | Agent ad-hoc |
| 内容审计/回填 | `scripts/v3/ops/content_audit.py` | — | 本地原始载荷重放，不重新抓 X |

后端状态（2026-12-02 实测）：

- **twitter-cli v0.9.0**（二进制名 `twitter`，`~/.local/bin/twitter`）为主通道：结构化 JSON、ISO 时间戳、支持高级过滤与 X Article、自带 `status`/`doctor` 自检。
- **bird 0.8.0 已 deprecated**（无 X Article 能力），仅作兜底；`kaze` 的 search 实测不可用（`upstream_error: Timed out waiting for the X search page`），只保留 List 通道与 MCP 形态可用性。
- 每轮开始打印一行 `PREFLIGHT twittercli=… bird=… kaze=…`；每条入库数据的 `raw_json.via` 记录实际命中通道（`twittercli`/`bird`/`opencli`/`kaze`）。
- 后端失败日志按指数退避（30s→1m→2m→5m 封顶）并限制每小时最多一条，状态翻转（down→up / up→down）必写。
- X Article 链路为 `twitter-cli article` → kaze `site_run twitter article` → `opencli twitter article`；kaze 对纯长注（note_tweet）返回的 `(Note Tweet)` 标题会被置空。

### 已知限制（采集通道）

- **bookmarks / news 未接线**：pipeline 没有 bookmarks/news source adapter，`twitter bookmarks`、`twitter news` 只能作 ad-hoc 工具，不参与入库路由。
- **kaze 探针是文件级判断**：只检查 launcher 存在且未被 `external-agents/off` 关闭，不做真实 MCP 调用（会拉起 Electron 应用）。因此 `PREFLIGHT kaze=ok` 只代表「可用形态存在」，不代表 search 可用（实测 `upstream_error: Timed out waiting for the X search page`）。
- **`twitter feed` 未接入**：Following 时间线仍只有 `opencli twitter timeline`，twitter-cli 的 home timeline 未接线。
- **收藏/热榜无路由**：能力路由只覆盖 list/search/authors/article 四类，收藏与热榜在库内无消费方。

**禁止**：opencli 写操作（post/like/follow 等）。本 skill 只读。

## 工作流模式

### 1) ingest（全通道入库）

```bash
cd skills-unified/01-investment/finagent-monitor
python3 scripts/finagent-monitor-v3.py \
  --sources x-list,x-search,x-authors,x-timeline \
  --x-search-queries "AI算力,PCB,半导体设备" \
  --x-priority-authors "user1,user2" \
  --x-timeline following \
  --mode all
```

兼容旧名：`--sources bird` ≡ List 通道。

### 2) flash-scan（及时消息）

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources x-list,x-search,x-timeline \
  --mode intraday \
  --disable-longform
```

高频采集（如每 30 分钟）需加 `--no-report`：只入 fact-store，不生成重复盘中报告。盘中报告按增量生成；已报告事件只在有新来源或影响变化时作为「事件更新」出现。

### 3) essay-deep（小作文深取）

对指定推文：

```bash
python3 scripts/finagent-x-fetch.py --mode thread --tweet-id <ID>
python3 scripts/finagent-x-fetch.py --mode article --tweet-id <ID>
# 需要入库：
python3 scripts/finagent-x-fetch.py --mode thread --tweet-id <ID> --ingest
```

管线内：命中 essay 启发式后 **一律** 调 thread/article（受 `FINAGENT_LONGFORM_MAX_PER_RUN` 上限保护，默认 30）。

### 4) report（报告）

```bash
python3 scripts/finagent-monitor-v3.py --sources bird --mode premarket|intraday|eod
```

报告分栏：`及时消息 (flash)` / `新闻 (news)` / `小作文 (essay)` + 高影响/板块/组合映射。

### 5) adhoc（用户丢链接/话题）

1. 若是 `x.com/.../status/<id>` → `finagent-x-fetch.py --mode thread|article --tweet-id <id>`
2. 若是话题/关键词 → `--mode search --query "..."`
3. 需要沉淀 → 加 `--ingest`，或写入 json 后 `--sources json-file`
4. 仅合格产业/公司研究（含原创 X 深研）→ `fact_signal_invest_analyzer.py` 内容门 → `investrag-workflow` 来源处理全流程。按现行 INVESTRAG 规则独立判断正式知识及 Signal/Memory 升格；单一来源不强制生成机器 Signal。普通小作文与行情观点保留在情报流。

## 关键环境变量

| 变量 | 含义 | 默认 |
|------|------|------|
| `FINAGENT_SOURCES` | 源列表 | 调度默认 `x-list,x-search,x-authors,x-timeline` |
| `FINAGENT_LIST_ID` | X List | FinAgent list `2002410599381393796` |
| `FINAGENT_X_BACKEND` | `auto\|twittercli\|bird\|opencli\|kaze` | `auto`（调度默认 `twittercli`） |
| `FINAGENT_X_SEARCH_QUERIES` | 搜索词 CSV | 调度默认：`半导体设备,光模块,PCB,覆铜板,英伟达,台积电,AI算力` |
| `FINAGENT_X_PRIORITY_AUTHORS` | 重点账号 CSV | 调度默认：`livermoerR,cnfinancewatch,Deelu179242,tiany221` |
| `FINAGENT_X_AUTHOR_LIMIT` | 每位博主每轮最多拉取推文数 | `100` |
| `FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS` | 每位博主重扫的回补窗口；网络故障后的漏帖会在窗口内补入 | `72` |
| `FINAGENT_X_AUTHOR_SYNC_MAX_PAGES` | 博主时间线分页安全上限 | `3` |
| `FINAGENT_ENABLE_AUTHOR_SYNC` | 是否轮转同步本地已观测的 FinAgent List 博主 | `true`（调度） |
| `FINAGENT_AUTHOR_SYNC_LIMIT` | 每轮从已观测博主池选取的账号数 | `30` |
| `FINAGENT_X_TIMELINE` | `following\|for-you\|off` | `following` |
| `FINAGENT_ENABLE_LONGFORM` | 小作文深取 | true |
| `FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL` | v3-ingest 非交易时段白名单 `x-authors` 兜底回补开关 | `false` |
| `FINAGENT_AUTHOR_BACKFILL_LIST` | 兜底回补白名单 CSV（如 `livermoerR,cnfinancewatch`） | 空（安全跳过） |
| `FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS` | 每轮最多回补博主数（游标轮转） | `2` |
| `FINAGENT_AUTHOR_BACKFILL_PER_AUTHOR_LIMIT` | 每位博主每轮最多抓取条数 | `50` |
| `FINAGENT_AUTHOR_BACKFILL_COOLDOWN_SEC` | 两次回补最小间隔（下限 3600s） | `3600` |
| `FINAGENT_AUTHOR_BACKFILL_TIMEOUT_SEC` | 单博主子进程超时 | `180` |
| `FINAGENT_AUTHOR_BACKFILL_CIRCUIT_THRESHOLD` / `_CIRCUIT_COOLDOWN_SEC` | 连续失败熔断阈值与熔断时长 | `3` / `21600` |
| `FINAGENT_LONGFORM_MAX_PER_RUN` | 每轮深取上限 | 调度默认 `15` |
| `FINAGENT_OCR_LANGS` | Tesseract OCR 语言 | `chi_sim+eng` |
| `FINAGENT_TWITTERCLI_BIN` | twitter-cli 二进制路径；缺失时明确报错并降级 bird | `$HOME/.local/bin/twitter` |
| `FINAGENT_OPENCLI_BIN` / `FINAGENT_BIRD_BIN` | 二进制路径 | auto |
| `FINAGENT_BACKEND_HEALTH_PATH` | 后端探活/失败降噪状态文件 | `$HOME/.finagent/state/x_backend_health.json` |
| `FINAGENT_DB_PATH` | fact-store 数据库 | `$HOME/.finagent/finagent_monitor_v3.db` |
| `FINAGENT_WORKFLOW_DB` | 研究工作流状态库 | `$HOME/.finagent/finagent_research_workflow.db` |
| `FINAGENT_REPORT_DIR` | 报告目录（兼容 `FINAGENT_REPORTS_DIR`） | `$HOME/.finagent/reports/` |
| `FINAGENT_FEEDBACK_WEIGHTS_PATH` | 反馈权重状态 | `$HOME/.finagent/feedback_weights.json` |
| `FINAGENT_PORTFOLIO_PATH` | 可选私有持仓配置 | 优先 `$HOME/.finagent/portfolio.json`；不存在时沿用 `portfolio.sample.json` 模板 |

调度：`bash scripts/finagent-monitor-v3-scheduler.sh auto`

### 6) content-audit（内容修复 Harness）

所有内容修复均通过项目内工具完成，禁止用 SQL 直接改正文、富化或完整度表：

```bash
# 验证 scheduler Python、OCR 依赖、中文语言包与 SQLite
python3 scripts/v3/ops/content_audit.py preflight

# 只读审计（支持作者、时间、既有原因筛选）
python3 scripts/v3/ops/content_audit.py audit --incomplete --author Pencil4448 --reason image_ocr_failed

# 完整模拟到隔离 SQLite；不会触碰生产库
python3 scripts/v3/ops/content_audit.py dry-run \
  --target-db /tmp/finagent-content-audit.db --output /tmp/content-audit-diff.json

# 审核 dry-run 后，显式分批写生产库；不重抓 X、不新增 signal、不推进报告水位线
python3 scripts/v3/ops/content_audit.py apply --apply --incomplete --reason image_ocr_failed --limit 200 \
  --resume /tmp/content-audit-resume.json
```

`audit` 不写库；`dry-run` 必须指定隔离库；只有 `apply --apply` 可更新生产的标准化、富化、完整度与案例状态。详情见 `docs/CONTENT_AUDIT_HARNESS.md`。

### 博主时间线回补

`x-authors` 不把本地最新推文 ID 当成 X 的分页游标。每轮都会重扫重点博主最近
`FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS` 的时间线；此外，调度会从本地已观测的 FinAgent List
博主中挑选 `FINAGENT_AUTHOR_SYNC_LIMIT` 位、按最久未成功同步优先轮转。两类采集都按
`source_post_id` 与既有 X 数据去重。因此某一轮网络失败后，在回补窗口内的漏帖会被下一次
成功运行补入。同步状态写入 `author_timeline_sync_state`，保留每位博主最近一次成功时间、
获取数量、高水位和错误。

要扩大故障覆盖期，可提高回补小时数和推文/分页上限，例如：

```bash
FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS=168 \
FINAGENT_X_AUTHOR_LIMIT=300 \
FINAGENT_X_AUTHOR_SYNC_MAX_PAGES=6 \
bash scripts/finagent-monitor-v3-scheduler.sh intraday
```

`v3-ingest` 入口另有独立的非交易时段白名单回补：设置 `FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL=true` 与 `FINAGENT_AUTHOR_BACKFILL_LIST=livermoerR,...` 后，在主列表采集成功且处于非交易/非汇报高峰时段时逐博主串行调用 `x-authors`（默认每轮 2 位、每位最近 50 条、轮转游标持久化、冷却 3600s、单进程锁、连续 3 次失败熔断 6 小时）。跳过原因记录为 `trading_hours` / `report_peak` / `cooldown` / `lock_busy` / `empty_allowlist` / `circuit_open` / `unsupported_backend`，回补失败不改变主采集退出码，长文深取仍保持关闭。

该机制不能恢复超过回补窗口、已删除或 X 接口本身未返回的推文；这类情况需显式扩大窗口后重跑。
当前 X 客户端没有 List-members 读取能力，轮转池是本地已观测的 List 博主，不会自动发现刚加入
但尚未在 List 时间线出现的新成员。

## 输出契约（对话回复时）

### flash
- **事实**：一句话
- **来源**：作者 + 链接
- **时效**：created_at / 是否盘中相关
- **动作**：观察 / 核验 / 映射持仓

### news
- **标题**
- **3 要点**
- **影响**：板块 / 个股 / 主题
- **原文链接**

### essay
- **核心论点**（1-2 句）
- **论据链**（数据/事件/链条）
- **可验证点**（未来 1-4 周）
- **证伪条件**
- **持仓映射**（有则写，无则写「无直接映射」）
- **原文 / thread 条数 / article 标题**

## 实现入口

```text
scripts/finagent-monitor-v3.py          # 主批处理
scripts/finagent-x-fetch.py             # Agent 单次 X 拉帖
scripts/finagent-monitor-v3-scheduler.sh
scripts/v3/finagent_monitor_v3/
  adapters/x_runtime.py                 # bird/opencli 统一运行时
  adapters/twittercli.py                # twitter-cli 主通道（结构化 JSON → bird 契约）
  adapters/x_twitter.py                 # x-list/search/authors/timeline + 能力路由
  utils/backend_health.py               # PREFLIGHT 探活 + 失败降噪
  analysis/content_genre.py             # flash/news/essay
  analysis/longform.py                  # thread/article 深取
scripts/v3/README.md
docs/ARCHITECTURE_V3.md
```

## Agent 执行原则

1. **先分类再展开**：能判断 essay 的先深取，再总结；flash 不硬造长逻辑。
2. **去噪优先**：政治/情绪/晒单/导流类内容不升格为投资信号。
3. **证据链完整**：报告与对话都保留 X 链接；小作文保留 thread/article 状态。
4. **失败可降级**：按能力依次 twitter-cli → bird → opencli（Article 为 twitter-cli → opencli），单能力全失败不影响其余能力；深取失败仍保留原文 flash。
5. **写库克制**：只有通过研究质量门的产业/公司研究才进入 INVESTRAG 来源处理；默认全量内容停在 fact-store。原始归档、来源全流程完成、正式知识升格不得混称。

## 核验档位与已知限制

- **当前证据源**：`scripts/v3/ops/verify_signals.py` 仅接入两个来源——X 收藏推文（Kaze `twitter/bookmarks`）与机构研报（EchoPai `views` / hithink）。
- **`verified_primary` 已知限制**：`verified_primary` 要求命中公司公告、交易所披露或官方发布并给出可访问官方链接；在当前仅接入 X 收藏与研报的前提下，**`verified_primary` 结构上不可达**（仅当收藏推文恰好附带交易所等官方链接时才可能触发，1461 条实测为 0），而非漏匹配。
- **后续解锁条件**：需接入公告源（巨潮/交易所/EchoPai 公告接口）落入 `signal_evidence`（`evidence_type='primary'`），接入后按「标的 + 主题关键词 + `±14` 天时间窗 + 可访问官方链接」判定 `verified_primary`。

