import json

from scripts import cli


def test_cli_default_backend_is_sqlite_with_json_compatibility():
    parser = cli.build_parser()

    assert parser.parse_args(["blogger", "list"]).backend == "sqlite"
    assert parser.parse_args(["--backend", "json", "blogger", "list"]).backend == "json"


def test_cli_blogger_add_and_list(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.test")

    exit_code = cli.run_cli(["blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha"])
    assert exit_code == 0

    output = json.loads(capsys.readouterr().out)
    assert output["blogger"]["alias"] == "techalpha"

    exit_code = cli.run_cli(["blogger", "list"])
    assert exit_code == 0

    output = json.loads(capsys.readouterr().out)
    assert output["total_bloggers"] == 1


def test_cli_monitor_latest_uses_service_output(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.test")
    monkeypatch.setattr(
        cli.DouyinClient,
        "fetch_blogger_videos",
        lambda self, blogger_id, count: [
            cli.MonitorService.__annotations__,  # sentinel to ensure monkeypatch is active
        ],
    )

    cli.run_cli(
        ["--backend", "json", "blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha"]
    )
    capsys.readouterr()

    def fake_fetch(self, blogger_id, count):
        return [
            __import__("scripts.models", fromlist=["VideoRecord"]).VideoRecord(
                video_id="video-1",
                title="hello",
                create_time=1711584000,
                share_url="https://example.com",
            )
        ]

    monkeypatch.setattr(cli.DouyinClient, "fetch_blogger_videos", fake_fetch)

    exit_code = cli.run_cli(["--backend", "json", "monitor", "latest", "--all", "--dry-run"])
    assert exit_code == 0

    output = json.loads(capsys.readouterr().out)
    assert output["summary"]["new_videos"] == 1


def test_cli_state_show_and_clear(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.test")

    cli.run_cli(
        ["--backend", "json", "blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha"]
    )
    capsys.readouterr()

    state_file = tmp_path / "user-data" / "state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "MS4w.test": {
                    "last_seen_video_id": "video-1",
                    "last_checked_at": "2026-03-28T12:00:00+08:00",
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    exit_code = cli.run_cli(["--backend", "json", "state", "show", "--blogger", "techalpha"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert "MS4w.test" in output["state"]

    exit_code = cli.run_cli(["--backend", "json", "state", "clear", "--blogger", "techalpha"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["cleared"] == ["MS4w.test"]


def test_cli_monitor_latest_supports_direct_ref(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.direct")

    def fake_fetch(self, blogger_id, count):
        return [
            __import__("scripts.models", fromlist=["VideoRecord"]).VideoRecord(
                video_id="video-1",
                title="hello",
                create_time=1711584000,
                share_url="https://example.com",
            )
        ]

    monkeypatch.setattr(cli.DouyinClient, "fetch_blogger_videos", fake_fetch)

    exit_code = cli.run_cli(["monitor", "latest", "--ref", "https://v.douyin.com/test/", "--dry-run"])
    assert exit_code == 0

    output = json.loads(capsys.readouterr().out)
    assert output["summary"]["new_videos"] == 1
    assert output["bloggers"][0]["blogger_id"] == "MS4w.direct"


def test_cli_blogger_import_and_export(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(
        cli.DouyinClient,
        "resolve_blogger_id",
        lambda self, ref: "MS4w.imported" if "one" in ref else "MS4w.imported.two",
    )

    import_file = tmp_path / "import.json"
    import_file.write_text(
        json.dumps(
            [
                "https://v.douyin.com/one/",
                {"ref": "https://v.douyin.com/two/", "alias": "two", "enabled": False},
                "https://v.douyin.com/one/"
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    exit_code = cli.run_cli(["--backend", "json", "blogger", "import", "--file", str(import_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["imported"] == 2
    assert output["skipped"] == 1

    export_file = tmp_path / "export.json"
    exit_code = cli.run_cli(["--backend", "json", "blogger", "export", "--file", str(export_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["total_bloggers"] == 2

    exported = json.loads(export_file.read_text(encoding="utf-8"))
    assert len(exported) == 2


def test_cli_state_migrate(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    state_file = tmp_path / "user-data" / "state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {"MS4w.test": {"last_video_id": "video-1", "last_check": "2026-03-28T12:00:00+08:00"}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    exit_code = cli.run_cli(["state", "migrate", "--apply"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["changed_entries"] == 1
    assert output["applied"] is True


def test_cli_blogger_import_writes_pending(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")

    def fake_resolve(self, ref):
        if ref.startswith("https://"):
            raise cli.MonitorError("invalid_input", f"Unable to resolve blogger id from: {ref}")
        return ref

    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", fake_resolve)

    import_file = tmp_path / "import-pending-source.json"
    import_file.write_text(
        json.dumps(
            [
                "https://v.douyin.com/failOne/",
                "https://v.douyin.com/failTwo/",
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    pending_file = tmp_path / "pending.json"
    exit_code = cli.run_cli(
        [
            "blogger",
            "import",
            "--file",
            str(import_file),
            "--pending-file",
            str(pending_file),
        ]
    )
    assert exit_code == 0

    output = json.loads(capsys.readouterr().out)
    assert output["pending_written"] == 2
    assert pending_file.exists()
    pending = json.loads(pending_file.read_text(encoding="utf-8"))
    assert len(pending) == 2


def test_cli_pending_list_and_retry(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")

    pending_file = tmp_path / "pending.json"
    pending_file.write_text(
        json.dumps(
            [
                {"index": "0", "ref": "https://v.douyin.com/retry-one/", "code": "invalid_input", "message": "fail"},
                {"index": "1", "ref": "https://v.douyin.com/retry-two/", "code": "invalid_input", "message": "fail"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    exit_code = cli.run_cli(["blogger", "pending", "list", "--pending-file", str(pending_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["total_pending"] == 2

    def fake_resolve(self, ref):
        if "retry-one" in ref:
            return "MS4w.retry.one"
        raise cli.MonitorError("invalid_input", f"Unable to resolve blogger id from: {ref}")

    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", fake_resolve)

    exit_code = cli.run_cli(["blogger", "retry-pending", "--pending-file", str(pending_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["resolved"] == 1
    assert output["remaining"] == 1

    remaining = json.loads(pending_file.read_text(encoding="utf-8"))
    assert len(remaining) == 1
    assert remaining[0]["ref"].endswith("retry-two/")


def test_cli_state_normalize_keys(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    state_file = tmp_path / "user-data" / "state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {"https://v.douyin.com/foo/": {"last_video_id": "video-1", "last_check": "2026-03-28T12:00:00+08:00"}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.normalized")

    exit_code = cli.run_cli(["state", "normalize-keys", "--apply"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["changed_entries"] == 1

    migrated = json.loads(state_file.read_text(encoding="utf-8"))
    assert "MS4w.normalized" in migrated


def test_cli_pending_list_recovers_corrupted_json(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")

    pending_file = tmp_path / "pending.json"
    pending_file.write_text("{bad json", encoding="utf-8")

    exit_code = cli.run_cli(["blogger", "pending", "list", "--pending-file", str(pending_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["total_pending"] == 0
    assert json.loads(pending_file.read_text(encoding="utf-8")) == []
    assert len(list(tmp_path.glob("pending.json.corrupt.*"))) == 1


def test_cli_retry_pending_preserves_new_concurrent_items(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")

    pending_file = tmp_path / "pending.json"
    pending_file.write_text(
        json.dumps(
            [{"index": "0", "ref": "https://v.douyin.com/retry-now/", "code": "invalid_input", "message": "fail"}],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def fake_resolve(self, ref):
        cli._append_pending_items(
            pending_file,
            [
                {
                    "index": "1",
                    "ref": "https://v.douyin.com/new-late/",
                    "code": "invalid_input",
                    "message": "late",
                }
            ],
        )
        return "MS4w.resolved"

    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", fake_resolve)

    exit_code = cli.run_cli(["blogger", "retry-pending", "--pending-file", str(pending_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["resolved"] == 1
    assert output["remaining"] == 1

    remaining = json.loads(pending_file.read_text(encoding="utf-8"))
    assert len(remaining) == 1
    assert remaining[0]["ref"] == "https://v.douyin.com/new-late/"


def test_cli_blogger_export_uses_atomic_write(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.export.atomic")

    cli.run_cli(["blogger", "add", "https://v.douyin.com/test/", "--alias", "atomic"])
    capsys.readouterr()

    calls: list[str] = []
    original_write = cli.write_json_atomic

    def track_write(path, payload):
        calls.append(str(path))
        original_write(path, payload)

    monkeypatch.setattr(cli, "write_json_atomic", track_write)

    export_file = tmp_path / "export-atomic.json"
    exit_code = cli.run_cli(["blogger", "export", "--file", str(export_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["total_bloggers"] == 1
    assert str(export_file) in calls


def test_cli_retry_pending_drops_ref_if_already_in_registry(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")

    ref = "https://v.douyin.com/already-added/"
    pending_file = tmp_path / "pending.json"
    pending_file.write_text(
        json.dumps([{"index": "0", "ref": ref, "code": "invalid_input", "message": "fail"}], ensure_ascii=False),
        encoding="utf-8",
    )

    registry_store = cli.RegistryStore(tmp_path / "user-data" / "bloggers.json")
    registry_store.add(
        blogger_id="MS4w.concurrent.done",
        alias="concurrent-done",
        source_ref=ref,
        tags=[],
    )

    def fake_resolve(self, value):
        raise cli.MonitorError("invalid_input", f"Unable to resolve: {value}")

    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", fake_resolve)

    exit_code = cli.run_cli(["blogger", "retry-pending", "--pending-file", str(pending_file)])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["resolved"] == 0
    assert output["remaining"] == 0

    pending = json.loads(pending_file.read_text(encoding="utf-8"))
    assert pending == []
