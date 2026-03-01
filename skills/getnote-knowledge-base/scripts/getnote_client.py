#!/usr/bin/env python3
"""
Get笔记知识库 API 客户端
支持 AI 智能搜索和知识库召回
"""

import os
import json
import asyncio
from typing import Optional, List, Dict, Any, AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
import aiohttp

def load_env(env_path: Optional[str] = None):
    """加载 .env 文件"""
    if not env_path:
        # 默认寻找脚本所在目录或其父目录的 .env
        search_paths = [
            Path.cwd() / ".env",
            Path(__file__).parent / ".env",
            Path(__file__).parent.parent / ".env"
        ]
        for p in search_paths:
            if p.exists():
                env_path = str(p)
                break

    if env_path and os.path.exists(env_path):
        with open(env_path, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    key, value = line.split("=", 1)
                    os.environ[key.strip()] = value.strip().strip('"').strip("'")


@dataclass
class SearchConfig:
    """搜索配置"""
    api_key: str
    base_url: str = "https://open-api.biji.com/getnote/openapi/"
    timeout: int = 120
    enable_stream: bool = False


@dataclass
class RecallResult:
    """召回结果"""
    id: str
    title: str
    content: str
    score: float
    type: str  # FILE, NOTE, BLOGGER
    recall_source: str  # embedding, keyword


@dataclass
class SearchResponse:
    """搜索响应"""
    answers: str
    deep_seek: str
    references: List[Dict[str, Any]]
    process_time: int
    thinking_time: Optional[int] = None


class GetNoteKnowledgeBase:
    """Get笔记知识库客户端"""

    def __init__(self, config: Optional[SearchConfig] = None):
        self.config = config or self._default_config()
        self.session: Optional[aiohttp.ClientSession] = None

    def _default_config(self) -> SearchConfig:
        """从环境变量加载默认配置"""
        load_env()
        api_key = os.getenv("GETNOTE_API_KEY")
        if not api_key:
            raise ValueError(
                "请设置 GETNOTE_API_KEY 环境变量或在 .env 文件中配置\n"
                "获取方式: 访问 https://biji.com 申请 API 密钥"
            )
        return SearchConfig(api_key=api_key)

    async def __aenter__(self):
        """异步上下文管理器入口"""
        self.session = aiohttp.ClientSession(
            base_url=self.config.base_url,
            timeout=aiohttp.ClientTimeout(total=self.config.timeout),
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json"
            }
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """异步上下文管理器出口"""
        if self.session:
            await self.session.close()

    async def search(
        self,
        question: str,
        topic_ids: List[str],
        deep_seek: bool = True,
        refs: bool = True,
        history: Optional[List[Dict[str, str]]] = None
    ) -> SearchResponse:
        """
        AI智能搜索（经过AI处理）

        Args:
            question: 搜索问题
            topic_ids: 知识库ID列表（当前只支持1个）
            deep_seek: 是否启用深度思考
            refs: 是否需要引用数据
            history: 搜索历史记录（用于追问）

        Returns:
            SearchResponse: 包含AI答案、思考过程和引用
        """
        if not self.session:
            raise RuntimeError("请使用 async with 语句初始化客户端")

        # 构建请求参数
        payload = {
            "question": question,
            "topic_ids": topic_ids[:1],  # 当前只支持1个知识库
            "deep_seek": deep_seek,
            "refs": refs
        }

        if history:
            payload["history"] = history

        # 发送请求
        async with self.session.post("knowledge/search", json=payload) as resp:
            data = await resp.json(content_type=None)

        # 解析响应
        if data.get("h", {}).get("c") != 0:
            error_msg = data.get("h", {}).get("e", "未知错误")
            raise Exception(f"API错误: {error_msg}")

        content = data.get("c", {})

        return SearchResponse(
            answers=content.get("answers", ""),
            deep_seek=content.get("deep_seek", ""),
            references=self._parse_references(content.get("refs", "")),
            process_time=data.get("h", {}).get("t", 0),
            thinking_time=None
        )

    async def search_stream(
        self,
        question: str,
        topic_ids: List[str],
        deep_seek: bool = True,
        refs: bool = True,
        history: Optional[List[Dict[str, str]]] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        AI智能搜索（流式返回）

        Args:
            question: 搜索问题
            topic_ids: 知识库ID列表
            deep_seek: 是否启用深度思考
            refs: 是否需要引用数据
            history: 搜索历史记录

        Yields:
            Dict: 流式响应数据，包含 msg_type 和对应内容
        """
        if not self.session:
            raise RuntimeError("请使用 async with 语句初始化客户端")

        payload = {
            "question": question,
            "topic_ids": topic_ids[:1],
            "deep_seek": deep_seek,
            "refs": refs
        }

        if history:
            payload["history"] = history

        async with self.session.post("knowledge/search/stream", json=payload) as resp:
            async for line in resp.content:
                line = line.decode('utf-8').strip()
                if line.startswith('data: '):
                    try:
                        data = json.loads(line[6:])
                        yield data
                    except json.JSONDecodeError:
                        continue

    async def recall(
        self,
        question: str,
        topic_ids: List[str],
        top_k: int = 10,
        intent_rewrite: bool = False,
        select_matrix: bool = False,
        history: Optional[List[Dict[str, str]]] = None
    ) -> List[RecallResult]:
        """
        知识库召回（未经AI处理）

        Args:
            question: 搜索问题
            topic_ids: 知识库ID列表
            top_k: 返回相似度最高的N个结果
            intent_rewrite: 问题意图重写
            select_matrix: 对结果进行重选
            history: 搜索历史记录

        Returns:
            List[RecallResult]: 召回结果列表
        """
        if not self.session:
            raise RuntimeError("请使用 async with 语句初始化客户端")

        payload = {
            "question": question,
            "topic_ids": topic_ids[:1],
            "top_k": top_k,
            "intent_rewrite": intent_rewrite,
            "select_matrix": select_matrix
        }

        if history:
            payload["history"] = history

        async with self.session.post("knowledge/search/recall", json=payload) as resp:
            data = await resp.json(content_type=None)

        if data.get("h", {}).get("c") != 0:
            error_msg = data.get("h", {}).get("e", "未知错误")
            raise Exception(f"API错误: {error_msg}")

        results = []
        for item in data.get("c", {}).get("data", []):
            results.append(RecallResult(
                id=item.get("id", ""),
                title=item.get("title", ""),
                content=item.get("content", ""),
                score=item.get("score", 0.0),
                type=item.get("type", ""),
                recall_source=item.get("recall_source", "")
            ))

        return results

    def _parse_references(self, refs_data: str) -> List[Dict[str, Any]]:
        """解析引用数据"""
        if not refs_data:
            return []

        try:
            data = json.loads(refs_data)
            return data.get("ref_list", [])
        except json.JSONDecodeError:
            return []


# 便捷函数
async def search_knowledge(
    question: str,
    topic_id: str,
    api_key: Optional[str] = None,
    deep_seek: bool = True
) -> SearchResponse:
    """
    快速搜索知识库

    Example:
        result = await search_knowledge(
            question="什么是黑洞？",
            topic_id="lJ6BmJGQ",
            deep_seek=True
        )
        print(result.answers)
    """
    if api_key:
        os.environ["GETNOTE_API_KEY"] = api_key

    config = SearchConfig(api_key=api_key or os.getenv("GETNOTE_API_KEY"))

    async with GetNoteKnowledgeBase(config) as kb:
        return await kb.search(
            question=question,
            topic_ids=[topic_id],
            deep_seek=deep_seek
        )


async def recall_knowledge(
    question: str,
    topic_id: str,
    top_k: int = 10,
    api_key: Optional[str] = None
) -> List[RecallResult]:
    """
    快速召回知识库

    Example:
        results = await recall_knowledge(
            question="关税",
            topic_id="DMJaGYbL",
            top_k=5
        )
        for r in results:
            print(f"{r.title}: {r.score}")
    """
    if api_key:
        os.environ["GETNOTE_API_KEY"] = api_key

    config = SearchConfig(api_key=api_key or os.getenv("GETNOTE_API_KEY"))

    async with GetNoteKnowledgeBase(config) as kb:
        return await kb.recall(
            question=question,
            topic_ids=[topic_id],
            top_k=top_k
        )


if __name__ == "__main__":
    # 测试代码
    import sys

    async def main():
        # 尝试加载 .env
        load_env()

        # 检查参数：GETNOTE_TOPIC_ID, GETNOTE_API_KEY
        # 允许从命令行覆盖：python script.py [TOPIC_ID] [API_KEY]
        topic_id = sys.argv[1] if len(sys.argv) > 1 else os.getenv("GETNOTE_TOPIC_ID", "your_topic_id")
        api_key = sys.argv[2] if len(sys.argv) > 2 else os.getenv("GETNOTE_API_KEY")

        if api_key:
            os.environ["GETNOTE_API_KEY"] = api_key

        if not os.getenv("GETNOTE_API_KEY"):
            print("❌ 请设置 GETNOTE_API_KEY 环境变量或 .env 文件")
            print("   获取方式: 访问 https://biji.com 申请 API 密钥")
            sys.exit(1)

        async with GetNoteKnowledgeBase() as kb:
            # 测试召回
            print(f"🔍 使用 Topic ID: {topic_id} 测试召回接口...")
            results = await kb.recall(
                question="知识库中有什么内容？",
                topic_ids=[topic_id],
                top_k=3
            )

            for i, r in enumerate(results, 1):
                print(f"\n{i}. {r.title}")
                print(f"   类型: {r.type} | 相似度: {r.score:.4f}")
                print(f"   内容: {r.content[:100]}...")

    asyncio.run(main())
