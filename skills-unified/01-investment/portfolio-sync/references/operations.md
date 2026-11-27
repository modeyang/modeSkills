# 操作指南

**历史发布分叉时停止：** 若游标曾被手工改动、保存的目标指纹不匹配，或远端事件身份与本地 outbox 不一致，常规同步不能证明历史数据已补齐。先按下文的恢复流程备份并只读对账；未完成核验前不要发布、确认或推进游标。

以下路径相对本技能目录。需要 Python 3.11+——**无人值守（cron/launchd）必须钉绝对解释器路径**：`/usr/bin/python3` 是 3.9，会在导入时就以 `requires Python 3.11+` 退出。采集首选官方投资账本 MCP（只需已有的 OAuth 凭据文件），兜底才需要 Node.js、OpenCLI 与已登录的浏览器桥；直连需 libpq 和目标数据库私有凭据。先只读检查 `opencli doctor`、`opencli tzzb whoami`、`opencli tzzb-raw --help`（仅在使用兜底通道时适用）。适配器由 `scripts/opencli/tzzb_raw.js` 和 `.mjs` 安装至 OpenCLI 的 `tzzb-raw` 目录，覆盖前检查现有文件。

## 采集通道（hub 优先，再 MCP，Kaze 次之，OpenCLI 兜底）

`portfolio_collector.py collect` 默认优先使用本机 Magpie hub（`scripts/portfolio_hub.py`，默认 `http://127.0.0.1:3425/mcp/magpie/hub/pi`，可用 `PORTFOLIO_HUB_URL` 改指但只接受 loopback）。hub 自己维护账本登录，技能只是调用它的 `tzzb__*` 工具，因此不需要读任何 credential 文件，也不会与别的客户端争抢轮换中的 refresh token。归一化、校验、身份认领与发布规则与 MCP 通道完全同一套（直接继承 `portfolio_mcp.Channel`），只有传输不同。

hub 不可用时才用投资账本 MCP。

