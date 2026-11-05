import json
import sqlite3

from scripts import cli


def test_cli_default_backend_is_sqlite_with_json_compatibility():
    parser = cli.build_parser()

    assert parser.parse_args(["blogger", "list"]).backend == "sqlite"
    assert parser.parse_args(["--backend", "json", "blogger", "list"]).backend == "json"


def test_cli_blogger_add_and_list(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.test")

    exit_code = cli.run_cli(["blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha", "--sync-days", "0"])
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
        ["--backend", "json", "blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha", "--sync-days", "0"]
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
        ["--backend", "json", "blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha", "--sync-days", "0"]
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

    cli.run_cli(["blogger", "add", "https://v.douyin.com/test/", "--alias", "atomic", "--sync-days", "0"])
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


def test_cli_blogger_add_default_sync_days_is_30():
    parser = cli.build_parser()

    add_args = parser.parse_args(["blogger", "add", "https://v.douyin.com/test/"])
    assert add_args.sync_days == 30

    parse_ref_args = parser.parse_args(["blogger", "parse-ref", "https://v.douyin.com/test/"])
    assert parse_ref_args.sync_days == 30


def test_cli_initial_sync_new_blogger_window_and_save(monkeypatch, tmp_path):
    from datetime import datetime, timedelta
    from types import SimpleNamespace

    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))

    captured: dict = {}

    class FakeService:
        def monitor_range(self, **kwargs):
            captured.update(kwargs)
            br = SimpleNamespace(
                status="success",
                blogger_id="MS4w.new",
                matched_videos=[{"video_id": "v1"}, {"video_id": "v2"}],
                error=None,
            )
            return SimpleNamespace(bloggers=[br])

    class FakeSqlite:
        def __init__(self):
            self.upserts: list[tuple[str, int]] = []

        def blogger_find(self, blogger_id):
            return SimpleNamespace(blogger_id=blogger_id)

        def video_upsert_batch(self, blogger_id, videos):
            self.upserts.append((blogger_id, len(videos)))

    sqlite = FakeSqlite()
    result = cli._initial_sync_new_blogger(FakeService(), sqlite, "MS4w.new", 30)

    # 窗口：[今天 - 29 天, 明天)，含今天；按运行当天的日期推导，避免写死日期后过期
    today = datetime.now().date()
    start = today - timedelta(days=29)
    assert captured["start_date"] == datetime.combine(start, datetime.min.time())
    assert captured["end_date"] == datetime.combine(today + timedelta(days=1), datetime.min.time())
    assert captured["blogger_keys"] == ["MS4w.new"]
    assert result == {"window": f"{start} ~ {today}", "synced_videos": 2}
    assert sqlite.upserts == [("MS4w.new", 2)]


def test_cli_initial_sync_skippable_and_error(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))

    class FakeService:
        def monitor_range(self, **kwargs):
            br = SimpleNamespace(
                status="error",
                blogger_id="MS4w.new",
                matched_videos=[],
                error={"code": "auth_invalid", "message": "cookie expired"},
            )
            return SimpleNamespace(bloggers=[br])

    # sync_days=0 时跳过，不触发任何同步
    called = []

    class NeverService:
        def monitor_range(self, **kwargs):
            called.append(True)
            raise AssertionError("should not be called")

    assert cli._initial_sync_new_blogger(NeverService(), None, "MS4w.new", 0) is None
    assert called == []

    # 同步失败时返回错误信息，且不阻塞（synced_videos=0）
    result = cli._initial_sync_new_blogger(FakeService(), None, "MS4w.new", 30)
    assert result["synced_videos"] == 0
    assert result["error"] == {"code": "auth_invalid", "message": "cookie expired"}


def test_cli_extract_stops_retrying_after_max_failures(monkeypatch, tmp_path, capsys):
    """A video that fails extraction MAX_EXTRACT_FAIL times is marked processed
    (given up) so later runs stop re-attempting it."""
    from scripts.models import VideoRecord

    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.test")

    # Seed a blogger + video directly in sqlite
    store = cli.SQLiteStore(tmp_path / "user-data" / "monitor.db")
    store.blogger_add(
        blogger_id="MS4w.test",
        alias="techalpha",
        source_ref="https://www.douyin.com/user/MS4w.test",
        tags=["投资"],
    )
    store.video_upsert(
        "MS4w.test",
        VideoRecord(
            video_id="video-fail",
            title="failing video",
            create_time=1711584000,
            share_url="https://example.com/video-fail",
        ),
    )

    def fake_extract_video(self, share_url, video_id):
        return {
            "status": "error",
            "video_id": video_id,
            "output_dir": str(tmp_path / "extracted" / video_id),
            "metadata_path": str(tmp_path / "extracted" / video_id / "metadata.json"),
            "transcript_path": None,
            "title": "",
            "url": "",
            "transcribe_status": "error",
        }

    monkeypatch.setattr(
        "scripts.content_extractor.ContentExtractor.extract_video", fake_extract_video
    )

    # First run: fails once, fail_count=1, still unprocessed
    assert cli.run_cli(["monitor", "extract", "--video", "video-fail"]) == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["results"][0]["status"] == "error"
    assert out1["results"][0]["extract_fail_count"] == 1
    assert "stopped" not in out1["results"][0]

    # Fail two more times (2nd + 3rd failure); keep the 3rd run's output
    for i in range(2):
        cli.run_cli(["monitor", "extract", "--video", "video-fail"])
        if i == 0:
            capsys.readouterr()
    out3 = json.loads(capsys.readouterr().out)
    assert out3["results"][0]["extract_fail_count"] == 3
    assert out3["results"][0]["stopped"] is True
    with sqlite3.connect(store.db_path) as connection:
        processed = connection.execute(
            "SELECT processed FROM videos WHERE video_id = ?", ("video-fail",)
        ).fetchone()[0]
    assert processed == 1

    # Next run: video no longer in unprocessed queue
    cli.run_cli(["monitor", "extract", "--all"])
    out4 = json.loads(capsys.readouterr().out)
    assert out4["total"] == 0
