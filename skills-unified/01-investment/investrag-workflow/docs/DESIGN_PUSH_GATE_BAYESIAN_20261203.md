# INVESTRAG 可拆卸可配置推送门禁与贝叶斯迭代设计文档

- **日期**：2026-12-03
- **评审与审批状态**：**本设计已过 EGM 盲审（拔刺 22 条）+ owner 已批 Q1–Q4（2026-12-03）**，设计由 `design-spec` 维护，实现由 `nexAlpha` 负责并随 v1 PR 一起提交入库
- **目标仓库与技能目录**：`modeSkills` → `skills-unified/01-investment/investrag-workflow`
- **基准代码**：`main`（`76cb53f4b`，已 squash 合入 `fix/writer-fail-closed-cache-env`，PR #194；v1 基线已就绪）
- **现行方法论依据**：`~/INVESTRAG/03_memory/frameworks/framework_20261203_推文三层处理_真值传播可交易性.md`（v1.2，active）、`~/INVESTRAG/00_meta/rules/signal_auto_feishu_push_bplus.md`
- **覆盖范围**：将推送闸重构为极简、可拆卸、可配置、可观测的门禁模块（2 个扁平模块），厘清盘中数据源与口径边界，并给出小样本安全、诚实可控的贝叶斯迭代机制（v1 → v2 → v3）。
- **边界声明**：仅出设计文档与接口契约，**不写实现代码**；门禁只输出「拦（`veto`）/ 延（`defer`）/ 放（`allow`）」，**不做投资建议、不写买卖指令、不改写 L1 评级或事实结论**。

---

## 1. 问题与约束

### 1.1 要解决的问题与盘中数据实测结论

1. **硬编码难以演进**：当前 `feishu_signal_pusher.py`、`price_status_writer.py`、`gray_adjudicator.py`（合计约 560 行）把三态阈值、数据源和判定动作写死在函数体内；任何切源、灰度、调参或单规则下线都要改代码发版，且缺少结构化判定日志。
2. **正面回答「盘中数据是否可得」（2026-12-03 实测结论）**：
   - **盘中数据完全可得**：腾讯分时 `ifzq.gtimg.cn/appstock/app/minute/query`、腾讯实时快照 `qt.gtimg.cn/q={tcode}`、东财实时快照 `push2.eastmoney.com/api/qt/stock/get` 均可返回实时盘中数据。
   - **根因不是“取不到数据”，而是“算法与口径错了”**：拿盘中未收盘部分量除以昨日全天量（`v/pv`）会系统性偏低（11:27 拓荆科技 `688072.SH` 实测：`v/pv = 0.483`，而东财 `f50` 与腾讯快照第 49 字段均已按已开市时间折算为 **`0.87`**）。
   - **两项关键实测补正（防止上线踩坑）**：
     1. **严禁跨口径静默混拼（已复算证实）**：东财 `f50` 与腾讯快照 `[49]` 是**相对过去 5 个交易日平均每分钟量**的折算量比（master 复算：今日每分钟量 ÷ 5 日均每分钟量 = `0.895 ≈ f50 0.87`，证实 5 日口径），而 v1.2 实证（n=23）标定的是 `v/pv`（相对 T-1 单日）和 `v20`（相对 20 日均量）；且 A 股 `09:30–10:00` 早盘呈 U 型放量，直接套用会导致早盘系统性误拦。盘中必须使用独立的 5 日量比阈值与早盘保护窗，**严禁与 1 日 `v/pv`、20 日 `v20` 混用**。
     2. **东财单源不稳定，必须主备回退**：同日 11:39 同机复测 `push2.eastmoney.com` 触发 `RemoteDisconnected` 断连，而腾讯快照 `qt.gtimg.cn` 秒回且同时自带实时价 `[3]`、昨收 `[4]`、涨跌幅 `[32]`、涨停价 `[47]`、跌停价 `[48]` 与同口径实时量比 `[49] = 0.87`（无需近似即可精确判封板）。
3. **小样本下的诚实迭代**：v1.2 阈值仅基于 23 个标的（20cm 18 条、主板 5 条，且全库目前 `has_price_status = 0`）。需要“先稳定跑、沉淀观测、后续用贝叶斯收缩思路辅助调参”的机制，同时严防小样本过拟合与市场周期非平稳误导。

### 1.2 不可动边界

| 维度 | 不可动红线 | 依据 |
| :--- | :--- | :--- |
| **动作红线** | 门禁仅输出 `allow` / `defer` / `veto`；绝不生成投资建议、买卖指令或改写 L1 `rating` / `fact_status` 事实等级 | `framework_20261203`、`AGENTS.md` |
| **准入隔离** | **评级准入（`>= B+`）不可被门禁总开关、`dry_run` 或灰度旁路**；未达标信号直接跳过，绝不因关闭门禁或灰度让 C/D 级信号刷屏飞书群，也不浪费外部行情请求 | `signal_auto_feishu_push_bplus.md` |
| **默认行为等价** | v1 默认配置下，对现行已覆盖的 23 实证样本与合法 `signal_targets` 推文信号与 v1.2 行为 100% 等价；经 owner 拍板纳入 v1 的预期缺陷修复（补 `A+`、兼容 `grade` 字段、复用 #191 `lark-cli` 降级通道、补 `companies` fallback、动态 K 线根数、修复周末/长假超时、`gray_vr_chg_le: null` 修 20cm 非单调漏洞）显式单列；飞书首行展示 `price_status` 暂缓（`deferred, 待 v2`）不改 v1 外发消息格式 | 向后兼容、无隐蔽变更 |
| **Dry-Run 零副作用** | `dry_run` 模式或灰度未命中桶时，**严禁改写 Signal Markdown frontmatter（不写 `price_status`/`fact_status`/`.pending-gray`）**，仅记录决策日志 | 防止影子模式污染真实状态 |
| **零新重依赖 & 零 KB 污染** | 仅用 Python 标准库 + 既有 `requests`（配置默认 JSON 零依赖，PyYAML 可选）；日志与配置落 Runtime 目录，不污染 `~/INVESTRAG/03_memory/` | `docs/HARNESS.md`、`launchd` 环境兼容 |

---

## 2. 现状与既有约定

### 2.1 分支与现行代码盘点

