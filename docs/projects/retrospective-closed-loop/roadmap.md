# 分阶段实施路线图 (Engineering Roadmap)

> **定位**：定义从 Phase 0 到 Phase 3 的所有工单细则（Tickets）、依赖拓扑（Blocking Edges）、通过标准与执行约束。

---

## 一、全周期实施路线图概览

```text
Phase 0：账本对账与安全基准（P0 基础）
  ├── Ticket 0.1：portfolio-sync 增加自动化双向对账 CLI (reconcile)
  └── Ticket 0.2：Supabase portfolio_publication 4 表 RLS 与权限加固
        │
        ▼
Phase 1：阶段一·数据收集与多源证据沉淀
  ├── Ticket 1.1：agent-archive 正规化移入 modeSkills 接入 Harness
  ├── Ticket 1.2：agent-archive 内置 Grok Bot 本地 Persistence 适配器
  ├── Ticket 1.3：Qoder 结构性事件时间戳启发式补齐与归日算法
  └── Ticket 1.4：归档发布版本化 (Generation Versioning) 与原子切换
        │
        ▼
Phase 2：阶段二·分主题深度复盘引擎
  ├── Ticket 2.1：invest-review 强制前置数据对账质量门
  ├── Ticket 2.2：构建“计划 vs. 实际执行”逐笔匹配器 (Plan-Execution Matcher)
  ├── Ticket 2.3：四维收益与风险归因计算模块 (Attribution Engine)
  ├── Ticket 2.4：组合风格穿透与机动流动性评估器
  └── Ticket 2.5：AI 建议质量与偏误审计器 (AI Advice Auditor)
        │
        ▼
Phase 3：经验闭环与持续学习机制
  ├── Ticket 3.1：候选规则沉淀契约与结构化抽取 (CandidateRule)
  ├── Ticket 3.2：规则分级转化流水线 (机械门禁 vs 统计回测 vs 认知案例)
  └── Ticket 3.3：跨周期复盘聚合仪表盘 (Weekly/Monthly Meta-Review CLI)
```

---

## 二、工单详细规范与验收标准 (Ticket Specifications)

### Phase 0：账本对账与安全基准（P0 基础）

#### Ticket 0.1：`portfolio-sync` 增加自动化双向对账 CLI（`reconcile`）
- **所属模块**：`skills-unified/01-investment/portfolio-sync/`
- **依赖关系**：无（首要前置）
- **核心实现**：
  - 在 `scripts/portfolio_sync.py` 增加子命令 `reconcile`；
  - 只读扫描本地 SQLite：读取 `portfolio_sync_state.cursor`、`publication_outbox` 最大序号、`observed_trades` 当日条数；
  - 只读查询远端 Supabase：获取 `portfolio_publication.events` 的最新序号与当日事件数量；
  - 生成结构化 `reconciliation.json`（定义见 `contracts.md`），明确指出未推进游标的积压记录条数（如 11-06 滞留的 33 笔）；
  - **红线**：对账命令为纯只读操作，严禁在对账时修改本地游标或执行发布。
- **验收标准**：
  - 运行 `python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" reconcile` 能准确输出当前两端状态与差异清单；
  - 针对无差异、远端滞后、本地冲突三种状态编写单元测试，`pytest tests/test_portfolio_sync.py` 100% 通过。

#### Ticket 0.2：Supabase `portfolio_publication` 4 表 RLS 与权限加固
- **所属模块**：`skills-unified/01-investment/portfolio-sync/`
- **依赖关系**：Ticket 0.1
- **核心实现**：
  - 编写 DDL 安全加固脚本 `scripts/migrations/002_enable_rls.sql`；
  - 为 `events`、`settings`、`staging`、`quarantined_events` 四张表执行 `ENABLE ROW LEVEL SECURITY;`；
  - 配置 Policy：允许 `service_role` 读写，允许绑定的 `publication_domain` 读写，严格禁止 `anon` 匿名角色直接扫描或修改；
  - 在受控测试环境中验证加固前后的访问拦截行为。
- **验收标准**：
  - 使用 Supabase `anon_key` 执行查询直接报错拒绝，使用管理凭据正常执行；
  - 本地测试套件完成全流程模拟验证。

---

