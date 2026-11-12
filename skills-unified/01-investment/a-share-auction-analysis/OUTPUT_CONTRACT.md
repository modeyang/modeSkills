# 集合竞价分析产物契约

本文件是 `scripts/render.py` 的说明文档，二者必须一致：`render.py` 里的
`validate_auction()`、`render_markdown()`、`render_message()` 与门禁函数就是本契约的执行体。
契约版本 **1.1**，对应 `auction.json` 的 `schema_version: 1`。

- 契约版本（`CONTRACT_VERSION`）与 `schema_version` 的映射：**1.x ↔ schema_version 1**。新增键（向后兼容）只升次版本号；删键、改名、改类型、收紧门禁属破坏性变更，必须同时把 `schema_version` 加 1 并升主版本号。校验器只接受当前 `schema_version`。
- 产物只有两个：`auction.json`（机器可读、契约版本化）与 `auction.md`（人读，同时也是消息正文的来源）。消息正文由 `render_message(result)` 单独生成，T6 负责送达。
- 门禁失败即拒绝：引擎以退出码 `5` 结束、打印 `{"ok":false,"code":"...","message":"..."}`，并且**不创建**输出目录。宁可不出产物，也不出一个与契约或时点不符的产物。

## 一、`auction.json` 顶层键

| 键 | 类型 | 含义与来源 |
| --- | --- | --- |
| `schema_version` | 整数，恒为 `1` | 本契约的数据版本，见上文映射。 |
| `target_date` | `YYYY-MM-DD` | 目标交易日。来自 `--today`（Asia/Shanghai 当日）并经 `market calendar` 校验；`--fixture` 模式下等于录制快照的日期。 |
| `as_of` | 带时区的 ISO8601 | **快照时点**，唯一来源是 `auction-snapshot` 响应里的 `data.timestamp`（毫秒，按 Asia/Shanghai 渲染）。从不取本机时钟，也不取文件时间。含义是"这组竞价数字取自哪一刻"，因此它同时是时点证据：日期必须等于 `target_date`。 |
| `run_started_at` | 带时区的 ISO8601 | **运行开始时刻**（本机时钟，Asia/Shanghai），唯一用途是判定"09:30 之后启动的运行"。它不参与任何竞价数字，也不进入幂等键摘要。测试与回放可注入。 |
| `stage` | 字符串，恒为 `final` | 竞价阶段。引擎只请求并接受 `--stage final`；早于最终撮合的其他阶段一律拒绝，不降级冒充。 |
| `data_status` | 字符串，恒为 `final` | 上游对该快照的完成度声明（`auction-snapshot.data.data_status` 原样透传）。非 `final` 说明撮合未完成，与 `stage: final` 自相矛盾，因此由时序门拒绝（退出码 5）。 |
| `degraded` | 布尔 | **是否事后回放**：`as_of` 晚于 09:30，**或** `run_started_at` 晚于 09:30，为 `true`，否则 `false`。由这两个时刻推导，不接受外部写入；校验器会重新推导并比对。 |
| `request` | 对象 | 本次请求的溯源：`command`（`market.auction-snapshot`）、`stage`、`codes`（请求的 thscode 数组）、`source`（`hithink-finance` 或 `fixture`）。 |
| `universe` | 数组 | 标的池：每项 `{thscode, ticker, name, source_roles}`，`source_roles` 为 `holdings`/`core_candidates`/`bellwether`/`risk`/`explicit` 的子集。 |
| `universe_source` | 对象 | 标的池来源证据（显式清单时为 `{"kind":"explicit"}`；观察池时带路径、用途计数、截断信息）。仅 JSON，本契约不要求进入 Markdown。 |
| `quotes` | 数组 | 竞价快照（仅竞价字段），每项含 `derived` 派生块。 |
| `sector_groups` | 数组 | 按观察池 `direction` 聚合的分组，无强度结论。 |
| `sentiment` | 对象 | 开盘分布、量比分档、样本均值/中位数与阈值声明。 |
| `benchmark` | 对象或 `null` | 前一交易日竞价基准，`role: context_only`（仅作对照）。取不到就是 `null` 加缺口，不编造。对象内含 `items`/`tags`/`note` 与 `ladder`（前一交易日连板梯队基准，见下）。 |
| `ladder`（`benchmark` 内） | 对象或 `null` | **前一交易日连板高度与首板/连板延续代理**，同样 `role: context_only`、`calibration: none`。来自 `special limit-up-ladder`（30 日窗口，按 `date` 取前一交易日）：`max_board_num`（梯队最高板数，即连板高度）、`tier_counts`（`two_board`…`seven_over` 各档计数）、`entry_count`、`continuation = {observed, sealed, rate}`（`seal_nextday` 为 `true` 的占比；当日该项为 `null`，因此只统计已观测的布尔值）。日期不存在、梯队为空、`seal_nextday` 全为 `null` → 写缺口并把对应字段留 `null`，**绝不填 0**。 |
| `recheck_anchors` | 数组 | 09:35 复核清单，模板串，属人工核验条件。 |
| `holdings_note` | 对象 | 持仓联动，只落脱敏代码与竞价分布；未启用（显式 `--codes`）时为 `{}`。 |
| `gaps` | 字符串数组 | **缺口清单**：本次运行缺什么、哪一步退化了。每条都是可读的一句话，不是错误码。没有任何缺口时为 `[]`，不要写成"一切正常"之类的结论。观察池里的**方向级条目**用 `code: "sector-<名称>"` 声明（无个股代码），不属于"代码无法归一"，按覆盖缺口记一条"方向级条目未纳入竞价"。 |
| `timing` | 对象 | 引擎数据阶段的实际耗时，始终存在：`elapsed_ms`（整数，从运行开始到门禁前）、`budget_ms`（当前预算 `1500`）、`budget_status`（`ok`/`over`，由前两者推导，校验器会重算比对）。`elapsed_ms > budget_ms` 时 `budget_status` 为 `over`，并在 `gaps` 中追加一条"时延超预算"，**如实报告超时，不重试、不声称在预算内**。飞书投递属网络 I/O，不在这个 1.5 秒预算内，受 SKILL.md 的 10 秒总预算约束。 |
| `delivery` | 对象 | T6 投递结果，始终存在且恰好七个键：`status`（`disabled`/`sent`/`skipped`/`failed`）、`reason`（`already-delivered`、`send-failed`、`send-unverified`、`verify-failed`、`list-unverifiable`、`privacy-refused`、`message-too-long`、`receipt-unwritten`、`cli-unavailable`，或 `null`）、`detail`、`idempotency_key`、`artifact_digest`、`contract_version`、`verified`。`disabled` 表示本次未请求投递（默认），此时后三个标识为 `null`、`verified` 为 `false`；`sent` 必须 `verified: true`（已回读到消息）。`reason` 只在 `skipped`/`failed` 时出现。该键不参与幂等键计算。 |

