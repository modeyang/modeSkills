# Wave Orchestrator Architecture

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         User Request                                │
│                    "分析我的持仓" / "买入100股平安银行"                │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     Wave Orchestrator                                │
│                  (orchestrator.py)                                   │
│  ┌───────────────────────────────────────────────────────────────┐  │
│  │  Request Type Identification                                  │  │
│  │  - analysis → Wave 1 → 2 → 3                                 │  │
│  │  - execution → Wave 1 → 3 → 4                                │  │
│  │  - monitoring → Wave 5                                       │  │
│  └───────────────────────────────────────────────────────────────┘  │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                ┌──────────────┼──────────────┐
                │              │              │
                ▼              ▼              ▼
    ┌───────────────┐  ┌───────────────┐  ┌───────────────┐
    │  Wave 1       │  │  Wave 2       │  │  Wave 3       │
    │  Review       │  │  Planning     │  │  Validation   │
    └───────────────┘  └───────────────┘  └───────────────┘
                │              │              │
                └──────────────┼──────────────┘
                               │
                ┌──────────────┴──────────────┐
                │                             │
                ▼                             ▼
    ┌───────────────┐               ┌───────────────┐
    │  Wave 4       │               │  Wave 5       │
    │  Execution    │               │  Monitoring   │
    └───────────────┘               └───────────────┘
```

## Wave 1: Review - Data Collection

```
┌─────────────────────────────────────────────────────────────────┐
│                        Wave 1: Review                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────────────┐  ┌──────────────────┐  ┌─────────────────┐│
│  │ Data Steward     │  │ Market Watcher   │  │ Data Steward    ││
│  │ Subagent         │  │ Subagent         │  │ Subagent        ││
│  └────────┬─────────┘  └────────┬─────────┘  └────────┬────────┘│
│           │                     │                     │          │
│           ▼                     ▼                     ▼          │
│  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐     │
│  │ Positions    │     │ Market Data  │     │ Account Info │     │
│  │ - 3 stocks   │     │ - Indices    │     │ - Balance    │     │
│  │ - Values     │     │ - Sectors    │     │ - Risk level │     │
│  │ - P&L        │     │ - Sentiment  │     │ - Cash       │     │
│  └──────────────┘     └──────────────┘     └──────────────┘     │
│           │                     │                     │          │
│           └─────────────────────┴─────────────────────┘          │
│                               │                                  │
│                               ▼                                  │
│                   ┌───────────────────┐                          │
│                   │  Data Validation  │                          │
│                   │  - Consistency    │                          │
│                   │  - Completeness   │                          │
│                   │  - Accuracy       │                          │
│                   └───────────────────┘                          │
│                               │                                  │
│                               ▼                                  │
│                   ┌───────────────────┐                          │
│                   │  Clean Data       │                          │
│                   │  Stored in Context│                          │
│                   └───────────────────┘                          │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Wave 2: Planning - Analysis & Recommendations

