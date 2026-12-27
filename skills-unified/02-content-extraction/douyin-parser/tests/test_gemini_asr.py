from __future__ import annotations

import io
import json
import os
import socket
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from video_parser import cli as video_cli
from video_parser import core, gemini_asr
from video_parser.douyin_processor import DouyinProcessor
from video_parser.skill_runner import main as skill_main


def _make_response(
    status_code: int = 200,
    *,
    json_body: dict | None = None,
    headers: dict[str, str] | None = None,
    text: str = "",
    chunks: list[bytes] | None = None,
) -> Mock:
    resp = Mock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = text or (json.dumps(json_body) if json_body is not None else "")
    resp.json.return_value = json_body if json_body is not None else {}
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"HTTP {status_code}")
    resp.iter_content.return_value = chunks or []
    resp.__enter__ = Mock(return_value=resp)
    resp.__exit__ = Mock(return_value=False)
    return resp


class GeminiKeyResolutionTests(unittest.TestCase):
    def test_key_priority_and_no_environ_pollution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project_dir = root / "skill"
            project_dir.mkdir()
            dotenv_file = project_dir / ".env"
            agent_env_file = root / "agents_env"

            agent_env_file.write_text(
                'OTHER_SECRET="should_not_leak"\nexport GEMINI_API_KEY="from-agent-env"\n',
                encoding="utf-8",
            )
            dotenv_file.write_text(
                "UNRELATED_KEY=abc\nGEMINI_API_KEY='from-dotenv'\n",
                encoding="utf-8",
            )

            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(
                    gemini_asr.resolve_gemini_api_key(project_dir, agent_env_file),
                    "from-dotenv",
                )
                self.assertNotIn("GEMINI_API_KEY", os.environ)
                self.assertNotIn("OTHER_SECRET", os.environ)
                self.assertNotIn("UNRELATED_KEY", os.environ)

                dotenv_file.write_text("UNRELATED_KEY=abc\n", encoding="utf-8")
                self.assertEqual(
                    gemini_asr.resolve_gemini_api_key(project_dir, agent_env_file),
                    "from-agent-env",
                )
                self.assertNotIn("GEMINI_API_KEY", os.environ)
                self.assertNotIn("OTHER_SECRET", os.environ)

            with patch.dict(os.environ, {"GEMINI_API_KEY": "from-environ"}, clear=True):
                self.assertEqual(
                    gemini_asr.resolve_gemini_api_key(project_dir, agent_env_file),
                    "from-environ",
                )

    def test_parse_env_assignment_strips_unquoted_comments(self) -> None:
        self.assertEqual(
            gemini_asr.parse_env_assignment('GEMINI_API_KEY="" # disabled'),
            ("GEMINI_API_KEY", ""),
        )
        self.assertEqual(
            gemini_asr.parse_env_assignment("FOO=bar # inline comment"),
            ("FOO", "bar"),
        )
        self.assertEqual(
            gemini_asr.parse_env_assignment('FOO="bar#baz" # trailing'),
            ("FOO", "bar#baz"),
        )


