#!/usr/bin/env python3
"""Validate a Xiaoyuzhou episode URL and print its episode ID."""

import re
import sys
from urllib.parse import urlparse


def episode_id(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
        "xiaoyuzhoufm.com",
        "www.xiaoyuzhoufm.com",
    }:
        raise ValueError("expected an HTTP(S) xiaoyuzhoufm.com episode URL")
    match = re.fullmatch(r"/episode/([A-Za-z0-9_-]+)/*", parsed.path)
    if not match:
        raise ValueError("URL path must be /episode/<episode-id>")
    return match.group(1)


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 fetch_xiaoyuzhou.py <episode-url>", file=sys.stderr)
        return 2
    try:
        identifier = episode_id(sys.argv[1])
    except ValueError as exc:
        print(f"Error: invalid episode URL: {exc}", file=sys.stderr)
        return 2
    print(identifier)
    return 0


if __name__ == "__main__":
    sys.exit(main())
