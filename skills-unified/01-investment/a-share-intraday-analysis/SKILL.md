---
name: a-share-intraday-analysis
description: A 股盘中盘面、行业概念强弱、日内动量变化与个人持仓联动分析；用户询问盘中大盘/板块/个股、动量或变化更新、Top10 排行、点名主题（机器人、物理 AI 等），或要求完整报告附加持仓观察时触发。按需运行，不默认持续监控，不写 INVESTRAG。仅供理论学习和理论练习使用，不构成投资建议。
---

# A 股盘中盘面与日内动量分析

## 触发与边界

- **触发**：盘中/日内盘面、指数分化与市场宽度、行业或概念强弱、个股相对强度、日内动量或连续观察变化、Top10 排行、点名细分主题（机器人减速器、丝杠、执行器、电机/伺服、灵巧手、传感器、本体；物理 AI 仿真、感知、端侧计算、执行等），以及完整报告后的持仓联动观察。
- **完整报告**默认包含持仓分支。用户点名主题或 Top10 时只聚焦所问分支，与持仓直接相关时补充联动提醒，不重复整篇报告。
- **普通问答**只按问题作答：不默认持续监控、不启动定时任务、不写 INVESTRAG 静态持仓文件，也不改为盘后复盘流程。变化更新只在用户再次询问同一交易日观察时执行。
- 采集由 Agent 使用现有行情工具完成，脚本只接收标准化 JSON。持仓仅经 `portfolio-sync` 本地 SQLite / Supabase 只读契约取得；仅证券代码可发往公开行情工具，账户、数量、成本、现金、可卖数量等私人字段不得发往行情服务，也不得进入公开服务、共享日志或测试（测试只用合成数据）。
- 不生成自动委托或持续执行的交易指令；行情来源如实标注，恒生聚源数据库（HSJY）仅在实际使用时标注。

## 事实与时间门

先核实北京时间、交易日（可靠交易日历）、交易阶段、提供方行情时间、来源、口径、覆盖率与缺失。`intraday_metrics.py` 输出 `as_of_beijing`、`trading_day` 和 `phase`（`auction`、`continuous_morning`、`lunch_break`、`continuous_afternoon`、`outside_session`、`non_trading_day`）。每个分支都带 `source`、`quote_time`、`collected_at`：采集时间不等于行情时间，盘中日 K 不作为收盘数据。昨日行情、未来时间、跨阶段或明显不同步数据不得伪装成当前统一截面（`invalid_or_stale_time`、`different_session_phase`、`missing_source`、`missing_or_invalid_time` 等 `gaps`）。成交只在相同 `window` 比较，否则丢弃 `turnover_comparison` 并标注 `incomparable_turnover_window`；同时间段量能不外推全天或宣称同比放量。

## 完整工作流

一次性完整报告与增量更新的最小结构见 [references/report-template.md](references/report-template.md)。

