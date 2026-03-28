import json

from scripts import cli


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

    cli.run_cli(["blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha"])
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

    exit_code = cli.run_cli(["monitor", "latest", "--all", "--dry-run"])
    assert exit_code == 0

    output = json.loads(capsys.readouterr().out)
    assert output["summary"]["new_videos"] == 1


def test_cli_state_show_and_clear(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=test")
    monkeypatch.setattr(cli.DouyinClient, "resolve_blogger_id", lambda self, ref: "MS4w.test")

    cli.run_cli(["blogger", "add", "https://v.douyin.com/test/", "--alias", "techalpha"])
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

    exit_code = cli.run_cli(["state", "show", "--blogger", "techalpha"])
    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert "MS4w.test" in output["state"]

    exit_code = cli.run_cli(["state", "clear", "--blogger", "techalpha"])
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
