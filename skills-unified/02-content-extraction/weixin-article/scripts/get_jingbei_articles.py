#!/usr/bin/env python3
"""
Fetch articles from a target WeChat official account and save them locally.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

try:
    from .client import WeixinArticleClient
    from .output import sanitize_filename
    from .service import download_article, list_articles, search_account
except ImportError:
    from client import WeixinArticleClient
    from output import sanitize_filename
    from service import download_article, list_articles, search_account


OUTPUT_DIR = Path(
    os.environ.get(
        "WEIXIN_ARTICLE_OUTPUT_DIR",
        str(Path.cwd() / "output" / "jingbei_articles"),
    )
)
TARGET_DATE = os.environ.get("WEIXIN_TARGET_DATE", "2026-01-25")
ACCOUNT_KEYWORD = os.environ.get("WEIXIN_ACCOUNT_KEYWORD", "京北月光")


def main() -> None:
    print("=" * 60)
    print("公众号文章获取脚本")
    print("=" * 60)

    try:
        client = WeixinArticleClient()
        account_result = search_account(client, ACCOUNT_KEYWORD, size=5)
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

    print(f"目标日期: {TARGET_DATE}")
    target_articles = []

    for article in articles_result.get("articles", []):
        publish_time = article.get("publish_time_str")
        create_time = article.get("create_time")

        if publish_time:
            publish_date = publish_time[:10]
        elif create_time:
            publish_date = datetime.fromtimestamp(create_time).strftime("%Y-%m-%d")
        else:
            publish_date = ""

        if publish_date == TARGET_DATE:
            target_articles.append(article)

    print(f"找到 {len(target_articles)} 篇{TARGET_DATE}发布的文章")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for index, article in enumerate(target_articles, 1):
        title = article.get("title", f"article_{index}")
        url = article.get("link")
        if not url:
            print(f"\n[{index}/{len(target_articles)}] 跳过无链接文章: {title}")
            continue

        print(f"\n[{index}/{len(target_articles)}] 正在下载: {title}")

        try:
            output_path = OUTPUT_DIR / f"{sanitize_filename(title)}.md"
            result = download_article(client, url, format="markdown", output=str(output_path))
            print(f"已保存: {result['output_path']}")
        except Exception as error:
            print(f"下载失败: {error}")

    print("\n" + "=" * 60)
    print("下载完成!")
    print(f"文章保存在: {OUTPUT_DIR}")
    print("=" * 60)


if __name__ == "__main__":
    main()
