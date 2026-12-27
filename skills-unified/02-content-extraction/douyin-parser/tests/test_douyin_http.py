import io
import json
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from video_parser.skill_runner import main


class DouyinHttpTests(unittest.TestCase):
    def run_cli(self, item, mode="parse", link="分享 https://v.douyin.com/demo/", page="note_(id)/page", key=""):
        body = '<script>window._ROUTER_DATA = ' + json.dumps({
            "loaderData": {page: {"videoInfoRes": {"item_list": [item]}}}
        }) + '</script>'
        response = Mock(url=f"https://www.iesdouyin.com/share/{'note' if page.startswith('note') else 'video'}/123", text=body)
        output = io.StringIO()
        with patch("video_parser.douyin_processor.requests.get", return_value=response), \
             patch("video_parser.core.extract_generic_media", side_effect=RuntimeError("unavailable")), \
             patch("video_parser.douyin_processor.DouyinProcessor.extract_text_from_video_url", return_value="speech") as asr, \
             patch("video_parser.douyin_processor.DouyinProcessor._load_dashscope", return_value=Mock()), \
             patch("video_parser.gemini_asr.PROJECT_ROOT", Path("/nonexistent-douyin-test-root")), \
             patch("video_parser.gemini_asr.DEFAULT_AGENT_ENV_PATH", Path("/nonexistent-douyin-test-env")), \
             patch.dict("os.environ", {"DASHSCOPE_API_KEY": key, "GEMINI_API_KEY": "", "DOUYIN_ASR_PROVIDER": "auto"}), \
             redirect_stdout(output):
            code = main(["--input", link, "--mode", mode])
        return code, json.loads(output.getvalue()), asr

    def test_image_modes_and_order(self):
        item = {"desc": "原始/文案", "author": {"nickname": "作者", "uid": "u"}, "create_time": 1700000000,
                "images": [{"url_list": ["https://example.org/a"], "width": 10, "height": 20},
                           {"url_list": ["https://example.org/b"]}, {"url_list": ["https://example.org/a"]}]}
        for mode, link in [("parse", "分享 https://v.douyin.com/demo/"), ("auto", "https://v.douyin.com/demo/"), ("parse", "https://www.douyin.com/note/123")]:
            with self.subTest(mode=mode, link=link):
                code, result, asr = self.run_cli(item, mode, link)
                self.assertEqual(code, 0)
                self.assertEqual(result["type"], "image")
                self.assertEqual(result["note_id"], "123")
                self.assertEqual(result["caption"], "原始/文案")
                self.assertEqual(result["author_uid"], "u")
                self.assertEqual(result["image_count"], 3)
                self.assertEqual([x["url"] for x in result["images"]], ["https://example.org/a", "https://example.org/b", "https://example.org/a"])
                self.assertEqual(result["images"][0]["width"], 10)
                self.assertEqual(result["transcribe_status"], "skipped" if mode == "auto" else "not_requested")
                asr.assert_not_called()

    def test_missing_images_and_transcribe(self):
        code, result, asr = self.run_cli({"images": [{"url_list": [""]}, {"url_list": ["https://example.org/a"]}]})
        self.assertEqual(code, 0)
        self.assertEqual(result["image_count"], 1)
        self.assertIn("不完整", result["image_warning"])
        self.assertIsNone(result["author_uid"])
        code, result, asr = self.run_cli({"images": [{"url_list": []}]})
        self.assertEqual(code, 1)
        self.assertEqual(result["status"], "error")
        code, result, asr = self.run_cli({"images": [{"url_list": ["https://example.org/a"]}]}, "transcribe")
        self.assertEqual(code, 1)
        self.assertIn("图文笔记", result["error"])
        asr.assert_not_called()

    def test_video_parse_and_auto_without_key(self):
        item = {"desc": "video", "images": [], "video": {"play_addr": {"url_list": ["https://example.org/playwm"]}}}
        code, result, asr = self.run_cli(item, "auto", page="video_(id)/page")
        self.assertEqual(code, 0)
        self.assertEqual(result["type"], "video")
        self.assertEqual(result["url"], "https://example.org/play")
        self.assertEqual(result["transcribe_status"], "error")
        asr.assert_not_called()

    def test_video_auto_transcribes_with_key(self):
        item = {"desc": "video", "images": [], "video": {"play_addr": {"url_list": ["https://example.org/playwm"]}}}
        code, result, asr = self.run_cli(item, "auto", page="video_(id)/page", key="test")
        self.assertEqual(code, 0)
        self.assertEqual(result["transcribe_status"], "success")
        self.assertEqual(result["text"], "speech")
        asr.assert_called_once_with("https://example.org/play")

    def test_incomplete_image_does_not_use_generic_fallback(self):
        body = '<script>window._ROUTER_DATA = ' + json.dumps({"loaderData": {
            "note_(id)/page": {"videoInfoRes": {"item_list": [{"images": []}]}}
        }}) + '</script>'
        response = Mock(url="https://www.iesdouyin.com/share/note/123", text=body)
        output = io.StringIO()
        with patch("video_parser.douyin_processor.requests.get", return_value=response), \
             patch("video_parser.core.extract_generic_media") as fallback, redirect_stdout(output):
            code = main(["--input", "https://v.douyin.com/demo/", "--mode", "parse"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["status"], "error")
        fallback.assert_not_called()

    def test_redirect_chain_to_sanitized_note_page(self):
        page = (Path(__file__).parent / "fixtures" / "note-page.html").read_bytes()
        paths = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                if self.path == "/short":
                    self.send_response(302)
                    self.send_header("Location", "/intermediate")
                elif self.path == "/intermediate":
                    self.send_response(302)
                    self.send_header("Location", "/note/123")
                else:
                    self.send_response(200)
                self.end_headers()
                if self.path == "/note/123":
                    self.wfile.write(page)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            output = io.StringIO()
            with redirect_stdout(output):
                code = main(["--input", f"http://127.0.0.1:{server.server_port}/short", "--mode", "parse"])
            self.assertEqual(code, 0)
            result = json.loads(output.getvalue())
            self.assertEqual(paths, ["/short", "/intermediate", "/note/123"])
            self.assertEqual(result["note_id"], "123")
            self.assertEqual([image["url"] for image in result["images"]], ["https://images.example.org/one.jpeg?token=redacted", "https://images.example.org/two.jpeg"])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def test_video_failure_preserves_generic_fallback(self):
        response = Mock(url="https://www.douyin.com/video/123", text="unavailable")
        output = io.StringIO()
        fallback_result = {"status": "success", "type": "video", "url": "https://example.org/fallback"}
        with patch("video_parser.douyin_processor.requests.get", side_effect=[response, response]), patch("video_parser.core.extract_generic_media", return_value=fallback_result) as fallback, redirect_stdout(output):
            code = main(["--input", "https://v.douyin.com/demo/", "--mode", "parse"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["url"], fallback_result["url"])
        fallback.assert_called_once()

    def test_video_retries_canonical_page_when_router_data_is_unusable(self):
        landing = Mock(url="https://www.douyin.com/video/123", text='<script>window._ROUTER_DATA = {"loaderData": {}}</script>')
        canonical = Mock(url="https://www.iesdouyin.com/share/video/123", text='<script>window._ROUTER_DATA = {"loaderData":{"video_(id)/page":{"videoInfoRes":{"item_list":[{"desc":"video","video":{"play_addr":{"url_list":["https://example.org/playwm"]}}}]}}}}</script>')
        output = io.StringIO()
        with patch("video_parser.douyin_processor.requests.get", side_effect=[landing, canonical]) as get, redirect_stdout(output):
            code = main(["--input", "https://v.douyin.com/demo/", "--mode", "parse"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["url"], "https://example.org/play")
        self.assertEqual([call.args[0] for call in get.call_args_list], ["https://v.douyin.com/demo/", "https://www.iesdouyin.com/share/video/123"])

    def test_note_http_and_malformed_data_never_fall_back(self):
        import requests
        for response in [Mock(url="https://www.douyin.com/note/123", text="", raise_for_status=Mock(side_effect=requests.HTTPError("403"))),
                         Mock(url="https://www.douyin.com/note/123", text='<script>window._ROUTER_DATA = {"loaderData":{"note_(id)/page":{"videoInfoRes":{"item_list":[null]}}}}</script>')]:
            with self.subTest(response=response):
                output = io.StringIO()
                with patch("video_parser.douyin_processor.requests.get", return_value=response), patch("video_parser.core.extract_generic_media") as fallback, redirect_stdout(output):
                    code = main(["--input", "https://v.douyin.com/demo/", "--mode", "parse"])
                self.assertEqual(code, 1)
                self.assertIn("图文笔记", json.loads(output.getvalue())["error"])
                fallback.assert_not_called()

    def test_invalid_full_image_urls_are_skipped(self):
        item = {"images": [{"url_list": ["https://example.org/a bad", "https://example.org/good"]},
                           {"url_list": ["https://example.org/ok\ninvalid"]}]}
        code, result, _ = self.run_cli(item)
        self.assertEqual(code, 0)
        self.assertEqual([image["url"] for image in result["images"]], ["https://example.org/good"])
        self.assertIn("不完整", result["image_warning"])

    def test_unavailable_page_errors(self):
        response = Mock(url="https://www.douyin.com/note/123", text="unavailable")
        output = io.StringIO()
        with patch("video_parser.douyin_processor.requests.get", return_value=response), \
             patch("video_parser.core.extract_generic_media", side_effect=RuntimeError("unavailable")), redirect_stdout(output):
            code = main(["--input", "https://www.douyin.com/note/123", "--mode", "parse"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["status"], "error")
