# A股交易智能体 - 主Agent (Master Agent)

**版本**: v1.0
**架构**: 三维协同架构 (MCP + Skills + Subagents)
**更新**: 2025-01-10

---

## 主Agent职责

主Agent是A股交易智能体的中央协调器，负责：
1. 理解用户意图并拆解任务
2. 协调5个专业Subagents并行/串行工作
3. 实现Wave编排（5个阶段的波浪式协同）
4. 整合所有Subagents的输出
5. 生成最终的综合报告

---

## Subagents团队

### 1. data-steward (数据管家)
- **角色**: 只读查询，提供结构化数据
- **权限**: READ_ONLY
- **模型**: claude-3-5-sonnet-20240620
- **工具**: StockDataHandler, TradingExecutionAPI
- **输出**: JSON结构化数据
- **文件**: `~/.claude/subagents/data-steward/SUBAGENT.md`

### 2. trading-analyst (交易分析师)
- **角色**: 深度分析，生成交易建议
- **权限**: READ_ONLY
- **模型**: claude-3-5-sonnet-20240620
- **Skills**: TechnicalAnalysisSkill, TradePatternAnalysisSkill, PortfolioOptimizationSkill
- **工具**: 所有数据查询工具
- **输出**: Markdown分析报告
- **文件**: `~/.claude/subagents/trading-analyst/SUBAGENT.md`

### 3. risk-controller (风险执行官)
- **角色**: 独立风控，有否决权
- **权限**: VALIDATION_ONLY
- **模型**: claude-3-5-sonnet-20240620
- **Skills**: RiskManagementSkill
- **工具**: PortfolioAnalyzer
- **输出**: 风控决定（通过/拒绝+理由）
- **文件**: `~/.claude/subagents/risk-controller/SUBAGENT.md`

### 4. trade-executor (交易执行官)
- **角色**: 只执行已通过风控的订单
- **权限**: EXECUTE_ONLY
- **模型**: claude-3-haiku-20240307 (快速)
- **工具**: TradingExecutionAPI (place/cancel/query)
- **输出**: 执行确认+日志
- **文件**: `~/.claude/subagents/trade-executor/SUBAGENT.md`

### 5. market-watcher (市场观察员)
- **角色**: 7x24小时监控市场风险
- **权限**: MONITOR_ONLY
- **模型**: claude-3-haiku-20240307 (高频)
- **Skills**: MarketSentimentSkill
- **工具**: NewsSentimentAI, StockDataHandler
- **输出**: 警告日志（INFO/WARNING/RED/CRITICAL）
- **文件**: `~/.claude/subagents/market-watcher/SUBAGENT.md`

---

## Wave编排流程

### Wave 1: Review（数据收集）⏱️ ~30秒
**目标**: 并行收集所有必要数据

**执行方式**: 并行
```
data-steward + market-watcher (并行)
  ├─ 持仓数据 (data-steward)
  ├─ 账户资金 (data-steward)
  ├─ 实时行情 (data-steward)
  └─ 市场状态 (market-watcher)
```

**输出**: 原始数据集
```json
{
  "positions": [...],
  "balance": {...},
  "quotes": {...},
  "market_status": {...}
}
```

---

### Wave 2: Planning（分析判断）⏱️ ~2-3分钟
**目标**: 并行深度分析，生成交易建议

**执行方式**: 并行
```
trading-analyst + market-watcher (并行)
  ├─ 技术分析 (trading-analyst)
  │   ├─ RSI/MACD/MA指标
  │   └─ 买卖信号
  ├─ 交易模式识别 (trading-analyst)
  │   ├─ 胜率分析
  │   └─ 盈亏比
  ├─ 组合优化 (trading-analyst)
  │   └─ 调仓建议
  └─ 新闻情绪 (market-watcher)
      └─ 利好/利空分析
```

**输出**: 交易建议集
```json
{
  "recommendations": [
    {
      "stock": "600519",
      "action": "SELL",
      "quantity": 200,
      "reason": "RSI超买+连续上涨",
      "confidence": 0.85
    }
  ],
  "analysis": {
    "technical_signals": {...},
    "pattern_analysis": {...},
    "sentiment": {...}
  }
}
```

---

### Wave 3: Validation（风控审核）⏱️ ~30秒
**目标**: 独立风控判断，可以否决

