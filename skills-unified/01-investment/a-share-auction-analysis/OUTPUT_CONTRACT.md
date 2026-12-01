# 集合竞价分析产物契约

本文件是 `scripts/render.py` 的说明文档，二者必须一致：`render.py` 里的
`validate_auction()`、`render_markdown()`、`render_message()`、`message_blocks()` 与门禁函数就是本契约的执行体；`scripts/deliver.py` 负责第四节描述的卡片投递。
契约版本 **3.0**，对应 `auction.json` 的 `schema_version: 3`。

- 契约版本（`CONTRACT_VERSION`）与 `schema_version` 的映射：**3.x ↔ schema_version 3**。新增键（向后兼容）只升次版本号；删键、改名、改类型、收紧门禁属破坏性变更，必须同时把 `schema_version` 加 1 并升主版本号。校验器只接受当前 `schema_version`。
- 3.0 将日级幂等键与发送门禁作为破坏性变更，新增 `premarket_context` 和 `timing.stages.startup_ms`；2.x 产物保留归档，不由 3.0 校验器接收。
- 2.3 新增 `indices`（指数参考块）、`watchlist_groups`（按用途分组的观察池）、`direction_entries`（方向级条目），
  并给 `universe[]` 增加声明式冻结字段、给 `holdings_note` 增加 `items`/`mismatch`：全部是向后兼容的新键，
  `schema_version` 不变；缺这些键的旧产物仍通过校验。
- 2.1 新增 `forecast` 段（向后兼容的新键，契约次版本号 +1）：预判与宽度证据进入产物与消息，`schema_version` 不变。2.0 是破坏性变更：1.1 的 `as_of` 同时承担"响应组装时刻"和"行情观测时刻"两种含义，无法在产物内部区分。2.0 拆成 `observed_at`（可为 `null`）与 `assembled_at`，并新增运行/就绪/发送/确认四个时点与 `report_kind`。1.1 产物不再通过校验，需按归档快照只读保存，不重写。
- 产物只有两个：`auction.json`（机器可读、契约版本化）与 `auction.md`（人读）。投递正文由 `render.message_blocks()` 产出一份文本，`render_message()` 把它排成纯文本留档，`deliver.py` 把它排成飞书卡片（见第四节）。
- 门禁失败即拒绝：引擎以退出码 `5` 结束、打印 `{"ok":false,"code":"...","message":"..."}`，并且**不创建**输出目录。宁可不出产物，也不出一个与契约或时点不符的产物。

## 一、`auction.json` 顶层键

