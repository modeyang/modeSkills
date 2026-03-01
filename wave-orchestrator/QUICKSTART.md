# Wave Orchestrator - Quick Start Guide

Get started with the Wave Orchestrator system in 5 minutes.

## Prerequisites

- Python 3.10 or higher
- asyncio (included in Python 3.10+)

## Installation

1. Navigate to the orchestrator directory:
```bash
cd ~/.claude/wave-orchestrator
```

2. (Optional) Create a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

## Basic Usage

### Run the Orchestrator

```bash
python orchestrator.py "your request here"
```

### Example Commands

**1. Analyze your portfolio:**
```bash
python orchestrator.py "分析我的持仓"
```

**2. Get trading recommendations:**
```bash
python orchestrator.py "给我一些交易建议"
```

**3. Execute a trade:**
```bash
python orchestrator.py "买入100股平安银行"
```

**4. Set up monitoring:**
```bash
python orchestrator.py "监控我的持仓"
```

## Testing

Run the test suite to see all flows in action:

```bash
python test_orchestrator.py
```

This will run:
- Analysis flow test
- Execution flow test
- Monitoring flow test

## Examples

Explore the examples.py file for advanced usage patterns:

```bash
python examples.py
```

This demonstrates:
- Simple analysis
- Trading recommendations
- Trade execution
- Continuous monitoring
- Custom workflows
- Error handling
- Context data access

## Understanding the Output

### Analysis Flow Output

```
🌊 执行分析流程: Wave 1 → Wave 2 → Wave 3

──────────────────────────────────────────────────────────────
[Wave1-Review] Starting at 16:30:15
ℹ️ [Wave1-Review] Starting parallel data collection
ℹ️ [Wave1-Review] Fetching positions from Data Steward
✅ [Wave1-Review] Retrieved 3 positions
ℹ️ [Wave1-Review] Fetching market data from Market Watcher
✅ [Wave1-Review] Market data retrieved
ℹ️ [Wave1-Review] Fetching account info from Data Steward
✅ [Wave1-Review] Account info: Total assets ¥500,000
ℹ️ [Wave1-Review] Validating collected data
✅ [Wave1-Review] Validation passed without issues
[Wave1-Review] Completed in 0.45s

──────────────────────────────────────────────────────────────
[Wave2-Planning] Starting at 16:30:16
ℹ️ [Wave2-Planning] Starting parallel analysis
ℹ️ [Wave2-Planning] Performing technical analysis
✅ [Wave2-Planning] Technical analysis completed for 3 positions
ℹ️ [Wave2-Planning] Performing market analysis
✅ [Wave2-Planning] Market analysis completed
ℹ️ [Wave2-Planning] Scanning for trading opportunities
✅ [Wave2-Planning] Found 3 potential opportunities
ℹ️ [Wave2-Planning] Generating trading recommendations
✅ [Wave2-Planning] Generated 6 recommendations
[Wave2-Planning] Completed in 0.38s

──────────────────────────────────────────────────────────────
[Wave3-Validation] Starting at 16:30:17
ℹ️ [Wave3-Validation] Calculating portfolio risk metrics
ℹ️ [Wave3-Validation] Overall risk score: 6.5/10
ℹ️ [Wave3-Validation] Validating 6 recommendations
✅ [Wave3-Validation] Validation complete
ℹ️ [Wave3-Validation] Performing portfolio-level validation
[Wave3-Validation] Completed in 0.28s

======================================================================
📊 执行完成
======================================================================
# A股交易分析报告

📅 生成时间: 2026-01-10 16:30:18

## 一、持仓概览
总资产: ¥500,000
持仓市值: ¥375,000 (75.0%)
可用资金: ¥125,000 (25.0%)

## 二、技术分析与建议
技术分析完成: 3只股票
看多: 2只, 看空: 1只

📋 交易建议 (6个):
1. 🟡 **贵州茅台** (600519) - REDUCE 30股
   - 理由: 盈利1.8%，建议部分止盈
   - 置信度: 75%

2. 🟢 **某突破股** (600xxx) - BUY 100股
   - 理由: 突破前期阻力位
   - 置信度: 70%

## 三、风控审核
✅ 风控决定: APPROVE_PARTIAL
原因: 批准3单, 否决3单

📊 风险指标:
- 风险评分: 6.5/10
- 最大持仓: 35.5%
- 波动率: medium
======================================================================
```

