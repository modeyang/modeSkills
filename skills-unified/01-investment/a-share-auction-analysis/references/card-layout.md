# 首报卡片层级与字段口径（#148）

卡片按阅读顺序：预判（带条件的一句）→ 宽度与条件 → 指数 → 持仓 → 观察池 → 09:35 复核点 → 缺口 → 页脚。
完整明细（板块分组、情绪分档、前一日基准、全量时点索引）只在 `auction.md`/`auction.json`。

## 指数

- 默认上证指数 `000001.SH`、创业板指 `399006.SZ`、中证500 `000905.SH`；名称本地映射，不二次调用 `index catalog`。
- 指数**没有集合竞价撮合价**：点位是响应时刻的指数参考值，`pct` 是对前收之比，不是竞价成交价或开盘后涨跌幅。
- `assembled_at` 来自快照 `timestamp`；供应商未声明市场观测时间时 `observed_at=null`，渲染为"未知"。缺点位写 `N/A` + 缺口，不补 0。

## 持仓

- 逐只：竞价价、涨跌幅、成交额、量比、换手率、未匹配量原值；缺字段 `null` 并列入 `missing_fields`，真实 0 保留 0。
- 金额单位只有在 `amount ≈ price × volume × 100` 成立时才显示为元，否则 `N/A（金额单位未核实）`。
- `auction_yesterday_ratio_pct` 缺供应商口径证据（分子/分母/单位），恒写 `N/A（口径未核实）`，不由字段名推断为成交额占比。
- 未匹配量只保留原值（`caliber: raw-unverified`），不推断买卖方向、封单/压单或净流入。
- 展示来源时点（`freshness.source_time`）、发布时点（`freshness.published_at`）与 `coverage=unknown`；
  watchlist 与读取器代码不一致时写 `mismatch`（status=unknown）与缺口，不静默合并。

## 观察池

- 按冻结用途 `holdings → core_candidates → bellwether → risk` 分组；同一证券多用途只请求一次，`source_roles` 保留全部角色。
- 只有 watchlist 显式提供的结构化阈值才计算竞价距离：
  `threshold = {metric: close_price, op: ">=" | "<=", value: number, window: close}`；状态恒为 `pending_close`（收盘待验证）。
- 自由文本 `condition` 交人工核验，绝不解析出止损位/目标价。
- 方向级条目（`sector-<名称>`）无个股代码：不进入竞价请求，按覆盖缺口记录，不当作板块宽度。
- 单只或少数样本只作个股样本，不得推广为行业宽度或板块确认。

## 09:35 复核点

- 最多 5 条，来自结构化阈值与有证据的异常，按文本去重；只是人工核验条件，脚本不给结论。
