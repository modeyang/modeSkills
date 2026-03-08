# find-skills - 技能发现安装工具

Helps users discover and install agent skills from clawhub.com.

## 简介

此工具用于发现和安装 agent skills，支持搜索、安装、更新和发布技能。

**核心价值**:
- 🔍 **技能发现**: 搜索和发现新技能
- 📦 **一键安装**: 简化安装流程
- 🔄 **自动更新**: 检查和更新技能
- 📤 **发布技能**: 发布自己的技能

## 功能特性

- ✅ 技能搜索（关键词、分类）
- ✅ 技能安装（自动下载和配置）
- ✅ 技能更新（检查和更新）
- ✅ 技能发布（发布到 clawhub）
- ✅ 技能管理（列出、删除）
- ✅ 依赖处理（自动安装依赖）

## 快速开始

### 安装依赖

```bash
# 使用 npx（推荐）
npx skills

# 或全局安装
npm install -g @clawhub/skills
```

### 基本用法

```bash
# 搜索技能
npx skills find [关键词]

# 安装技能
npx skills add <owner/repo@skill>

# 检查更新
npx skills check

# 更新技能
npx skills update
```

## 使用示例

### 示例 1: 搜索技能

```bash
# 搜索包含"react"的技能
npx skills find react

# 搜索包含"performance"的技能
npx skills find performance

# 搜索多个关键词
npx skills find react performance
```

**预期输出**:
```
找到以下技能:

1. levineam/qmd-skill@qmd
   描述：Markdown 笔记搜索引擎
   评分：⭐⭐⭐⭐⭐
   下载：1000+

2. user/react-skill@react
   描述：React 组件开发技能
   评分：⭐⭐⭐⭐
   下载：500+
```

### 示例 2: 安装技能

```bash
# 安装技能
npx skills add levineam/qmd-skill@qmd -g -y

# 安装到指定目录
npx skills add levineam/qmd-skill@qmd --dir ./skills

# 自动确认安装
npx skills add levineam/qmd-skill@qmd -y
```

### 示例 3: 检查更新

```bash
# 检查所有技能更新
npx skills check

# 检查特定技能更新
npx skills check qmd
```

**预期输出**:
```
检查更新...

qmd:
  当前版本：1.0.0
  最新版本：1.1.0
  状态：需要更新 ⚠️

react:
  当前版本：2.0.0
  最新版本：2.0.0
  状态：最新 ✅
```

### 示例 4: 更新技能

```bash
# 更新所有技能
npx skills update

# 更新特定技能
npx skills update qmd
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| CLAWHUB_TOKEN | clawhub 认证令牌 | 无 | 发布需要 |
| SKILLS_DIR | 技能目录 | ~/.skills | 否 |

### 配置文件

```json
{
  "skills_dir": "~/.skills",
  "auto_update": true,
  "check_interval": "daily"
}
```

## 输入输出

### 输入格式

- **搜索关键词**: 自然语言
- **技能标识**: `owner/repo@skill`

### 输出格式

- **列表**: 搜索结果列表
- **状态**: 安装/更新状态
- **报告**: 技能管理报告

## 注意事项

⚠️ **重要提示**:
- 安装技能前检查来源
- 注意技能权限
- 定期更新技能

❌ **限制**:
- 依赖 clawhub.com 服务
- 需要网络连接
- 部分技能可能需要付费

## 常见问题

### Q: 如何发布技能？

A: 使用 `npx skills publish` 命令

### Q: 如何删除技能？

A: 使用 `npx skills remove <skill>` 命令

### Q: 如何查看已安装的技能？

A: 使用 `npx skills list` 命令

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v0.1.0 | 2026-03-06 | 初始版本，支持搜索和安装 | clawhub |

## 相关技能

- [qmd](../qmd/README.md) - Markdown 笔记搜索引擎
- [multi-agent](../multi-agent/README.md) - 多 Agent 管理
- [proactive-agent-1-2-4](../proactive-agent-1-2-4/README.md) - 主动代理模式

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

- 作者：clawhub
- 网站：https://clawhub.com
- GitHub: [@clawhub](https://github.com/clawhub)

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
