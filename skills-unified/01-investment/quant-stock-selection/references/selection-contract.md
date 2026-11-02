# 选股模块契约

目标：让股票池、数据源、技术策略、研究复核和排序可以独立替换。模块之间只传标准化记录；原始供应商字段不得泄漏到上层。

## 1. `SelectionRequest`

```yaml
strategy_id: shape-breakout-v1
strategy_version: 1.0.0
signal_as_of: YYYY-MM-DDTHH:MM:SS+08:00
data_cutoff: YYYY-MM-DDTHH:MM:SS+08:00
market: A股
adjust: forward
universe:
  min_market_cap_yuan: 8000000000
  exclude_st: true
  min_listing_days: 60
branch: technical | research | full | compare
```

## 2. Module interfaces

### Universe Adapter

```text
load_universe(request) -> UniverseRow[] + Coverage
```

职责：代码、简称、市值、市场、上市状态和排除原因。

不负责：均线、MACD、财务判断、新闻判断。

参考实现可用 `scripts/tushare_client.query("stock_basic", ...)`（上市状态）与 `daily_basic`（市值）；必须自行排除退市/停牌，接口本身不替你做过滤。

### Feature Adapter

```text
enrich_features(universe_rows, request) -> FeatureRow[] + Coverage
```

职责：按时间锚取得并标准化 OHLCV、均线、量能、动量、财务和板块字段。

不负责：决定是否入选；不补未来数据；缺失返回 `null` 和 `missing_fields`。

参考实现可用 `scripts/tushare_client.query("daily"/"daily_basic"/"stk_factor_pro"/"adj_factor", trade_date=...)`：前复权/后复权/原始价字段分开（`*_qfq`/`*_hfq`），不得混用；单位 `daily.amount` 为千元、`daily_basic` 市值为万元、`moneyflow*` 为万元。

### Strategy Adapter

```text
evaluate(features, strategy_config) -> SignalRow[]
```

职责：执行一套策略条件和评分，输出逐条件结果、版本和失效条件。

不负责：查询新闻、修改财务数据、改变股票池口径。

### Research Overlay

```text
review(signal_rows, evidence_context) -> ResearchRow[]
```

职责：最新季报桥接、行业阶段、公告/订单、估值风险、叙事证据分层。

不负责：重算技术信号；不把传闻提升为事实。

### Ranker

```text
rank(research_rows, weights) -> SelectionReport
```

职责：模块分数归一化、排序、置信度和不确定性。

不负责：隐藏缺失数据或调整策略阈值。

## 3. Canonical records

### `UniverseRow`

```yaml
code: 600006.SH
name: 东风股份
market_cap_yuan: 11580000000
market: A股
eligible: true
exclusion_reason: null
provenance: []
```

### `FeatureRow`

```yaml
code:
as_of:
open:
high:
low:
close:
volume:
volume_ma20:
ma5:
ma10:
ma30:
ma60:
return_1d_pct:
body_ratio:
close_location_value:
upper_shadow_ratio:
macd_hist:
macd_hist_expanding:
missing_fields: []
provenance: []
```

### `SignalRow`

```yaml
code:
strategy_id:
strategy_version:
strict_match: false
near_match: true
technical_score: 95
conditions:
  breakout_60d: true
  trend_stack: true
  volume_confirmed: true
  strong_close: false
invalidation:
  - close below breakout_level
provenance: []
```

## 4. Strategy evaluator input/output

The three right-side evaluators are pure standard-library modules. Their public seam is `evaluate(payload) -> report`; CLI wrappers accept one JSON file and write/print the same report. No evaluator performs vendor I/O.

### Single-stock series

```json
{
  "as_of": "YYYY-MM-DD",
  "code": "600000.SH",
  "name": "示例",
  "adjust": "forward",
  "bars": [
    {"date":"YYYY-MM-DD","open":1,"high":1,"low":1,"close":1,"volume":1,"amount":1}
  ]
}
```

Bars are unique and chronological ascending; numeric prices use one adjustment basis. `amount` is optional and must not be required by a strategy that does not use it. Each evaluator filters to `date <= as_of`, rejects duplicate/out-of-order dates and returns `insufficient_data` rather than inferring missing bars.

### Sector relative-strength panel

```json
{
  "as_of":"YYYY-MM-DD",
  "benchmark":{"code":"000300.SH","bars":[]},
  "sectors":[
    {"code":"sector-id","name":"行业","bars":[],
     "members":[{"code":"600000.SH","name":"示例","bars":[]}]}
  ]
}
```

Sector breadth is scoreable only with point-in-time member data and at least 10 members with valid 60-session history. Missing membership or stale sector/benchmark bars yields explicit insufficient coverage; turnover is not a breadth proxy.

### `StrategyReport`

```yaml
strategy_id:
strategy_version:
as_of:
data_cutoff:
status: eligible | no_match | insufficient_data | invalid_input | invalid_data | invalidated | partial
candidates: []
coverage: {}
limitations: []
```

Each candidate contains `code`, `name`, `score`, `metrics`, `conditions`, and `invalidation`. The score is a research ranking, never a return probability.

## 5. Invariants

- 所有价格特征使用同一复权口径；复权口径进入 provenance。
- `signal_as_of` 之后的数据不得进入信号计算。
- 一个模块只能修改自己负责的字段。
- `null` 表示缺失；不得把缺失转换为0、false或“未满足”。
- 每个总分必须能由模块分数和权重重算。
- 供应商切换只改 Adapter，不改 Strategy Adapter 和 Ranker。
