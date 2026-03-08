# self-improving-agent - 自我改进 Agent

Captures learnings, errors, and corrections to enable continuous improvement.

## 简介

此技能用于捕获学习、错误和修正，实现持续改进。在任务失败、用户纠正或发现更好方法时记录学习。

**核心价值**:
- 📚 **持续学习**: 从每次交互中学习
- 🔧 **自我修复**: 诊断并解决问题
- 💡 **经验积累**: 建立知识库
- 📈 **性能提升**: 不断改进表现

## 功能特性

- ✅ 错误捕获和记录
- ✅ 用户纠正学习
- ✅ 经验知识积累
- ✅ 自我诊断修复
- ✅ 学习回顾应用
- ✅ 性能持续改进

## 快速开始

### 安装依赖

```bash
# 复制技能文件到工作区
cp -r self-improving-agent/* /your/workspace/

# 无需额外依赖
```

### 配置文件

```bash
# 复制核心配置
cp assets/learnings.md /your/workspace/
cp assets/errors.md /your/workspace/
cp assets/improvements.md /your/workspace/
```

### 基本用法

```python
from self_improving_agent import SelfImprovingAgent

# 初始化 Agent
agent = SelfImprovingAgent()

# 记录错误
agent.record_error('命令执行失败', '缺少依赖')

# 记录学习
agent.record_learning('用户纠正', '正确方法')

# 应用改进
agent.apply_improvements()

# 回顾学习
agent.review_learnings()
```

## 使用示例

### 示例 1: 记录错误

```python
from self_improving_agent import SelfImprovingAgent

agent = SelfImprovingAgent()

# 记录错误
agent.record_error(
    error='命令执行失败',
    cause='缺少 Python 依赖',
    solution='安装依赖：pip install xxx'
)

# 查看错误记录
errors = agent.get_errors()
print(errors)
```

### 示例 2: 记录用户纠正

```python
from self_improving_agent import SelfImprovingAgent

agent = SelfImprovingAgent()

# 用户说"不对，应该这样做"
agent.record_correction(
    context='用户询问天气',
    wrong_response='使用天气 API',
    correct_response='使用 wttr.in',
    lesson='优先使用 wttr.in 获取天气'
)
```

### 示例 3: 应用改进

```python
from self_improving_agent import SelfImprovingAgent

agent = SelfImprovingAgent()

# 应用所有改进
agent.apply_improvements()

# 查看改进效果
improvements = agent.get_improvements()
print(improvements)
```

### 示例 4: 回顾学习

```python
from self_improving_agent import SelfImprovingAgent

agent = SelfImprovingAgent()

# 回顾最近的学习
learnings = agent.review_learnings(days=7)

for learning in learnings:
    print(f"日期：{learning['date']}")
    print(f"内容：{learning['content']}")
```

## 配置说明

### 核心文件

| 文件 | 用途 | 必需 |
|------|------|------|
| learnings.md | 学习记录 | 是 |
| errors.md | 错误记录 | 是 |
| improvements.md | 改进记录 | 是 |

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| LEARNING_ENABLED | 启用学习 | True | 否 |
| AUTO_APPLY | 自动应用改进 | True | 否 |

## 输入输出

### 输入格式

- **错误信息**: 错误描述和原因
- **纠正信息**: 正确方法
- **学习记录**: 经验教训

### 输出格式

- **字典**: 学习记录
- **列表**: 改进建议
- **报告**: 性能提升报告

## 注意事项

⚠️ **重要提示**:
- 定期回顾学习记录
- 及时应用改进
- 避免重复错误

❌ **限制**:
- 学习质量依赖反馈
- 需要用户参与
- 改进需要时间验证

## 常见问题

### Q: 如何查看学习记录？

A: 使用 `review_learnings()` 方法

### Q: 如何应用改进？

A: 使用 `apply_improvements()` 方法

### Q: 学习记录保存在哪里？

A: 保存在 `learnings.md`、`errors.md`、`improvements.md` 文件中

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持错误记录和学习 | mode |

## 相关技能

- [proactive-agent-1-2-4](../proactive-agent-1-2-4/README.md) - 主动代理模式
- [multi-agent](../multi-agent/README.md) - 多 Agent 管理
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

- 作者：mode
- GitHub: [@modeyang](https://github.com/modeyang)

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
