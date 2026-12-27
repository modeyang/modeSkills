from __future__ import annotations

import base64
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, LocationParseError, NameResolutionError, NewConnectionError

from .douyin_processor import HEADERS

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_AGENT_ENV_PATH = Path.home() / ".config" / "agents" / "env"
DEFAULT_GEMINI_API_BASE_URL = "https://generativelanguage.googleapis.com"
DEFAULT_GEMINI_MODEL = "gemini-flash-latest"
GEMINI_MODEL_FALLBACK_LIST = (
    "gemini-flash-latest",
    "gemini-3.5-flash-lite",
    "gemini-flash-lite-latest",
)
INLINE_AUDIO_MAX_BYTES = 12 * 1024 * 1024  # 12 MB（base64 后约 16 MB，低于 20 MB inline 上限）
MAX_MEDIA_BYTES = 200 * 1024 * 1024  # 200 MB 下载硬上限，防异常流写满磁盘
DEFAULT_CONNECT_TIMEOUT = 5.0
TOTAL_TRANSCRIBE_BUDGET_SECONDS = 240.0
FILES_POLL_INTERVAL_SECONDS = 2.0
FILES_POLL_TIMEOUT_SECONDS = 60.0

DEFAULT_TRANSCRIPTION_PROMPT = (
    "请将这段音频中的口播内容忠实逐字转写为简体中文文本，保留原话中的英文专有名词、中英夹杂表述和准确数字。"
    "仅结合上下文修正明显的同音识别错误与技术术语，存疑时保留原话用字；避免不必要的繁简混排，添加合理的中文标点符号与自然分段。"
    "严禁脑补、改写、总结或遗漏原话，不要输出任何开场白、解释、时间戳或额外客套话，只输出转写正文。"
    "如果音频中没有人声或无法识别出任何语音内容，只输出：未识别到文本内容"
)

_ENV_LINE_RE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_REJECTED_MEDIA_PREFIXES = ("text/html", "text/plain", "application/json")


def _strip_unquoted_comment(value: str) -> str:
    """剥离引号外的行内 # 注释，保留引号内的 #。"""
    if value.startswith(("'", '"')):
        quote = value[0]
        end = value.find(quote, 1)
        if end != -1:
            return value[1:end]
        return value
    return value.split("#", 1)[0].strip()


def parse_env_assignment(raw_line: str) -> tuple[str, str] | None:
    """解析单行 KEY=VALUE（兼容 export 前缀、成对引号与行内注释）。"""
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None
    match = _ENV_LINE_RE.match(line)
    if not match:
        return None
    key = match.group(1).strip()
    raw_value = match.group(2).strip()
    value = _strip_unquoted_comment(raw_value)
    return key, value


def read_env_key_from_file(env_path: Path, key_name: str) -> str:
    """仅从指定 env 文件提取单个键的值，不写入 os.environ。"""
    if not env_path.exists() or not env_path.is_file():
        return ""
    try:
        lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return ""
    for raw_line in lines:
        parsed = parse_env_assignment(raw_line)
        if parsed and parsed[0] == key_name and parsed[1]:
            return parsed[1]
    return ""


def resolve_config_value(
    key_name: str,
    *,
    project_root: Path | None = None,
    agent_env_path: Path | None = None,
    include_agent_env: bool = False,
) -> str:
    """按需只读解析配置项：os.environ > skill .env（> 可选 ~/.config/agents/env），绝不写回 os.environ。"""
    # 空串视同未配置，确保 .env 中留空占位时仍能继续回退查找。
    env_value = (os.environ.get(key_name) or "").strip()
    if env_value:
        return env_value

    dotenv_path = (project_root or PROJECT_ROOT) / ".env"
    dotenv_value = read_env_key_from_file(dotenv_path, key_name)
    if dotenv_value:
        return dotenv_value

    if include_agent_env:
        fallback_path = agent_env_path if agent_env_path is not None else DEFAULT_AGENT_ENV_PATH
        return read_env_key_from_file(fallback_path, key_name)
    return ""


def resolve_gemini_api_key(
    project_root: Path | None = None,
    agent_env_path: Path | None = None,
) -> str:
    """按优先级解析 GEMINI_API_KEY：环境变量 > skill .env > ~/.config/agents/env。"""
    return resolve_config_value(
        "GEMINI_API_KEY",
        project_root=project_root,
        agent_env_path=agent_env_path,
        include_agent_env=True,
    )


