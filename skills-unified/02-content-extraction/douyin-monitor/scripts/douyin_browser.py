#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Browser-backed Douyin request channel (bsk).

背景（2026-09-20 实测确认）
--------------------------
抖音已对 ``/aweme/v1/web/aweme/post/`` 启用 Argus 请求签名校验。逐项剥离实验
结果（同一 Cookie）：

- 缺少 ``uifid``                -> 403 ``Blocked by ArgusSecurityPlugin Uifid Not Found``
- 缺少 ``x-secsdk-web-signature``-> 403 ``Blocked by ArgusSecurityPlugin Signature Not Found``
- 缺少 ``a_bogus`` / ``msToken`` / ``webid`` / ``timestamp`` / ``fp``
                                -> 403 ``Blocked by ArgusSecurityPlugin Sign Invalid``
- 全参数齐备                     -> 200 + 完整 ``aweme_list``

即：Cookie 有效（同 Cookie 下 ``/user/profile/other/`` 正常 200），失效的是请求
层签名。``a_bogus`` 由抖音 ``webmssdk`` 在浏览器内结合整条 query string、时间戳与
设备指纹计算，无法在纯 HTTP 客户端可靠复现；页面暴露的
``window.byted_acrawler.frontierSign`` 只产出旧的 ``X-Bogus``，不满足该端点。

因此本模块采用「浏览器捕获 + 原样回放」：
1. 用 bsk 驱动**用户已登录的 Chrome** 打开博主主页；
2. 页面自身发出已签名请求，从网络缓冲里取出该 URL；
3. 该 URL 经验证可在纯 HTTP 侧原样回放（签名绑定 query string，绑定时内在数分钟量级）。

回放与解析由 :class:`scripts.douyin_client.DouyinClient` 负责，以便复用其
Cookie / UA / 超时配置；本模块只处理 bsk 交互，便于单独测试。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from scripts.errors import MonitorError


AWEME_POST_PATH = "/aweme/v1/web/aweme/post/"
USER_PROFILE_URL = "https://www.douyin.com/user/{sec_user_id}"
DEFAULT_BSK_CANDIDATES = ("~/.local/bin/bsk",)
# 扩展对单条 URL / 文本的上限；签名 URL 约 1800 字符，默认 1000 会截断签名。
MAX_TEXT_CHARS = 4096


def resolve_bsk_bin(explicit: str | None = None) -> str | None:
    """Locate the ``bsk`` CLI binary, or return ``None`` when unavailable.

    Resolution order: explicit argument -> ``DOUYIN_BSK_BIN`` -> ``~/.local/bin/bsk``
    -> ``PATH`` lookup.
    """
    candidates: list[str] = []
    if explicit and explicit.strip():
        candidates.append(explicit.strip())
    env_bin = os.environ.get("DOUYIN_BSK_BIN", "").strip()
    if env_bin:
        candidates.append(env_bin)
    candidates.extend(DEFAULT_BSK_CANDIDATES)

    for candidate in candidates:
        expanded = Path(candidate).expanduser()
        if expanded.is_file() and os.access(str(expanded), os.X_OK):
            return str(expanded)

    return shutil.which("bsk")


def _bsk_env(bsk_bin: str) -> dict[str, str]:
    """Build a subprocess env that talks to the host daemon instead of forking one."""
    env = dict(os.environ)
    # 复用宿主已有 daemon；缺失时由调用方判定为不可用，而不是隐式拉起新 daemon。
    env["BSK_AUTO_START"] = "0"
    bsk_dir = str(Path(bsk_bin).parent)
    current_path = env.get("PATH", "")
    if bsk_dir not in current_path.split(os.pathsep):
        env["PATH"] = f"{bsk_dir}{os.pathsep}{current_path}" if current_path else bsk_dir
    return env