`quotes[]` 只允许竞价字段：`thscode, ticker, name, auction_price, auction_pct, auction_volume, auction_amount, auction_unmatched, auction_turnover_pct, auction_yesterday_ratio_pct, auction_volume_ratio, pre_close_price, float_market_cap`，加派生块 `derived = {pct_bucket, volume_ratio_bucket, unmatched_share, turnover_pct, amount_to_float_cap_pct}`。

### 禁止出现的字段

- 连续竞价字段：`last_price`、`open_price`、`prev_close`、`latest_price`。`datasource.py` 在边界按白名单裁剪，`render.py` 在渲染前**再独立断言一次**（纵深防御）：任何人改了数据源，这些字段也进不了产物。
- 私有账户字段：`account`、`account_id`、`quantity`、`cost`、`market_value`、`pnl`、`profit`、`liability`、`broker`、`raw`、`cash`、`position_id`、`hold_rate`、`hold_profit`。`holdings_note` 的键被限定为 `source, coverage, codes, freshness, distribution, missing_quotes, gaps`，多一个即违约。

## 二、时点与污染门禁

契约要防的是**看起来像 09:26 实时报告、实际上不是**的产物，所以门禁选的是"拒绝"而不是"标注后照发"。

1. **`as_of` 只能来自快照响应**（`data.timestamp`）。缺失或非数值 → `timing-unavailable`。
2. **快照时点必须描述目标日**：`as_of` 的日期 ≠ `target_date` → `timing-mismatch`；`data_status != final` → `timing-mismatch`；`auction_phase` 存在且不是 `closed` → `timing-mismatch`。这三种情况**一律拒绝（退出码 5），不做"显式标注后继续"**。理由：`as_of` 必须等于快照自身时间戳，跨日快照无论怎么标注，产物内部都会留下一个与目标日矛盾的时点，读者只会记住"09:26 的快照"，这正是要消灭的误读。拒绝是唯一不会产出虚假 09:26 声明的规则。
3. **越窗即回放**：`as_of` 晚于 09:30，或 `run_started_at` 晚于 09:30 → `degraded: true`。Markdown 与消息头部出现对应的一行：快照越窗时为 `时点标记：事后回放（degraded=true）——快照晚于 09:30，产物是收盘后的回看，不作为竞价前推送`；快照是 09:25 但运行晚于 09:30 时为 `时点标记：事后回放（degraded=true）——本次运行晚于 09:30 启动，产物是收盘后的回看，不作为竞价前推送`。两者都不得按 09:26 报告转述。
4. **文本层禁令**（`gate_wording`，对 Markdown 与消息正文都生效，渲染后自检）：
   - 不出现 `实时`、`盘中`、`即时`；
   - `09:26` 只允许作为时间戳的一部分（后接 `:` 秒），例如 `2026-11-11T09:26:00+08:00`；裸写 `09:26` 视为时点宣称，拒绝。
   因此"09:26 实时"这类措辞在结构上无法生成，也不允许被数据（股票名、缺口文案）带进产物。
