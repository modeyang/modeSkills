---
name: daily-market-briefing
description: market-briefing 主入口。统一处理盘前纪要、盘后总结、热点聚合、市场情绪与事件影响摘要。输出文件遵循交易阶段文件命名规范（pre_market.md / intraday_*.md / review.md），统一存放在 01_sources/research/daily/YYYY-MM-DD/。
---

# Daily Market Briefing

`daily-market-briefing` 是投资技能体系处理市场简报与早盘财经汇总的**唯一主入口**。

> 数据归属：行情与特色池数据源自同花顺/恒生聚源数据库及公开市场行情接口；所有输出均遵循“事实与研判分离”原则，**仅供理论学习和理论练习使用，不构成投资建议**。

## 适用场景与模式

- **Mode A（每日盘前汇总，主流程）**：07:30 盘前确定性采集 → 政策原文与跨市场产业深度研判补全 → 严格 Schema 校验与自包含公网脱敏 HTML 渲染 → 隐私门禁放行。
- **Mode B（盘后总结 / 近 10 日重大事件深度影响）**：整合盘面结构、核心催化排序与资产映射，最终统一落盘到 `01_sources/research/daily/YYYY-MM-DD/`。

## 确定性早盘 4 步流水线（Canonical Pre-Market Workflow）

### Step 1：确定性采集客观骨架（`pre_market_collector.py`）

```bash
/opt/homebrew/bin/python3.11 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_collector.py \
  --date YYYY-MM-DD \
  --out /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market_data.json
```

采集器特性与硬边界：
- **纯 Python 3 标准库**，物理隔离 `portfolio.sqlite`，不扫 `review.md`/`signals/`，不输出 `executive_summary.kpis`（交由渲染器自动推导 4 张公网 KPI 卡）。
- **四腿采集**：
  1. **交易日历**：子进程调用 `runtime_calendar.py --check-today --date <date>`（缺 `prev_trade_date` 时回退 `~/.local/share/modebot-intraday/calendar_<year>.json`）；休市日直接输出合法 `is_trading_day: false, market_status: "A股休市"` 骨架。
  2. **A 股前日结构（严格串行 `hithink-finance` 防本地 DuckDB 锁）**：6 大核心指数（失败降级腾讯）、全 A 宽度与涨跌幅中位数 `median_pct`（过滤无效值后再算中位数与平盘）、全量行业（320）与概念（390）Top 10 涨跌排行、两日同口径三池（零重叠断言，重叠则拒算炸板率并记红灯；`2+` 板晋级率仅用两日涨停池 `thscode` 交集计算并注明含 ST / 非 ST 口径）。
  3. **隔夜外围三源**：腾讯 `qt.gtimg.cn`（美股指数/科技半导体/中概，自动过滤 >7 天陈旧与滞后交易日行）、Yahoo Chart API（仅指数/期货/利率，串行+0.25s 间隔防 429，`^TNX` 按基点 `bp` 输出不标 `%`，周一 07:30 自动剔除周日/周一未收盘连续期货电子盘 bar）、东财 `push2`（欧亚股指、富时 A50 连续、离岸人民币，逐项标注时段口径）。
  4. **隔夜 FinAgent 线索**：子进程调用 `finagent_overnight_export.py`（脚本缺席或失败时优雅写入 `audit_gaps` 不崩主流程；仅采入最多 5 条 `source_tier: "unverified"` 线索，绝不读取私有持仓字段）。
- **时点防污染门禁**：交易日 `>= 09:15 CST` 默认拒绝运行（退出码 `2`），防止把盘中无日期实时快照标成前日收盘；演练验收需显式传 `--allow-intraday-rehearsal`（将在 `meta.notice` 与 `audit_gaps` 显式标注）。

### Step 2：补齐原文核验与跨市场深度研判（收敛原 ChatGPT 调研任务）

LLM 读取 Step 1 生成的 `pre_market_data.json` 骨架、前一交易日 `review.md` 与近 7 日 `03_memory/signals/`，**仅增量补齐以下非确定性内容**并同步撰写 `pre_market.md`：

1. **国内政策与宏观原文核验**：
   - 核验发改委、财政部、工信部、证监会、医保局、央行、国家统计局等官网一手原文，严格标注 `source_tier: "verified"`；媒体/四大证券报转述一律标 `media`，社交线索标 `unverified`，绝不混标。
