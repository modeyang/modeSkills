import json
from pathlib import Path

import pytest

from scripts import douyin_client
from scripts.douyin_client import DouyinClient
from scripts.errors import MonitorError


class DummyResponse:
    def __init__(self, *, status_code=200, url="", payload=None, json_error=False):
        self.status_code = status_code
        self.url = url
        self._payload = payload if payload is not None else {}
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("invalid json")
        return self._payload


class DummySession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append({"url": url, "kwargs": kwargs})
        if not self.responses:
            raise RuntimeError("no more dummy responses")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _fixture_payload() -> dict:
    fixture_path = Path(__file__).parent / "fixtures" / "douyin_aweme_post_success.json"
    return json.loads(fixture_path.read_text(encoding="utf-8"))


def test_resolve_douyin_parser_dir_prefers_environment(monkeypatch, tmp_path):
    configured_dir = tmp_path / "configured-parser"
    configured_dir.mkdir()
    media_dir = tmp_path / ".hermes" / "skills" / "media" / "douyin-parser"
    media_dir.mkdir(parents=True)

    monkeypatch.setattr(douyin_client.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("DOUYIN_PARSER_DIR", str(configured_dir))

    assert douyin_client._resolve_douyin_parser_dir() == configured_dir


def test_resolve_douyin_parser_dir_prefers_media_layout(monkeypatch, tmp_path):
    media_dir = tmp_path / ".hermes" / "skills" / "media" / "douyin-parser"
    imports_dir = tmp_path / ".hermes" / "skills" / "openclaw-imports" / "douyin-parser"
    media_dir.mkdir(parents=True)
    imports_dir.mkdir(parents=True)

    monkeypatch.setattr(douyin_client.Path, "home", lambda: tmp_path)
    # Use env var to explicitly select media_dir (sibling dir may exist in dev)
    monkeypatch.setenv("DOUYIN_PARSER_DIR", str(media_dir))

    assert douyin_client._resolve_douyin_parser_dir() == media_dir


def test_resolve_douyin_parser_dir_falls_back_to_openclaw_imports(monkeypatch, tmp_path):
    imports_dir = tmp_path / ".hermes" / "skills" / "openclaw-imports" / "douyin-parser"
    imports_dir.mkdir(parents=True)

    monkeypatch.setattr(douyin_client.Path, "home", lambda: tmp_path)
    # Use env var to explicitly select imports_dir (sibling dir may exist in dev)
    monkeypatch.setenv("DOUYIN_PARSER_DIR", str(imports_dir))

    assert douyin_client._resolve_douyin_parser_dir() == imports_dir


def test_resolve_douyin_parser_dir_lists_missing_paths_without_secrets(monkeypatch, tmp_path):
    configured_dir = tmp_path / "missing-configured-parser"
    media_dir = tmp_path / ".hermes" / "skills" / "media" / "douyin-parser"
    imports_dir = tmp_path / ".hermes" / "skills" / "openclaw-imports" / "douyin-parser"
    # Use a fake project_root so sibling dir does not exist
    fake_project_root = tmp_path / "fake-project"
    fake_project_root.mkdir()

    monkeypatch.setattr(douyin_client.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("DOUYIN_PARSER_DIR", str(configured_dir))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=do-not-leak")

    with pytest.raises(MonitorError) as exc_info:
        douyin_client._resolve_douyin_parser_dir(project_root=fake_project_root)

    message = exc_info.value.message
    assert str(configured_dir) in message
    assert str(media_dir) in message
    assert str(imports_dir) in message
    assert "do-not-leak" not in message


def test_resolve_blogger_from_video_runs_in_discovered_parser_dir(monkeypatch, tmp_path):
    parser_dir = tmp_path / "douyin-parser"
    parser_dir.mkdir()
    captured: dict[str, object] = {}

    monkeypatch.setattr(douyin_client, "_resolve_douyin_parser_dir", lambda: parser_dir)

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return douyin_client.subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(
                {
                    "status": "success",
                    "author_sec_uid": "MS4w.discovered",
                    "author_nickname": "tester",
                    "video_id": "video-1",
                    "title": "hello",
                }
            ),
            stderr="",
        )

    monkeypatch.setattr(douyin_client.subprocess, "run", fake_run)

    result = DouyinClient(cookie="x", user_agent="ua", timeout=10).resolve_blogger_from_video(
        "https://v.douyin.com/example/"
    )

    assert result["sec_uid"] == "MS4w.discovered"
    assert captured["cwd"] == parser_dir
    assert captured["command"] == [
        "uv",
        "run",
        "video-parser",
        "parse",
        "--json",
        "douyin",
        "https://v.douyin.com/example/",
    ]


def test_resolve_blogger_id_passthrough():
    client = DouyinClient(cookie="x", user_agent="ua", timeout=10)
    assert client.resolve_blogger_id("MS4w.foo") == "MS4w.foo"


def test_resolve_blogger_id_from_user_url():
    client = DouyinClient(cookie="x", user_agent="ua", timeout=10)
    resolved = client.resolve_blogger_id("https://www.douyin.com/user/MS4w.testabc?foo=1")
    assert resolved == "MS4w.testabc"


def test_resolve_blogger_id_from_redirect_url():
    session = DummySession(
        [
            DummyResponse(
                status_code=200,
                url="https://www.douyin.com/user/MS4w.redirected?from=share",
            )
        ]
    )
    client = DouyinClient(cookie="x", user_agent="ua", timeout=10, session=session)
    resolved = client.resolve_blogger_id("https://v.douyin.com/redirect/")
    assert resolved == "MS4w.redirected"


def test_resolve_blogger_id_raises_for_unresolved_url():
    session = DummySession([DummyResponse(status_code=200, url="https://www.douyin.com/unknown/path")])
    client = DouyinClient(cookie="x", user_agent="ua", timeout=10, session=session)
    with pytest.raises(MonitorError) as exc:
        client.resolve_blogger_id("https://v.douyin.com/unresolved/")
    assert exc.value.code == "invalid_input"


def test_fetch_blogger_videos_requires_cookie():
    client = DouyinClient(cookie="", user_agent="ua", timeout=10)
    with pytest.raises(MonitorError) as exc:
        client.fetch_blogger_videos("MS4w.test", count=10)
    assert exc.value.code == "auth_missing"


def test_fetch_blogger_videos_handles_auth_invalid():
    session = DummySession([DummyResponse(status_code=401)])
    client = DouyinClient(cookie="sessionid=x", user_agent="ua", timeout=10, session=session)
    with pytest.raises(MonitorError) as exc:
        client.fetch_blogger_videos("MS4w.test", count=10)
    assert exc.value.code == "auth_invalid"


def test_fetch_blogger_videos_handles_upstream_error():
    session = DummySession([DummyResponse(status_code=500)])
    client = DouyinClient(cookie="sessionid=x", user_agent="ua", timeout=10, session=session)
    with pytest.raises(MonitorError) as exc:
        client.fetch_blogger_videos("MS4w.test", count=10)
    assert exc.value.code == "upstream_error"


def test_fetch_blogger_videos_handles_parse_error():
    session = DummySession([DummyResponse(status_code=200, json_error=True)])
    client = DouyinClient(cookie="sessionid=x", user_agent="ua", timeout=10, session=session)
    with pytest.raises(MonitorError) as exc:
        client.fetch_blogger_videos("MS4w.test", count=10)
    assert exc.value.code == "parse_error"


def test_fetch_blogger_videos_handles_missing_aweme_list():
    session = DummySession([DummyResponse(status_code=200, payload={"foo": "bar"})])
    client = DouyinClient(cookie="sessionid=x", user_agent="ua", timeout=10, session=session)
    with pytest.raises(MonitorError) as exc:
        client.fetch_blogger_videos("MS4w.test", count=10)
    assert exc.value.code == "parse_error"


def test_fetch_blogger_videos_success_from_fixture():
    session = DummySession([DummyResponse(status_code=200, payload=_fixture_payload())])
    client = DouyinClient(cookie="sessionid=x", user_agent="ua", timeout=10, session=session)
    videos = client.fetch_blogger_videos("MS4w.test", count=10)
    assert len(videos) == 2
    assert videos[0].video_id == "7613688746688449819"
    assert videos[0].title == "视频标题 A"
    assert videos[0].cover.endswith("cover-a.webp")
