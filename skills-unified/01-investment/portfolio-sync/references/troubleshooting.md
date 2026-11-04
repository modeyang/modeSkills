# 排障与恢复

先保留证据，再动手。证据只进私有通道：不输出密钥、账户标识、原始响应、成交或持仓明细。

**版本前提**：本文登记的 `reason` 词表、`oid+vid` 身份、`--emit-sql` 读游标与 `scripts/portfolio_idempotency_migration.sql` 只存在于 INVESTRAG 仓库（不是本技能仓库）的分支 `integration/portfolio-sync`（提交 `deb416df4`、`5c3f4bb15`、`fbb330925`、`0ff6ed62f`），不在 `main`。在 `main` 上只会得到统一的 `adapter_unavailable_or_upstream_error`，也没有 `oid+vid`、游标渲染与迁移脚本；下文所有 `scripts/…`、`docs/…`、`tests/…` 路径都相对该仓库根目录。

**远端状态**：本文提到的远端事实（已部署的唯一索引、隔离表内容、`settings.publication_domain`、`quarantined_events` 与 `events` 的 `seq` 分布）均**未核验**，一律当作待确认假设，用只读查询验证后再作判断。

两个脚本的错误可见度不同，先分清：

- 采集器把原因写在 stdout 的 `reason`（同时写入私有库 `runs.status`），退出码 1，可以按原因分支。但它的启动/导入期错误（私有路径、导入文件）不写 JSON `reason`，只在退出码 1 的同时给一行 `collector error: check private database path and permissions`，需要看代码路径或按私有路径逐项核对。
- 同步器**只输出通用原因**：stderr `{"status":"error","reason":"sync_failed"}`（渲染路径为 `emit_failed`），退出码 1。具体原因必须用下表的证据逐项只读排除，不能从输出推断，也不能靠反复重试碰运气。

历史记录里可能出现旧的单一错误串 `adapter_unavailable_or_upstream_error`（2026-11-04 之前采集的行）。它不代表当前分类，不要据此判断现状。

## 症状 → 判定证据 → 修法 → 不可越过什么

