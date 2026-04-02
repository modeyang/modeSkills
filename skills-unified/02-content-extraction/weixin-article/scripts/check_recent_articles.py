#!/usr/bin/env python3
"""
Check recent articles for a WeChat official account.
"""

from __future__ import annotations

import os
from datetime import datetime

try:
    from .client import WeixinArticleClient
    from .service import list_articles, search_account
except ImportError:
    from client import WeixinArticleClient
    from service import list_articles, search_account


DEFAULT_ACCOUNT_KEYWORD = os.environ.get("WEIXIN_ACCOUNT_KEYWORD", "京北月光")


def main() -> None:
    print("=" * 60)
    print(f"检查公众号最近文章: {DEFAULT_ACCOUNT_KEYWORD}")
    print("=" * 60)

    try:
        client = WeixinArticleClient()
        account_result = search_account(client, DEFAULT_ACCOUNT_KEYWORD, size=5)
    except Exception as error:
        print(f"错误: {error}")
        return

    accounts = account_result.get("accounts", [])
    if not accounts:
        print("未找到公众号")
        return

    account = accounts[0]
    fakeid = account.get("fakeid")
    print(f"\n找到公众号: {account.get('nickname') or 'Unknown'}")

    if not fakeid:
        print("错误: 未获取到 fakeid")
        return

    try:
        articles_result = list_articles(client, fakeid, size=20)
    except Exception as error:
        print(f"获取文章列表失败: {error}")
        return

    print("\n最近发布的文章:")
    print("-" * 80)

    for article in articles_result.get("articles", []):
        title = article.get("title", "Unknown")
        publish_time = article.get("publish_time_str")
        create_time = article.get("create_time")

        if publish_time:
            print(f"[{publish_time}] {title}")
        elif create_time:
            dt = datetime.fromtimestamp(create_time)
            print(f"[{dt:%Y-%m-%d %H:%M:%S}] {title}")
        else:
            print(f"[未知日期] {title}")

    print("-" * 80)


if __name__ == "__main__":
    main()