### Phase 1：阶段一·数据收集与多源证据沉淀

#### Ticket 1.1：`agent-archive` 正规化移入 `modeSkills` 接入 Harness
- **所属模块**：`skills-unified/03-agent-framework/agent-archive/`
- **依赖关系**：无
- **核心实现**：
  - 将 `agent_tech/scripts/agent_archive/` 完整迁入 `modeSkills` 单体库；
  - 配置 `pyproject.toml`、`SKILL.md`，将其注册入 `control-plane/registry.json` 与 `skills.lock.json`；
  - 运行 `control-plane` 校验与依赖锁定。
- **验收标准**：
  - 运行 `./scripts/skill_harness.py test mode/agent-archive` 全绿通过。

#### Ticket 1.2：`agent-archive` 内置 Grok Bot 本地 Persistence 适配器
- **所属模块**：`skills-unified/03-agent-framework/agent-archive/`
- **依赖关系**：Ticket 1.1
- **核心实现**：
  - 在 `native_adapter.py` 中新增 `GrokBotAdapter`；
  - 只读扫描 `~/Library/Application Support/Grok Bot/sand-client-persistence/*.blob`；
  - 结构化提取 `value.entries`，支持毫秒时间戳 `timestampMs` 的当地时区转换；
  - 正则脱敏已知凭据（`crsr_`、webhook url、二维码参数）；
  - 输出 `native_grokbot/` 目录并纳入 `manifest.json` 覆盖层统计。
- **验收标准**：
  - 运行 `python3 cli.py --date 2026-11-06 --dry-run` 能准确统计出 Grok Bot 67 条记录，正式导出文件哈希一致。

#### Ticket 1.3：Qoder 结构性事件时间戳启发式补齐与归日算法
- **所属模块**：`skills-unified/03-agent-framework/agent-archive/`
- **依赖关系**：Ticket 1.1
- **核心实现**：
  - 针对 Qoder `active-leaf` 等无时间戳结构事件，编写基于前后邻居事件时序插值的保守归日算法；
  - 若前后时间戳跨越两个自然日，则标记为不可裁决；若前后均属于同一会话的明确日期窗口，则赋以内置推断时间并打上 `inferred_timestamp: true` 标记；
  - 无法推断的严格保留为 `unassignable_timestamp_count`。
- **验收标准**：
  - 历史 11-06/11-07 导出中，Qoder 每日可解析有效记录提升，缺口数据真实收敛。

#### Ticket 1.4：归档发布版本化（Generation Versioning）与原子切换
- **所属模块**：`skills-unified/03-agent-framework/agent-archive/`
- **依赖关系**：Ticket 1.2, 1.3
- **核心实现**：
  - 重构 `writer.py`：导出时不直接写入最终目标目录，而是先写入 `tmp_generation_<uuid>/`；
  - 全量文件写入完毕、复算 sha256 清单一致后，执行目录原子重命名（`os.replace`）或切换最新符号链接；
  - 中途异常崩溃时自动清理临时目录，确保外部读取者永远只能看到自洽的整代快照。
- **验收标准**：
  - 模拟写入过程中硬中断，目标目录保持上一版本完整，不留下碎片文件。

---

### Phase 2：阶段二·分主题深度复盘引擎

#### Ticket 2.1：`invest-review` 强制前置数据对账质量门
- **所属模块**：`skills-unified/01-investment/invest-review/`
- **依赖关系**：Ticket 0.1
- **核心实现**：
  - 复盘启动前，执行 `portfolio-sync reconcile`；
  - 若对账报告中 `unacknowledged_trades > 0` 或 `is_reconciled == false`，阻断结果评价逻辑；
  - 在 `trade_review.md` 首节明确输出对账差异告警，结果评价固定为 `结果：N/A（对账未完成）`。
- **验收标准**：
  - 单元测试模拟 11-06 状态，复盘自动触发 N/A 门禁并输出缺失 33 笔待发布流水告警。

