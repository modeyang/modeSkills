# Pre-Market Sidecar JSON Schema Contract (`pre_market_data.json`)

> 本文档为 `pre_market_data.json` 的唯一结构契约，与 `scripts/schema.py` 及 `scripts/pre_market_renderer.py` 保持 100% 同步。
> 任意字段或校验规则调整时，必须同步更新 `scripts/schema.py` 与本文件。

## 1. 顶层结构与通用规则

| 顶层键 | 类型 | 是否必填 | 说明 |
| --- | --- | --- | --- |
| `meta` | `object` | **必填** | 交易日、截点、交易状态、截点声明与审计元数据 |
| `executive_summary` | `object` | 可选 | 30 秒决策区：定调标签、总研判、核心事实；**不要手写 `kpis`**（留给渲染器自动推导 4 张公网 KPI 卡） |
| `ashare_structure` | `object` | 可选 | 前一交易日 A 股指数、宽度（含 `median_pct`）、全量行业/概念 Top10、重点追踪板块 |
| `overseas` | `object` | 可选 | 隔夜外围跨资产行情（美股指数/科技/中概欧亚/商品汇率）、宏观事件、已核原文与待证线索 |
| `domestic_policy` | `object` | 可选 | 宏观统计指标、央行公开市场操作、部委政策原文核验、本地 KB 检查 |
| `hotspots` | `object` | 可选 | 两日同口径情绪三池对比、连板天梯、涨停原因标签频次、口径异常、方向核验、公司事件、隔夜线索 |
| `portfolio` | `object` | 可选 | 仅限本地私有版；**公网发布版（`--public-safe`）严禁采集或写入，渲染时亦会被物理剥离** |
| `watchlist_calendar` | `object` | 可选 | 第 7 节观察条件卡片与日历时间轴 |
| `audit_gaps` | `array<string>` | 可选 | 来源与执行缺口清单 |

### 通用原则
- **合法空数组放行**：任一列表字段可为空数组 `[]`（如休市日、部分源降级），但**非空数组必须逐元素通过严格必填键与漂移错键校验**。
- **来源可信度枚举**（`source_tier`）：`verified`（已核原文）\| `hithink`（同花顺快照）\| `ledger`（账本快照，公网禁入）\| `media`（媒体转述未核）\| `unverified`（待证线索）。
- **色标枚举**（`tone`）：`up` \| `down` \| `warn` \| `neutral` \| `flat` \| `info`（A 股语义：红涨绿跌）。
- **数值字段**：必须为有限 JSON 数值（`int`/`float`，禁布尔、NaN、Inf、字符串）。

---

## 2. 逐节字段速查与漂移错键红灯

### 2.1 `meta`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `trade_date` | `string` | **必填** | `YYYY-MM-DD`，不可为空 |
| `prev_trade_date` | `string` | 推荐 | 前一交易日 `YYYY-MM-DD` |
| `prev2_trade_date` | `string` | 推荐 | 前前交易日 `YYYY-MM-DD` |
| `as_of` | `string` | 推荐 | ISO 8601 北京时间，如 `2026-12-24T07:32:00+08:00` |
| `is_trading_day` | `boolean` | 推荐 | 休市日必须为 `false` |
| `market_status` | `string` | 推荐 | 如 `A股未开盘` / `A股休市` / `盘中演练快照` |
| `notice` | `string` | 推荐 | 顶部截点声明条文本 |
| `audit_gap_count` | `int` | 可选 | 审计缺口数（公网模式自动按过滤后长度重算） |
| `footer_note` | `string` | 可选 | 底部盲审或版本注记 |
| `chatgpt_consistency` | `object` | 可选 | **常规早盘已收敛，默认省略（省略时不渲染空抽屉）**；若显式提供非空对象，必含非空 `summary`，`status` 限 `matched \| partial \| unavailable \| stale \| converged` |

### 2.2 `executive_summary`

