---
name: quant-stock-selection
description: "可复用A股量化选股管线：固定股票池与时间锚，执行可替换的技术形态策略，再叠加财报、行业和消息复核。Use when用户要求量化选股、按图形扫描全市场、固化选股条件、比较选股策略，或需要把候选股转成可验证的研究排序。"
---

# A股量化选股引擎

把选股拆成**稳定编排层 + 可替换策略模块 + 独立研究复核层**。本技能生成研究候选和可复算评分，不生成自动交易或个性化买卖指令。

## Canonical references

- 接口、数据结构和模块职责：[`references/selection-contract.md`](references/selection-contract.md)
- 放量突破策略：[`references/shape-breakout-v1.md`](references/shape-breakout-v1.md)
- 突破后回踩确认：[`references/breakout-retest-v1.md`](references/breakout-retest-v1.md)
- MA20回踩续涨：[`references/ma20-pullback-continuation-v1.md`](references/ma20-pullback-continuation-v1.md)
- 板块相对强度/龙头筛选：[`references/sector-relative-strength-v1.md`](references/sector-relative-strength-v1.md)
- 康希诺式先脉冲后回收策略：[`references/post-pulse-recovery-v1.md`](references/post-pulse-recovery-v1.md)
- 康希诺式短期单波加速策略：[`references/single-wave-acceleration-v1.md`](references/single-wave-acceleration-v1.md)
- 右侧多头并进（纯 K 线初筛）：[`references/right-side-bull-alignment-v1.md`](references/right-side-bull-alignment-v1.md)
- 基本面、板块和消息复核：[`references/research-overlay.md`](references/research-overlay.md)
- 数据质量、回测和失效规则：[`references/verification.md`](references/verification.md)
- 扫描/评估脚本：[`scripts/quant_pattern_scan.py`](scripts/quant_pattern_scan.py)、[`scripts/kangxinuo_prebreak.py`](scripts/kangxinuo_prebreak.py)、[`scripts/single_wave_acceleration.py`](scripts/single_wave_acceleration.py)，以及突破回踩、MA20回踩、板块相对强度三个右侧评估器；板块面板由 [`scripts/build_sector_panel.py`](scripts/build_sector_panel.py) 组装；概念成分增量见 [`scripts/sync_concept_constituents.py`](scripts/sync_concept_constituents.py)。入口见对应参考文档。

新增策略只新增一个策略参考文件并实现同一契约；不要修改本编排文件来适配单一策略。

## Branches

按用户需求走最小分支：

- **技术扫描**：股票池 → 特征 → 策略信号 → 候选表。
- **技术+基本面**：技术扫描 + 最新季报桥接 + 估值/风险。
- **完整研究排序**：技术+基本面 + 板块阶段 + 官方公告/主流媒体/小作文分层。
- **策略对比**：同一时间锚、同一股票池、同一数据口径，分别运行多个策略模块，不混合条件或分数。

## Workflow

### 1. Freeze the frame

先记录：`strategy_id`、`strategy_version`、`signal_as_of`、`data_cutoff`、市场范围、复权口径、股票池门槛和输出分支。交易时段内把当日值标记为 `provisional`；收盘后重跑确认。

**完成标准**：所有输入和时间字段明确，后续数据不晚于 `data_cutoff`。

### 2. Build the universe

由 Universe Adapter 取得代码、简称、市值、上市状态和基础筛选字段。当前同花顺相关 Key 统一从 `~/.config/openclaw/env` 读取；不得输出或写入 Key。

**完成标准**：股票池行数、覆盖范围、排除项和数据来源均可追溯。

### 3. Enrich features

由 Feature Adapter 取得前复权OHLCV、均线、波动、量能、MACD及策略需要的财务/板块字段。Adapter 只取数和标准化，不决定是否入选。

**完成标准**：每个候选的必需字段齐全；缺失字段返回 `insufficient_data`，不静默补零。

### 4. Evaluate one strategy

由 Strategy Adapter 按策略参考文件执行条件、计算分数、生成严格匹配和近似匹配标签。策略只依赖标准化 Feature Row，不直接调用新闻或财务接口。

**完成标准**：每个信号可以逐条件复算，并记录策略版本、阈值和失败条件。

### 5. Apply the research overlay

对技术候选逐股复核：最新季报累计值与单季值、现金流、估值、行业强弱、公司公告和市场叙事。事实、推断、传闻分开；小作文只能作为待验证线索。

**完成标准**：每个优先候选至少有一个官方/准官方证据、一个结构化行情证据，并列出风险和下一验证点。

### 6. Rank and report

输出技术分、基本面分、板块分、催化兑现分、估值风险分和交易结构分；保留各模块分数，不只输出总分。结果分为 `strict_match`、`near_match`、`watchlist`，不把研究排序写成交易指令。

**完成标准**：总分可复算、候选排序稳定、每个结论绑定证据和时间戳。

## Stable interface

```text
SelectionRequest
  -> UniverseAdapter
  -> FeatureAdapter
  -> StrategyAdapter
  -> ResearchOverlay
  -> Ranker
  -> SelectionReport
```

模块之间只传标准化记录，不传供应商原始响应；供应商差异留在 Adapter 内部。详细字段见 `references/selection-contract.md`。

## Output minimum

```yaml
strategy_id:
strategy_version:
signal_as_of:
data_cutoff:
universe:
coverage:
strict_matches: []
near_matches: []
ranked_candidates:
  - code:
    name:
    technical_score:
    research_score:
    total_score:
    industry_logic: 在 | 弱化 | 失效 | 未验证
    trading_logic: 在 | 弱化 | 失效 | 未验证
    evidence_refs: []
    risks: []
    next_checks: []
provenance: []
uncertainties: []
```

## Routing boundaries

- 市场状态门由 `a-share-market-state` / `a-share-intraday-analysis` 负责（命名隔离：市场三灯用 `market_light` / `market_tags`，本技能板块阶段用 `sector_stage`）；`build_sector_panel.py` 保留 `881*.TI` 范围并显式标注 `ma20_scope: "ths_industry_l2_90"`，本地 DuckDB 调用经 `~/.cache/hithink-finance-db.lock` 串行。本地前复权日线落后于 `--as-of` 时默认仍 fail-closed，并在原有报错后附带 `local_latest_date`、`expected_as_of`、`recommended_cmd`；只有显式 `--auto-sync` 才会在远端行业请求之前，经 `run_hithink_cmd("data", "sync", require_env_file=True, duckdb_timeout=180)` 同步；没有 `--sync-cmd`。同步后仍未覆盖则非 0 退出并标明 `sync_attempted: true`。本地库日期超前时不自动同步。
- `right_side_bull_alignment.py` 的批量 JSON 保持原顶层字段，并追加 `cluster_summary` 与 `cluster_meta_available`。元数据优先来自 `cache_dir` 里的 `catalog_industry.json`、`catalog_cn_concept.json` 与 `constituents_*.json`，再与可选 `code_sector_map.json` 或 `--sector-map` 做字段级合并：非空 `industry` 才覆盖，`concepts` 去重并集。`invalid_input` 不进集群分母。只输出 `eligible_count > 0` 的行业与概念各 Top 15。概念成分增量用 `scripts/sync_concept_constituents.py`（默认 `sector-universe`，catalog TTL 14 天，成分 TTL 7 天，可 `--dry-run`）。单股 `evaluate()` 字段不变。
- 新闻/公告检索由相应数据或研究技能负责；本技能只规定证据如何进入复核层。
- 单一策略参数放在策略 reference；不要把策略阈值散落在编排层、报告模板或供应商 Adapter 中。
