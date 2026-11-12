# Learning: 私有账本发布与直连 SSL 对账经验

## 现象与根因
在执行 `portfolio-sync` 发布直连 PostgreSQL 数据库时，若未显式指定 `PGSSLMODE=verify-full` 及 CA 证书绝对路径，或本地 SQLite 未在更新前备份，可能导致事务中途断开产生数据游标偏差。

## 防御与最佳实践
1. **备份先行**：任何采集发布脚本执行前，必须先调用 SQLite backup API 备份 `portfolio.sqlite` 至隔离目录；
2. **完整验证证书**：直连 PG 必须指定 CA 根证书路径，环境变量强制 `PGSSLMODE=verify-full`；
3. **两端对账**：每次发布完成后，严格比对远端总事件数与本地 outbox 游标是否完全对齐。