| 键 | 类型 | 含义与来源 |
| --- | --- | --- |
| `schema_version` | 整数，恒为 `3` | 本契约的数据版本，见上文映射。 |
| `target_date` | `YYYY-MM-DD` | 目标交易日。来自 `--today`（Asia/Shanghai 当日）并经 `market calendar` 校验；`--fixture` 模式下等于录制快照的日期。 |
| `observed_at` | 带时区的 ISO8601 或 `null` | **供应商声明的市场观测时刻**。当前供应商只返回响应组装时间，`observed_at` 因此为 `null`；写入路径只接受上游显式提供的观测时间，绝不从 `assembled_at`、本机时钟或文件时间回填。存在时其日期必须等于 `target_date`。 |
| `assembled_at` | 带时区的 ISO8601 | **响应组装时刻**，唯一来源是 `auction-snapshot` 响应里的 `data.timestamp`（毫秒，Asia/Shanghai 渲染）。它证明"请求何时被组装"，不证明行情何时被观测；日期必须等于 `target_date`。 |
| `run_started_at` | 带时区的 ISO8601 | **运行开始时刻**（本机时钟）。参与 09:30 判定，不参与任何竞价数字。测试与回放可注入。 |
| `artifact_ready_at` | 带时区的 ISO8601 | **产物就绪时刻**（本机时钟），即通过门禁、准备投递的那一刻。它与 `run_started_at` 分开，因为"启动在窗口内"不等于"产物来得及发出"。 |
| `send_requested_at` | 带时区的 ISO8601 或 `null` | 实际调用发送的那一刻；未发送为 `null`。 |
| `server_confirmed_at` | 带时区的 ISO8601 或 `null` | 服务端回读确认的那一刻；未确认或未发送为 `null`。晚到的确认按实际时刻记录，不改写产物判定。 |
| `stage` | 字符串，恒为 `final` | 竞价阶段。引擎只请求并接受 `--stage final`；早于最终撮合的其他阶段一律拒绝，不降级冒充。 |
| `data_status` | 字符串，恒为 `final` | 上游对该快照的完成度声明（`auction-snapshot.data.data_status` 原样透传）。非 `final` 说明撮合未完成，与 `stage: final` 自相矛盾，因此由时序门拒绝（退出码 5）。 |
| `degraded` | 布尔 | **是否已离开首报窗口**：`observed_at`、`assembled_at`、`run_started_at`、`artifact_ready_at` 中任一**不早于** 09:30 即为 `true`。由四个时点推导，不接受外部写入；校验器会重新推导并比对。 |
| `degraded_cause` | `observed` / `assembly` / `run` / `ready` / `null` | 最早越过截止的时点类别，与 `degraded` 一一对应。 |
| `report_kind` | `first_report` / `diagnostic` | `degraded=false` 时为 `first_report`，否则只能是 `diagnostic`。诊断产物不得发送。 |
| `request` | 对象 | 本次请求的溯源：`command`（`market.auction-snapshot`）、`stage`、`codes`（请求的 thscode 数组）、`source`（`hithink-finance` 或 `fixture`）。 |
| `universe` | 数组 | 标的池：每项 `{thscode, ticker, name, source_roles}`，`source_roles` 为 `holdings`/`core_candidates`/`bellwether`/`risk`/`explicit` 的子集。2.3 起另带声明式字段 `direction`、`declared_role`、`condition_text`、`invalidation_text`、`threshold`：`threshold` 只读 watchlist 的显式结构 `{metric: close_price, op: >=/<=, value: number, window: close, source?}`，**缺省为 `null`，绝不从 condition 自由文本解析**；不可识别的阈值记缺口并交人工核验。 |
| `universe_source` | 对象 | 标的池来源证据（显式清单时为 `{"kind":"explicit"}`；观察池时含 `path`、`target_trade_date`、`matched`、`version_time`（所选版本声明的创建/发布/冻结/更新时间中最晚者，带时区；无匹配为 `null`）。**准入证据**：声明中必须至少含 `published_at` 或 `frozen_at`，只有 `created_at`/`updated_at` 不足以证明 09:25 前已发布，一律记缺口拒绝、用途计数 `counts`、去重数 `unique`、保留数 `kept` 与截断数 `truncated`。仅接受目标日匹配且声明的版本时点严格早于目标日北京时间 09:25 的名单；时点缺失、无时区或晚发记入 `gaps`，同日取时点最新的可确认版本，同一最新时点无法区分时拒绝。声明时点不证明文件未被事后改写，回放需保留不可变版本）。仅 JSON，本契约不要求进入 Markdown。 |
| `quotes` | 数组 | 竞价快照（仅竞价字段），每项含 `derived` 派生块。 |
| `sector_groups` | 数组 | 按观察池 `direction` 聚合的分组，无强度结论。 |
| `sentiment` | 对象 | 开盘分布、量比分档、样本均值/中位数与阈值声明。 |
| `benchmark` | 对象或 `null` | 前一交易日竞价基准，`role: context_only`（仅作对照）。取不到就是 `null` 加缺口，不编造。实时运行只读取盘前交接 `benchmark` 块（日期必须等于前一交易日），缺失或过期直接记缺口，基准与梯队实时等待阈值均为 0 毫秒；离线 fixture 兼容读取夹具基准。对象内含 `items`/`tags`/`note` 与 `ladder`（前一交易日连板梯队基准，见下）。 |
| `ladder`（`benchmark` 内） | 对象或 `null` | **前一交易日连板高度与首板/连板延续代理**，同样 `role: context_only`、`calibration: none`。来自 `special limit-up-ladder`（30 日窗口，按 `date` 取前一交易日）：`max_board_num`（梯队最高板数，即连板高度）、`tier_counts`（`two_board`…`seven_over` 各档计数）、`entry_count`、`continuation = {observed, sealed, rate}`（`seal_nextday` 为 `true` 的占比；当日该项为 `null`，因此只统计已观测的布尔值）。日期不存在、梯队为空、`seal_nextday` 全为 `null` → 写缺口并把对应字段留 `null`，**绝不填 0**。 |
| `recheck_anchors` | 数组 | 09:35 复核清单，模板串，属人工核验条件。 |
| `holdings_note` | 对象 | 持仓联动，只落脱敏代码与竞价分布；未启用（显式 `--codes`）时为 `{}`。2.3 起可含 `items`（逐只竞价事实）、`mismatch`（watchlist 与读取器代码差异，`status: unknown`）；`freshness` 增 `source_time`（来源快照时点）与 `published_at`（发布/抓取时点）。缺字段写 `null` 并列 `missing_fields`，真实 0 保持 0。 |
| `indices` | 对象（可选） | 主要指数参考块：`role: context_only`、`source`、`assembled_at`、`observed_at`（无供应商声明即 `null`）、`caliber`、`items[{thscode,name,level,reference_close,pct}]`、`gaps`。**指数没有集合竞价撮合价**，点位是响应时刻指数参考值，`pct` 为对前收之比；缺点位写 `null` 并记缺口，不补 0。字段名不得使用 `last_price`/`prev_close` 等连续竞价字段。 |
| `watchlist_groups` | 数组（可选） | 按冻结用途 `holdings → core_candidates → bellwether → risk` 分组，组内按代码去重并保留 `source_roles`；成员含竞价价/涨跌幅/成交额/量比、声明方向与角色、`condition_text`/`invalidation_text`、`threshold`、`threshold_distance`（`status` 恒为 `pending_close`）、`status`（`pending_close`/`manual`）。单只或少数样本只作个股样本，不代表板块宽度。 |
| `direction_entries` | 数组（可选） | 方向级条目 `[{purpose, label}]`：无个股代码，不进入竞价请求，按覆盖缺口处理。 |
| `gaps` | 字符串数组 | **缺口清单**：本次运行缺什么、哪一步退化了。每条都是可读的一句话，不是错误码。没有任何缺口时为 `[]`，不要写成"一切正常"之类的结论。观察池里的**方向级条目**用 `code: "sector-<名称>"` 声明（无个股代码），不属于"代码无法归一"，按覆盖缺口记一条"方向级条目未纳入竞价"。 |
| `timing` | 对象 | 引擎数据阶段的实际耗时，始终存在：`elapsed_ms`（整数，从运行开始到门禁前）、`budget_ms`（当前预算 `1500`）、`budget_status`（`ok`/`over`，由前两者推导，校验器会重算比对）。`elapsed_ms > budget_ms` 时 `budget_status` 为 `over`，并在 `gaps` 中追加一条"时延超预算"，**如实报告超时，不重试、不声称在预算内**。飞书投递属网络 I/O，不在这个 1.5 秒预算内，受 SKILL.md 的 10 秒总预算约束。 |
| `forecast` | 对象 | **暂定市场预判**：`kind`（`provisional`/`observation_only`）、`statement`（首屏第一句，可证伪）、`conditions`、`support`、`counter`、`recheck_0935`，以及 `sample_breadth`/`market_breadth`（各含 up/down/flat/分母/覆盖/来源时点）。全市场宽度未取得时写 `N/A` 并保持 `up=None`，**不得用样本宽度冒充**。`observation_only` 的 `statement` 不得含方向结论。阈值 `calibration: none`，不构成投资建议。 |
| `premarket_context` | 对象 | 盘前冻结版本、`published_at`、已核验来源摘要及引用，缺失写 null 或空对象；不保存账户明细。 |
| `timing.stages` | 对象或 `null` | **分段耗时**：`startup_ms`（启动、日历及输入准备）、`fetch_ms`（终态取数）、`render_ms`（组装）、`delivery_ms`（产物保存与投递，未投递为 `null`）。与 `elapsed_ms` 同源计时，用于定位超预算发生在哪一段；缺失按未知处理，不补 0。 |

