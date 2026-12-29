# a-share-intraday-analysis

按需运行的 A 股盘中盘面、日内动量变化与个人持仓联动研究技能（父需求 [#121](https://github.com/modeyang/modeSkills/issues/121)，工作流与部署验收 [#127](https://github.com/modeyang/modeSkills/issues/127)）。完整触发条件、时间门和「先市场 → 再板块 → 再个股 → 动量 → 变化更新 → 持仓」工作流见 [SKILL.md](SKILL.md)。数据采集由调用方负责；四个脚本全部离线，只读标准输入 JSON 并输出标准输出 JSON，不联网、不读库、不写 INVESTRAG、不启动定时任务。

## 触发与边界

- **触发**：盘中/日内盘面、指数与市场宽度、行业或概念强弱、个股相对强度、日内动量或连续观察变化、Top10 排行、点名主题（机器人、物理 AI 及任意细分方向），以及完整报告后的持仓观察。
- **完整报告**默认包含持仓分支；用户点名主题或 Top10 时聚焦所问分支，与持仓直接相关时补充联动提醒，不重复整篇报告。
- **普通问答**只按问题作答，不默认持续监控、不写 INVESTRAG 静态持仓文件、不改为盘后复盘；变化更新只在再次询问同一交易日观察时执行。
- 隐私：行情由 Agent 使用现有工具采集后交给离线脚本；持仓只经 `portfolio-sync` 本地只读契约读取。仅证券代码可发往行情服务；账户、数量、成本、现金、可卖数量不得发送给公开服务，不得进入快照、共享日志或测试夹具，测试只用合成数据。行情来源如实标注，恒生聚源数据库（HSJY）仅在实际使用时标注。
- 仅供理论学习和理论练习使用，不构成投资建议；不生成自动委托或持续执行的交易指令。

## 执行起点与报告模板

Agent 先调用现有工具 `get_trading_phase(CN)` 和 `get_market_review(A)` 核实阶段与市场截面，再分别使用现有行业排名工具、概念排名工具采集两类排名，保留各自来源、行情时间和样本范围后组装 JSON。运行完整流程、增量更新结构见 [references/report-template.md](references/report-template.md)。持仓仅通过 `portfolio-sync` 本地 SQLite / Supabase 只读契约获取，账户数据不发往行情服务。分钟序列没有验证时明确降级，不宣称分钟覆盖。

## 脚本接口

| 命令 | 输入要点 | 输出要点 |
| --- | --- | --- |
| `python3 scripts/intraday_metrics.py < snapshot.json` | `as_of`（带时区）、`trading_day`，可选 `market` / `industry` / `concept`（各带 `source`、`quote_time`、`collected_at`）、`previous`、`momentum` | `as_of_beijing`、`trading_day`、`phase`、白名单字段、各分支 `gaps` 与 `daily_bar_status`；行业/概念分别有涨幅 `top10` 和依赖实际 `momentum_change_pct`、一致来源/时间/样本的 `momentum_ranking`（否则 unavailable/gap） |
| `python3 scripts/intraday_metrics.py`（`momentum` 分支，契约见 `references/momentum.md`） | `source`、`current`（`time`、`price`、`high`、`low`、`cumulative_amount`、`cumulative_volume`）、`minutes`、`previous`、`members` / `previous_members`、`benchmarks`、`amount_unit`、`volume_unit` | `mode`、`returns_pct` 的 5/15/30、`acceleration_5m_pp`、`relative_pct`、`drawdown_pct`、完整有效分钟序列时的 `vwap` / `vwap_deviation_pct`、`turnover_change_pct`、`breadth`、`change_status`、`label`、`evidence`、`gaps`；单次快照不生成 VWAP |
| `python3 scripts/theme_analysis.py < themes.json`（`references/theme-analysis.md`） | `themes[]`：`name`、`source`、`quote_time`、`coverage`、`change_pct`、`constituents`、`companies[].exposures` | `themes[].participation`（`assessment`、`up` / `down` / `flat`、`observed` / `supplied`、中位数）、`companies`（`board_resonance: unverified`、`mapping_status`、`exposures[].status`）、`ranking_scope` |
| `python3 scripts/snapshot_store.py < observation.json`（`references/snapshot-store.md`） | `as_of`、`quote_time`、`trading_day`、`phase`、`source`、`caliber`、`sample_scope`（`universe_id`、`coverage`、`members` 或 `constituent_codes`，内部保存 SHA-256 成员指纹）、可选 `market` / `themes` | `available`、`baseline`、`changes`、`counterexamples`、`invalidation`、`next_check`、`gaps`、`cross_day`、`store`；账户与持仓字段被 allowlist 丢弃 |
| `python3 scripts/holdings_analysis.py < holdings.json`（`references/holdings-analysis.md`） | `holdings`、`account_snapshot`、`market`、`themes`、`momentum`、`news`、`account_fields`、`trading_fields` | `snapshot_status`、有效的 `account_snapshot_as_of` / `market_as_of`、`positions`（主题匹配、强弱、动量变化、安全投影证据、条件性观察、失效点、三档 `attention_order`、权重与 gaps）、`portfolio`（分母 `supplied_holdings_market_value`、主题重叠、集中度、风险贡献代理、`news_unavailable` gap）、`gaps`、`limitations` |

离线测试：`python3 -m unittest discover -s tests`。上述四个离线脚本全部只读标准输入 JSON、不验证日历、不采集实时行情、不读取 `portfolio-sync` 私有数据库。私有账户字段不会进入公开服务、共享日志、快照存储或测试。

## 盘中运行时底座（`scripts/runtime_*.py`）

为避免另起新技能造成割裂，盘中调度运行时底座收敛于本技能 `scripts/runtime_*.py`（默认运行目录 `~/.local/share/modebot-intraday/`，支持 `MODEBOT_INTRADAY_DIR` / `INTRADAY_RECEIPT_DIR` 覆盖，拒绝落入 Git 仓库，`0700/0600` 权限与原子写）：

| 模块 | 命令示例 | 核心契约 |
| --- | --- | --- |
| `runtime_calendar.py` | `python3.11 scripts/runtime_calendar.py --check-today` / `--refresh` | 年度交易日历缓存与零网络预检（退出码 `0` 交易日、`1` 非交易日、`2` 日历不可用） |
| `runtime_duckdb_lock.py` | （跨技能公共锁库） | `~/.cache/hithink-finance-db.lock` `fcntl.flock` 独占锁 + 同线程安全重入 + ≤3 次短退避重试；仅串行化本地 DuckDB `db`/`data` 子命令，纯远端 `special`/`index`/`market` 零阻塞 |
| `runtime_public_market.py` | `python3.11 scripts/runtime_public_market.py --mode breadth --slot 10:30 [--trade-date YYYY-MM-DD] [--prev-trade-date YYYY-MM-DD]` | 纯公共盘面并发采集：三池统一 `ex_st_new` 过滤与 T-1 `--date-ms` 回补缓存（`pools_YYYY-MM-DD.json`）、`promotion_1to2_rate`/`promotion_2plus_rate`（分母=0 返 `null` + `empty_prev_pool`）、零额外请求 `yesterday_limit_up_median_pct`、SOUL.md 三灯红灯（`market_light`/`market_tags`，上午暂定不误触红灯）、盘中严格只读 T-1 `regime_context_*.json` 缓存输出 `regime_context_summary`（`volume_baseline_session="close_only_not_applied_intraday"`、零额外请求实时宽基价差、防截断误报实时 `extreme_panic_tag`，严禁盘中读当日收盘/DuckDB/`index history`）、`sector-heatmap` `view=matrix` 并发分离超时与 `prev_session_expected` 区分、降级上限 400 行业 |
| `runtime_regime_context.py` | `python3.11 scripts/runtime_regime_context.py --trade-date YYYY-MM-DD [--sector-panel-json PATH] [--skip-index-fetch] [--offline-fixture PATH]` | `close_only` 市场状态契约核心引擎（`regime_context_YYYY-MM-DD.json`，`0700/0600` + `scan_privacy` fail-closed）：串行增量维护 8 指数离线历史缓存（`index_history_cache/<CODE>.json`，100% 兼容 `runtime_research_ledger.py`）、经 `runtime_duckdb_lock.py` 查询 `v_daily_qfq` 盘后无量纲宽度与去趋势量能/双创北证流量（废除固定 `>=1000` 家，滞后或低样本拒跨日混拼）、2 正交主轴（`300-1000`、`双创-红利` 含 5–7 月除息注）+ 独立微盘踩踏标记（`883417-883418`）+ 无状态 `EMA_3d` 严防前瞻 500d 滚动 `P25/P75`（`<250d` 回退静态基线标 `recalibration_due`）+ 20d `P10/P90` 及同向双周期共振直通（显式 `trigger_reason`，禁 `P50` 退场）+ `5d` 战术预警 + 确定性 `personal_style_fit` + 正交 `market_tags` + 零跨口径 320 行业轮动/象限（锚定 `snapshot_id`、绕开 `observations`）与独立 `ths_industry_l2_90` MA20 块 |
| `runtime_state_chain.py` | `python3.11 scripts/runtime_state_chain.py append` / `green-light` | `fcntl.flock` + 原子写 `YYYY-MM-DD.jsonl`、allowlist（保留清洗后的 `market_tags` 与 `regime_context_summary`）+ 中文私域门禁、同源同模式且样本飘移 ≤5% 才算 Δ、严格收盘记录 3 日绿灯（连续 2 日中位数 `>+0.5%` + 放量 + 主线连续 3 日宽度 `>60%`，缺失或 `unverified` 返回 `unverified`） |
| `runtime_feishu_deliver.py` | `python3.11 scripts/runtime_feishu_deliver.py --dry-run` | 飞书 Card 2.0 精准隐私门禁（结构化 JSON key 含持仓行动卡片与交易生命周期字段 + 中文私域短语含收窄后的 `持仓防守位` + 动态账号/持仓上下文指纹，无 `raw`/`cost`/通用 `防守位` 假阳性）与 `intraday-YYYYMMDD-HHMM` 幂等投递 |
| `runtime_trade_lifecycle.py` | `python3.11 scripts/runtime_trade_lifecycle.py plan-add \| plan-close \| plan-list \| cooldown-add \| cooldown-list \| derive-cooldowns \| pre-trade-check \| audit-week \| check-time-stops` | 本地唯一生命周期账本 `~/.local/share/modebot-intraday/trade_lifecycle.jsonl`（`0700/0600` + `flock` + 原子写，支持 `--lifecycle-path` 隔离测试；仅存可选 `decision_id`/`thesis_id` 引用）：`derive-cooldowns --trade-date YYYY-MM-DD --portfolio-db <ro>` 严格仅对清仓归零（`plan_clear`）或亏损卖出（`loss_sell`）自动派生 +3 交易日冷静期（无成本标 `cost_unknown`、主动降仓/部分止盈输出 `skipped_non_loss_partial`）；`pre-trade-check --code <CODE> --price <P> [--side buy\|sell]` 为显式人工闸门（非自动拦截器），查开仓契约与冷静期高价买回阻断/低价观察并附全轨道禁做日内倒 T 提示；`audit-week --week-end YYYY-MM-DD --portfolio-db <ro> [--effective-from YYYY-MM-DD]` 输出周五 3 指标（含实收/估算费用分层、拆单聚合与 `direction_order_unknown=true`、扣同日配对的 3 交易日买回及 `effective_from` 基线隔离）；`check-time-stops --date YYYY-MM-DD [--prices snapshot.json]` 只读扫描 `open` 契约，按 `runtime_calendar` 缓存计真实交易日（含生效日；活跃轨默认 3、趋势轨默认 5），浮盈未达 `+2%` 或无行情仍列入 `time_stop_due`（`price_unavailable`），`mode=read_only_diagnostic`，不改契约、不下单；`count_basis=inclusive_of_effective_date`；缺覆盖年日历标 `calendar_incomplete` 且 `status=degraded`，不回退自然日；账本 `unreadable` 为 `status=error` 退出码 1，`corrupt_partial` 为 `degraded`；价格快照的 `positions` 兼容 list |
| `runtime_private_holdings.py` | `python3.11 scripts/runtime_private_holdings.py [--mode intraday\|prepost] [--with-opportunity-cost] [--regime-context PATH] [--refresh-ma-cache]` / `override --action clear\|add\|update\|list [--code CODE] [--qty N] [--cost P]` | 仅限本地 Orca Chat 的 T-1 只读持仓视图（经 `portfolio-sync` 质量门取数 + 腾讯实时价含真实涨跌停价 `f[47]`/`f[48]` 与流通市值 `f[44]`、停牌 `cur<=0` 过滤及除权跳空检测 `cost_unadjusted_ex_dividend` 严禁误报破成本）；原子 `override` 子命令（`intraday_position_overrides.json`，`0700/0600` + `flock`，次日自动失效且绝不修改 `portfolio.sqlite`，`add` 尝试单票补刷 `ma_cache`，`clear` 即时清理哨兵对应标的冷却与缓存峰值）；可选 `--with-opportunity-cost` 对比持仓加权收益、沪深 300（同批零额外 RTT）与 `:18975` 剔除一字封死后的领涨行业 Top3（异常/超时/陈旧优雅降级）；默认 `intraday` 保持静默不输出日级象限/风格刷屏，`prepost` 叠加最新 `regime_context` 与 `sector-heatmap` 输出点对点高弹/活跃轨 `style_headwind_alert` 与主二级 `881*.TI` 行业 `strong_improving -> strong_weakening` 单次钝化预警，强制输出 `previous_known`、`cash_unavailable: true` 与局限声明，严禁输出 VWAP 或接飞书 |
| `runtime_intraday_sentinel.py` | `python3.11 scripts/runtime_intraday_sentinel.py refresh-ma-cache \| precheck \| claim \| ack \| heartbeat` | 盘中零 LLM 事件哨兵与三段式防竞态队列（默认 `~/.local/share/modebot-intraday/sentinel/`，`0700/0600` + `flock` 原子写）：`refresh-ma-cache` 经 `runtime_duckdb_lock.py` 严格查 `bar_date < trade_date` 且校验 `prev_trade_date` 新鲜度计算 `MA10`/`MA20` 与 `avg_turn_5d`（静态定轨 `<5%` 趋势轨 / `>=5%` 活跃轨，活跃轨回撤阈值 `2.5%`，盘中仅实际累计换手实破 `>=8.0%` 升格且保留 MA10 检查，严禁线性时间折算）；`precheck` 零网络日历/时段门禁后在 `<=10s` 总预算内评估三类事件（持仓行动卡片与减回撤规则含市值/仅持仓权重/浮盈亏/当日盈亏/同批 `sh000300` Alpha/客观 `reference_only` 防守位-反抽减仓区-破位失效位全局不变量、严格 `prior_profit_recorded` 盈利保本、`-8%` 预警与 `-10%` 紧急升级深亏、组合负 Alpha `-2pp` 180m 冷却与单日一次 `-3pp` 升级、板块分级 ±4%/±6%/±8%/真涨跌停/同票合并/严重度+亏损额排序/已清仓 `pos:<code>` 状态自动清理/`ma_cache_missing` fail-loud；盘中切灯突变优先 `:18975` 且不因 `membership_partial=true` 降级，严禁盘中出正式绿灯；FinAgent WAL 只读无 `immutable=1` 游标查询+通用行业词硬剔除+30m 多作者/硬催化+`source_ledger.jsonl` 红旗+离线 45m 单日上限 1 次）；`claim`/`ack` 10m 租约 + `lease_token` + 15m TTL + `claim` 为持仓/组合事件自动附加 `rendered_card` + 仅 `delivered` 写 120m 冷却与日配额（总常规 8：持仓域 `position_defense`/`portfolio_negative_alpha` 最多 6，另外 2 条留给 `catalyst_alert`、耗配额 `market_light_shift` 与以后的板块事件；紧急事件不占；旧状态缺 `position_quota_used` 且日计数大于 0 时回退 `min(daily, 6)`，heartbeat `stats` 输出 `position_quota_used` 与 `non_position_reserved_quota`）（`limit_down`/`deep_loss_10`/`P90`/`ma_cache_missing` 豁免避让窗与常规冷却）；物理硬锁 `delivery_channel="local_chat_only"` & `allow_feishu=False` 且 `heartbeat` 严格零隐私纯整型计数。退出侧：`available_qty`/`sellable_qty` 为 0、开仓契约 `effective_date==today`，或盘中 `override --action add` 且无成交价、无正可用数量时标 `t_plus_1_locked`（原因 `intraday_override_added`），止损卡片只写「当日 T+1 不可卖，仅列明日开盘/尾盘预案」并抑制非紧急 `trend_below_ma10`；仅当 `ever_above_ma10` 仍为假（当日上影不算站上，除权未复权均线不改写该标记）且入场在有效 MA10 下方时为 `left_rebound`，MA10 只作上方反抽压力且不触发 `profit_protection` 的破均线条件，防守改锚更严的契约失效位或分轨硬止损（主板 `-6%` / 20cm `-8%` / 北交 `-10%`）；`position_highwater.json` 落在辅助运行目录，锁顺序固定为先 `.sentinel.lock` 再 `.highwater.lock`，锁内只单调合并峰值/`ever_above_ma10`，`first_profit_alerted` 与 `trailing_alerted_tier` 只在 `ack status=delivered` 时提交；当日新仓峰值只用现价，跨日老仓才并入全日 `high`；除权日同时屏蔽未复权契约失效位与入场区、保留当日盘中高点且不发止盈，下一非除权日清 `ex_dividend_shield`；分批止盈只认 T-1 状态链或新鲜非陈旧 `regime_context.market_light`（绿灯 `+8%`，黄/红 `+5%`），缺灯、陈旧或仅有 `personal_style_fit` 时 `regime_fallback` 回退 `+5%`；峰值浮盈达主板 `5%` / 20cm `7%` / 北交 `9%` 后，从峰值回撤主板 `3.5/5`、20cm `4.5/7`、北交 `6/8.5` 触发 `trailing_profit_stop`（`warn`/`clear` 与 `close_confirm`、`profit_take_partial` 使用独立升级键）；右侧趋势跌破 MA10 在 `14:30` 前为 `intraday_watch`（避让窗不豁免）、之后为 `close_confirm`（哨兵下午窗到 `14:50`），硬止损为全时段 `hard_stop_immediate` 紧急事件且同档 24h 不重复，更深的 `-10%` 仍可升级；损坏高水位保留 `.corrupt` 备份并计入降级计数 |
| `runtime_counter_trend_radar.py` | `python3.11 scripts/runtime_counter_trend_radar.py --as-of YYYY-MM-DD [--pools-json PATH] [--prev-pools-json PATH] [--boards-json PATH] [--market-json PATH] [--events-json PATH] [--finagent-db PATH] [--theme-keywords-json PATH] [--code-themes-json PATH] [--sector-cache-dir PATH] [--announcements-json PATH] [--cutoff-time HH:MM:SS] [--as-of-ts TS] [--skip-default-finagent]` | 只读、零 LLM、不写库的弱势穿越主线雷达（供 20:00 复盘与 09:26 竞价直读）。涨停池没有 `theme` 时用成分缓存或 `--code-themes-json` 把 `thscode` 映到行业/概念；都没有则写 `pool_theme_mapping_unavailable`，不静默报 0。市场上下文兼容 `breadth`/`close_breadth.down_ratio`（0–1 自动乘 100）、`median_pct` 与 `flags.market_light`；省略 `--market-json` 时只读当日 jsonl 末条或 `regime_context`。FinAgent 时间为 UTC，`LEFT JOIN normalized_posts`，窗口终点默认 `23:59:59` 并打印 `catalyst_window_*`；当日 pools 缺失则按 T-1 梯队。对每个题材透明判定三条件：①弱市且当日相对强（概念涨幅 Top 10 或昨日涨停前 2 都须翻红或跑赢中位，或翻红并跑赢全 A 中位 `>=1.5pp`，或非 ST 涨停数位列题材前 2），子因写入 `facts.triggers`；②窗口内非 ST 连板 `>=3` 或当日非 ST 涨停 `>=3`；③近 48 小时独立来源 `>=2`（相同文案只在计数通过时占用来源，转发不误杀随后原创）。三条件全中写入 `counter_trend_leaders`，中两项写入 `watchlist_2of3`。`--announcements-json` 或输入内的澄清公告在无收入关联且次日未核按钮并继续涨停或收红时标 `announcement_resilience_flag`。缺 finagent 记 `finagent_unavailable`。`candidates_filter_note` 声明跳过 90 行业 MA20 滞后门禁，筛选落地须剔除封死一字板与低流动性标的再选可买入中军与 20cm 弹性票 |
| `runtime_flywheel.py` | `python3.11 scripts/runtime_flywheel.py record-decision \| weekly-audit \| monthly-backtest` | 决策记录强校验 `bench_code`/`falsification_rule`、周审按盘中 4 档（`09:26`/`10:30`/`11:30`/`14:40`）核验（收盘 `15:00` 单独统计不冲抵缺档）+ `decisions` / `external_theses` 双账本物理隔离（严禁混凑 `N>=10`）、月度 T+5 回测支持自动接本地 DuckDB `v_daily_hfq` |
| `runtime_research_ledger.py` | `python3.11 scripts/runtime_research_ledger.py write-card \| record-source \| author-scorecard \| record-thesis \| evaluate-theses` | 外源研究 4 短板确定性闭环：结构化研究卡与 T2 EGM 盲审硬闸门（未过盲审物理拒写 `03_memory/signals/`）、作者来源台账与硬伤红旗积分卡（`N<10` 不报虚假胜率）、零未来函数 `theses.jsonl`（盘后/休市强制 `next_open`，禁静态 `qfq`）、单次 `v_daily_hfq` 后复权评估（含停牌顺延、`T+0_intraday`、全 A 中位数超额、离线指数缓存诚实标注与幸存者偏差声明）；物理隔离私域持仓且不调用任何 `finagent` 写入脚本 |

建议收盘后预刷次日均线缓存：`python3.11 scripts/runtime_intraday_sentinel.py refresh-ma-cache --trade-date <T+1>`（严格过滤 `bar_date < trade_date`，供次日盘中哨兵零阻塞读取）。

## 三级能力降级

| 能力 | 条件 | 能报告 | 不能报告 |
| --- | --- | --- | --- |
| 分钟序列 | `momentum.minutes` 从连续阶段起点到当前逐分钟完整、同日同阶段同来源，单位 `CNY` / `shares` | `mode: minutes`；5/15/30 分钟收益、相邻 5 分钟收益差、相对收益、成交额变化、回撤、VWAP、板块宽度变化及有证据的转折 | 由开高低现价推断高低点顺序、精确转折时间或资金身份；窗口缺口时仍报精确窗口收益 |
| 连续快照 | 无 `minutes`，但 `momentum.previous` 同日、同阶段、同来源且时间有序 | `mode: snapshots`；实际 `interval_minutes` 与 `observation_return_pct` | 间隔不匹配时称为 5/15/30 分钟收益；把任意间隔当固定窗口 |
| 单次快照 | 只有 `momentum.current` | `mode: single_snapshot`；当前强弱、涨幅、有效 `high` 时距日内高点 `drawdown_pct`；`change_status: unavailable` | 窗口动量、VWAP、虚构日内时间线 |

标签与变化是描述性证据，不是已验证盈利信号；日线 MA/MACD 不替代分钟动量。2026-11-13 实测的工具目录未提供分钟序列接口，本次只能走快照/降级路径，未验证分钟级完整覆盖，详见 [references/live-smoke-20261113.md](references/live-smoke-20261113.md)。

## 分支失败与缺口

新闻、行情或账户任一分支失败时，其余可用分支继续交付，报告开头列出缺口与限制：`intraday_metrics.py` 缺失分支 `{"gaps": ["unavailable"]}`，`holdings_analysis.py` 失败分支产生 `*_unavailable`，`snapshot_store.py` 无基线或不可比时 `changes` 为空并给出具体 `gaps`。缺失数据不代表没有风险，不把缺数视为无风险。炸板/涨停口径不一致时不计算封板率；截断的连板列表不用于总体晋级率。板块上涨但多数成分下跌时标记 `concentrated_move`；涨幅高但近期收益转负时标注动量减弱。

## 登记、部署与验收（#127）

控制面以 `mode/a-share-intraday-analysis` 登记：`control-plane/registry.json` 中 `01-investment`、`on_demand`、`active`、`first_party`、`source.path` 指向本技能 `SKILL.md`，`metadata_hash` 由 `tools/skill_harness/core.py::hash_skill_tree` 从最终技能树导出；`control-plane/profiles/projects/modeskills.json` 与 `control-plane/profiles/agents/global.json` 的 `include_skills` 均包含该 id。`control-plane/skills.lock.json` 由 `python3 scripts/skill_harness.py lock update --write` 重建，未手工编辑 hash。TeamAI `teamai.yaml` 的四个角色是显式 opt-in 白名单，本技能无需新增角色声明；为保持双轨分发映射，`skills/a-share-intraday-analysis` 增加相对软链接指向本技能目录（由 `tests/skill_harness/test_teamai_manifest.py` 校验）。

部署验收命令与结果（本分支，工作目录为仓库根）：

- `python3 scripts/skill_harness.py registry validate`：通过，0 错误、0 警告。
- `python3 scripts/skill_harness.py lock check`：通过，0 差异。
- `python3 scripts/skill_harness.py profile resolve project/modeskills`：通过，`ok: true`，选中技能包含 `mode/a-share-intraday-analysis` 且未超 `max_tokens`。
- 离线自包含测试与 `tests/skill_harness` 注册/TeamAI 测试通过；逐项命令与结果记录于根 `CHANGELOG.md` 的 #127 条目。

本技能仅做 dry-run/控制面验证，未执行部署写入。实时冒烟只记录来源、时间与覆盖范围，不构成分钟能力承诺。

仅供理论学习和理论练习使用，不构成投资建议。