| 分支 / Commit | 实际状态 |
| :--- | :--- |
| `main`（`76cb53f4b`，**v1 基线已就绪**） | 已 squash 合入 `fix/writer-fail-closed-cache-env`（PR #194），具备：① `feishu_signal_pusher.py` fail-closed 落盘 `price_status: gray` + `price_status_source: fail_closed` + `.pending-gray` 旁路文件；② `gray_adjudicator.py` 回收 `.pending-gray` 与 `lark-cli` 降级通道（#191）；③ `price_status_writer.py` 进程内 K 线缓存、前三种 `signal_targets` 解析、盘中 `< 15:00` 只用已收盘 bar（当日未收盘判 `gray`）。尚留存下方 D1–D6 待 v1/v2 收敛。 |

> **基线结论（Q1 已决）**：`fix/writer-fail-closed-cache-env` 已合入 `main`（`76cb53f4b`），v1 开发直接基于当前 `main` 开分支即可。

### 2.2 426 条真实 Signal 底数与 6 处必须覆盖的已知缺陷

| # | 位置（分支:符号） | 实盘 / 源码事实 | 本设计覆盖方式 |
| :---: | :--- | :--- | :--- |
| **D1** | `main(76cb53f4b): parse_targets`、`gray_adjudicator.py:33` | 全库 426 条 Signal 标的分布：flow `{code:...}` **6 条**、block `code:` **15 条**、`companies:` 纯文本 **164 条**、无标的 241 条。现实现只读 `signal_targets` 且 `gray_adjudicator` 仍只认 `{code:...}` | 共享 `build_signal_context` 按 **Fallback（优先 `signal_targets`，为空时再回退 `companies`）** 解析全部 4 种写法，pusher 与 `gray_adjudicator` 共用（避免合并 `companies` 导致主题信号挂 10 家公司放大误杀） |
| **D2** | `main: gray_adjudicator.py:40` `fetch_kline` | 写死 `n=30` 根日 K，老信号或历史回测缺失 `signal_date` 对应 bar 误判假性 `gray` | 共享 `MarketDataProvider` 动态计算 `n = min(max(30, est_trading_days + 25), 500)` |
| **D3** | `main: feishu_signal_pusher.py:231` | 正则匹配 `A+`，但 L231 写死 `tier not in ("B+", "A", "A-")` **实际拦截了 `A+`**（违背 `signal_auto_feishu_push_bplus.md:19`）；仅认 `signal_tier`/`rating` 未兼容 `grade`（全库 250 条）；`feishu_signal_pusher.py` 缺 `lark-cli` 降级通道；`gray_adjudicator.py:135` 补推仅认 `rating:` | **已决（Q2，v1 生效）**：统一前置准入为 `["B+", "A-", "A", "A+"]`，评级按 `signal_tier > rating > grade` 提取（`include_grade_field: true`）；`feishu_signal_pusher.py` 复用 #191 的 `lark-cli` 降级通道。飞书首行展示 `price_status` 标为 **`deferred, 待 v2`**（不改 v1 外发格式） |
| **D4** | `main: gray_adjudicator.py:56,113-115` | `age = (today - signal_date).days >= 2` 按**自然日**判超时——**周五的 `gray` 信号周一早上还没出新 K 线就被强制枪毙为 `reacting`**，春节/国庆等长假同样误杀；且缺 `date/targets` 时未检超时会永久卡死在 `gray` | 优先以基准指数（`sh000001`）或标的日 K 中 `bar_date > signal_date` 的**实际已收盘交易日数** `>= max_wait_trading_days` 判超时（天然兼容所有法定假日）；仅在行情不可得或无标的时回退“排除周末的工作日差”保守兜底，缺有效 A 股 targets 超期同样强制转 `reacting` |
| **D5** | `main: price_status_writer.py:38-41` | `20cm` 板块 `gray` 条件写了 `(vr > 2.0 and chg <= 5)`，导致 `20cm` 涨幅 `+6.0%`、量比 `2.5`（未达 `v20>2`）既不进 `7<chg<=12` 也不满足 `chg<=5`，反而判 `unreacted` 放行——**涨幅更高反而更宽松（非单调漏洞）** | **已决（Q4，v1 生效）**：默认将 `gray_vr_chg_le` 置为 `null` 彻底修复 20cm `(5%, 7%]` 非单调漏洞，旧单测同步更新（不固化漏洞）；v2 盘中规则同样无此上限，保证严格单调 |
| **D6** | `main: feishu_signal_pusher.py:47-53,248-256` | `framework_20261203:120` 允许宏大主题标 `price_status: unknown`，但代码未区分合法 `unknown` 与拼写错误（如 `reactng`），目前未知值均被放行；且全库 `has_price_status = 0`、无判定日志 | 显式区分 `allow_statuses: ["unreacted", "unknown"]` 与非法值处理策略 `invalid_status_action: "veto"`；建立只追加 JSONL 判定日志 |

---

## 3. 候选方案与取舍