| 字段 | 必填键 | 禁用漂移错键 | 说明 |
| --- | --- | --- | --- |
| `verdict_tags[]` | `label` + `value` | — | 首屏定调条（建议 4 项），可选 `tone` |
| `judgment` | `string` | — | 总研判正文（事实与研判分离，不预判开盘方向） |
| `facts[]` | `text` | — | 核心事实条目；可选 `title`, `source_tier`, `source_label`, `caveat` |
| `kpis[]` | `name` + `main` | **禁 `label` / `value`** | **推荐省略**，交由渲染器自动推导 4 张公网 KPI 卡 |

### 2.3 `ashare_structure`

- **顶层禁键**：禁止顶层 `turnover_yuan`、`turnover_note`（请迁移至 `breadth.amount_yi` / `breadth.amount_caveat`）。

| 字段 | 必填键 | 禁用漂移错键 | 说明 |
| --- | --- | --- | --- |
| `breadth` | 数值字段校验：`total`, `up`, `down`, `flat`, `missing_pct`, `amount_yi`, `median_pct` | **禁单独出现 `note`** | 需使用 `amount_caveat` 或 `media_note`；`median_pct` 会在 KPI 副行与第 2 节红涨绿跌渲染 |
| `indices[]` | `name` + 数值型 `close` + 数值型 `pct` | **禁 `last` / `change_pct`** | 可选 `amount_yi`（亿元） |
| `industries_top_up[]` / `industries_top_down[]` | (`name` \| `tag`) + 数值型 `pct` | **禁 `sector` / `change_pct` / 非数值 `pct`** | 同花顺全量行业排行 Top 10 |
| `concepts_top_up[]` / `concepts_top_down[]` | (`name` \| `tag`) + 数值型 `pct` | **禁 `sector` / `change_pct` / 非数值 `pct`** | 同花顺全量概念排行 Top 10 |
| `watched_sectors[]` | `name` + (数值 `pct` \| `change_text` \| `value`) | **禁 `sector` / `trend`** | 可选 `note` 写趋势阶段说明 |
| `media_reviews[]` | dict 必含 `text`（或非空字符串） | **禁仅写 `title`/`verified` 缺 `text`** | 可选 `source` |

### 2.4 `overseas`

| 字段 | 必填键 | 禁用漂移错键 | 说明 |
| --- | --- | --- | --- |
| `us_indices[]` / `tech_semi[]` / `china_adr_global[]` / `commodities_fx[]` | `name` + (数值 `pct` \| `change_text` \| `value`) | **禁 `last` / `change_pct` / `item`** | 美债 10Y 等利率变动必须用 `change_text: "+1.7bp"`（不标 `%`），`note` 标注交易日与时段口径 |
| `macro_events[]` | 表形态：(`indicator` \| `name`) + (`actual` \| `expected`)；列表形态：dict 必含 `text` | **禁 `item`** | 列表形态省略 `source_tier` 时默认渲染为 `media`（媒体转述） |
| `verified_items[]` / `unverified_items[]` | `text` | **禁 `item`** | 可选 `title`, `source_tier` |

### 2.5 `domestic_policy`

| 字段 | 必填键 | 禁用漂移错键 | 说明 |
| --- | --- | --- | --- |
| `nbs_metrics[]` | `name` + `value` | — | 可选 `note`, `tone`；顶层可选 `nbs_tier`（默认 `verified`）与 `nbs_badge_label` |
| `pboc_ops[]` | (`tool` \| `name`) + `amount` | — | 可选 `note`；顶层可选 `pboc_tier`（默认 `verified`）与 `pboc_badge_label` |
| `policy_items[]` | dict 必含 `text` 或 `summary` | **禁 `key_points`** | 可选 `title`, `source_tier`, `judgment`（单条证伪边界） |
| `kb_check` | 非空 dict 必含 `summary` | **禁只写 `note`** | 可选 `title`, `source_tier` |

### 2.6 `hotspots`

