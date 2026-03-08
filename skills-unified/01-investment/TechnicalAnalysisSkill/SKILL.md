# TechnicalAnalysisSkill

**技术分析专家** - 基于技术指标分析股票买卖点，计算RSI、MA、MACD并生成交易信号。

## Skill Metadata

| Field | Value |
|-------|-------|
| name | TechnicalAnalysisSkill |
| version | 1.0 |
| domain | A股交易/技术分析 |
| author | Claude Agent |
| created | 2026-01-09 |

## Trigger Keywords

当用户提到以下关键词时自动加载此技能：

- RSI、RSI指标、相对强弱指数
- MA、移动平均线、均线、金叉、死叉
- MACD、指数平滑异同平均线、背离
- 技术指标、买卖点、交易信号
- 超买、超卖、支撑位、压力位

## Overview

本技能提供A股技术分析能力，支持：

1. **RSI分析** - 判断超买超卖状态
2. **MA策略** - 均线金叉死叉交易信号
3. **MACD分析** - 背离识别与交叉信号
4. **综合信号** - 多指标共振判断

## Usage

```markdown
## 技能触发
当用户需要技术分析时，加载此技能。

## 输入格式
{
  "stock_code": "600519",
  "indicators": ["RSI", "MA", "MACD"],
  "period": "daily",
  "days": 30
}

## 输出格式
{
  "rsi": { "value": 65.2, "status": "neutral" },
  "ma": { "signal": "golden_cross", "trend": "up" },
  "macd": { "signal": "bullish", "histogram": 0.85 },
  "recommendation": "HOLD_PARTIAL",
  "reasoning": "RSI处于中性区域，MA金叉，MACD零轴上方运行"
}
```

## Guides

按需加载以下指南文件：

| Guide | 何时加载 | 用途 |
|-------|---------|------|
| `guides/calculate_rsi_strategy.md` | 用户询问RSI | RSI超买超卖判断 |
| `guides/moving_average_strategy.md` | 用户询问MA | MA金叉死叉策略 |
| `guides/macd_strategy.md` | 用户询问MACD | MACD背离与交叉 |
| `guides/technical_signals.md` | 需要综合判断 | 生成交易信号 |

## Resources

| Resource | 内容 |
|----------|------|
| `resources/examples/tech_analysis_examples.json` | 真实A股技术分析案例 |

## Examples

### Example 1: 贵州茅台RSI超买分析

```json
{
  "case": "600519茅台RSI超买",
  "date": "2025-03-15",
  "rsi": {
    "value": 72.3,
    "period": 14,
    "status": "overbought"
  },
  "action": "PARTIAL_TAKE_PROFIT",
  "reasoning": "RSI>70 + 连续5日上涨，短期超买，建议部分止盈"
}
```

### Example 2: 平安银行MA金叉

```json
{
  "case": "000001平安银行MA金叉",
  "date": "2025-03-10",
  "ma": {
    "ma5": 11.25,
    "ma20": 11.18,
    "signal": "golden_cross"
  },
  "action": "BUY",
  "reasoning": "MA5上穿MA20，股价站上双均线，建议买入"
}
```

## Related Skills

- `RiskManagementSkill` - 结合风控判断
- `TradePatternAnalysisSkill` - 历史模式验证
- `PortfolioOptimizationSkill` - 组合配置建议

---

**最后更新**: 2026-01-09