| 决策点 | 选定方案 | 备选方案 | 取舍理由 |
| :--- | :--- | :--- | :--- |
| **A. 门禁管线与模块组织** | **A1：前置不可旁路准入（`tier >= B+` 短路）+ 有序可插拔业务门禁链（`market_reaction_gate` / `fact_guard_gate` 等，全量求值，保守聚合 `veto > defer > allow`），收口为 2 个扁平模块 `market_data.py` + `push_gate.py`** | A2：把 `tier_gate` 和 `source_scope_gate` 也塞进不短路责任链并拆 `gates/` 多层子包 | 防止关闭门禁/灰度让 C/D 级刷屏并避免给低级信号调行情 API；砍掉不具备拦截语义的 `source_scope_gate` 空壳；2 个扁平模块与现有 560 行代码体量匹配（KISS） |
| **B. 盘中量能数据源** | **B1：配置收敛为 2 态 `closed_bar_only` \| `intraday_snapshot`（用 `providers: ["tencent_qt", "eastmoney_f50"]` 配主备顺序）+ 早盘 `09:30–10:00` 保护窗 + 独立盘中 5 日量比阈值** | B2：直接用东财 `f50` 覆盖 `v/pv` 与 `v20`；或预造 4 种枚举含未落地分时 U 曲线 | 杜绝东财单源断连与 5 日/1 日/20 日跨口径混拼；腾讯快照 `[49]` 与东财 `f50` 同口径且自带涨停价 `[47]`；不提前画未验证的分时 U 曲线大饼 |
| **C. 配置格式与审计回滚** | **C1：单文件版本化配置（默认 JSON 零依赖，装有 PyYAML 时亦兼容 `.yaml`），带轻量审计头（`config_version`/`updated_at`/`updated_by`/`change_reason`），历史回滚走 Git 或文件备份** | C2：新建 SQLite 配置表；或在 Runtime 手造 `history/` 版本库引擎 | 避免 `launchd` 缺少 PyYAML 触发大面积 fail-closed；无 DB DDL；零重复造版本管理工具 |
| **D. 贝叶斯迭代路线** | **D1：滚动窗口（近 180 交易日）+ 同日同板块合并计 1 票的标准共轭 Beta-Binomial 收缩评估（纯离线脚本，仅评估灰区/温和放量争议带，不碰封板硬红线）+ 候选网格历史回放表 + 人工审阅改配置** | D2：运行时内置完整贝叶斯调参引擎 + 16 行配置超参 + 不完全 Beta 积分自动改阈值；或指数衰减伪计数（易触发稳态上限死锁与加权方差错配） | 坦诚直面 `n=23` 小样本、同日推文非 i.i.d. 与市场周期非平稳三大前提坑；用独立交易日数保证方差公式严格成立且无稳态死锁；离线现算不污染运行时配置与日志；绝不自动改生产阈值 |

---

## 4. 选定方案

选定 **A1 + B1 + C1 + D1**。放弃方案重开条件：仅当单板块闭环有效样本 `> 300` 条且跨越至少 2 个完整市场周期后，才评估连续贝叶斯优化；仅当有实证分时 U 曲线权重表后，再新增分时量比 Provider。

### 4.1 门禁执行流水线与状态迁移

```mermaid
flowchart LR
    Sig["Signal Markdown<br/>(step5 artifact)"] --> Ctx["build_signal_context<br/>(4种targets fallback + 来源 + 评级)"]
    Ctx --> Tier{"前置不可旁路准入<br/>tier ∈ allowed_tiers?"}
    Tier -- 否 --> Skip["跳过不推送<br/>不拉行情 / 不改 frontmatter"]
    Tier -- 是 --> Global{"global.enabled?"}
    Global -- false --> Bypass["final=allow (bypass)<br/>写决策日志 → 推飞书"]
    Global -- true --> Chain["有序可插拔 Gate 链（全量求值）<br/>1. market_reaction_gate<br/>2. fact_guard_gate (默认 off)"]
    Chain --> Agg["聚合器：veto > defer > allow<br/>(叠加 global.dry_run / rollout_pct / 单gate mode)"]
    Agg --> Patch{"允许写 frontmatter?<br/>推文 ∧ 原缺 price_status ∧ enforce"}
    Patch -- 是 --> WriteFM["写 price_status 三态 + fact_status<br/>(fail-closed 附 source 或 .pending-gray)"]
    Patch -- 否 --> Act
    WriteFM --> Act{"final_verdict"}
    Act -- allow --> Push["推飞书 + patch pushed: true"]
    Act -- defer --> Defer["不推送，记 push_gate_defer<br/>交 T+1 gray_adjudicator"]
    Act -- veto --> Veto["不推送，记 push_gate_veto"]
    Push & Defer & Veto --> Log["DecisionLogger.append<br/>追加 gate_decisions.jsonl (含真实 pushed)"]
```

关键执行规则：
1. **已有 `price_status` 幂等与非法值**：
   - `unreacted` / `unknown` → `allow`（不重算、不覆写；尊重宏大主题标 `unknown`）；
   - `gray` → `defer`；`reacting` / `overreacted` / `digested` → `veto`；
   - 其他非法拼写值 → 按 `invalid_status_action`（默认 `veto`）拦截并记告警，**不覆写原 frontmatter**。
2. **非推文来源隔离**：`ctx.source_kind != "tweet"` 且 `market_reaction_gate.tweet_only == true` 且原无 `price_status` 时，返回 `allow`（`reason: non_tweet_passthrough`），不调行情、不写字段。
3. **单层灰度与 Dry-Run 语义**：
   - 全局 `rollout_pct`（`0..100`，默认 `100`）：`bucket = int(sha256(f"{signal_id}:{rollout_salt}").hexdigest()[:8], 16) % 100`；`bucket < rollout_pct` 命中生效，否则整条业务门禁链降级为 `dry_run`（注：周均个位数信号的小流量阶段推荐优先用 `dry_run` 做全量影子对比，`rollout_pct` 留作高流量阶段按需启用）。
   - 单 Gate 的 `mode ∈ {"enforce", "dry_run", "off"}`：`off` 不执行；`dry_run` 照常求值记入 `shadow_verdict` 但对 `final_verdict` 贡献 `allow`；仅当 `global.enabled=true`、`global.dry_run=false`、命中灰度且 `gate.mode=="enforce"` 时，该 Gate 的 `defer`/`veto` 生效且允许执行 `frontmatter_patch`。
4. **Fail-Closed 落盘（三态全覆盖 + `.pending-gray`）**：
   - 正常 `enforce` 判定缺 `price_status` 的推文信号时，三态（`unreacted` / `gray` / `reacting`）均按既有 `price_status_writer` 约定落盘 `price_status` + 缺失时补写 `fact_status: unverified`；
   - 仅当 `enforce` 模式遇取数异常、缺标的/日期或 Gate 异常且 `global.fail_closed=true` 时，判定 `defer(gray)` 并写 `price_status: gray` + `price_status_source: fail_closed`（文件写入失败则写 `<signal_path>.pending-gray` 由 `gray_adjudicator.py` 回收）。

### 4.2 盘中数据源策略、时间窗与单调判定公式

强制所有时间判定使用 **`ZoneInfo("Asia/Shanghai")`（+08:00）**（修正现行 `feishu_signal_pusher.py` 用 UTC 的口径差）。

#### 时间窗分流表（假设信号日为 `signal_date`，当前北京时间 `now`）

