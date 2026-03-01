# A股交易智能体 Subagents 配置

## 概述

本目录包含A股交易智能体的5个专业Subagents配置文件,基于三维协同架构设计(MCP + PTC + Skills + Subagents)。

## Subagents 架构

```
A股交易智能体
│
├── 数据管家 (Data Steward) - READ_ONLY
│   ├── 职责: 数据查询与计算
│   ├── 模型: claude-3-5-sonnet-20240620
│   └── 重点: 准确性, 零误差容忍
│
├── 交易分析师 (Trading Analyst) - READ_ONLY
│   ├── 职责: 技术分析与策略生成
│   ├── 模型: claude-3-5-sonnet-20240620
│   └── 重点: 深度分析, 概率思维
│
├── 风险执行官 (Risk Controller) - VALIDATION_ONLY
│   ├── 职责: 风险评估与审批
│   ├── 模型: claude-3-5-sonnet-20240620
│   └── 重点: 保守优先, 宁可错过不可做错
│
├── 交易执行官 (Trade Executor) - EXECUTE_ONLY
│   ├── 职责: 交易执行与日志记录
│   ├── 模型: claude-3-haiku-20240307 (快速)
│   └── 重点: 精确执行, 完整日志
│
└── 市场观察员 (Market Watcher) - MONITOR_ONLY
    ├── 职责: 市场监控与红警机制
    ├── 模型: claude-3-haiku-20240307 (高频)
    └── 重点: 7x24监控, 及时报警
```

## 权限矩阵

| Subagent | 读数据 | 分析 | 审核 | 执行交易 | 监控 | 模型 |
|----------|--------|------|------|----------|------|------|
| 数据管家 | ✓ | ✗ | ✗ | ✗ | ✗ | Sonnet |
| 交易分析师 | ✓ | ✓ | ✗ | ✗ | ✗ | Sonnet |
| 风险执行官 | ✓ | ✓ | ✓ | ✗ | ✗ | Sonnet |
| 交易执行官 | ✗ | ✗ | ✗ | ✓ | ✗ | Haiku |
| 市场观察员 | ✓ | ✗ | ✗ | ✗ | ✓ | Haiku |

## 协同流程

### 生成交易建议报告
```
用户请求
  ↓
主Agent拆解任务
  ↓
[并行] 数据管家 + 市场观察员 → 数据收集
  ↓
交易分析师 → 深度分析 → 生成建议
  ↓
风险执行官 → 风控审核 → 通过/拒绝
  ↓
交易执行官 → 执行已批准交易
  ↓
主Agent → 整合生成报告
```

### 执行交易指令
```
用户指令: "卖出600519 200股"
  ↓
数据管家 → 验证持仓
市场观察员 → 检查大盘状态
  ↓
风险执行官 → 审核通过
  ↓
交易执行官 → 执行交易
  ↓
返回执行确认
```

## 文件结构

```
~/.claude/subagents/
│
├── data-steward/
│   └── SUBAGENT.md          # 数据管家配置
│
├── trading-analyst/
│   └── SUBAGENT.md          # 交易分析师配置
│
├── risk-controller/
│   └── SUBAGENT.md          # 风险执行官配置
│
├── trade-executor/
│   └── SUBAGENT.md          # 交易执行官配置
│
├── market-watcher/
│   └── SUBAGENT.md          # 市场观察员配置
│
└── README.md                # 本文件
```

## 核心机制

### 1. Context Isolation (上下文隔离)
每个Subagent拥有独立Context (8K tokens),避免上下文污染:
- 数据管家: [持仓数据 + 行情数据 + 计算逻辑]
- 交易分析师: [数据 + 技术指标 + Skills]
- 风险执行官: [数据 + 分析 + Risk Skill]
- 交易执行官: [仅含已批准交易指令]
- 市场观察员: [大盘 + 新闻 + 情绪]

### 2. Permission Segregation (权限分离)
- 数据管家 → 只读密钥 (read-only API key)
- 交易分析师 → 只读 + 分析 (无执行权)
- 风险执行官 → 审核权 + 否决权 (无执行权)
- 交易执行官 → 执行密钥 (必须带风控签名)
- 市场观察员 → 监控权限 (无交易权)

### 3. Wave Orchestration (波浪协同)
- Wave 1: 并行数据收集 (数据管家 + 市场观察员)
- Wave 2: 并行分析判断 (交易分析师 + Skills)
- Wave 3: 串行风控审核 (风险执行官)
- Wave 4: 精确执行 (交易执行官)
- Wave 5: 持续监控 (市场观察员)

## 风险控制机制

### 三重安全门
```
用户指令 → 数据验证门(数据管家) → 风险评估门(风控官) → 执行确认门(执行官)
```

### 实时风控防火墙
```
市场观察员 (7x24监控)
  ↓
大盘下跌>3% → 触发RED_ALERT
  ↓
所有买入建议自动被风控官拒绝
  ↓
单向交易: 只允许卖出减仓
```

## 快速开始

### 查看Subagent配置
```bash
cat ~/.claude/subagents/data-steward/SUBAGENT.md
```

### 测试Subagent
在Claude Code中:
```
@data-steward 查询我的持仓
@trading-analyst 分析600519是否需要止盈
@risk-controller 审核卖出600519 200股
```

### 修改配置
编辑对应的SUBAGENT.md文件,更新:
- 系统提示词
- 可用工具
- 约束规则
- 风控阈值

## 版本信息

- 创建日期: 2025-12-11
- 架构版本: v1.0
- 基于文档: A股交易智能体三维架构设计.md

## 参考文档

- 架构设计: `/Users/yanggenxing/Documents/Obsidian Vault/AIForFinance/A股交易智能体三维架构设计.md`
- MCP配置: `~/.claude/mcp.json`
- Skills目录: `~/.claude/skills/`
