from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import requests

from scripts.video_proxy import VideoProxy


PLAY_URLS = {
    "one": "https://v3.douyinvod.com/play?video_id=one",
    "two": "https://v3.douyinvod.com/play?video_id=two",
    "three": "https://v3.douyinvod.com/play?video_id=three",
}


class FakeResponse:
    def __init__(
        self,
        *,
        text: str = "",
        status_code: int = 200,
        chunks: tuple[bytes, ...] = (),
        headers: dict[str, str] | None = None,
    ) -> None:
        self.text = text
        self.status_code = status_code
        self._chunks = chunks
        self.headers = headers or {}
        self.closed = False
        self.iter_content_calls = 0

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        self.iter_content_calls += 1
        assert chunk_size > 0
        yield from self._chunks

    def close(self) -> None:
        self.closed = True


class FakeSession:
    def __init__(
        self,
        responses: list[FakeResponse] | None = None,
        error: requests.RequestException | None = None,
    ) -> None:
        self.responses = list(responses or [])
        self.error = error
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.closed = False

    def get(self, url: str, **kwargs: object) -> FakeResponse:
        self.calls.append((url, kwargs))
        if self.error is not None:
            raise self.error
        return self.responses.pop(0)

    def close(self) -> None:
        self.closed = True


def router_html(video_id: str) -> str:
    return (
        '<script>window._ROUTER_DATA = {"loaderData":{"video":'
        f'{{"play_addr":{{"uri":"{video_id}","url_list":'
        f'["{PLAY_URLS[video_id]}"]}}}}}}}};</script>'
    )


