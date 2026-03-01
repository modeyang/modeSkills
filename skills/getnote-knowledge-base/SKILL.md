---
title: "GetNote Knowledge Base"
name: "getnote-knowledge-base"
description: "智能搜索和分析 Get 笔记知识库，支持 AI 增强检索、深度思考和跨笔记关联分析"
version: "1.0.0"
author: "Claude Code"
tags:
  - "knowledge-base"
  - "search"
  - "ai-analysis"
  - "getnote"
trigger_keywords:
  - "搜索知识库"
  - "搜索笔记"
  - "知识库"
  - "getnote"
  - "召回"
  - "笔记分析"
  - "跨笔记"
capabilities:
  - "AI智能搜索知识库内容"
  - "向量相似度召回"
  - "深度思考模式分析"
  - "追问对话支持"
  - "跨笔记关联分析"
  - "趋势洞察提取"
dependencies:
  - "python>=3.8"
  - "aiohttp>=3.8.0"
  - "GETNOTE_API_KEY 环境变量"
---

# GetNote Knowledge Base Skill

智能搜索和分析你的 Get 笔记知识库，让 AI 成为你的知识助手。

---

## 🎯 功能特性

### 1. AI 智能搜索
- **语义理解**: 基于你的问题理解真实意图
- **深度思考**: AI 深度分析知识库内容
- **引用溯源**: 每个答案都标注来源笔记
- **追问对话**: 支持多轮对话深入探索

### 2. 知识库召回
- **向量检索**: 基于语义相似度的智能召回
- **关键词匹配**: 精确关键词搜索
- **Top-K 筛选**: 只返回最相关的 N 条结果
- **多类型支持**: 笔记/文件/博主内容

### 3. 高级分析
- **跨笔记关联**: 发现不同笔记之间的关联
- **趋势洞察**: 提取知识库中的趋势和模式
- **智能摘要**: 自动生成内容摘要
- **知识图谱**: 构建知识之间的关联网络

---

## 🚀 快速开始

### 安装依赖

```bash
pip install aiohttp
```

### 配置 API 密钥

可以通过以下三种方式配置：

1. **命令行参数** (优先级最高):
   `GETNOTE_TOPIC_ID="ID" GETNOTE_API_KEY="KEY" <query>`

2. **环境变量**:
   ```bash
   export GETNOTE_API_KEY="your_api_key_here"
   export GETNOTE_TOPIC_ID="your_knowledge_base_id"
   ```

3. **.env 文件**:
   在技能根目录下创建 `.env` 文件：
   ```env
   GETNOTE_API_KEY="your_api_key_here"
   GETNOTE_TOPIC_ID="your_knowledge_base_id"
   ```

