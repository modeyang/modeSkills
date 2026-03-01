# GetNote Knowledge Base Skill

智能搜索和分析 Get 笔记知识库的 Claude Code Skill。

---

## 🎯 功能概述

这个 Skill 让你能够在 Claude Code 中：

- **🔍 智能搜索**: 用自然语言搜索知识库，AI 理解你的意图并生成答案
- **📚 原始召回**: 获取基于向量相似度的原始搜索结果
- **🤔 深度思考**: 启用 AI 深度分析，获得更深入的洞察
- **💬 追问对话**: 支持多轮对话，深入探索主题
- **🔗 关联分析**: 发现不同笔记之间的关联关系

---

## 📦 安装配置

### 1. 安装依赖

```bash
pip install aiohttp
```

### 2. 设置环境变量

```bash
# 在 ~/.zshrc 或 ~/.bashrc 中添加
export GETNOTE_API_KEY="your_api_key_here"
export GETNOTE_TOPIC_ID="your_knowledge_base_id"

# 重新加载配置
source ~/.zshrc
```

### 3. 获取 API 密钥

1. 访问 [Get笔记官网](https://biji.com)
2. 进入设置 → 开发者选项
3. 生成 API 密钥
4. 创建知识库并获取 ID

---

## 🚀 使用方式

### 方式 1: 在 Claude Code 中自动触发

直接在对话中提及关键词：

```
你: 搜索我的知识库，找关于"机器学习"的内容

AI: [自动调用 Skill，返回搜索结果]
```

**触发关键词**:
- "搜索知识库"
- "搜索笔记"
- "知识库"
- "getnote"
- "召回"
- "笔记分析"

### 方式 2: 直接使用 Python 脚本

```python
from getnote_client import search_knowledge, recall_knowledge
import asyncio

async def main():
    # AI 智能搜索
    result = await search_knowledge(
        question="什么是黑洞？",
        topic_id="your_topic_id",
        deep_seek=True
    )

    print(result.answers)
    print(result.deep_seek)

    # 原始召回
    results = await recall_knowledge(
        question="机器学习",
        topic_id="your_topic_id",
        top_k=5
    )

    for r in results:
        print(f"{r.title}: {r.score:.4f}")

asyncio.run(main())
```

---

## 📖 使用示例

### 示例 1: 快速问答

```python
# 简单问题
result = await search_knowledge(
    question="Python 中如何处理异步任务？",
    topic_id="your_topic_id"
)

print(result.answers)
```

**输出示例**:
```
根据你的笔记，Python 中处理异步任务主要有以下方式：

1. **asyncio 库**: 使用 async/await 语法...
2. **concurrent.futures**: 线程池和进程池...
3. **多线程/多进程**: threading 和 multiprocessing 模块...

参考来源:
- 《Python 并发编程实战》
- 《异步编程最佳实践》
```

### 示例 2: 深度研究

```python
# 启用深度思考模式
result = await search_knowledge(
    question="分析一下深度学习在自然语言处理中的发展趋势",
    topic_id="your_topic_id",
    deep_seek=True
)

print(f"AI 答案:\n{result.answers}\n")
print(f"深度思考过程:\n{result.deep_seek}")
```

### 示例 3: 追问对话

```python
# 第一轮
result1 = await search_knowledge(
    question="什么是 React Hooks？",
    topic_id="your_topic_id"
)

# 第二轮追问
result2 = await search_knowledge(
    question="能进一步说明 useEffect 的使用场景吗？",
    topic_id="your_topic_id",
    history=[
        {"role": "user", "content": "什么是 React Hooks？"},
        {"role": "assistant", "content": result1.answers}
    ]
)
```

### 示例 4: 跨笔记关联分析

```python
# 先召回相关笔记
results = await recall_knowledge(
    question="投资策略",
    topic_id="your_topic_id",
    top_k=20
)

# 筛选高分结果
high_score = [r for r in results if r.score > 0.7]

# AI 分析关联
for r in high_score:
    analysis = await search_knowledge(
        question=f"这篇笔记'{r.title}'的核心观点是什么？",
        topic_id="your_topic_id"
    )
    print(f"📄 {r.title}")
    print(f"💡 {analysis.answers}\n")
```

---

## 🎓 典型应用场景

### 场景 1: 学习助手

**需求**: 快速查找和理解学习笔记

**使用**:
```
你: 搜索知识库，解释什么是"闭包"

AI: [从你的笔记中找到相关内容，生成易懂的解释]
```

### 场景 2: 研究支持

**需求**: 对某个主题进行深入研究

**使用**:
```python
# 召回所有相关笔记
results = await recall_knowledge(
    question="AI 医疗应用",
    topic_id="...",
    top_k=50
)

# AI 分析总结
for r in results:
    summary = await search_knowledge(
        question=f"总结这篇笔记的关键发现: {r.title}",
        topic_id="..."
    )
    print(f"{r.title}: {summary.answers}")
```

### 场景 3: 内容关联发现

**需求**: 发现不同笔记之间的关联

**使用**:
```python
# 分析某个主题的关联
result = await search_knowledge(
    question="我的笔记中关于'产品设计'的内容有哪些关联？",
    topic_id="...",
    deep_seek=True
)

# AI 会发现并说明关联关系
print(result.answers)
```

### 场景 4: 知识库维护

**需求**: 定期回顾和整理知识库

**使用**:
```
你: 我的笔记中关于"Python"的内容，按主题分类总结一下

AI: [召回相关笔记，自动分类并生成摘要]
```

---

## 💡 最佳实践

### 1. 提问技巧

**✅ 好的提问**:
- "什么是知识图谱？"
- "如何使用 Redis 实现分布式锁？"
- "我的笔记中关于'机器学习'的内容有哪些？"

**❌ 不好的提问**:
- "笔记"
- "帮我找东西"

### 2. 利用深度思考

对于复杂问题，启用 `deep_seek=True`：

```python
result = await search_knowledge(
    question="分析区块链技术在供应链管理中的应用",
    topic_id="...",
    deep_seek=True  # 复杂问题启用深度思考
)
```

### 3. 结合召回和搜索

```python
# 先召回获取原始数据
raw_results = await recall_knowledge(
    question="投资策略",
    topic_id="...",
    top_k=30
)

# 按相似度筛选
filtered = [r for r in raw_results if r.score > 0.6]

# 再进行 AI 分析
for r in filtered[:10]:  # 只分析前10条
    analysis = await search_knowledge(
        question=f"分析这篇笔记的观点: {r.title}",
        topic_id="..."
    )
```

---

## 🔧 高级功能

### 自定义分析脚本

创建 `scripts/my_analysis.py`:

```python
import asyncio
from getnote_client import GetNoteKnowledgeBase

async def analyze_my_notes(topic: str, topic_id: str):
    """自定义分析逻辑"""

    async with GetNoteKnowledgeBase() as kb:
        # 召回笔记
        results = await kb.recall(
            question=topic,
            topic_ids=[topic_id],
            top_k=20
        )

        # 自定义处理
        for r in results:
            # 你的分析逻辑
            pass

# 使用
asyncio.run(analyze_my_notes("机器学习", "your_topic_id"))
```

### 批量分析

```python
async def batch_analyze(topics: list, topic_id: str):
    """批量分析多个主题"""

    async with GetNoteKnowledgeBase() as kb:
        for topic in topics:
            result = await kb.search(
                question=f"分析{topic}的核心概念",
                topic_ids=[topic_id],
                deep_seek=True
            )

            print(f"=== {topic} ===")
            print(result.answers)
            print()

# 使用
topics = ["机器学习", "深度学习", "强化学习"]
await batch_analyze(topics, "your_topic_id")
```

---

## 📊 项目结构

```
getnote-knowledge-base/
├── SKILL.md                  # Skill 主文档
├── README.md                 # 本文件
├── scripts/
│   ├── getnote_client.py     # 核心 API 客户端
│   └── examples/
│       ├── basic_search.py   # 基础搜索示例
│       ├── deep_analysis.py  # 深度分析示例
│       └── batch_analysis.py # 批量分析示例
├── references/
│   └── GetNote-知识库 OpenAPI-V0.1.md  # API 参考文档
└── examples/
    └── use_cases.md          # 使用案例
```

---

## 🆘 常见问题

### Q: 如何获取知识库 ID？

**A**:
1. 打开 Get笔记应用
2. 进入知识库设置
3. 查看知识库详情中的 ID

### Q: API 调用失败怎么办？

**A**: 检查以下几点：
1. API 密钥是否正确设置
2. 知识库 ID 是否正确
3. 网络连接是否正常
4. API 配额是否用完

### Q: 如何提高搜索准确性？

**A**:
1. 使用清晰具体的问题
2. 启用深度思考模式
3. 利用追问对话
4. 结合召回和搜索

---

## 🔗 相关资源

- **Get笔记官网**: https://biji.com
- **API 文档**: `references/GetNote-知识库 OpenAPI-V0.1.md`
- **技术支持**: Get笔记官方支持团队

---

## 📝 更新日志

### v1.0.0 (2025-12-25)
- ✅ 初始版本发布
- ✅ 支持智能搜索和召回
- ✅ 支持深度思考模式
- ✅ 支持追问对话

---

**作者**: Claude Code
**许可**: MIT License