def create_video_database(path: Path, video_ids: tuple[str, ...] = ("one",)) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE videos (
                video_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                share_url TEXT NOT NULL,
                cover TEXT NOT NULL
            )
            """
        )
        connection.executemany(
            "INSERT INTO videos (video_id, title, share_url, cover) VALUES (?, ?, ?, ?)",
            [
                (
                    video_id,
                    f"Video {video_id}",
                    f"https://www.douyin.com/video/{video_id}",
                    f"cover-{video_id}",
                )
                for video_id in video_ids
            ],
        )


def test_preview_extracts_url_and_reuses_cached_value(tmp_path: Path) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_response = FakeResponse(text=router_html("one"))
    session = FakeSession([page_response])
    cookie_value = "=".join(("session" + "id", "private-test-value"))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: cookie_value,
        session_factory=lambda: session,
        timeout=4.5,
        cache_ttl=60,
        max_cache_entries=2,
    )

    first = proxy.preview("one")
    second = proxy.preview("one")

    assert first == second == {
        "status": "success",
        "video_id": "one",
        "video_url": PLAY_URLS["one"],
        "stream_url": "/api/video_stream/one",
        "title": "Video one",
        "cover": "cover-one",
    }
    assert len(session.calls) == 1
    assert session.calls[0][1]["timeout"] == 4.5
    assert session.calls[0][1]["headers"]["Cookie"] == cookie_value
    assert page_response.closed is True
    assert session.closed is True
    assert session.responses == []


def test_cache_is_ttl_bounded_and_size_bounded(tmp_path: Path) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path, ("one", "two", "three"))
    now = [100.0]
    sessions: list[FakeSession] = []

    def make_session() -> FakeSession:
        video_id = ("one", "two", "three", "one", "one")[len(sessions)]
        session = FakeSession([FakeResponse(text=router_html(video_id))])
        sessions.append(session)
        return session

    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: "",
        session_factory=make_session,
        timeout=3,
        cache_ttl=10,
        max_cache_entries=2,
        clock=lambda: now[0],
    )

    assert proxy.preview("one")["status"] == "success"
    assert proxy.preview("two")["status"] == "success"
    assert proxy.preview("three")["status"] == "success"
    assert proxy.cache_size == 2

    # "one" was the least-recently-used value and was evicted.
    assert proxy.preview("one")["status"] == "success"
    assert len(sessions) == 4

    # The reloaded value is reused inside the TTL, then refreshed after expiry.
    assert proxy.preview("one")["status"] == "success"
    assert len(sessions) == 4
    now[0] = 111.0
    assert proxy.preview("one")["status"] == "success"
    assert len(sessions) == 5
    assert proxy.cache_size <= 2


def test_preview_reports_missing_unavailable_and_timeout_without_secret_leaks(
    tmp_path: Path,
    caplog,
) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path, ("one", "two"))
    secret = "=".join(("session" + "id", "do-not-leak"))
    header_secret = "".join(("Bear", "er do-not-leak"))
    sessions = iter(
        [
            FakeSession([FakeResponse(text="<html>no playable video</html>")]),
            FakeSession(error=requests.Timeout(f"{secret} {header_secret}")),
        ]
    )
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: secret,
        session_factory=lambda: next(sessions),
        timeout=1,
    )

    with caplog.at_level(logging.WARNING):
        missing = proxy.preview("missing")
        unavailable = proxy.preview("one")
        timeout = proxy.preview("two")

    assert missing == {
        "status": "error",
        "code": "video_not_found",
        "message": "Video not found.",
    }
    assert unavailable == {
        "status": "error",
        "code": "video_unavailable",
        "message": "Video URL is unavailable.",
    }
    assert timeout == {
        "status": "error",
        "code": "upstream_timeout",
        "message": "Douyin video request timed out.",
    }
    combined_output = f"{missing} {unavailable} {timeout} {caplog.text}"
    assert secret not in combined_output
    assert header_secret not in combined_output


def test_untrusted_stored_url_is_rejected_without_network_access(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    invalid_urls = (
        "http://www.douyin.com/video/one",
        "https://douyin.com.untrusted.example/video/one",
        "https://untrusted.example/video/one",
    )

    for share_url in invalid_urls:
        with sqlite3.connect(db_path) as connection:
            connection.execute(
                "UPDATE videos SET share_url = ? WHERE video_id = ?",
                (share_url, "one"),
            )
        session = FakeSession([FakeResponse(text="<html>unavailable</html>")])
        proxy = VideoProxy(
            db_path=db_path,
            cookie_loader=lambda: "private-test-value",
            session_factory=lambda: session,
        )

        assert proxy.preview("one") == {
            "status": "error",
            "code": "video_unavailable",
            "message": "Video URL is unavailable.",
        }
        assert session.calls == []


def test_stream_follows_allowlisted_redirect(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_session = FakeSession([FakeResponse(text=router_html("one"))])
    redirect_response = FakeResponse(
        status_code=302,
        chunks=(b"must-not-stream",),
        headers={"location": PLAY_URLS["one"], "content-type": "video/mp4"},
    )
    final_response = FakeResponse(
        chunks=(b"video-bytes",),
        headers={"content-type": "video/mp4"},
    )
    stream_session = FakeSession([redirect_response, final_response])
    sessions = iter((page_session, stream_session))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: "",
        session_factory=lambda: next(sessions),
    )

    result = proxy.open_stream("one")

    assert result["status"] == "success"
    assert result["content_type"] == "video/mp4"
    assert list(result["chunks"]) == [b"video-bytes"]
    assert stream_session.calls[0][1]["allow_redirects"] is False
    assert redirect_response.iter_content_calls == 0
    assert redirect_response.closed is True
    # Second call follows the validated redirect
    assert stream_session.calls[1][0] == PLAY_URLS["one"]
    assert stream_session.calls[1][1]["allow_redirects"] is False


def test_stream_rejects_non_allowlisted_redirect(tmp_path: Path) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_session = FakeSession([FakeResponse(text=router_html("one"))])
    redirect_response = FakeResponse(
        status_code=302,
        chunks=(b"must-not-stream",),
        headers={"location": "https://evil.example.com/steal", "content-type": "video/mp4"},
    )
    stream_session = FakeSession([redirect_response])
    sessions = iter((page_session, stream_session))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: "",
        session_factory=lambda: next(sessions),
    )

    result = proxy.open_stream("one")

    assert result == {
        "status": "error",
        "code": "video_unavailable",
        "message": "Video URL is unavailable.",
    }
    assert stream_session.calls[0][1]["allow_redirects"] is False
    assert redirect_response.iter_content_calls == 0
    assert redirect_response.closed is True
    assert stream_session.closed is True
    assert len(stream_session.calls) == 1


def test_stream_rejects_non_video_content_and_closes_upstream(tmp_path: Path) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_session = FakeSession([FakeResponse(text=router_html("one"))])
    html_response = FakeResponse(
        chunks=(b"<html>not video</html>",),
        headers={"content-type": "text/html; charset=utf-8"},
    )
    stream_session = FakeSession([html_response])
    sessions = iter((page_session, stream_session))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: "",
        session_factory=lambda: next(sessions),
    )

    result = proxy.open_stream("one")

    assert result == {
        "status": "error",
        "code": "video_unavailable",
        "message": "Video URL is unavailable.",
    }
    assert html_response.iter_content_calls == 0
    assert html_response.closed is True
    assert stream_session.closed is True


def test_stream_closes_response_and_session_in_finally(tmp_path: Path) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_session = FakeSession([FakeResponse(text=router_html("one"))])
    stream_response = FakeResponse(
        chunks=(b"abc", b"", b"def"),
        headers={"content-type": "video/mp4", "content-length": "6"},
    )
    stream_session = FakeSession([stream_response])
    sessions = iter((page_session, stream_session))
    cookie_value = "=".join(("session" + "id", "stream-safety-value"))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: cookie_value,
        session_factory=lambda: next(sessions),
    )

    result = proxy.open_stream("one")

    assert result["status"] == "success"
    assert result["content_type"] == "video/mp4"
    assert result["content_length"] == "6"
    assert b"".join(result["chunks"]) == b"abcdef"
    assert page_session.calls[0][1]["headers"]["Cookie"] == cookie_value
    assert "Cookie" not in stream_session.calls[0][1]["headers"]
    assert stream_response.closed is True
    assert stream_session.closed is True


def test_stream_forwards_range_header_and_returns_partial_content(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_session = FakeSession([FakeResponse(text=router_html("one"))])
    partial_response = FakeResponse(
        status_code=206,
        chunks=(b"def",),
        headers={
            "content-type": "video/mp4",
            "content-length": "3",
            "content-range": "bytes 3-5/6",
        },
    )
    stream_session = FakeSession([partial_response])
    sessions = iter((page_session, stream_session))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: "",
        session_factory=lambda: next(sessions),
    )

    result = proxy.open_stream("one", range_header="bytes=3-5")

    assert result["status"] == "success"
    assert result["status_code"] == 206
    assert result["content_range"] == "bytes 3-5/6"
    assert result["accept_ranges"] == "bytes"
    assert list(result["chunks"]) == [b"def"]
    sent_headers = stream_session.calls[0][1]["headers"]
    assert sent_headers["Range"] == "bytes=3-5"


def test_stream_without_range_header_omits_range(tmp_path: Path) -> None:
    db_path = tmp_path / "monitor.db"
    create_video_database(db_path)
    page_session = FakeSession([FakeResponse(text=router_html("one"))])
    full_response = FakeResponse(
        chunks=(b"abcdef",),
        headers={"content-type": "video/mp4", "content-length": "6"},
    )
    stream_session = FakeSession([full_response])
    sessions = iter((page_session, stream_session))
    proxy = VideoProxy(
        db_path=db_path,
        cookie_loader=lambda: "",
        session_factory=lambda: next(sessions),
    )

    result = proxy.open_stream("one")

    assert result["status"] == "success"
    assert result["status_code"] == 200
    assert result["content_range"] is None
    assert "Range" not in stream_session.calls[0][1]["headers"]
