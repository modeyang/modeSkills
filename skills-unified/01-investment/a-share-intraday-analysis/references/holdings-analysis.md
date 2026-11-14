# 持仓分析契约

`scripts/holdings_analysis.py` 是纯函数式离线分析器：读取标准输入 JSON 并输出 JSON；不读取账户数据库、不联网、不写文件、不记录输入。调用方负责按 portfolio-sync 只读契约读取和标准化持仓，并独立提供市场、主题/板块和动量分支。

## 输入

- `holdings`: 持仓数组，每项含 `code`、可选 `name`、`quantity`、`market_value`、`cost_basis`、`available_quantity`。后三类个人字段只供调用方内部准备；模块仅用 `market_value` 计算权重，输出不包含持仓名称、数量、成本或可卖数量。
- `account_snapshot`: `as_of` 和 `status`（`current`、`previous` 或 `stale`）。输出字段 `snapshot_status` 取 `current`、`previous_known` 或 `unknown`：`current` 且账户时间与行情时间完全一致时为 `current`；`status` 为 `previous`/`stale` 且有有效账户时间时为 `previous_known`；账户时间早于行情时间，或与行情日期/交易时段不一致时同样为 `previous_known`，并在顶层 `gaps` 标 `snapshot_or_market_time_misaligned`。以下情况 `snapshot_status` 为 `unknown`：账户快照缺失或 `status` 无法识别；快照时间缺失、无效或不含时区；缺少有效行情时间；账户快照时间晚于行情时间。模块展示账户快照时间和行情时间，不把旧持仓描述成当前持仓。
- `market`: `status`（默认为 `ok`）、`as_of`、`items`。每项含 `code`、`change_pct` 和可选的行情 `evidence` 字符串列表；仅字符串 `quote` 和 `5m acceleration` 会作为 detail 投影，其它字符串不输出。行情证据只能从对象中投影 `window`、`change_pct`、`source`、`time`（字符串或有限数值）及有限数值 `value`。失败/缺失分支不抛弃其他输入，转成 gaps。
- `themes`: `status` 与 `items`。主题项含 `name`、可选 `change_pct` 和 `companies`；公司项含 `code` 及 `exposures`（可带来源的 `level`、`claim`、`source`）。主题按代码精确匹配。
- `momentum`: `status` 与 `items`；逐股 `change` 仅在字符串时投影，表示相对此前观察的变化标签。`evidence` 对象仅投影字符串/有限数值 `window`、`change_pct`、`source`、`time` 和有限数值 `value`；其他字段、嵌套值及空证据会省略。失败或缺项时输出缺口。`news`: 有效状态为 `status: ok`；缺失或不可用时组合层和总 gaps 都标 `news_unavailable`。
- `account_fields`: 可用的 `cash`、`financing`。`trading_fields`: `available_quantity`、`restrictions`、`lot_size`、`fees`。这里只检查字段是否已提供，不据此生成交易指令。

## 输出与口径

- 逐股输出主题匹配、个股涨跌、个股相对主题涨跌、动量变化、安全标量证据、条件性观察、失效点、权重、分支缺口与 `attention_order`。关注顺序只依据行情缺口和证据完整度，取 `优先复核风险`、`等待确认`、`保持跟踪` 三档，不表达买卖指令或未经证实阈值。
- 权重分母是所有输入持仓中有效正数市值之和，显式命名为 `supplied_holdings_market_value`。未提供有效分母时权重为 null。主题重叠按主题累计匹配持仓权重；同一持仓可计入多个主题。
- 集中度报告最大单一持仓权重。风险贡献代理为 `持仓权重 × |个股涨跌幅|`，在有行情数据的持仓间归一化；该值是描述性行情代理，不是账户损失、波动率或风险预测。
- 缺现金/融资时不推断总仓位或杠杆。缺可卖数量、交易限制、交易单位或费用时，只能条件性观察，不判断做 T 可行性。输出不含委托或自动交易指令。
- 分支失败只产生缺口，错误文本不回显；其余可用分支和组合持仓市值分析继续输出。行情缺失仍在对应持仓标记 `quote_unavailable`。有限输入的市值求和或风险代理乘法溢出时，对应分母、权重或风险贡献输出 null 并在 gaps 标明；缺失不表示无风险。
- 不持久化、不记录或外发任何输入；测试仅使用合成数据。