**获取 API 密钥**:
1. 访问 [Get笔记官网](https://biji.com)
2. 进入设置 → 开发者选项
3. 生成 API 密钥
4. 创建知识库并获取 ID

### 基础使用

```python
from getnote_client import search_knowledge

# 搜索知识库
result = await search_knowledge(
    question="什么是黑洞？",
    topic_id="your_topic_id",
    deep_seek=True
)

print(result.answers)  # AI 生成的答案
print(result.deep_seek)  # AI 深度思考过程
```

---

## 📖 使用场景

### 场景 1: 快速查找信息

**触发**: 当你需要在笔记中查找某个概念或信息时

**示例对话**:
```
你: 搜索我的知识库，找关于"黑洞"的内容

AI: 我在你的知识库中找到了以下关于黑洞的内容：

[AI 生成的摘要]

参考来源:
- 笔记《天体物理学基础》
- 笔记《黑洞观测历史》
- 博主文章《首张黑洞照片解读》
```

### 场景 2: 跨笔记关联分析

**触发**: 当你想要发现不同笔记之间的关联时

**示例对话**:
```
你: 分析我的笔记中关于"投资"的内容有什么关联

AI: 通过分析你的知识库，我发现以下关联：

1. 技术分析 → 基本面分析
   - 《技术指标入门》和《财报分析》都提到了风险控制

2. 价值投资 → 成长投资
   - 《巴菲特投资原则》和《成长股选择》都关注长期持有

3. 行业轮动 → 宏观经济
   - 《行业配置策略》多次引用《宏观经济指标》
```

### 场景 3: 深度研究助手

**触发**: 当你需要对某个主题进行深入研究时

**示例对话**:
```
你: 我需要研究"AI 在医疗领域的应用"，帮我召回相关笔记并分析

AI: 我为你召回了 15 条相关笔记，按相关性排序：

[召回结果列表]

基于这些笔记，我发现你的知识库重点关注：
1. AI 辅助诊断（5篇笔记）
2. 药物研发加速（4篇笔记）
3. 医疗影像分析（3篇笔记）
4. 个性化治疗方案（3篇笔记）

建议进一步阅读《AI 医疗应用白皮书》作为综述。
```

### 场景 4: 追问对话

**触发**: 当你想深入了解某个主题时

**示例对话**:
```
你: 什么是 IP 地址？

AI: IP 地址（Internet Protocol Address）是互联网协议地址...

你: 能进一步说明 IPv4 和 IPv6 的区别吗？

AI: [基于上一次回答和知识库内容，详细解释 IPv4 和 IPv6 的区别]
```

---

## 🔧 API 参考

### search_knowledge()

AI 智能搜索知识库

**参数**:
- `question` (str): 搜索问题
- `topic_id` (str): 知识库 ID
- `api_key` (str, optional): API 密钥（默认使用环境变量）
- `deep_seek` (bool): 是否启用深度思考（默认 True）

**返回**:
- `SearchResponse`: 包含答案、思考过程和引用

**示例**:
```python
result = await search_knowledge(
    question="如何优化 Python 代码性能？",
    topic_id="your_topic_id",
    deep_seek=True
)

print(f"答案: {result.answers}")
print(f"思考过程: {result.deep_seek}")
print(f"处理时间: {result.process_time}ms")
```

### recall_knowledge()

原始召回（未经AI处理）

**参数**:
- `question` (str): 搜索问题
- `topic_id` (str): 知识库 ID
- `top_k` (int): 返回结果数量（默认 10）
- `api_key` (str, optional): API 密钥

**返回**:
- `List[RecallResult]`: 召回结果列表

**示例**:
```python
results = await recall_knowledge(
    question="机器学习",
    topic_id="your_topic_id",
    top_k=5
)

for r in results:
    print(f"标题: {r.title}")
    print(f"相似度: {r.score:.4f}")
    print(f"类型: {r.type}")
    print(f"内容: {r.content[:100]}...")
```

---

## 💡 最佳实践

### 1. 优化搜索问题

**❌ 不好的问题**:
- "笔记"
- "帮我找东西"

**✅ 好的问题**:
- "什么是知识图谱？"
- "如何使用 Redis 实现分布式锁？"
- "我的笔记中关于"产品设计"的内容有哪些？"

### 2. 利用追问对话

```python
# 第一轮
result1 = await search_knowledge(
    question="什么是 React Hooks？",
    topic_id="..."
)

# 第二轮追问（带上下文）
result2 = await search_knowledge(
    question="能进一步说明 useEffect 的使用场景吗？",
    topic_id="...",
    history=[
        {"role": "user", "content": "什么是 React Hooks？"},
        {"role": "assistant", "content": result1.answers}
    ]
)
```

### 3. 结合召回和搜索

```python
# 先召回获取原始数据
raw_results = await recall_knowledge(
    question="投资策略",
    topic_id="...",
    top_k=20
)

# 筛选相关结果
filtered = [r for r in raw_results if r.score > 0.7]

# 再进行 AI 分析
for r in filtered:
    analysis = await search_knowledge(
        question=f"分析这篇笔记的核心观点: {r.title}",
        topic_id="...",
        deep_seek=True
    )
    print(f"标题: {r.title}")
    print(f"分析: {analysis.answers}\n")
```

---

## 📊 高级功能

### 自定义分析工作流

创建自定义分析脚本：

```python
# scripts/analyze_trends.py
import asyncio
from getnote_client import GetNoteKnowledgeBase

async def analyze_topic_trends(topic: str, topic_id: str):
    """分析某个主题的趋势变化"""

    async with GetNoteKnowledgeBase() as kb:
        # 召回相关笔记
        results = await kb.recall(
            question=topic,
            topic_ids=[topic_id],
            top_k=50
        )

        # 按时间排序
        results_sorted = sorted(results, key=lambda x: x.created_at)

        # AI 分析趋势
        trends = []
        for r in results_sorted:
            analysis = await kb.search(
                question=f"这篇笔记关于{topic}的核心观点是什么？",
                topic_ids=[topic_id]
            )
            trends.append({
                "title": r.title,
                "date": r.created_at,
                "insight": analysis.answers
            })

        return trends

# 使用
trends = await analyze_topic_trends("AI技术", "your_topic_id")
```

---

## 🔗 相关资源

- **Get笔记官网**: https://biji.com
- **API 文档**: `GetNote-知识库 OpenAPI-V0.1.md`
- **技术支持**: Get笔记官方支持团队

---

## 📝 版本历史

### v1.0.0 (2025-12-25)
- ✅ 初始版本
- ✅ 支持 AI 智能搜索
- ✅ 支持知识库召回
- ✅ 支持追问对话
- ✅ 支持深度思考模式

---

**Skill 作者**: Claude Code
**最后更新**: 2025-12-25
**许可**: MIT