| 字段 | 必填键 | 禁用漂移错键 | 说明 |
| --- | --- | --- | --- |
| `sentiment_compare` | `curr: {date, lu, ld, broken, max_board}`，可选 `prev` 与 `pool_note` | — | 两日同口径三池（零重叠校验通过才报炸板率） |
| `ladder` | 数字键 `"5"`, `"3"`, `"2"`（数组或字符串）、`1_count`、`1_samples`、`promotion_note` | — | `2+` 晋级率仅由两日涨停池 `thscode` 交集计算，标明含 ST / 非 ST 口径 |
| `reason_tags[]` | (`tag` \| `name`) + 数值型 `count` | **禁缺失或非数值 `count`** | 涨停池 `limit_up_reason` 拆 `+` 统计词频 Top 8 |
| `anomalies[]` | dict 必含 `stock` + `note` | **禁 `sector` / `fact` / `judgement`** | 用于池重叠红灯或跨池口径矛盾；板块观察请放 `sector_directions` |
| `sector_directions[]` | (`direction` \| `name`) + (`fact` 或 `judgment`) | **禁 `condition`** | 板块级事实核验与盘前失效条件 |
| `company_events[]` | `company` + `summary` | **禁 `name` / `event`** | `category` 限 `buyback_order \| risk_clarify \| industry_dividend`（兼容别名 `positive \| risk \| industry`） |

### 2.7 `watchlist_calendar`

| 字段 | 必填键 | 禁用漂移错键 | 说明 |
| --- | --- | --- | --- |
| `conditions[]` | `title` + `trigger` | **禁 `name` / `failure`** | 推荐配齐 `baseline` 与 `boundary`（风险/失效边界） |
| `calendar[]` | `time`, `region`, `event` | — | 可选 `source_tier` |

---

## 3. 渲染与发布门禁硬红灯

1. **Schema 预检**：`pre_market_renderer.py --data pre_market_data.json --validate-only` 必须返回 `ok: true`（`rc=0`）。
2. **HTML 自检（`--self-check`）**：
   - 零外部 CSS/JS/字体/图片外链；
   - 零残留未解析 Markdown 链接（含嵌套方括号）；
   - 零空 `.fact-text`、零空 `.kpi-name`、零空 `口径警示：`；
   - 非休市 `sidecar-json` 含主要指数表时，禁止所有行点位与涨跌全为 `—`；
   - 开启 `--public-safe` 时自动剔除 `--ledger`/`.b-ledger`/`#sec-6`/`privacyBtn`/`data-privacy`/`.sensitive` 并通过静态隐私规则。
3. **公网隐私复检**：发布到 `share.orca.dev` 前必须跑 `public_privacy_gate.py <html_path> --json` 返回 `ok: true`（`rc=0`）。

---

## 4. 最小合规样例（交易日）

