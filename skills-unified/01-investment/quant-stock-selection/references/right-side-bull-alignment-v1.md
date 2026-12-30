# `right-side-bull-alignment-v1`：右侧多头并进（纯 K 线初筛）

## 定位

独立的纯前复权日线 K 线右侧初筛策略：识别处于**短中期均线多头排列、趋势斜率向上、重心持续抬高且近 5 日存在放量推升**的标的。它只产出单股技术初筛信号与分档标注，**不强绑市值、板块或基本面，不生成买卖指令**。

> **重要研究边界警告**：本策略全部阈值均为可解释的**研究启发式**，**尚未经过样本外正期望回测、交易成本/滑点检验与参数敏感性验证**；历史锚定案例存在天然的**后视偏差（hindsight bias）**与本地库**幸存者偏差（`v_daily_qfq` 不含历史退市股）**。严禁将分数或命中标签解释为上涨概率或交易指令，入选标的必须经 `research-overlay.md` 与风控门禁二次核验。

## 输入与输出

实现：[`scripts/right_side_bull_alignment.py`](../scripts/right_side_bull_alignment.py)（共享 DuckDB 文件锁底座：[`scripts/_duckdb_lock.py`](../scripts/_duckdb_lock.py)）

```python
evaluate(payload: dict) -> dict
```

### 单股序列输入

遵循 `references/selection-contract.md` 共享契约的单股 JSON：`{as_of, code, name, adjust, bars}`。

- `adjust` 必须显式声明为 `"forward"`（前复权），拒收未声明或非前复权口径以防均线与高低点失真；
- 若显式传入 `data_cutoff`，必须为 `YYYY-MM-DD` 且不得早于 `as_of`（否则返回 `invalid_input`）；缺省等于 `as_of`；
- 每根 K 线必须含 `{date, open, high, low, close, volume}`，`amount`（成交额，元）可选且不参与单股核心判定（若显式传入非 `null`，则必须为非负有限数值）；
- `bars` 必须按 `YYYY-MM-DD` 严格递增且无重复；晚于 `as_of` 的未来 K 线会被严格剔除（防前视）并计入 `coverage.future_bars_excluded`；
- `as_of` 当日必须存在有效 K 线，禁止用更早日期冒充 T 日；
- 至少需要 **40 根**有效日线（`date <= as_of`）。

### 输出与状态枚举

单股 `evaluate(payload)` 严格零外部 I/O，返回标准 `StrategyReport`（顶层保留契约通用字段 `status`、`candidates`、`coverage`、`limitations`、`provenance`、`uncertainties`、`conditions`、`metrics`、`score`/`technical_score`、`strict_match`、`near_match`、`invalidation`；所有策略专有分档与诊断特征均统一收敛在 `metrics` 内）。批量模式返回独立 `"report_type": "BatchScanReport"`。

| 状态 (`status`) | 含义 |
|---|---|
| `eligible` | 全部 6 项核心条件满足（`technical_score == 100`），写入 `candidates` |
| `no_match` | 数据充分且无昨日多头突发破位，但至少一项核心条件未通过（或经 CLI 外层 `--max-ma5-bias` 后置过滤） |
| `invalidated` | 前一交易日（T-1）仍处于有效短中期多头结构，但 T 日出现收盘跌破 `MA20`、跌破前 10 日低点 `L10_prev` 或放巨量长阴跌破 `MA10` 的结构性破坏 |
| `insufficient_data` | 有效 K 线不足 40 根、缺少 `as_of` 当日 K 线、存在缺失 OHLCV、近 5 日对应前 20 日均量全为 0，或批量扫描无可评估标的 |
| `invalid_input` | JSON 结构非法、缺少 `code`/`name`/`as_of`、`data_cutoff < as_of`、`adjust != "forward"`、日期乱序/重复、OHLC 逻辑异常或非法的非空 `amount` |

## 阈值表与可复算规则

令 `T` 为 `as_of` 所在索引（`len(bars) - 1`，且 `len(bars) >= 40`），`MA_N(i)` 为截至索引 `i` 的简单收盘均线。

### 1. 核心条件（All Required，满分 100）

