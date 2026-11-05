# 依赖、通道与命令

实现唯一来源是 **INVESTRAG 仓库**的 `scripts/portfolio_collector.py`、`scripts/portfolio_sync.py`、`scripts/portfolio_publication.sql`、`scripts/portfolio_idempotency_migration.sql` 和 `scripts/opencli/tzzb_raw.js`、`tzzb_raw.mjs`；技能目录不保存第二份代码。下文的 `scripts/…`、`tests/…`、`docs/…` 以及 `opencli/tzzb-raw` 适配器路径**都指 INVESTRAG 仓库**里的文件，不是本技能仓库的 `docs/`。更细的契约是该仓库的 `docs/portfolio-collector.md`、`docs/portfolio-sync.md`、`docs/portfolio-publication.md`；发布暴露面见本目录 [data-contract.md](data-contract.md)。以下命令均在 INVESTRAG 仓库根目录、且在分支 `integration/portfolio-sync`（或其 ticket 分支）的工作树上执行；不要在 `main` 上跑。

## 所需 INVESTRAG 版本（未合并分支）

本节记录的通道与参数只在分支 `integration/portfolio-sync` 上实现，尚未合入 `main`：

| 能力 | 分支提交 | `main` 现状 |
|---|---|---|
| `--emit-sql` 渲染；发布域派生 `["account", <account_id>]` | `fbb330925` | 无 `--emit-sql`；域标签仍是 `["publication-domain", …]` |
| 成交 `oid+vid` 组合身份 | `5c3f4bb15` | 只有 `history_id` |
| 采集器失败 `reason` 拆分与成交 `entry_time` | `deb416df4` | 失败统一为 `adapter_unavailable_or_upstream_error` |
| 发布密钥按文件形态加载（64 位十六进制解码 / 原始字节） | `10be2e17c` | 只按原始字节读取；用 64 位十六进制密钥文件会算出另一个域 |
| `--emit-sql` 读本地游标、输出路径校验、`oid_vid`→`history_id` 反向守卫、`entry_time` 刷新前留证 | `0ff6ed62f` | 均无：渲染总从最旧 100 行起、输出路径不校验、身份迁移只单向守卫、刷新会丢旧 payload 的 `evidence_sha256` |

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
| 私有文件 | `ls -l ~/.local/share/investrag-portfolio` | `portfolio.sqlite`、`publication.key`、`publication.json` 均 `-rw-------`（0600）；密钥文件按形态判定后的密钥材料须 ≥ 32 字节（64 位十六进制文本即 32 字节）；`--emit-sql` 的输出文件同目录、同样 0600，用后即删 |
| libpq | `python3 -c "import ctypes.util; print(ctypes.util.find_library('pq'))"` | 输出库路径；为空时同步器回退到 `pg_config --libdir` |
| 发布目标 | 同步器常量 `TRADINGBOT_HOST` | `db.zedehsvacuononzgwvkk.supabase.co`，`PGHOST` 必须逐字符一致 |
| 对账渠道 | `supabase --version`；`cat supabase/.temp/project-ref`（或 `supabase/config.toml` 的 `project_id`） | 必须已 link 到 TradingBot `zedehsvacuononzgwvkk`；CLI 只用于只读对账与执行渲染出的 SQL，其管理令牌**不是**数据库密码 |

只读适配器安装：把 `scripts/opencli/tzzb_raw.js` 和 `tzzb_raw.mjs` 复制到 `~/.opencli/clis/tzzb-raw/`。覆盖前先比对现有文件，保留本地修改；适配器只调用 `account_list`、`stock_position`、`get_money_history`，使用已登录 browser context，`userid` 只在页面内使用、不输出。原始正文可能含私密数据，不要手动运行后分享输出。

## 私有文件与配置

### 本机私有变量

本文命令里的路径与账户只通过本机私有变量传入，只在当前 shell 或凭据管理中定义，不写进仓库、提交信息、对话或日志。

| 变量 | 指向 | 约束 |
|---|---|---|
| `PORTFOLIO_DB` | 私有 SQLite | 父目录 0700、文件 0600、不在 Git 工作树内 |
| `PORTFOLIO_KEY` | 发布密钥文件 | 同上；判定后密钥材料 ≥ 32 字节 |
| `PORTFOLIO_CONFIG` | 字段白名单 JSON | 同上；三个数组键齐全 |
| `PORTFOLIO_ACCOUNT` | 账本账户身份 | 只作命令参数，不写入文档与提交 |
| `PORTFOLIO_SQL` | `--emit-sql` 输出文件 | 同一私有目录；执行后立即删除 |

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

