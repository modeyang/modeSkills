---
disable-model-invocation: true
name: a-share-auction-analysis
description: 09:26 定时任务读取 09:25 最终集合竞价快照并生成 A 股竞价速报；只输出脱敏代码与竞价字段，不输出数量、成本、市值、盈亏或账户信息。
---

# a-share-auction-analysis

## 触发时点

竞价 final **09:25**，定时 **09:26**，连续竞价 **09:30**；09:30 后才启动属于事后回放（`degraded: true`），只能按回放表述，不得转发或补发。

## 执行

盘前准备与竞价两段，清单/校验/预取见 [references/premarket.md](references/premarket.md)。

```bash
export INVESTRAG_ROOT=/path/to/research
python3 scripts/premarket.py prepare --date 2026-11-11 --manifest /path/to/manifest.json
cd skills-unified/01-investment/a-share-auction-analysis
python3 scripts/auction_engine.py --today            # 只出产物
python3 scripts/auction_engine.py --today --deliver  # 出产物并投递飞书群
```

- 默认标的池取自盘前冻结观察池（含脱敏持仓用途），可用 `--codes` / `--codes-file` 覆盖；冻结输入缺失写缺口，不现场获取。
- **预算**：数据阶段 ≤1.5 秒，含投递 ≤10 秒；前日基准和梯队现场等待阈值为 0 毫秒，缺失即降级；可选证据最多等数据阶段剩余预算。
- 产物写 `user-data/<日期>/`，同日拒覆盖；09:26 至 09:30 前才发送，首报与缺口通知共用 `intraday-YYYYMMDD-0926`，未知送达回查后仍未知则禁止重发。退出码及 3.0 兼容策略见契约。

## 硬性规则

- **09:26 口径只属于 09:26 的运行**：观测/组装/运行/就绪任一时点不早于 09:30 即 `diagnostic`，只作回看留档，不得描述成 09:26 报告或发送；观测时间未知就写未知，不用组装时间冒充。
- **隐私边界**：只允许 6 位脱敏代码与竞价分布；不输出账户 ID、数量、成本、市值、盈亏、负债、券商或原始账户数据。
- 价格只取竞价 final 快照；不给买卖建议、目标价或仓位指令。

## 报告层级

卡片顺序 预判 → 指数 → 持仓 → 观察池 → 09:35 复核点 → 缺口；明细只在 `auction.md`。
口径见 [references/card-layout.md](references/card-layout.md)。

产物结构、时点/污染门禁与退出码以 [OUTPUT_CONTRACT.md](OUTPUT_CONTRACT.md) 为唯一权威。

仅供理论学习和理论练习使用，不构成投资建议。