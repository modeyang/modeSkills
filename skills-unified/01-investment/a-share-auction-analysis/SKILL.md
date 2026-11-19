---
disable-model-invocation: true
name: a-share-auction-analysis
description: 09:26 定时任务读取 09:25 最终集合竞价快照并生成 A 股竞价速报；只输出脱敏代码与竞价字段，不输出数量、成本、市值、盈亏或账户信息。
---

# a-share-auction-analysis

在 09:26 用一条命令生成当日 A 股集合竞价速报。

## 触发时点

- 竞价最终状态 **09:25**，定时运行 **09:26**，连续竞价 **09:30** 开始。
- 09:30 之后才**启动**的运行属于**事后回放**：产物标 `degraded: true`，只能按回放表述，不得当作 09:26 报告转述、转发或补发。

## 执行

盘前准备（目标日 09:25 前）与竞价两段，清单格式、校验与预取规则见 [references/premarket.md](references/premarket.md)。

```bash
export INVESTRAG_ROOT=/path/to/research
python3 scripts/premarket.py prepare --date 2026-11-11 --manifest /path/to/manifest.json
cd skills-unified/01-investment/a-share-auction-analysis
python3 scripts/auction_engine.py --today             # 只出产物
python3 scripts/auction_engine.py --today --deliver   # 出产物并投递飞书群
```

- `--today` 唯一必需参数；默认标的池取自观察池与脱敏持仓，可用 `--codes` / `--codes-file` 指定。
- **预算**：引擎数据阶段 ≤1.5 秒，含投递整条流程 ≤10 秒；超预算如实报告（`timing.budget_status: over` + `gaps`），不重试、不篡改耗时。
- 产物写 `user-data/<日期>/`，同日已有产物拒覆盖；退出码见契约。

## 硬性规则

- **09:26 口径只属于 09:26 的运行**：观测、组装、运行、就绪任一时点不早于 09:30 即 `diagnostic`，只作回看留档，不得描述成 09:26 报告，也不得发送。供应商未提供观测时间写"未知"，不用组装时间冒充。
- **隐私边界**：只允许 6 位脱敏代码与竞价分布；不输出账户 ID、数量、成本、市值、盈亏、负债、券商或原始账户数据。
- 价格只取竞价 final 快照；不给买卖建议、目标价或仓位指令。

产物结构、时点/污染门禁与退出码以 [OUTPUT_CONTRACT.md](OUTPUT_CONTRACT.md) 为唯一权威。

仅供理论学习和理论练习使用，不构成投资建议。