```
┌─────────────────────────────────────────────────────────────────┐
│                      Wave 2: Planning                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────────────┐  ┌──────────────────┐  ┌─────────────────┐│
│  │ Trading Analyst  │  │ Trading Analyst  │  │ Trading Analyst ││
│  │ Subagent         │  │ Subagent         │  │ Subagent        ││
│  └────────┬─────────┘  └────────┬─────────┘  └────────┬────────┘│
│           │                     │                     │          │
│           ▼                     ▼                     ▼          │
│  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐     │
│  │ Technical    │     │ Market       │     │ Opportunity  │     │
│  │ Analysis     │     │ Analysis     │     │ Scan         │     │
│  │ - MA, MACD   │     │ - Trends     │     │ - Breakouts  │     │
│  │ - RSI, BOLL  │     │ - Sectors    │     │ - Oversold   │     │
│  │ - Support    │     │ - Breadth    │     │ - Momentum   │     │
│  └──────────────┘     └──────────────┘     └──────────────┘     │
│           │                     │                     │          │
│           └─────────────────────┴─────────────────────┘          │
│                               │                                  │
│                               ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Recommendation   │                          │
│                   │ Generator         │                          │
│                   │ - Combine all     │                          │
│                   │ - Score & rank    │                          │
│                   │ - Add confidence  │                          │
│                   └───────────────────┘                          │
│                               │                                  │
│                               ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ 6 Recommendations │                          │
│                   │ - Buy/Sell/Hold   │                          │
│                   │ - Quantities      │                          │
│                   │ - Target prices   │                          │
│                   │ - Stop losses     │                          │
│                   └───────────────────┘                          │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Wave 3: Validation - Risk Control

```
┌─────────────────────────────────────────────────────────────────┐
│                    Wave 3: Validation                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│                   ┌───────────────────┐                          │
│                   │ 6 Recommendations │                          │
│                   │ from Wave 2       │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Risk Metrics      │                          │
│                   │ Calculation       │                          │
│                   │ - Concentration   │                          │
│                   │ - Volatility      │                          │
│                   │ - VaR             │                          │
│                   │ - Drawdown        │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Validate Each     │                          │
│                   │ Recommendation    │                          │
│                   │ ✓ Position size   │                          │
│                   │ ✓ Concentration   │                          │
│                   │ ✓ Stop loss       │                          │
│                   │ ✓ Risk/reward     │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                  ┌──────────┴──────────┐                       │
│                  │                     │                       │
│                  ▼                     ▼                       │
│         ┌──────────────┐      ┌──────────────┐                 │
│         │ Approved     │      │ Rejected     │                 │
│         │ Orders       │      │ Orders       │                 │
│         │ - 3 orders   │      │ - 3 orders   │                 │
│         └──────┬───────┘      └──────────────┘                 │
│                │                                                 │
│                ▼                                                 │
│         ┌──────────────┐                                       │
│         │ Portfolio    │                                       │
│         │ Validation   │                                       │
│         │ - Cash check │                                       │
│         │ - Risk check │                                       │
│         │ - Count limit│                                       │
│         └──────┬───────┘                                       │
│                │                                                 │
│                ▼                                                 │
│         ┌──────────────┐                                       │
│         │ Decision     │                                       │
│         │ APPROVE_     │                                       │
│         │ PARTIAL      │                                       │
│         └──────────────┘                                       │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Wave 4: Execution - Order Management

```
┌─────────────────────────────────────────────────────────────────┐
│                    Wave 4: Execution                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│                   ┌───────────────────┐                          │
│                   │ 3 Approved Orders │                          │
│                   │ from Wave 3       │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Parallel Order    │                          │
│                   │ Submission        │                          │
│                   │ - asyncio.gather  │                          │
│                   │ - Trade Executor  │                          │
│                   │   Subagent        │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Execution         │                          │
│                   │ Monitoring        │                          │
│                   │ - Fill status     │                          │
│                   │ - Prices          │                          │
│                   │ - Timing          │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Position Updates  │                          │
│                   │ - Add new         │                          │
│                   │ - Modify existing │                          │
│                   │ - Remove closed   │                          │
│                   │ - Update cash     │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Execution Report  │                          │
│                   │ - 3 filled        │                          │
│                   │ - ¥52,350 value   │                          │
│                   │ - 1 position added│                          │
│                   └───────────────────┘                          │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Wave 5: Monitoring - Continuous Alerts

```
┌─────────────────────────────────────────────────────────────────┐
│                   Wave 5: Monitoring                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│                   ┌───────────────────┐                          │
│                   │ Current Positions │                          │
│                   │ from Context      │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Initialize        │                          │
│                   │ Monitoring        │                          │
│                   │ - Set price       │                          │
│                   │   alerts          │                          │
│                   │ - Set stop loss   │                          │
│                   │   alerts          │                          │
│                   │ - Set target      │                          │
│                   │   price alerts    │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│                             ▼                                  │
│                   ┌───────────────────┐                          │
│                   │ Check Alerts      │                          │
│                   │ - Stop loss hit?  │                          │
│                   │ - Target reached? │                          │
│                   │ - Price movement?  │                          │
│                   │ - Risk breach?    │                          │
│                   └─────────┬─────────┘                          │
│                             │                                  │
│              ┌──────────────┴──────────────┐                   │
│              │                             │                   │
│              ▼                             ▼                   │
│     ┌──────────────┐              ┌──────────────┐             │
│     │ Active Alerts│              │ No Alerts    │             │
│     │ - 2 critical │              │ - All clear  │             │
│     │ - 1 warning  │              └──────────────┘             │
│     └──────┬───────┘                                            │
│            │                                                    │
│            ▼                                                    │
│     ┌──────────────┐                                          │
│     │ Setup Tasks  │                                          │
│     │ - Price check│                                          │
│     │ - Risk check │                                          │
│     │ - Notify     │                                          │
│     │ - Track perf │                                          │
│     └──────────────┘                                          │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Flow Diagrams