def _validate_model_name(model: str) -> str:
    cleaned = (model or "").strip()
    if not cleaned or not _MODEL_NAME_RE.match(cleaned):
        raise ValueError(f"非法的 Gemini 模型名称: {model!r}")
    return cleaned


def _redact_secret(text: str, secret: str) -> str:
    if secret and secret in text:
        return text.replace(secret, "<REDACTED>")
    return text


def _normalize_mime_type(raw_mime: str | None) -> str:
    if not raw_mime:
        return ""
    return raw_mime.split(";", 1)[0].strip().lower()


def _extract_error_message(response: requests.Response, secret: str) -> str:
    status_label = ""
    message = ""
    try:
        payload = response.json()
        err = payload.get("error") if isinstance(payload, dict) else None
        if isinstance(err, dict):
            status_label = str(err.get("status") or "").strip()
            message = str(err.get("message") or "").strip()
    except ValueError:
        message = (response.text or "").strip()

    # 必须先脱敏再截断，避免 API Key 跨越第 300 字符边界导致半截泄露。
    safe_message = _redact_secret(message, secret)[:300]
    parts = [f"HTTP {response.status_code}"]
    if status_label:
        parts.append(_redact_secret(status_label, secret))
    if safe_message:
        parts.append(safe_message)
    return ": ".join(parts)


class GeminiASRError(RuntimeError):
    """Gemini ASR 请求异常，带模型降级标记。"""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        fallback_model: bool = False,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.fallback_model = fallback_model


def _is_numeric_timeout(timeout: Any) -> bool:
    return isinstance(timeout, (int, float)) and not isinstance(timeout, bool)


def _create_ipv4_first_connection(
    address: tuple[str, int],
    timeout: Any = None,
    source_address: tuple[str, int] | None = None,
    socket_options: Any = None,
) -> socket.socket:
    """建立 TCP 连接时优先尝试 IPv4，全部失败或仅 IPv6 时回退 IPv6（不改动全局 urllib3）。"""
    host, port = address
    if host.startswith("["):
        host = host.strip("[]")
    try:
        host.encode("idna")
    except UnicodeError:
        raise LocationParseError(f"'{host}', label empty or too long") from None

    addr_infos = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM)
    if not addr_infos:
        raise OSError("getaddrinfo returns an empty list")

    # 稳定排序：IPv4（AF_INET）优先，其余（如 AF_INET6）保持原顺序作为兜底。
    ordered = sorted(addr_infos, key=lambda info: 0 if info[0] == socket.AF_INET else 1)

    has_budget = _is_numeric_timeout(timeout) and timeout > 0
    deadline = (time.monotonic() + float(timeout)) if has_budget else None
    first_timeout_err: TimeoutError | None = None
    last_err: OSError | None = None

    for af, socktype, proto, _, sa in ordered:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if first_timeout_err is None:
                    first_timeout_err = TimeoutError(f"Connection to {host} timed out")
                break
            attempt_timeout: float | None = remaining
        elif _is_numeric_timeout(timeout) or timeout is None:
            attempt_timeout = timeout
        else:
            attempt_timeout = None

        sock = None
        try:
            sock = socket.socket(af, socktype, proto)
            if socket_options:
                for opt in socket_options:
                    sock.setsockopt(*opt)
            if attempt_timeout is not None or timeout is None:
                sock.settimeout(attempt_timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            return sock
        except OSError as exc:
            if sock is not None:
                sock.close()
            if isinstance(exc, TimeoutError) and first_timeout_err is None:
                first_timeout_err = exc
            last_err = exc
        except BaseException:
            if sock is not None:
                sock.close()
            raise

    # 优先抛出首个超时错误，避免后序地址的 ENETUNREACH/ECONNREFUSED 覆盖超时语义。
    if first_timeout_err is not None:
        raise first_timeout_err
    assert last_err is not None
    raise last_err


class _IPv4FirstNewConnMixin:
    def _new_conn(self) -> socket.socket:
        try:
            sock = _create_ipv4_first_connection(
                (self._dns_host, self.port),
                self.timeout,
                source_address=self.source_address,
                socket_options=self.socket_options,
            )
        except socket.gaierror as exc:
            raise NameResolutionError(self.host, self, exc) from exc
        except socket.timeout as exc:
            raise ConnectTimeoutError(
                self,
                f"Connection to {self.host} timed out. (connect timeout={self.timeout})",
            ) from exc
        except OSError as exc:
            raise NewConnectionError(
                self, f"Failed to establish a new connection: {exc}"
            ) from exc

        sys.audit("http.client.connect", self, self.host, self.port)
        return sock


class _IPv4FirstHTTPConnection(_IPv4FirstNewConnMixin, HTTPConnection):
    pass


class _IPv4FirstHTTPSConnection(_IPv4FirstNewConnMixin, HTTPSConnection):
    pass


class _IPv4FirstHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _IPv4FirstHTTPConnection


class _IPv4FirstHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _IPv4FirstHTTPSConnection


class _IPv4FirstHTTPAdapter(HTTPAdapter):
    def init_poolmanager(
        self,
        connections: int,
        maxsize: int,
        block: bool = False,
        **pool_kwargs: Any,
    ) -> None:
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            **self.poolmanager.pool_classes_by_scheme,
            "http": _IPv4FirstHTTPConnectionPool,
            "https": _IPv4FirstHTTPSConnectionPool,
        }


