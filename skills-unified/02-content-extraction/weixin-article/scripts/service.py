#!/usr/bin/env python3
"""
Business logic for the integrated Weixin article CLI.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

try:
    from .client import ApiError, WeixinArticleClient
    from .output import resolve_download_path, write_json_file, write_text_file
    from .state import load_state, save_state
except ImportError:
    from client import ApiError, WeixinArticleClient
    from output import resolve_download_path, write_json_file, write_text_file
    from state import load_state, save_state


def _normalize_account(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "nickname": record.get("nickname") or record.get("nick_name"),
        "alias": record.get("alias"),
        "fakeid": record.get("fakeid"),
        "service_type": record.get("service_type"),
        "verify_status": record.get("verify_status"),
        "signature": record.get("signature"),
    }


def _normalize_article(record: dict[str, Any]) -> dict[str, Any]:
    create_time = record.get("create_time")
    publish_time = record.get("publish_time")
    if create_time:
        publish_time_str = datetime.fromtimestamp(create_time).strftime("%Y-%m-%d %H:%M:%S")
    elif isinstance(publish_time, str) and publish_time:
        publish_time_str = publish_time
    else:
        publish_time_str = None

    return {
        "aid": record.get("aid"),
        "title": record.get("title"),
        "author_name": record.get("author_name") or record.get("author"),
        "link": record.get("link") or record.get("content_url"),
        "digest": record.get("digest"),
        "create_time": create_time,
        "publish_time": publish_time,
        "publish_time_str": publish_time_str,
        "appmsgid": record.get("appmsgid"),
        "itemidx": record.get("itemidx"),
        "cover": record.get("cover") or record.get("cover_img"),
    }


def _iter_legacy_articles(payload: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for item in payload.get("list", []):
        for article in item.get("app_msg_ext_info", []):
            results.append(article)
            results.extend(article.get("multi_app_msg_item_list", []))
    return results


def _extract_account_name_from_markdown(content: str) -> str | None:
    patterns = [
        r"原创\s+([^\n]+?)\s+\[([^\]]+)\]\(javascript",
        r"\n\*\*「\*\*([^」]+)」微信公众号",
    ]
    for pattern in patterns:
        match = re.search(pattern, content)
        if not match:
            continue

        groups = [value.strip() for value in match.groups() if value and value.strip()]
        if not groups:
            continue

        # Prefer the most specific final capture when available.
        candidate = groups[-1]
        if candidate:
            return candidate

    return None


def search_account(
    client: WeixinArticleClient,
    keyword: str,
    *,
    begin: int = 0,
    size: int = 5,
) -> dict[str, Any]:
    payload = client.search_account_by_keyword(keyword, begin=begin, size=size)
    accounts = [_normalize_account(item) for item in payload.get("list", [])]
    return {
        "status": "ok",
        "query": keyword,
        "total": payload.get("total", len(accounts)),
        "accounts": accounts,
        "raw": payload,
    }


def search_account_by_url(client: WeixinArticleClient, article_url: str) -> dict[str, Any]:
    try:
        payload = client.search_account_by_url(article_url)
        accounts = [_normalize_account(item) for item in payload.get("list", [])]
        return {
            "status": "ok",
            "article_url": article_url,
            "total": payload.get("total", len(accounts)),
            "accounts": accounts,
            "raw": payload,
            "fallback_used": False,
        }
    except ApiError as error:
        content = client.download_article(article_url, "markdown")
        account_name = _extract_account_name_from_markdown(content)
        accounts: list[dict[str, Any]] = []

        if account_name:
            try:
                search_result = search_account(client, account_name, size=5)
                exact_matches = [
                    account for account in search_result["accounts"] if account.get("nickname") == account_name
                ]
                accounts = exact_matches or search_result["accounts"][:1]
            except Exception:
                accounts = []

            if not accounts:
                accounts = [
                    {
                        "nickname": account_name,
                        "alias": None,
                        "fakeid": None,
                        "service_type": None,
                        "verify_status": None,
                        "signature": None,
                    }
                ]

        if not accounts:
            raise error

        return {
            "status": "ok",
            "article_url": article_url,
            "total": len(accounts),
            "accounts": accounts,
            "raw": {"fallback_error": error.payload},
            "fallback_used": True,
            "fallback_source": "download_markdown",
        }


def list_articles(
    client: WeixinArticleClient,
    fakeid: str,
    *,
    begin: int = 0,
    size: int = 5,
) -> dict[str, Any]:
    payload = client.get_article_list(fakeid, begin=begin, size=size)
    raw_articles = payload.get("articles") or _iter_legacy_articles(payload)
    articles = [_normalize_article(item) for item in raw_articles]
    return {
        "status": "ok",
        "fakeid": fakeid,
        "total": len(articles),
        "articles": articles,
        "raw": payload,
    }


def download_article(
    client: WeixinArticleClient,
    article_url: str,
    *,
    format: str = "markdown",
    output: str | None = None,
) -> dict[str, Any]:
    effective_format = format
    if format == "json":
        effective_format = "markdown"

    content = client.download_article(article_url, effective_format)
    path = resolve_download_path(article_url, format, output)

    if format == "json":
        payload = {
            "article_url": article_url,
            "format": format,
            "source_format": effective_format,
            "content": content,
        }
        output_path = write_json_file(path, payload)
    else:
        output_path = write_text_file(path, content)

    return {
        "status": "ok",
        "article_url": article_url,
        "format": format,
        "output_path": str(output_path),
        "size": output_path.stat().st_size,
    }


def author_info(client: WeixinArticleClient, fakeid: str) -> dict[str, Any]:
    payload = client.get_author_info(fakeid)
    return {
        "status": "ok",
        "fakeid": fakeid,
        "identity_name": payload.get("identity_name"),
        "is_verify": payload.get("is_verify"),
        "original_article_count": payload.get("original_article_count"),
        "raw": payload,
    }


def biz_info(
    client: WeixinArticleClient,
    fakeid: str,
    *,
    key: str | None = None,
) -> dict[str, Any]:
    payload = client.get_biz_info(fakeid, key=key)
    data = payload.get("data", payload)
    return {
        "status": "ok",
        "fakeid": fakeid,
        "intro": data.get("intro"),
        "wechat": data.get("wechat"),
        "type": data.get("type"),
        "org": data.get("org"),
        "auth_3rd_list": data.get("auth_3rd_list", []),
        "ip_wording": data.get("ip_wording", {}),
        "raw": payload,
    }


def monitor_articles(
    client: WeixinArticleClient,
    fakeid: str,
    *,
    limit: int = 20,
    state_dir: str | None = None,
    summary_file: str | None = None,
) -> dict[str, Any]:
    payload = list_articles(client, fakeid, begin=0, size=limit)
    articles = payload["articles"]
    previous_state = load_state(fakeid, state_dir)
    latest_aid = previous_state.get("latest_aid")

    if latest_aid:
        new_articles = [article for article in articles if article.get("aid") and article["aid"] > latest_aid]
    else:
        new_articles = articles[: min(5, len(articles))]

    state_path = save_state(
        fakeid,
        {
            "fakeid": fakeid,
            "latest_aid": articles[0]["aid"] if articles else latest_aid,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        },
        state_dir,
    )

    summary_path: Path | None = None
    if summary_file:
        summary_lines = []
        for article in new_articles:
            summary_lines.extend(
                [
                    f"标题: {article.get('title')}",
                    f"作者: {article.get('author_name') or 'N/A'}",
                    f"时间: {article.get('publish_time_str') or 'N/A'}",
                    f"链接: {article.get('link') or 'N/A'}",
                    "---",
                ]
            )
        summary_path = write_text_file(Path(summary_file).expanduser(), "\n".join(summary_lines))

    return {
        "status": "ok",
        "fakeid": fakeid,
        "new_count": len(new_articles),
        "new_articles": new_articles,
        "state_file": str(state_path.resolve()),
        "summary_file": str(summary_path) if summary_path else None,
        "all_articles": articles,
    }