### Analysis Flow

```
用户请求: "分析我的持仓"
         │
         ▼
┌─────────────────┐
│ Wave 1: Review  │ → 获取持仓、市场数据、账户信息
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ Wave 2: Planning│ → 技术分析、市场分析、机会扫描
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│Wave3:Validation │ → 风控审核、批准/拒绝建议
└────────┬────────┘
         │
         ▼
    分析报告
```

### Execution Flow

```
用户请求: "买入100股平安银行"
         │
         ▼
┌─────────────────┐
│ Wave 1: Review  │ → 验证数据
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│Wave3:Validation │ → 风控审核（关键！）
└────────┬────────┘
         │
         ▼
    批准？
    │    │
    │    └──→ 否 → 交易拒绝
    │
    是
    │
    ▼
┌─────────────────┐
│ Wave 4: Execute │ → 提交订单、监控执行
└────────┬────────┘
         │
         ▼
    执行确认
```

### Monitoring Flow

```
用户请求: "监控我的持仓"
         │
         ▼
┌─────────────────┐
│ Wave 5: Monitor │ → 初始化监控、检查告警、设置任务
└────────┬────────┘
         │
         ▼
    持续运行（30秒检查间隔）
```

## Data Flow

```
┌──────────┐
│ Context  │
│ (Shared) │
└────┬─────┘
     │
     ├── wave1_result → positions, market_data, account_info
     ├── wave2_result → technical_analysis, recommendations
     ├── wave3_result → approved_orders, rejected_orders
     ├── wave4_result → executed_orders, position_updates
     └── wave5_result → active_alerts, monitoring_config
```

## Integration Points

```
┌─────────────────────────────────────────────────────────────┐
│                    Wave Orchestrator                         │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │  Subagents   │  │  MCP Servers │  │  Broker APIs │      │
│  │              │  │              │  │              │      │
│  │ Data Steward │  │ a-share-     │  │ Order Mgmt   │      │
│  │ Market       │  │ market-data  │  │ Position Mgmt│      │
│  │ Watcher      │  │              │  │ Account Mgmt │      │
│  │ Trading      │  │ web-search   │  │              │      │
│  │ Analyst      │  │              │  │              │      │
│  │ Risk         │  │              │  │              │      │
│  │ Controller   │  │              │  │              │      │
│  │ Trade        │  │              │  │              │      │
│  │ Executor     │  │              │  │              │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

## Key Components

### BaseWave Class
- Abstract base for all waves
- Shared context management
- Common utilities (logging, subagent calls, MCP calls)
- Error handling framework

### WaveContext Class
- Shared data store
- Timestamp tracking
- Metadata support
- Type-safe accessors

### Wave Orchestrator Class
- Main coordination engine
- Request type identification
- Flow routing
- Report generation