### fallback 前置门禁

`--emit-sql` 的渲染本身是离线的，风险都在执行那一步：`supabase db query --linked` 打的是**本地已 link 的项目**，`psql` 打的是 `PG*` 指向的服务器。执行前必须先确认目标就是 TradingBot（`zedehsvacuononzgwvkk`），三条都要过：

1. 仓库已 link 且 ref 正确：
   ```sh
   supabase --version
   cat supabase/.temp/project-ref 2>/dev/null || grep -E '^project_id' supabase/config.toml
   ```
   期望 `zedehsvacuononzgwvkk`。**不要**在没有密码、没有核对目标的情况下现场 `supabase link --project-ref …` 去补这一步：link 只改本地指针，会把后续 `--linked` 命令导向你输入的那个项目。
2. 缺 link 或 ref 不符时，改走下面两条路径之一，并在报告里写明实际用的目标。不要用「先 link 再执行」凑成一次投递，也不要在没有密码的情况下现场 link。

   直连（需要 `PGPASSWORD`，`PGHOST` 必须是 direct host）：

   ```sh
   python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG"
   # 或直接执行同一份渲染文件（同样要求 direct host 与 verify-full）
   PGSSLMODE=verify-full psql -X -v ON_ERROR_STOP=1 -f "$PORTFOLIO_SQL"
   ```

   MCP SQL（最后手段）：在**显式选择 TradingBot（`zedehsvacuononzgwvkk`）**的项目上下文里，把整份文件作为**一次**语句批提交（同一事务）；不要逐条粘贴，也不要换成别的项目。提交后按第 3 步只读核对域与事件数。
3. 执行前后各做一次只读核对，确认落到同一个项目：`SELECT publication_domain FROM portfolio_publication.settings;` 与 `SELECT count(*) FROM portfolio_publication.events;`（`current_database()` 在 Supabase 上恒为 `postgres`，不能用来识别项目）。域必须等于本地 `HMAC-SHA256(判定后的密钥材料, JSON["account", <account_id>])`；为 `NULL` 只允许出现在空库首次发布，且此时必须靠第 1 步的 ref 确认目标。执行后再查一次：事件数增加量等于 `emitted`（重复执行时为零），域未变。

渲染文件是明文 payload 副本：放在 0700 私有目录、0600，执行完立刻删除（`rm -f "$PORTFOLIO_SQL"`），不要留在 `/tmp`、仓库、工作区缓存或 shell 历史里；不要把它贴进对话或提交。

## 命令序列

门禁（全部只读）：

```sh
opencli doctor
opencli tzzb whoami
opencli tzzb-raw --help
ls -ld ~/.local/share/investrag-portfolio && ls -l ~/.local/share/investrag-portfolio
python3 -c "import ctypes.util; print(ctypes.util.find_library('pq'))"
```

采集与本地证据（`--db` 是**采集器**的顶层参数，必须写在子命令之前；省略时用默认私有库）：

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

注意 `--db` 在本脚本里只是普通选项（该脚本没有子命令，位置不限），与采集器要求写在子命令之前的顶层 `--db` 位置要求不同。

同步失败只给通用原因，按下面顺序只读排除，先确认本地再确认远端：

1. 本地 outbox 是否有待投递行、游标与指纹是否自洽：只读查询 `SELECT count(*), min(seq), max(seq) FROM publication_outbox;` 与 `SELECT cursor, fingerprint FROM portfolio_sync_state;`（表缺失＝从未成功投递）。
2. 目标参数是否合法：`PGHOST` 与 `TRADINGBOT_HOST` 逐字符一致、`PGSSLMODE=verify-full`、`PGPASSWORD` 非空、除白名单外没有其他 `PG*` 变量。
3. libpq 是否可加载（`ctypes.util.find_library('pq')` 或 `pg_config --libdir`），端口与 DNS 是否可达。
4. 字段白名单：本地 `publication.json` 是否为远端 `settings` 数组的子集（远端只能只读查询，见下）。
5. 远端拒绝：事件内容冲突、快照 revision 冲突、隔离命中或唯一索引冲突，按排障文档逐项比对。

每一步都只读；不要用删游标、删表或重放来试探原因。

发布（`--emit-sql` fallback）：

```sh
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG" --emit-sql "$PORTFOLIO_SQL"
supabase db query --linked -f "$PORTFOLIO_SQL"
```