| `delivery` | 对象 | T6 投递结果，始终存在且恰好七个键：`status`（`disabled`/`sent`/`skipped`/`failed`）、`reason`（`already-delivered`、`past-deadline`、`send-failed`、`send-unverified`、`verify-failed`、`list-unverifiable`、`privacy-refused`、`message-too-long`、`receipt-unwritten`、`cli-unavailable`，或 `null`）、`detail`、`idempotency_key`、`artifact_digest`、`contract_version`、`verified`。`disabled` 表示本次未请求投递（默认），此时后三个标识为 `null`、`verified` 为 `false`；`sent` 必须 `verified: true`（已回读到消息）。`reason` 只在 `skipped`/`failed` 时出现。该键不参与幂等键计算。**发送前实时门**：查重之后、调用 CLI 之前再按北京时间检查一次——报告 `target_date` 必须等于发送当日，发送时间不早于 09:26 且严格早于 09:30，越窗或目标日不符直接 `skipped`+`past-deadline`，绝不补发；回执查重、发送与回执写入全程持有回执目录上的文件锁，两个进程并发也只发送一次。 |

### 失败信封与本地诊断

- 引擎失败退出（非交易日除外）时，stdout 信封除 `ok/code/message` 外附带 `gaps` 数组：记录已知的盘前交接缺口、基准/梯队缺口、截断与逐代码"未返回竞价数据"，用于窗口内定位缺失数据；不改变退出码。
- 无可用观察池、终态接口不可用或快照 0 条时，先保存 `diagnostic.json`；在发送窗口内且显式 `--deliver` 时发送缺口通知，与首报共用当日幂等键，投递状态保存为 `gap-delivery.json`。越窗只保存本地诊断，不生成或伪造行情报告。
- 盘前交接（`premarket.py prepare`）可选携带 `benchmark`/`ladder` 块（`--prefetch` 或 `--fixture` 预取前一日基准与梯队），预取失败只记缺口；交接的缺口、过期与版本冲突进入报告 `gaps`。交接块不改变契约时点语义。


