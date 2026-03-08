# qmd - Markdown 笔记搜索引擎

Local hybrid search for markdown notes and docs. 支持关键词搜索和语义搜索。

## 简介

qmd 是一个本地的 Markdown 笔记和文档混合搜索引擎，支持关键词搜索（BM25）和语义相似度搜索（Embedding）。

**核心价值**:
- 🔍 **混合搜索**: 关键词 + 语义双重搜索
- ⚡ **快速响应**: 本地搜索，秒级响应
- 📝 **Markdown 支持**: 专为 Markdown 优化
- 🗂️ **集合管理**: 支持多个笔记集合

## 功能特性

- ✅ 关键词搜索（BM25 算法）
- ✅ 语义搜索（Embedding 向量）
- ✅ 多集合管理
- ✅ 增量更新索引
- ✅ Markdown 优化
- ✅ 本地运行，无需联网

## 快速开始

### 安装依赖

```bash
# 使用 Bun 安装（推荐）
bun install -g https://github.com/tobi/qmd

# 或使用 npm
npm install -g https://github.com/tobi/qmd
```

### 配置集合

```bash
# 添加笔记集合
qmd collection add /path/to/notes --name notes --mask "**/*.md"

# 查看集合列表
qmd collection list

# 生成嵌入向量（语义搜索需要）
qmd embed
```

### 基本用法

```bash
# 关键词搜索（最快）
qmd search "查询内容"

# 指定集合
qmd search "查询内容" -c notes -n 10

# 语义搜索（较慢）
qmd vsearch "查询内容"

# 更新索引
qmd update
```

## 使用示例

### 示例 1: 关键词搜索

```bash
# 搜索包含"投资"的笔记
qmd search "投资"

# 限制结果数量
qmd search "投资" -n 10

# 指定集合
qmd search "投资" -c notes
```

**预期输出**:
```
搜索结果："投资"

1. [投资分析框架](/notes/investment.md)
   匹配度：95%
   摘要：投资分析框架包含三个维度...

2. [股票投资策略](/notes/stock-strategy.md)
   匹配度：85%
   摘要：股票投资策略基于价值投资...

3. [基金投资指南](/notes/fund-guide.md)
   匹配度：75%
   摘要：基金投资需要注意...
```

### 示例 2: 语义搜索

```bash
# 语义搜索（查找相似内容）
qmd vsearch "如何分析股票价值"

# 输出更相关的结果，即使不包含完全匹配的关键词
```

### 示例 3: 管理集合

```bash
# 添加新集合
qmd collection add /path/to/blog --name blog

# 查看集合
qmd collection list

# 删除集合
qmd collection remove blog

# 更新集合索引
qmd update notes
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| QMD_HOME | qmd 数据目录 | ~/.qmd | 否 |
| EMBEDDING_MODEL | 嵌入模型 | 默认模型 | 否 |

### 集合配置

```json
{
  "name": "notes",
  "path": "/path/to/notes",
  "mask": "**/*.md",
  "embedding": true
}
```

## 输入输出

### 输入格式

- **查询**: 自然语言文本
- **集合**: 集合名称

### 输出格式

- **文本**: 搜索结果列表
- **JSON**: 使用 `--json` 参数

## 注意事项

⚠️ **重要提示**:
- 首次语义搜索需要加载模型，较慢
- 大型集合索引生成时间长
- 建议定期更新索引

❌ **限制**:
- 仅支持 Markdown 文件
- 语义搜索需要足够内存
- 不支持图片搜索

## 常见问题

### Q: 关键词搜索和语义搜索有什么区别？

A: 
- **关键词搜索**: 精确匹配，快速
- **语义搜索**: 理解含义，更准确但较慢

### Q: 如何加快搜索速度？

A:
1. 使用关键词搜索（更快）
2. 减少集合大小
3. 增加系统内存

### Q: 索引多久更新一次？

A: 建议每次添加/修改笔记后运行 `qmd update`

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，基于 qmd | mode |

## 相关技能

- [find-skills](../find-skills/README.md) - 发现安装 skills
- [obsidian-manager](../obsidian-manager/README.md) - Obsidian 管理
- [getnote-knowledge-base](../getnote-knowledge-base/README.md) - GetNote 知识库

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

- 原作者：[tobi](https://github.com/tobi/qmd)
- 适配：mode
- GitHub: [@modeyang](https://github.com/modeyang)

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
