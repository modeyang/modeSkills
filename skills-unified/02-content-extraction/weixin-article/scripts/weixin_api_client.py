#!/usr/bin/env python3
"""
WeChat Official Account Article Export API Client
API Base URL: https://down.mptext.top
"""

import os
import sys
import json
from pathlib import Path
from typing import Optional, Dict, Any, List
from urllib.parse import quote
import requests


KEY_FILE = Path(os.path.expanduser("~/.claude/.weixin_api_key"))


def get_saved_key() -> Optional[str]:
    """读取保存的 API key"""
    if KEY_FILE.exists():
        return KEY_FILE.read_text().strip()
    return None


def save_key(key: str) -> None:
    """保存 API key 到本地文件"""
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(key)
    os.chmod(str(KEY_FILE), 0o600)  # 只有所有者可读写


class WeixinArticleClient:
    """Client for WeChat Official Account Article Export API"""

    BASE_URL = "https://down.mptext.top"

    def __init__(self, auth_key: str):
        """
        Initialize client with authentication key.

        Args:
            auth_key: API key obtained from https://down.mptext.top/dashboard
                     Can be transmitted via X-Auth-Key header or auth-key cookie
        """
        self.auth_key = auth_key
        self.session = requests.Session()
        self.session.headers.update({"X-Auth-Key": auth_key})

    def search_account_by_keyword(
        self, keyword: str, begin: int = 0, size: int = 5
    ) -> Dict[str, Any]:
        """
        Search WeChat Official Accounts by keyword.

        API: GET /api/public/v1/account

        Args:
            keyword: Search keyword (account name)
            begin: Start index (default: 0, must be >= 0)
            size: Number of results (default: 5, max: 20)

        Returns:
            API response with account list
        """
        url = f"{self.BASE_URL}/api/public/v1/account"
        params = {"keyword": keyword, "begin": begin, "size": min(size, 20)}
        response = self.session.get(url, params=params)
        response.raise_for_status()
        return response.json()

    def search_account_by_url(self, url: str) -> Dict[str, Any]:
        """
        Search WeChat Official Account by article URL.

        API: GET /api/public/v1/accountbyurl

        Args:
            url: Article URL

        Returns:
            API response with account info
        """
        api_url = f"{self.BASE_URL}/api/public/v1/accountbyurl"
        params = {"url": url}
        response = self.session.get(api_url, params=params)
        response.raise_for_status()
        return response.json()

    def get_article_list(
        self, fakeid: str, begin: int = 0, size: int = 5
    ) -> Dict[str, Any]:
        """
        Get historical article list from a WeChat Official Account.

        API: GET /api/public/v1/article

        Args:
            fakeid: WeChat Official Account ID
            begin: Start index (default: 0, must be >= 0)
            size: Number of messages (default: 5, max: 20)
                  Note: One message may contain multiple articles

        Returns:
            API response with article list
        """
        url = f"{self.BASE_URL}/api/public/v1/article"
        params = {"fakeid": fakeid, "begin": begin, "size": min(size, 20)}
        response = self.session.get(url, params=params)
        response.raise_for_status()
        return response.json()

    def download_article(
        self, url: str, format: str = "markdown"
    ) -> str:
        """
        Download article content in specified format.

        API: GET /api/public/v1/download
        Note: This endpoint does NOT require API key

        Args:
            url: Article URL (will be URL-encoded)
            format: Output format - "html", "markdown", or "text" (default: "markdown")

        Returns:
            Article content as string in specified format
        """
        api_url = f"{self.BASE_URL}/api/public/v1/download"
        params = {"url": url, "format": format}
        # Use requests without auth header for this endpoint
        response = requests.get(api_url, params=params)
        response.raise_for_status()
        return response.text

    def get_author_info(self, fakeid: str) -> Dict[str, Any]:
        """
        Get WeChat Official Account owner information.

        API: GET /api/public/beta/authorinfo
        Note: This endpoint does NOT require API key

        Args:
            fakeid: WeChat Official Account ID

        Returns:
            API response with author information
        """
        url = f"{self.BASE_URL}/api/public/beta/authorinfo"
        params = {"fakeid": fakeid}
        # Use requests without auth header for this endpoint
        response = requests.get(url, params=params)
        response.raise_for_status()
        return response.json()

    def get_biz_info(self, fakeid: str, key: Optional[str] = None) -> Dict[str, Any]:
        """
        Get WeChat Official Account business entity information.

        API: GET /api/public/beta/aboutbiz
        Note: This endpoint does NOT require API key

        Args:
            fakeid: WeChat Official Account ID
            key: Optional x-wechat-key parameter from WeChat packet capture

        Returns:
            API response with business entity information
        """
        url = f"{self.BASE_URL}/api/public/beta/aboutbiz"
        params = {"fakeid": fakeid}
        if key:
            params["key"] = key
        # Use requests without auth header for this endpoint
        response = requests.get(url, params=params)
        response.raise_for_status()
        return response.json()


# CLI interface for direct execution
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python weixin_api_client.py <auth_key> <command> [args...]")
        print("\nCommands:")
        print("  search <keyword>           - Search accounts by keyword")
        print("  search_url <url>           - Search account by article URL")
        print("  articles <fakeid>          - Get article list from account")
        print("  download <url> [format]    - Download article (format: html/markdown/text)")
        print("  author <fakeid>            - Get author information")
        print("  biz <fakeid> [key]         - Get business entity information")
        sys.exit(1)

    auth_key = sys.argv[1]
    command = sys.argv[2] if len(sys.argv) > 2 else None

    client = WeixinArticleClient(auth_key)

    if command == "search" and len(sys.argv) > 3:
        result = client.search_account_by_keyword(sys.argv[3])
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif command == "search_url" and len(sys.argv) > 3:
        result = client.search_account_by_url(sys.argv[3])
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif command == "articles" and len(sys.argv) > 3:
        result = client.get_article_list(sys.argv[3])
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif command == "download" and len(sys.argv) > 3:
        format = sys.argv[4] if len(sys.argv) > 4 else "markdown"
        content = client.download_article(sys.argv[3], format)
        print(content)

    elif command == "author" and len(sys.argv) > 3:
        result = client.get_author_info(sys.argv[3])
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif command == "biz" and len(sys.argv) > 3:
        key = sys.argv[4] if len(sys.argv) > 4 else None
        result = client.get_biz_info(sys.argv[3], key)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    else:
        print(f"Unknown or incomplete command: {command}")
        sys.exit(1)