- 凭据文件默认取客户端自身的存储（`~/.pi/agent/mcp-auth.json`），可用 `PORTFOLIO_MCP_AUTH` 改指到其他路径。该文件必须为 `0600`、不能是符号链接、不能位于 Git 工作树内，且目录不得被组/其他用户写入。**技能只读不写该文件**：刷新令牌用一次即轮换，与交互式客户端共用同一存储时，任一方刷新都会使另一方的副本失效，所以过期一律报 `mcp_token_expired` 并要求重新登录，绝不在采集进程里刷新。
- 工具名不带服务器前缀（`promptAccountSelection`、`queryStockPosition`、`queryMoneyHistory`）；日期为 `yyyyMMdd`，所有参数（包括空账户参数）都是字符串。服务器可能无会话头地应答：有 `Mcp-Session-Id` 则沿用，没有则按无状态调用，不因此失败。
- 通道优先级 `hub → mcp → kaze → opencli`，可由 `PORTFOLIO_CHANNEL` 或 `collect --channel <auto|hub|mcp|kaze|opencli>` 强制指定。只有**通道建立阶段或本次首次取数失败**才可降级，且整次采集只用一个通道；任一通道成功取过一次数据后，后续失败一律 fail-closed。
- MCP 通道的已知降级（写入本地记录，不进入发布 payload）：持仓时间戳来自账户 `lastSyncTime`，与账户同源因而不是独立观测 → `position_timestamp_proven: false`；成交没有上游唯一 ID 与时分秒 → 身份按内容分组序号派生、来源时间为北京时间零点；流水没有总条数字段 → `total_proven: false`，区间条数由分页累加得出。基金账户不在本通道范围，命中时报 `mcp_account_unsupported`。
- **换通道不得重复发布成交**：MCP 成交入库前必须先在同一账户、同一来源日内按业务内容（日期、代码、方向、数量、价格、金额）认领 `observed_trades` 已有身份；已有事件已被取代时不重复入队，并把认领关系记入本地 `mcp_identity_map`。集合内同内容多笔按组内序号区分，因此重跑不会膨胀 outbox。A 股 T+1 限制的是当日买入股份的卖出时点，不代表买入数量不会进入持仓；不得再用“待结算”解释持仓数量缺失。hub/MCP 通道有当日成交时，必须以最近一份前日完整持仓加该基线之后、覆盖窗口内全部可用买卖净额核对当前数量（MCP 窗口为 30 天）。无有效基线、基线超出覆盖窗口、成交字段不足或数量不符时，保存 observed 原始快照并标记 `reconciliation: unknown|failed`、`completeness: unverified`，不得作为最新有效快照或进入发布队列。
- 浏览器兜底通道沿用原有约束：上游 WAF 返回 403 `Nginx forbidden` / `请求失败，请稍后重试` 时，单次取数最多短退避重试 2 次（2s、4s）；仍失败则给出 `upstream_blocked` 或 `invalid_upstream_response`，不推进任何发布。Kaze 以 MCP stdio（`~/Library/Application Support/Kite/bin/kaze-mcp`）驱动 `js` REPL，把**原始响应文本**写入私有目录后校验 sha256；用 `PORTFOLIO_KAZE_MCP` 覆盖桥路径。原始文本必须保持未解析（`JsonNumber` 保留数字字面量），数字文本变化会改变证据摘要、成交身份与快照 revision。
- `collect` 的输出含 `channel: hub|mcp|kaze|opencli`，标明本次实际服务的通道；`source_consistency`、`source_atomicity` 与发布契约不变。
- **账本里存在没有 `lastSyncTime` 的账户时，务必带 `--account`**（例如手工记账的「国金」）：`collect` 默认会遍历全部账户，其中一个账户无法证明持仓时点就会整次 fail-closed。生产调用方本来就固定传 `--account "$PORTFOLIO_ACCOUNT"`。
- 详见站点画像 [`sites/tzzb.10jqka.com.cn/site.md`](../../../../sites/tzzb.10jqka.com.cn/site.md)。

私有 SQLite、密钥、字段白名单配置以及导出的 SQL 必须在 Git 工作树之外的 0700 目录中，文件为 0600。下面变量仅在私有环境设置，不写进仓库或对话：`PORTFOLIO_DB`、`PORTFOLIO_KEY`、`PORTFOLIO_CONFIG`、`PORTFOLIO_ACCOUNT`、`PORTFOLIO_SQL`。白名单配置例如：

```json
{"execution_fields":["code","quantity","price","amount","fees","side"],"position_fields":["code","quantity","cost","price","market_value"],"account_fields":[]}
```

配置必须是远端允许字段的子集。发布后数据可能公开，参见 [数据契约](data-contract.md)。

## MCP 空快照与过期排障（#164）

hub/MCP 对空持仓先查询流水并与同账户最近的前日有效快照逐代码核对：前一快照的数量加其后买卖净额必须为零，且此前每个非零持仓都须有当日卖出；不满足时报 `mcp_upstream_inconsistent`，本次全部隔离，既不生成快照也不向 outbox 写入成交。首次采集没有基线时允许空持仓，私有快照记录 `baseline_check: unavailable`；基线超过 MCP 的 30 天流水窗口时保守隔离。此检查依赖上游流水完整性，不能证明没有未返回的成交或公司行动。

`last_sync_time` 保存在本地 observed 快照或隔离的 `snapshot` 中；输出及快照的 `warnings` 可能含 `stale_upstream_cache`。阈值为北京时间工作日 09:30 起要求当天日期，此前以及周末要求最近周一至周五日期；未接入法定节假日交易日历，长假期间可能误报，需人工核对。该时间来自账户而非独立持仓时点。

本地只读诊断：在私有环境执行以下查询，输出可能包含持仓代码和数量，禁止粘贴到公共日志或 PR。`expected_quantity` 是前一持仓加覆盖期流水净额，`sold_today` 标明当日是否有卖出；`baseline_outside_trade_window` 表示需要补齐更长的历史进行人工核对。

