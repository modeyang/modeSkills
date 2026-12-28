#!/usr/bin/env python3
"""Off-hours whitelisted x-authors recovery for the ingest-only launcher.

Runs only outside Asia/Shanghai trading windows and report peaks, rotates a
bounded whitelist one author at a time, and keeps its own cooldown/lock/circuit
state so failures never affect the main v3-ingest exit code.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
DEFAULT_STATE_DIR = Path.home() / ".finagent" / "state"
SUMMARY_RE = re.compile(
    r"source=x-authors:(\S+)\s+status=(\S+)\s+fetched=(\d+)\s+inserted=(\d+)"
)


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes"}


def _int_env(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return max(minimum, value)


def _now_epoch() -> float:
    raw = os.getenv("FINAGENT_NOW_EPOCH", "").strip()
    try:
        return float(raw) if raw else time.time()
    except ValueError:
        return time.time()


def _parse_allowlist(raw: str) -> list[str]:
    authors: list[str] = []
    seen: set[str] = set()
    for item in raw.split(","):
        name = item.strip().lstrip("@").strip().lower()
        if name and name not in seen:
            seen.add(name)
            authors.append(name)
    return authors


def _seconds_of_day(dt: datetime) -> int:
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def _in_window(seconds: int, start: tuple[int, int], end: tuple[int, int]) -> bool:
    return start[0] * 3600 + start[1] * 60 <= seconds <= end[0] * 3600 + end[1] * 60


def _load_state(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".author-backfill-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _shanghai_time(now_epoch: float) -> str:
    return datetime.fromtimestamp(now_epoch, tz=SHANGHAI).isoformat(timespec="seconds")


def _emit_skip(reason: str, now_epoch: float, detail: str = "") -> int:
    suffix = f" {detail}" if detail else ""
    print(
        f"AUTHOR_BACKFILL_SKIP reason={reason} scanned=0 inserted=0 dedup_skipped=0 "
        f"failed=0 elapsed_ms=0 shanghai_time={_shanghai_time(now_epoch)}{suffix}",
        flush=True,
    )
    return 0


def _run_author(
    *,
    python_bin: str,
    runner: str,
    author: str,
    backend: str,
    per_author_limit: int,
    lookback_hours: int,
    max_pages: int,
    timeout_sec: float,
) -> dict[str, Any]:
    cmd = [
        python_bin,
        runner,
        "--sources",
        "x-authors",
        "--x-priority-authors",
        author,
        "--x-backend",
        backend,
        "--mode",
        "intraday",
        "--no-report",
        "--disable-longform",
        "--disable-link-fetch",
        "--disable-image-ocr",
        "--existing-schema",
        "--x-author-limit",
        str(per_author_limit),
        "--x-author-sync-lookback-hours",
        str(lookback_hours),
        "--x-author-sync-max-pages",
        str(max_pages),
    ]
    env = os.environ.copy()
    env["FINAGENT_ENABLE_AUTHOR_SYNC"] = "false"
    env["FINAGENT_ENABLE_LONGFORM"] = "false"
    env["FINAGENT_X_CROSS_CHANNEL_DEDUP"] = "true"
    env["FINAGENT_X_BACKEND"] = backend
    try:
        proc = subprocess.run(
            cmd,
            env=env,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"status": "failed", "fetched": 0, "inserted": 0, "error": "timeout"}
    except OSError as exc:
        return {
            "status": "failed",
            "fetched": 0,
            "inserted": 0,
            "error": f"spawn_error:{type(exc).__name__}",
        }

    output = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    section = output
    current_idx = output.find("Current run summaries:")
    if current_idx >= 0:
        section = output[current_idx:]
    recent_idx = section.find("Recent runs:")
    if recent_idx >= 0:
        section = section[:recent_idx]
    matches = [
        candidate
        for candidate in SUMMARY_RE.finditer(section)
        if candidate.group(1).lower() == author.lower()
    ]
    match = matches[-1] if matches else None
    if proc.returncode != 0:
        return {
            "status": "failed",
            "fetched": int(match.group(3)) if match else 0,
            "inserted": int(match.group(4)) if match else 0,
            "error": f"exit={proc.returncode}",
        }
    if not match:
        return {"status": "failed", "fetched": 0, "inserted": 0, "error": "no_summary"}
    if match.group(2) != "success":
        return {
            "status": "failed",
            "fetched": int(match.group(3)),
            "inserted": int(match.group(4)),
            "error": f"status={match.group(2)}",
        }
    return {
        "status": "success",
        "fetched": int(match.group(3)),
        "inserted": int(match.group(4)),
        "error": "",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Off-hours whitelisted x-authors backfill")
    parser.add_argument("--runner", required=True)
    parser.add_argument("--python-bin", required=True)
    args = parser.parse_args(argv)

    now_epoch = _now_epoch()
    if not _bool_env("FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL", False):
        return _emit_skip("disabled", now_epoch)

    allowlist = _parse_allowlist(os.getenv("FINAGENT_AUTHOR_BACKFILL_LIST", ""))
    if not allowlist:
        return _emit_skip("empty_allowlist", now_epoch)

    backend = os.getenv("FINAGENT_X_BACKEND", "twittercli").strip().lower() or "twittercli"
    if backend == "kaze":
        return _emit_skip("unsupported_backend", now_epoch, "backend=kaze")

    dt = datetime.fromtimestamp(now_epoch, tz=SHANGHAI)
    seconds = _seconds_of_day(dt)
    if dt.weekday() < 5 and _in_window(seconds, (9, 0), (15, 30)):
        return _emit_skip("trading_hours", now_epoch)
    if _in_window(seconds, (7, 20), (7, 40)) or _in_window(seconds, (19, 50), (20, 10)):
        return _emit_skip("report_peak", now_epoch)

    state_dir = Path(os.getenv("FINAGENT_STATE_DIR", str(DEFAULT_STATE_DIR))).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / "finagent-author-backfill.lock"
    try:
        lock_handle = open(lock_path, "a+", encoding="utf-8")
    except OSError:
        return _emit_skip("lock_busy", now_epoch)
    with lock_handle:
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return _emit_skip("lock_busy", now_epoch)

        state_path = state_dir / "finagent-author-backfill-state.json"
        state = _load_state(state_path)

        circuit_until = float(state.get("circuit_open_until_epoch") or 0)
        if now_epoch < circuit_until:
            return _emit_skip("circuit_open", now_epoch, f"retry_after_sec={int(circuit_until - now_epoch)}")

        cooldown_sec = _int_env("FINAGENT_AUTHOR_BACKFILL_COOLDOWN_SEC", 3600, minimum=3600)
        last_attempt = float(state.get("last_attempt_epoch") or 0)
        age = now_epoch - last_attempt
        if last_attempt > 0 and age < cooldown_sec:
            return _emit_skip(
                "cooldown",
                now_epoch,
                f"last_attempt_age_sec={int(age)} min_interval_sec={cooldown_sec}",
            )

        max_authors = _int_env("FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS", 2, minimum=1)
        offset = int(state.get("rotation_offset") or 0) % len(allowlist)
        count = min(max_authors, len(allowlist))
        selected = [allowlist[(offset + index) % len(allowlist)] for index in range(count)]

        per_author_limit = _int_env("FINAGENT_AUTHOR_BACKFILL_PER_AUTHOR_LIMIT", 50, minimum=1)
        lookback_hours = _int_env("FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS", 72, minimum=1)
        max_pages = _int_env("FINAGENT_X_AUTHOR_SYNC_MAX_PAGES", 3, minimum=1)
        timeout_sec = float(_int_env("FINAGENT_AUTHOR_BACKFILL_TIMEOUT_SEC", 180, minimum=1))
        circuit_threshold = _int_env("FINAGENT_AUTHOR_BACKFILL_CIRCUIT_THRESHOLD", 3, minimum=1)
        circuit_cooldown_sec = _int_env(
            "FINAGENT_AUTHOR_BACKFILL_CIRCUIT_COOLDOWN_SEC", 6 * 3600, minimum=60
        )

        state["last_attempt_epoch"] = now_epoch
        state["rotation_offset"] = (offset + count) % len(allowlist)
        _save_state(state_path, state)

        started = time.monotonic()
        fetched_total = 0
        inserted_total = 0
        failed_authors = 0
        for author in selected:
            result = _run_author(
                python_bin=args.python_bin,
                runner=args.runner,
                author=author,
                backend=backend,
                per_author_limit=per_author_limit,
                lookback_hours=lookback_hours,
                max_pages=max_pages,
                timeout_sec=timeout_sec,
            )
            fetched = int(result["fetched"])
            inserted = int(result["inserted"])
            fetched_total += fetched
            inserted_total += inserted
            if result["status"] != "success":
                failed_authors += 1
                print(
                    f"AUTHOR_BACKFILL_AUTHOR_FAILED author={author} error={result['error']} "
                    f"fetched={fetched} inserted={inserted}",
                    flush=True,
                )
        elapsed_ms = int((time.monotonic() - started) * 1000)

        if failed_authors:
            failures = int(state.get("consecutive_failures") or 0) + 1
            state["consecutive_failures"] = failures
            if failures >= circuit_threshold:
                state["circuit_open_until_epoch"] = now_epoch + circuit_cooldown_sec
                print(
                    f"AUTHOR_BACKFILL_CIRCUIT_OPEN consecutive_failures={failures} "
                    f"cooldown_sec={circuit_cooldown_sec}",
                    flush=True,
                )
        else:
            state["consecutive_failures"] = 0
            state["circuit_open_until_epoch"] = 0
        state["last_run_epoch"] = now_epoch
        _save_state(state_path, state)

        dedup_skipped = max(0, fetched_total - inserted_total)
        print(
            f"AUTHOR_BACKFILL_DONE scanned={len(selected)} authors={','.join(selected)} "
            f"failed={failed_authors} fetched={fetched_total} inserted={inserted_total} "
            f"dedup_skipped={dedup_skipped} elapsed_ms={elapsed_ms} "
            f"shanghai_time={_shanghai_time(now_epoch)}",
            flush=True,
        )
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"AUTHOR_BACKFILL_ERROR type={type(exc).__name__}", flush=True)
        raise SystemExit(0) from None
