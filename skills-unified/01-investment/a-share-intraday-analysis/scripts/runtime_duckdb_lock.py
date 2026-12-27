#!/usr/bin/env python3
"""Cross-skill serial file lock for local DuckDB hithink-finance subcommands.

Uses pure stdlib (fcntl.flock + in-process per-path RLock) with up to 3 short-backoff
retries on transient lock contention.

Lock granularity:
  * ONLY serializes local DuckDB subcommands (`db`, `data`).
  * Pure remote subcommands (`special`, `index`, `market`, `symbol`, etc.) bypass
    the DuckDB file lock completely so intraday SLA (<180s at 09:26, <60s otherwise)
    is never blocked by DuckDB maintenance or queries.
"""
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
from typing import Any, Callable, Iterator, Sequence

ENV_DUCKDB_LOCK_PATH = "HITHINK_DUCKDB_LOCK_PATH"
DEFAULT_DUCKDB_LOCK_PATH = Path.home() / ".cache" / "hithink-finance-db.lock"
DUCKDB_SUBCOMMANDS = frozenset({"db", "data"})
DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_BACKOFF_SEC = 0.2
_OPTIONS_WITH_VALUE = frozenset({"--format", "--config", "--output", "--env", "--profile", "-c", "-o"})

_LOCK_ERROR_TOKENS = (
    "conflicting lock",
    "could not set lock",
    "database is locked",
)

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCAL = threading.local()


def resolve_duckdb_lock_path(override: str | Path | None = None) -> Path:
    """Resolve DuckDB lock file path (default ~/.cache/hithink-finance-db.lock)."""
    if override is not None:
        return Path(override).expanduser().resolve()
    env_val = os.environ.get(ENV_DUCKDB_LOCK_PATH)
    if env_val and env_val.strip():
        return Path(env_val.strip()).expanduser().resolve()
    return DEFAULT_DUCKDB_LOCK_PATH


def _get_thread_lock(path: Path) -> threading.Lock:
    key = str(path)
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[key] = lock
        return lock


def needs_duckdb_lock(args: Sequence[str]) -> bool:
    """Return True iff hithink-finance CLI args invoke local DuckDB (`db` or `data`)."""
    tokens = list(args)
    if tokens and Path(tokens[0]).name == "hithink-finance":
        tokens = tokens[1:]
    skip_next = False
    for tok in tokens:
        if not isinstance(tok, str):
            continue
        stripped = tok.strip()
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


def _is_transient_lock_error(message: str) -> bool:
    lower = message.lower()
    if any(token in lower for token in _LOCK_ERROR_TOKENS):
        return True
    return "duckdb" in lower and "lock" in lower


@contextlib.contextmanager
def duckdb_file_lock(
    lock_path: str | Path | None = None,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_backoff: float = DEFAULT_BASE_BACKOFF_SEC,
    nonblocking: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Iterator[Path]:
    """Acquire exclusive in-process + cross-process fcntl.flock with safe same-thread reentrancy."""
    resolved = resolve_duckdb_lock_path(lock_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    key = str(resolved)

    held: dict[str, int] = getattr(_THREAD_LOCAL, "held", None)
    if held is None:
        held = {}
        _THREAD_LOCAL.held = held

    # Safe same-thread reentrancy without opening a second conflicting OFD.
    if held.get(key, 0) > 0:
        held[key] += 1
        try:
            yield resolved
        finally:
            held[key] -= 1
        return

    tlock = _get_thread_lock(resolved)
    attempts = max(int(max_retries), 0) + 1
    acquired_tlock = False
    if nonblocking:
        for attempt in range(attempts):
            if tlock.acquire(blocking=False):
                acquired_tlock = True
                break
            if attempt + 1 < attempts:
                sleep_fn(base_backoff * (2 ** attempt))
        if not acquired_tlock:
            raise TimeoutError(f"unable to acquire in-process DuckDB lock {resolved} after {attempts} attempts")
    else:
        tlock.acquire()
        acquired_tlock = True

    fd: int | None = None
    locked = False
    try:
        fd = os.open(resolved, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass

        last_exc: OSError | None = None
        for attempt in range(attempts):
            try:
                if nonblocking:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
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
            raise TimeoutError(
                f"unable to acquire DuckDB lock {resolved} after {attempts} attempts: {last_exc}"
            ) from last_exc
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
        if acquired_tlock:
            tlock.release()


def _has_format_flag(argv: Sequence[str]) -> bool:
    return any(tok == "--format" or tok.startswith("--format=") for tok in argv)


def run_hithink_command(
    args: Sequence[str],
    *,
    cli: str = "hithink-finance",
    timeout: float = 30.0,
    lock_path: str | Path | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_backoff: float = DEFAULT_BASE_BACKOFF_SEC,
    sleep_fn: Callable[[float], None] = time.sleep,
    runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run hithink-finance CLI, serializing ONLY `db`/`data` subcommands under DuckDB file lock."""
    argv = [cli, *args]
    if not _has_format_flag(argv):
        argv.extend(["--format", "json"])
    exec_fn = runner or (
        lambda cmd, t: subprocess.run(cmd, capture_output=True, text=True, timeout=t, check=False)
    )

    if not needs_duckdb_lock(args):
        return exec_fn(argv, timeout)

    attempts = max(int(max_retries), 0) + 1
    last_proc: subprocess.CompletedProcess[str] | None = None
    for attempt in range(attempts):
        with duckdb_file_lock(
            lock_path=lock_path,
            max_retries=max_retries,
            base_backoff=base_backoff,
            sleep_fn=sleep_fn,
        ):
            proc = exec_fn(argv, timeout)
        last_proc = proc
        if proc.returncode == 0:
            return proc
        combined = f"{proc.stdout or ''}\n{proc.stderr or ''}"
        if attempt + 1 < attempts and _is_transient_lock_error(combined):
            sleep_fn(base_backoff * (2 ** attempt))
            continue
        return proc
    assert last_proc is not None
    return last_proc


def query_hithink_duckdb_json(
    sql: str,
    *,
    timeout: float = 30.0,
    lock_path: str | Path | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_backoff: float = DEFAULT_BASE_BACKOFF_SEC,
    sleep_fn: Callable[[float], None] = time.sleep,
    runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    """Execute read-only SQL against local DuckDB via hithink-finance under the serial file lock."""
    proc = run_hithink_command(
        ["db", "query", "--sql", sql],
        timeout=timeout,
        lock_path=lock_path,
        max_retries=max_retries,
        base_backoff=base_backoff,
        sleep_fn=sleep_fn,
        runner=runner,
    )
    for stream in (proc.stdout, proc.stderr):
        if not stream:
            continue
        try:
            env = json.loads(stream)
        except json.JSONDecodeError:
            continue
        if isinstance(env, dict):
            if env.get("ok") is True:
                data = env.get("data")
                return data if isinstance(data, list) else []
            raise RuntimeError(str(env.get("error", "duckdb query failed"))[:200])
    err_hint = (proc.stderr or proc.stdout or "").strip().replace("\n", " ")[:160]
    raise RuntimeError(f"unreadable hithink db query response (rc={proc.returncode}): {err_hint}")