1. **市场**：先调用现有工具 `get_trading_phase(CN)` 核实交易日与阶段，再调用 `get_market_review(A)` 获取市场截面；行业排名和概念排名分别使用现有对应排名工具采集，分支单独保留来源、行情时间、覆盖和样本范围。然后运行 `python3 scripts/intraday_metrics.py < snapshot.json` 汇总指数分化、市场宽度、涨跌停与成交。`limit_up` / `limit_down` 口径不一致时不计算封板率，截断的连板展示列表不用于总体晋级率；输出各分支 `gaps` 与 `daily_bar_status`。
2. **板块**：行业与概念分别输出涨幅 `top10` 和有同源、同时间、同样本信息时的 `momentum_ranking`；缺少实际 `momentum_change_pct` 或可比来源元数据时输出 unavailable/gap，不合成动量值。标注 `coverage`、`universe_id`、`ranking_scope: covered_sample`、名次变化；目录或来源不足时只称「已覆盖样本排名」。点名细分主题时用 `python3 scripts/theme_analysis.py < themes.json` 同口径观察：`participation.assessment`（`concentrated_move` / `broad_participation` / `mixed` / `unavailable`）、样本中位数与覆盖数，区分三层 `exposures`；`sourced_claim` 只表示有出处。样本均值不得冒充官方板块指数。契约见 `references/theme-analysis.md`。
3. **个股**：`theme_analysis.py` 的 `companies` 分别列出板块共振（`board_resonance: unverified`）、相对强度、回撤、成交与产业证据；独立异动先列待验证，不直接归因主题。板块上涨但已知成分过半下跌为集中拉升，过半上涨为广泛参与；判断只适用于有涨跌数据的样本，不外推缺失成分。
4. **动量**：在同一 `intraday_metrics.py` 输入的可选 `momentum` 分支按 `references/momentum.md` 计算：`returns_pct`（5/15/30）、`acceleration_5m_pp`、`relative_pct`、`drawdown_pct`、`vwap` / `vwap_deviation_pct`、`turnover_change_pct`、`breadth`、`label`、`evidence` 与 `gaps`。当前实现的标签为增强、减弱、持平，均是描述性证据，不是已验证盈利信号；日线 MA/MACD 不替代分钟动量。VWAP 仅在从连续阶段起点到当前的分钟序列完整且单位有效时计算；单次/连续快照不输出 VWAP。
5. **变化更新**：运行 `python3 scripts/snapshot_store.py < observation.json`。按交易日存于用户运行目录（默认 `~/.a-share-intraday-analysis/snapshots/`，可由 `A_SHARE_INTRADAY_SNAPSHOT_DIR` 覆盖，不进仓库）。`available: true` 时只报告 `changes`、`counterexamples`、`invalidation` 与 `next_check`，优先新增变化、反例、失效条件和下一验证点，不重复整篇报告；首次调用或不可比时原样输出 `gaps`（如 `missing baseline`、`source_changed`、`caliber_changed`、`sample_scope_changed`、`phase_changed`、`time_not_ordered`、`quote_time_not_advanced`），不计算变化。契约见 `references/snapshot-store.md`。
6. **持仓**：独立附加部分，先按 `portfolio-sync` 本地只读契约取数，再运行 `python3 scripts/holdings_analysis.py < holdings.json`；绝不把账户数据发给行情服务。输入 `holdings`、`account_snapshot`、`market`、`themes`、`momentum`、`news`、`account_fields`、`trading_fields`；输出逐股主题匹配、强弱、动量变化、安全投影证据、条件性观察、失效点、`attention_order`（优先复核风险 / 等待确认 / 保持跟踪），以及组合权重、主题重叠、集中度与风险贡献代理（分母 `supplied_holdings_market_value`）。缺新闻时组合层给 `news_unavailable`；缺行情仍逐股给 gap。只有账户与行情时间均有效且日期、阶段一致时标 `current`；错位/未来/无时区数据标 `previous_known` 或 `unknown` 并给 gap。缺现金/融资不推断总仓位或杠杆；缺可卖数量、交易限制、交易单位或费用只做条件性观察，不判断做 T 可行性。契约见 `references/holdings-analysis.md`。

## 三级能力降级（分钟 / 连续快照 / 单次快照）

| 能力 | 输入 | 可报告 | 禁止 |
| --- | --- | --- | --- |
| 分钟序列 | `momentum.minutes` 完整逐分钟点（含起止、同日同连续阶段、同来源），`amount_unit: CNY` 与 `volume_unit: shares` | `mode: minutes`；5/15/30 分钟收益、相邻 5 分钟收益之差、同窗口相对市场/板块收益、同长度窗口成交额变化、距日内高点回撤、VWAP 及偏离、板块上涨比例/中位数/参与上涨数量变化、有证据的转折 | 窗口不完整仍输出精确窗口收益；由开高低现价推断高低点发生顺序、精确转折时间、机构抢筹或资金身份 |
| 连续快照 | 无 `minutes`，但有同日、同阶段、同来源的 `momentum.previous` | `mode: snapshots`；实际 `interval_minutes` 与 `observation_return_pct`，只称观察点间变化 | 间隔不匹配时称为 5/15/30 分钟收益；把任意间隔当作固定窗口 |
| 单次快照 | 只有 `momentum.current` | `mode: single_snapshot`；当前强弱、涨幅、有效 `high` 时距日内高点 `drawdown_pct`；`returns_pct` 全为 null，`change_status: unavailable` | 生成窗口动量、VWAP 或虚构日内时间线；把动量变化写成已知 |

