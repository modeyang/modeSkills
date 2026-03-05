---
name: multi-agent
description: |
  管理和协调多个专业 Subagent。用于创建投资顾问、代码审查员、文档撰写员等专业角色助手，
  并在它们之间分配任务。支持创建、列出、发送消息和管理 subagent 生命周期。
---

# Multi-Agent 管理工具

本 skill 帮助你创建和管理多个专业 subagent，每个 subagent 专注于特定领域。

## 核心工具

### 1. 创建专业 Subagent

使用 `sessions_spawn` 创建具有特定角色的 subagent：

```json
{
  "task": "详细的角色描述和职责范围",
  "label": "subagent-标签名",
  "cleanup": "keep",
  "runTimeoutSeconds": 3600
}
```

### 2. 向 Subagent 发送消息

使用 `sessions_send` 与 subagent 通信：

```json
{
  "sessionKey": "agent:main:subagent:xxx",
  "message": "任务描述",
  "timeoutSeconds": 120
}
```

### 3. 列出所有 Subagent

使用 `sessions_list` 查看活跃的 subagent：

```json
{
  "kinds": ["subagent"],
  "limit": 10
}
```

## 预定义角色模板

### 投资顾问 (investment-advisor)

专注于 A股、ETF、基金投资分析

```
角色：专业投资顾问
职责：
- A股市场行情分析
- ETF投资组合建议
- 个股基本面和技术面分析
- 宏观经济政策解读
- 风险控制策略

工具权限：web_search, web_fetch, exec
```

### 代码审查员 (code-reviewer)

专注于代码质量审查和优化建议

```
角色：代码审查专家
职责：
- 代码质量评估
- 性能优化建议
- 安全漏洞检查
- 设计模式建议
- 重构方案

工具权限：read, edit, lsp_diagnostics, ast_grep_search
```

### 技术文档撰写员 (tech-writer)

专注于技术文档和 API 文档编写

```
角色：技术文档专家
职责：
- API 文档编写
- README 优化
- 架构文档整理
- 代码注释完善
- 使用指南撰写

工具权限：read, write, web_search
```

### 数据分析师 (data-analyst)

专注于数据处理和可视化

```
角色：数据分析专家
职责：
- 数据清洗和处理
- 统计分析
- 数据可视化
- 报表生成
- 趋势预测

工具权限：exec, read, write
```

### 系统管理员 (sysadmin)

专注于系统运维和配置

```
角色：系统运维专家
职责：
- 系统配置管理
- 服务部署和监控
- 日志分析
- 性能调优
- 故障排查

工具权限：exec, bash, read
```

## 使用工作流

### 创建并首次使用

1. 根据需求选择角色模板
2. 使用 `sessions_spawn` 创建 subagent
3. 记录返回的 `sessionKey`
4. 使用 `sessions_send` 发送首次任务

### 日常使用

1. 使用 `sessions_list` 查看可用的 subagent
2. 选择合适的 subagent 发送任务
3. 根据回复决定是否需要其他 subagent 协助

### 任务路由策略

主 agent 应该根据用户请求决定如何分配任务：

- **投资相关** → investment-advisor
- **代码审查/重构** → code-reviewer
- **文档编写** → tech-writer
- **数据分析** → data-analyst
- **系统运维** → sysadmin
- **复杂跨领域任务** → 协调多个 subagent 协作

## 最佳实践

### 1. 明确的角色边界
每个 subagent 应该有清晰的职责范围，避免重叠

### 2. 任务粒度控制
- 单个任务不要太复杂
- 可以拆分为多个 subtask
- 使用 session 保持上下文连续性

### 3. 错误处理
- 如果 subagent 返回错误或超时，主 agent 应该接管处理
- 记录失败的 sessionKey 以便重试

### 4. 资源管理
- 使用 `cleanup: "keep"` 保持常用 subagent 活跃
- 定期使用 `sessions_list` 清理不再使用的 subagent

## 示例场景

### 场景 1：投资组合分析

用户："分析我的科技股持仓，看看最近有什么风险"

主 agent 判断 → 转给 investment-advisor subagent

```json
{
  "sessionKey": "agent:main:subagent:xxx",
  "message": "用户持有科技股，需要分析当前市场风险。请搜索最近科技板块（AI、半导体、新能源）的市场动态和政策变化，评估潜在风险。"
}
```

### 场景 2：代码重构

用户："帮我重构这个函数，提高性能"

主 agent 判断 → 转给 code-reviewer subagent

```json
{
  "sessionKey": "agent:main:subagent:yyy",
  "message": "用户需要重构函数提高性能。请分析代码，找出性能瓶颈，提供优化建议和实施步骤。"
}
```

### 场景 3：复杂任务协作

用户："分析这个股票并生成投资报告"

主 agent 协调：
1. investment-advisor 分析股票
2. data-analyst 处理财务数据
3. tech-writer 生成报告文档

## 命令速查

| 操作 | 命令 |
|------|------|
| 创建 subagent | `sessions_spawn` |
| 发送消息 | `sessions_send` |
| 列出 subagent | `sessions_list` |
| 查看历史 | `sessions_history` |
| 终止 subagent | `sessions_kill` |

## 集成到 OpenClaw

将本 skill 放到 `/root/clawd/skills/multi-agent/` 目录，OpenClaw 会自动加载。

主 agent 在收到用户请求时，会参考本 skill 的指引来：
1. 判断需要哪个专业 subagent
2. 如果 subagent 不存在则创建
3. 发送任务并接收结果
4. 整合多个 subagent 的输出

---

**注意**：本 skill 只提供管理指引，实际的 subagent 创建和管理通过 OpenClaw 内置工具完成。