class BskBrowserChannel:
    """Capture signed ``aweme/post`` request URLs via the user's logged-in Chrome.

    The channel is stateful: :meth:`start` opens one bsk session that is reused for
    every blogger in a run, and :meth:`close` stops it. Callers should always use
    :meth:`open` (context manager) so the session is released even on failure.
    """

    def __init__(
        self,
        *,
        bsk_bin: str | None = None,
        navigate_timeout_seconds: int = 60,
        # 主页的 aweme/post 请求实测在 domcontentloaded 后约 10~12s 才发出，
        # 因此首屏等待窗口必须大于该量级。
        settle_seconds: int = 20,
        page_scrolls: int = 2,
        scroll_wait_seconds: int = 4,
        poll_interval_seconds: int = 2,
        capture_attempts: int = 3,
        retry_wait_seconds: int = 3,
        command_timeout_seconds: int = 60,
    ) -> None:
        resolved = resolve_bsk_bin(bsk_bin)
        self.bsk_bin = resolved
        self.navigate_timeout_seconds = navigate_timeout_seconds
        self.settle_seconds = settle_seconds
        self.page_scrolls = page_scrolls
        self.scroll_wait_seconds = scroll_wait_seconds
        self.poll_interval_seconds = poll_interval_seconds
        self.capture_attempts = capture_attempts
        self.retry_wait_seconds = retry_wait_seconds
        self.command_timeout_seconds = command_timeout_seconds
        # 2026-11-01：浏览器扩展升级后（daemon 0.4.0 / protocol 1.7 对上扩展 1.3），
        # navigate 到 about:blank 会打断扩展的 content-script 连接，此后所有 navigate
        # 一律返回 "Could not establish connection. Receiving end does not exist."，
        # 页面不加载 → aweme/post 永不发起 → 20/20 博主全报 capture_failed。
        # 实测不跳 blank（仅靠 URL 上的 _ts 破缓存）9~14s 即捕获到 200 的 aweme/post，
        # 故默认关闭；扩展修复后可置 DOUYIN_BLANK_RESET=1 恢复旧行为。
        self.blank_reset_enabled = os.environ.get("DOUYIN_BLANK_RESET", "").strip().lower() in {
            "1", "true", "yes", "on",
        }
        self.session_id: str | None = None
        self._navigated = False

    # ------------------------------------------------------------------ process

    def _run(self, args: list[str], *, timeout: int | None = None) -> subprocess.CompletedProcess:
        """Run a bsk command with a hard timeout.

        Output is redirected to temporary files instead of pipes: bsk may spawn
        helper processes that inherit the descriptors, and a pipe would then keep
        ``communicate()`` blocked even after the killed child exits — making the
        timeout ineffective. File-backed output keeps the timeout authoritative.
        """
        if not self.bsk_bin:
            raise MonitorError(
                "browser_unavailable",
                "bsk CLI not found. Install browser-skill or set DOUYIN_BSK_BIN.",
            )
        command = [self.bsk_bin, *args]
        effective_timeout = timeout or self.command_timeout_seconds
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as out_file, \
                tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as err_file:
            try:
                completed = subprocess.run(
                    command,
                    stdout=out_file,
                    stderr=err_file,
                    stdin=subprocess.DEVNULL,
                    timeout=effective_timeout,
                    env=_bsk_env(self.bsk_bin),
                )
            except subprocess.TimeoutExpired as exc:
                raise MonitorError(
                    "browser_error",
                    f"bsk command timed out after {effective_timeout}s: {' '.join(args)}",
                ) from exc
            except OSError as exc:
                raise MonitorError("browser_error", f"failed to run bsk: {exc}") from exc

            out_file.seek(0)
            err_file.seek(0)
            stdout = out_file.read()
            stderr = err_file.read()

        return subprocess.CompletedProcess(
            args=command,
            returncode=completed.returncode,
            stdout=stdout,
            stderr=stderr,
        )

    def _run_json(self, args: list[str], *, timeout: int | None = None) -> dict[str, Any]:
        completed = self._run(args, timeout=timeout)
        raw = (completed.stdout or "").strip()
        if not raw:
            detail = (completed.stderr or "").strip()[:200]
            raise MonitorError("browser_error", f"bsk returned no output ({' '.join(args)}): {detail}")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise MonitorError(
                "browser_error",
                f"bsk returned invalid JSON ({' '.join(args)}): {raw[:200]}",
            ) from exc
        if isinstance(payload, dict) and payload.get("code"):
            raise MonitorError(
                "browser_error",
                f"bsk error {payload.get('code')}: {payload.get('message') or ''}".strip(),
            )
        return payload

    # ------------------------------------------------------------------ status

    def available(self) -> bool:
        """True when a daemon is running and at least one browser is connected."""
        if not self.bsk_bin:
            return False
        try:
            status = self._run_json(["status", "--json"], timeout=20)
        except MonitorError:
            return False
        browsers = status.get("browsers")
        return isinstance(browsers, list) and len(browsers) > 0

    # ----------------------------------------------------------------- session

    def start(self) -> str:
        if self.session_id:
            return self.session_id
        payload = self._run_json(["session", "start", "--json", "--no-focus"])
        session_id = payload.get("session_id")
        if not session_id:
            raise MonitorError("browser_error", "bsk did not return a session id.")
        self.session_id = str(session_id)
        self._navigated = False
        return self.session_id

    def close(self) -> None:
        session_id, self.session_id = self.session_id, None
        self._navigated = False
        if not session_id:
            return
        try:
            self._run(["session", "stop", session_id], timeout=30)
        except MonitorError:
            # 会话回收失败不应掩盖主流程结果。
            pass

    # ------------------------------------------------------------------ capture

    def _navigate(self, sec_user_id: str) -> None:
        """Open the blogger profile with a cache-busting query.

        抖音 PC 端会把主页信息流在浏览器内缓存：重复导航到同一 URL 时不再发起
        ``aweme/post`` 请求（实测第二次导航 12s 内 0 条 post 请求，加 ``_ts`` 后
        立即出现 2 条 200）。小时级任务会反复访问同一博主，因此必须破缓存。
        """
        profile_url = USER_PROFILE_URL.format(sec_user_id=sec_user_id)
        self._run(
            [
                "navigate",
                f"{profile_url}?_ts={int(time.time())}",
                "--wait-until",
                "domcontentloaded",
                "--timeout",
                f"{self.navigate_timeout_seconds}s",
                "--session",
                str(self.session_id),
            ],
            timeout=self.navigate_timeout_seconds + 15,
        )

    def _wheel(self) -> None:
        try:
            self._run(
                ["wheel", "--delta-y", "1500", "--session", str(self.session_id)],
                timeout=30,
            )
        except MonitorError:
            pass

    def _read_network(self, cursor: int | None) -> tuple[list[dict[str, Any]], int]:
        """Read buffered responses newer than ``cursor``.

        A ``--since`` cursor is essential, not an optimisation: the profile page
        keeps loading images/JS for many seconds after ``aweme/post`` fires, so a
        plain "last 200 entries" window rotates the signed request out and capture
        becomes a race. Reading strictly after the pre-navigation cursor guarantees
        every entry belongs to the current navigation.

        ``--max-text-chars`` is raised to the extension cap: the signed URL is
        ~1800 chars and the default 1000 would truncate it, silently invalidating
        the signature.
        """
        args = [
            "network", "--json",
            "--limit", "200",
            "--max-text-chars", str(MAX_TEXT_CHARS),
            "--session", str(self.session_id),
        ]
        if isinstance(cursor, int):
            args.extend(["--since", str(cursor)])
        try:
            payload = self._run_json(args, timeout=45)
        except MonitorError:
            return [], cursor if isinstance(cursor, int) else 0
        entries = payload.get("entries")
        rows = [item for item in entries if isinstance(item, dict)] if isinstance(entries, list) else []
        next_cursor = payload.get("next_since")
        return rows, next_cursor if isinstance(next_cursor, int) else (cursor or 0)

    def _baseline_cursor(self) -> int:
        """Position in the buffer before we navigate, so only new traffic is read."""
        try:
            payload = self._run_json(
                ["network", "--json", "--limit", "1", "--session", str(self.session_id)],
                timeout=20,
            )
        except MonitorError:
            return 0
        cursor = payload.get("next_since")
        return cursor if isinstance(cursor, int) else 0

    def _collect(self, entries: list[dict[str, Any]], sec_user_id: str) -> list[str]:
        marker = f"sec_user_id={sec_user_id}"
        urls: list[str] = []
        for entry in entries:
            url = entry.get("url") or ""
            if AWEME_POST_PATH not in url or marker not in url:
                continue
            if entry.get("status") != 200:
                continue
            # 被截断的 URL 不可回放（签名依赖完整 query string）。
            if entry.get("truncated"):
                continue
            if url not in urls:
                urls.append(url)
        return urls

    def _open_blank(self) -> None:
        """Drop the SPA's in-memory feed state so the next visit refetches.

        注意（2026-11-01/11-02 实测）：about:blank 导航会打断扩展 content-script
        连接，导致其后 navigate 静默失败、网络缓冲恒空，表现为
        ``no signed aweme/post request captured``。因此默认关闭 blank 跳转，
        仅在 DOUYIN_BLANK_RESET 开启（1/true/yes/on）时回退旧行为。
        """
        try:
            self._run(
                ["navigate", "about:blank", "--wait-until", "commit",
                 "--timeout", "15s", "--session", str(self.session_id)],
                timeout=25,
            )
        except MonitorError:
            pass

    def _restart_session(self) -> None:
        """Recreate the bsk session for a clean SPA state.

        2026-11-02 实测：同一会话内第二次导航同源页面时，抖音 SPA 不再发起
        ``aweme/post``（内存态/缓存未随文档重载失效），捕获恒空；而 about:blank
        又会打断扩展连接。因此每次捕获前重建会话（代价为秒级 session start）。
        """
        self.close()
        self.start()

    def capture_signed_urls(self, sec_user_id: str, *, attempts: int | None = None) -> list[str]:
        """Open the blogger profile and return its signed ``aweme/post`` URLs.

        抖音主页的信号流有时不会重新发起 ``aweme/post``（缓存/限流），表现为捕获
        为空。因此有限次重试并重建会话，丢弃 SPA 内存态并恢复扩展连接；
        每轮使用带 ``_ts`` 的 URL 破缓存。

        Raises :class:`MonitorError` when nothing usable was captured.
        """
        self.start()
        total = attempts if attempts is not None else self.capture_attempts
        last_error: MonitorError | None = None
        for attempt in range(1, total + 1):
            try:
                return self._capture_once(sec_user_id)
            except MonitorError as exc:
                last_error = exc
                if attempt < total:
                    try:
                        self._restart_session()
                    except MonitorError:
                        pass
                    time.sleep(self.retry_wait_seconds)
        assert last_error is not None
        raise last_error

    def _capture_once(self, sec_user_id: str) -> list[str]:
        if self._navigated:
            self._restart_session()
        self.start()
        cursor = self._baseline_cursor()
        if self.blank_reset_enabled:
            self._open_blank()
        self._navigated = True
        self._navigate(sec_user_id)

        def drain() -> list[str]:
            nonlocal cursor
            entries, cursor = self._read_network(cursor)
            return self._collect(entries, sec_user_id)

        urls: list[str] = []
        deadline = time.monotonic() + self.settle_seconds
        while True:
            urls = drain()
            if urls or time.monotonic() >= deadline:
                break
            time.sleep(self.poll_interval_seconds)

        # 首屏命中后再滚动，尽量凑齐多页（页面每页请求各自带独立签名）。
        # 滚动只是加分项：滚动后缓冲读取偶发返回空，此时保留首屏结果。
        for _ in range(self.page_scrolls):
            self._wheel()
            time.sleep(self.scroll_wait_seconds)
            for url in drain():
                if url not in urls:
                    urls.append(url)

        if not urls:
            raise MonitorError(
                "browser_capture_failed",
                f"no signed aweme/post request captured for {sec_user_id}",
            )
        return urls

    # ------------------------------------------------------------- context mgr

    def __enter__(self) -> "BskBrowserChannel":
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