| 条件键 | 定义与阈值 | 权重 | 设计依据 |
|---|---|---:|---|
| `short_mid_bull_alignment` | `C_T > MA5_T > MA10_T > MA20_T > MA30_T` | 25 | 确认短中期多头顺排；**不强卡 MA60**，避免漏掉底部刚拐头的早期右侧标的（MA60 作为参考字段单独输出） |
| `ma20_slope_up` | `MA20_T > MA20_(T-5)` | 15 | 确认中期生命线处于上行斜率，而非横向走平或下行反抽 |
| `ma10_slope_up` | `MA10_T > MA10_(T-3)` | 10 | 过滤短期均线已走平/拐头的滞涨或高位钝化边界（如短线冲高回落后的 MA10 回弯） |
| `close_above_ma20_10d` | 近 10 个交易日（含 T）至少 **8 天**满足 `close[i] >= MA20[i]` | 20 | 要求趋势具备持续守位能力，排除单日脉冲站上 MA20 的假突破 |
| `higher_10d_low` | `L10_curr > L10_prev`，其中 `L10_curr = min(low[T-9..T])`，`L10_prev = min(low[T-19..T-10])` | 15 | 确认价格结构重心抬高，排除箱体震荡或创新低后的弱反抽 |
| `volume_thrust_5d` | 近 5 个交易日（含 T）至少 **1 天**满足 `volume[i] >= 1.50 × mean(volume[i-20..i-1])` | 15 | 排除无量阴涨；严格使用 `i-20..i-1` 窗口避免当日放量自包含稀释基线 |

> `technical_score` 仅为 6 项核心条件的权重加总（0–100），反映条件覆盖度，**绝非预测概率**。

### 2. 防高潮分档与参考特征（全部位于 `metrics`，默认不静默丢弃主池）

| `metrics` 字段 | 计算与分档 | 默认行为与依据 |
|---|---|---|
| `ma5_bias_pct` | `(C_T / MA5_T - 1) × 100` | 衡量收盘相对 5 日短期持仓成本的偏离度 |
| `strict_non_chasing` | `ma5_bias_pct <= 8.0` | 默认阈值 **8.0%**（研究启发式：偏离 5 日线超 8% 时短线追高盈亏比显著收窄）；**默认仅打标签不硬剔除主池**，需要硬过滤时显式传 `--max-ma5-bias <pct>`（作为 CLI/批量后置过滤层执行，不改变核心 `evaluate(payload)` 契约） |
| `ret_20d_pct` / `stage_tag` | `(C_T / C_(T-20) - 1) × 100`：`<= 35%` 为 `early_stage`，`> 35%` 为 `accelerating` | 区分趋势初起/中继段与已大幅拉升的加速段，便于研究复核排优先级 |
| `ma60_status` / `ma60_aligned_info` | 不足 60 根为 `insufficient_history`；`C<=MA60` 为 `below_ma60`；`short_mid_bull_alignment` 成立且 `MA30>MA60` 且 5 日斜率向上为 `full_bull_rising`（与 `full_ma60_aligned=true` 等价）；短中期未顺排但 `C>MA60`、`MA30>MA60` 且 `MA60` 上行为 `above_rising_ma60`；60–64 根且 `C>MA60`、`MA30>MA60`（无 5 日前 MA60）为 `aligned_slope_unknown`；其余 `C>MA60` 为 `reclaimed_turning` | 保留长期均线背景而不漏杀底部刚拐头标的，避免 `ma60_status` 与 `full_ma60_aligned` 语义冲突 |
| `dist_to_prior_20d_high_pct` | `(C_T / max(high[T-20..T-1]) - 1) × 100` | 衡量当前收盘距前 20 日高点的突破/临近距离 |
| `up_candles_10d` | 近 10 日（含 T）`close > open` 的真阳线天数 | 辅助观察近期多头推动一致性 |
| `pos20` | `(C_T - min(low[T-19..T])) / (max(high[T-19..T]) - min(low[T-19..T]))`（区间为 0 时返回 `null`） | 衡量 T 日收盘在近 20 日价格区间中的相对强弱位置 |

## 失效条件

1. **评估日结构破位（产出 `status = "invalidated"`）**：若前一交易日（`T-1`）仍处于有效短中期多头排列且 `MA20_(T-1) > MA20_(T-6)`，但信号日 `T` 出现以下任一情形：
   - 收盘跌破 `MA20_T`；
   - 收盘跌破前 10 日低点 `L10_prev`；
   - 放巨量长阴破坏（阴线、单日跌幅 `<= -5.0%`、相对前 20 日均量 `>= 2.0×` 且收盘跌破 `MA10_T`）。
2. **信号生成后的跟踪失效（写入 `invalidation.rules`，不回看未来数据）**：
   - 后续收盘跌破 `MA20` 或连续两日收盘低于各自 `MA20`；
   - 后续收盘跌破 `L10_curr`；
   - `MA5` 下穿 `MA10` 且 `MA10` 拐头向下，或出现放巨量长阴破坏均线结构。

## 批量扫描与 DuckDB 只读约定

脚本可选支持 `--as-of YYYY-MM-DD` 批量扫描本地 DuckDB `v_daily_qfq`，返回 `BatchScanReport`：

