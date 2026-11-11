# 系统工程架构设计 (System Architecture)

> **定位**：阐明“先归档、再分主题复盘”工程体系在 `modeSkills` 单体仓库中的模块切分、数据拓扑、物理存储隔离与故障韧性设计。

---

## 一、系统总体架构与四大核心模块

整个体系遵循**高内聚、低耦合、单一职责（SRP）**与**管道化架构（Pipeline Architecture）**。每个模块均为独立的 Claude Code 技能或命令行工具，彼此之间仅通过结构化机器契约（JSON/JSONL）通信，**绝对禁止跨层直接读写其他模块的内部私有表或私有缓存**。

```text
外部事实源（同花顺 / 多端 Agent 会话 / Grok Bot / 交易所公开行情）
      │
      ▼
┌─────────────────────────────────────────────────────────────┐
│ 1. portfolio-sync (skills-unified/01-investment/)           │
│    职责：只读采集账本流水，维护本地 SQLite，双向对账，安全发布   │
└──────────────────────────────┬──────────────────────────────┘
                               │ 机器契约：reconciliation.json / trades.json / snapshots.json
┌──────────────────────────────▼──────────────────────────────┐
│ 2. agent-archive (skills-unified/03-agent-framework/)       │
│    职责：多端对话原样保全，切点/时区/脱敏治理，暴露统一元数据清单  │
└──────────────────────────────┬──────────────────────────────┘
                               │ 机器契约：manifest.json / sessions.json / decisions.json
┌──────────────────────────────▼──────────────────────────────┐
│ 3. invest-review (skills-unified/01-investment/)            │
│    职责：深度复盘引擎。核验数据门，计划vs执行对照，四维归因， │
│          组合穿透，AI 建议审计，生成 INVESTRAG 规范报告     │
└──────────────────────────────┬──────────────────────────────┘
                               │ 产出：trade_review.md / candidate_rules.json
┌──────────────────────────────▼──────────────────────────────┐
│ 4. rule-evaluator (skills-unified/03-agent-framework/)      │
│    职责：经验进化闭环。机械规则变 CI 门禁，交易规则跑历史样本，│
│          未经验证绝不固化为长期规范                         │
└─────────────────────────────────────────────────────────────┘
```

---

## 二、模块职责与接口边界

### 模块 1：`portfolio-sync`（账本同步与对账总线）
- **所在目录**：`skills-unified/01-investment/portfolio-sync/`
- **输入**：同花顺 OpenCLI 投资账本只读接口（`tzzb`）、远端 Supabase 投影。
- **输出**：`portfolio.sqlite`、标准 `reconciliation.json`、安全上链发布批次。
- **核心职责**：
  1. **本地事实源维护**：将每日成交与持仓快照落库至 `~/.local/share/investrag-portfolio/portfolio.sqlite`；
  2. **双向只读对账**：比对本地 outbox 最大序号与当前游标，比对本地成交与远端 `portfolio_publication.events`，暴露真实积压与冲突；
  3. **单向安全发布**：仅在对账无争议且用户授权下，向 Supabase 发布白名单安全字段，严禁泄露密钥、总资产与完整账号。

### 模块 2：`agent-archive`（全源对话原子保全系统）
- **所在目录**：`skills-unified/03-agent-framework/agent-archive/`
- **输入**：`~/.pi/agent/sessions`、`~/.workbuddy/projects`、`~/.qoder/projects`、`~/.codex/sessions`、`~/Library/Application Support/Grok Bot/sand-client-persistence/*.blob`、OneMemory SQLite。
- **输出**：`Wiki/raw/transcripts/agent-dialogues/YYYY-MM-DD/`、`manifest.json`。
- **核心职责**：
  1. **时间窗口计算**：以 IANA 本地时区零点换算 UTC 半开区间 `[start, end)`；
  2. **多端原生适配**：支持 Pi、Workbuddy、Grok Bot 等不同数据格式的原子读取与结构化解析；
  3. **已知凭据正则脱敏**：屏蔽 Bearer、sk-、omhg_、URL 凭据、登录二维码参数等；
  4. **版本化原子发布**：使用 Generation 临时目录，整代校验通过后原子切换指针，发布 `manifest.json`。

