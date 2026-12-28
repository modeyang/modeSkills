# FinAgent Monitor Skill

FinAgent Monitor 当前只保留 v3 主线。3.1 内容改造将即时情报与精选研究分流：小作文和市场观点可以阅读，只有通过内容质量门的产业/公司研究才进入 INVESTRAG 来源处理。原创 X 深研可以候选。

## 定时采集

`scripts/ops/finagent-monitor-v3-ingest-only.sh` 主采集读取已登录 X 列表（默认 `twittercli`，也可用 `kaze` MCP）；可用 `FINAGENT_KAZE_MCP` 指定启动器，`FINAGENT_LIST_ID` 指定列表。主采集仍关闭全量作者同步和长文深取（`FINAGENT_ENABLE_AUTHOR_SYNC=false`、`FINAGENT_ENABLE_LONGFORM=false`），要求数据库已存在且不执行 schema 初始化或迁移。

主列表采集成功后，可按独立开关 `FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL=true` 与白名单 `FINAGENT_AUTHOR_BACKFILL_LIST`（逗号分隔，含 `@` 可省略）执行 `x-authors` 兜底回补：仅在工作日 `Asia/Shanghai` 非交易时段（禁止 `09:00–15:30`，覆盖 `09:15–11:35`、`12:55–15:05`）且避开 `07:30`/`20:00` 汇报高峰时运行，默认每轮最多 2 位、每位最近 50 条，按持久化游标轮转，间隔冷却 ≥3600s，并带单进程锁与连续失败熔断；`kaze` 后端不支持 `x-authors` 会安全跳过。所有跳过与结果以 `AUTHOR_BACKFILL_SKIP/DONE` 写入 `finagent-monitor-v3-ingest.log`，回补失败不影响主采集退出码。默认关闭；配置模板示例见 `references/com.nexalpha.finagent-monitor-v3-ingest.plist`。

Kaze 不可用时可显式设置 `FINAGENT_X_BACKEND=opencli FINAGENT_FALLBACK_REASON=kaze_unavailable`，日志会记录选择和原因；opencli 使用其自身认证方式。有效查询成功但没有新帖子时按成功完成（`fetched=0`）；通道错误仍以非零码退出，日志记录错误类别而不记录凭据。每次重扫最近列表，按已有 `(source, source_post_id)` 唯一约束去重，无法补齐超过抓取上限的缺口。

## 内容评估与精选入库

```bash
# 只读评估；不改 fact-store 或 INVESTRAG
python3 scripts/finagent-content-review.py --limit 30 --since-hours 24

# 缓存摘要及原文段落依据；只写 fact-store
python3 scripts/finagent-content-review.py --limit 30 --since-hours 24 --apply

# 预览研究去向（内容、来源和完整性门，不按旧 score 门）
python3 scripts/fact_signal_invest_analyzer.py --dry-run --json --limit 20

# 选中研究才写；首次验证必须使用隔离 DB/KB/runtime
FINAGENT_DB_PATH=/path/to/isolated.db \
INVESTRAG_ROOT=/path/to/isolated-kb \
FINAGENT_WORKFLOW_DB=/path/to/isolated-workflow.db \
python3 scripts/fact_signal_invest_analyzer.py --apply --json
```

LLM 沿用现有 OpenAI-compatible 客户端，在 `$HOME/.finagent/.env` 配置；变量见 `.env.example`。网页请求不调用模型；生成报告时每轮最多补评估 5 条，受控回填默认最多 30 条。未配置模型或模型调用失败标记 `model_unavailable` 并待重试；`purpose` 枚举错误仅纠正重试一次，仍不合规标记 `schema_violation` 并待审。模型响应保存在本机 `~/.finagent/logs/llm-responses.jsonl`（0600，5 MiB × 4，含研究原文相关信息）；正文不全、缺论证/条件时待审，原文摘录不会冒充完成摘要。研究日期只采原文明示信息，不用转发日期代替。核验扫描遇到无法解析的卡片 frontmatter 时，在 verify 产物 `gaps` 中记录路径及错误并跳过该卡；对应无法核验的实体仍为 T3，不降低研究或升格门槛。

入库复用已安装 `investrag-workflow` 的状态机和账本，通过本地 `finagent-workflow-runner.py` 固定 KB 与 runtime 根，完整保存原文、核对已有 KB 身份、抽取、研究归档、知识比对、Signal/Memory 决定和日志。`FINAGENT_WORKFLOW_DIR` 可定位该已安装技能。`--apply` 的来源队列和失败重试不依赖旧 `/tmp` 游标；新源按 lookback 加入，已选中失败项不随窗口过期丢失。

定时入口 `finagent-invest-analyze.sh` 使用 `--new-only`：数据库保存持久 UUID、SQLite `user_version` 与已见最大 raw ID，边界文件保存相同身份、最大 ID 与起始 ID；UUID 或版本不符、最大 ID 回退时停止。首次迁移旧的设备号/inode 边界需 `--apply`，保留原始边界并记录旧身份及迁移时最大 ID；迁移前必须备份数据库与边界并人工确认连续性。旧边界没有 UUID 和历史最大值，首次迁移不能独立证明同库或排除高于边界的历史回退；UUID 会随数据库备份一起复制，也不能区分克隆。预览不迁移、不写入。之后只处理边界之后已生成 `fact_signals` 的事件，失败项跨次重试。默认每次最多 20 条，不自动推送。