```sh
sqlite3 "$PORTFOLIO_DB" "SELECT staged.payload FROM staged JOIN runs ON runs.id=staged.run_id WHERE staged.kind='empty_position_diagnostic' ORDER BY runs.id DESC LIMIT 1;"
```

参数排查：本仓 MCP 客户端仅发送 `fundKey`、`manualId`、`rzrqFundKey`；浏览器 `scripts/opencli/tzzb_raw.mjs` 在持仓请求另传 `is_merge=0`，两融请求还传 `custid`。本仓没有官方 MCP 服务端实现，无法证实服务端映射或断言缺参就是根因；需服务端维护方核对账套路由并提供等价参数。出现不一致或过期时停止发布，在已授权的浏览器会话中强制 `collect --channel kaze` 或 `--channel opencli` 重新采集同一账户，人工比对持仓股数、日期、当日及基线后的买卖流水与账本网页；确认清仓或异常来源后再决定是否发布。不得通过修改游标或删除隔离记录绕过核对。

## PostgreSQL 直连

`portfolio_sync.py` 的正常同步模式使用 libpq 直接连接 PostgreSQL，可不使用 Supabase CLI 或 MCP。它读取 `PGHOST`、`PGPORT`、`PGDATABASE`、`PGUSER`、`PGPASSWORD`、`PGSSLMODE` 和可选的 `PGSSLROOTCERT`；`PGHOST` 必须是技能内固定的 TradingBot 直连主机，端口为 `5432`、数据库为 `postgres`，TLS 必须为 `verify-full`。不要使用 connection pooler 地址或把密码放进命令行参数。

### 只有 IPv6 路由时经本地隧道发布（显式 opt-in）

若该直连主机在本机只有 AAAA 记录而已方无 IPv6 路由，可用本地 TCP 隧道（例如经 HTTP `CONNECT` 代理转发到同一主机同一端口）把连接带出去。此时额外设置 `PORTFOLIO_ROUTE=1` 与 `PGHOSTADDR=127.0.0.1`：

- 只有 `PORTFOLIO_ROUTE` 存在时才允许 `PGHOSTADDR`；未开启时它仍被当作**非法 `PG*` 变量**直接拒绝（默认行为不变）。
- `PGHOSTADDR` 只允许 `127.0.0.1`，且 `PGHOST` 必须是钉死的直连主机；否则拒绝。
- 它只改 TCP 路由，**不改身份**：证书仍以真实主机名做 `verify-full` 校验（配 `PGSSLROOTCERT`），主机/库/用户/TLS 模式都不变。
- 端口必须保持 `5432`：发布指纹绑定 `(host, port, database, user, TLS)`，换端口会被 `key, configuration or target changed` 拦住。
- 隧道进程不随技能常驻，发布结束后必须关闭；无人值守发布需自己保证隧道存活。
- HTTPS CONNECT 隧道客户端应通过本地代理连到与 `PGHOST` 相同的钉死数据库主机 `:5432`，并临时监听 `127.0.0.1:5432`。以下代理变量只加在隧道客户端这一条命令前，不要全局写入 shell 配置；把占位内容替换成现有客户端支持的命令和参数：

```sh
https_proxy=http://127.0.0.1:17890 \
http_proxy=http://127.0.0.1:17890 \
all_proxy=socks5://127.0.0.1:17890 \
<现有 HTTPS CONNECT 客户端命令及参数：监听 127.0.0.1:5432，并 CONNECT 到钉死数据库主机:5432>
```