class GeminiASRClientTests(unittest.TestCase):
    def test_inline_transcribe_uses_mobile_ua_ffmpeg_and_filters_thought(self) -> None:
        media_resp = _make_response(
            200,
            headers={"Content-Type": "video/mp4; charset=binary"},
            chunks=[b"fake-mp4-bytes"],
        )
        gen_resp = _make_response(
            200,
            json_body={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"thought": True, "text": "内部思考不应输出"},
                                {"text": "第一句。"},
                                {"text": "第二句。"},
                            ]
                        }
                    }
                ]
            },
        )

        def fake_subprocess_run(cmd, **kwargs):
            Path(cmd[-1]).write_bytes(b"fake-mp3")
            return Mock(returncode=0, stderr="")

        with gemini_asr.GeminiASRClient("secret-key-xyz", model="gemini-flash-latest") as client, \
             patch("video_parser.gemini_asr.requests.get", return_value=media_resp) as mock_get, \
             patch.object(requests.Session, "post", return_value=gen_resp) as mock_post, \
             patch("video_parser.gemini_asr.shutil.which", return_value="/opt/homebrew/bin/ffmpeg"), \
             patch("video_parser.gemini_asr.subprocess.run", side_effect=fake_subprocess_run) as mock_run:
            text, used_model = client.transcribe_video_url("https://example.com/v.mp4")

        self.assertEqual(text, "第一句。第二句。")
        self.assertEqual(used_model, "gemini-flash-latest")

        get_kwargs = mock_get.call_args.kwargs
        self.assertTrue(get_kwargs["allow_redirects"])
        self.assertIn("iPhone", get_kwargs["headers"]["User-Agent"])

        ffmpeg_cmd = mock_run.call_args.args[0]
        self.assertIn("-nostdin", ffmpeg_cmd)
        self.assertIn("16000", ffmpeg_cmd)
        self.assertIn("1", ffmpeg_cmd)
        self.assertIs(mock_run.call_args.kwargs["stdin"], gemini_asr.subprocess.DEVNULL)

        post_url = mock_post.call_args.args[0]
        post_headers = mock_post.call_args.kwargs["headers"]
        post_json = mock_post.call_args.kwargs["json"]
        self.assertNotIn("secret-key-xyz", post_url)
        self.assertEqual(post_headers["x-goog-api-key"], "secret-key-xyz")
        parts = post_json["contents"][0]["parts"]
        self.assertIn("inline_data", parts[1])

    def test_large_audio_uses_files_api_polls_and_always_deletes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, gemini_asr.GeminiASRClient("secret-key-abc", inline_max_bytes=4) as client:
            audio = Path(tmp) / "big.mp3"
            audio.write_bytes(b"0123456789")

            start_resp = _make_response(
                200,
                headers={"X-Goog-Upload-URL": "https://upload.example/session-1"},
            )
            upload_resp = _make_response(
                200,
                json_body={
                    "file": {
                        "name": "files/test123",
                        "uri": "https://generativelanguage.googleapis.com/v1beta/files/test123",
                        "state": "PROCESSING",
                    }
                },
            )
            poll_resp = _make_response(
                200,
                json_body={
                    "name": "files/test123",
                    "uri": "https://generativelanguage.googleapis.com/v1beta/files/test123",
                    "state": "ACTIVE",
                },
            )
            gen_ok = _make_response(
                200,
                json_body={"candidates": [{"content": {"parts": [{"text": "大文件转写成功"}]}}]},
            )
            del_resp = _make_response(200)

            with patch.object(
                requests.Session,
                "post",
                side_effect=[start_resp, upload_resp, gen_ok],
            ), patch.object(
                requests.Session,
                "get",
                return_value=poll_resp,
            ) as mock_get, patch.object(
                requests.Session,
                "delete",
                return_value=del_resp,
            ) as mock_del, patch("video_parser.gemini_asr.time.sleep"):
                text, used_model = client.transcribe_audio_file(audio, "audio/mpeg")

            self.assertEqual(text, "大文件转写成功")
            self.assertEqual(used_model, "gemini-flash-latest")
            mock_get.assert_called_once()
            mock_del.assert_called_once()
            self.assertTrue(mock_del.call_args.args[0].endswith("/v1beta/files/test123"))

            gen_fail = _make_response(
                403,
                json_body={"error": {"status": "PERMISSION_DENIED", "message": "denied secret-key-abc"}},
            )
            with patch.object(
                requests.Session,
                "post",
                side_effect=[start_resp, upload_resp, gen_fail],
            ), patch.object(
                requests.Session,
                "get",
                return_value=poll_resp,
            ), patch.object(
                requests.Session,
                "delete",
                return_value=del_resp,
            ) as mock_del_err, patch("video_parser.gemini_asr.time.sleep"):
                with self.assertRaises(gemini_asr.GeminiASRError) as ctx:
                    client.transcribe_audio_file(audio, "audio/mpeg")

            self.assertNotIn("secret-key-abc", str(ctx.exception))
            mock_del_err.assert_called_once()

    def test_model_fallback_on_404_and_429_but_fast_fail_on_401(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, gemini_asr.GeminiASRClient("secret-401-key", inline_max_bytes=1024) as client:
            audio = Path(tmp) / "small.mp3"
            audio.write_bytes(b"abc")

            r404 = _make_response(404, json_body={"error": {"status": "NOT_FOUND", "message": "gone"}})
            r429 = _make_response(429, json_body={"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota"}})
            r200 = _make_response(200, json_body={"candidates": [{"content": {"parts": [{"text": "fallback ok"}]}}]})

            with patch.object(requests.Session, "post", side_effect=[r404, r429, r200]) as mock_post:
                text, used = client.transcribe_audio_file(
                    audio,
                    "audio/mpeg",
                    models=["m1", "m2", "m3"],
                )
            self.assertEqual((text, used), ("fallback ok", "m3"))
            self.assertEqual(mock_post.call_count, 3)

            r401 = _make_response(
                401,
                json_body={"error": {"status": "UNAUTHENTICATED", "message": "bad key secret-401-key"}},
            )
            with patch.object(requests.Session, "post", return_value=r401) as mock_post_401:
                with self.assertRaises(gemini_asr.GeminiASRError) as ctx:
                    client.transcribe_audio_file(audio, "audio/mpeg", models=["m1", "m2"])
            self.assertEqual(mock_post_401.call_count, 1)
            self.assertNotIn("secret-401-key", str(ctx.exception))

    def test_without_ffmpeg_errors_for_video_and_passes_through_audio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, gemini_asr.GeminiASRClient("k") as client:
            media = Path(tmp) / "media.bin"
            out = Path(tmp) / "audio.mp3"
            media.write_bytes(b"data")

            with patch("video_parser.gemini_asr.shutil.which", return_value=None):
                with self.assertRaises(RuntimeError) as ctx:
                    client.extract_audio(media, out, "video/mp4")
                self.assertIn("ffmpeg", str(ctx.exception))

                passthrough, mime = client.extract_audio(media, out, "audio/mpeg; charset=binary")
                self.assertEqual(passthrough, media)
                self.assertEqual(mime, "audio/mpeg")

    def test_error_redaction_before_truncation_and_bad_json_fallback(self) -> None:
        secret = "AQ.secret_boundary_1234567890_ABCDEF"
        padded = "x" * 290 + secret + " tail"
        err_resp = _make_response(
            401,
            json_body={"error": {"status": "UNAUTHENTICATED", "message": padded}},
        )
        extracted = gemini_asr._extract_error_message(err_resp, secret)
        self.assertNotIn("AQ.secret", extracted)
        self.assertIn("<REDACTED>", extracted)

        with tempfile.TemporaryDirectory() as tmp, gemini_asr.GeminiASRClient(secret, inline_max_bytes=1024) as client:
            audio = Path(tmp) / "a.mp3"
            audio.write_bytes(b"abc")

            bad_json_resp = _make_response(200, text=f"<html>bad {secret}</html>")
            bad_json_resp.json.side_effect = ValueError("not json")
            ok_resp = _make_response(200, json_body={"candidates": [{"content": {"parts": [{"text": "recovered"}]}}]})

            with patch.object(requests.Session, "post", side_effect=[bad_json_resp, ok_resp]):
                text, used = client.transcribe_audio_file(audio, "audio/mpeg", models=["m1", "m2"])
            self.assertEqual((text, used), ("recovered", "m2"))

            r503 = _make_response(503, json_body={"error": {"status": "UNAVAILABLE", "message": "busy"}})
            with patch.object(requests.Session, "post", side_effect=[r503, r503, ok_resp]) as mock_post, \
                 patch("video_parser.gemini_asr.time.sleep") as mock_sleep:
                text2, used2 = client.transcribe_audio_file(audio, "audio/mpeg", models=["m1", "m2"])
            self.assertEqual((text2, used2), ("recovered", "m2"))
            self.assertEqual(mock_post.call_count, 3)
            mock_sleep.assert_called_once()

            with patch.object(
                requests.Session,
                "post",
                side_effect=[requests.ReadTimeout("slow"), ok_resp],
            ) as mock_rt, patch("video_parser.gemini_asr.time.sleep") as mock_sleep_rt:
                text3, used3 = client.transcribe_audio_file(audio, "audio/mpeg", models=["m1", "m2"])
            self.assertEqual((text3, used3), ("recovered", "m2"))
            self.assertEqual(mock_rt.call_count, 2)
            mock_sleep_rt.assert_not_called()

    def test_upload_file_cleans_up_on_missing_uri_failed_missing_state_and_poll_error(self) -> None:
        start_resp = _make_response(200, headers={"X-Goog-Upload-URL": "https://upload.example/s"})
        cases = [
            (
                "missing_uri",
                _make_response(200, json_body={"file": {"name": "files/u1", "state": "ACTIVE"}}),
                None,
            ),
            (
                "failed_state",
                _make_response(200, json_body={"file": {"name": "files/u2", "uri": "u", "state": "PROCESSING"}}),
                _make_response(200, json_body={"name": "files/u2", "uri": "u", "state": "FAILED"}),
            ),
            (
                "missing_state",
                _make_response(200, json_body={"file": {"name": "files/u3", "uri": "u", "state": "PROCESSING"}}),
                _make_response(200, json_body={"name": "files/u3", "uri": "u"}),
            ),
            (
                "poll_network_err",
                _make_response(200, json_body={"file": {"name": "files/u4", "uri": "u", "state": "PROCESSING"}}),
                requests.ConnectionError("dropped"),
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp, gemini_asr.GeminiASRClient("k-upload", inline_max_bytes=1) as client:
            audio = Path(tmp) / "big.mp3"
            audio.write_bytes(b"123456")
            for label, up_resp, poll_effect in cases:
                with self.subTest(case=label):
                    get_kwargs = {"side_effect": poll_effect} if isinstance(poll_effect, Exception) else {"return_value": poll_effect}
                    with patch.object(requests.Session, "post", side_effect=[start_resp, up_resp]), \
                         patch.object(requests.Session, "get", **get_kwargs), \
                         patch.object(requests.Session, "delete", return_value=_make_response(200)) as mock_del, \
                         patch("video_parser.gemini_asr.time.sleep"):
                        with self.assertRaises(gemini_asr.GeminiASRError):
                            client._upload_file(audio, "audio/mpeg")
                    mock_del.assert_called_once()

    def test_download_media_rejects_html_json_empty_and_oversized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, gemini_asr.GeminiASRClient("k-dl", max_media_bytes=5) as client:
            out = Path(tmp) / "m.bin"
            for label, resp in [
                ("html", _make_response(200, headers={"Content-Type": "text/html"}, chunks=[b"x"])),
                ("json", _make_response(200, headers={"Content-Type": "application/json"}, chunks=[b"{}"])),
                ("empty", _make_response(200, headers={"Content-Type": "video/mp4"}, chunks=[])),
                ("oversized", _make_response(200, headers={"Content-Type": "video/mp4"}, chunks=[b"123456"])),
            ]:
                with self.subTest(case=label):
                    with patch("video_parser.gemini_asr.requests.get", return_value=resp):
                        with self.assertRaises(gemini_asr.GeminiASRError):
                            client.download_media("https://example.com/v.mp4", out)

    def test_ipv4_first_connection_prefers_ipv4_budget_and_preserves_timeout(self) -> None:
        attempted: list[tuple] = []
        created_socks: list = []
        v6_a = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", 443, 0, 0))
        v6_b = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::2", 443, 0, 0))
        v4_a = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.217.1.1", 443))

        class FakeSock:
            def __init__(self, af, socktype, proto):
                self.af = af
                self.closed = False
                self.timeout = None
                created_socks.append(self)

            def setsockopt(self, *args):
                pass

            def settimeout(self, t):
                self.timeout = t

            def bind(self, sa):
                pass

            def connect(self, sa):
                attempted.append((self.af, sa[0], self.timeout))
                if self.af == socket.AF_INET and mode == "v4_timeout_v6_ok":
                    raise OSError("v4 unreachable")
                if mode == "v4_timeout_v6_refused":
                    if self.af == socket.AF_INET:
                        raise TimeoutError("v4 timed out")
                    raise ConnectionRefusedError("v6 refused")

            def close(self):
                self.closed = True

        mode = "ok"
        with patch("video_parser.gemini_asr.socket.getaddrinfo", return_value=[v6_a, v6_b, v4_a]), \
             patch("video_parser.gemini_asr.socket.socket", side_effect=FakeSock):
            sock = gemini_asr._create_ipv4_first_connection(("[generativelanguage.googleapis.com]", 443), timeout=5.0)
        self.assertEqual(sock.af, socket.AF_INET)
        self.assertEqual(attempted[0][:2], (socket.AF_INET, "172.217.1.1"))
        self.assertFalse(sock.closed)

        attempted.clear()
        created_socks.clear()
        mode = "v4_timeout_v6_ok"
        with patch("video_parser.gemini_asr.socket.getaddrinfo", return_value=[v6_a, v4_a]), \
             patch("video_parser.gemini_asr.socket.socket", side_effect=FakeSock):
            sock2 = gemini_asr._create_ipv4_first_connection(("generativelanguage.googleapis.com", 443), timeout=5.0)
        self.assertEqual(sock2.af, socket.AF_INET6)
        self.assertTrue(created_socks[0].closed)
        self.assertEqual([a[:2] for a in attempted], [(socket.AF_INET, "172.217.1.1"), (socket.AF_INET6, "2001:db8::1")])

        attempted.clear()
        created_socks.clear()
        mode = "v4_timeout_v6_refused"
        with patch("video_parser.gemini_asr.socket.getaddrinfo", return_value=[v6_a, v4_a]), \
             patch("video_parser.gemini_asr.socket.socket", side_effect=FakeSock):
            with self.assertRaises(TimeoutError):
                gemini_asr._create_ipv4_first_connection(("generativelanguage.googleapis.com", 443), timeout=5.0)
        self.assertTrue(all(s.closed for s in created_socks))

        with patch("video_parser.gemini_asr.socket.getaddrinfo", return_value=[]):
            with self.assertRaises(OSError):
                gemini_asr._create_ipv4_first_connection(("empty.example", 443), timeout=5.0)

        from urllib3.exceptions import ConnectTimeoutError

        conn = gemini_asr._IPv4FirstHTTPSConnection("example.com", 443, timeout=5.0)
        with patch("video_parser.gemini_asr._create_ipv4_first_connection", side_effect=TimeoutError("boom")):
            with self.assertRaises(ConnectTimeoutError):
                conn._new_conn()

    def test_defaults_adapter_timeout_and_prompt_contract(self) -> None:
        from urllib3 import poolmanager as urllib3_pm
        from urllib3.util import connection as urllib3_conn

        self.assertEqual(gemini_asr.DEFAULT_GEMINI_MODEL, "gemini-flash-latest")
        self.assertEqual(
            gemini_asr.GEMINI_MODEL_FALLBACK_LIST,
            ("gemini-flash-latest", "gemini-3.5-flash-lite", "gemini-flash-lite-latest"),
        )
        before_fn = urllib3_conn.allowed_gai_family
        global_pools = dict(urllib3_pm.pool_classes_by_scheme)
        with gemini_asr.GeminiASRClient("k-cfg") as client:
            self.assertEqual(client.timeout, (5.0, 90.0))
            adapter = client._session.get_adapter("https://generativelanguage.googleapis.com")
            self.assertIsInstance(adapter, gemini_asr._IPv4FirstHTTPAdapter)
            self.assertIs(adapter.poolmanager.pool_classes_by_scheme["http"], gemini_asr._IPv4FirstHTTPConnectionPool)
            self.assertIs(adapter.poolmanager.pool_classes_by_scheme["https"], gemini_asr._IPv4FirstHTTPSConnectionPool)
            self.assertIs(urllib3_conn.allowed_gai_family, before_fn)
            self.assertEqual(urllib3_pm.pool_classes_by_scheme, global_pools)

        prompt = gemini_asr.DEFAULT_TRANSCRIPTION_PROMPT
        for phrase in ("简体中文", "同音识别错误", "技术术语", "避免不必要的繁简混排", "严禁脑补"):
            self.assertIn(phrase, prompt)


class ProviderRoutingTests(unittest.TestCase):
    def test_auto_prefers_gemini_and_falls_back_to_dashscope(self) -> None:
        with patch("video_parser.core.resolve_gemini_api_key", return_value="g-key"), \
             patch.dict(os.environ, {"DASHSCOPE_API_KEY": "d-key", "DOUYIN_ASR_PROVIDER": "auto"}, clear=False):
            with patch("video_parser.core._transcribe_with_gemini", return_value=("g-text", "gemini-3.5-flash-lite")) as g_fn, \
                 patch("video_parser.core._transcribe_with_dashscope") as d_fn:
                res = core.transcribe_douyin("https://cdn.example/video.mp4")
            self.assertEqual(res["asr_provider"], "gemini")
            self.assertEqual(res["model"], "gemini-3.5-flash-lite")
            self.assertEqual(res["text"], "g-text")
            g_fn.assert_called_once()
            d_fn.assert_not_called()

            with patch("video_parser.core._transcribe_with_gemini", side_effect=gemini_asr.GeminiASRError("boom")), \
                 patch("video_parser.core._transcribe_with_dashscope", return_value=("d-text", "fun-asr")) as d_fn2:
                res_fb = core.transcribe_douyin("https://cdn.example/video.mp4")
            self.assertEqual(res_fb["asr_provider"], "dashscope")
            self.assertEqual(res_fb["model"], "fun-asr")
            self.assertEqual(res_fb["text"], "d-text")
            self.assertIn("gemini: boom", res_fb["fallback_reason"])
            d_fn2.assert_called_once()

            with patch("video_parser.core._transcribe_with_gemini", side_effect=RuntimeError("g-err")), \
                 patch("video_parser.core._transcribe_with_dashscope", side_effect=RuntimeError("d-err")):
                with self.assertRaises(RuntimeError) as both_err:
                    core.transcribe_douyin("https://cdn.example/video.mp4")
            self.assertIn("g-err", str(both_err.exception))
            self.assertIn("d-err", str(both_err.exception))

    def test_explicit_provider_and_model_inference(self) -> None:
        with patch("video_parser.core.resolve_gemini_api_key", return_value="g-key"), \
             patch.dict(os.environ, {"DASHSCOPE_API_KEY": "d-key", "DOUYIN_ASR_PROVIDER": "auto"}, clear=False):
            with patch("video_parser.core._transcribe_with_gemini", side_effect=RuntimeError("g-fail")), \
                 patch("video_parser.core._transcribe_with_dashscope") as d_fn:
                with self.assertRaises(RuntimeError):
                    core.transcribe_douyin("https://cdn.example/video.mp4", provider="gemini")
            d_fn.assert_not_called()

            with patch("video_parser.core._transcribe_with_gemini") as g_fn, \
                 patch("video_parser.core._transcribe_with_dashscope", return_value=("d-text", "fun-asr")) as d_fn2:
                res = core.transcribe_douyin("https://cdn.example/video.mp4", provider="dashscope")
            self.assertEqual(res["asr_provider"], "dashscope")
            g_fn.assert_not_called()
            d_fn2.assert_called_once()

            with patch("video_parser.core._transcribe_with_gemini") as g_fn2, \
                 patch("video_parser.core._transcribe_with_dashscope", return_value=("d-text", "fun-asr-mtl")) as d_fn3:
                res_inf = core.transcribe_douyin("https://cdn.example/video.mp4", model="fun-asr-mtl")
            self.assertEqual(res_inf["asr_provider"], "dashscope")
            g_fn2.assert_not_called()
            d_fn3.assert_called_once()

    def test_both_keys_missing_raises_clear_error(self) -> None:
        with patch("video_parser.gemini_asr.PROJECT_ROOT", Path("/nonexistent-douyin-test-root")), \
             patch("video_parser.gemini_asr.DEFAULT_AGENT_ENV_PATH", Path("/nonexistent-douyin-test-env")), \
             patch.dict(os.environ, {"DASHSCOPE_API_KEY": "", "GEMINI_API_KEY": "", "DOUYIN_ASR_PROVIDER": "auto"}, clear=False):
            with self.assertRaises(ValueError) as ctx:
                core.transcribe_douyin("https://cdn.example/video.mp4")
            self.assertIn("GEMINI_API_KEY", str(ctx.exception))

    def test_dashscope_arrearage_fails_fast_without_retry_or_model_loop(self) -> None:
        fake_ds = Mock()
        task_resp = Mock(output=None, code="Arrearage", message="Access denied, account is overdue.")
        fake_ds.audio.asr.Transcription.async_call.return_value = task_resp

        with patch("video_parser.douyin_processor.DouyinProcessor._load_dashscope", return_value=fake_ds), \
             patch("time.sleep") as mock_sleep:
            with self.assertRaises(Exception) as ctx:
                core._transcribe_with_dashscope("https://cdn.example/video.mp4", None, "d-key")

        self.assertIn("Arrearage", str(ctx.exception))
        self.assertEqual(fake_ds.audio.asr.Transcription.async_call.call_count, 1)
        mock_sleep.assert_not_called()

        proc = DouyinProcessor("")
        proc._dashscope = fake_ds
        with patch("time.sleep") as mock_sleep_2:
            with self.assertRaises(Exception):
                proc.extract_text_from_video_url("https://cdn.example/video.mp4")
        self.assertEqual(fake_ds.audio.asr.Transcription.async_call.call_count, 2)
        mock_sleep_2.assert_not_called()

        # 带空格 AccessDenied（无 overdue）且 message 同时含 model，也必须立即中止
        denied_resp = Mock(output=None, code="AccessDenied.Unpurchased", message="Access denied for model fun-asr.")
        fake_ds.audio.asr.Transcription.async_call.return_value = denied_resp
        fake_ds.audio.asr.Transcription.async_call.reset_mock()
        with patch("video_parser.douyin_processor.DouyinProcessor._load_dashscope", return_value=fake_ds), \
             patch("time.sleep") as mock_sleep_3:
            with self.assertRaises(Exception) as ctx3:
                core._transcribe_with_dashscope("https://cdn.example/video.mp4", None, "d-key")
        self.assertIn("AccessDenied", str(ctx3.exception))
        self.assertEqual(fake_ds.audio.asr.Transcription.async_call.call_count, 1)
        mock_sleep_3.assert_not_called()

    def test_gemini_model_and_base_url_env_override_and_cli_provider(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text(
                "GEMINI_ASR_MODEL=gemini-3.5-flash\nGEMINI_API_BASE_URL=https://proxy.example/\n",
                encoding="utf-8",
            )
            with patch("video_parser.gemini_asr.PROJECT_ROOT", root), \
                 patch.dict(os.environ, {"GEMINI_ASR_MODEL": "", "GEMINI_API_BASE_URL": ""}, clear=False), \
                 patch("video_parser.core.GeminiASRClient") as mock_cls:
                mock_cls.return_value.__enter__.return_value = mock_cls.return_value
                mock_cls.return_value.transcribe_video_url.return_value = ("ok", "gemini-3.5-flash")
                text, used = core._transcribe_with_gemini("https://cdn.example/v.mp4", None, "g-key")
                self.assertEqual((text, used), ("ok", "gemini-3.5-flash"))
                mock_cls.return_value.transcribe_video_url.assert_called_once_with(
                    "https://cdn.example/v.mp4",
                    models=["gemini-3.5-flash"],
                )
                with gemini_asr.GeminiASRClient("g-key") as client:
                    self.assertEqual(client.base_url, "https://proxy.example")

        output = io.StringIO()
        with patch(
            "video_parser.cli.transcribe_douyin",
            return_value={
                "status": "success",
                "platform": "douyin",
                "asr_provider": "gemini",
                "model": "gemini-3.5-flash-lite",
                "text": "cli-ok",
            },
        ) as mock_cli_tr, redirect_stdout(output):
            code = video_cli.main(["transcribe", "douyin", "https://cdn.example/v.mp4", "--provider", "gemini"])
        self.assertEqual(code, 0)
        self.assertIn("gemini", output.getvalue())
        mock_cli_tr.assert_called_once_with("https://cdn.example/v.mp4", None, provider="gemini")

    def test_skill_runner_passes_provider_and_preserves_json_fields(self) -> None:
        parse_payload = {
            "status": "success",
            "platform": "douyin",
            "type": "video",
            "video_id": "v1",
            "title": "t",
            "caption": "c",
            "url": "https://cdn.example/v.mp4",
        }
        transcribe_payload = {
            "status": "success",
            "platform": "douyin",
            "type": "transcription",
            "asr_provider": "gemini",
            "model": "gemini-3.5-flash-lite",
            "text": "转写内容",
        }
        output = io.StringIO()
        with patch("video_parser.core.parse_douyin_link", return_value=parse_payload), \
             patch("video_parser.core.transcribe_douyin", return_value=transcribe_payload) as mock_tr, \
             redirect_stdout(output):
            code = skill_main(["--input", "https://v.douyin.com/demo/", "--mode", "auto", "--provider", "gemini"])

        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["status"], "success")
        self.assertEqual(payload["transcribe_status"], "success")
        self.assertEqual(payload["asr_provider"], "gemini")
        self.assertEqual(payload["model"], "gemini-3.5-flash-lite")
        self.assertEqual(payload["text"], "转写内容")
        mock_tr.assert_called_once_with("https://cdn.example/v.mp4", None, provider="gemini")


if __name__ == "__main__":
    unittest.main()