**来源处理完成和正式知识升格分开计数。**当前自动路径只处理单一来源：核验只锚定已有公司身份，观点和经营数值仍未独立核实；缺少交叉证据时明确记录不改主档、不创建新实体、不生成 Signal/Memory。不会用 evidence 占位文件冒充卡片更新。正式主档合并与多来源升格继续由现行 INVESTRAG 工作流按证据执行；本版本不自动裁决冲突或伪造升格。

返回码：0 表示预览完成或本批选中来源已处理，2 表示有待审/受阻项或同库分析器正在运行。JSON 提供 `accepted_research/completed_sources/formal_promotions/pending_retry`、逐项理由及产物路径。`--push` 仅显式发送完成来源的终态摘要；不改现有调度频率或渠道。

## 回归验证

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
python3 -m unittest discover -s scripts/tests -p 'test_*.py'
python3 -m unittest discover -s scripts/v3/tests -p 'test_*.py'
python3 -m unittest discover -s dashboard/tests -p 'test_*.py'
node --check dashboard/static/dashboard.js
bash -n scripts/finagent-invest-analyze.sh
```

`tests/` 验证公开内容 CLI；`scripts/tests/` 覆盖队列及真实 harness 的临时 KB 运行（未安装 harness 时对应集成项明确跳过）；其余保留核心与 Dashboard 回归。测试不指向生产库。

## 当前入口

- **Agent 操作指南**: `AGENTS.md`（约束、默认 env、工作流、排障）
- **Slash 技能手册**: `SKILL.md`（`/finagent-monitor`）
- CLI: `python3 scripts/finagent-monitor-v3.py`
- 调度: `bash scripts/finagent-monitor-v3-scheduler.sh auto`
- 主文档: `scripts/v3/README.md`
- launchd: `references/com.nexalpha.finagent-monitor.v3.plist`

## 当前目录

```text
finagent-monitor/
├── scripts/
│   ├── finagent-monitor-v3.py
│   ├── finagent-feedback-v3.py
│   ├── finagent-monitor-v3-scheduler.sh
│   ├── finagent-monitor-v3-healthcheck.sh
│   ├── ops/
│   └── v3/
├── references/
│   └── com.nexalpha.finagent-monitor.v3.plist
└── scripts/v3/data/portfolio.sample.json

运行数据库、报告、日志、导出、归档与反馈状态位于 `$HOME/.finagent/`。
```

## 快速使用

```bash
python3 scripts/finagent-monitor-v3.py \
  --sources bird \
  --mode intraday
```

```bash
bash scripts/finagent-monitor-v3-scheduler.sh auto
```

## Dashboard

本地观察台（投资讯息、分析复盘、博主管理与 Trace Detail；查询只读，博主页支持显式同步）：

```bash
cd skills-unified/01-investment/finagent-monitor
python3 dashboard/app.py
# 或指定库：python3 dashboard/app.py --db-path "$HOME/.finagent/finagent_monitor_v3.db"
```

打开 `http://127.0.0.1:8766`。

说明：
- Dashboard 查询只读；「同步最新推文」会调用现有 `x-authors` 管线入库，不直接改写评分或报告
- 默认读取 `$HOME/.finagent/finagent_monitor_v3.db`，报告位于 `$HOME/.finagent/reports/`
- 默认「最新情报」任务显示相关内容，不要求已生成 Signal 或达到60分；管理筛选仍可显式指定分数和形态
- 四个任务入口：最新情报、重点博主最近相关观点、公司/产业研究、市场观点；卡片优先展示摘要、对象、作者时间和原文直达
- 右侧直接阅读已采集正文，Trace 折叠；研究日期未知时明确标注；市场观点按主题对照，不将转载数量视为独立共识
- 有用/无用/中性反馈通过显式同源 POST 保存；未评分原文使用独立 raw_feedback，不伪造 signal_id
- 「博主管理」按 FinAgent List 已入库历史聚类，展示专业度拆分、画像、链路覆盖和补采建议；不把已入库范围误称为 X 全量发帖
- 博主详情的「同步最新推文」按 `x-authors` 拉取近 72 小时、最多 100 条 / 3 页，后台入库后轮询任务状态并刷新画像

### Dashboard 系统服务

macOS 使用用户级 launchd 管理 Dashboard：

```bash
bash scripts/finagent-dashboard-service.sh install
bash scripts/finagent-dashboard-service.sh status
bash scripts/finagent-dashboard-service.sh restart
bash scripts/finagent-dashboard-service.sh stop
bash scripts/finagent-dashboard-service.sh uninstall
```

服务默认监听 `http://127.0.0.1:8766`，日志写入 `logs/finagent-dashboard*.log`，不需要 sudo。

## launchd

```bash
bash scripts/ops/switch_to_v3_launchd.sh
```

## 归档说明

历史 v1/v2 脚本与其配置保留在源仓库 `agent_knb` 的归档中，没有随源码迁入。当前运行归档写入 `$HOME/.finagent/archives/`。
