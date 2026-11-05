---
name: portfolio-sync
description: 将同花顺投资账本的持仓和成交采集至私有 SQLite，并通过直连或离线 SQL 批次发布至单账户 portfolio_publication 库。只用于同步和排障，不做交易或投资建议。
---

# 持仓与成交同步

实现与测试位于本技能目录的 `scripts/`、`tests/`。按 [操作指南](references/operations.md) 检查依赖与私有路径，采集、核验、发布并对账；排障见 [troubleshooting.md](references/troubleshooting.md)，公开暴露面见 [data-contract.md](references/data-contract.md)。

发布可能使持仓、成交等白名单字段公开；只在用户授权并理解目标与暴露面的情况下发布。不要输出密钥、账户 ID、原始响应或明细。不要清库、手改游标或远端发布域；历史入队须单独授权。本技能不下单。