| 条件 | `closed_bar_only`（v1 默认） | `intraday_snapshot`（v2 可切换） |
| :--- | :--- | :--- |
| `signal_date < today`（历史信号） | 腾讯日 K（动态 `n` 根，取 `<= signal_date` 最近已收盘 bar） | 同左（**绝不调实时快照**） |
| `signal_date > today` 或 (`signal_date == today` 且 `now < 09:30`) | `defer(gray)`（盘前无当日交易） | `defer(gray)`（防把昨收快照误当今日） |
| `signal_date == today` 且 `09:30 <= now < 10:00` | `defer(gray)` | `defer(gray)`（早盘 U 型放量保护窗） |
| `signal_date == today` 且 `10:00 <= now < 15:05`（含 11:30–13:00 午休） | `defer(gray)` | 按 `providers` 顺序拉实时快照（默认 `tencent_qt` → `eastmoney_f50`）；均失败落 `gray` |
| `signal_date == today` 且 `now >= 15:05` | 拉腾讯日 K；**必须校验 `bar_date == signal_date`**，未归档落 `gray` | 优先拉腾讯日 K（校验 `bar_date == signal_date`）；若未归档则回退实时快照，均失败落 `gray` |

#### 盘中 5 日量比三态判定公式（严格单调，无 `(5%, 7%]` 空洞）

对单个标的，记盘中涨跌幅 `chg`（百分数）、5 日折算量比 `vr_5d`、精确封板 `sealed = (limit_up > 0 and price >= limit_up * 0.995)`：
- **`reacting`**：`chg > reacting_chg_gt` 或 `sealed` 或 (`vr_5d > intraday_5d_reacting_vr_gt` 且 `chg > intraday_5d_reacting_chg_gt`)
- **`gray`**：不满足 `reacting`，且 (`chg > gray_chg_gt` 或 `vr_5d > intraday_5d_gray_vr_gt`)
- **`unreacted`**：其余

> 收盘口径（日 K `v/pv` + `v20`）沿用 v1.2 框架并经 Q4 拍板默认消除非单调空洞：`reacting = (chg > reacting_chg_gt) or sealed or (v20 > reacting_v20_gt and chg > reacting_v20_chg_gt)`；`gray = (gray_chg_gt < chg <= reacting_chg_gt) or (vr > gray_vr_gt and (gray_vr_chg_le is None or chg <= gray_vr_chg_le))`，其中默认 `gray_vr_chg_le: null`。

### 4.3 贝叶斯迭代与防过拟合设计（诚实小样本方案）

#### 先亮明三个统计前提边界（防伪精确）
1. **样本极稀缺**：目前全库 `has_price_status = 0`，实证基线仅 `n=23`（主板 5 条、全市场 `gray` 仅 2 条），短期内任何全自动调参必过拟合。
2. **非 i.i.d. 相关性**：同一交易日/同题材多条推文共享板块 Beta，不能把同日 5 条记录当 5 次独立伯努利试验。
3. **市场周期非平稳**：A 股主升浪与退潮期分布剧烈切换，无衰减累积历史样本会用上月牛市连板数据去放宽本月退潮期的防追高门槛。

#### 机制设计（全量放在 v3 离线脚本，零运行时负担）

1. **客观事后观测标签（仅在 `horizon == "T+3"` 收盘后计算，与 `framework_20261203:80` 对齐）**：
   - 仅统计有真实收盘走势的推文信号；多标的按确定性 tie-breaker（`reacting > gray > unreacted` → `chg_pct` 降序 → `vol_ratio` 降序 → `code` 升序）选定代表标的；同 `signal_id` 按首条有效 T+0 判定去重。
   - **`chased_drawdown`（追高回吐）**：满足任一 ① T+3 相对 T+0 收盘累计收益 $r_{0\to3} \le -5\%$；② $r_{-1\to0} > 0$ 且至 T+3 回吐超过 T+0 涨幅 50%（`retracement_ratio > 0.5`）；③ 连续 2 日缩量（`t1_vol_ratio < 0.7` 且 `t2_vol_ratio < 0.7`，或 `t2_vol_ratio < 0.7` 且 `t3_vol_ratio < 0.7`，与框架第 80 行“或”口径及回填表完全一致）。
   - **`valid_early_window`（有效早期窗口）**：非 `chased_drawdown` 且 $r_{0\to3} > +3\%$。
   - **`neutral`**：其余（不计入二元后验分母）。
   - **L3 不可动硬红线**：封板（`sealed=true`）与极端暴涨（`10cm > 9%` / `20cm > 15%`）**永不参与放宽评估**；贝叶斯后验只评估争议边界带（涨幅灰区、反应下沿、温和放量区）。

2. **滚动窗口 + 同日合并计 1 票的标准共轭 Beta-Binomial 收缩公式**：
   - 不在运行时日志写死 `bucket_id`；v3 离线脚本直接按 `(board_limit, vol_metric_kind)` 对日志中的原始 `chg_pct`/`vol_ratio` 现场切片评估（换区间口径无需重跑日志）。
   - **去相关 + 抗非平稳**：仅取最近 **180 个交易日**滚动窗口内的闭环样本（自然淘汰过时旧市场周期，且避免指数衰减伪计数的稳态上限死锁与加权方差失真）；同一交易日 $d$ 同一板块的同区间多条有效样本**合并计为 1 个独立交易日样本**（若当日 `chased_drawdown` 占比 $\ge 0.5$ 记 $y_d = 1$，否则 $y_d = 0$），防止单日题材共振把样本量虚增 5 倍。
   - 记滚动窗口内独立交易日样本数为 $n$、命中 `chased_drawdown` 的交易日数为 $k$，以强先验等效样本量 $M_0$（`20cm` 取 `20`，`10cm` 主板取 `25`）与先验中心 $p_0$（争议灰区 `0.50`、拦截下沿 `0.65`）计算标准 Beta 后验均值与近似 90% 区间：
     $$\hat{p}_{\text{post}} = \frac{M_0 p_0 + k}{M_0 + n} = (1 - w) p_0 + w \frac{k}{n}, \quad w = \frac{n}{M_0 + n}, \quad \sigma_{\text{post}} = \sqrt{\frac{\hat{p}_{\text{post}}(1 - \hat{p}_{\text{post}})}{M_0 + n + 1}}$$
   - **直观防过拟合效果**：当主板只有 5 个独立交易日样本时，$w = 5/30 = 16.7\%$，83% 听先验；当 20cm 积累到 $n = 40$ 个独立交易日时，$w = 40/60 = 66.7\%$，观测才开始主导。