5. **判断类措辞**（同一条禁令）：不出现 `超预期`、`不及预期`、`低于预期`、`符合预期`、`看多`、`看空`、`建议买入`、`建议卖出`、`目标价`、`大概率`、`必涨`、`必跌`。分档阈值只做描述，`sentiment.thresholds.calibration` 必须为 `none`；"预期"判断只能以**人工核验条件**出现（`recheck_anchors` 的 09:35 复核清单），不写数值阈值、不给结论。

## 三、`auction.md` 结构

顺序固定，缺数据就写"无/未取得"，不省略小节：

1. 标题 `# A 股集合竞价快照 <target_date>`，其后为溯源行：目标交易日、`as_of`（并注明来自快照响应 timestamp）、`run_started_at`、阶段/数据状态、请求（命令、阶段、标的数、来源）、契约版本、时点标记（正常或事后回放两类文案之一）。
2. `## 竞价快照`：表格，列为 代码、名称、竞价价格、涨跌幅%、量比、竞价量、竞价额、未匹配量、开盘分档、量比分档。
3. `## 板块分组`：每组一行（只数、均值、涨停价开盘数、角色），组员缩进列出；无分组写"无分组数据"。
4. `## 市场情绪`：样本数（有涨跌幅/缺失）、四个开盘分档计数与占比、涨停价开盘名单、均值与中位数、量比分档计数、阈值声明（含 `calibration`）、口径自由文本。
5. `## 前一日基准`：请求日/返回日、条数、角色、标签分布、口径；随后是连板梯队对照——`连板高度`（最高 `board_num`）、`梯队计数`（`two_board`…`seven_over`）、`延续率`（`sealed/observed = rate`，注明是 `seal_nextday` 近似代理）、`calibration=none` 与口径文本。梯队取不到时写"未取得前一日梯队（见缺口），不编造连板高度"，高度/延续率留 `null` 而不写 0；整个基准取不到时写"未取得前一日基准（见缺口），不编造基线"。
6. `## 09:35 复核锚点`：每行 `- [kind] <text>`，结尾一句"以上为人工核验条件，脚本不给结论"。
7. `## 持仓联动`：来源、`coverage=unknown`、脱敏代码只数与"不输出数量/成本/市值/盈亏"、快照证据（只渲染标量）、竞价分布、无报价代码；未启用时写"未启用：本次为显式 --codes 运行"。
8. `## 缺口`：逐条列出 `gaps`；无缺口写"无"。
9. `## 数据说明`：数据源、复算口径（数字可用 `quotes` 复算）、时点口径（含 `run_started_at` 也会触发 `degraded`）、免责声明。

## 四、消息正文（Feishu 格式，T6 使用）