`quotes[]` 只允许竞价字段：`thscode, ticker, name, auction_price, auction_pct, auction_volume, auction_amount, auction_unmatched, auction_turnover_pct, auction_yesterday_ratio_pct, auction_volume_ratio, pre_close_price, float_market_cap`，加派生块 `derived = {pct_bucket, volume_ratio_bucket, unmatched_share, turnover_pct, amount_to_float_cap_pct}`。

### 幂等摘要不含的键

`delivery`、`timing`、`run_started_at`、`artifact_ready_at`、`send_requested_at`、`server_confirmed_at` 属于单次运行的记账，不参与 `artifact_digest`。投递键固定为 `intraday-YYYYMMDD-0926`，与内容和契约版本无关；摘要仅用于内容核对。发送前记录持久占位，未知送达先回查，仍未知则禁止重发。

### 禁止出现的字段

- 连续竞价字段：`last_price`、`open_price`、`prev_close`、`latest_price`。`datasource.py` 在边界按白名单裁剪，`render.py` 在渲染前**再独立断言一次**（纵深防御）：任何人改了数据源，这些字段也进不了产物。
- 私有账户字段：`account`、`account_id`、`quantity`、`cost`、`market_value`、`pnl`、`profit`、`liability`、`broker`、`raw`、`cash`、`position_id`、`hold_rate`、`hold_profit`。`holdings_note` 的键被限定为 `source, coverage, codes, freshness, distribution, missing_quotes, gaps`，多一个即违约。

## 二、时点与污染门禁

契约要防的是**看起来像 09:26 首报、实际上不是**的产物。因此门禁分两层：结构不合规直接拒绝（退出码 5），时点越界则降级为诊断并禁止发送。

1. **`assembled_at` 只能来自快照响应**（`data.timestamp`）。缺失或非数值 → `timing-unavailable`。
2. **快照必须描述目标日**：`assembled_at` 的日期 ≠ `target_date` → `timing-mismatch`；`observed_at` 存在但日期不符 → `timing-mismatch`；`data_status != final` → `timing-mismatch`；`auction_phase` 存在且不在 `matched`/`closed` → `timing-mismatch`。跨日快照一律拒绝，不做"标注后继续"。
3. **09:30 是硬截止**：严格早于 09:30 才算首报窗口内。恰好 09:30 与更晚的启动、就绪、发送都属于连续竞价阶段。
4. **越窗即诊断**：四个时点任一不早于 09:30 → `degraded: true`，`report_kind: diagnostic`，`degraded_cause` 记录最早的那个时点类别。Markdown 与消息头部给出对应文案（观测越窗 / 组装越窗 / 运行越窗 / 就绪越窗），并明确"不作为竞价前推送"。
5. **诊断不发送**：`deliver()` 在调用任何 CLI 之前检查 `report_kind`，诊断直接返回 `skipped` + `past-deadline`。既有的"发送前门禁、校验、回读"顺序不变。
6. **文本层禁令**（`gate_wording`，对 Markdown 与消息正文都生效，渲染后自检）：
   - 不出现 `实时`、`盘中`、`即时`；
   - `09:26` 只允许作为时间戳的一部分（后接 `:` 秒），例如 `2026-11-11T09:26:00+08:00`；裸写 `09:26` 视为时点宣称，拒绝。
