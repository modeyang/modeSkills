#!/usr/bin/env python3
"""
基础搜索示例
演示如何使用 GetNote Knowledge Base Skill 进行基本的搜索操作
"""

import asyncio
import sys
import os

# 添加 scripts 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../scripts'))

from getnote_client import search_knowledge, recall_knowledge


async def simple_search_example():
    """示例 1: 简单的 AI 搜索"""
    print("=" * 60)
    print("示例 1: 简单的 AI 搜索")
    print("=" * 60)

    result = await search_knowledge(
        question="什么是 Python？",
        topic_id="your_topic_id",
        deep_seek=False  # 简单问题不需要深度思考
    )

    print(f"\n问题: 什么是 Python？")
    print(f"\n答案:\n{result.answers}")
    print(f"\n处理时间: {result.process_time}ms")


async def deep_thinking_example():
    """示例 2: 启用深度思考的复杂搜索"""
    print("\n" + "=" * 60)
    print("示例 2: 深度思考搜索")
    print("=" * 60)

    result = await search_knowledge(
        question="分析一下人工智能在教育领域的应用前景",
        topic_id="your_topic_id",
        deep_seek=True  # 复杂问题启用深度思考
    )

    print(f"\n问题: 分析一下人工智能在教育领域的应用前景")
    print(f"\nAI 答案:\n{result.answers}")
    print(f"\n深度思考过程:\n{result.deep_seek}")


async def recall_example():
    """示例 3: 原始召回"""
    print("\n" + "=" * 60)
    print("示例 3: 原始召回")
    print("=" * 60)

    results = await recall_knowledge(
        question="机器学习算法",
        topic_id="your_topic_id",
        top_k=5
    )

    print(f"\n召回 '机器学习算法' 相关内容 (Top 5):\n")

    for i, r in enumerate(results, 1):
        print(f"{i}. {r.title}")
        print(f"   类型: {r.type} | 相似度: {r.score:.4f}")
        print(f"   内容预览: {r.content[:80]}...")
        print()


async def follow_up_example():
    """示例 4: 追问对话"""
    print("\n" + "=" * 60)
    print("示例 4: 追问对话")
    print("=" * 60)

    # 第一轮
    result1 = await search_knowledge(
        question="什么是 React？",
        topic_id="your_topic_id"
    )

    print(f"\n第一轮问题: 什么是 React？")
    print(f"回答: {result1.answers[:200]}...")

    # 第二轮追问
    result2 = await search_knowledge(
        question="React 和 Vue 有什么区别？",
        topic_id="your_topic_id",
        history=[
            {"role": "user", "content": "什么是 React？"},
            {"role": "assistant", "content": result1.answers}
        ]
    )

    print(f"\n第二轮问题: React 和 Vue 有什么区别？")
    print(f"回答: {result2.answers[:200]}...")


async def combined_example():
    """示例 5: 结合召回和搜索"""
    print("\n" + "=" * 60)
    print("示例 5: 结合召回和搜索")
    print("=" * 60)

    # 先召回获取原始数据
    raw_results = await recall_knowledge(
        question="投资策略",
        topic_id="your_topic_id",
        top_k=10
    )

    print(f"\n召回结果 (Top 10):\n")

    # 筛选高分结果
    high_score = [r for r in raw_results if r.score > 0.5]

    for r in high_score[:3]:  # 只分析前3条
        # AI 分析
        analysis = await search_knowledge(
            question=f"这篇笔记 '{r.title}' 的核心观点是什么？",
            topic_id="your_topic_id",
            deep_seek=True
        )

        print(f"📄 {r.title}")
        print(f"📊 相似度: {r.score:.4f}")
        print(f"💡 核心观点: {analysis.answers[:150]}...")
        print()


async def main():
    """运行所有示例"""
    # 检查环境变量
    if not os.getenv("GETNOTE_API_KEY"):
        print("❌ 请设置 GETNOTE_API_KEY 环境变量")
        print("   获取方式: 访问 https://biji.com 申请 API 密钥")
        return

    topic_id = os.getenv("GETNOTE_TOPIC_ID", "your_topic_id")

    if topic_id == "your_topic_id":
        print("⚠️  请设置 GETNOTE_TOPIC_ID 环境变量")
        print("   使用示例: export GETNOTE_TOPIC_ID='your_actual_topic_id'")
        return

    try:
        # 运行示例
        await simple_search_example()
        await deep_thinking_example()
        await recall_example()
        await follow_up_example()
        await combined_example()

        print("\n" + "=" * 60)
        print("✅ 所有示例运行完成！")
        print("=" * 60)

    except Exception as e:
        print(f"\n❌ 错误: {e}")
        print("\n请检查:")
        print("1. API 密钥是否正确")
        print("2. 知识库 ID 是否正确")
        print("3. 网络连接是否正常")


if __name__ == "__main__":
    asyncio.run(main())