纯文本，**不使用 emoji、竖线 `|`、反引号**（群内排版约定），不使用 Markdown 表格。段落间空一行，小节用中文序号：

```text
A 股集合竞价速报 2026-11-11

目标交易日：2026-11-11
快照时间（as_of）：2026-11-11T09:26:00+08:00（来自快照响应 timestamp，非本机时钟）
运行开始：2026-11-11T09:26:03+08:00（Asia/Shanghai，参与回放判定）
阶段 / 数据状态：final / final
请求：market.auction-snapshot --stage final，15 个标的，来源 hithink-finance
契约版本：1.1（schema_version=1）
时点标记：竞价 final（degraded=false）——快照不晚于 09:30，且运行早于 09:30

一、竞价快照
<thscode> <name> 竞价 <auction_price>，涨跌幅 <auction_pct>%，量比 <auction_volume_ratio>

二、板块分组
<label> <count> 只，均值 <mean_pct>%（无分组时为"无分组数据"）

三、市场情绪
样本 N 只；涨停价开盘 a，高开 b，平开 c，低开 d
均值 x%，中位数 y%

四、前一日基准
<date>，N 条（仅作对照）
连板高度 <max_board_num> 板（<date>），延续 <sealed>/<observed> = <rate>（仅作对照）

五、09:35 复核锚点
1. <anchor text>

六、持仓联动
来源 <source>，coverage=unknown，脱敏代码 N 只
无竞价数据：<code>、<code>

七、缺口
1. <gap>

数据源：同花顺集合竞价 final 快照（market.auction-snapshot --stage final）
仅供理论学习和理论练习使用，不构成投资建议
```

事后回放时，时点标记那一行替换为上文第 2 节列出的两种文案之一（快照越窗 / 运行越窗），正文其余部分不变；`09:26 实时` 类措辞同样不可能出现。

T6 送达时，`scripts/deliver.py` 在正文末尾追加一行 `投递幂等键：<sha256>`（同一目标日 + 同一产物摘要 + 同一契约版本 → 同一键；`delivery`/`timing`/`run_started_at` 不参与摘要，所以同一天的重跑得到同一键），用于发送前在服务端消息列表里查重；该行由 `deliver.py` 追加，`render.py` 不感知。发送前正文还要通过 `gate_wording()`、私有字段扫描与飞书 30 KB content 上限，任一不过即不发送并记 `delivery: failed`。发送顺序固定为 **门禁 → 校验 → 投递 → 落盘**：契约不合格的运行不会先发消息再退出 5。

## 五、校验

`render.validate_auction(payload)` 返回违约说明列表（空列表即通过），只用标准库，T7 的 CI 可直接调用；命令行等价形式：

```bash
python3 scripts/render.py --validate <out-dir>/auction.json
```

通过时输出 `{"ok":true,"contract_version":"1.1","schema_version":1}` 并退出 `0`；违约时逐条打印 `error: ...` 到 stderr 并退出 `1`。测试门禁为 `tests/test_render.py::ContractTest`。校验器除结构、类型、枚举与私有/连续字段外，还重算 `degraded`、`timing.budget_status`，并校验 `delivery` 七键与 `benchmark.ladder` 的形状。

## 六、退出码

| 码 | 含义 |
| --- | --- |
| `0` | 产物已写入。前一日基准或连板梯队取不到只是 `gaps` 里的缺口并记 `benchmark: null` / `benchmark.ladder: null`，仍算成功；引擎数据阶段超预算同样以 `0` 退出，并在 `timing.budget_status=over` 与 `gaps` 中如实标注。 |
| `2` | 非交易日（`market calendar` 未收录目标日）。 |
| `3` | 输入/标的池不可用。 |
| `4` | 上游不可用且无法产出可信产物（如 `market calendar` 不可用、快照请求失败或返回 0 条）。**基准/连板梯队取不到不属于 4**，它只是缺口，见上行。 |
| `5` | 契约或时点门拒绝：`timing-unavailable`、`timing-mismatch`、`continuous-session-field`、`forbidden-wording`、`contract-invalid`、`artifact-exists`。此时不写任何产物。 |
| `6` | 投递失败（T6，仅在 `--deliver` 时可能出现）：产物已写入并在 `delivery` 中标注 `failed` 与 `reason`，不自动重试。 |