```json
{
  "meta": {
    "title": "A股早盘财经汇总与盘前研判",
    "trade_date": "2026-12-24",
    "prev_trade_date": "2026-12-23",
    "prev2_trade_date": "2026-12-22",
    "as_of": "2026-12-24T07:32:00+08:00",
    "is_trading_day": true,
    "market_status": "A股未开盘",
    "notice": "取数截至北京时间 2026-12-24 07:32；事实与研判分离，仅供参考。",
    "audit_gap_count": 1
  },
  "executive_summary": {
    "verdict_tags": [
      {"label": "A股前日宽度", "value": "下跌占比 86.2%", "tone": "down"},
      {"label": "操作定调", "value": "分歧观察 · 不追高开", "tone": "warn"}
    ],
    "judgment": "盘前不预判开盘方向，重点观察 09:30–10:00 宽度与中位数修复。",
    "facts": [
      {
        "source_tier": "hithink",
        "title": "前日宽度",
        "text": "全A样本 5,589 只：上涨 717、下跌 4,815、平盘 57，中位数 -1.65%。"
      }
    ]
  },
  "ashare_structure": {
    "indices": [
      {"name": "上证指数", "close": 3578.63, "pct": -0.68, "amount_yi": 5812.34}
    ],
    "breadth": {
      "total": 5589,
      "up": 717,
      "down": 4815,
      "flat": 57,
      "missing_pct": 0,
      "amount_yi": 13190.18,
      "median_pct": -1.65,
      "amount_caveat": "同花顺样本口径，未剔除ST"
    },
    "industries_top_up": [{"name": "银行", "pct": 1.12}],
    "industries_top_down": [{"name": "半导体设备", "pct": -3.45}],
    "concepts_top_up": [{"name": "高股息", "pct": 0.95}],
    "concepts_top_down": [{"name": "光刻机", "pct": -3.80}],
    "watched_sectors": [{"name": "人形机器人", "pct": -1.20, "note": "高位分歧"}],
    "media_reviews": [{"source": "四大证券报摘要", "text": "媒体转述（未核原文）。"}]
  },
  "overseas": {
    "source_tier": "media",
    "us_indices": [{"name": "纳斯达克", "value": "25,028.96", "pct": 1.14, "note": "12-23 美东收盘"}],
    "tech_semi": [{"name": "英伟达", "value": "$140.81", "pct": 4.36, "note": "12-23 美东收盘"}],
    "china_adr_global": [{"name": "恒生指数", "value": "22,593.49", "pct": 1.63, "note": "12-23 16:00 东财口径"}],
    "commodities_fx": [{"name": "美债10Y收益率", "value": "5.028%", "change_text": "+1.7bp", "note": "12-23 收盘利率"}],
    "macro_events": [{"title": "圣诞周交易安排", "text": "美股圣诞前夕提前休市（待核原文）。"}],
    "verified_items": [],
    "unverified_items": []
  },
  "domestic_policy": {
    "nbs_metrics": [],
    "pboc_ops": [],
    "policy_items": [
      {
        "title": "发改数据〔2026〕1801号",
        "source_tier": "verified",
        "text": "国家发改委、国家数据局印发数据赋能服务业扩能提质行动通知。",
        "judgment": "政策落地不等同于订单兑现，需看相关指数宽度响应。"
      }
    ],
    "kb_check": {"summary": "近 7 日无新增 A/B+ 级 Signal。"}
  },
  "hotspots": {
    "sentiment_compare": {
      "curr": {"date": "2026-12-23", "lu": 35, "ld": 35, "broken": 18, "max_board": 5},
      "prev": {"date": "2026-12-22", "lu": 36, "ld": 27, "broken": 28, "max_board": 4},
      "pool_note": "两日同口径零重叠，池口径炸板率 33.96%。"
    },
    "ladder": {
      "5": [{"name": "粤宏远A", "note": "机器人+精密传动"}],
      "1_count": 30,
      "promotion_note": "同口径两日涨停池交集 2+板晋级率：含ST 1/11 = 9.09%。"
    },
    "reason_tags": [{"tag": "人形机器人", "count": 6}],
    "anomalies": [],
    "sector_directions": [
      {"direction": "数据要素", "fact": "发改数据〔2026〕1801号已核发布。", "judgment": "观察相对沪深300超额与成分宽度。"}
    ],
    "company_events": [
      {"category": "industry_dividend", "company": "示例公司", "summary": "公告要点（媒体转述）。", "source_tier": "media"}
    ],
    "x_clues": ""
  },
  "watchlist_calendar": {
    "conditions": [
      {
        "title": "09:30–10:00｜宽度止跌",
        "baseline": "12-23 下跌占比 86.2%，中位数 -1.65%。",
        "trigger": "同口径下跌占比降至 50% 以下且中位数转正。",
        "boundary": "未达成则维持分歧观察，不判主升。"
      }
    ],
    "calendar": [
      {"time": "09:15–09:25", "region": "A股", "event": "集合竞价。", "source_tier": "hithink"}
    ]
  },
  "audit_gaps": ["示例缺口：12-23 央行公开市场原文未核。"]
}
```
