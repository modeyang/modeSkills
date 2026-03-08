# GetNote Knowledge Base Skill - 快速开始

## 📦 安装

### 1. 安装依赖

```bash
pip install aiohttp
```

### 2. 配置环境变量

```bash
# 编辑 ~/.zshrc 或 ~/.bashrc
export GETNOTE_API_KEY="your_api_key_here"
export GETNOTE_TOPIC_ID="your_knowledge_base_id"

# 重新加载
source ~/.zshrc
```

### 3. 获取 API 密钥

1. 访问 [Get笔记官网](https://biji.com)
2. 进入设置 → 开发者选项
3. 生成 API 密钥
4. 创建知识库并获取 ID

---

## 🚀 基础使用

### 在 Claude Code 中使用

直接在对话中提问：

```
你: 搜索我的知识库，找关于"Python"的内容

AI: [自动调用 Skill，返回搜索结果]
```

### 在 Python 脚本中使用

```python
import asyncio
from getnote_client import search_knowledge

async def main():
    result = await search_knowledge(
        question="什么是机器学习？",
        topic_id="your_topic_id",
        deep_seek=True
    )

    print(result.answers)

asyncio.run(main())
```

---

## 📖 使用示例

### 示例 1: 快速搜索

```python
result = await search_knowledge(
    question="Python 中如何处理异步任务？",
    topic_id="your_topic_id"
)
print(result.answers)
```

### 示例 2: 深度分析

```python
result = await search_knowledge(
    question="分析区块链技术在金融领域的应用",
    topic_id="your_topic_id",
    deep_seek=True  # 启用深度思考
)
print(f"答案: {result.answers}")
print(f"思考: {result.deep_seek}")
```

### 示例 3: 原始召回

```python
from getnote_client import recall_knowledge

results = await recall_knowledge(
    question="人工智能",
    topic_id="your_topic_id",
    top_k=10
)

for r in results:
    print(f"{r.title}: {r.score:.4f}")
```

### 示例 4: 追问对话

```python
# 第一轮
result1 = await search_knowledge(
    question="什么是 React Hooks？",
    topic_id="..."
)

# 第二轮追问
result2 = await search_knowledge(
    question="能进一步说明 useEffect 吗？",
    topic_id="...",
    history=[
        {"role": "user", "content": "什么是 React Hooks？"},
        {"role": "assistant", "content": result1.answers}
    ]
)
```

---

## 🎯 典型场景

### 学习助手

```
你: 搜索知识库，解释什么是"闭包"

AI: [从你的笔记中找到相关内容，生成易懂的解释]
```

### 研究支持

```python
# 召回相关笔记
results = await recall_knowledge(
    question="AI 医疗应用",
    topic_id="...",
    top_k=50
)

# AI 分析总结
for r in results:
    summary = await search_knowledge(
        question=f"总结: {r.title}",
        topic_id="..."
    )
    print(f"{r.title}: {summary.answers}")
```

### 关联发现

```
你: 分析我的笔记中关于"投资"的内容有什么关联

AI: [发现并说明不同笔记之间的关联关系]
```

---

## 💡 最佳实践

### 1. 优化提问

**✅ 好的提问**:
- "什么是知识图谱？"
- "如何使用 Redis 实现分布式锁？"

**❌ 不好的提问**:
- "笔记"
- "帮我找东西"

### 2. 利用深度思考

```python
# 复杂问题启用深度思考
result = await search_knowledge(
    question="分析深度学习在NLP中的发展趋势",
    topic_id="...",
    deep_seek=True
)
```

### 3. 结合召回和搜索

```python
# 先召回
raw_results = await recall_knowledge(
    question="投资策略",
    topic_id="...",
    top_k=20
)

# 筛选高分结果
filtered = [r for r in raw_results if r.score > 0.7]

# AI 分析
for r in filtered:
    analysis = await search_knowledge(
        question=f"分析: {r.title}",
        topic_id="..."
    )
```

---

## 🧪 测试

运行示例脚本：

```bash
cd examples
python basic_search.py
```

---

## 🆘 常见问题

### Q: API 调用失败？

**A**: 检查：
1. API 密钥是否正确
2. 知识库 ID 是否正确
3. 网络连接是否正常

### Q: 如何提高搜索准确性？

**A**:
1. 使用清晰具体的问题
2. 启用深度思考模式
3. 利用追问对话

---

## 📚 更多资源

- **完整文档**: `README.md`
- **API 参考**: `references/GetNote-知识库 OpenAPI-V0.1.md`
- **示例代码**: `examples/`

---

**Skill 版本**: v1.0.0
**最后更新**: 2025-12-25
