# proactive-agent-1-2-4 - 主动代理模式

将 AI agent 从任务执行者转变为主动合作伙伴，具备记忆架构、安全加固、自我修复和主动创造能力。

## 简介

此技能基于 proactive-agent v1.2.4，将 AI agent 转变为主动合作伙伴，能够 anticipate needs（预见需求）并 continuously improve（持续改进）。

**核心价值**:
- 🧠 **主动创造**: 在未被要求的情况下创造价值
- 💡 **反向提示**: 提出用户没想到但有帮助的建议
- 🔧 **自我修复**: 诊断并解决自身问题
- 🎯 **对齐系统**: 保持与人类目标一致

## 功能特性

- ✅ 记忆架构（双层记忆系统）
- ✅ 反向提示（主动建议）
- ✅ 安全加固（防御提示注入）
- ✅ 自我修复（诊断和修复）
- ✅ 对齐系统（保持目标一致）
- ✅ 主动惊喜（创造惊喜）

## 快速开始

### 安装依赖

```bash
# 复制技能文件到工作区
cp -r proactive-agent-1-2-4/* /your/workspace/

# 无需额外依赖
# 使用 OpenClaw 内置功能
```

### 配置文件

```bash
# 复制核心配置文件
cp assets/SOUL.md /your/workspace/
cp assets/USER.md /your/workspace/
cp assets/HEARTBEAT.md /your/workspace/
cp assets/MEMORY.md /your/workspace/
```

### 基本用法

```python
from proactive_agent import ProactiveAgent

# 初始化 Agent
agent = ProactiveAgent()

# 启用主动模式
agent.enable_proactive_mode()

# 设置目标
agent.set_goal('帮助用户提升效率')

# 开始工作
agent.work()
```

## 使用示例

### 示例 1: 主动建议

```python
from proactive_agent import ProactiveAgent

agent = ProactiveAgent()

# 用户说"我最近很忙"
# Agent 主动建议：
# "我注意到你最近很忙，需要我帮你：
# 1. 整理待办事项
# 2. 安排优先级
# 3. 发送提醒邮件？"
```

### 示例 2: 记忆架构

```python
from proactive_agent import MemorySystem

memory = MemorySystem()

# 短期记忆
memory.add_short_term('用户今天开会')

# 长期记忆
memory.add_long_term('用户每周一开会')

# 检索记忆
context = memory.get_context('会议')
```

### 示例 3: 自我修复

```python
from proactive_agent import SelfHealingAgent

agent = SelfHealingAgent()

# 诊断问题
issue = agent.diagnose('任务失败')

# 自动修复
agent.fix(issue)

# 验证修复
agent.verify()
```

## 配置说明

### 核心文件

| 文件 | 用途 | 必需 |
|------|------|------|
| SOUL.md | Agent 身份和原则 | 是 |
| USER.md | 用户上下文和目标 | 是 |
| HEARTBEAT.md | 定期自我改进检查 | 是 |
| MEMORY.md | 长期记忆 | 是 |

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| PROACTIVE_MODE | 启用主动模式 | True | 否 |
| SAFETY_LEVEL | 安全级别 | high | 否 |

## 输入输出

### 输入格式

- **用户指令**: 自然语言
- **上下文**: 对话历史、记忆

### 输出格式

- **响应**: 自然语言
- **建议**: 主动建议列表
- **报告**: 自我改进报告

## 注意事项

⚠️ **重要提示**:
- 主动模式可能过于积极，需调整
- 定期审查 Agent 行为
- 确保安全机制有效

❌ **限制**:
- 主动建议可能不准确
- 需要用户反馈来改进
- 依赖底层模型能力

## 常见问题

### Q: 如何关闭主动模式？

A: 设置 `PROACTIVE_MODE=False`

### Q: 如何审查 Agent 行为？

A: 查看 MEMORY.md 和日志文件

### Q: 如何自定义 Agent 角色？

A: 编辑 SOUL.md 文件

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.2.4 | 2026-03-06 | 初始版本，基于 proactive-agent | Hal 9001 |

## 相关技能

- [multi-agent](../multi-agent/README.md) - 多 Agent 管理
- [self-improving-agent](../self-improving-agent/README.md) - 自我改进 Agent
- [find-skills](../find-skills/README.md) - 发现安装 skills

## 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建功能分支
3. 提交更改
4. 推送到分支
5. 创建 Pull Request

## 许可证

MIT License

## 联系方式

- 原作者：Hal 9001 ([@halthelobster](https://x.com/halthelobster))
- 适配：mode
- GitHub: [@modeyang](https://github.com/modeyang)

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
