# RiskManagementSkill

**风险管理官** - 计算持仓风险、集中度、止损位，提供风险调仓建议。

## Skill Metadata

| Field | Value |
|-------|-------|
| name | RiskManagementSkill |
| version | 1.0 |
| domain | A股交易/风险管理 |
| author | Claude Agent |
| created | 2026-01-09 |

## Trigger Keywords

当用户提到以下关键词时自动加载此技能：

- 风险、风险评估、风险控制
- 止损、止盈、止损位
- 集中度、仓位控制
- 集中风险、行业暴露
- VaR、最大回撤

## Overview

本技能提供A股风险管理能力，支持：

1. **集中度分析** - 评估持仓集中风险
2. **止损策略** - 动态止损位计算
3. **行业暴露** - 行业分散度评估
4. **风险警示** - 高风险信号识别

## Usage

```markdown
## 技能触发
当用户需要风险评估时，加载此技能。

## 输入格式
{
  "holdings": [
    {"code": "600519", "quantity": 1000, "cost": 1450, "current": 1420},
    {"code": "000001", "quantity": 20000, "cost": 11.2, "current": 11.5}
  ],
  "total_value": 500000
}

## 输出格式
{
  "concentration_risk": {
    "single_stock_max": "42%",
    "alert": "红色警告",
    "suggestion": "减持600519至少500股"
  },
  "industry_exposure": {
    "banking": "56%",
    "alert": "红色警告",
    "suggestion": "银行行业占比过高，建议降至30%以内"
  },
  "stop_loss_levels": {
    "600519": {"stop_loss": 1370, "reason": "MA20-3%"},
    "000001": {"stop_loss": 11.05, "reason": "成本-2%"}
  },
  "overall_risk": "高风险"
}
```

## Guides

按需加载以下指南文件：

| Guide | 何时加载 | 用途 |
|-------|---------|------|
| `guides/position_concentration.md` | 评估集中度 | 单票/行业占比阈值 |
| `guides/stop_loss_strategy.md` | 设置止损 | 技术止损/百分比止损 |
| `guides/industry_exposure.md` | 行业分析 | 行业分散度评估 |
| `guides/risk_danger_indicators.md` | 风险识别 | 高风险股票识别 |

## Resources

| Resource | 内容 |
|----------|------|
| `resources/examples/risk_cases.json` | 真实风险评估案例 |

## Examples

### Example 1: 单票集中度过高

```json
{
  "case": "600519集中度风险",
  "holding": {
    "code": "600519",
    "quantity": 2000,
    "market_value": 2840000,
    "total_portfolio": 5000000,
    "concentration": "56.8%"
  },
  "alert": "红色警告",
  "threshold": 20%,
  "action": "减持至少1000股，将集中度降至30%以内"
}
```

### Example 2: 行业过度集中

```json
{
  "case": "银行业过度集中",
  "industry": "银行",
  "holdings": ["平安银行", "招商银行", "兴业银行"],
  "total_exposure": "65%",
  "alert": "红色警告",
  "threshold": 30%,
  "action": "减持部分银行股，增加其他行业配置"
}
```

## Related Skills

- `TechnicalAnalysisSkill` - 技术止损位确定
- `PortfolioOptimizationSkill` - 组合平衡调整
- `TradePatternAnalysisSkill` - 历史风险事件分析

---

**最后更新**: 2026-01-09
