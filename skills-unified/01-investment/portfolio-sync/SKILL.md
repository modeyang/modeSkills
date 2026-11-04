---
name: portfolio-sync
description: 把同花顺投资账本（tzzb）的持仓与成交同步到本地私有 SQLite 和 Supabase portfolio_publication 发布库：门禁、采集、发布、对账。主通道为 libpq 直连（远端连通性未核验），无数据库密码时用 --emit-sql 渲染后一次往返执行；实现依赖 INVESTRAG 分支 integration/portfolio-sync，不在 main 上。只做同步与排障，不做股票分析、估值、下单或投资建议。
---

# 持仓与成交同步

脚本以 INVESTRAG 仓库为唯一实现来源，技能目录不复制采集或发布代码；下文 `scripts/…`、`docs/…`、`tests/…` 都指该仓库（必须是 `integration/portfolio-sync` 分支的工作树），不是本技能仓库的 `docs/`。依赖、通道与命令见 [references/operations.md](references/operations.md)；失败按 [references/troubleshooting.md](references/troubleshooting.md) 逐项核对；发布出去的内容会被匿名只读 RPC 读到，字段与暴露面见 [references/data-contract.md](references/data-contract.md)。

## 依赖前提（未合并分支）

本文描述的行为只在 INVESTRAG 分支 `integration/portfolio-sync` 上存在；执行前必须在该分支工作。`main` 上没有这些能力，按本文命令在 `main` 上跑会直接失败或跑出不同结果：

| 能力 | 分支提交 | `main` 现状 |
|---|---|---|
| `--emit-sql` 渲染；发布域派生 `["account", <account_id>]` | `fbb330925` | 无 `--emit-sql`；域标签仍是 `["publication-domain", …]`，与本地新派生结果不同 |
| 成交 `oid+vid` 组合身份 | `5c3f4bb15` | 只有 `history_id` |
| 采集器失败 `reason` 拆分（`auth_required` / `adapter_missing` / `upstream_blocked` 等）与成交 `entry_time` | `deb416df4` | 失败统一折叠为 `adapter_unavailable_or_upstream_error` |
| `--emit-sql` 读本地游标、输出路径私有校验、身份迁移反向守卫、`entry_time` 刷新前留证 | `0ff6ed62f` | 渲染总从最旧 100 行起（忽略游标）、输出路径不校验、身份迁移只单向守卫、刷新会丢已入队 payload 的 `evidence_sha256` |

采集器与同步器的 `{"status": …}` JSON 输出形状 `main` 上也有，但本文与排障文档登记的 `reason` 词表以该分支为准。分支合入 `main` 后，本节改为版本要求。

## 何时使用

1. 用户要求把投资账本的持仓、成交同步到本地私有库和 TradingBot 发布库。
2. 需要判断「本地采集成功但远端没更新」：分别核对采集侧与发布侧，而不是重跑全流程。
3. 用户要求补历史持仓（仅当明确授权历史入队）。

## 何时不用

- 行情、估值、复盘结论、买卖建议：用对应分析技能，同步不产出交易结论。
- 目标发布库不是 TradingBot（`zedehsvacuononzgwvkk`）或要求多账户同时发布：发布域强制单账户，超出范围即停。
- 未获显式授权的历史持仓导入：不执行 `import-holdings --enqueue`。

## 流程与完成判据

| 步骤 | 命令 | 完成判据 |
|---|---|---|
| 1. 门禁（只读） | `opencli doctor`、`opencli tzzb whoami`、`opencli tzzb-raw --help`、私有目录与 `libpq` 检查 | 桥接与登录正常、适配器可发现 `read`、私有目录 0700/文件 0600 且在 Git 之外、目标主机与 TLS 参数齐全；任一不满足即停，不进入采集 |
| 2. 采集 | `collect --account` | stdout `status=complete`，`trade_conflicts` 已读；失败时只输出分类 `reason`，不推进游标 |
| 3. 本地核验 | `status`、`latest --account` | 快照 `provenance=observed`、`date_confirmed=true`、`completeness=complete`、`source_time` 的北京时间日期等于 `date`；目标日成交条数与上游一致 |
| 4. 发布（主通道，`integration/portfolio-sync` 分支） | `portfolio_sync.py --db --key --config` | `processed` 递减至 0（每批最多 100 条）；远端事务提交后由同步器推进本地游标。前提：单进程单连接单事务，只证明本地批次已投递；远端连通性、部署状态与密钥口径**均未核验**，`processed` 不是远端已更新的证据 |
| 5. 发布（fallback，同上分支） | 先过 fallback 门禁：确认已 link 且 project-ref 为 `zedehsvacuononzgwvkk`（或改走直连/MCP 并在报告写明目标）；同一命令加 `--emit-sql`，再 `supabase db query --linked -f`，执行完立即删除 SQL 文件 | `emitted` 等于渲染的事件数（取 `portfolio_sync_state` 游标之后的 100 行，缺失表视为 0）；文件 0600 且在私有目录、不在 Git 内；不推进游标，手工通道连续渲染每次都取同一批；域与事件数执行前后各核对一次；`--emit-sql ''` 必须报 `emit_failed` |
| 6. 对账 | 只读查询 `current_snapshot()`、当日 `execution`（用 `portfolio_reader`）；`settings.publication_domain` 需 owner/`service_role` 视角（`portfolio_reader` 对 `settings` 无权限，`permission denied` 是预期） | 远端 `source_time` 与本地最新 observed 相同、当日成交条数一致；不一致时明确报告阻塞，不改远端。远端现状未核验，只能现场只读查询得出 |
| 7. 报告 | — | 分别写本地与远端成功/失败、`source_time`、`fetched_at`、数据缺口、下一步 |