渲染的实际语义：`BEGIN` + `set_config('portfolio_publication.domain', …, true)` + 每条事件一次 `portfolio_publication.publish()` + `COMMIT`，无 staging 表；文件以 0600 创建且不跟随符号链接；先渲染再写文件（渲染失败不会留下可被 `psql -f` 以 exit 0 执行的空文件）；输出路径与输入同样校验（父目录 0700、不在 Git 工作树内、已存在的文件必须 0600、不得与 `--db`/`--key`/`--config` 同一文件）；同一 outbox 同一游标两次渲染逐字节相同；事件数等于选中行数；出现 `$p$` 定界符冲突时拒绝渲染。`--emit-sql ''` 视为「给了空值」，报 `emit_failed`，不会退化成联网发布。

注意三点：

- 渲染从 `publication_sync_state` 读本地游标（表或行缺失视为 0），取游标之后的 100 行，因此不会重放已由直连投递过的行；但渲染**不推进**游标，执行后下一次直连仍会按旧游标投递同一批（远端按 event ID 幂等返回原 `seq`，然后正常推进）。
- 手工通道连续渲染多批时，因为游标不动，每次都从同一位置取批；outbox 超过 100 行时其余行只能靠直连跑到 `processed` 为 0，或按更新后的游标重新渲染。
- MCP/手工 SQL 通道必须把整份文件放在**同一个事务里一次执行**（`publish()` 与 `set_config(..., true)` 都是事务作用域）。拆成多条语句分次提交会丢掉域设置（远端报 `publication domain required`）并留下半批已发布、半批未发布的中间态；不要逐条粘贴。

远端只读对账（Supabase CLI 或 MCP SQL）。注意 `settings` 对 `portfolio_reader` **不可读**：发布 migration 把该 schema 下所有表从 `portfolio_reader`、`anon`、`authenticated` 上 REVOKE 掉，只读角色只有四个函数（`changes`、`executions`、`snapshots`、`current_snapshot`）的 EXECUTE。因此 `settings.publication_domain`、`settings.*_fields` 和 `events`/`quarantined_events` 只能由 owner 或 `service_role` 视角的 CLI/MCP 查询；把域核对写成「用只读凭据查 settings」会直接 `permission denied`，那也是预期行为，不是故障。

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

`tests/test_portfolio_end_to_end.py`（4 个用例）是本技能的主验收，把三个接缝（T1 采集器 `tests/test_portfolio_collector.py`、T2 同步器 `tests/test_portfolio_sync.py`、T3 渲染纯函数，同样在 `tests/test_portfolio_sync.py`）串成一条：stub 采集器的 `fetch_raw`（合成账户、1 个持仓、1 笔成交）→ 在 `tempfile` 生成的 0700 目录（不在任何 Git 工作树内）写入 0600 私有 SQLite → `--emit-sql` 在无 `PG*` 环境下离线渲染 → 用 `psql -f` 在只监听私有 Unix socket 的临时 PostgreSQL 上执行。可核对的判据：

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

同一命令还锁住 ticket #46 的五个回归点：`--emit-sql` 在游标已推进、outbox > 100 行时只渲染游标之后的 100 行（`test_emit_sql_resumes_after_the_stored_cursor`）；渲染失败不产生 0 字节文件（`test_render_failure_does_not_truncate_the_output_file`）；输出路径的私有/非 Git/符号链接/非 0600 校验与空值路径（`test_emit_output_path_must_be_private_outside_git_and_distinct`、`test_empty_emit_path_is_rejected_instead_of_publishing`）；本地已存 `oid_vid` 身份而上游改回 `history_id` 时以 `trade_identity_migration_required` 停机、不新增 execution（`test_history_identity_after_pair_identity_requires_review`）；`entry_time` 刷新保留旧 payload 且临时缺失不制造冲突（`test_entry_time_upgrade_keeps_the_superseded_payload_as_evidence`）。

验收的边界（这些都不是它证明的东西）：不读取真实账户、不读取 `~/.local/share/investrag-portfolio` 下的真实密钥、不连接也不写入远端、不核验远端已部署的 `settings`、`quarantined_events` 或 `portfolio.domain` 现值、不测量耗时，也不证明直连通道可用。远端判据仍只能现场只读查询。

没有可引用的耗时或事件数基线：事件数受 outbox 与成交页数影响，未测量。回退到手工分批 + 多轮往返不是可接受的路径，但这不构成任何已知耗时数字的声明。
