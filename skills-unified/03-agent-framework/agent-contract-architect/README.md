# agent-contract-architect

> L4 级面向 AI Agent 的机器契约构建、架构审计与回归翻转自动化校验技能。

## 功能特性

1. **架构折叠审计 (`audit`)**：基于 L3 布尔决策矩阵，自动分析现有多智能体/子代理配置，判定应保留还是折叠为单循环 Skill + MCP Tool。
2. **机器契约脚手架 (`scaffold`)**：为任意 Agent 能力自动生成四大支柱契约工件（`capability.json`、`fsm.json`、`eval_suite.json`、`probe.py`）。
3. **回归翻转探针 (`verify`)**：对比重构/折叠前后两轮测试报告，精准捕获 Task Flips 并以标准机器退出码（0/1）决定是否阻断 CI/CD。

## 快速上手

```bash
# 1. 架构审计
python3 scripts/contract_tool.py audit --input sample_architecture.json

# 2. 生成契约脚手架
python3 scripts/contract_tool.py scaffold --name "order-fulfillment" --output-dir ./contracts

# 3. 运行翻转探针
python3 scripts/contract_tool.py verify --baseline baseline_eval.json --current current_eval.json
```

## 测试

```bash
python3 -m unittest discover -s tests
```
