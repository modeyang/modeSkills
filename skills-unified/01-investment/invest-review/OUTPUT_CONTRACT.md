# 复盘写入契约

完成分析并自行核实证据后，必须调用本技能的 `scripts/write_review.py` 写入；不要直接手工写入。该脚本不采集、不联网、不发布，也不生成分析；它只检查输入结构和快照日期等可机器验证的条件，无法证明交易日、历史日终证据、行情、对账或分析真实性，Agent 仍须按规范流程核验。调用前从当前 SCHEMA 确认以下路径仍适用；若不适用则停止并报告。确保没有其他进程同时修改该日目录。

将下面的 JSON 对象通过标准输入交给 `python3 <本技能目录>/scripts/write_review.py --root <知识库绝对路径>`；不要将含账户信息的输入写入公共临时文件或命令行参数：

- `date`：目标日 `YYYY-MM-DD`；`trading_day`：核验后的布尔值，必须为 `true`。
- `snapshot`：从 portfolio-sync 返回的单个原始快照对象，包含 `date`、带时区的 `source_time`、`fetched_at`、`provenance`、`date_confirmed`、`completeness`、`account_id`、`account`、`positions`；不要改写数值或升级证据状态。
- 历史日提供 `historical_eod_evidence` 对象，包含目标 `date`、可追溯的 `source` 和说明日终依据的 `description`；脚本只检查字段，Agent 必须核实其真实性和日期。
- `result_reconciled`：依据结果门核验的布尔值；为 `false` 时复盘必须含 `结果：N/A（数据不可对账）`。
- `outputs`：键为以下两个文件名，值为 Agent 编写并校验的完整 UTF-8 文本：
  - `trades.md`：当日成交流水与汇总说明
  - `trade_review.md`：交易复盘审计，必须包含“数据质量门”“结果评价”“过程评分”“事实”“计算”“推断”“流程改进”各节

**持仓数据源收敛说明**：依据系统架构准则，持仓数据已由 `portfolio-sync` 统一维护于私有 SQLite 数据库（`portfolio.sqlite`）与 Supabase 发布表中；复盘流程不再在每日目录下生成 `holdings.md` 或 `holdings.json`，亦不再维护 `latest_holdings.md/json` 软链接。下游技能统一对接 `portfolio-sync` 或 `scripts/get_latest_holdings.py` 查询最新持仓。

日期目录可已存在，但两个目标文件必须全部不存在；逐个独占创建失败时仅回滚本次创建的文件。脚本拒绝符号链接日期目录。
