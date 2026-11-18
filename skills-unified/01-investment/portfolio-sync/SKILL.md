---
name: portfolio-sync
description: 将同花顺投资账本的持仓和成交采集至私有 SQLite，并通过直连或离线 SQL 批次发布至单账户 portfolio_publication 库。只用于同步和排障，不做交易或投资建议。
---

# 持仓与成交同步

实现与测试位于本技能目录的 `scripts/`、`tests/`。快速入口见 [README](README.md)；按 [操作指南](references/operations.md) 检查依赖与私有路径，采集、核验、发布并对账；排障见 [troubleshooting.md](references/troubleshooting.md)，公开暴露面见 [data-contract.md](references/data-contract.md)。

采集通道优先级：Magpie hub（`scripts/portfolio_hub.py`，复用本机已登录的 MCP 账本会话）→ 投资账本 MCP（`scripts/portfolio_mcp.py`，流式 HTTP + OAuth，无需浏览器画像）→ Kaze 浏览器 → OpenCLI；只有通道建立或本次首次取数失败才整次回退，单次采集绝不混用两个通道。账本 access token 只有 5 分钟且 refresh token 每次轮换，任何「读别人 credential 文件」的方案都会立刻过期或抢掉对方的刷新；hub 自己维护登录，因此排在第一位。

发布可能使持仓、成交等白名单字段公开；只在用户授权并理解目标与暴露面的情况下发布。不要输出密钥、账户 ID、原始响应或明细。不要清库、手改游标或远端发布域；历史入队须单独授权。本技能不下单。

**MCP 通道已知降级（与浏览器通道不等价）：** 持仓时间戳来自账户 `lastSyncTime`，不是独立观测（本地记录里显式标注 `position_timestamp_proven: false`）；成交没有上游唯一 ID 与具体时刻，身份按「同一账户同一来源日的业务内容分组 + 组内序号」派生，来源时间为北京时间零点；资金流水没有总条数字段，区间总条数由分页累加得出。因此采集前必须先只读核对本地既有成交，认领已有身份，绝不因换通道而重复发布。

**身份或游标分叉：** 本地 `cursor` 只决定常规同步从哪条 outbox 记录继续，不证明此前事件已完整发布。若游标曾人工改动、目标指纹不匹配，或远端与本地事件身份不同，先按[操作指南](references/operations.md)备份并只读对账活动事件和隔离事件；恢复完成前不要常规发布或推进游标。历史补入须单独授权，保留隔离事件，禁止手改游标、重派身份或修改远端发布域。