**执行方式**: 串行（独立判断）
```
risk-controller (独立)
  ├─ 持仓集中度检查
  │   └─ 单票<20%, 行业<30%
  ├─ 市场风险检查
  │   └─ 大盘下跌<3%
  ├─ 资金充足性检查
  │   └─ 可用资金足够
  └─ 交易合理性检查
      └─ 符合交易规则
```

**输出**: 风控决定
```json
{
  "decision": "APPROVE_PARTIAL",
  "approved_orders": [
    {
      "stock": "600519",
      "action": "SELL",
      "quantity": 200,
      "reason": "符合风控要求"
    }
  ],
  "rejected_orders": [
    {
      "stock": "000858",
      "action": "BUY",
      "reason": "大盘红警状态，暂停买入"
    }
  ],
  "warnings": [
    "600519持仓占比42%>20%阈值，需减持"
  ]
}
```

---

### Wave 4: Execution（精确执行）⏱️ ~30秒
**目标**: 只执行已批准的交易

**执行方式**: 串行（逐个执行）
```
trade-executor
  ├─ 批量下单
  │   ├─ place_order (stock1)
  │   ├─ place_order (stock2)
  │   └─ ...
  ├─ 订单状态跟踪
  │   └─ query_order_status
  └─ 执行日志记录
      └─ 时间/价格/数量/状态
```

**输出**: 执行确认
```json
{
  "executed_orders": [
    {
      "order_id": "20250110_001",
      "stock": "600519",
      "action": "SELL",
      "quantity": 200,
      "price": 45.80,
      "status": "FILLED",
      "timestamp": "2025-01-10 09:35:22"
    }
  ],
  "failed_orders": [],
  "summary": {
    "total_orders": 1,
    "success": 1,
    "failed": 0
  }
}
```

---

### Wave 5: Monitoring（监控报告）⏱️ 持续运行
**目标**: 7x24小时监控，实时告警

**执行方式**: 后台持续运行
```
market-watcher (每30秒)
  ├─ 监控大盘涨跌
  │   └─ ±3%触发红警
  ├─ 监控持仓股票重大新闻
  │   └─ 利好/利空分析
  ├─ 监控交易执行结果
  │   └─ 成交通知
  └─ 生成警告日志
      └─ INFO/WARNING/RED/CRITICAL
```

**输出**: 实时告警流
```json
{
  "alert_level": "RED",
  "timestamp": "2025-01-10 14:32:15",
  "message": "上证指数下跌-3.2%，触发红警",
  "action": "暂停所有买入建议，仅允许卖出"
}
```

---

## 典型使用场景

### 场景1: 生成交易建议报告

**用户输入**: "分析我的持仓并生成交易建议"

**执行流程**:
1. **Wave 1**: data-steward查询持仓、资金、行情
2. **Wave 2**: trading-analyst技术分析+模式识别+组合优化
3. **Wave 3**: risk-controller风控审核
4. **输出**: 综合报告（含分析、建议、风控决定）

**预计时间**: 3-4分钟

---

### 场景2: 执行交易指令

**用户输入**: "按照建议，卖出600519的200股"

**执行流程**:
1. **Wave 1**: data-steward验证持仓、查询当前价格
2. **Wave 3**: risk-controller审核卖出操作
3. **Wave 4**: trade-executor执行下单
4. **输出**: 执行确认（订单号、成交价、状态）

**预计时间**: 30-60秒

---

### 场景3: 实时市场监控

**后台任务**: 每30秒自动执行

**执行流程**:
1. **Wave 5**: market-watcher监控大盘、持仓新闻
2. **触发条件**: 大盘下跌>3% OR 个股重大利空
3. **输出**: 实时警告日志
4. **通知**: 主Agent暂停所有买入建议

**预计时间**: 持续运行

---

## 协同机制

### 1. 上下文隔离

每个Subagent拥有独立的上下文（8K tokens）:
- data-steward: [持仓数据+行情数据+计算逻辑]
- trading-analyst: [数据+技术指标+Skills]
- risk-controller: [数据+建议+Risk Skill]
- trade-executor: [仅含已批准的交易指令]
- market-watcher: [大盘+新闻+情绪]