标签与变化都是描述性的，不表述为已验证盈利信号；分钟数据不可用时仍可交付降级报告。本次实时能力核查见 `references/live-smoke-20261113.md`：工具目录未提供分钟序列接口，因此本次只能走快照/降级路径，未验证分钟级完整覆盖；不得承诺 5/15/30 分钟收益、VWAP 或分钟成交额变化已实测覆盖。

## 分支失败与缺口

新闻、行情或账户任一分支失败时，其余可用分支继续交付，报告开头明确列出缺口与限制：`intraday_metrics.py` 缺失分支给 `{"gaps": ["unavailable"]}`，`holdings_analysis.py` 的 `status != ok` 给 `market_unavailable` / `themes_unavailable` / `momentum_unavailable` 等缺口，`snapshot_store.py` 不可比时只给 `gaps` 且 `changes` 为空。缺失数据不代表没有风险，不把缺数视为无风险。板块上涨但多数成分下跌时识别集中拉升；涨幅高但近期收益转负时标注动量减弱（`acceleration_5m_pp < 0`，`label: 减弱`）。

## 脚本与参考

完整报告与变化更新模板：`references/report-template.md`。

| 脚本 | 作用 | 契约 |
| --- | --- | --- |
| `intraday_metrics.py` | 事实与时间门、市场/行业/概念快照、`momentum` 分支 | `references/momentum.md`、本文件工作流 |
| `theme_analysis.py` | 点名主题的板块参与、个股强弱与业务映射 | `references/theme-analysis.md` |
| `snapshot_store.py` | 同日可比观察点变化、反例、失效条件 | `references/snapshot-store.md` |
| `holdings_analysis.py` | 独立附加的持仓与组合观察 | `references/holdings-analysis.md` |
| `runtime_*.py` | 盘中运行底座（日历/DuckDB串行锁/公共盘面与三池同口径/收盘市场状态契约与8指数历史缓存/状态链/飞书幂等/T-1私有盘中及盘前盘后视图与当日持仓 `override`/盘中零 LLM 事件哨兵 `runtime_intraday_sentinel.py`（`refresh-ma-cache`/`precheck`/`claim`/`ack`/`heartbeat`；T+1 锁仓（含盘中 override 新仓）与仅「从未站上 MA10」的左侧反抽、跨日 `position_highwater.json`（送达后才提交止盈标记、独立高水位锁）分批/移动止盈、两段式止损；`runtime_trade_lifecycle.py check-time-stops` 只读巡检 3/5 交易日时间止损（日历缺口标 `calendar_incomplete`）；常规日配额仍为 8，其中持仓域 `position_defense` 与 `portfolio_negative_alpha` 最多占 6，另外 2 条留给 `catalyst_alert`、耗配额的 `market_light_shift` 与 `sector_mainline_surge`（15 分钟概念加速，`precheck --skip-sector-surge`，不进持仓配额池），紧急事件不占配额；旧状态缺 `position_quota_used` 且日计数大于 0 时回退为 `min(daily, 6)`；只读弱势穿越雷达 `runtime_counter_trend_radar.py` 用成分缓存反查题材（`--code-themes-json` 仍叠加默认缓存，除非 `--no-default-sector-cache`）、兼容 `breadth`/`close_breadth`、按 UTC 与可配置窗口读 FinAgent，三条件透明判定且不写库；物理硬锁 `local_chat_only` & `allow_feishu=False`）/双账本飞轮/外源研究账本）；口径与命名隔离：`regime_context_*.json` 为 `close_only`，盘中仅只读消费 T-1 缓存；市场三灯 `market_light` / `market_tags` 不与板块 `sector_stage` 混用 | `README.md` |

上述四离线脚本只读 stdin、输出 stdout，不联网、不读库、不写 INVESTRAG、不启动定时任务；`runtime_*.py` 默认状态目录 `~/.local/share/modebot-intraday/`，详见 `README.md`。实时来源与降级实测见 `references/live-smoke-20261113.md`。

仅供理论学习和理论练习使用，不构成投资建议。不生成自动委托或持续执行的交易指令，不把事后最高/最低价写成可实现收益或当时可捕捉机会。