### 3. 模块 3：`invest-review`（分主题深度复盘引擎）
- **所在目录**：`skills-unified/01-investment/invest-review/`
- **输入**：`reconciliation.json`、`manifest.json`、交易所公开行情（`westock-data`、`iwencai-unified`）。
- **输出**：`01_sources/research/daily/<DATE>/trade_review.md`、`holdings.json`、`candidate_rules.json`。
- **核心职责**：
  1. **数据质量门判定**：若对账未通过、快照日期未确认或来源覆盖为 `unproven`，强制输出 `结果：N/A（数据不可对账）`；
  2. **计划 vs. 实际执行核对**：将当日所有成交与 Agent 对话中的建议做逐笔语义匹配，标记执行状态；
  3. **四维收益与风险归因**：解耦市场 Beta、行业 Beta、个股 Alpha、仓位择时损益与交易费用；
  4. **组合风格穿透**：计算单股集中度、风格板块重叠度、机动现金流缓冲；
  5. **AI 建议质量审计**：审查当日 Agent 是否使用过期数据、是否有主力控盘假定、是否有无依据支撑阻力。

### 4. 模块 4：`rule-evaluator`（经验进化与规则检验流水线）
- **所在目录**：`skills-unified/03-agent-framework/rule-evaluator/`
- **输入**：`candidate_rules.json`、历史数据集。
- **输出**：CI 配置（`.github/workflows/`）、Playbook 案例更新、回测报告。
- **核心职责**：
  1. **机械类规则**：自动转化为静态检查脚本、Pre-commit 或 CI 阻塞门禁；
  2. **统计/交易类假设**：转交量化回测管线在固定样本窗口进行统计检验，达标前保持 `candidate`，不进入交易指令；
  3. **经验淘汰机制**：对长期失效、条件变化或导致误报的规则自动发出降级/废弃预警。

---

## 三、物理存储隔离与安全边界

为确保数据隐私与金融安全，系统实行严格的**物理与权限分级隔离**：

```text
┌─────────────────────────────────────────────────────────────┐
│ 私有本地机密层 (Local Private Tier)                         │
│ • 路径：~/.local/share/investrag-portfolio/ (权限 0700)      │
│ • 文件：portfolio.sqlite (权限 0600)                        │
│ • 约束：物理位于 Git 仓库外，严禁提交，严禁输出密钥/账户明细 │
└─────────────────────────────────────────────────────────────┘
                              │ 仅白名单脱敏字段通过离线 SQL 发布
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ 远端受控发布层 (Supabase TradingBot)                        │
│ • 项目：zedehsvacuononzgwvkk                                │
│ • 表：portfolio_publication.events 等                       │
│ • 约束：必须启用 RLS（行级安全），仅允许认证写入，拒绝公网直写│
└─────────────────────────────────────────────────────────────┘
                              │ 只读查询投影
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ 知识库私有留痕层 (Local Workspace Git-Ignored)              │
│ • 路径：Wiki/raw/transcripts/agent-dialogues/ (在 .gitignore)│
│ • 约束：全量保留对话原貌与思考过程，正则脱敏，仅留存本机    │
└─────────────────────────────────────────────────────────────┘
                              │ 提炼脱敏分析与回流
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ 知识库公开交付层 (Tracked Knowledge & Reports)              │
│ • 路径：01_sources/research/daily/、Wiki/projects/          │
│ • 约束：仅包含经核验的研究复盘、归因数据、架构规范，无凭据  │
└─────────────────────────────────────────────────────────────┘
```

---

## 四、故障隔离与降级机制（Resilience Design）

系统设计遵循**“安全失败（Fail-Safe）”**原则，任何上游不可用均有明确状态与降级路径：

1. **外部爬虫与监控服务熔断器（Circuit Breaker）**：
   - 针对 `douyin-monitor` 等依赖外部网络的服务，设置错误阈值：连续 3 次返回 `502 ENETUNREACH` 或无网络错误，自动熔断挂起任务 12 小时，并聚合发送单条异常告警，杜绝无意义重复重试浪费 Token 与计算资源。
2. **外部行情源离线 Mock 兜底（Offline Fixture Injector）**：
   - 热力图分时接口与 K 线模块在开发和验证阶段，内置标准离线测试数据包（`fixtures/`）；当外部上游（如腾讯分钟接口）报 502 时，前端明确呈现“上游网络异常、显示缓存/离线演示数据”，保障整体验收不被阻塞。
3. **数据不可对账的优雅降级（Graceful Degradation to N/A）**：
   - 账本数据存在缺口或冲突未解时，严格停留在 `结果评价：N/A`，允许过程评分与事实流水继续展示，不因为单项缺失导致全天复盘崩溃。