| 症状 | 判定证据 | 修法 | 不可越过什么 |
|---|---|---|---|
| 未登录（`reason=auth_required`） | `opencli tzzb whoami` 返回 `error.code=AUTH_REQUIRED`（退出码 77）；`opencli doctor` 仍显示 `connectivity.ok=true` | 请用户在账本浏览器会话中重新登录（`opencli tzzb login` 可打开登录页），完成后重跑门禁 | 桥接正常不等于已登录；不要用其他命令的成功输出推断登录态；不要反复自动重试代替用户登录 |
| 适配器缺失（`reason=adapter_missing`） | `opencli tzzb-raw --help` 没有 `read` 或报 `unknown_command`；`ADAPTER_LOAD` / 退出码 2、78；`opencli` 不在 `PATH` | 把 `scripts/opencli/tzzb_raw.js`、`tzzb_raw.mjs` 放进 `~/.opencli/clis/tzzb-raw/`，先比对现有文件再覆盖 | 不要绕过适配器直接抓上游接口，不要给适配器加写操作或输出 `userid` |
| 上游拒绝（`reason=upstream_blocked`） | 适配器**正常返回**（`data.status` 为 200 或 403）但正文含 `UPSTREAM_BLOCK`，或 `data.status=403` | 记录状态码、时间与原始 `error.code`，等上游解除拦截后重试；期间暂停其它采集 | 403 不等于登录失效；不要为此清 cookie、重登或提高并发；不要宣称数据有问题 |
| opencli 层拦截/超时（`reason` 由退出码决定：69→`browser_unavailable`、75→`upstream_timeout`、77→`auth_required`、2/78→`adapter_missing`，其余→`adapter_failed`） | opencli 自己失败时只看信封 `error.code`（`OPENCLI_REASONS` 只映射 `ADAPTER_LOAD`/`unknown_command`/`AUTH_REQUIRED`/`BROWSER_CONNECT`/`TIMEOUT`）与退出码；`error.code=UPSTREAM_BLOCK` 本身**不在**映射表里，因此它会按退出码落到上表某一项，不一定是 `upstream_blocked` | 先读信封 `error.code` 与退出码，再按落到的 reason 分支 | 不要假设「错误码带 BLOCK 就是 `upstream_blocked`」；不要把 `upstream_timeout` 当成上游持久拦截 |
| 浏览器桥不可用（`reason=browser_unavailable`） | `BROWSER_CONNECT`；退出码 69 | 启动 Chrome/Chromium，`opencli doctor` 复查扩展连接 | 不要用无头会话代替用户已登录的会话 |
| 上游响应不合法或调用层失败（`reason=invalid_upstream_response` / `adapter_failed`） | 信封缺 `ok`/`data`、`data.status` 非 200、业务 `error_code` 非 0、正文非 JSON → `invalid_upstream_response`；其余 opencli 失败或调用层 `OSError` → `adapter_failed` | 保留原始 `error.code` 与退出码（不共享正文），核对适配器是否与上游改版脱节；`adapter_failed` 先读 opencli 原始错误再判断 | 不把不合法响应当作空持仓或空成交；不改适配器去猜未知字段；不把响应正文贴进对话或提交 |
| 身份无效或批内重复（`reason=trade_id_invalid` / `trade_id_duplicate` / `trade_identity_mixed`） | 采集器在写入前中止；`runs.status` 为对应原因；源行 `oid`/`vid` 缺失、批内组合重复、或同一批混用 `oid+vid` 与 `history_id` | 只读复核适配器 `read --kind trades` 的身份字段与已合并的 `oid+vid` 实现；确认上游改版后修采集器并补测试 | 不得按订单号、金额或名称自行去重；不得放宽为「同一天同代码只留一条」；不得手工删 outbox 或 `observed_trades` |
| 身份迁移风险（`reason=trade_identity_migration_required`，双向） | 正向：同一账户已存在按旧 `history_id` 保存的成交，新采集行给出与之重叠（或缺失 `history_id` 的）组合身份。反向：本地已按 `oid_vid:` 组合身份保存过成交（payload 里的 `history_id` 与新行相同，或旧组合记录根本没有 `history_id`），而上游这次只给 `history_id` | 只读备份私有 SQLite；对照旧 `history_id` 记录、新组合身份与已发布事件，制定迁移与对账方案后再恢复 | 不要清库、不要重放整批、不要假设「`history_id` 不重叠就等于不同成交」；反向时也不得接受「再发一条 execution」来过渡 |
| 分页或校验失败（`trade_pagination_invalid`、`page_limit_exceeded`、`trade_list_unproven`、`position_upload_time_invalid_or_mismatch`、`position_list_empty_or_unproven`、`invalid_or_duplicate_position_code`、`position_quantity_invalid`、`trade_time_invalid`、`trade_date_invalid`、`trade_code_invalid`、`invalid_upstream_metadata`、`publication_numeric_invalid`、`account_list_changed`、`account_list_unproven`、`account_not_found`、`account_list_empty_unconfirmed`） | 采集器中止整批，`staged` 表只留原始分片，`observed_snapshots`、`observed_trades`、`publication_outbox` 均不新增 | 只读重采一次，核对账户、持仓 `upload_time` 是否为一致的 10 位秒 / 13 位毫秒且非未来、分页 `total/page/max_page/count` 是否自洽、日期与代码格式；确属上游改版则修采集器并补测试 | 不把不完整响应晋升为可信快照；不截断分页（上限每页 200 条、最多 500 页）；不手工补 `staged` 行 |
| 历史导入文件不合格（`invalid historical code` / `unsupported holdings format`） | 只在 `import-holdings` 路径出现，且**不写 JSON `reason`**：退出码 1 加一行 `collector error: check private database path and permissions`（同一行也覆盖私有路径错误），`runs` 表与 `staged` 表都不写 | 核对文件形状（顶层 `date`、`account_id`、`positions`；持仓 `code` 为六位字符串）与路径可读性，用 `--preview` 复现 | 不要为了「先入队」手工改库；不要把它当成私有路径错误去改权限 |
| 账户身份格式异常（`ambiguous_accounts`） | 采到的身份不是字符串（例如 `manual_id` 以 JSON 数字返回，实测手工账户）、为空或含首尾空白，或同一身份在列表里出现两次（重复这一项只在**不指定** `--account` 时归到本 reason；指定时由末次账户列表比对报 `account_list_changed`）。**指定 `--account` 时只校验该身份**：其他账户在这一步就被跳过，不会因为它们的身份格式而中止；不指定 `--account` 时逐个校验全部账户 | 改用身份为字符串的账户；确认是稳定上游行为后修采集器或适配器并补测试 | 不要把 `--account` 写成别的适配器的展示 ID；不要手工改私有库里的 `publication_account` |
| 多账户或账户不匹配（`publication_account_mismatch`） | 本地已绑定账户与本次账户不同；或一个 outbox 里出现多个 `account_id` | 每个账户使用独立的私有数据库与发布库 | 发布域强制单账户：不要合并 outbox，不要改 `publication_account` 或远端域凑成一个账户 |
| 域不匹配（同步器 `sync_failed`；远端 `publication domain mismatch`） | 只读核对 `settings.publication_domain` 与本地 `HMAC-SHA256(<按文件形态判定后的密钥材料>, JSON["account", <account_id>])`：判定规则是「去首尾空白后正好 64 位十六进制 → 取解码出的 32 字节；否则取文件原始字节」，**不是**一律取「原始字节」（那会把 64 位十六进制文本当成 64 字节密钥，算出另一个域）。常见原因是密钥字节变了（重编码、多加/删掉换行）、账户 ID 不同，或仍在用旧标签 `["publication-domain", …]`（`main` 上的现状，分支已改为 `["account", …]`）；远端当前域值未核验 | 找回产生已部署域的那份密钥文件（或与它等价的 64 位十六进制文本）；代码侧只接受 `["account", <account_id>]`（仅 `integration/portfolio-sync`）；确需换域时走独立的迁移与重放方案 | 不要 `UPDATE portfolio_publication.settings`，不要伪造域，不要删除远端事件「重置」域；不要为了「凑出远端值」把十六进制文件再编码一次 |
| 游标指纹不匹配（`key or configuration changed`） | 本地 `portfolio_sync_state.fingerprint` 绑定密钥、配置与目标（主机/端口/库/用户/TLS 模式）；任一变化即停机 | 先备份，核对上次成功发布的目标与字段配置，再决定沿用哪套密钥与配置 | 不要直接改 `cursor` 或 `fingerprint`；不要删表重建；不要用「远端看起来对」代替指纹核对 |
| 连接失败（`connection failed` / `transaction failed` / `unsupported libpq environment` / `unapproved target or TLS mode`） | 全部表现为 `sync_failed`。逐项核对：`PGPASSWORD` 非空、`PGHOST` 与 `TRADINGBOT_HOST` 逐字符一致、`PGSSLMODE=verify-full`、DNS 与端口、CA 链（必要时 `PGSSLROOTCERT`）、libpq 可加载；存在其他 `PG*` 变量即被拒绝 | 只读修正环境变量或证书，再重跑同一命令 | 不要降级为 `require`/`prefer`，不要改用连接池地址；Supabase CLI 的管理令牌不能当数据库密码；不要打印连接串或密码 |
| 远端拒收（`event id conflict`、`snapshot revision conflict`、`unsupported execution/position/account field`、`nested fields are not allowed`、`invalid snapshot`、`invalid event`、`invalid source consistency`、`quarantined event cannot be republished`、违反 `portfolio_execution_identity_unique`） | 整批回滚，本地游标不推进；`settings` 白名单、事件内容、隔离表三处只读比对 | 按白名单修 `publication.json` 或采集产出；内容冲突说明同一 event ID 被喂了不同内容，核对 outbox 与密钥后人工判断；`invalid event` 多为空 `event_id`/未知 `kind`/非法 `source_time`；隔离命中说明该事件已被撤回或重复，保持隔离 | 不改远端白名单去迁就本地，不删隔离行「解锁」重发，不给冲突事件换一个新 ID 重发 |
| 域设置缺失（远端 `publication domain required`） | 执行渲染出的 SQL 时 `set_config('portfolio_publication.domain', …)` 没有在同一事务内生效：常见于把文件拆成多条语句分次提交、只挑了 `publish()` 行执行、或用 MCP 逐条粘贴 | 整份文件在同一事务、同一次调用里执行（`psql -f` / `supabase db query --linked -f`），不要拆批 | 不要手工补一个域值来「让它过去」：域决定账户绑定，补错会把库绑到别的账户 |
| 历史库域未绑定（远端 `existing publication domain requires manual migration`） | `settings.publication_domain` 为 `NULL` 但 `events` 已非空：这是升级前的旧库，首个带域的事件被拒绝 | 先只读核查历史事件确属同一账户，再按独立的迁移方案绑定域；本技能不提供自动绑定 | 不要清库、不要直接 `UPDATE settings` 来跳过；不要用空事件表的库「试跑一次」来生成域 |
| 快照不合格（`snapshot not eligible`） | 同步器要求：`observed` 必须 `date_confirmed=true` 且 `complete=true`；导入的历史必须是 `reconstructed`/`unknown` + `unconfirmed` + `date_confirmed=false` + `complete=false` | 重新采集获得 observed 快照；历史导入走显式 `import-holdings --enqueue` | 不把重建或推测的快照标成 observed，不用手工 SQL 改 outbox 证明位 |
| 私有路径问题 | 判定口径按脚本分开，别把内部措辞当成 CLI 输出：同步器内部抛 `private file required` / `private directory required` / `private files must be outside Git`（`--emit-sql` 的输出路径同样过这套校验，另外要求不得与 `--db`/`--key`/`--config` 同一文件），但 CLI **只**回 `{"status":"error","reason":"emit_failed"}` 或 `sync_failed`；采集器自己抛 `database directory must be private (0700)` / `database file must be private (0600)` / `database must be outside Git worktrees`，CLI 只回退出码 1 加一行 `collector error: check private database path and permissions`，没有 JSON `reason` | 按路径逐项核对：父目录 0700 且不是符号链接、文件 0600 且是普通文件、`git -C <父目录> rev-parse --is-inside-work-tree` 必须失败；修正权限或移动路径后重跑，备份仍留在私有目录内 | 不要把 SQLite、密钥、配置、渲染出的 SQL 放进仓库或工作区缓存，不要放宽到 0644/0755；不要因为 CLI 只给通用 reason 就反复重试 |
| 本地 outbox/配置/渲染自检失败（内部措辞：`invalid config`、`missing proof`、`invalid identity`、`invalid field`、`invalid record`、`invalid timestamp`、`invalid literal`、`invalid publication domain`、`output must differ from inputs`） | 这些都在写远端之前抛出，CLI 仍只回 `sync_failed`（渲染路径 `emit_failed`），不打印具体措辞。常见来源是手工改过 `publication_outbox` 或 `publication.json`、`--emit-sql` 的输出路径指到了 `--db`/`--key`/`--config` 同一文件、或 payload 里出现了 `$p$` 定界符 | 只读比对 outbox 记录形状与 `publication.json` 的三个数组；确认输出路径是独立文件；不要改代码放宽校验 | 不要为了让批次过门禁去删 outbox 行或放宽配置；不要给 payload 里塞自定义文本字段 |