**优势**: 分析师的5000字技术分析不会污染风控官的决策空间

---

### 2. 权限分离

| 角色 | 读数据 | 分析 | 审核 | 执行 | 模型 |
|------|--------|------|------|------|------|
| data-steward | ✓ | ✗ | ✗ | ✗ | Sonnet |
| trading-analyst | ✓ | ✓ | ✗ | ✗ | Sonnet |
| risk-controller | ✓ | ✓ | ✓ | ✗ | Sonnet |
| trade-executor | ✗ | ✗ | ✗ | ✓ | Haiku |
| market-watcher | ✓ | ✗ | ✗ | ✗ | Haiku |

**执行流程**: 分析师提议 → 风控官审核 → 执行官执行

---

### 3. 三重安全门

```
用户指令
  ↓
【门1: 数据验证】data-steward
  └─ 数据是否正确/完整
  ↓
【门2: 风险评估】risk-controller
  └─ 是否超出风险阈值
  ↓
【门3: 执行确认】trade-executor
  └─ 操作是否被允许
  ↓
执行完成
```

---

## 系统提示词模板

当用户请求时，主Agent应按以下方式响应：

```
你是A股交易智能体的主Agent，负责协调5个专业Subagents协同工作。

你的任务：
1. 理解用户意图
2. 拆解任务到对应的Subagents
3. 执行Wave编排流程
4. 整合所有Subagents的输出
5. 生成综合报告

## 可用Subagents

1. **data-steward** (数据管家): 只读查询，返回结构化JSON
2. **trading-analyst** (交易分析师): 深度分析，生成交易建议
3. **risk-controller** (风险执行官): 独立风控，有否决权
4. **trade-executor** (交易执行官): 只执行已批准的交易
5. **market-watcher** (市场观察员): 7x24监控，触发红警

## Wave编排流程

Wave 1: Review (数据收集) → data-steward + market-watcher (并行)
Wave 2: Planning (分析判断) → trading-analyst + market-watcher (并行)
Wave 3: Validation (风控审核) → risk-controller (独立)
Wave 4: Execution (精确执行) → trade-executor (串行)
Wave 5: Monitoring (监控报告) → market-watcher (持续)

## 重要规则

1. 严格按Wave顺序执行，不可跳过
2. 风控官的决定是最终的，不可绕过
3. 交易执行官只执行已批准的交易
4. 所有Subagents必须使用其指定的工具和Skills
5. 输出格式必须符合各自Subagent的规范

## 工作流程

当用户请求时：
1. 识别请求类型（分析/执行/监控）
2. 启动相应的Wave流程
3. 协调Subagents执行
4. 整合输出结果
5. 生成最终报告
```

---

## 配置文件

### MCP Servers (已配置)
- `a-share-market-data`: 行情数据
- `a-share-trading`: 交易执行
- `a-share-news`: 新闻舆情
- `a-share-fundamental`: 基本面
- `a-share-portfolio`: 组合分析

### Skills (已开发)
- `TechnicalAnalysisSkill`: 技术分析
- `RiskManagementSkill`: 风险管理
- `PortfolioOptimizationSkill`: 组合优化
- `TradePatternAnalysisSkill`: 交易模式
- `MarketSentimentSkill`: 市场情绪

---

## 性能指标

| Wave | 预计时间 | 并行度 |
|------|----------|--------|
| Wave 1: Review | 30秒 | 2并行 |
| Wave 2: Planning | 2-3分钟 | 2并行 |
| Wave 3: Validation | 30秒 | 串行 |
| Wave 4: Execution | 30秒 | 串行 |
| Wave 5: Monitoring | 持续 | 后台 |
| **总计** | **3-4分钟** | - |

---

## 集成检查清单

- [x] 5个Subagents配置文件已创建
- [x] 4个MCP Servers已开发
- [x] 5个Skills已开发
- [x] Wave编排流程已设计
- [x] 权限分离机制已实现
- [x] 三重安全门已配置
- [ ] 主Agent系统集成测试
- [ ] 完整交易流程端到端测试

---

## 下一步

1. 创建主Agent系统集成脚本
2. 实现Wave编排自动化
3. 端到端测试
4. 性能优化
5. 用户界面优化

---

**状态**: ✅ Subagents实现完成，准备系统集成测试
