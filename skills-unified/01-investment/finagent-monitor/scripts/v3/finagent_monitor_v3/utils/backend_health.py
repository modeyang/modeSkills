"""X backend preflight probes and dampened failure logging.

Two jobs, both about operator noise:

* `run_preflight()` probes each X channel once per run and prints one line so a
  log reader can tell which channel was usable at that moment.
* `note_failure()` / `note_success()` print a line only on a state flip or after
  the per-backend backoff and hourly cap, so a dead channel cannot flood the log
  on every 30-minute run.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..adapters import twittercli
from ..adapters import x_runtime as xr

BACKOFF_SECONDS = (30, 60, 120, 300)
MIN_EMIT_INTERVAL = timedelta(hours=1)
PREFLIGHT_TIMEOUT_SEC = 20.0


def state_path() -> Path:
    override = os.getenv("FINAGENT_BACKEND_HEALTH_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".finagent" / "state" / "x_backend_health.json"


def _load(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _save(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        print(f"[WARN] backend health state not saved: {exc}", file=sys.stderr)


def _parse_ts(value: object) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _now(value: datetime | None = None) -> datetime:
    current = value or datetime.now(UTC)
    return current if current.tzinfo else current.replace(tzinfo=UTC)


def _should_emit(record: dict[str, Any], ok: bool, now: datetime) -> bool:
    was_ok = record.get("ok")
    if isinstance(was_ok, bool) and was_ok != ok:
        return True  # up→down / down→up must always be visible
    if ok:
        return False
    last_emit = _parse_ts(record.get("last_emit_at"))
    if last_emit is not None and now - last_emit < MIN_EMIT_INTERVAL:
        return False
    next_allowed = _parse_ts(record.get("next_allowed_at"))
    return next_allowed is None or now >= next_allowed


def note(name: str, ok: bool, *, detail: str = "", path: Path | None = None, now: datetime | None = None) -> bool:
    """Record a backend result and print at most one line per hour (flips always print)."""
    target = path or state_path()
    current = _now(now)
    state = _load(target)
    raw_record = state.get(name)
    record: dict[str, Any] = raw_record if isinstance(raw_record, dict) else {}
    streak = 0 if ok else int(record.get("streak") or 0) + 1
    emit = _should_emit(record, ok, current)

    updated: dict[str, Any] = {"ok": ok, "streak": streak}
    if emit:
        updated["last_emit_at"] = current.isoformat(timespec="seconds")
    else:
        for key in ("last_emit_at", "next_allowed_at"):
            if record.get(key):
                updated[key] = record[key]
    if not ok:
        backoff = BACKOFF_SECONDS[min(streak, len(BACKOFF_SECONDS)) - 1]
        updated["next_allowed_at"] = (current + timedelta(seconds=backoff)).isoformat(timespec="seconds")
        if emit:
            print(f"[WARN] X backend {name} down streak={streak} {detail}".rstrip(), file=sys.stderr)
    else:
        updated.pop("next_allowed_at", None)
        if emit:
            print(f"[INFO] X backend {name} recovered", file=sys.stderr)

    state[name] = updated
    _save(target, state)
    return emit


def note_failure(name: str, error: object, **kwargs: Any) -> bool:
    return note(name, False, detail=str(error)[:300], **kwargs)


def note_success(name: str, **kwargs: Any) -> bool:
    return note(name, True, **kwargs)


def _probe_twittercli() -> bool:
    try:
        proc = subprocess.run(
            [twittercli.resolve_binary(), "status"],
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=PREFLIGHT_TIMEOUT_SEC,
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0 and "ok: true" in (proc.stdout or "")


def _probe_bird() -> bool:
    try:
        proc = subprocess.run(
            [xr.resolve_bird_binary(prefer_real=True), "whoami"],
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=PREFLIGHT_TIMEOUT_SEC,
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def _probe_kaze() -> bool:
    """Kaze is an Electron MCP bridge; probing it would launch the app.

    File-level availability check only: launcher present and not switched off.
    """
    launcher = Path.home() / "Library" / "Application Support" / "Kite" / "bin" / "kaze-mcp"
    disabled = Path.home() / "Library" / "Application Support" / "Kite" / "external-agents" / "off"
    return launcher.is_file() and not disabled.exists()


def run_preflight() -> dict[str, bool]:
    results = {
        "twittercli": _probe_twittercli(),
        "bird": _probe_bird(),
        "kaze": _probe_kaze(),
    }
    line = " ".join(f"{name}={'ok' if ok else 'down'}" for name, ok in results.items())
    print(f"PREFLIGHT {line}")
    return results