3. **四道防过拟合硬护栏与人工审批闭环**：
   - **锁 1（最小有效样本门槛）**：单板块滚动窗口内总闭环样本 $< 30$ 条或某争议区间独立交易日数 $n < 15$ → 状态标 `INSUFFICIENT_DATA`，仅打印经验统计表，**不出调参建议**。
   - **锁 2（不确定性 + 网格反事实双证）**：只有 90% 区间 $[\hat{p}-1.645\sigma, \hat{p}+1.645\sigma]$ 完整落在 `> 0.65`（建议加严）或 `< 0.35`（建议微放宽），且离线脚本给出的候选网格（现值 `±0.5% / ±1.0%`、量比 `±0.2`）历史全量反事实回放表确认漏拦/误拦改善后，才给出建议值。
   - **锁 3（单次步长封顶 + 无重叠绝对护栏）**：月度或每新增 ≥20 条闭环样本离线评估一次；单次涨幅最多调 `±1.0%`、量比 `±0.2`；灰区上沿直接复用 `reacting_chg_gt`（零重叠/零撕洞），护栏互不重叠：`10cm` 灰区下沿 `[3.5%, 5.5%]` / 反应下沿 `[6.5%, 9.0%]`，`20cm` 灰区下沿 `[5.5%, 8.0%]` / 反应下沿 `[10.0%, 15.0%]`，量比 `[1.2, 3.0]`。
   - **锁 4（严禁自动改生产配置）**：离线脚本只生成 Markdown 复盘报告 + 可选建议 diff，由 owner 结合当下市场状态人工确认并更新配置（递增 `config_version` 与 `change_reason`）。

### 4.4 分阶段落地、验收判据与回滚方案

| 阶段 | 落地内容 | 验收判据 | 回滚方式 |
| :---: | :--- | :--- | :--- |
| **v1（可拆卸/可配置骨架 + 缺陷收敛）** | 基于已就绪 `main`（`76cb53f4b`）开分支；抽离 `market_data.py` 与 `push_gate.py`；同步改造 `feishu_signal_pusher.py` 与 `gray_adjudicator.py`（共享 4 种 targets fallback、动态 `n` 根 K 线、补 `A+`、兼容 `grade` 字段、复用 #191 `lark-cli` 降级、修周末/长假超时、`gray_vr_chg_le: null` 修 20cm 非单调漏洞并同步更新旧单测、兼容 `unknown`/非法值、落盘 `gate_decisions.jsonl`）；飞书消息格式保持不变（首行展示 `price_status` 为 `deferred, 待 v2`） | ① 全量 harness 单测通过（含同步修正后的非单调单测），且不污染生产 Runtime 目录；② 23 实证样本（除修复的非单调边际外）与 v1.2 一致，老信号（`companies` / >30 日）不再假性 `gray`；③ `tier < B+` 在 `global.enabled=false` / `dry_run=true` 下绝不推送；④ `dry_run` 零 frontmatter 修改；⑤ 周五/节前 `gray` 不被误杀；⑥ 无环境变量凭证时 `feishu_signal_pusher` 正常降级 `lark-cli` | 配置设 `global.enabled: false`（即时旁路风控门禁，保留 `>= B+` 准入）；或回退至 `main` 基线 `76cb53f4b` |
| **v2（盘中主备源 + 灰度对比）** | 在 `market_data.py` 接入 `intraday_snapshot`（已批主备 `["tencent_qt", "eastmoney_f50"]`，严格 5 日量比独立口径禁与 1 日/20 日混用、精确封板、`09:30–10:00` 保护窗）；用 `dry_run` 灰度对比；**并在 v2 `dry_run` 观察期后决定是否启用「飞书首行展示 `price_status`」（deferred 项）** | ① 模拟东财 `RemoteDisconnected` 自动切腾讯快照 `[49]` 且记 `fallback_used: true`；② 盘前 `<09:30` 与早盘 `09:30–10:00` 稳落 `gray`；③ 15:05 后校验 `bar_date == signal_date`；④ 连续 5 个交易日 `dry_run` 对比日志无崩溃、5 日口径隔离与单调性单测全过 | **零代码回滚**：配置改回 `volume_source: "closed_bar_only"` 或 `rollout_pct: 0` |
| **v3（T+1/T+3 回填 + 离线贝叶斯复盘）** | 新增离线 `gate_outcome_backfiller.py`（写 `gate_outcomes.jsonl`）与 `gate_bayesian_review.py`（滚动 180 交易日 + 同日合并 1 票共轭收缩 + 网格回放报告） | ① `n=10`/`n=23` 合成样本确认输出 `INSUFFICIENT_DATA` 零调参建议；② 同日 5 条关联样本验证同日合并计 1 票生效；③ 封板样本确认不触发放宽；④ 端到端回放只出报告，不修改生产配置 | 不采纳离线报告即可；若已手工更新配置，用 Git / 备份恢复上一版本配置文件并递增 `config_version` |

---

## 5. 接口设计

### 5.1 共享数据结构契约（`scripts/harness/adapters/market_data.py` & `push_gate.py`）

#### 1. `SignalContext`（只读输入，由 `build_signal_context` 生成）

| 字段 | 类型 | 必填 | 解析规则 |
| :--- | :--- | :---: | :--- |
| `signal_id` | `str` | 是 | frontmatter `signal_id`，缺则取文件名 stem |
| `signal_path` | `Path` | 是 | Signal Markdown 文件绝对路径 |
| `signal_date` | `str \| None` | 否 | `YYYY-MM-DD`；按 `date > created` 提取，YAML `datetime.date` 对象统一转 `.isoformat()` |
| `tier` | `str \| None` | 否 | 按 `signal_tier > rating > grade` 提取（`admission.include_grade_field: true`，容忍引号/行尾注释，Q2 已决 v1 生效） |
| `source_kind` | `"tweet" \| "non_tweet" \| "unknown"` | 是 | 按配置 `source_classification.tweet_domains` 匹配 frontmatter `sources`/`source` |
| `targets` | `list[TargetRef]` | 是 | **Fallback 策略**：优先解析 `signal_targets`（支持 flow `{code: 688072.SH,...}`、block `list[dict]`、dict 梯队如 `{第一梯队: ["002851_麦格米特"]}`）；仅当为空时回退解析 `companies`（纯 6 位代码 / `code_名` / `名(code)`）。每项 `{code, suffix, board_limit}`，按 `code` 去重；后缀推导 `60/68→SH`、`00/30→SZ`、`43/83/87/88/92→BJ` |
| `ignored_targets` | `list[str]` | 是 | 解析过程中被忽略的非 6 位 A 股标的（如港股/美股/纯公司名），供日志可观测 |
| `existing_price_status` | `str \| None` | 否 | frontmatter 既有 `price_status`（原文小写去引号） |
| `fact_status` | `str \| None` | 否 | frontmatter 既有 `fact_status` |
| `eval_time` | `datetime` | 是 | 强制 `ZoneInfo("Asia/Shanghai")` 带时区时间（支持测试注入） |
| `frontmatter_valid` | `bool` | 是 | frontmatter 是否存在且结构合法 |