随后发布仍将 `PGHOST` 设为钉死的数据库主机（不能改成 `127.0.0.1`），并显式设置 `PGHOSTADDR=127.0.0.1` 与 `PORTFOLIO_ROUTE=1`；`PGPORT=5432`、`PGSSLMODE=verify-full` 和现有 `PGSSLROOTCERT` 不变。`portfolio_sync.py` 通过 libpq 直连本地监听端口，不读取这些代理变量；源码只返回通用连接/同步失败信息，不记录环境变量或数据库凭据。示例代理地址本身不含认证信息；不要开启会记录请求/环境的隧道调试日志。代理可看到 CONNECT 的目标主机和端口，数据库会话仍由 TLS 保护。

若本机 PostgreSQL 占用 `127.0.0.1:5432`，先按本机服务管理方式停止它再启动隧道；发布后（成功或失败均须）关闭隧道，并在此前停止过本机 PostgreSQL 时恢复该服务。确认监听者退出、服务恢复后再结束操作。

```sh
# 例：隧道已监听 127.0.0.1:5432；PGHOST 仍为脚本钉死的主机
PGHOST=db.zedehsvacuononzgwvkk.supabase.co PGPORT=5432 PGDATABASE=postgres PGUSER=postgres \
PGSSLMODE=verify-full PGSSLROOTCERT=$PORTFOLIO_SSL_ROOT_CERT \
PGHOSTADDR=127.0.0.1 PORTFOLIO_ROUTE=1 \
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG"
```

脚本不接受 `DATABASE_URL`/URI 参数。若使用 Supabase Dashboard 提供的 Direct connection URI，先将完整 URI 放在 Git 工作树外的单行 `0600` 文件中（父目录 `0700`），在本地进程内解析并设置上述 `PG*` 变量，再运行同步器；不要打印 URI、放进 shell history 或提交到仓库。URI 的 `sslmode=require` 不覆盖技能的 `verify-full` 要求。下载项目的 CA 证书后通过 `PGSSLROOTCERT` 指定；证书链验证失败时停止，不要降级 TLS 校验。

直连和 Management API 是不同的发布目标指纹。直连状态只可继续用相同 host、port、database、user 和 TLS 设置；指纹不匹配时停止并制定迁移方案，不要改写本地 fingerprint 来绕过检查。直连同步使用数据库凭据执行 `publish()`；`SUPABASE_ACCESS_TOKEN` 只用于离线 SQL 批次的只读 Management API 核验，不授予或执行数据库写入。

从 URI 文件启动直连同步时，在技能根目录运行下面的 wrapper。URI 和 CA 内容不会作为参数传递或显示；命令行只包含私有文件路径与本地数据库配置路径：

```sh
python3 - "$PORTFOLIO_URL_FILE" "$PORTFOLIO_SSL_ROOT_CERT" "$PORTFOLIO_DB" "$PORTFOLIO_KEY" "$PORTFOLIO_CONFIG" <<'PY'
import os
import pathlib
import stat
import subprocess
import sys
from urllib.parse import parse_qs, unquote, urlsplit

uri_path, ca_path, db_path, key_path, config_path = [pathlib.Path(p).expanduser().absolute() for p in sys.argv[1:]]
def stop():
    raise SystemExit("direct connection input rejected; check private files and target")

def private_file(path, exact_mode=None):
    if (path.is_symlink() or not path.is_file() or (exact_mode is not None and stat.S_IMODE(path.stat().st_mode) != exact_mode)
            or path.parent.is_symlink() or stat.S_IMODE(path.parent.stat().st_mode) & 0o077):
        stop()
    check = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--is-inside-work-tree"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode == 0:
        stop()

private_file(uri_path, 0o600)
private_file(ca_path)
try:
    raw = uri_path.read_text()
    if any(ord(ch) in (10, 13) for ch in raw):
        stop()
    uri = urlsplit(raw.strip())
    host, port = uri.hostname, uri.port or 5432
    database = unquote(uri.path.lstrip("/"))
    user, password = unquote(uri.username or ""), unquote(uri.password or "")
    query = parse_qs(uri.query)
except (OSError, ValueError):
    stop()
if (uri.scheme not in ("postgres", "postgresql") or not uri.netloc or uri.fragment
        or host != "db.zedehsvacuononzgwvkk.supabase.co" or port != 5432 or database != "postgres"
        or not user or not password or set(query) - {"sslmode"}
        or any(v not in ("require", "verify-full") for v in query.get("sslmode", []))):
    stop()

allowed = {"PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLMODE", "PGSSLROOTCERT"}
env = {k: v for k, v in os.environ.items() if not (k.startswith("PG") and k not in allowed)}
env.update(PGHOST=host, PGPORT=str(port), PGDATABASE=database, PGUSER=user,
           PGPASSWORD=password, PGSSLMODE="verify-full", PGSSLROOTCERT=str(ca_path))
script = pathlib.Path("scripts/portfolio_sync.py").resolve(strict=True)
os.execvpe(sys.executable, [sys.executable, str(script), "--db", str(db_path),
                            "--key", str(key_path), "--config", str(config_path)], env)
PY
```

