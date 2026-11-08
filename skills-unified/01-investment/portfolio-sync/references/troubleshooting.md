# 排障

只在私有通道保留证据；不要打印密钥、账户、上游正文或持仓成交。同步器失败只输出 `sync_failed` 或 `emit_failed`，避免泄露敏感信息。

- 采集失败：检查 `reason`、OpenCLI 登录与桥接、上游状态和适配器安装。数字账户 ID 支持非负安全整数；字符串仅允许 ASCII 字母、数字、下划线、点和连字符；不安全输入或重复身份须修复来源，不可猜测。
- 发布失败：只读检查文件权限、密钥格式、目标 TLS、字段白名单和本地指纹。域不匹配时核对密钥材料和账户与既有域的两种标签；不修改远端域、不清理 outbox 和游标。
- 直连 `verify-full` 失败：核对 Dashboard 的 Direct connection 主机、数据库、用户名和端口；用该项目的 CA 证书设置 `PGSSLROOTCERT`。不要改为 `sslmode=require` 绕过证书链校验，也不要用 pooler 主机替代固定直连目标。
- `key, configuration or target changed`：检查当前连接模式、目标参数、key 与字段配置是否和保存的指纹一致。Direct PostgreSQL 与 Management API 指纹不同；切换模式须先备份并完成历史事件对账，不能手改 fingerprint/cursor。
- 游标之前的历史记录不能由常规同步自动补回。按操作指南逐事件比对活动事件与隔离事件；只有单独授权且事件来源已核实，才可用原身份补入。源日期按 `Asia/Shanghai` 转换 `source_time` 判断，不要按 UTC 日期截断。
- `existing publication domain requires manual migration`：历史库已有事件但未绑定域，停止并制定独立迁移方案；本技能不自动迁移历史数据。
- event ID、execution ID 或隔离事件冲突：整批回滚。备份并人工对账，不删除隔离记录或更换身份重放。
- SQL 导出后重复看到同一批是预期：导出不推进本地游标；通过 `--acknowledge` 验证目标和该文件中的完整批次后推进。切勿拆分 SQL 事务。