#### 2. `MarketSnapshot`（行情数据层统一输出，消除量纲歧义）

| 字段 | 类型 | 必填 | 精确量纲与字段映射 |
| :--- | :--- | :---: | :--- |
| `code` / `suffix` | `str` | 是 | 6 位代码与 `SH \| SZ \| BJ` |
| `bar_date` | `str` | 是 | `YYYY-MM-DD`（快照从时间戳 `[30]` / 日期取，日 K 从 `row[0]` 取） |
| `is_intraday` | `bool` | 是 | 是否盘中实时快照 |
| `price` / `prev_close` | `float` | 是 | 现价/收盘价与昨收价（元） |
| `chg_pct` | `float` | 是 | **百分数**（如 `+8.35` 表示涨 8.35%，非 `0.0835`） |
| `vol_ratio` | `float` | 是 | 当前口径量比（日 K 为 `v/pv`；快照为 5 日折算量比） |
| `vol_metric_kind` | `"closed_v_pv" \| "intraday_5d_vr"` | 是 | 显式口径标签，严禁跨口径混用 |
| `v20` | `float \| None` | 否 | 日 K 相对过去 20 日均量倍数（盘中快照为 `None`） |
| `limit_up_price` | `float \| None` | 否 | 真实涨停价（腾讯快照 `[47]` / 东财 `f51`；日 K 为 `None`） |
| `sealed` | `bool` | 是 | 有 `limit_up_price` 时 `price >= limit_up_price * 0.995`；无涨停价时 `False`（绝不自推 10%/20% 涨停价以免误伤 ST 5cm / 北交所 30cm） |
| `sealed_method` | `"exact_limit_up" \| "approx_none"` | 是 | 封板计算方法 |
| `data_source` | `"tencent_kline" \| "tencent_qt" \| "eastmoney_f50"` | 是 | 实际命中的数据源 |
| `fallback_used` | `bool` | 是 | 是否由主源失败回退而来 |

> **数据源编码映射硬约束**：
> - **腾讯快照** `https://qt.gtimg.cn/q={sh|sz|bj}{code}`（GBK 解码，`~` 分隔）：`price=[3]`、`prev_close=[4]`、`volume=[6]`、`ts=[30]`、`chg_pct=[32]`、`limit_up=[47]`、`vol_ratio=[49]`。
> - **东财快照** `https://push2.eastmoney.com/api/qt/stock/get?secid={1|0}.{code}&fltt=2&fields=f43,f50,f51,f59,f60,f86,f170`（`SH→1`，`SZ/BJ→0`；必须带 `fltt=2` 返回浮点原值，若仍为整型则按 `f59` 小数位归一化；`price=f43`、`vol_ratio=f50`、`limit_up=f51`、`prev_close=f60`、`chg_pct=f170`、`bar_date` 由 Unix 秒级时间戳 `f86` 按 `Asia/Shanghai` 转换）。

#### 3. `GateDecision` & `PipelineResult` & 函数签名

| 符号 | 签名 / 字段契约 | 说明 |
| :--- | :--- | :--- |
| `GateDecision` | `{gate_name, mode, verdict, effective_verdict, reason, metrics, suggested_price_status?}` | `verdict / effective_verdict ∈ {"allow", "defer", "veto"}`；`mode ∈ {"enforce", "dry_run", "off"}` |
| `FrontmatterPatch` | `{price_status: str, fact_status_if_missing: str \| None, price_status_source: str \| None, write_pending_gray_on_error: bool}` | 仅在 `tier` 达标 + 推文来源 + 原缺字段 + `enforce` 时非空；**`dry_run` 时必为 `None`** |
| `PipelineResult` | `{decision_id, config_version, rollout_bucket, final_verdict, shadow_verdict, triggering_gates, decisions, frontmatter_patch, fail_closed_triggered}` | `triggering_gates` 为产生 `final_verdict` 最高严重度的 Gate 列表 |
| `PushGate`（Protocol） | `name: str`; `evaluate(ctx: SignalContext, gate_cfg: dict, provider: MarketDataProvider) -> GateDecision` | 纯判定、无文件/网络写副作用 |
| `evaluate_push_gates` | `(ctx: SignalContext, config: dict, provider: MarketDataProvider) -> PipelineResult` | 先查 `global.enabled` → 算 `rollout_bucket` → 跑所有非 `off` Gate（单 Gate 异常按 `fail_closed` 转 `defer`）→ 聚合输出 `PipelineResult`（**不发飞书、不写日志**） |
| `DecisionLogger.append` | `(log_path: Path, ctx: SignalContext, result: PipelineResult, *, pushed: bool) -> bool` | 由 `feishu_signal_pusher` 在落盘与飞书发送完成后调用一次，彻底避免 `pushed` 时序死锁；写失败打 stderr 告警返回 `False` |
| `MarketDataProvider.get_kline` | `(code: str, suffix: str, signal_date: str, now: datetime) -> list[list] \| None` | 动态计算 `n = min(max(kline_min_bars, est_trading_days + 25), kline_max_bars)` 拉腾讯前复权日 K；内置进程内缓存 |
| `MarketDataProvider.get_t0_snapshot` | `(code: str, suffix: str, signal_date: str, now: datetime, market_cfg: dict) -> MarketSnapshot \| None` | 按 4.2 节时间窗与 `volume_source` / `providers` 主备链返回标准化 `MarketSnapshot`（缺数据或全源失败返回 `None`） |
| `gray_adjudicator` 协同契约 | 复用 `build_signal_context`、`MarketDataProvider.get_kline`、`load_gate_config()["gates"]["market_reaction_gate"]["t1_adjudication"]` | 优先按基准指数/标的日 K 中 `bar_date > signal_date` 的已收盘交易日数判超时，行情不可得时回退工作日差；裁决结果（含补推状态）追加写入同目录 `gate_decisions.jsonl`（标 `event_type: "t1_adjudication"`）供 v3 回填关联 |

