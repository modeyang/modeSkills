#!/usr/bin/env python3
"""Shared stdlib file-lock and read-only hithink-finance DuckDB CLI helper for quant-stock-selection."""

from __future__ import annotations

import contextlib
import errno
import fcntl
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

DUCKDB_LOCK_PATH = Path.home() / ".cache" / "hithink-finance-db.lock"
ENV_DUCKDB_LOCK_PATH = "HITHINK_DUCKDB_LOCK_PATH"
DUCKDB_SUBCOMMANDS = frozenset({"db", "data"})
_OPTIONS_WITH_VALUE = frozenset({"--format", "--config", "--output", "--env", "--profile", "-c", "-o"})
DUCKDB_LOCK_MAX_RETRIES = 3
DUCKDB_LOCK_BASE_BACKOFF = 0.2
DUCKDB_CMD_TIMEOUT = 120.0
REMOTE_CMD_TIMEOUT = 30.0
QFQ_SYNC_CMD = "hithink-finance data sync --format json"
QFQ_CHECK_CMD = (
    'hithink-finance db query --sql "SELECT MAX(date) AS latest_date, COUNT(*) AS rows FROM v_daily_qfq" --format json'
)

_DUCKDB_THREAD_LOCKS_GUARD = threading.Lock()
_DUCKDB_THREAD_LOCKS: dict[str, threading.Lock] = {}
_DUCKDB_THREAD_LOCAL = threading.local()


def needs_duckdb_lock(args: tuple[str, ...]) -> bool:
    skip_next = False
    for tok in args:
        stripped = str(tok).strip()
        if not stripped:
            continue
        if skip_next:
            skip_next = False
            continue
        if stripped.startswith("-"):
            if "=" not in stripped and stripped in _OPTIONS_WITH_VALUE:
                skip_next = True
            continue
        return stripped.lower() in DUCKDB_SUBCOMMANDS
    return False


def resolve_duckdb_lock_path(lock_path: Path | None = None) -> Path:
    if lock_path is not None:
        return lock_path.expanduser().resolve()
    env_val = os.environ.get(ENV_DUCKDB_LOCK_PATH)
    if env_val and env_val.strip():
        return Path(env_val.strip()).expanduser().resolve()
    return DUCKDB_LOCK_PATH.expanduser().resolve()


@contextlib.contextmanager
def duckdb_file_lock(
    lock_path: Path | None = None,
    *,
    max_retries: int = DUCKDB_LOCK_MAX_RETRIES,
    base_backoff: float = DUCKDB_LOCK_BASE_BACKOFF,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Iterator[Path]:
    resolved = resolve_duckdb_lock_path(lock_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    key = str(resolved)
    held: dict[str, int] | None = getattr(_DUCKDB_THREAD_LOCAL, "held", None)
    if held is None:
        held = {}
        _DUCKDB_THREAD_LOCAL.held = held
    if held.get(key, 0) > 0:
        held[key] += 1
        try:
            yield resolved
        finally:
            held[key] -= 1
        return
    with _DUCKDB_THREAD_LOCKS_GUARD:
        tlock = _DUCKDB_THREAD_LOCKS.get(key)
        if tlock is None:
            tlock = threading.Lock()
            _DUCKDB_THREAD_LOCKS[key] = tlock
    tlock.acquire()
    fd: int | None = None
    locked = False
    try:
        fd = os.open(resolved, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        attempts = max(int(max_retries), 0) + 1
        last_exc: OSError | None = None
        for attempt in range(attempts):
            try:
                flags = fcntl.LOCK_EX if attempt == attempts - 1 else (fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fd, flags)
                locked = True
                break
            except OSError as exc:
                last_exc = exc
                if exc.errno not in (errno.EAGAIN, errno.EACCES, errno.EINTR, errno.EWOULDBLOCK):
                    raise
                if attempt + 1 < attempts:
                    sleep_fn(base_backoff * (2 ** attempt))
        if not locked:
            raise RuntimeError(f"failed to acquire DuckDB lock {resolved}: {last_exc}") from last_exc
        held[key] = 1
        try:
            yield resolved
        finally:
            held.pop(key, None)
    finally:
        if fd is not None:
            if locked:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(fd)
        tlock.release()


def is_transient_lock_error(text: str) -> bool:
    lower = text.lower()
    return (
        "conflicting lock" in lower
        or "could not set lock" in lower
        or "database is locked" in lower
        or ("duckdb" in lower and "lock" in lower)
    )


def run_hithink_cmd(
    *args: str,
    lock_path: Path | None = None,
    require_env_file: bool = False,
    duckdb_timeout: float = DUCKDB_CMD_TIMEOUT,
    remote_timeout: float = REMOTE_CMD_TIMEOUT,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run hithink-finance CLI with JSON output; serialize db/data calls via flock."""
    use_lock = needs_duckdb_lock(args)
    cmd_timeout = duckdb_timeout if use_lock else remote_timeout
    if require_env_file:
        source = 'set -a; . "$HOME/.config/openclaw/env" || exit 3; set +a; exec hithink-finance "$@"'
    else:
        source = (
            'if [ -f "$HOME/.config/openclaw/env" ]; then set -a; . "$HOME/.config/openclaw/env"; set +a; fi; '
            'exec hithink-finance "$@"'
        )
    argv = ["bash", "-c", source, "hithink-finance", *args, "--format", "json"]

    def _exec() -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=cmd_timeout,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise RuntimeError(f"hithink-finance {' '.join(args[:2])} execution failed: {exc}") from exc

    if use_lock:
        attempts = DUCKDB_LOCK_MAX_RETRIES + 1
        proc: subprocess.CompletedProcess[str] | None = None
        for attempt in range(attempts):
            with duckdb_file_lock(lock_path=lock_path, sleep_fn=sleep_fn):
                proc = _exec()
            if proc.returncode == 0:
                break
            combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
            if attempt + 1 < attempts and is_transient_lock_error(combined):
                sleep_fn(DUCKDB_LOCK_BASE_BACKOFF * (2 ** attempt))
                continue
            break
        assert proc is not None
    else:
        proc = _exec()

    if proc.returncode != 0:
        raise RuntimeError(f"hithink-finance {' '.join(args[:2])} failed (exit {proc.returncode})")
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"hithink-finance {' '.join(args[:2])} returned invalid JSON") from exc
    if not isinstance(result, dict) or not result.get("ok"):
        raise RuntimeError(f"hithink-finance {' '.join(args[:2])} returned an error")
    return result