本地 outbox 游标是本地序号，不等于远端事件 `seq`；数量相等不能证明内容一致。`complete` 只表示通过本地检查，源端原子性仍未知。

第 2–5 步可机械核对的部分（采集后的本地证据、渲染事件数、重放幂等、`--emit-sql` 输出在本地 PostgreSQL 上可执行且 `current_snapshot()` 可读）由 [references/operations.md](references/operations.md) 的「验收与基线」命令覆盖；它只跑合成数据与临时本地 PostgreSQL，不读真实账户、不写远端，因此**不能**作为第 1、6 步远端判据的证据，远端现状仍只能现场只读查询。

## 红线

- 不输出凭据、账户标识、原始响应、成交或持仓明细；不把账户 ID 写入日志与提交信息。
- 不清库、不重置或手改游标、不改远端 `settings.publication_domain`、不直接写事件表。
- `publication domain mismatch` 只修本地密钥字节或代码派生，不改远端；域派生输入固定为 `["account", <account_id>]`（仅分支 `integration/portfolio-sync`，`main` 仍是旧标签）。
- 身份一律 fail-closed：混合 `oid+vid` 与 `history_id`、组合字段缺失、身份迁移风险，都停止并转排障。
- 不把 `reconstructed`/`unknown` 或未确认快照当作 `current_snapshot()`，也不宣称损益已对账。
- 不在未确认目标项目时执行 fallback：`supabase db query --linked` 打的是本地 link 的项目，缺 link 不得现场补 link，改走直连或 MCP 并写明目标；渲染出的 SQL 文件用后即删。
- 记住所有已发布内容都会经匿名只读 RPC 暴露（若 owner 已开放）；不发布账户标识、券商账号、自由文本备注等未进入白名单的内容。
- 对账失败不阻止已确认的持仓快照同步，但不得把「数量对上」当作同步成功。
- 上游 403 不等于登录失效；`AUTH_REQUIRED` 才是未登录。

## 命令

以下命令在 INVESTRAG 仓库根目录（`integration/portfolio-sync` 分支工作树）执行。`--db` 在**采集器**里是顶层参数，必须写在子命令之前；在 `portfolio_sync.py` 里只是普通选项（该脚本没有子命令）。路径与账户通过本地私有变量传入，变量表见 [references/operations.md](references/operations.md)，不写进文档或对话。

```sh
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" collect --account "$PORTFOLIO_ACCOUNT"
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" status
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" latest --account "$PORTFOLIO_ACCOUNT"
python3 scripts/portfolio_collector.py --db "$PORTFOLIO_DB" trades --account "$PORTFOLIO_ACCOUNT" --start 2026-11-01 --end 2026-11-04

python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG"
python3 scripts/portfolio_sync.py --db "$PORTFOLIO_DB" --key "$PORTFOLIO_KEY" --config "$PORTFOLIO_CONFIG" --emit-sql "$PORTFOLIO_SQL"
supabase db query --linked -f "$PORTFOLIO_SQL"   # 执行前先确认 link 的 ref 是 TradingBot
rm -f "$PORTFOLIO_SQL"                            # 文件里是明文 payload 副本
```

退出码与输出形状：采集器成功 0、失败 1（`{"status":"incomplete","reason":"…"}`）；同步器成功 0（`{"status":"ok","processed":N}` 或 `{"status":"ok","emitted":N}`），失败 1 且 stderr 只给 `{"status":"error","reason":"sync_failed"}` 或 `emit_failed`，具体原因必须逐项只读核对。