def _build_ipv4_first_session() -> requests.Session:
    session = requests.Session()
    adapter = _IPv4FirstHTTPAdapter()
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


class GeminiASRClient:
    """基于 Gemini Developer API v1beta REST 接口的音视频转写客户端。

    非线程安全（持有局部 IPv4 优先 Session，仅用于直连 Gemini API）；
    请为每次调用创建独立实例，并通过 `with GeminiASRClient(...)` 或 `close()` 释放连接池。
    """

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        *,
        base_url: str | None = None,
        inline_max_bytes: int = INLINE_AUDIO_MAX_BYTES,
        max_media_bytes: int = MAX_MEDIA_BYTES,
        timeout: tuple[float, float] = (DEFAULT_CONNECT_TIMEOUT, 90.0),
    ):
        cleaned_key = (api_key or "").strip()
        if not cleaned_key:
            raise ValueError("未设置环境变量 GEMINI_API_KEY")
        self.api_key = cleaned_key
        self.model = _validate_model_name(model or DEFAULT_GEMINI_MODEL)
        raw_base = (
            base_url
            if base_url is not None
            else (resolve_config_value("GEMINI_API_BASE_URL") or DEFAULT_GEMINI_API_BASE_URL)
        )
        self.base_url = raw_base.strip().rstrip("/")
        self.inline_max_bytes = inline_max_bytes
        self.max_media_bytes = max_media_bytes
        self.timeout = timeout
        self._session = _build_ipv4_first_session()

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> GeminiASRClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _auth_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"x-goog-api-key": self.api_key}
        if extra:
            headers.update(extra)
        return headers

    def _parse_json_or_error(
        self,
        response: requests.Response,
        context: str,
        *,
        fallback_model: bool = False,
    ) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            snippet = _redact_secret((response.text or "").strip(), self.api_key)[:200]
            raise GeminiASRError(
                f"{context}返回非 JSON 响应: {snippet}",
                status_code=response.status_code,
                fallback_model=fallback_model,
            ) from exc
        if not isinstance(payload, dict):
            raise GeminiASRError(
                f"{context}返回异常 JSON 类型: {type(payload).__name__}",
                status_code=response.status_code,
                fallback_model=fallback_model,
            )
        return payload

    def download_media(self, video_url: str, output_path: Path) -> str:
        """使用移动端 UA 流式下载媒体文件（带硬字节上限），返回标准化 Content-Type。"""
        try:
            # 媒体下载独立于 Gemini IPv4 优先会话，避免跨域名共享 Cookie 或强绑国内 CDN IPv4 策略。
            with requests.get(
                video_url,
                headers=HEADERS,
                timeout=(DEFAULT_CONNECT_TIMEOUT, 120.0),
                allow_redirects=True,
                stream=True,
            ) as response:
                if response.status_code >= 400:
                    raise GeminiASRError(
                        f"媒体下载失败: HTTP {response.status_code}",
                        status_code=response.status_code,
                    )
                content_type = _normalize_mime_type(response.headers.get("Content-Type"))
                if content_type.startswith(_REJECTED_MEDIA_PREFIXES):
                    raise GeminiASRError(
                        f"媒体下载返回非音视频响应（Content-Type={content_type}）"
                    )
                total_bytes = 0
                with open(output_path, "wb") as fp:
                    for chunk in response.iter_content(chunk_size=256 * 1024):
                        if not chunk:
                            continue
                        total_bytes += len(chunk)
                        if total_bytes > self.max_media_bytes:
                            raise GeminiASRError(
                                f"媒体文件超过下载上限（>{self.max_media_bytes} 字节）"
                            )
                        fp.write(chunk)
        except requests.RequestException as exc:
            raise GeminiASRError(
                f"媒体下载网络异常: {_redact_secret(str(exc), self.api_key)}"
            ) from exc

        if total_bytes <= 0:
            raise GeminiASRError("下载到的媒体文件为空（0 字节）")
        return content_type

    def extract_audio(
        self,
        media_path: Path,
        output_path: Path,
        content_type: str = "",
    ) -> tuple[Path, str]:
        """优先用 ffmpeg 提取 16kHz 单声道 48kbps MP3；无 ffmpeg 时仅透传纯音频。"""
        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin:
            cmd = [
                ffmpeg_bin,
                "-nostdin",
                "-y",
                "-i",
                str(media_path),
                "-vn",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-b:a",
                "48k",
                str(output_path),
            ]
            try:
                completed = subprocess.run(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("ffmpeg 提取音频超时（180s）") from exc

            if completed.returncode != 0 or not output_path.exists() or output_path.stat().st_size <= 0:
                stderr_tail = (completed.stderr or "").strip()[-400:]
                raise RuntimeError(f"ffmpeg 提取音频失败（exit={completed.returncode}）: {stderr_tail}")
            return output_path, "audio/mpeg"

        normalized = _normalize_mime_type(content_type)
        if normalized.startswith("audio/"):
            logger.warning("[Gemini ASR] 未找到 ffmpeg，直接透传音频文件（%s）", normalized)
            return media_path, normalized

        raise RuntimeError(
            "未找到 ffmpeg，无法从视频提取音频。请先安装 ffmpeg（例如 macOS: brew install ffmpeg）"
        )

    def _upload_file(self, audio_path: Path, mime_type: str) -> tuple[str, str]:
        """通过 Gemini Files API Resumable Upload 上传音频并等待 ACTIVE；中途失败自动删除远端残留。"""
        file_size = audio_path.stat().st_size
        try:
            start_resp = self._session.post(
                f"{self.base_url}/upload/v1beta/files",
                headers=self._auth_headers(
                    {
                        "X-Goog-Upload-Protocol": "resumable",
                        "X-Goog-Upload-Command": "start",
                        "X-Goog-Upload-Header-Content-Length": str(file_size),
                        "X-Goog-Upload-Header-Content-Type": mime_type,
                        "Content-Type": "application/json",
                    }
                ),
                json={"file": {"display_name": audio_path.name}},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise GeminiASRError(
                f"Gemini Files 上传初始化网络异常: {_redact_secret(str(exc), self.api_key)}"
            ) from exc

        if start_resp.status_code >= 400:
            raise GeminiASRError(
                f"Gemini Files 上传初始化失败: {_extract_error_message(start_resp, self.api_key)}",
                status_code=start_resp.status_code,
            )

        upload_url = (
            start_resp.headers.get("X-Goog-Upload-URL")
            or start_resp.headers.get("x-goog-upload-url")
        )
        if not upload_url:
            raise GeminiASRError("Gemini Files 上传初始化未返回 X-Goog-Upload-URL")

        try:
            with open(audio_path, "rb") as fp:
                upload_resp = self._session.post(
                    upload_url,
                    headers={
                        "Content-Length": str(file_size),
                        "X-Goog-Upload-Offset": "0",
                        "X-Goog-Upload-Command": "upload, finalize",
                    },
                    data=fp,
                    timeout=self.timeout,
                )
        except requests.RequestException as exc:
            raise GeminiASRError(
                f"Gemini Files 上传网络异常: {_redact_secret(str(exc), self.api_key)}"
            ) from exc

        if upload_resp.status_code >= 400:
            raise GeminiASRError(
                f"Gemini Files 上传失败: {_extract_error_message(upload_resp, self.api_key)}",
                status_code=upload_resp.status_code,
            )

        upload_body = self._parse_json_or_error(upload_resp, "Gemini Files 上传")
        file_info = upload_body.get("file") if isinstance(upload_body.get("file"), dict) else {}
        file_name = str(file_info.get("name") or "").strip()
        file_uri = str(file_info.get("uri") or "").strip()
        state = str(file_info.get("state") or "ACTIVE").strip().upper()
        if not file_name:
            raise GeminiASRError("Gemini Files 上传响应缺少 name")

        try:
            if not file_uri:
                raise GeminiASRError("Gemini Files 上传响应缺少 uri")

            if state == "PROCESSING":
                deadline = time.monotonic() + FILES_POLL_TIMEOUT_SECONDS
                while state == "PROCESSING":
                    if time.monotonic() >= deadline:
                        raise GeminiASRError(
                            f"Gemini Files 处理超时（>{FILES_POLL_TIMEOUT_SECONDS:.0f}s）"
                        )
                    time.sleep(FILES_POLL_INTERVAL_SECONDS)
                    try:
                        poll_resp = self._session.get(
                            f"{self.base_url}/v1beta/{file_name}",
                            headers=self._auth_headers(),
                            timeout=(DEFAULT_CONNECT_TIMEOUT, 30.0),
                        )
                    except requests.RequestException as exc:
                        raise GeminiASRError(
                            f"Gemini Files 状态查询网络异常: {_redact_secret(str(exc), self.api_key)}"
                        ) from exc
                    if poll_resp.status_code >= 400:
                        raise GeminiASRError(
                            f"Gemini Files 状态查询失败: {_extract_error_message(poll_resp, self.api_key)}",
                            status_code=poll_resp.status_code,
                        )
                    poll_info = self._parse_json_or_error(poll_resp, "Gemini Files 状态查询")
                    state = str(poll_info.get("state") or "").strip().upper()
                    file_uri = str(poll_info.get("uri") or file_uri).strip()

            if state == "FAILED":
                raise GeminiASRError(f"Gemini Files 文件处理失败: {file_name}")
            if state != "ACTIVE":
                raise GeminiASRError(f"Gemini Files 文件状态异常: {state or '<missing>'}")
            return file_name, file_uri
        except Exception:
            self._delete_file(file_name)
            raise

    def _delete_file(self, file_name: str) -> None:
        if not file_name:
            return
        try:
            resp = self._session.delete(
                f"{self.base_url}/v1beta/{file_name}",
                headers=self._auth_headers(),
                timeout=(DEFAULT_CONNECT_TIMEOUT, 30.0),
            )
            if resp.status_code >= 400:
                logger.warning(
                    "[Gemini ASR] 清理远端文件失败（%s）: %s",
                    file_name,
                    _extract_error_message(resp, self.api_key),
                )
        except Exception as exc:
            logger.warning(
                "[Gemini ASR] 清理远端文件异常（%s）: %s",
                file_name,
                _redact_secret(str(exc), self.api_key),
            )

    def _generate_content(
        self,
        model: str,
        media_part: dict[str, Any],
        *,
        deadline: float | None = None,
    ) -> str:
        safe_model = _validate_model_name(model)
        url = f"{self.base_url}/v1beta/models/{safe_model}:generateContent"
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": DEFAULT_TRANSCRIPTION_PROMPT},
                        media_part,
                    ]
                }
            ],
        }
        headers = self._auth_headers({"Content-Type": "application/json"})

        max_attempts = 2
        last_error: GeminiASRError | None = None
        for attempt in range(max_attempts):
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise GeminiASRError(
                        f"Gemini 转写超出总耗时预算（model={safe_model}）",
                        fallback_model=False,
                    )
                req_timeout = (min(self.timeout[0], remaining), max(1.0, min(self.timeout[1], remaining)))
            else:
                req_timeout = self.timeout

            try:
                response = self._session.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=req_timeout,
                )
            except requests.ReadTimeout as exc:
                # 读超时不在同模型盲目重试，避免放大挂起时间；交由上层切换模型。
                safe_msg = _redact_secret(str(exc), self.api_key)
                raise GeminiASRError(
                    f"Gemini 请求读超时（model={safe_model}）: {safe_msg}",
                    fallback_model=True,
                ) from exc
            except requests.RequestException as exc:
                safe_msg = _redact_secret(str(exc), self.api_key)
                last_error = GeminiASRError(
                    f"Gemini 请求网络异常（model={safe_model}）: {safe_msg}",
                    fallback_model=True,
                )
                if attempt < max_attempts - 1 and (deadline is None or time.monotonic() + 2 < deadline):
                    time.sleep(2)
                    continue
                raise last_error from exc

            if response.status_code == 200:
                body = self._parse_json_or_error(
                    response,
                    f"Gemini 转写（model={safe_model}）",
                    fallback_model=True,
                )
                return self._parse_generate_response(body, safe_model)

            detail = _extract_error_message(response, self.api_key)
            status_code = response.status_code
            if status_code in {400, 401, 403}:
                raise GeminiASRError(
                    f"Gemini API 请求被拒绝（model={safe_model}）: {detail}",
                    status_code=status_code,
                    fallback_model=False,
                )
            if status_code in {404, 429}:
                raise GeminiASRError(
                    f"Gemini 模型不可用或限流（model={safe_model}）: {detail}",
                    status_code=status_code,
                    fallback_model=True,
                )
            if status_code >= 500:
                last_error = GeminiASRError(
                    f"Gemini 服务暂时异常（model={safe_model}）: {detail}",
                    status_code=status_code,
                    fallback_model=True,
                )
                if attempt < max_attempts - 1 and (deadline is None or time.monotonic() + 2 < deadline):
                    time.sleep(2)
                    continue
                raise last_error

            raise GeminiASRError(
                f"Gemini 转写失败（model={safe_model}）: {detail}",
                status_code=status_code,
                fallback_model=False,
            )

        assert last_error is not None
        raise last_error

    @staticmethod
    def _parse_generate_response(body: dict[str, Any], model: str) -> str:
        candidates = body.get("candidates") if isinstance(body, dict) else None
        if not isinstance(candidates, list) or not candidates:
            feedback = body.get("promptFeedback") if isinstance(body, dict) else None
            raise GeminiASRError(
                f"Gemini 未返回候选结果（model={model}, promptFeedback={feedback}）"
            )

        first = candidates[0] if isinstance(candidates[0], dict) else {}
        finish_reason = first.get("finishReason")
        content = first.get("content") if isinstance(first.get("content"), dict) else {}
        parts = content.get("parts") if isinstance(content.get("parts"), list) else []
        texts = [
            str(part.get("text") or "")
            for part in parts
            if isinstance(part, dict) and part.get("thought") is not True and part.get("text")
        ]
        transcript = "".join(texts).strip()
        if not transcript:
            raise GeminiASRError(
                f"Gemini 返回空转写文本（model={model}, finishReason={finish_reason}）"
            )
        if finish_reason in {"MAX_TOKENS", "SAFETY", "RECITATION"}:
            logger.warning(
                "[Gemini ASR] 模型 %s 响应可能被截断（finishReason=%s）",
                model,
                finish_reason,
            )
        return transcript

    def transcribe_audio_file(
        self,
        audio_path: Path,
        mime_type: str = "audio/mpeg",
        *,
        models: list[str] | None = None,
    ) -> tuple[str, str]:
        """转写本地音频文件（小文件 inline，大文件 Files API），返回 (text, used_model)。"""
        candidates = [_validate_model_name(m) for m in (models if models else [self.model])]
        file_size = audio_path.stat().st_size
        remote_file_name = ""
        deadline = time.monotonic() + TOTAL_TRANSCRIBE_BUDGET_SECONDS

        try:
            if file_size <= self.inline_max_bytes:
                encoded = base64.b64encode(audio_path.read_bytes()).decode("ascii")
                media_part: dict[str, Any] = {
                    "inline_data": {
                        "mime_type": mime_type,
                        "data": encoded,
                    }
                }
            else:
                remote_file_name, remote_file_uri = self._upload_file(audio_path, mime_type)
                media_part = {
                    "file_data": {
                        "mime_type": mime_type,
                        "file_uri": remote_file_uri,
                    }
                }

            last_error: GeminiASRError | None = None
            for candidate_model in candidates:
                try:
                    text = self._generate_content(candidate_model, media_part, deadline=deadline)
                    return text, candidate_model
                except GeminiASRError as exc:
                    last_error = exc
                    if exc.fallback_model and candidate_model != candidates[-1] and time.monotonic() < deadline:
                        logger.warning(
                            "[Gemini ASR] 模型 %s 不可用，切换备用模型: %s",
                            candidate_model,
                            exc,
                        )
                        continue
                    raise

            assert last_error is not None
            raise last_error
        finally:
            if remote_file_name:
                self._delete_file(remote_file_name)

    def transcribe_video_url(
        self,
        video_url: str,
        *,
        models: list[str] | None = None,
    ) -> tuple[str, str]:
        """下载直链、提取音频并调用 Gemini 转写，退出时自动清理临时目录。"""
        with tempfile.TemporaryDirectory(prefix="douyin_gemini_asr_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            raw_media = tmp_path / "media.bin"
            extracted_audio = tmp_path / "audio.mp3"
            content_type = self.download_media(video_url, raw_media)
            audio_path, mime_type = self.extract_audio(raw_media, extracted_audio, content_type)
            return self.transcribe_audio_file(audio_path, mime_type, models=models)
