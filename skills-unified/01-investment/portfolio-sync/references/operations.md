# 依赖、通道与命令

实现唯一来源是 INVESTRAG 仓库的 `scripts/portfolio_collector.py`、`scripts/portfolio_sync.py`、`scripts/portfolio_publication.sql` 和 `scripts/opencli/tzzb_raw.js`、`tzzb_raw.mjs`；技能目录不保存第二份代码。更细的契约在该仓库的 `docs/portfolio-collector.md`、`docs/portfolio-sync.md`、`docs/portfolio-publication.md`。以下命令均在该仓库根目录执行。

## 所需 INVESTRAG 版本（未合并分支）

本节记录的通道与参数只在分支 `integration/portfolio-sync` 上实现，尚未合入 `main`：

| 能力 | 分支提交 | `main` 现状 |
|---|---|---|
| `--emit-sql` 渲染；发布域派生 `["account", <account_id>]` | `fbb330925` | 无 `--emit-sql`；域标签仍是 `["publication-domain", …]` |
| 成交 `oid+vid` 组合身份 | `5c3f4bb15` | 只有 `history_id` |
| 采集器失败 `reason` 拆分与成交 `entry_time` | `deb416df4` | 失败统一为 `adapter_unavailable_or_upstream_error` |
| 发布密钥按文件形态加载（64 位十六进制解码 / 原始字节） | `10be2e17c` | 只按原始字节读取；用 64 位十六进制密钥文件会算出另一个域 |

`{"status": …}` 的 JSON 输出形状 `main` 上已有（`complete` / `incomplete` + `reason`），但下表的 `reason` 词表只在该分支成立。分支合入 `main` 后，本节改为版本要求。

## 依赖（全部只读检查）

| 依赖 | 检查方式 | 期望 |
|---|---|---|
| Python | `python3 --version` | ≥ 3.11（脚本只用标准库，依赖 `datetime.UTC` 与 `zip(strict=)`） |
| Git | `git -C ~/.local/share/investrag-portfolio rev-parse --is-inside-work-tree` | 必须失败：采集器与同步器都拒绝位于 Git 工作树内的私有文件 |
| OpenCLI + Node.js | `opencli --version` | 实测 2.0.2 |
| 浏览器桥 | `opencli doctor` | `data.connectivity.ok: true`、`data.extensionConnected: true`、`issues: []` |
| 账本登录态 | `opencli tzzb whoami` | `data.logged_in: true`；失败时 `error.code` 为 `AUTH_REQUIRED`（未登录）或其他上游错误 |
| 只读适配器 | `opencli tzzb-raw --help` | 列出 `read`；`read` 的 `--kind` 仅接受 `accounts`、`positions`、`trades` |
| 私有目录 | `ls -ld ~/.local/share/investrag-portfolio` | `drwx------`（0700） |
| 私有文件 | `ls -l ~/.local/share/investrag-portfolio` | `portfolio.sqlite`、`publication.key`、`publication.json` 均 `-rw-------`（0600）；密钥文件按形态判定后的密钥材料须 ≥ 32 字节（64 位十六进制文本即 32 字节） |
| libpq | `python3 -c "import ctypes.util; print(ctypes.util.find_library('pq'))"` | 输出库路径；为空时同步器回退到 `pg_config --libdir` |
| 发布目标 | 同步器常量 `TRADINGBOT_HOST` | `db.zedehsvacuononzgwvkk.supabase.co`，`PGHOST` 必须逐字符一致 |
| 对账渠道 | `supabase --version`，项目已 link | Supabase CLI 只用于只读对账与执行渲染出的 SQL；其管理令牌**不是**数据库密码 |

只读适配器安装：把 `scripts/opencli/tzzb_raw.js` 和 `tzzb_raw.mjs` 复制到 `~/.opencli/clis/tzzb-raw/`。覆盖前先比对现有文件，保留本地修改；适配器只调用 `account_list`、`stock_position`、`get_money_history`，使用已登录 browser context，`userid` 只在页面内使用、不输出。原始正文可能含私密数据，不要手动运行后分享输出。

## 私有文件与配置

- 位置固定在工作树之外（默认 `~/.local/share/investrag-portfolio/`），目录 0700、文件 0600。
- `publication.key`：按**文件形态**判定密钥，不做任何重编码（分支 `integration/portfolio-sync` 的 `10be2e17c`）：
  - 去掉首尾空白（含结尾换行、`\r\n`，大小写不限）后正好 64 个十六进制字符 → 解码出的 32 字节即密钥；`openssl rand -hex 32` 直接写出的就是这种形态。
  - 其他内容 → 按文件原始字节使用，不去空白、不解码。
  - 发布域派生固定为 `HMAC-SHA256(<判定后的密钥材料>, JSON["account", <account_id>])`。两种形态只有承载同一 32 字节材料时才等价；改写形态（把十六进制文件再编码一次、把二进制写成别的表示）会改变域与本地游标指纹。切换前先用新文件核对远端 `settings.publication_domain`（只能只读查询），不一致时修文件形态，**不改远端域**。判定后短于 32 字节一律拒绝（`key too short`）。
  - 该派生有固定合成向量可对照：密钥材料 `b'k'*32`、账户 `a` 时域为 `3dcf0796fa4a670605aa74a65f121bc2d5ff4c0f1d39735458fb0f1c18009d4e`；用它的 64 位十六进制文本（含结尾换行）写入密钥文件必须得到同一个域。`tests.test_portfolio_sync` 与 `tests.test_portfolio_end_to_end` 都断言这一点。合成向量只证明代码与本节公式一致，不等于远端已部署值；远端现值仍未核验。