#### Ticket 2.2：构建“计划 vs. 实际执行”逐笔匹配器（Plan-Execution Matcher）
- **所属模块**：`skills-unified/01-investment/invest-review/`
- **依赖关系**：Ticket 2.1
- **核心实现**：
  - 编写 `scripts/plan_matcher.py`；
  - 解析当日对话中涉及交易的上下文（通过 AST/正则抽取带有证券代码、买卖方向、计划点位的语句）；
  - 对比本地 SQLite 当日全部 `observed_trades`，计算语义匹配度；
  - 分流输出四象限事实：已执行建议、偏离建议、未执行建议、即兴交易（无事前记录）。
- **验收标准**：
  - 测试用例覆盖 11-06 对话与 15 笔成交，准确识别出“尾盘建议减仓尚水智能未执行”与当日真实成交的归属。

#### Ticket 2.3：四维收益与风险归因计算模块（Attribution Engine）
- **所属模块**：`skills-unified/01-investment/invest-review/`
- **依赖关系**：Ticket 2.2
- **核心实现**：
  - 接入 `westock-data` 与 `iwencai-unified`；
  - 实现四维归因数学模型：
    $$\Delta P = R_{\text{market}} + R_{\text{sector}} + R_{\text{alpha}} + R_{\text{timing}} - \text{Costs}$$
  - 分离市场 Beta（大盘跌幅）、行业共振收益、个股 Alpha、日内择时收益及规费摩擦。
- **验收标准**：
  - 提供单日组合损益的四项分拆柱状数据，总和与净值变动对齐误差小于 0.1%。

#### Ticket 2.4：组合风格穿透与机动流动性评估器
- **所属模块**：`skills-unified/01-investment/invest-review/`
- **依赖关系**：Ticket 2.1
- **核心实现**：
  - 穿透分析持仓标的的板块集中度（如创业板高贝塔敞口比例）；
  - 评估现金可用率；当现金低于 5% 且高贝塔股票占比超过 80% 时，触发“流动性踩踏风险”标签。
- **验收标准**：
  - 针对 11-05 收盘持仓快照（长盈、尚水、利亚德、凡拓），准确报警“创业板成长风格极端集中且零现金”。

#### Ticket 2.5：AI 建议质量与偏误审计器（AI Advice Auditor）
- **所属模块**：`skills-unified/01-investment/invest-review/`
- **依赖关系**：Ticket 2.2
- **核心实现**：
  - 自动审计当日 Agent 回复：检查是否存在引用过期快照、假定主力控盘、未经证实给出强支撑位、将单因子温度分冒充完整分数等现象；
  - 输出 `ai_advice_audit` 报告段落。
- **验收标准**：
  - 能够自动检出 11-06 盘中回答中“大盘温度 29.9 分当时其实已降级为仅指数因子”的口径偏误。

---

### Phase 3：经验闭环与持续学习机制

#### Ticket 3.1：候选规则沉淀契约与结构化抽取（`CandidateRule`）
- **所属模块**：`skills-unified/03-agent-framework/rule-evaluator/`
- **依赖关系**：Ticket 2.5
- **核心实现**：
  - 规范结构化候选规则输出格式（见 `contracts.md`），统一收集至 `memory/candidate_rules.json`。

#### Ticket 3.2：规则分级转化流水线
- **所属模块**：`skills-unified/03-agent-framework/rule-evaluator/`
- **依赖关系**：Ticket 3.1
- **核心实现**：
  - **机械规则**自动生成/更新静态脚本与 CI 检查点；
  - **统计规则**自动封装为回测任务，关联样本区间进行实证检验。

#### Ticket 3.3：跨周期复盘聚合仪表盘（Meta-Review CLI）
- **所属模块**：`skills-unified/01-investment/invest-review/`
- **依赖关系**：Ticket 3.2
- **核心实现**：
  - 支持 `python3 -m invest_review.meta --week 2026-W45`，聚合整周数据输出风格迁徙图、归因分解表与规则采纳率。

---

## 三、工程实施规约与质量门禁

1. **工作区隔离**：每个 Ticket 必须使用独立 Git Worktree（`orca worktree create` 或 `git worktree add`），分支遵循 `feat/<ticket-id>-<slug>`。
2. **测试驱动（TDD）**：先编写测试复现缺陷或定义输入输出，再编写实现代码，禁止未经验证直接提交。
3. **两轴代码审查**：任何合并至集成分支或 main 的变更，必须运行由独立 Reviewer 签发的 Spec 轴与 Standards 轴审查报告。
