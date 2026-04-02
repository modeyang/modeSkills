#!/usr/bin/env python3
"""
Low-level client for the down.mptext.top API.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import requests


KEY_FILE = Path.home() / ".claude" / ".weixin_api_key"
BASE_URL = "https://down.mptext.top"


class ApiError(Exception):
    """Structured error for remote API failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.payload = payload or {}


def get_saved_key() -> str | None:
    """Read the saved API key from disk."""
    if KEY_FILE.exists():
        return KEY_FILE.read_text().strip()
    return None


def save_key(key: str) -> None:
    """Persist the API key to disk."""
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(key.strip())
    os.chmod(KEY_FILE, 0o600)


def resolve_auth_key(explicit_key: str | None = None) -> str | None:
    """Resolve the auth key from explicit input, env vars, or disk."""
    if explicit_key:
        return explicit_key.strip()

    env_key = os.environ.get("MPTEXT_API_KEY") or os.environ.get("WEIXIN_API_KEY")
    if env_key:
        return env_key.strip()

    return get_saved_key()


class WeixinArticleClient:
    """Thin wrapper around the remote export API."""

    def __init__(
        self,
        auth_key: str | None = None,
        *,
        base_url: str = BASE_URL,
        timeout: int = 30,
    ) -> None:
        self.auth_key = resolve_auth_key(auth_key)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if self.auth_key:
            self.session.headers.update({"X-Auth-Key": self.auth_key})

    def require_auth(self) -> str:
        """Return the current auth key or raise an actionable error."""
        if not self.auth_key:
            raise ApiError(
                "Missing API key. Set MPTEXT_API_KEY / WEIXIN_API_KEY or write ~/.claude/.weixin_api_key."
            )
        return self.auth_key

    def _request_json(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        auth_required: bool = True,
    ) -> dict[str, Any]:
        if auth_required:
            self.require_auth()

        url = f"{self.base_url}{path}"
        response = self.session.get(url, params=params, timeout=self.timeout)

        try:
            payload = response.json()
        except ValueError:
            payload = None

        if response.status_code >= 400:
            if isinstance(payload, dict):
                message = (
                    payload.get("base_resp", {}).get("err_msg")
                    or payload.get("message")
                    or f"HTTP {response.status_code}"
                )
            else:
                message = response.text[:200] or f"HTTP {response.status_code}"
            raise ApiError(
                f"HTTP {response.status_code}: {message}",
                status_code=response.status_code,
                payload=payload or {},
            )

        if not isinstance(payload, dict):
            raise ApiError(
                "API returned non-JSON content.",
                status_code=response.status_code,
                payload={"raw": response.text[:200]},
            )

        base_resp = payload.get("base_resp")
        if isinstance(base_resp, dict) and base_resp.get("ret") not in (None, 0):
            raise ApiError(
                base_resp.get("err_msg", "API request failed."),
                status_code=response.status_code,
                payload=payload,
            )

        return payload

    def _request_text(self, path: str, *, params: dict[str, Any] | None = None) -> str:
        url = f"{self.base_url}{path}"
        response = requests.get(url, params=params, timeout=self.timeout)
        if response.status_code >= 400:
            raise ApiError(
                response.text[:200] or f"HTTP {response.status_code}",
                status_code=response.status_code,
            )
        return response.text

    def search_account_by_keyword(
        self, keyword: str, begin: int = 0, size: int = 5
    ) -> dict[str, Any]:
        return self._request_json(
            "/api/public/v1/account",
            params={"keyword": keyword, "begin": begin, "size": min(size, 20)},
        )

    def search_account_by_url(self, url: str) -> dict[str, Any]:
        try:
            return self._request_json(
                "/api/public/v1/accountbyurl",
                params={"url": url},
            )
        except ApiError as error:
            if error.status_code == 500:
                raise ApiError(
                    "The upstream /accountbyurl endpoint returned HTTP 500. "
                    "This endpoint is currently unstable; retry later or search by keyword instead.",
                    status_code=error.status_code,
                    payload=error.payload,
                ) from error
            raise

    def get_article_list(
        self, fakeid: str, begin: int = 0, size: int = 5
    ) -> dict[str, Any]:
        return self._request_json(
            "/api/public/v1/article",
            params={"fakeid": fakeid, "begin": begin, "size": min(size, 20)},
        )

    def download_article(self, url: str, format: str = "markdown") -> str:
        return self._request_text(
            "/api/public/v1/download",
            params={"url": url, "format": format},
        )

    def get_author_info(self, fakeid: str) -> dict[str, Any]:
        return self._request_json(
            "/api/public/beta/authorinfo",
            params={"fakeid": fakeid},
            auth_required=False,
        )

    def get_biz_info(self, fakeid: str, key: str | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"fakeid": fakeid}
        if key:
            params["key"] = key
        try:
            return self._request_json(
                "/api/public/beta/aboutbiz",
                params=params,
                auth_required=False,
            )
        except ApiError as error:
            if error.payload.get("base_resp", {}).get("err_msg") == "密钥已过期":
                raise ApiError(
                    "The upstream /aboutbiz endpoint currently rejects this request with "
                    "'密钥已过期'. The public docs appear outdated; this endpoint may require "
                    "an additional key or changed server-side validation.",
                    status_code=error.status_code,
                    payload=error.payload,
                ) from error
            raise


def format_api_error(error: Exception) -> dict[str, Any]:
    """Convert an exception into a stable error payload."""
    if isinstance(error, ApiError):
        return {
            "status": "error",
            "error": error.message,
            "status_code": error.status_code,
            "payload": error.payload,
        }

    return {
        "status": "error",
        "error": str(error),
        "status_code": None,
        "payload": {},
    }


def print_json(data: dict[str, Any] | list[dict[str, Any]]) -> None:
    """Pretty-print JSON to stdout."""
    print(json.dumps(data, ensure_ascii=False, indent=2))