2. **跨市场深度产业主线研判（已收敛原 ChatGPT 固定会话调研任务）**：
   - **硬科技与算力产业链主线**：跟踪存储（HBM 供需与常规 DRAM/NAND 现货及企业级合同价分化）、算力供给与国产替代（出货规划 vs 实际交付、封装/良率约束与出口管制边界）、光通信（AI 以太网/高速光模块/EML 与上游 InP 衬底扩产验证）、企业软件 vs 网络安全与数据平台预算分化（区分机构观点与真实客户付费/RPO/ROI）。
   - **AI+生物医学/医疗商业化五级过滤**：严守「模型能力 ≠ 临床效果 ≠ 监管批准 ≠ 商业化 ≠ 高投资回报」边界，区分新药首发/医保支付政策落地与 CRO/器械实际订单验证。
   - **「强财报/催化 vs 弱股价」估值容忍度纪律**：当海外龙头强业绩或国内利好落地却股价走弱时，拆解未来增速斜率、合规风险与估值倍数约束；区分「研究样本映射」与「A 股盈利上修」，海外映射须过产品能力、客户认证与收入兑现三道门。
   - **利率与流动性约束**：联动美债 2Y/10Y 收益率（bp 变化）折现率压制与国内央行公开市场逆回购（区分日度操作与周度净投放）、DR001/DR007、两融余额与全市场成交额量能（银行间宽松 ≠ 权益增量资金充足）。
   - **未来 3–7 天海外大厂财报与重磅宏观日历**：仅纳入已核官方/IR 日程（如 BEA/FOMC/NYSE 休市、核心算力/存储/光通信/SaaS/安全龙头确认财报日），不把未确认第三方预测日期写入硬日程。
3. **第 7 节量化观察条件卡片**：
   - 补全 `watchlist_calendar.conditions[]`（每项必含 `title`、`baseline`、`trigger`、`boundary`），与市场宽度/中位数/两日三池红灯阈值对齐，明确“仅作观察条件，非交易指令”。

**Step 2 硬禁令**：
- **严禁读取 `portfolio.sqlite`** 或在公网早盘 JSON/MD 中写入任何账户 ID、持股股数、成本、市值、盈亏。
- **严禁手写 `executive_summary.kpis`**（留空交由渲染器自动 4 卡推导）。
- **已废弃每日调用 `ego-browser` 打开停更 ChatGPT 会话做一致性比对**：原固定会话已自 2026-12-20 暂停，`meta.chatgpt_consistency` 默认省略（省略时渲染器不输出空抽屉）。
- **严禁字段漂移**：所有增补字段必须严格遵守 [`references/pre-market-schema-contract.md`](references/pre-market-schema-contract.md)。

### Step 3：严格 Schema 门禁与双轨 HTML 渲染

```bash
# 3a. Schema 预检（必须 ok: true；若报错按提示精准修复，最多 2 轮）
/opt/homebrew/bin/python3.11 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py \
  --data /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market_data.json \
  --validate-only

# 3b. Sidecar JSON 公网脱敏渲染 + 结构性硬红灯自检
/opt/homebrew/bin/python3.11 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py \
  --md /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market.md \
  --data /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market_data.json \
  --mode json \
  --public-safe \
  --out /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market.html \
  --self-check
```

- `--self-check` 硬红灯覆盖：零外部资源外链、零残留 Markdown 链接（含嵌套方括号）、零空 `.fact-text`/`.kpi-name`/`口径警示：`、非休市指数表禁全行 `—`、双主题标记与公网静态隐私规则。
- **极端降级策略**：仅当 Schema 修复 2 轮后仍无法恢复时，显式改用 `--mode markdown --public-safe --self-check` 渲染兜底页，并在推送消息首行醒目标注「已降级为 Markdown 兜底视图」。

### Step 4：公网隐私闸门复检与分享发布

```bash
/opt/homebrew/bin/python3.11 skills-unified/01-investment/daily-market-briefing/scripts/public_privacy_gate.py \
  /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market.html \
  --json
```

- 仅当 `public_privacy_gate.py` 返回 `rc=0` 且 `ok: true` 时，才可调用 `orca artifacts share` 发布公网分享链接；门禁未通过立即中止发布，且绝不回显命中的敏感指纹值。

## 休市日处理规范

- 当 `pre_market_collector.py` 确认 `is_trading_day: false` 时，仍走完整 4 步流程，输出标注 `A股休市` 的精简版 `pre_market_data.json` / `pre_market.md` / `pre_market.html`。
- 休市日聚焦隔夜外围资产变化、假期政策原文核验、海外财报日历与节后开盘宽度观察点，不捏造当日 A 股日线或涨跌停数据。

## 文件规范、契约与自包含测试

- **唯一 Schema 契约**：[`references/pre-market-schema-contract.md`](references/pre-market-schema-contract.md)
- **交易阶段输出路径**：`01_sources/research/daily/YYYY-MM-DD/`（`pre_market_data.json`、`pre_market.md`、`pre_market.html`、`review.md`）
- **自包含离线单元测试**（零网络、零真实持仓库）：
  ```bash
  /opt/homebrew/bin/python3.11 -m unittest discover \
    -s skills-unified/01-investment/daily-market-briefing/tests \
    -p 'test_*.py' -v
  ```