- `publication.json`：字段白名单，三个键都必须存在且值域受限：

```json
{"execution_fields":["code","quantity","price","amount","fees","side"],
 "position_fields":["code","quantity","cost","price","market_value"],
 "account_fields":["assets","cash","liabilities","currency"]}
```

远端 `portfolio_publication.settings` 的同类数组必须是本配置的超集（代码侧强制）；否则发布端以 `unsupported execution field` / `unsupported position field` / `unsupported account field` 拒绝整批。远端 `settings` 的实际取值**未核验**，只能只读查询确认。

## 发布侧 PostgreSQL 环境

同步器通过 `ctypes` 加载 libpq，单进程单连接单事务（远端能否连通、以什么密钥口径连通，均未核验）：

- `PGHOST`：只能是 `db.zedehsvacuononzgwvkk.supabase.co`（direct host，不是连接池地址）。
- `PGSSLMODE`：只能是 `verify-full`；证书须通过完整链与主机名校验，可用 `PGSSLROOTCERT` 指定受信 CA。
- `PGPORT`（默认 5432）、`PGDATABASE`、`PGUSER`：须匹配 `[A-Za-z0-9_.-]+`。
- `PGPASSWORD`：必须非空，且只经私有环境或凭据管理注入，不进入命令行、日志、SQLite 或 Git。
- 其他 `PG*` 变量一律拒绝（`unsupported libpq environment`）；GSS 加密被禁用，以保证走 TLS 验证。
- 连接参数固定 `connect_timeout=10`；只授予隔离写入角色，写凭据不给只读消费者。

Supabase CLI 用 `supabase db query --linked -f <file>` 执行渲染出的 SQL；它与管理令牌都不是数据库密码，不能替代 `PGPASSWORD`。

## 通道层级

1. **直连（主通道）**：`portfolio_sync.py` 直连 libpq，单进程、单连接、单事务，每批最多 100 条；远端按 event ID 幂等，冲突即整批回滚且不推进游标。单批事件数与耗时受 outbox 行数、成交页数与上游响应影响，**未测量**；远端连通性、部署状态与密钥口径**均未核验**——本文不声明该通道当前可用。
2. **`--emit-sql`（fallback）**：无数据库密码时把 outbox 渲染成可执行 SQL，再用 `supabase db query --linked -f` 或 `psql -f` 一次往返执行。只读私有文件，不连接数据库、不联网、不建 staging 表。
3. **MCP SQL（最后手段）**：只在直连与 CLI 都不可用时人工使用，不进入任何自动流程；仍受发布域、字段白名单与事件 ID 幂等约束。

## 命令序列

门禁（全部只读）：

```sh
opencli doctor
opencli tzzb whoami
opencli tzzb-raw --help
ls -ld ~/.local/share/investrag-portfolio && ls -l ~/.local/share/investrag-portfolio
python3 -c "import ctypes.util; print(ctypes.util.find_library('pq'))"
```

采集与本地证据（`--db` 是顶层参数，必须位于子命令前；省略时用默认私有库）：

```sh
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" collect --account "$PORTFOLIO_ACCOUNT"
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" status
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" latest --account "$PORTFOLIO_ACCOUNT"
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" trades --account "$PORTFOLIO_ACCOUNT" --start 2026-11-01 --end 2026-11-04
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" snapshots --date 2026-11-04
```

- `--account` 取 tzzb-raw 账户列表中的身份字段（`manual_id` / `fund_key` / `fundid` / `custid`），不是别的适配器的展示 ID。实测手工账户的 `manual_id` 会以 JSON 数字返回，采集器要求字符串因而报 `ambiguous_accounts`；证券账户可用。已有私有库的 `publication_account` 与 `observed_snapshots.account` 保存的就是这个身份。
- 一个发布库只对应一个账户。指定 `--account` 时只采集该账户；省略时尝试全部账户，但多账户 outbox 会被同步器拒绝（`multiple publication accounts`），需拆成各自独立的私有库。
- `latest`、`trades`、`snapshots` 输出含证券与金额明细，只在私有通道读取。

发布（直连，主通道）：

```sh
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG"
```

