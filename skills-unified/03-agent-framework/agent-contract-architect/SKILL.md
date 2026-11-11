---
name: agent-contract-architect
description: >
  面向 AI Agent 的 L4 级机器契约架构师：审计多智能体架构并给出折叠建议、
  自动化生成四大支柱 L3 机器契约骨架工件（接口与不变量、状态机与预算、黄金评测集、机器探针）、
  以及执行零回归与 Task Flip 自动化熔断校验。当用户说“审计Agent架构”、“子智能体要不要合并”、
  “生成机器契约”、“验证重构评测”、“check task flips”、“架构折叠审计”时使用。
version: 1.0.0
author: TechAlpha
license: MIT
metadata:
  hermes:
    tags: [agent-architecture, machine-contract, subagents, evaluation, regression-testing]
    related_skills: [technology-wiki-maintainer, wiki-ingestor]
---

# agent-contract-architect

> L4 级面向 AI Agent 的机器契约构建、多智能体架构审计与回归翻转自动化校验技能。

## 核心定位

将机器契约方法转化为可直接由 Agent 调用的自动化工程工具。

```text
[用户架构/需求] ──> contract_tool.py audit    ──> 判定: 保留 Subagent 或 折叠进单循环
[待开发新能力]   ──> contract_tool.py scaffold ──> 产出: 4 支柱契约工件 (Schema + FSM + Eval + Probe)
[重构/折叠交付]  ──> contract_tool.py verify   ──> 断言: 零回归 Task Flip，退出码 0/1 熔断
```

## When to Use

满足任一场景即触发本技能：
1. **多智能体架构审计**：用户提出“我们该不该把这几个子智能体合并？”、“分析当前 Agent 编排是否臃肿”。
2. **新能力机器契约落地**：需要为新模块、工具或折叠后的 Skill 生成标准化的接口 Schema、有限状态机、黄金测试用例及探针。
3. **架构重构与折叠验收**：对重构前后的评测数据进行机器校验，检测是否存在“原先通过、现在失败”的 Task Flip 恶化。

---

## 核心命令与操作指南

技能脚本路径：`scripts/contract_tool.py`

### 1. 架构折叠审计 (`audit`)

**场景**：输入现有架构参数，执行 L3 布尔决策矩阵。

```bash
# 命令行参数传参
python3 scripts/contract_tool.py audit \
  --subagents 4 \
  --latency-ratio 2.1 \
  --lossy-handoff \
  --serially-chained

# 或直接读取架构特征 JSON 文件
python3 scripts/contract_tool.py audit \
  --input architecture_spec.json
```

**输出示例**：
```json
{
  "verdict": "FOLD_TO_MAIN_LOOP",
  "should_fold": true,
  "subagent_count": 4,
  "latency_overhead_ratio": 2.1,
  "recommended_phases": [
    "Phase 1: 合并紧耦合领域子代理（检测到串联调用或共享数据模型）",
    "Phase 2: 将子代理降级为主 Agent 的 Tool 调用（消除跨 Agent 传话游戏）",
    "Phase 3: 彻底折叠为 Skill + 意图聚合 MCP Tool（利用渐进式披露替代多代理编排）"
  ],
  "summary": "建议向带 Skills 渐进式披露的单主循环折叠，预计降低端到端耗时约 40-50%。"
}
```

### 2. 生成四大支柱机器契约骨架 (`scaffold`)

**场景**：为任何领域任务一键生成合规的 L3 级机器契约工件。

```bash
python3 scripts/contract_tool.py scaffold \
  --name "data-crawler" \
  --output-dir ./contracts/crawler \
  --intent "自动化采集指定来源并清洗为结构化 JSON"
```

**自动产出 4 个标准文件**：
- `data-crawler_capability.json`：接口强类型 Schema、前置条件与后置不变量。
- `data-crawler_fsm.json`：有穷状态机定义、最大 15 轮次上限与 120 秒超时配额。
- `data-crawler_eval_suite.json`：包含常规用例与异常用例的黄金测试集契约。
- `data-crawler_probe.py`：自动化确定性探针脚本（Exit Code 0/1）。

### 3. 自动化翻转与回归检测 (`verify`)

**场景**：在 CI/CD 或交付门禁中，对比重构前后两次评测结果。

```bash
python3 scripts/contract_tool.py verify \
  --baseline baseline_eval.json \
  --current current_eval.json
```

- 若无回归翻转：输出 `[SUCCESS]`，系统退出码为 `0`。
- 若发生 Task Flip：输出 `[ERROR] 检测到 N 个翻转恶化用例: ['eval_001']`，系统退出码为 `1`，实现机器阻断。

---

## 边界与防线

- 本技能执行的是**确定性的程序化断言与结构化脚手架生成**，不使用无约束的模糊判断。
- 契约文件生成后，业务开发 Agent 需根据实际逻辑微调参数字段（如 `payload` 内的具体业务属性）。
- 验证探针只认客观事实（退出码与 Case 状态匹配），严禁跳过探针直接人工假定“重构成功”。
