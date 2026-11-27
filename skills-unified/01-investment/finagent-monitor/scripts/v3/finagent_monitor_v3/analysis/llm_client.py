"""Minimal OpenAI-compatible chat client used by FinAgent semantic analysis.

Only depends on the standard library so the pipeline stays install-free.
Defaults target DashScope (Qwen) but any OpenAI-compatible endpoint works.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen-plus"
DEFAULT_TIMEOUT_SEC = 60.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_ENV_FILE = Path.home() / ".finagent" / ".env"


class LLMNotConfiguredError(RuntimeError):
    """Raised when no API key is available for the configured endpoint."""


class LLMCallError(RuntimeError):
    """Raised when the endpoint returns an unusable response."""


def _load_env_file(path: Path | None = None) -> dict[str, str]:
    """Load simple KEY=VALUE pairs without printing or mutating os.environ."""
    target = path or Path(os.getenv("FINAGENT_LLM_ENV_FILE", str(DEFAULT_ENV_FILE)))
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}

    values: dict[str, str] = {}
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("export "):
            text = text[7:].lstrip()
        if "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not value:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def _lookup(dotenv: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = os.getenv(name, "").strip() or dotenv.get(name, "").strip()
        if value:
            return value
    return None


def _float_env(dotenv: dict[str, str], *args: object) -> float:
    fallback = float(args[-1])
    value = _lookup(dotenv, *(str(name) for name in args[:-1]))
    try:
        return float(value) if value else fallback
    except ValueError:
        return fallback


def _int_env(dotenv: dict[str, str], *args: object) -> int:
    fallback = int(args[-1])
    value = _lookup(dotenv, *(str(name) for name in args[:-1]))
    try:
        return int(value) if value else fallback
    except ValueError:
        return fallback


@dataclass(slots=True)
class LLMConfig:
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    api_key: str | None = None
    timeout_sec: float = DEFAULT_TIMEOUT_SEC
    max_retries: int = DEFAULT_MAX_RETRIES

    @classmethod
    def from_env(cls) -> "LLMConfig":
        dotenv = _load_env_file()
        api_key = _lookup(dotenv, "FINAGENT_LLM_API_KEY", "LLM_API_KEY", "DASHSCOPE_API_KEY", "OPENAI_API_KEY")
        base_url = _lookup(
            dotenv,
            "FINAGENT_LLM_BASE_URL",
            "LLM_BASE_URL",
            "OPENAI_BASE_URL",
            "OPENAI_API_BASE",
        ) or DEFAULT_BASE_URL
        model = _lookup(dotenv, "FINAGENT_LLM_MODEL", "LLM_MODEL", "OPENAI_MODEL") or DEFAULT_MODEL
        timeout_sec = _float_env(dotenv, "FINAGENT_LLM_TIMEOUT_SEC", "LLM_TIMEOUT_SEC", DEFAULT_TIMEOUT_SEC)
        max_retries = _int_env(dotenv, "FINAGENT_LLM_MAX_RETRIES", "LLM_MAX_RETRIES", DEFAULT_MAX_RETRIES)
        return cls(
            base_url=base_url,
            model=model,
            api_key=api_key,
            timeout_sec=timeout_sec,
            max_retries=max_retries,
        )

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)


class _PrivateRotatingFileHandler(RotatingFileHandler):
    def _open(self):
        fd = os.open(self.baseFilename, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        os.fchmod(fd, 0o600)
        return os.fdopen(fd, self.mode, encoding=self.encoding, errors=self.errors)


def _log_response(cfg: LLMConfig, prompt: str, raw: Any) -> None:
    """Record private responses with bounded rotation; logging cannot block assessment."""
    path = Path.home() / '.finagent' / 'logs' / 'llm-responses.jsonl'
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_fd = os.open(str(path) + '.lock', os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(lock_fd, 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            handler = _PrivateRotatingFileHandler(path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding='utf-8')
            try:
                def redact(value: Any) -> Any:
                    if isinstance(value, str):
                        return value.replace(cfg.api_key, '[REDACTED]') if cfg.api_key else value
                    if isinstance(value, list):
                        return [redact(item) for item in value]
                    if isinstance(value, dict):
                        return {key: '[REDACTED]' if key.lower() in {'authorization', 'api_key', 'token'} else redact(item) for key, item in value.items()}
                    return value
                record = {'model': cfg.model, 'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest(), 'response': redact(raw)}
                handler.emit(logging.LogRecord('finagent.llm', logging.INFO, '', 0, json.dumps(record, ensure_ascii=False), (), None))
            finally:
                handler.close()
                fcntl.flock(lock, fcntl.LOCK_UN)
    except (OSError, ValueError):
        pass


def chat_json(
    system_prompt: str,
    user_prompt: str,
    config: LLMConfig | None = None,
    temperature: float = 0.0,
) -> dict[str, Any] | None:
    """Call the chat endpoint and parse a JSON object reply.

    Returns None when the model replies with something unparsable. The caller
    decides whether that is fatal; extraction should never break ingestion.
    """
    cfg = config or LLMConfig.from_env()
    if not cfg.enabled:
        raise LLMNotConfiguredError(
            "set FINAGENT_LLM_API_KEY or DASHSCOPE_API_KEY to enable semantic analysis"
        )

    payload: dict[str, Any] = {
        "model": cfg.model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    # DashScope honours the OpenAI-style structured output hint for qwen models.
    payload["response_format"] = {"type": "json_object"}

    last_error: Exception | None = None
    for attempt in range(cfg.max_retries + 1):
        try:
            raw = _post(cfg, payload)
            content = _extract_content(raw)
            return _loads_object(content)
        except (urllib.error.URLError, TimeoutError, LLMCallError, ValueError) as exc:
            last_error = exc
            if attempt < cfg.max_retries:
                time.sleep(1.5 * (attempt + 1))
                continue
    raise LLMCallError(f"llm call failed after retries: {last_error}")


def _post(cfg: LLMConfig, payload: dict[str, Any]) -> dict[str, Any]:
    endpoint = cfg.base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        suffix = "/chat/completions" if endpoint.endswith("/v1") else "/v1/chat/completions"
        endpoint = f"{endpoint}{suffix}"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {cfg.api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=cfg.timeout_sec) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        raw_error = exc.read().decode('utf-8', errors='replace')
        _log_response(cfg, str(payload['messages'][-1]['content']), {'http_status': exc.code, 'body': raw_error})
        raise
    _log_response(cfg, str(payload['messages'][-1]['content']), raw)
    try:
        body = json.loads(raw)
    except ValueError as exc:
        raise LLMCallError("invalid llm response envelope") from exc
    if not isinstance(body, dict):
        raise LLMCallError("unexpected llm response envelope")
    return body


def _extract_content(body: dict[str, Any]) -> str:
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMCallError(f"llm response missing choices: {str(body)[:200]}")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise LLMCallError("llm response missing message")
    return str(message.get("content") or "")


def _loads_object(content: str) -> dict[str, Any] | None:
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return parsed if isinstance(parsed, dict) else None
