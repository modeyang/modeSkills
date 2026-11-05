# 操作指南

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
rm -f "$PORTFOLIO_SQL"
```

整个文件须同一次执行、同一事务，不能拆开；SQL 是明文 payload 的私有副本。导出读取并校验游标对应的密钥与配置指纹但不推进游标，因此反复导出得到同一批，超过 100 行时需直连成功推进后才能导出后续批次。旧版本地状态没有输入指纹时，导出需要设置与原直连一致的 `PGHOST`、`PGPORT`、`PGDATABASE`、`PGUSER` 和 `PGSSLMODE` 以验证原指纹，无需密码或联网；下一次成功直连后写入输入指纹。执行后只读核验目标、域、事件和 `current_snapshot()`；导出成功不证明远端提交。不得现场改 link 或远端域来绕过目标验证。匿名读取是否开放及实际远端部署状态须现场核实。

## 合成测试

从本技能目录运行；需要 `initdb`、`pg_ctl`、`psql`、Node.js 在 PATH：

```sh
python3 -m unittest discover -s tests -v
```

测试只使用合成数据、私有临时目录和监听 Unix socket 的临时 PostgreSQL；不连接生产环境。