- 经共享 [`scripts/_duckdb_lock.py`](../scripts/_duckdb_lock.py) 通过 `~/.cache/hithink-finance-db.lock`（支持 `HITHINK_DUCKDB_LOCK_PATH` 覆盖）串行只读调用 `hithink-finance db query` / `db export`，严禁写库；
- 扫描前强制校验 `v_daily_qfq` 存在 `as_of` 当日数据，缺失时 fail-closed 并提示 `hithink-finance data sync --format json`；
- SQL 仅过滤日期窗口（默认 140 个自然日；启用 `--quiet-days N` 时动态扩展为 `max(140, 140 + 2N)` 个自然日，`date <= as_of`）与可选 `--codes`，**不在 SQL/CSV 层静默丢弃坏或缺失 OHLCV 行**，统一交由 `evaluate()` fail-closed 校验，保证批量与单股口径 100% 一致；
- 可选过滤器 `--exclude-st`、`--max-ma5-bias`、`--min-turnover-yuan`、`--quiet-days`、`--sector-panel`（配 `--sector-gate-mode {tag,filter}`）**默认全部关闭**，保持纯 K 线默认行为；
  - 开启 `--exclude-st` 时，简称取自当前态 `v_symbol`（失败记入 `uncertainties`）及本地缓存，**用于历史 `--as-of` 复盘存在 Point-in-Time 前视偏差**，无简称标的不会静默假装已排除 ST（记入 `st_unverified_missing_name_count` 与 `uncertainties`）；
  - 开启 `--min-turnover-yuan` 时，仅对存在 `as_of` 当日 K 线的标的执行成交额过滤，停牌/缺当日 K 线标的仍交由 `evaluate()` 归入 `insufficient_data`；
  - **前置静默首触发去重（`--quiet-days N`，`1 <= N <= 60`）**：通过轻量只读 SQL `SELECT DISTINCT date FROM v_daily_qfq` 单独拉取全市场有序去重交易日集合 `market_dates`（确保 `--codes` 子集不会塌缩为停牌股自身交易日，同时避免二次扫描全量 CSV），并以同口径 `evaluate()`（同步对齐显式 `--max-ma5-bias` 与 `--min-turnover-yuan`）重评前缀；批量未传 `--codes` 时按倒序 `stop_on_first=True` 早停，传 `--codes` 时保留升序完整 `prior_eligible_dates`。命中重复触发者置为 `excluded_repeat`（不进主 `candidates` 池，计入 `summary.excluded_repeat_count`，`summary.raw_eligible_count` 记录去重前结构命中数）；历史有效 K 线不足 `quiet_days` 的放行候选计入 `summary.quiet_window_incomplete_count` 并在 `uncertainties` 告警。单股 `--input --quiet-days N` 仅在外层附加 `quiet_window_days`、`repeat_trigger` 与 `prior_eligible_dates`（前置可评估历史不足 `N` 日时在 `uncertainties` 告警，`invalid_input`/`insufficient_data` 置 `repeat_trigger: null`），不改变 `evaluate()` 返回契约；`--self-test` 禁止与 `--quiet-days` 混用。
  - **盘后板块前瞻联动（`--sector-panel <JSON>` + `--sector-gate-mode {tag,filter}`）**：仅 `--as-of` 有效且 `--sector-gate-mode` 须与 `--sector-panel` 联用；先执行轻量 `_prevalidate_sector_panel`（校验 `as_of == scan as_of`、`sectors` 为数组、`provenance`/`membership`/`snapshot_dates` 类型、`members` 为数组、归一化 `sector_code` 唯一性、拒绝 `885*/886*.TI` 概念面板代码、以及 `ma20_scope == "ths_industry_l2_90"` 时仅允许 `881*.TI`），再校验 DuckDB `as_of` 存在性，通过后才零外部 I/O 复用 `sector_relative_strength.evaluate(sector_panel)`，并按规范化 `sector_code` 字典对齐（不依赖列表顺序）。同源映射取 `sector_panel["sectors"][].members[]`，多行业归属优先选 `sector_passed=True`，再按 `sector_passed=False` 优先于未评估 `None`、未舍入 `momentum_score` 降序、`sector_code` 升序确定性选主行业，透传 `ma20_scope`（缺失保持 `null`，绝不伪造默认值）。`tag`（默认）保留全部候选并将 `sector_passed=True` 置顶（当 `SectorPanel` 为 `insufficient_data` 时不按 `mapped` 扰动原有技术排序）；`filter` 硬筛仅留 `sector_passed=True`，并拆分 `summary.excluded_sector_gate_count`（`status_counts["excluded_sector_gate"]`，已映射未通过/未评估或面板整体 `insufficient_data`）与 `summary.excluded_sector_unmapped_count`（`status_counts["excluded_sector_unmapped"]`，未映射被挡出）；`summary.sector_unmapped_count` 在 `tag`/`filter` 下均统一等于 `sector_gate.unmapped_candidates`，恒等式为 `raw_eligible_count == eligible_count + excluded_repeat_count + excluded_sector_gate_count + excluded_sector_unmapped_count`。若 SectorPanel 评估为 `insufficient_data`（如有效行业 `< 3` 或 benchmark 不足 61 根），`filter` 模式 fail-closed 清空 `candidates`、置报告 `status="insufficient_data"` 且 `coverage.sufficient=false`。顶层新增对称 `sector_gate` 摘要块（禁用态同样含 `errors: []`），且 `uncertainties` 显式披露「板块联动基于当期 SectorPanel，仅作盘后前瞻研究过滤，不构成无前视历史回测证明。」注意：`summary.eligible_count` 为去重/门禁后最终候选数，而 `cluster_summary.*.eligible_count` 为过滤前结构命中数（详见下文）。
