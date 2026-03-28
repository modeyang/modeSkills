import json
import sys
from types import SimpleNamespace

import douyin_monitor
from scripts.models import BloggerResult, VideoRecord


def test_legacy_cli_emits_deprecation_to_stderr_and_keeps_stdout_json(monkeypatch, capsys):
    video = VideoRecord(
        video_id="video-1",
        title="hello",
        create_time=1711584000,
        share_url="https://example.com/video-1",
    )
    run_result = SimpleNamespace(
        bloggers=[
            BloggerResult(
                blogger_id="MS4w.test",
                alias="MS4w.test",
                status="success",
                matched_videos=[video],
                new_videos=[video],
            )
        ]
    )

    class DummyService:
        def monitor_latest(self, *, direct_refs, dry_run):
            assert direct_refs == ["MS4w.test"]
            assert dry_run is False
            return run_result

    monkeypatch.setattr(
        douyin_monitor,
        "_build_runtime",
        lambda: (None, SimpleNamespace(), SimpleNamespace(), None, DummyService()),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["douyin_monitor.py", "MS4w.test", "--simple", "--json"],
    )

    douyin_monitor.main()

    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert output["has_new_video"] is True
    assert output["blogger_id"] == "MS4w.test"
    assert "DEPRECATION" in captured.err
    assert "scripts/main.py" in captured.err
    assert "--simple" in captured.err
    assert "--json" in captured.err


def test_legacy_cli_simple_keeps_full_output_when_no_new_video(monkeypatch, capsys):
    run_result = SimpleNamespace(
        bloggers=[
            BloggerResult(
                blogger_id="MS4w.nonew",
                alias="MS4w.nonew",
                status="success",
                matched_videos=[],
                new_videos=[],
            )
        ]
    )

    class DummyService:
        def monitor_latest(self, *, direct_refs, dry_run):
            assert direct_refs == ["MS4w.nonew"]
            assert dry_run is False
            return run_result

    monkeypatch.setattr(
        douyin_monitor,
        "_build_runtime",
        lambda: (None, SimpleNamespace(), SimpleNamespace(), None, DummyService()),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["douyin_monitor.py", "MS4w.nonew", "--simple"],
    )

    douyin_monitor.main()

    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert output["status"] == "success"
    assert output["has_new_video"] is False
    assert output["total_videos"] == 0
    assert "videos" in output
    assert "latest_video" not in output
    assert "DEPRECATION" in captured.err


def test_legacy_cli_batch_output_shape_with_simple_flag(monkeypatch, tmp_path, capsys):
    run_result = SimpleNamespace(
        bloggers=[
            BloggerResult(
                blogger_id="MS4w.batch.a",
                alias="MS4w.batch.a",
                status="success",
                matched_videos=[],
                new_videos=[],
            )
        ]
    )

    class DummyService:
        def monitor_latest(self, *, direct_refs, dry_run):
            assert direct_refs == ["MS4w.batch.a", "MS4w.batch.missing"]
            assert dry_run is False
            return run_result

    batch_file = tmp_path / "batch.json"
    batch_file.write_text(
        json.dumps(["MS4w.batch.a", "MS4w.batch.missing"], ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        douyin_monitor,
        "_build_runtime",
        lambda: (None, SimpleNamespace(), SimpleNamespace(), None, DummyService()),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["douyin_monitor.py", "--batch", str(batch_file), "--simple"],
    )

    douyin_monitor.main()

    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert output["status"] == "success"
    assert output["count"] == 2
    assert len(output["results"]) == 2
    assert output["results"][0]["blogger_id"] == "MS4w.batch.a"
    assert output["results"][0]["status"] == "success"
    assert output["results"][1]["blogger_id"] == "MS4w.batch.missing"
    assert output["results"][1]["status"] == "error"
    assert "DEPRECATION" in captured.err


def test_legacy_cli_status_prints_migration_hint_to_stderr(monkeypatch, capsys):
    class DummyRegistry:
        def find(self, _):
            return None

    class DummyState:
        def get(self, _):
            return {
                "last_seen_video_id": "video-1",
                "last_checked_at": "2026-03-28T12:00:00+08:00",
            }

    monkeypatch.setattr(
        douyin_monitor,
        "_build_runtime",
        lambda: (None, DummyRegistry(), DummyState(), None, SimpleNamespace()),
    )
    monkeypatch.setattr(sys, "argv", ["douyin_monitor.py", "MS4w.test", "--status"])

    douyin_monitor.main()

    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert output["status"] == "success"
    assert output["data"]["last_video_id"] == "video-1"
    assert "state show --blogger MS4w.test" in captured.err