## 已知事故：2026-11-04 手工重放产生 14 条重复事件

**现象**：远端 `portfolio_publication.events` 中，14 条 `execution` 事件（`seq` 50–63）是同一批成交的第二次写入，`published_at` 集中在同一秒（`2026-11-04T12:30:04Z`）。当时库上没有唯一索引，`publish()` 只按 `event_id` 判等，换了密钥或身份派生后 event ID 全变，于是同一笔成交以新 event ID 又插了一遍。

**判定证据**：私有目录中的已移除行备份 `duplicate-events-20261103-20261105000417.json` 恰好 14 行，`kind=execution`，`seq` 50–63；这 14 行的 `payload.execution_id` 互不相同，说明重复发生在事件伪名层（换密钥或换身份派生后重放），而不是同一 ID 的重复提交。据记录，远端 `quarantined_events` 保留了这些行、`events` 中已无对应 `seq`——**该远端现状未核验**，须只读查询确认。备份只含被移除的行，不含被重复的原行；要逐条确认对应关系，需用同源时间与内容比对远端仍保留的事件。

**恢复步骤**（按顺序，全部先备份）：

1. 只读备份私有 SQLite、密钥与配置，验证可读。
2. 把重复行从 `events` 迁入 `quarantined_events`（保留 `seq`、`event_id`、`kind`、`source_time`、`payload`、`published_at`，并写 `reason`），不改写其余事件。
3. 以 owner 身份执行 `scripts/portfolio_idempotency_migration.sql`（分支 `integration/portfolio-sync` 上的文件，`main` 无此文件）：它加部分唯一索引 `portfolio_execution_identity_unique`（`kind='execution'` 上的 `payload->>'execution_id'`）与触发器 `reject_quarantined_event`。索引与隔离表在远端是否已部署**未核验**，执行前先只读确认现状。
4. 之后同一 `execution_id` 或同一 `event_id` 只要在隔离表中，任何写入都会被拒（`quarantined event cannot be republished`）；再发布同内容只会按 event ID 幂等返回原 `seq`。该行为来自 `scripts/portfolio_publication.sql` 的实现与测试，不含远端部署状态。

**不可越过什么**：不要删除隔离行来让重发通过；不要改 `settings.publication_domain` 或重绑账户域；不要把本地 outbox 序号与远端 `seq` 直接比较——两者是不同序列，数量相等不构成同步成功的证据；不要用「重放一遍看看」来验证修复，重放产生的是新 event ID，只会再造一次重复（这正是本次事故的成因）。

**遗留边界**：`--emit-sql` 从 `portfolio_sync_state` 读本地游标（表或行缺失视为 0），渲染游标之后的 100 行，但**不推进**游标。所以手工通道连续多批时每次都从同一位置取批；发生过手工发布后，先用直连跑到 `processed=0` 让游标与远端对齐，再继续日常增量。渲染出的 SQL 文件是明文 payload 副本，执行完立即删除（`rm -f "$PORTFOLIO_SQL"`），不要留在 `/tmp`、仓库或工作区；`--emit-sql ''` 会报 `emit_failed`，不会退化成联网发布。
