# Wave Orchestrator for A股交易智能体

A sophisticated 5-wave orchestration system that coordinates 5 specialized Subagents for intelligent A-share trading operations.

## Architecture

### Wave System

The orchestrator uses a 5-wave process to coordinate trading operations:

```
┌─────────────────────────────────────────────────────────────┐
│                    Wave Orchestrator                         │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  Analysis Flow:     Wave 1 → Wave 2 → Wave 3                │
│  Execution Flow:    Wave 1 → Wave 3 → Wave 4                │
│  Monitoring Flow:   Wave 5 (continuous)                     │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Wave Descriptions

#### Wave 1: Review
**Responsibility**: Parallel data collection and validation

- Fetches current positions from Data Steward
- Gets real-time market data from Market Watcher
- Collects account status
- Validates data consistency

**Output**: Clean, validated data for all positions and market conditions

#### Wave 2: Planning
**Responsibility**: Parallel analysis and recommendation generation

- Technical analysis (MA, MACD, RSI, support/resistance)
- Market trend analysis
- Trading opportunity scanning
- Recommendation generation

**Output**: Trading recommendations with confidence scores

#### Wave 3: Validation
**Responsibility**: Risk control and approval

- Position size validation
- Concentration limit checks
- Stop loss validation
- Risk/reward ratio analysis
- Portfolio-level validation

**Output**: Approved/rejected orders with reasons

#### Wave 4: Execution
**Responsibility**: Trade execution and order management

- Order submission
- Execution monitoring
- Filled order tracking
- Position updates

**Output**: Executed orders with confirmation

#### Wave 5: Monitoring
**Responsibility**: Continuous monitoring and alerts

- Real-time price monitoring
- Stop loss alerts
- Target price alerts
- Risk limit monitoring

**Output**: Active alerts and monitoring status

## Installation

```bash
cd wave-orchestrator
uv sync
```

## Running

```bash
cd ~/.claude/wave-orchestrator
```

## Usage

### Basic Usage

```bash
python orchestrator.py "your request"
```

### Example Commands

**Analysis Request:**
```bash
python orchestrator.py "分析我的持仓"
python orchestrator.py "给我一些交易建议"
python orchestrator.py "当前市场怎么样"
```

**Execution Request:**
```bash
python orchestrator.py "买入100股贵州茅台"
python orchestrator.py "卖出我的宁德时代"
python orchestrator.py "调整我的仓位"
```

**Monitoring Request:**
```bash
python orchestrator.py "监控我的持仓"
python orchestrator.py "设置价格提醒"
python orchestrator.py "观察市场动态"
```

## Subagent Integration

The orchestrator coordinates these Subagents:

1. **Data Steward** (`data-steward`)
   - Manages position data
   - Tracks account information
   - Provides historical data

2. **Market Watcher** (`market-watcher`)
   - Real-time market data
   - Index tracking
   - Sector performance
   - Market sentiment

3. **Trading Analyst** (`trading-analyst`)
   - Technical analysis
   - Recommendation generation
   - Opportunity scanning

4. **Risk Controller** (`risk-controller`)
   - Risk validation
   - Position size checks
   - Concentration limits
   - Approve/reject decisions

5. **Trade Executor** (`trade-executor`)
   - Order submission
   - Execution monitoring
   - Position management

## MCP Server Integration

The orchestrator uses these MCP servers:

- **a-share-market-data**: Real-time quotes and market data
- **Other MCP servers**: As configured in `~/.claude/mcp.json`

## Configuration

### Context Data

The `WaveContext` class maintains shared state across waves:

```python
context = WaveContext(
    user_request="分析我的持仓",
    request_type="analysis"
)

# Set data
context.set("positions", positions_data)
context.set("market_data", market_data)

# Get data
positions = context.get("positions")
```

### Risk Parameters

Default risk parameters in Wave 3:

- Max position size: 15% of total assets
- Max single holding: 20% of portfolio
- Max top 3 holdings: 50% of portfolio
- Min risk/reward ratio: 2.0
- Max stop loss: 8%

## Output Format

### Analysis Report

```markdown
# A股交易分析报告

## 一、持仓概览
总资产: ¥500,000
持仓市值: ¥375,000 (75.0%)
可用资金: ¥125,000 (25.0%)

## 二、技术分析与建议
技术分析完成: 3只股票
看多: 2只, 看空: 1只

📋 交易建议 (5个):
1. 🟢 **贵州茅台** (600519) - REDUCE 30股
   - 理由: 盈利1.8%，建议部分止盈
   - 置信度: 75%

## 三、风控审核
✅ 风控决定: APPROVE_PARTIAL
原因: 批准3单, 否决2单

📊 风险指标:
- 风险评分: 6.5/10
- 最大持仓: 35.5%
- 波动率: medium
```

### Execution Report

```markdown
# 交易执行确认

✅ 交易执行成功
- 成交订单: 3个
- 失败订单: 0个
- 成交金额: ¥52,350.00

📋 成交明细:
🟢 贵州茅台 - BUY 100股 @ ¥1,680.50
🟢 宁德时代 - BUY 200股 @ ¥178.20

📊 持仓变动:
- 新增: 1只
- 修改: 1只
- 删除: 0只
```

## Error Handling

Each wave implements comprehensive error handling:

```python
try:
    result = await wave.execute(context)
    if result.get("status") == "error":
        # Handle error
        pass
except Exception as e:
    # Critical error
    pass
```

## Extending the System

### Adding a New Wave

1. Create a new wave class inheriting from `BaseWave`:

```python
from waves.base_wave import BaseWave, WaveContext

class Wave6Custom(BaseWave):
    def __init__(self):
        super().__init__("Wave6-Custom", 6)

    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        await self.pre_execute(context)
        # Your logic here
        await self.post_execute(context, result)
        return result
```

2. Register in `orchestrator.py`:

```python
from waves.wave6_custom import Wave6Custom

self.waves["wave6"] = Wave6Custom()
```

### Adding a New Subagent Call

```python
# In any wave's execute method
response = await self.call_subagent(
    "subagent-name",
    "Your prompt here"
)
```

### Adding a New MCP Tool Call

```python
# In any wave's execute method
response = await self.call_mcp_tool(
    "server-name",
    "tool-name",
    {"param": "value"}
)
```

## Performance Considerations

- **Parallel Execution**: Waves use `asyncio.gather()` for parallel subagent calls
- **Context Caching**: Data from earlier waves is cached in context
- **Lazy Evaluation**: Recommendations are only generated when needed
- **Alert Cooldown**: Monitoring alerts have configurable cooldown periods

## Testing

```bash
# Test analysis flow
python orchestrator.py "分析我的持仓"

# Test execution flow
python orchestrator.py "买入100股平安银行"

# Test monitoring flow
python orchestrator.py "监控我的持仓"
```

## Troubleshooting

### Common Issues

**Issue**: Context validation failed
**Solution**: Ensure Wave 1 completes successfully before dependent waves

**Issue**: All recommendations rejected
**Solution**: Check risk parameters in Wave 3 validation

**Issue**: Orders not executing
**Solution**: Verify Wave 3 approval and available cash

## License

This is part of the A股交易智能体 system.

## Author

Generated by Claude Code for A股交易智能体 project.
