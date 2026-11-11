---
disable-model-invocation: true
name: a-share-auction-analysis
description: 09:26 定时任务读取 09:25 最终集合竞价快照并生成 A 股竞价速报；只输出脱敏代码与竞价字段，不输出数量、成本、市值、盈亏或账户信息。
---

# a-share-auction-analysis

在 09:26 用一条命令生成当日 A 股集合竞价速报。

## 触发时点

- 竞价最终状态在 **09:25**，定时运行在 **09:26**，连续竞价 **09:30** 开始。
- 09:30 之后才运行属于**事后回放**：产物标 `degraded: true`，只能按回放表述，不得当作 09:26 报告转述、转发或补发。

## 执行

```bash
cd skills-unified/01-investment/a-share-auction-analysis
python3 scripts/auction_engine.py --today             # 只出产物
python3 scripts/auction_engine.py --today --deliver   # 出产物并投递飞书群
```

- `--today` 是唯一必需参数；默认标的池取自观察池与脱敏持仓，需要指定时用 `--codes` / `--codes-file`。
- **总预算 10 秒**（引擎一次调用 + 可选投递）；超预算就如实报告超时，不叠加重试。
- 产物写入 `user-data/<日期>/`；同日已有产物时拒绝覆盖。退出码见契约。

## 硬性规则

- **09:26 口径只属于 09:26 的运行**：`as_of` 只取快照时间戳；晚于 09:30 即为回放，不得以任何措辞描述成 09:26 的实时报告。
- **隐私边界**：持仓联动只允许出现 6 位脱敏代码与竞价分布；不输出、不记录账户 ID、数量、成本、市值、盈亏、负债、券商或原始账户数据。
- 价格只取竞价 final 快照，不用连续竞价价格；不给买卖建议、目标价或仓位指令。

产物结构、时点/污染门禁与退出码以 [OUTPUT_CONTRACT.md](OUTPUT_CONTRACT.md) 为唯一权威，本文件不复述。

仅供理论学习和理论练习使用，不构成投资建议。
