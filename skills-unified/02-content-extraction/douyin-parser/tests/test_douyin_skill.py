from __future__ import annotations

import unittest
from unittest.mock import patch

from video_parser.core import run_douyin_workflow


class RunDouyinWorkflowTests(unittest.TestCase):
    def test_auto_mode_returns_combined_video_result(self) -> None:
        parse_payload = {
            "status": "success",
            "platform": "douyin",
            "type": "video",
            "video_id": "123",
            "author_nickname": "samuel",
            "author_sec_uid": "sec123",
            "create_time": 1773630000,
            "create_time_iso": "2026-03-16T11:00:00",
            "title": "demo",
            "caption": "caption",
            "url": "https://example.com/video.mp4",
        }
        transcribe_payload = {
            "status": "success",
            "platform": "douyin",
            "type": "transcription",
            "model": "paraformer-v2",
            "text": "hello",
        }

        with patch("video_parser.core.parse_douyin_link", return_value=parse_payload), patch(
            "video_parser.core.transcribe_douyin",
            return_value=transcribe_payload,
        ):
            result = run_douyin_workflow("https://v.douyin.com/demo/", mode="auto")

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["transcribe_status"], "success")
        self.assertEqual(result["text"], "hello")
        self.assertEqual(result["workflow_mode"], "auto")
        self.assertEqual(result["author_nickname"], "samuel")
        self.assertEqual(result["create_time_iso"], "2026-03-16T11:00:00")

    def test_auto_mode_skips_transcription_for_image_note(self) -> None:
        parse_payload = {
            "status": "success",
            "platform": "douyin",
            "type": "image",
            "note_id": "abc",
            "title": "note",
            "caption": "caption",
            "images": [{"url": "https://example.com/1.jpg"}],
        }

        with patch("video_parser.core.parse_douyin_link", return_value=parse_payload):
            result = run_douyin_workflow("https://v.douyin.com/demo/", mode="auto")

        self.assertEqual(result["status"], "partial_success")
        self.assertEqual(result["transcribe_status"], "skipped")
        self.assertIn("不是视频", result["transcribe_reason"])

    def test_parse_mode_does_not_request_transcription(self) -> None:
        parse_payload = {
            "status": "success",
            "platform": "douyin",
            "type": "video",
            "video_id": "123",
            "author_nickname": "samuel",
            "create_time": 1773630000,
            "create_time_iso": "2026-03-16T11:00:00",
            "title": "demo",
            "caption": "caption",
            "url": "https://example.com/video.mp4",
        }

        with patch("video_parser.core.parse_douyin_link", return_value=parse_payload):
            result = run_douyin_workflow("https://v.douyin.com/demo/", mode="parse")

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["transcribe_status"], "not_requested")
        self.assertEqual(result["author_nickname"], "samuel")

    def test_transcribe_mode_returns_error_payload(self) -> None:
        with patch(
            "video_parser.core.transcribe_douyin",
            side_effect=ValueError("missing key"),
        ):
            result = run_douyin_workflow("https://v.douyin.com/demo/", mode="transcribe")

        self.assertEqual(result["status"], "error")
        self.assertEqual(result["transcribe_status"], "error")
        self.assertIn("missing key", result["error"])


if __name__ == "__main__":
    unittest.main()