每批最多 100 条，重复调用直到 `processed` 为 0；成功提交后同步器把本地 outbox 游标推进到最后一条已投递行。失败时只输出 `{"status":"error","reason":"sync_failed"}`，退出码 1。

发布（`--emit-sql` fallback）：

```sh
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG" --emit-sql "$PORTFOLIO_SQL"
supabase db query --linked -f "$PORTFOLIO_SQL"
```

渲染的实际语义：`BEGIN` + `set_config('portfolio_publication.domain', …, true)` + 每条事件一次 `portfolio_publication.publish()` + `COMMIT`，无 staging 表；文件以 0600 创建且不跟随符号链接；同一 outbox 两次渲染逐字节相同；事件数等于输入行数；出现 `$p$` 定界符冲突时拒绝渲染。

注意两点：渲染取的是 `publication_outbox` 中 seq 最小的前 100 行，与本地同步游标无关（`--emit-sql` 不读 `portfolio_sync_state`）；渲染也不推进游标，因此执行后下一次直连仍会按游标投递。outbox 超过 100 行时渲染只能覆盖最早一批，其余需要直连通道。

远端只读对账（Supabase CLI 或 MCP SQL）：

```sql
SELECT seq, source_time, payload->>'provenance', payload->>'date_confirmed', payload->>'complete'
FROM portfolio_publication.current_snapshot();
SELECT count(*), min(source_time), max(source_time)
FROM portfolio_publication.events
WHERE kind = 'execution' AND source_time >= '2026-11-04T00:00:00+08:00'
  AND source_time < '2026-11-05T00:00:00+08:00';
SELECT publication_domain FROM portfolio_publication.settings;
```

判据：`current_snapshot().source_time` 等于本地 `latest` 的 `source_time`；当日 `execution` 条数与本地一致；核对域时用本地密钥算 `HMAC-SHA256(key, JSON["account", <account_id>])` 与 `settings.publication_domain` 对照（该值不在本地缓存，只能只读查询）。

## 验收与基线

全部验收命令在 INVESTRAG 仓库根目录执行，需要 `initdb`、`pg_ctl`、`psql` 在 `PATH` 上（缺失会直接报错，不会静默跳过）：

```sh
python3 -m unittest tests.test_portfolio_collector tests.test_portfolio_sync tests.test_portfolio_publication tests.test_portfolio_end_to_end
```

`tests/test_portfolio_end_to_end.py`（4 个用例）是本技能的主验收，把 T1–T3 串成一条：stub 采集器的 `fetch_raw`（合成账户、1 个持仓、1 笔成交）→ 在 `tempfile` 生成的 0700 目录（不在任何 Git 工作树内）写入 0600 私有 SQLite → `--emit-sql` 在无 `PG*` 环境下离线渲染 → 用 `psql -f` 在只监听私有 Unix socket 的临时 PostgreSQL 上执行。可核对的判据：

| 判据 | 断言位置 |
|---|---|
| 采集 `status=complete`、`trade_conflicts=0`，本地 `latest` 给出 `provenance=observed`/`date_confirmed=true`/`completeness=complete` | `test_synthetic_collection_publishes_through_emitted_sql` |
| 渲染 `emitted` 等于事件数（快照 + 成交共 2 条），文件 0600，`publish(` 语句 2 条 | 同上 |
| 64 位十六进制密钥文件的发布域等于本节公式 `HMAC-SHA256(解码后 32 字节, JSON["account", <id>])` | 同上 |
| 执行后 `events` 共 2 行、`settings.publication_domain` 等于该域；同一文件再执行一次仍 2 行且不报错（幂等） | 同上 |
| 以 `portfolio_reader` 读 `current_snapshot()`，持仓字段与本地 observed 快照一致，`source_time` 相同 | 同上 |
| 采集器三种失败各自给出可区分 reason（`adapter_missing` / `auth_required` / `upstream_blocked`），outbox 为空、渲染 `emitted` 为 0、执行后 `events` 为 0 | `test_collector_failure_reasons_stop_before_any_publication` |
| 换账户后域不同，执行以 `publication domain mismatch` 停机且不新增行、不改 `settings.publication_domain` | `test_publication_domain_mismatch_stops_without_writing` |
| 已进入 `quarantined_events` 的事件重新发布被拒绝（`quarantined event cannot be republished`），整批回滚 | `test_quarantined_event_cannot_be_republished` |

验收的边界（这些都不是它证明的东西）：不读取真实账户、不读取 `~/.local/share/investrag-portfolio` 下的真实密钥、不连接也不写入远端、不核验远端已部署的 `settings`、`quarantined_events` 或 `portfolio.domain` 现值、不测量耗时，也不证明直连通道可用。远端判据仍只能现场只读查询。

没有可引用的耗时或事件数基线：事件数受 outbox 与成交页数影响，未测量。回退到手工分批 + 多轮往返不是可接受的路径，但这不构成任何已知耗时数字的声明。
