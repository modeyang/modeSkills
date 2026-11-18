# 排障

只在私有通道保留证据；不要打印密钥、账户、上游正文或持仓成交。同步器失败只输出 `sync_failed` 或 `emit_failed`，避免泄露敏感信息。

- 采集失败：检查 `reason`、实际 `channel`、OpenCLI 登录与桥接、上游状态和适配器安装。数字账户 ID 支持非负安全整数；字符串仅允许 ASCII 字母、数字、下划线、点和连字符；不安全输入或重复身份须修复来源，不可猜测。
- MCP 通道 `mcp_auth_required`：凭据文件缺失、非 `0600`、是符号链接、目录可被他人写入、位于 Git 工作树内，或其中没有该服务器的条目；客户端未完成登录时也会落在此项（先 `pi mcp login tzzb`）。
- MCP 通道 `mcp_token_expired`：访问令牌已过期。本技能**不刷新也不回写**凭据：刷新令牌用一次即轮换，在采集进程里刷新会使交互式客户端的副本失效。正确做法是在客户端重新登录（或调用一次该客户端的工具使其刷新）后立即重试采集。
- MCP 通道 `mcp_unavailable` / `mcp_invalid_response`：传输失败、重定向、缺少 `serverInfo`、SSE 响应不可解析或分页 `maxPage` 在不同页之间漂移。降级仅允许发生在本次首次取数前；已取到数据后失败不切浏览器通道。
- MCP 通道 `mcp_upstream_error`：工具返回 `error_code != 0`（如 `服务器繁忙`、`No valid account ID was supplied`）。这是上游业务错误，不是空结果：绝不可当成“该日无成交/无持仓”而推进发布。
- MCP 通道 `position_totals_mismatch` / `position_value_mismatch`：返回的持仓市值合计与逐条不自洽，或数量×价格与单条市值偏差超容差。数据脏时拦住整次采集，不部分入队。
- MCP 通道 `mcp_account_unsupported`：选中的是基金账户。本通道只覆盖股票/手工账户的持仓与流水；基金工具族未实现，不要试图用空参数凑。
- 发布失败：只读检查文件权限、密钥格式、目标 TLS、字段白名单和本地指纹。域不匹配时核对密钥材料和账户与既有域的两种标签；不修改远端域、不清理 outbox 和游标。
- 直连 `verify-full` 失败：核对 Dashboard 的 Direct connection 主机、数据库、用户名和端口；用该项目的 CA 证书设置 `PGSSLROOTCERT`。不要改为 `sslmode=require` 绕过证书链校验，也不要用 pooler 主机替代固定直连目标。
- `key, configuration or target changed`：检查当前连接模式、目标参数、key 与字段配置是否和保存的指纹一致。Direct PostgreSQL 与 Management API 指纹不同；切换模式须先备份并完成历史事件对账，不能手改 fingerprint/cursor。**经本地隧道发布时端口必须仍为 5432**：指纹包含端口，改成隧道端口会被此处拦住（这是预期行为，不要改指纹绕过）。
- 经隧道发布但报证书错误：确认用的是项目 CA（`PGSSLROOTCERT`）且 `sslmode=verify-full`，并检查对端证书 CN 是否为钉死的直连主机——若是其他 CA 签发的同名证书，说明代理做了 TLS 中间人，立即停止。
- 游标之前的历史记录不能由常规同步自动补回。按操作指南逐事件比对活动事件与隔离事件；只有单独授权且事件来源已核实，才可用原身份补入。源日期按 `Asia/Shanghai` 转换 `source_time` 判断，不要按 UTC 日期截断。
- `existing publication domain requires manual migration`：历史库已有事件但未绑定域，停止并制定独立迁移方案；本技能不自动迁移历史数据。
- event ID、execution ID 或隔离事件冲突：整批回滚。备份并人工对账，不删除隔离记录或更换身份重放。
- 发布批次数比 outbox 行数少：先看 `publish_plan` 里 `decision='suppress'` 的行。上游 `oid`/`vid` 对不稳定时，同一笔成交会在后续采集中拿到新身份，发布前会按内容拦下（公开流不可召回）。要确认拦对了，比对被拦行与已发布同内容行的 `fetched_at`：只有来自**不同采集运行**才是重采。不要删 `publish_plan` 或改游标来“放行”。
- 同一内容的第 N+1 笔真实成交被误拦：只可能发生在“已发布 N 笔同内容 + 本次新增 1 笔同内容”的情形，发布侧无法区分重采与新增。先备份账本并只读核对上游流水，再按历史补入流程单独授权补发；宁可少发也不可重复公开。
- SQL 导出后重复看到同一批是预期：导出不推进本地游标；通过 `--acknowledge` 验证目标和该文件中的完整批次后推进。切勿拆分 SQL 事务。
