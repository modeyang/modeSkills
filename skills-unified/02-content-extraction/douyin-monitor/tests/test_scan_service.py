from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import datetime

from scripts.scan_service import ScanService


class FakeProcess:
    def __init__(
        self,
        *,
        stdout: str = "",
        stderr: str = "",
        returncode: int = 0,
        block: bool = False,
        timeout_once: bool = False,
        ignore_terminate: bool = False,
    ) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.configured_returncode = returncode
        self.returncode: int | None = None
        self.block = block
        self.timeout_once = timeout_once
        self.ignore_terminate = ignore_terminate
        self.entered = threading.Event()
        self.release = threading.Event()
        self.completed = threading.Event()
        self.communicate_timeouts: list[float | None] = []
        self.terminated = False
        self.killed = False

    def communicate(self, timeout=None):
        self.communicate_timeouts.append(timeout)
        self.entered.set()
        if self.timeout_once:
            self.timeout_once = False
            raise subprocess.TimeoutExpired(
                cmd=["scan"],
                timeout=timeout,
                output=b"partial stdout",
                stderr=b"partial stderr",
            )
        if self.block:
            assert self.release.wait(timeout=2)
        if self.returncode is None:
            self.returncode = self.configured_returncode
        self.completed.set()
        return self.stdout, self.stderr

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if not self.ignore_terminate:
            self.returncode = -15
            self.release.set()

    def kill(self):
        self.killed = True
        self.returncode = -9
        self.release.set()


class FakeProcessFactory:
    def __init__(self, *processes: FakeProcess) -> None:
        self.processes = list(processes)
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, command, **kwargs):
        self.calls.append((command, kwargs))
        return self.processes.pop(0)


def wait_until_idle(service: ScanService) -> dict[str, object]:
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        snapshot = service.status()
        if snapshot["status"] == "idle":
            return snapshot
        time.sleep(0.001)
    raise AssertionError("scan did not finish")


def test_all_scan_runs_the_sqlite_monitor_range_command(tmp_path):
    process = FakeProcess(stdout='{"status":"success"}\n')
    factory = FakeProcessFactory(process)
    service = ScanService(
        project_root=tmp_path,
        process_factory=factory,
        timeout_seconds=123,
        clock=lambda: datetime.fromisoformat("2026-07-27T10:00:00+08:00"),
    )

    started = service.start_all(days=3)
    wait_until_idle(service)

    assert started["status"] == "started"
    assert factory.calls == [
        (
            [
                sys.executable,
                str(tmp_path / "scripts" / "main.py"),
                "--backend",
                "sqlite",
                "monitor",
                "range",
                "--start",
                "2026-07-24",
                "--end",
                "2026-07-27",
                "--all",
            ],
            {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "text": True,
                "cwd": tmp_path,
            },
        )
    ]
    assert process.communicate_timeouts == [123]
    assert "head" not in factory.calls[0][0]
    assert "tail" not in factory.calls[0][0]


def test_blogger_scan_returns_immediately_rejects_overlap_and_keeps_full_output(
    tmp_path,
):
    stdout = "prefix-" + ("x" * 20_000) + "-suffix"
    process = FakeProcess(stdout=stdout, block=True)
    factory = FakeProcessFactory(process)
    service = ScanService(
        project_root=tmp_path,
        process_factory=factory,
        timeout_seconds=60,
        clock=lambda: datetime.fromisoformat("2026-07-27T10:00:00+08:00"),
    )

    started = service.start_blogger("blogger-one", days=7)
    assert process.entered.wait(timeout=1)
    overlapping = service.start_all(days=3)

    assert started == {
        "status": "started",
        "started_at": "2026-07-27T10:00:00+08:00",
        "days": 7,
        "blogger_id": "blogger-one",
    }
    assert overlapping == {
        "status": "already_running",
        "started_at": "2026-07-27T10:00:00+08:00",
    }
    assert service.status()["status"] == "running"

    process.release.set()
    snapshot = wait_until_idle(service)

    assert factory.calls[0][0][-2:] == ["--blogger", "blogger-one"]
    assert snapshot["last_result"]["stdout"] == stdout
    assert snapshot["last_error"] is None


def test_failed_and_timed_out_scans_retain_complete_controlled_errors(tmp_path):
    failed_process = FakeProcess(
        stdout="complete stdout", stderr="complete stderr", returncode=2
    )
    timed_out_process = FakeProcess(
        stdout="complete stdout after timeout",
        stderr="complete stderr after timeout",
        timeout_once=True,
    )
    factory = FakeProcessFactory(failed_process, timed_out_process)
    service = ScanService(
        project_root=tmp_path,
        process_factory=factory,
        timeout_seconds=5,
    )

    service.start_all(days=1)
    failed = wait_until_idle(service)
    assert failed["last_result"]["stdout"] == "complete stdout"
    assert failed["last_error"] == {
        "type": "process_error",
        "returncode": 2,
        "stdout": "complete stdout",
        "stderr": "complete stderr",
    }

    service.start_all(days=1)
    timed_out = wait_until_idle(service)
    assert timed_out["last_result"] is None
    assert timed_out["last_error"] == {
        "type": "timeout",
        "message": "Scan timed out after 5 seconds",
        "stdout": "complete stdout after timeout",
        "stderr": "complete stderr after timeout",
    }
    assert timed_out_process.terminated is True
    assert timed_out_process.communicate_timeouts == [5, 5]


def test_shutdown_terminates_active_process_and_joins_worker(tmp_path):
    process = FakeProcess(block=True)
    service = ScanService(
        project_root=tmp_path,
        process_factory=FakeProcessFactory(process),
        timeout_seconds=60,
    )
    service.start_all(days=1)
    assert process.entered.wait(timeout=1)

    service.shutdown(timeout=1)

    assert process.terminated is True
    assert process.completed.is_set()
    assert process.poll() is not None
    assert service.status()["status"] == "idle"


def test_shutdown_kills_process_that_ignores_terminate(tmp_path):
    process = FakeProcess(block=True, ignore_terminate=True)
    service = ScanService(
        project_root=tmp_path,
        process_factory=FakeProcessFactory(process),
        timeout_seconds=60,
    )
    service.start_all(days=1)
    assert process.entered.wait(timeout=1)

    service.shutdown(timeout=0.2)

    assert process.terminated is True
    assert process.killed is True
    assert process.completed.is_set()
    assert process.poll() is not None
    assert service.status()["status"] == "idle"