7. **判断类措辞**（同一条禁令）：不出现 `超预期`、`不及预期`、`低于预期`、`符合预期`、`看多`、`看空`、`建议买入`、`建议卖出`、`目标价`、`大概率`、`必涨`、`必跌`。分档阈值只做描述，`sentiment.thresholds.calibration` 必须为 `none`；"预期"判断只能以**人工核验条件**出现。

## 三、`auction.md` 结构

顺序固定，缺数据就写"无/未取得"，不省略小节：

1. 标题 `# A 股集合竞价快照 <target_date>`，其后为溯源行：目标交易日、`observed_at`（未知时写明供应商未提供）、`assembled_at`、运行开始与产物就绪、发送请求与服务端确认、阶段/数据状态、请求、契约版本、时点标记。
2. `## 竞价快照`：表格，列为 代码、名称、竞价价格、涨跌幅%、量比、竞价量、竞价额、未匹配量、开盘分档、量比分档。
3. `## 板块分组`：每组一行（只数、均值、涨停价开盘数、角色），组员缩进列出；无分组写"无分组数据"。
4. `## 市场情绪`：样本数（有涨跌幅/缺失）、四个开盘分档计数与占比、涨停价开盘名单、均值与中位数、量比分档计数、阈值声明（含 `calibration`）、口径自由文本。
5. `## 前一日基准`：请求日/返回日、条数、角色、标签分布、口径；随后是连板梯队对照。
6. `## 09:35 复核锚点`：每行 `- [kind] <text>`，结尾一句"以上为人工核验条件，脚本不给结论"。
7. `## 持仓联动`：来源、`coverage=unknown`、脱敏代码只数、快照证据、竞价分布、无报价代码。
8. `## 缺口`：逐条列出 `gaps`；无缺口写"无"。
9. `## 数据说明`：数据源、复算口径、时点口径、免责声明。

## 四、投递卡片（Feishu 格式，T6 使用）

首报以**飞书卡片**送达投资群，`scripts/deliver.py` 调用 `lark-cli im +messages-send
--msg-type interactive --content <卡片 JSON>`。卡片是唯一发送格式：

- 纯文本消息（`render_message(result)`）只作为本地留档与测试比对，**不再发送**。卡片与正文共用 `render.message_blocks()` 的同一份文本，两者不会各自演化。
- 卡片预发送校验（结构 → 措辞/隐私 → 体积）任一不过即拒绝发送，`delivery` 记 `failed`（`reason: privacy-refused` 或 `message-too-long`）。**不降级成纯文本，也不重试**。
- 措辞禁令（第二节第 6、7 条）与私有字段扫描只作用于卡片的**文本字段**（`header.title.content` 与每个 `div.text.content`），不扫卡片 JSON 的结构字段；体积按整张卡片 JSON 的 UTF-8 字节计。
- 卡片最后一个文本元素是投递身份：`投递幂等键：intraday-YYYYMMDD-0926`。发送前的服务端回读查重靠它命中，删掉它会破坏幂等。

卡片 JSON 2.0 只有 `config`、`header`、`elements` 三个顶层键，元素只用 `div`（`text.tag: lark_md`）与 `hr`。分节顺序固定：

| 卡片分节 | 内容 |
| --- | --- |
| `header.title` | `A 股集合竞价速报 <target_date>` |
| 预判 | `forecast.statement`，首屏第一句（带条件的暂定观察） |
| 宽度与条件 | 全市场/观察池宽度、关键条件、支持证据、反向证据 |
| 指数 | `indices.items` 每只一行点位/对前收；缺失写 `N/A`；来源与口径各一行，观测时间未知写未知 |
| 持仓 | 逐只竞价价/涨跌幅/成交额/量比/换手率/未匹配量原值、相对昨日 `N/A（口径未核实）`、结构化阈值距离 + 收盘待验证；来源时点/发布时点/`coverage=unknown` |
| 观察池 | `watchlist_groups` 按用途分组；方向级缺口一行；声明「单股样本不代表板块确认」 |
| 09:35 复核点 | 结构化阈值与有证据异常的去重清单，最多 5 条 |
| 缺口 | 只列影响解读的缺口（指数/持仓/口径/方向/宽度/超预算/截断/未返回）；完整缺口见底稿 |
| 页脚 | 时点摘要、数据源、免责声明、详情入口说明、投递幂等键 |

