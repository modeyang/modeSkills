#!/usr/bin/env python3

"""Thread-safe background scan orchestration for the local dashboard."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any


ProcessFactory = Callable[..., subprocess.Popen[str]]
Clock = Callable[[], datetime]


class ScanService:
    """Run at most one finite monitor subprocess at a time."""

    def __init__(
        self,
        project_root: Path,
        *,
        process_factory: ProcessFactory | None = None,
        timeout_seconds: float = 600,
        clock: Clock | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.project_root = Path(project_root)
        self._process_factory = process_factory or subprocess.Popen
        self._timeout_seconds = timeout_seconds
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._lock = threading.Lock()
        self._running = False
        self._shutting_down = False
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen[str] | None = None
        self._started_at: str | None = None
        self._last_run_at: str | None = None
        self._last_result: dict[str, Any] | None = None
        self._last_error: dict[str, Any] | None = None

    def start_all(self, days: int) -> dict[str, Any]:
        """Start a background scan for all enabled bloggers."""
        return self._start(blogger_id=None, days=days)

    def start_blogger(self, blogger_id: str, days: int) -> dict[str, Any]:
        """Start a background scan for one blogger."""
        if not blogger_id.strip():
            raise ValueError("blogger_id must not be empty")
        return self._start(blogger_id=blogger_id, days=days)

    def status(self) -> dict[str, Any]:
        """Return an isolated snapshot of current and previous scan state."""
        with self._lock:
            return {
                "status": "running" if self._running else "idle",
                "started_at": self._started_at,
                "last_run_at": self._last_run_at,
                "last_result": copy.deepcopy(self._last_result),
                "last_error": copy.deepcopy(self._last_error),
            }

    def shutdown(self, timeout: float = 5) -> None:
        """Stop an active subprocess and wait until its worker has exited."""
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        deadline = time.monotonic() + timeout
        with self._lock:
            self._shutting_down = True
            process = self._process
            thread = self._thread

        self._terminate_if_running(process)
        if thread is None:
            return

        thread.join(timeout=max(0.0, timeout / 2))
        if thread.is_alive():
            with self._lock:
                process = self._process
            self._kill_if_running(process)
            thread.join(timeout=max(0.0, deadline - time.monotonic()))
        if thread.is_alive():
            raise TimeoutError("Scan worker did not stop before the shutdown timeout")

    def _start(self, *, blogger_id: str | None, days: int) -> dict[str, Any]:
        if isinstance(days, bool) or not isinstance(days, int) or days < 1:
            raise ValueError("days must be a positive integer")

        started_at = self._clock().isoformat()
        with self._lock:
            if self._shutting_down:
                return {"status": "shutting_down"}
            if self._running:
                return {
                    "status": "already_running",
                    "started_at": self._started_at,
                }
            self._running = True
            self._started_at = started_at
            thread = threading.Thread(
                target=self._run,
                kwargs={"blogger_id": blogger_id, "days": days},
                daemon=False,
            )
            self._thread = thread

        try:
            thread.start()
        except Exception as error:
            with self._lock:
                self._running = False
                self._thread = None
                self._last_run_at = self._clock().isoformat()
                self._last_error = {
                    "type": "thread_start_error",
                    "message": str(error),
                }
            raise

        response: dict[str, Any] = {
            "status": "started",
            "started_at": started_at,
            "days": days,
        }
        if blogger_id is not None:
            response["blogger_id"] = blogger_id
        return response

    def _run(self, *, blogger_id: str | None, days: int) -> None:
        command = self._command(blogger_id=blogger_id, days=days)
        process: subprocess.Popen[str] | None = None
        result: dict[str, Any] | None = None
        error: dict[str, Any] | None = None
        try:
            process = self._process_factory(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=self.project_root,
            )
            with self._lock:
                self._process = process
                shutting_down = self._shutting_down
            if shutting_down:
                self._terminate_if_running(process)

            try:
                stdout, stderr = process.communicate(timeout=self._timeout_seconds)
            except subprocess.TimeoutExpired:
                self._terminate_if_running(process)
                stdout, stderr = self._communicate_after_timeout(process)
                error = {
                    "type": "timeout",
                    "message": (
                        f"Scan timed out after {self._timeout_seconds} seconds"
                    ),
                    "stdout": self._text(stdout),
                    "stderr": self._text(stderr),
                }
            else:
                returncode = self._returncode(process)
                result = self._completed_result(returncode, stdout, stderr)
                with self._lock:
                    shutting_down = self._shutting_down
                if shutting_down:
                    error = {"type": "shutdown", "message": "Scan stopped at shutdown"}
                elif returncode != 0:
                    error = {
                        "type": "process_error",
                        "returncode": returncode,
                        "stdout": self._text(stdout),
                        "stderr": self._text(stderr),
                    }
        except Exception as exc:
            error = {"type": "runner_error", "message": str(exc)}
        finally:
            with self._lock:
                if self._process is process:
                    self._process = None
                self._running = False
                self._thread = None
                self._last_run_at = self._clock().isoformat()
                self._last_result = result
                self._last_error = error

    def _command(self, *, blogger_id: str | None, days: int) -> list[str]:
        end_date = self._clock().date()
        start_date = end_date - timedelta(days=days)
        selection = ["--all"] if blogger_id is None else ["--blogger", blogger_id]
        return [
            sys.executable,
            str(self.project_root / "scripts" / "main.py"),
            "--backend",
            "sqlite",
            "monitor",
            "range",
            "--start",
            start_date.isoformat(),
            "--end",
            end_date.isoformat(),
            *selection,
        ]

    def _communicate_after_timeout(
        self, process: subprocess.Popen[str]
    ) -> tuple[str | bytes | None, str | bytes | None]:
        termination_timeout = min(5.0, self._timeout_seconds)
        try:
            return process.communicate(timeout=termination_timeout)
        except subprocess.TimeoutExpired as exc:
            self._kill_if_running(process)
            try:
                return process.communicate(timeout=termination_timeout)
            except subprocess.TimeoutExpired:
                return exc.stdout, exc.stderr

    @staticmethod
    def _terminate_if_running(process: subprocess.Popen[str] | None) -> None:
        if process is not None and process.poll() is None:
            process.terminate()

    @staticmethod
    def _kill_if_running(process: subprocess.Popen[str] | None) -> None:
        if process is not None and process.poll() is None:
            process.kill()

    @staticmethod
    def _returncode(process: subprocess.Popen[str]) -> int:
        returncode = process.poll()
        return returncode if returncode is not None else -1

    @staticmethod
    def _completed_result(
        returncode: int,
        stdout: str | bytes | None,
        stderr: str | bytes | None,
    ) -> dict[str, Any]:
        stdout_text = ScanService._text(stdout)
        parsed_output: Any = None
        try:
            parsed_output = json.loads(stdout_text)
        except (json.JSONDecodeError, TypeError):
            pass
        return {
            "returncode": returncode,
            "stdout": stdout_text,
            "stderr": ScanService._text(stderr),
            "output": parsed_output,
        }

    @staticmethod
    def _text(value: str | bytes | None) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode(errors="replace")
        return value
