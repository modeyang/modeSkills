#!/usr/bin/env python3
"""
Subcommand CLI for the integrated Weixin article workflow.
"""

from __future__ import annotations

import argparse
from typing import Any

try:
    from .client import WeixinArticleClient, format_api_error
    from .output import print_json
    from .service import (
        author_info,
        biz_info,
        download_article,
        list_articles,
        monitor_articles,
        search_account,
        search_account_by_url,
    )
except ImportError:
    from client import WeixinArticleClient, format_api_error
    from output import print_json
    from service import (
        author_info,
        biz_info,
        download_article,
        list_articles,
        monitor_articles,
        search_account,
        search_account_by_url,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Weixin article export CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_parser = subparsers.add_parser("search-account", help="Search official accounts by keyword")
    search_parser.add_argument("keyword")
    search_parser.add_argument("--begin", type=int, default=0)
    search_parser.add_argument("--size", type=int, default=5)
    search_parser.add_argument("--json", action="store_true")

    search_url_parser = subparsers.add_parser("search-account-by-url", help="Reverse lookup account by article URL")
    search_url_parser.add_argument("article_url")
    search_url_parser.add_argument("--json", action="store_true")

    list_parser = subparsers.add_parser("list-articles", help="List account articles")
    list_parser.add_argument("fakeid")
    list_parser.add_argument("--begin", type=int, default=0)
    list_parser.add_argument("--size", type=int, default=5)
    list_parser.add_argument("--json", action="store_true")

    download_parser = subparsers.add_parser("download", help="Download a single article")
    download_parser.add_argument("article_url")
    download_parser.add_argument("--format", choices=["html", "markdown", "text", "json"], default="markdown")
    download_parser.add_argument("--output")
    download_parser.add_argument("--json", action="store_true")

    author_parser = subparsers.add_parser("author-info", help="Get author information")
    author_parser.add_argument("fakeid")
    author_parser.add_argument("--json", action="store_true")

    biz_parser = subparsers.add_parser("biz-info", help="Get business information")
    biz_parser.add_argument("fakeid")
    biz_parser.add_argument("--key")
    biz_parser.add_argument("--json", action="store_true")

    monitor_parser = subparsers.add_parser("monitor", help="Monitor new articles for a fakeid")
    monitor_parser.add_argument("fakeid")
    monitor_parser.add_argument("--limit", type=int, default=20)
    monitor_parser.add_argument("--state-dir")
    monitor_parser.add_argument("--summary-file")
    monitor_parser.add_argument("--json", action="store_true")

    return parser


def _print_accounts(result: dict[str, Any]) -> None:
    print(f"✅ Found {result['total']} account(s) for: {result.get('query') or result.get('article_url')}")
    for account in result["accounts"]:
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"Name: {account.get('nickname') or 'N/A'}")
        print(f"Alias: {account.get('alias') or 'N/A'}")
        print(f"FakeID: {account.get('fakeid') or 'N/A'}")
        print(f"Type: {account.get('service_type') if account.get('service_type') is not None else 'N/A'}")
        print(f"Verify: {account.get('verify_status') if account.get('verify_status') is not None else 'N/A'}")
        print(f"Signature: {account.get('signature') or 'N/A'}")


def _print_articles(result: dict[str, Any]) -> None:
    print(f"✅ Found {result['total']} article(s) for: {result['fakeid']}")
    for article in result["articles"]:
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"Title: {article.get('title') or 'N/A'}")
        print(f"Author: {article.get('author_name') or 'N/A'}")
        print(f"Link: {article.get('link') or 'N/A'}")
        print(f"AID: {article.get('aid') or 'N/A'}")
        print(f"Publish: {article.get('publish_time_str') or 'N/A'}")
        print(f"Digest: {article.get('digest') or 'N/A'}")


def _print_author(result: dict[str, Any]) -> None:
    print("✅ Author info")
    print(f"FakeID: {result['fakeid']}")
    print(f"Identity Name: {result.get('identity_name') or 'N/A'}")
    print(f"Verify Status: {result.get('is_verify') if result.get('is_verify') is not None else 'N/A'}")
    print(
        f"Original Articles: "
        f"{result.get('original_article_count') if result.get('original_article_count') is not None else 'N/A'}"
    )


def _print_biz(result: dict[str, Any]) -> None:
    print("✅ Business info")
    print(f"FakeID: {result['fakeid']}")
    print(f"Introduction: {result.get('intro') or 'N/A'}")
    print(f"WeChat ID: {result.get('wechat') or 'N/A'}")
    print(f"Type: {result.get('type') or 'N/A'}")
    print(f"Organization: {result.get('org') or 'N/A'}")
    ip_wording = result.get("ip_wording") or {}
    if ip_wording:
        print(
            "IP Location: "
            f"{ip_wording.get('countryName', '')} "
            f"{ip_wording.get('provinceName', '')} "
            f"{ip_wording.get('cityName', '')}".strip()
        )
    print(f"Authorized Services: {len(result.get('auth_3rd_list', []))}")


def _print_monitor(result: dict[str, Any]) -> None:
    print(f"✅ Monitor checked {result['fakeid']}")
    print(f"New Articles: {result['new_count']}")
    print(f"State File: {result['state_file']}")
    if result.get("summary_file"):
        print(f"Summary File: {result['summary_file']}")
    for article in result["new_articles"]:
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"Title: {article.get('title') or 'N/A'}")
        print(f"Time: {article.get('publish_time_str') or 'N/A'}")
        print(f"Link: {article.get('link') or 'N/A'}")


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    client = WeixinArticleClient()

    try:
        if args.command == "search-account":
            result = search_account(client, args.keyword, begin=args.begin, size=args.size)
            if args.json:
                print_json(result)
            else:
                _print_accounts(result)

        elif args.command == "search-account-by-url":
            result = search_account_by_url(client, args.article_url)
            if args.json:
                print_json(result)
            else:
                _print_accounts(result)

        elif args.command == "list-articles":
            result = list_articles(client, args.fakeid, begin=args.begin, size=args.size)
            if args.json:
                print_json(result)
            else:
                _print_articles(result)

        elif args.command == "download":
            result = download_article(client, args.article_url, format=args.format, output=args.output)
            if args.json:
                print_json(result)
            else:
                print("✅ Article downloaded")
                print(f"Format: {result['format']}")
                print(f"Output: {result['output_path']}")
                print(f"Size: {result['size']} bytes")

        elif args.command == "author-info":
            result = author_info(client, args.fakeid)
            if args.json:
                print_json(result)
            else:
                _print_author(result)

        elif args.command == "biz-info":
            result = biz_info(client, args.fakeid, key=args.key)
            if args.json:
                print_json(result)
            else:
                _print_biz(result)

        elif args.command == "monitor":
            result = monitor_articles(
                client,
                args.fakeid,
                limit=args.limit,
                state_dir=args.state_dir,
                summary_file=args.summary_file,
            )
            if args.json:
                print_json(result)
            else:
                _print_monitor(result)

        return 0
    except Exception as error:
        payload = format_api_error(error)
        if getattr(args, "json", False):
            print_json(payload)
        else:
            print(f"❌ {payload['error']}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