### Execution Flow Output

```
🌊 执行交易流程: Wave 1 → Wave 3 → Wave 4

──────────────────────────────────────────────────────────────
[Wave1-Review] Starting at 16:35:10
[Wave1-Review] Completed in 0.42s

──────────────────────────────────────────────────────────────
[Wave3-Validation] Starting at 16:35:11
ℹ️ [Wave3-Validation] Calculating portfolio risk metrics
ℹ️ [Wave3-Validation] Overall risk score: 6.5/10
ℹ️ [Wave3-Validation] Validating 1 recommendations
✅ [Wave3-Validation] Validation complete
ℹ️ [Wave3-Validation] Performing portfolio-level validation
[Wave3-Validation] Completed in 0.25s

──────────────────────────────────────────────────────────────
[Wave4-Execution] Starting at 16:35:12
ℹ️ [Wave4-Execution] Submitting buy order for 平安银行
ℹ️ [Wave4-Execution] Order filled: 平安银行 100股 @ ¥44.20
✅ [Wave4-Execution] Monitoring complete: 1 orders
ℹ️ [Wave4-Execution] Position updates: 0 added, 1 modified, 0 removed
[Wave4-Execution] Completed in 2.15s

======================================================================
📊 执行完成
======================================================================
# 交易执行确认

✅ 交易执行成功
- 成交订单: 1个
- 失败订单: 0个
- 成交金额: ¥4,420.00

📋 成交明细:
🟢 平安银行 - BUY 100股 @ ¥44.20

📊 持仓变动:
- 新增: 1只
- 修改: 0只
- 删除: 0只
======================================================================
```

### Monitoring Flow Output

```
🌊 执行监控流程: Wave 5 (continuous)

──────────────────────────────────────────────────────────────
[Wave5-Monitoring] Starting at 16:40:05
ℹ️ [Wave5-Monitoring] Initializing continuous monitoring
✅ [Wave5-Monitoring] Monitoring initialized for 3 positions
ℹ️ [Wave5-Monitoring] Checking for alerts
✅ [Wave5-Monitoring] No active alerts
ℹ️ [Wave5-Monitoring] Setting up monitoring tasks
✅ [Wave5-Monitoring] Set up 4 monitoring tasks
[Wave5-Monitoring] Completed in 0.32s

======================================================================
📊 执行完成
======================================================================
# 持仓监控报告

生成时间: 2026-01-10 16:40:06
监控股票: 3只

## 告警统计
- 严重: 0个
- 警告: 0个
- 信息: 0个

## 监控配置
- 检查间隔: 30秒
- 价格阈值: 2.0%
- 通知启用: 是
======================================================================
```

## Next Steps

1. **Customize Risk Parameters**: Edit `waves/wave3_validation.py` to adjust risk limits
2. **Add Custom Waves**: Create new wave classes in `waves/` directory
3. **Integrate with Real Data**: Connect to actual broker APIs in Wave 4
4. **Set Up Notifications**: Configure alert notifications in Wave 5

## Troubleshooting

**Problem**: ModuleNotFoundError
**Solution**: Make sure you're in the `wave-orchestrator` directory

**Problem**: Context validation failed
**Solution**: Ensure Wave 1 completes successfully

**Problem**: All trades rejected
**Solution**: Check risk parameters in Wave 3

## Support

For more information, see:
- `README.md` - Full documentation
- `examples.py` - Advanced usage examples
- `test_orchestrator.py` - Test suite

Happy trading! 🚀