### 5.2 极简配置 Schema（默认内置 v1.2 等价，≤40 行 JSON/YAML）

路径解析优先级（**确保单测自动隔离，不污染 `~/.hermes` 生产环境**）：
1. 显式环境变量 `INVESTRAG_PUSH_GATE_CONFIG`（与 `INVESTRAG_PUSH_GATE_LOG`）；
2. `${INVESTRAG_RUNTIME_ROOT}/config/push_gate.json`（或 `.yaml`）；
3. 若未设 `INVESTRAG_RUNTIME_ROOT` 但设了 `INVESTRAG_RUN_DIR`，日志与默认运行态归属 `${INVESTRAG_RUN_DIR}`（不读取生产 home 配置，直接用内置默认配置）；
4. 均未设置时，回退 `~/.hermes/workspaces/investrag-workflow/data/`。

```json
{
  "schema_version": "1.0",
  "config_version": "v1.2.0-default",
  "audit": {
    "updated_at": "2026-12-03T11:30:00+08:00",
    "updated_by": "system-default",
    "change_reason": "v1.2 baseline"
  },
  "admission": {
    "allowed_tiers": ["B+", "A-", "A", "A+"],
    "include_grade_field": true
  },
  "source_classification": {
    "tweet_domains": ["x.com", "twitter.com"]
  },
  "global": {
    "enabled": true,
    "dry_run": false,
    "rollout_pct": 100,
    "rollout_salt": "push_gate_v1",
    "fail_closed": true
  },
  "market_data": {
    "volume_source": "closed_bar_only",
    "providers": ["tencent_qt", "eastmoney_f50"],
    "kline_min_bars": 30,
    "kline_max_bars": 500,
    "request_timeout_sec": 10.0,
    "early_session_guard": {"enabled": true, "start": "09:30", "end": "10:00"}
  },
  "gates": {
    "market_reaction_gate": {
      "mode": "enforce",
      "tweet_only": true,
      "allow_statuses": ["unreacted", "unknown"],
      "defer_statuses": ["gray"],
      "veto_statuses": ["reacting", "overreacted", "digested"],
      "invalid_status_action": "veto",
      "common_thresholds": {
        "reacting_v20_gt": 2.0,
        "reacting_v20_chg_gt": 3.0,
        "gray_vr_gt": 2.0,
        "gray_vr_chg_le": null,
        "intraday_5d_reacting_vr_gt": 2.5,
        "intraday_5d_reacting_chg_gt": 3.0,
        "intraday_5d_gray_vr_gt": 2.0
      },
      "boards": {
        "10cm": {"reacting_chg_gt": 7.0, "gray_chg_gt": 5.0},
        "20cm": {"prefixes": ["30", "68", "43", "83", "87", "88", "92"], "reacting_chg_gt": 12.0, "gray_chg_gt": 7.0}
      },
      "t1_adjudication": {"unreacted_vr_lt": 1.0, "unreacted_chg_lt": 3.0, "max_wait_trading_days": 2}
    },
    "fact_guard_gate": {
      "mode": "off",
      "veto_fact_statuses": ["debunked"]
    }
  }
}
```

### 5.3 观测日志字段表（精简无噪声，足够全量回测与贝叶斯复盘）

#### A. 实时判定日志：`gate_decisions.jsonl`

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `decision_id` / `logged_at` / `run_id` | `str` | 唯一判定 ID、北京时间 ISO 串、`INVESTRAG_RUN_ID` |
| `event_type` | `"t0_push_gate" \| "t1_adjudication"` | 区分首次推送闸判定与 T+1 裁决记录 |
| `config_version` | `str` | 生效配置版本号 |
| `signal_id` / `signal_file` / `signal_date` | `str` | 信号标识、相对路径、信号日期 |
| `tier` / `source_kind` / `existing_price_status` / `fact_status` | `str \| null` | 进闸时核心特征 |
| `volume_source` / `rollout_bucket` | `str` / `int` | 配置量能源与灰度桶 |
| `final_verdict` / `shadow_verdict` / `triggering_gates` | `str` / `str` / `list[str]` | 实际动作、无视 `dry_run` 的理论动作、触发 Gate |
| `fail_closed_triggered` / `pushed` | `bool` | 是否触发 fail-closed、飞书是否最终成功发送 |
| `targets_metrics` | `list[dict]` | 逐标的完整快照（`code, suffix, board_limit, bar_date, is_intraday, chg_pct, vol_ratio, vol_metric_kind, v20, sealed, sealed_method, data_source, fallback_used, target_verdict`） |
| `gate_decisions` | `list[dict]` | 各 Gate 明细（`gate_name, mode, verdict, effective_verdict, reason`） |

#### B. 事后走势回填日志：`gate_outcomes.jsonl`（按 `decision_id + horizon` 幂等去重）

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `decision_id` / `signal_id` / `horizon` | `str` | 关联主键与 `"T+1" \| "T+3"` |
| `evaluated_at` / `target_code` / `board_limit` | `str` / `str` / `10 \| 20` | 回填时间、代表标的（按 tie-breaker 选取）与板块 |
| `t0_close` / `t0_chg_pct` / `t0_vol_ratio` / `t0_sealed` | `float` / `bool` | T+0 收盘统一口径基线（供离线任意切片回放） |
| `cum_chg_pct` / `retracement_ratio` | `float` / `float \| null` | 相对 T+0 收盘累计涨跌幅与回吐比例 |
| `t1_vol_ratio` / `t2_vol_ratio` / `t3_vol_ratio` | `float \| null` | T+1/T+2/T+3 相对前日量比（支撑连续 2 日 `< 0.7` 判定） |
| `t1_adjudicated_status` | `str \| null` | 若原为 `gray`，关联其裁决结果 |
| `outcome_label` | `"chased_drawdown" \| "valid_early_window" \| "neutral" \| "missing" \| null` | 仅 `T+3` 行填标签；`T+1` 行为 `null` |

