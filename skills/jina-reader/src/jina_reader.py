#!/usr/bin/env python3
"""
jina-reader: 使用 jina.ai Reader API 获取网页内容

用法:
    python jina_reader.py <url> [--api-key KEY] [--output FILE]
    python jina_reader.py <url> --json
"""

import os
import sys
import json
import argparse
import requests
from pathlib import Path
from dotenv import load_dotenv


def load_env():
    """加载 .env 文件"""
    # 尝试多个可能的路径
    possible_paths = [
        Path(__file__).parent / ".env",
        Path(__file__).parent.parent / ".env",
        Path.cwd() / ".env",
    ]
    
    for env_path in possible_paths:
        if env_path.exists():
            load_dotenv(env_path)
            return
    
    # 如果没找到，打印警告
    print("Warning: .env file not found", file=sys.stderr)


def get_api_key(api_key: str = None) -> str:
    """获取 API Key，优先级：参数 > 环境变量"""
    if api_key:
        return api_key
    
    # 尝试从环境变量获取
    env_key = os.getenv("JINA_API_KEY")
    if env_key:
        return env_key
    
    return None


def fetch_content(url: str, api_key: str = None, timeout: int = 30) -> dict:
    """
    获取网页内容
    
    Args:
        url: 目标 URL
        api_key: jina.ai API Key
        timeout: 超时时间（秒）
    
    Returns:
        dict: 包含 title, url, content, timestamp 的字典
    """
    api_key = get_api_key(api_key)
    
    # 构建请求头
    headers = {
        "Accept": "application/json",
    }
    
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    
    # 构建 API URL
    # 支持 http:// 和 https://
    if url.startswith("https://"):
        api_url = f"https://r.jina.ai/{url}"
    else:
        api_url = f"https://r.jina.ai/http://{url.replace('http://', '')}"
    
    try:
        response = requests.get(api_url, headers=headers, timeout=timeout)
        response.raise_for_status()
        
        # 尝试解析 JSON 响应
        try:
            data = response.json()
            return {
                "success": True,
                "title": data.get("title", ""),
                "url": data.get("url", url),
                "content": data.get("data", {}).get("content", "") or data.get("content", ""),
                "markdown": data.get("markdown", ""),
                "timestamp": data.get("timestamp", ""),
            }
        except json.JSONDecodeError:
            # 如果不是 JSON，直接返回文本
            return {
                "success": True,
                "title": "",
                "url": url,
                "content": response.text,
                "markdown": response.text,
                "timestamp": "",
            }
            
    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "error": str(e),
            "url": url,
        }


def fetch_tweet(tweet_url: str, api_key: str = None) -> dict:
    """
    专门获取 Tweet/ X 内容
    
    Args:
        tweet_url: Tweet 链接，如 https://x.com/user/status/123456789
        api_key: jina.ai API Key
    
    Returns:
        dict: Tweet 内容
    """
    # 标准化 URL 格式
    if "://" not in tweet_url:
        tweet_url = f"https://{tweet_url}"
    
    return fetch_content(tweet_url, api_key)


def main():
    """命令行入口"""
    parser = argparse.ArgumentParser(
        description="jina-reader: 使用 jina.ai Reader API 获取网页内容"
    )
    parser.add_argument("url", help="目标 URL")
    parser.add_argument("--api-key", "-k", help="jina.ai API Key")
    parser.add_argument("--output", "-o", help="输出文件路径")
    parser.add_argument("--json", "-j", action="store_true", help="JSON 格式输出")
    parser.add_argument("--timeout", "-t", type=int, default=30, help="超时时间（秒）")
    
    args = parser.parse_args()
    
    # 加载环境变量
    load_env()
    
    # 获取内容
    result = fetch_content(args.url, args.api_key, args.timeout)
    
    if not result.get("success"):
        print(f"Error: {result.get('error')}", file=sys.stderr)
        sys.exit(1)
    
    # 输出
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        content = result.get("markdown") or result.get("content", "")
        
        if args.output:
            Path(args.output).write_text(content, encoding="utf-8")
            print(f"Content saved to: {args.output}")
        else:
            print(content)


if __name__ == "__main__":
    main()
