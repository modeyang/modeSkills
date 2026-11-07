# 操作指南

**本机发布阻塞（2026-11-04 记录，恢复状态尚未核验）：** 上次手工发布的远端事件身份与本地 outbox 不一致，且本地游标曾被人工写入。常规同步不能证明历史事件已补齐或去重；先只读核对远端事件、本地 outbox、游标及身份派生方式，完成恢复和核验前不要执行发布、确认或手动推进游标。原排障草稿保存在本机更新前备份中。

以下路径相对本技能目录。需要 Python 3.11+、Node.js、OpenCLI 和已登录的浏览器桥；直连需 libpq 和目标数据库私有凭据。先只读检查 `opencli doctor`、`opencli tzzb whoami`、`opencli tzzb-raw --help`。适配器由 `scripts/opencli/tzzb_raw.js` 和 `.mjs` 安装至 OpenCLI 的 `tzzb-raw` 目录，覆盖前检查现有文件。

私有 SQLite、密钥、字段白名单配置以及导出的 SQL 必须在 Git 工作树之外的 0700 目录中，文件为 0600。下面变量仅在私有环境设置，不写进仓库或对话：`PORTFOLIO_DB`、`PORTFOLIO_KEY`、`PORTFOLIO_CONFIG`、`PORTFOLIO_ACCOUNT`、`PORTFOLIO_SQL`。白名单配置例如：

```json
{"execution_fields":["code","quantity","price","amount","fees","side"],"position_fields":["code","quantity","cost","price","market_value"],"account_fields":[]}
```

配置必须是远端允许字段的子集。发布后数据可能公开，参见 [数据契约](data-contract.md)。

## 密钥与发布域

去首尾 ASCII 空白后正好 64 位十六进制文本解码为 32 字节；否则使用原始文件字节。为了兼顾 issue 中冲突的规则，恰好 64 个可打印 ASCII 非十六进制字符视为可能输错的文本并拒绝；包含非可打印字节的 64 字节二进制材料仍按原样使用。其他原始密钥至少 32 字节。不要打印密钥或重新编码已有密钥。

首次绑定的域为 HMAC-SHA256(key, 紧凑 JSON `["publication-domain", account_id]`)；已绑定的旧域可为 `["account", account_id]`。两种候选在发布事务中由服务端现有 `publish()` 验证，只有明确的 `publication domain mismatch` 才尝试旧域，其他异常立即回滚。已有域不被修改；两者不匹配或旧库有事件但没有域时停止。事件和对象 ID 的派生不随域选择改变。

## 执行

```sh
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" collect --account "$PORTFOLIO_ACCOUNT"
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" status
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" latest --account "$PORTFOLIO_ACCOUNT"
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG"
```

采集成功须为 `complete`，核对 observed、date_confirmed、完整性与上游成交数。直连要求准确的目标主机、`PGSSLMODE=verify-full`、显式 `PGPASSWORD`，以及数据库、用户名和端口；不要在命令行传密码。每批最多 100 行，重复至 `processed=0`。服务端提交后，本地 SQLite 在独立事务中一起更新游标和指纹；两库之间不可能原子提交，提交成功但确认丢失时通过确定性事件 ID 幂等重试。

无数据库密码时可离线渲染并通过已授权的 linked CLI 或 SQL 工具执行：

```sh
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG" --emit-sql "$PORTFOLIO_SQL"
# 确认当前 linked 项目为预期目标后：
supabase db query --linked -f "$PORTFOLIO_SQL"
# 先在私有环境设置 SUPABASE_ACCESS_TOKEN（需有该项目 Management API 查询权限）
# 独立只读验证目标与该文件对应的完整批次，再原子推进本地游标：
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG" --acknowledge "$PORTFOLIO_SQL" && rm -f "$PORTFOLIO_SQL"
```

整个文件须同一次执行、同一事务，不能拆开；SQL 是明文 payload 的私有副本。导出本身不推进游标；`--acknowledge` 重新生成当前批次并与文件逐字节比较，通过独立的只读连接验证目标域及每个事件的 ID、类型、时间和完整 payload，成功后在同一个 SQLite 事务中更新游标、目标指纹和批次摘要。同一已确认文件重试为无操作；确认失败时保留文件并重试，成功后再导出下一批。输出文件原子替换，写入失败时旧文件可能仍存在，不得执行失败命令留下的旧文件。

确认使用 `SUPABASE_ACCESS_TOKEN` 调用 Supabase Management API 的只读查询，不需要数据库密码或 CLI link。项目 ref 固定为 `zedehsvacuononzgwvkk`，来自本工具已有的 TradingBot 主机配置；API 地址固定，忽略代理和证书环境覆盖并拒绝重定向。令牌必须有该项目的数据库查询权限；不要打印令牌，确认完成后从环境移除。执行导出的 SQL 时仍须自行确认 CLI 的 linked 项目：若执行到其他项目，确认不会推进游标。API 错误、权限不足、域或事件不匹配均失败并保留游标；已确认文件重试只返回无操作。直连状态（包括没有输入指纹的旧状态）不能切换至 Management API 导出或确认：原指纹无法证明数据库与 API 目标相同，因而导出前即拒绝。Management API 状态也不能切换到直连发布。需要切换时，先备份本地账本并只读核对两端数据库身份和全部历史事件，制定独立的迁移与对账方案；未经单独授权不要修改游标、清库或重放历史。两库无法原子提交：远端已提交而本地未更新时，重复执行同一文件并确认是幂等的。执行后还应只读核验 `current_snapshot()`；不得更改 link 或远端域绕过目标验证。

## 合成测试

从本技能目录运行；需要 `initdb`、`pg_ctl`、`psql`、Node.js 在 PATH：

```sh
python3 -m unittest discover -s tests -v
```

测试只使用合成数据、私有临时目录和监听 Unix socket 的临时 PostgreSQL；不连接生产环境。