卡片不再重复底稿中的板块分组明细、市场情绪分档、前一日基准明细与全量时点索引；这些完整保留在 `auction.md`。
详情入口在没有可访问链接时必须写明「完整底稿在本机产物…，未提供可访问链接」，**不得暴露本机绝对路径**（卡片文本对绝对路径做脱敏）。

脱敏样例（键值已截断，群 ID 与消息 ID 为占位符，不是真实值）：

```json
{
  "config": {"wide_screen_mode": true},
  "header": {
    "title": {"tag": "plain_text", "content": "A 股集合竞价速报 2026-11-11"},
    "template": "blue"
  },
  "elements": [
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**预判**\n暂定预判：…（不给方向结论）"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**宽度与条件**\n全市场宽度：N/A（未取得，不补 0）\n…"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**指数**\n上证指数 3527.30，对前收 -1.41%\n口径：指数没有集合竞价撮合价…"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**持仓**\n600519.SH 示例标的：竞价 1445，涨跌幅 0.417%，成交额 … 万，量比 1.17，换手率 0.0019%，未匹配量 8（原值，符号/单位未核实），相对昨日 N/A（口径未核实）"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**观察池**\n核心候选（1）\n600519.SH 示例标的：竞价 1445（0.417%）…冻结 >=；收盘待验证"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**09:35 复核点**\n1. …"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "**缺口**\n1. 全市场宽度未取得，保持 N/A"}},
    {"tag": "hr"},
    {"tag": "div", "text": {"tag": "lark_md",
      "content": "目标交易日 …；观测时间 未知；响应组装 …；契约 3.0\n数据源：同花顺集合竞价 final 快照（market.auction-snapshot --stage final）\n仅供理论学习和理论练习使用，不构成投资建议\n完整底稿在本机产物 auction.md/auction.json，未提供可访问链接\n投递幂等键：intraday-YYYYMMDD-0926"}}
  ]
}
```

越窗的产物是诊断，`deliver()` 在调用任何 CLI 之前就返回 `skipped` + `past-deadline`，卡片不会被构造。

飞书单条消息 content 上限 30 KB（30720 字节）；卡片 JSON 超过即 `message-too-long`，不截断、不拆分。发送顺序固定为 **门禁 → 校验 → 先落盘 → 投递 → 更新投递结果**。

## 五、校验

`render.validate_auction(payload)` 返回违约说明列表（空列表即通过），只用标准库，供 CI 调用；2.3 的
`indices`/`watchlist_groups`/`direction_entries`/`holdings_note.items` 为可选键：缺省不报错，出现即校验类型、
枚举（`pending_close`/`manual`、`yuan`/`hand`）与 `yesterday_ratio` 必须为 `null`；命令行等价形式：

```bash
python3 scripts/render.py --validate <out-dir>/auction.json
```

通过时输出 `{"ok":true,"contract_version":"3.0","schema_version":3}` 并退出 `0`；违约时逐条打印 `error: ...` 到 stderr 并退出 `1`。校验器除结构、类型、枚举与私有/连续字段外，还重算 `degraded`、`degraded_cause`、`timing.budget_status`，并校验 `delivery` 七键与 `benchmark.ladder` 的形状。

## 六、退出码

| 码 | 含义 |
| --- | --- |
| `0` | 产物已写入。基准或梯队取不到只是缺口，仍算成功；超预算同样以 `0` 退出并如实标注。诊断产物也以 `0` 退出，但不会发送。 |
| `3`/`4` | 无可用观察池 / 上游终态不可用：不生成行情报告，保存诊断；窗口内可发送一次缺口通知。 |
| `2` | 非交易日（`market calendar` 未收录目标日）。 |
| `3` | 输入/标的池不可用。 |
| `4` | 上游不可用且无法产出可信产物（如 `market calendar` 不可用、快照请求失败或返回 0 条）。 |
| `5` | 契约或时点门拒绝：`timing-unavailable`、`timing-mismatch`、`continuous-session-field`、`forbidden-wording`、`contract-invalid`、`artifact-exists`。此时不写任何产物。 |
| `6` | 投递失败（仅在 `--deliver` 时可能出现）：产物已写入并在 `delivery` 中标注 `failed` 与 `reason`，不自动重试。诊断被跳过不属于失败，仍为 `0`。 |
