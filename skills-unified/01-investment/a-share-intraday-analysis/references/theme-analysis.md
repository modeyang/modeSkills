# 主题与业务分析契约

`scripts/theme_analysis.py` 从标准输入读取 JSON，输出 JSON；不联网、不执行交易。先使用 `intraday_metrics.py` 核验市场及板块的时间、阶段和来源，再提供同口径主题观察；该模块不代替时间门。主题名称可为机器人、物理 AI、任意细分方向；调用方负责提供有来源的映射与成分，不内置股票清单。

输入 `themes` 列表：每项提供 `name`、板块 `source`、`quote_time`、`coverage`（complete、partial 或 unknown）、板块 `change_pct`，以及 `constituents`（每项 `code`、`change_pct`）和 `companies`。覆盖范围由数据提供者证明；不确定时使用 unknown。可按指定主题传入，或由快照模块的已覆盖排名选择 Top10；不得将样本统计称为官方指数。

公司项包含 `code`、可选数值指标 `change_pct`、`relative_strength`、`drawdown_pct`、`turnover`、`quote_source`、`quote_time` 和 `exposures`。数值指标仅接受有限 int/float；缺失与无效值都从公司输出省略，并在顶层 `gaps` 按主题、公司和字段注明。相对强度须由调用方注明可比较的基准和窗口；成交须注明单位及窗口。每条 exposure 只投影 `level`（`theme_association`、`direct_business`、`revenue_realization`）、`claim`、`source`、`url`、`date` 中的文本字段；输出不含收入金额或金额口径。每条 exposure 额外输出派生 `status`：合法 `level` 且 `source` 与 `claim` 都有时为 `sourced_claim`；缺 `source` 为 `unverified_missing_source`，缺 `claim` 为 `unverified_missing_claim`（两者皆缺按缺 `source` 计）；`level` 未知时保留原值并标 `unverified_unknown_level`。三个层次彼此独立，来源仅表示有出处，不代表已核实或可推导收入。

输出按主题分别给出板块涨幅、样本上涨/下跌/平盘数、中位数和参与判断，再给出公司数值指标和产业证据。`concentrated_move` 要求板块涨幅为正且有效样本中过半下跌；`broad_participation` 要求板块涨幅为正且过半上涨；其它已有板块来源、有效板块涨幅和有效成分数据的情况为 `mixed`。缺板块来源、板块涨幅或有效成分涨跌数据时为 `unavailable`。判断只适用于有涨跌数据的样本，`observed` 和 `supplied` 暴露缺数，不能外推缺失成分。公司共振为待验证，须结合可比时间、板块和个股数据判断；独立异动不得直接归因主题。缺失或无效的主题涨幅、公司数值指标及成分涨跌值会在顶层 `gaps` 按字段说明；主题汇总涨幅和中位数等字段以 null 表示。未提供 `themes` 时返回空列表并在顶层 `gaps` 标记 `themes_unavailable`。映射或覆盖不明保持 unknown。展示完整报告时先市场，再板块，再个股。