## 历史事件对账与恢复

常规同步只读取 `publication_outbox.seq > cursor` 的记录，**不会发现游标之前缺失的历史事件**。若发生身份或游标分叉，恢复顺序如下：

1. 使用 SQLite backup API 备份本地账本到 Git 外的 `0700` 目录，备份文件为 `0600`，并对副本运行 `PRAGMA integrity_check`。
2. 只读比对所有本地 outbox 事件与远端活动事件、隔离事件的 `event_id`、`kind`、`source_time` 和完整 payload；同时确认本地 key/config/发布域与目标匹配。
3. 将“事件身份完全相同”“业务内容相同但身份不同”“远端缺失”“远端独有”“已隔离”分开记录。身份不同的业务内容只用于诊断，不能据此重用 ID 或把重复发布当成幂等；隔离事件必须保留。
4. 按上海时区归属源日期。`source_time` 是带时区时间戳，不能直接截取 UTC 日期与交易日比较。
5. 只有用户单独授权后，才可将已核实且位于游标之前的本地 outbox 记录按原身份调用 `publish()` 补入；补入本身不移动游标。逐条用只读核验确认后，再运行普通同步处理游标后的批次，并核验 `current_snapshot()` 和本地 cursor。不要手改 cursor、清库、删隔离行、重派身份或改远端发布域。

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

采集成功须为 `complete`，核对 observed、date_confirmed、完整性与上游成交数，并记录 `channel`。hub/MCP 当日有成交时，还须确认 `reconciliation: passed`；`unknown` 或 `failed` 的快照虽会保留本地用于追查，不得视为今日有效持仓。对账失败时，同日未发布的旧快照事件会移至 `staged` 保留，避免稍后误发布。MCP 通道报 `mcp_token_expired` 时先重新登录客户端（`pi mcp login tzzb`）再重试；报 `mcp_auth_required` 时先确认凭据文件存在与、模式与位置。采集前先把本地账本备份到 Git 外的 0600 文件。直连要求准确的目标主机、`PGSSLMODE=verify-full`、显式 `PGPASSWORD`，以及数据库、用户名和端口；不要在命令行传密码。每批最多 100 行，重复至 `processed=0`。服务端提交后，本地 SQLite 在独立事务中一起更新游标和指纹；两库之间不可能原子提交，提交成功但确认丢失时通过确定性事件 ID 幂等重试。

发布前会按内容拦截重采的成交（见[数据契约](data-contract.md)）：`processed` 仍按游标推进的行数计数，被拦截的事件不会出现在 SQL 批次里也不会公开。要核对拦截结果，只读查询本地账本的 `publish_plan` 表（`decision`、`content`、`decided_at`）：

```sh
sqlite3 "$PORTFOLIO_DB" "SELECT decision, count(*) FROM publish_plan GROUP BY decision;"
```

判定一次写入即冻结。不要手工删改 `publish_plan` 或游标来“放行”某条判定：认为拦截有误时，先只读比对两侧内容与采集运行号，再按历史补入流程单独授权处理。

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