- 批量命中候选的确定性排序规则：`sector_context` 优先级（启用 `--sector-panel` 时 `sector_passed=True` > 已映射未通过 > 未映射）→ `strict_non_chasing`（优先 `true`）→ `stage_tag`（`early_stage` 优先于 `accelerating`）→ `ma5_bias_pct` 升序 → `max_vol_ratio_5d` 降序 → `code` 升序。
- 批量报告在原顶层字段之外追加 `cluster_meta_available` 与 `cluster_summary`（`industries` / `concepts`，各最多 15 条，且 `eligible_count > 0`）。标签优先来自 `cache_dir` 的 `catalog_industry.json`、可选 `catalog_cn_concept.json` 与 `constituents_*.json`（与简称扫描同一次目录读取；概念成分命中 71 项共享噪声表或 `len(items) > 600` 时仅保留简称兜底 `names`，不挂入 `concepts`），再与可选 `code_sector_map.json` 或 `--sector-map`（均兼容 `{"codes": {...}}` 包装格式）按字段合并：非空 `industry` 才覆盖，`concepts`（含单数 `concept`）去重并集。行业 `881*.TI` 与显式映射不受 600 限制。`sample_count` 只计进入 `evaluate()` 的样本，不含 `excluded_st`、成交额前置排除、`insufficient_data` 与 `invalid_input`（`excluded_repeat` 与 `excluded_sector_gate` 仍计入结构 `eligible_count`、`eligible_share`、`early_stage_count`，避免连续强势主线因去重/门禁从集群榜消失；另增 `fresh_eligible_count` 统计未因 `excluded_repeat` 剔除的首触发数，未启用 `--quiet-days` 时等于 `eligible_count`）。`eligible_share` 为 eligible/样本，四位小数。行业榜按命中数降序、早期家数降序、名称升序；概念榜按富集度排序：`eligible_count >= 3` 优先于 `< 3`，组内按 `(-eligible_share, -early_stage_count, -eligible_count, name)`。代码查找使用 `strip().upper()`。没有任何行业或概念标签时返回空列表并设 `cluster_meta_available: false`。单股 `evaluate()` 不增加这些字段。`--self-test` 不能与 `--sector-map` 同用。

```bash
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --as-of 2026-12-25 --sector-map /tmp/code_sector_map.json
```

## 用法示例

```bash
# 1. 内置合成样本自检
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py --self-test

# 2. 单股 JSON 评估（纯标准库，零网络）
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --input one-stock.json

# 3. 单股评估并施加 8% 5日乖离防高潮后置过滤
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --input one-stock.json --max-ma5-bias 8.0

# 4. 本地 DuckDB v_daily_qfq 全市场纯 K 线初筛（串行只读）
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --as-of 2026-12-25

# 5. 指定标的集合复核或叠加可选过滤参数
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --as-of 2026-12-25 \
  --codes 600000.SH,000001.SZ \
  --exclude-st --min-turnover-yuan 50000000

# 6. 5日静默首触发去重 + 盘后板块前瞻联动（tag 置顶 / filter 硬筛）
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --as-of 2026-12-25 \
  --quiet-days 5 \
  --sector-panel /tmp/sector-panel.json \
  --sector-gate-mode filter

# 7. 单股评估叠加静默窗口标注（不改核心 evaluate() 返回契约）
python3 .agents/skills/quant-stock-selection/scripts/right_side_bull_alignment.py \
  --input one-stock.json --quiet-days 5
```
