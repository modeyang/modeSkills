# Prompts 目录

> 提示词模板集中管理

## 目录结构

```
prompts/
├── README.md
├── search-mode.md          # 搜索模式提示词
├── analyze-mode.md         # 分析模式提示词
└── investment/             # 投资相关提示词
    ├── p1-stock-initial-research.md    # 个股初始调研
    ├── p2-pve-vs-pvp.md                # 确定PVE还是PVP
    ├── p3-event-analysis.md            # 事件解读与动态博弈
    ├── p4-watchlist-template.md         # 个股关注信息清单
    ├── p5-fomo-killer.md                # 防剁手冷静剂
    ├── p6-sell-decision.md              # 卖出决策与止盈止损
    ├── p7-portfolio-check.md             # 投资组合检查与仓位再平衡
    ├── p8-macro-stress-test.md         # 宏观敏感度压力测试
    ├── p9-valuation-bubble.md          # 估值泡沫度量
    ├── p10-options-strategy.md          # 期权策略参考
    ├── p11-trade-review.md              # 投资交易复盘
    ├── p12纪律裁判长.md                  # 投资纪律裁判长
    ├── p13-market-scanner.md             # 市场扫描与信号提炼
    ├── p14-sector-hunter.md             # 热门板块/个股逻辑挖掘
    └── p15-event-insight.md             # 事件触发公司深度洞察
```

## 使用说明

### 投资提示词 (P1-P15)

这是基于 TIB OS (The Indie Business Operating System) 的投资系统提示词库，包含15个核心投资决策提示词。

| ID | 名称 | 用途 |
|----|------|------|
| P1 | 个股初始调研 | 初次关注某只股票，建立基石档案 |
| P2 | 确定PVE还是PVP | 市场阶段定性，匹配策略 |
| P3 | 事件解读与动态博弈 | 日常最高频，处理股价异动 |
| P4 | 个股关注信息清单 | 强制关注信息雷达设置 |
| P5 | 防剁手冷静剂 | 买入时机决策辅助 |
| P6 | 卖出决策与止盈止损 | 解决交易转持有问题 |
| P7 | 投资组合检查 | 相关性检查和再平衡 |
| P8 | 宏观压力测试 | 宏观环境剧变时扫描风险 |
| P9 | 估值泡沫度量 | 反推股价隐含增长率 |
| P10 | 期权策略参考 | 增强收益或保护下行 |
| P11 | 交易复盘 | 区分运气与实力 |
| P12 | 纪律裁判长 | 交易前合规审查 |
| P13 | 市场扫描 | 市场全景扫描日志 |
| P14 | 板块逻辑挖掘 | 热门板块双重视角分析 |
| P15 | 事件深度洞察 | 7维度事件分析 |

### 可用变量 (inputs)

- `ticker` - 标的/代码
- `price` - 价格/数据
- `sentiment` - 情绪/宏观
- `event` - 事件内容
- `context` - 知识库/持仓
- `notes` - 笔记/理由
- `strategy` - 策略类型
- `action` - 操作动作
- `reason` - 理由/原因
