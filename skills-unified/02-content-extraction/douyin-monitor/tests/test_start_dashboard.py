from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = SKILL_ROOT / "scripts" / "start_dashboard.command"
SERVER = SKILL_ROOT / "web" / "server.py"
README = SKILL_ROOT / "README.md"
SKILL = SKILL_ROOT / "SKILL.md"
RUNBOOK = SKILL_ROOT / "docs" / "operator-runbook.md"
ENV_EXAMPLE = SKILL_ROOT / ".env.example"

DOC_EXPECTATIONS = {
    README: (
        "SQLite is the canonical store",
        "--backend json",
        "uv run python -m web.server",
        "127.0.0.1",
        "`GET` routes are read-only",
        "DOUYIN_PARSER_DIR",
        "--apply",
        "backup",
        "INVESTRAG processing is out of scope",
        "stdout",
        "WAF",
    ),
    SKILL: (
        "version: 3.1.0",
        "--backend json",
        "127.0.0.1",
        "DOUYIN_PARSER_DIR",
        "INVESTRAG",
        "stdout",
        "大结果必须写入文件",
        "WAF",
        "路径必须通过发现机制",
    ),
    RUNBOOK: (
        "SQLite at `user-data/monitor.db` is the default authoritative store",
        "--backend json",
        "uv run python -m web.server",
        "127.0.0.1",
        "`GET` routes inspect",
        "POST /api/blogger",
        "DOUYIN_PARSER_DIR",
        "--apply",
        "backup",
        "INVESTRAG processing",
        "stdout",
        "WAF",
        "Hermes `references/`",
    ),
    ENV_EXAMPLE: (
        "DOUYIN_COOKIE=",
        "DOUYIN_PARSER_DIR=",
        "DOUYIN_COOKIE_AUTO=1",
        "DOUYIN_COOKIE_BROWSER=chrome",
    ),
}

DOC_EXCLUSIONS = {
    README: ("DOUYIN_MONITOR_INVESTRAG_DIR", "POST /api/process"),
    SKILL: ("DOUYIN_MONITOR_INVESTRAG_DIR", "POST /api/process"),
    RUNBOOK: ("DOUYIN_MONITOR_INVESTRAG_DIR", "POST /api/process"),
    ENV_EXAMPLE: ("DOUYIN_MONITOR_INVESTRAG_DIR", "INVESTRAG"),
}


def test_launcher_resolves_skill_root_and_execs_uv(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_uv = fake_bin / "uv"
    fake_uv.write_text(
        "#!/bin/sh\n"
        "printf 'pwd=%s\\n' \"$PWD\"\n"
        "for arg in \"$@\"; do printf 'arg=%s\\n' \"$arg\"; done\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)

    result = subprocess.run(
        [str(LAUNCHER), "--port", "9876", "--no-open"],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{fake_bin}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"pwd={SKILL_ROOT}",
        "arg=run",
        "arg=python",
        "arg=-m",
        "arg=web.server",
        "arg=--port",
        "arg=9876",
        "arg=--no-open",
    ]


def test_launcher_is_executable_and_keeps_server_in_foreground() -> None:
    mode = LAUNCHER.stat().st_mode
    source = LAUNCHER.read_text(encoding="utf-8")

    assert mode & stat.S_IXUSR
    assert "command -v uv" in source
    assert 'exec uv run python -m web.server "$@"' in source
    assert "nohup" not in source
    assert "/dev/null" not in source
    assert "/Users/" not in source


def test_launcher_reports_missing_uv(tmp_path: Path) -> None:
    result = subprocess.run(
        [str(LAUNCHER), "--no-open"],
        cwd=tmp_path,
        env={**os.environ, "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "uv" in result.stderr


def test_server_owns_the_loopback_binding() -> None:
    server_source = SERVER.read_text(encoding="utf-8")

    assert 'uvicorn.run(app, host="127.0.0.1"' in server_source
    assert 'add_argument("--host"' not in server_source


def test_user_docs_enforce_their_individual_contracts() -> None:
    for path, expected_texts in DOC_EXPECTATIONS.items():
        source = path.read_text(encoding="utf-8")
        for expected_text in expected_texts:
            assert expected_text in source, f"{path.name} missing {expected_text!r}"
        for excluded_text in DOC_EXCLUSIONS[path]:
            assert excluded_text not in source, f"{path.name} contains {excluded_text!r}"
        assert str(Path.home()) not in source, f"{path.name} embeds the current home path"