### 5.4 错误与降级语义表

| 异常场景 | 处理策略 | 落盘与输出行为 | 退出码 |
| :--- | :--- | :--- | :---: |
| 未指定外部配置文件 / 默认路径不存在 | 加载内置 v1.2 默认配置 | 日志记 `config_version: v1.2.0-default` | `0` |
| **外部配置文件语法损坏或护栏校验失败** | **确定性配置失败（绝不静默吞错）**：拒绝放行推送；按内置默认 `admission` / `source_classification` 判定推文来源，推文来源落盘 `gray` + `fail_closed` 记日志 | `step6_signal_push.json` 写 `status: "failed"`, `summary: "config_invalid_fail_closed"`；stdout 仅输出单个同构 JSON（诊断日志走 stderr）兼容 `workflow_steps.py:351` | **`1`** |
| 主行情源断连/超时（如东财 `RemoteDisconnected`） | 自动回退至 `providers` 下一数据源（腾讯快照） | `fallback_used: true` | `0` |
| 所有行情源均失败或无标的/日期（推文来源、`enforce`） | Fail-Closed 保守 `defer(gray)` | 写 `price_status: gray` + `price_status_source: fail_closed`（写文件失败写 `.pending-gray`） | `0` |
| 判定日志写失败 | 不阻断门禁裁决，stderr 告警 | `step6_signal_push.json` 摘要附 `decision_log_write_failed` | `0` |
| 飞书推送失败（非 `19001`） | 沿用 `feishu_signal_pusher.py` 既有语义 | `pushed: false`，不 patch `pushed: true`，记录日志 `pushed: false` | `1` |

---

## 6. 数据与迁移

- **数据库 DDL 变更**：**无**（不改 `investrag_harness.db`）。
- **新增运行时文件**（归属 `${INVESTRAG_RUNTIME_ROOT}`，单测隔离至 `${INVESTRAG_RUN_DIR}`，严禁写进 `~/INVESTRAG/03_memory/`）：
  - `config/push_gate.json`（或 `.yaml`）
  - `logs/gate_decisions.jsonl`
  - `logs/gate_outcomes.jsonl`
- **Signal Frontmatter 兼容性**：仅在推文类、`>= B+`、`enforce` 且缺失 `price_status` 时写入 `price_status` / `fact_status`（fail-closed 附 `price_status_source: fail_closed`）；存量 426 条 Signal 无需批量迁移。

---

## 7. 决策记录、风险与实现验收

### 7.1 已决项与延后项（Q1–Q4，owner 2026-12-03 拍板）

| 编号 | 决策内容 | 状态 | 生效阶段 | 实施约束 |
| :---: | :--- | :---: | :---: | :--- |
| **Q1** | 先合入 `fix/writer-fail-closed-cache-env` 再开 v1 —— 已 squash 合入 `main`（`76cb53f4b`，PR #194） | **已决** | **v1（基线已就绪）** | `nexAlpha` 直接基于 `main`（`76cb53f4b`）建 v1 分支，并将本文档随 v1 PR 一起提交入库 |
| **Q2a** | 评级兼容 `grade` 字段（`signal_tier > rating > grade`，`include_grade_field: true`）并修复 `A+` 漏判；`feishu_signal_pusher.py` 复用 #191 的 `lark-cli` 降级通道 | **已决** | **v1** | 保持前置准入不可被门禁总开关/dry-run 旁路 |
| **Q2b** | 飞书外发消息首行展示 `price_status`（`framework_20261203:102`） | **deferred（暂缓）** | **待 v2** | 改变外发消息格式属新增可见行为，v1 严禁改动飞书消息模板；待 v2 `dry_run` 观察后再定 |
| **Q3** | 盘中主备顺序批准为 `providers: ["tencent_qt", "eastmoney_f50"]` | **已决** | **v2** | 必须严格口径分离：`f50` 与腾讯 `[49]` 均为 **5 日量比**（已复算证实），只能进入 `intraday_5d_*` 独立阈值组，**严禁与 1 日 `v/pv`、20 日 `v20` 混用** |
| **Q4** | 收盘口径 `gray_vr_chg_le` 默认置 `null`，修复 20cm `(5%, 7%]` 放量非单调漏洞 | **已决** | **v1** | 既有旧单测同步跟着修改，不把漏洞固化在测试中 |

### 7.2 已知风险与实现 Worker（`nexAlpha`）验收要点

1. **早盘 U 型放量残余**：即便 09:30–10:00 保护窗拦住早盘，10:00–10:30 的 5 日量比仍可能偏高；v2 上线必须先跑满 5 个交易日 `dry_run` 对比日志再切换 `enforce`。
2. **Harness stdout 契约兼容性**：`workflow_steps.py:351` 会对外部命令**整个 `stdout`** 直接执行 `json.loads(stdout)` 并覆写 `step6_signal_push.json`（参见 `docs/STEP_COMMAND_CONTRACT.md:43`）；实现 `feishu_signal_pusher.py` 时，人类可读诊断日志须统一输出到 `stderr`，`stdout` 仅输出单个合法 JSON 对象（同时保持直接写入 `step6_signal_push.json` 兼容 `test_push_gate.py`）。
3. **v1 实现验收点（DoD）**：① 基于 `main`（`76cb53f4b`），扁平 2 模块 `market_data.py` + `push_gate.py` 接入 `feishu_signal_pusher.py` 与 `gray_adjudicator.py`；② 落盘本文档随 v1 PR 一并提交；③ 落实 Q2a（`grade` 兼容 + 补 `A+` + 复用 `lark-cli` 降级）、Q2b（v1 不改飞书外发消息格式）、Q4（`gray_vr_chg_le: null` 并同步更新旧单测）；④ 零新增必选第三方依赖（无 PyYAML 环境下 JSON 配置与正则兜底全通）；⑤ 全量覆盖现有 harness 测试 + 新增测试（`tier` 不可旁路、`dry_run` 零 frontmatter 副作用、`companies` fallback、动态 K 线 `n`、周末/长假 `gray` 不误杀、配置损坏返回 `exit 1`、20cm `(5%, 7%]` 单调性）。
