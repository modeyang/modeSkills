#!/usr/bin/env python3
"""
Compatibility wrapper for the legacy Python API client.
"""

from __future__ import annotations

import sys

try:
    from .client import ApiError, WeixinArticleClient, get_saved_key, print_json, save_key
except ImportError:
    from client import ApiError, WeixinArticleClient, get_saved_key, print_json, save_key


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python weixin_api_client.py <auth_key> <command> [args...]")
        print("\nCommands:")
        print("  search <keyword>           - Search accounts by keyword")
        print("  search_url <url>           - Search account by article URL")
        print("  articles <fakeid>          - Get article list from account")
        print("  download <url> [format]    - Download article (format: html/markdown/text)")
        print("  author <fakeid>            - Get author information")
        print("  biz <fakeid> [key]         - Get business entity information")
        return 1

    auth_key = sys.argv[1]
    command = sys.argv[2] if len(sys.argv) > 2 else None
    client = WeixinArticleClient(auth_key)

    try:
        if command == "search" and len(sys.argv) > 3:
            print_json(client.search_account_by_keyword(sys.argv[3]))
        elif command == "search_url" and len(sys.argv) > 3:
            print_json(client.search_account_by_url(sys.argv[3]))
        elif command == "articles" and len(sys.argv) > 3:
            print_json(client.get_article_list(sys.argv[3]))
        elif command == "download" and len(sys.argv) > 3:
            format = sys.argv[4] if len(sys.argv) > 4 else "markdown"
            print(client.download_article(sys.argv[3], format))
        elif command == "author" and len(sys.argv) > 3:
            print_json(client.get_author_info(sys.argv[3]))
        elif command == "biz" and len(sys.argv) > 3:
            key = sys.argv[4] if len(sys.argv) > 4 else None
            print_json(client.get_biz_info(sys.argv[3], key))
        else:
            print(f"Unknown or incomplete command: {command}")
            return 1
    except ApiError as error:
        print(f"❌ {error.message}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
