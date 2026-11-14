# 操作指南

**历史发布分叉时停止：** 若游标曾被手工改动、保存的目标指纹不匹配，或远端事件身份与本地 outbox 不一致，常规同步不能证明历史数据已补齐。先按下文的恢复流程备份并只读对账；未完成核验前不要发布、确认或推进游标。

以下路径相对本技能目录。需要 Python 3.11+、Node.js、OpenCLI 和已登录的浏览器桥；直连需 libpq 和目标数据库私有凭据。先只读检查 `opencli doctor`、`opencli tzzb whoami`、`opencli tzzb-raw --help`。适配器由 `scripts/opencli/tzzb_raw.js` 和 `.mjs` 安装至 OpenCLI 的 `tzzb-raw` 目录，覆盖前检查现有文件。

## 采集通道（Kaze 优先，OpenCLI 兜底）

`portfolio_collector.py collect` 默认优先走 Kaze 浏览器：直接以 MCP stdio（`~/Library/Application Support/Kite/bin/kaze-mcp`）驱动 Kaze 的 `js` REPL，在页面上下文请求同一组 `tzzb` 只读端点，把**原始响应文本**写入私有目录（0700/0600）后由 Python 读取并校验 sha256；工具结果只回传状态与摘要，原始响应不进入 agent 上下文。需 Kaze 已安装、Settings > External Agents 已开启且登录态有效。用 `PORTFOLIO_KAZE_MCP` 覆盖桥路径；指向不存在的路径可强制使用 OpenCLI。

- 只有**通道建立阶段或本次首次取数失败**才回退 OpenCLI，且整次采集都用 OpenCLI；一旦 Kaze 成功取过一次数据，后续失败一律 fail-closed，不混用两个浏览器画像。
- 上游 WAF 返回 403 `Nginx forbidden` / `请求失败，请稍后重试` 时，单次取数最多短退避重试 2 次（2s、4s）；仍失败则给出 `upstream_blocked` 或 `invalid_upstream_response`，不推进任何发布。
- `collect` 的输出新增 `channel: kaze|opencli`，标明本次实际服务的通道；`source_consistency`、`source_atomicity` 与发布契约不变。
- 原始文本必须保持未解析（`JsonNumber` 保留数字字面量），不得改用 `fetchJson()` 或已解析对象：数字文本变化会改变证据摘要、成交身份与快照 revision。
- 详见站点画像 [`sites/tzzb.10jqka.com.cn/site.md`](../../../../sites/tzzb.10jqka.com.cn/site.md)。

私有 SQLite、密钥、字段白名单配置以及导出的 SQL 必须在 Git 工作树之外的 0700 目录中，文件为 0600。下面变量仅在私有环境设置，不写进仓库或对话：`PORTFOLIO_DB`、`PORTFOLIO_KEY`、`PORTFOLIO_CONFIG`、`PORTFOLIO_ACCOUNT`、`PORTFOLIO_SQL`。白名单配置例如：

```json
{"execution_fields":["code","quantity","price","amount","fees","side"],"position_fields":["code","quantity","cost","price","market_value"],"account_fields":[]}
```

配置必须是远端允许字段的子集。发布后数据可能公开，参见 [数据契约](data-contract.md)。

## PostgreSQL 直连

`portfolio_sync.py` 的正常同步模式使用 libpq 直接连接 PostgreSQL，可不使用 Supabase CLI 或 MCP。它读取 `PGHOST`、`PGPORT`、`PGDATABASE`、`PGUSER`、`PGPASSWORD`、`PGSSLMODE` 和可选的 `PGSSLROOTCERT`；`PGHOST` 必须是技能内固定的 TradingBot 直连主机，端口为 `5432`、数据库为 `postgres`，TLS 必须为 `verify-full`。不要使用 connection pooler 地址或把密码放进命令行参数。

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

采集成功须为 `complete`，核对 observed、date_confirmed、完整性与上游成交数，并记录 `channel`。直连要求准确的目标主机、`PGSSLMODE=verify-full`、显式 `PGPASSWORD`，以及数据库、用户名和端口；不要在命令行传密码。每批最多 100 行，重复至 `processed=0`。服务端提交后，本地 SQLite 在独立事务中一起更新游标和指纹；两库之间不可能原子提交，提交成功但确认丢失时通过确定性事件 ID 幂等重试。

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
