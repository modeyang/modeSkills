# 复盘写入契约

完成分析并自行核实证据后，必须调用本技能的 `scripts/write_review.py` 写入；不要直接写入或更新链接。该脚本不采集、不联网、不发布，也不生成分析；它只检查输入结构和快照日期等可机器验证的条件，无法证明交易日、历史日终证据、行情、对账或分析真实性，Agent 仍须按上述流程核验。调用前从当前 SCHEMA 确认以下路径仍适用；若不适用则停止并报告。确保没有其他进程同时修改该日目录或 latest 链接。

将下面的 JSON 对象通过标准输入交给 `python3 <本技能目录>/scripts/write_review.py --root <知识库绝对路径>`；不要将含账户信息的输入写入公共临时文件或命令行参数：

- `date`：目标日 `YYYY-MM-DD`；`trading_day`：核验后的布尔值，必须为 `true`。
- `snapshot`：从 portfolio-sync 返回的单个原始快照对象，包含 `date`、带时区的 `source_time`、`fetched_at`、`provenance`、`date_confirmed`、`completeness`、`account_id`、`account`、`positions`；不要改写数值或升级证据状态。
- 历史日提供 `historical_eod_evidence` 对象，包含目标 `date`、可追溯的 `source` 和说明日终依据的 `description`；脚本只检查字段，Agent 必须核实其真实性和日期。
- `result_reconciled`：依据结果门核验的布尔值；为 `false` 时复盘必须含 `结果：N/A（数据不可对账）`。
- `outputs`：键为以下四个文件名，值为 Agent 编写并校验的完整 UTF-8 文本。`holdings.json` 顶层必须包含与输入完全一致的 `snapshot`、`date`、`positions`、`snapshot_date_confirmed=true`，以及与快照账户字段一致并补入 `account_id` 的 `account`；还须包含非空 `source`、独立查询时实际记录的带时区 `query_time`（与采集时间 `fetched_at` 不同）、`account_updated_at`（缺失用 null）和 `gaps` 字符串数组。历史日须原样保留 `historical_eod_evidence`。这些顶层字段兼容 portfolio-sync 的 `import-holdings`，导入仍为未核验状态。其余文件须包含符合 SCHEMA 的真实内容；不得用模板或占位内容冒充分析。

日期目录可已存在，但四个目标文件必须全部不存在；逐个独占创建失败时仅回滚本次创建的文件。脚本拒绝符号链接日期目录或普通 latest 文件。现有 latest 必须是两个指向同一日期目录内普通文件的规范相对链接，JSON 必须有效且日期与目录一致；拒绝路径越界、符号链接目标及冲突证据。目标日已通过完整验证且严格晚于现有日期时，旧版 JSON 可以缺少来源或历史日终元数据；仅凭日期判断入口更新，不将旧数据视为历史分析证据，保留旧文件。现有日期等于或晚于目标日时，嵌套格式仍须满足完整写入契约，扁平格式须具备适用的快照、账户及历史日终证据；证据不足时停止并保留链接。结果评价为 N/A 不影响合格快照更新入口。JSON 全文拒绝非有限数字。两个链接各自通过原子替换更新，但不能作为一组原子更新；链接替换失败且恢复成功时删除本次创建的文件，以便重试；恢复或文件回滚失败时保留未删除的文件并明确提示人工检查。脚本不防护并发写入或系统崩溃，执行时需要独占该输出目录。
