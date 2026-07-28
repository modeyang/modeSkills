#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Content extraction pipeline using douyin-parser.

Extracts video metadata (no-watermark URL, caption) and speech transcription
for monitored videos, saving results locally for downstream processing.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from scripts.douyin_client import _resolve_douyin_parser_dir
from scripts.errors import MonitorError
from scripts.logger import log


class ContentExtractor:
    """Extract video content via douyin-parser and persist results locally."""

    def __init__(
        self,
        *,
        output_dir: Path,
        log_file: Path | None = None,
        timeout_seconds: int = 120,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = log_file
        self.timeout_seconds = timeout_seconds
        self._parser_dir: Path | None = None

    @property
    def parser_dir(self) -> Path:
        if self._parser_dir is None:
            self._parser_dir = _resolve_douyin_parser_dir()
        return self._parser_dir

    def resolve_play_url(self, share_url: str) -> str | None:
        """Resolve a playable video URL via douyin-parser (parse only).

        Returns the no-watermark play URL, or None on failure.
        """
        result = self._run_parser(share_url, mode="parse")
        if result.get("status") == "success" and isinstance(result.get("url"), str):
            url = result["url"].strip()
            if url.startswith("https://"):
                return url
        return None

    _ASR_TAG_RE = re.compile(r"<\|[^|]*\|>")

    def get_transcript(self, video_id: str) -> str | None:
        """Read locally stored transcript for a video, if available."""
        video_dir = self.output_dir / video_id
        transcript_path = video_dir / "transcript.txt"
        if transcript_path.exists():
            try:
                text = transcript_path.read_text(encoding="utf-8").strip()
                if text:
                    return self._clean_asr_text(text)
            except OSError:
                pass
        # Fallback: check metadata.json transcribe.text
        metadata_path = video_dir / "metadata.json"
        if metadata_path.exists():
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                text = metadata.get("transcribe", {}).get("text", "")
                if isinstance(text, str) and text.strip():
                    return self._clean_asr_text(text.strip())
            except (json.JSONDecodeError, OSError):
                pass
        return None

    @classmethod
    def _clean_asr_text(cls, text: str) -> str:
        """Remove ASR emotion/event tags like <|NEUTRAL|> from transcript text."""
        cleaned = cls._ASR_TAG_RE.sub("", text)
        return re.sub(r"\s{2,}", " ", cleaned).strip()

    def extract_video(self, share_url: str, video_id: str) -> dict[str, Any]:
        """Extract content for a single video.

        Returns a dict with status, metadata, and output paths.
        """
        video_dir = self.output_dir / video_id
        video_dir.mkdir(parents=True, exist_ok=True)

        # Step 1: Parse the video (get metadata + no-watermark URL)
        parse_result = self._run_parser(share_url, mode="parse")

        # Step 2: Attempt transcription
        transcribe_result = self._run_parser(share_url, mode="transcribe")

        # Combine results
        metadata = {
            "video_id": video_id,
            "share_url": share_url,
            "extracted_at": datetime.now().astimezone().isoformat(),
            "parse": parse_result,
            "transcribe": transcribe_result,
        }

        # Save metadata JSON
        metadata_path = video_dir / "metadata.json"
        metadata_path.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # Save transcript as plain text if available
        transcript_text = self._extract_transcript_text(transcribe_result)
        transcript_path = video_dir / "transcript.txt"
        if transcript_text:
            transcript_path.write_text(transcript_text, encoding="utf-8")

        status = "success"
        if parse_result.get("status") == "error":
            status = "error"
        elif transcribe_result.get("status") == "error":
            status = "partial_success"

        result = {
            "status": status,
            "video_id": video_id,
            "output_dir": str(video_dir),
            "metadata_path": str(metadata_path),
            "transcript_path": str(transcript_path) if transcript_text else None,
            "title": parse_result.get("title", ""),
            "url": parse_result.get("url", ""),
            "transcribe_status": transcribe_result.get("status", "skipped"),
        }

        log(
            f"Extracted video {video_id}: status={status}",
            log_file=self.log_file,
            level="INFO",
        )
        return result

    def extract_batch(
        self, videos: list[dict[str, str]]
    ) -> dict[str, Any]:
        """Extract content for multiple videos.

        Each item in videos should have 'video_id' and 'share_url' keys.
        """
        results: list[dict[str, Any]] = []
        succeeded = 0
        failed = 0

        for video in videos:
            video_id = video.get("video_id", "")
            share_url = video.get("share_url", "")
            if not video_id or not share_url:
                failed += 1
                results.append({
                    "status": "error",
                    "video_id": video_id,
                    "error": "Missing video_id or share_url",
                })
                continue

            # Skip already extracted
            video_dir = self.output_dir / video_id
            if (video_dir / "metadata.json").exists():
                succeeded += 1
                results.append({
                    "status": "skipped",
                    "video_id": video_id,
                    "output_dir": str(video_dir),
                })
                continue

            try:
                result = self.extract_video(share_url, video_id)
                results.append(result)
                if result["status"] in ("success", "partial_success"):
                    succeeded += 1
                else:
                    failed += 1
            except MonitorError as exc:
                failed += 1
                results.append({
                    "status": "error",
                    "video_id": video_id,
                    "error": exc.message,
                })

        return {
            "total": len(videos),
            "succeeded": succeeded,
            "failed": failed,
            "results": results,
        }

    def _run_parser(self, input_url: str, *, mode: str) -> dict[str, Any]:
        """Invoke douyin-parser CLI and return parsed JSON output."""
        if mode == "parse":
            cmd = ["uv", "run", "video-parser", "parse", "--json", "douyin", input_url]
        elif mode == "transcribe":
            cmd = ["uv", "run", "video-parser", "transcribe", "--json", "douyin", input_url]
        else:
            cmd = ["uv", "run", "douyin-skill", "--input", input_url, "--mode", mode]

        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                cwd=self.parser_dir,
            )
        except subprocess.TimeoutExpired:
            return {"status": "error", "error": f"douyin-parser timed out ({self.timeout_seconds}s)"}
        except OSError as exc:
            return {"status": "error", "error": f"Failed to invoke douyin-parser: {exc}"}

        if completed.returncode != 0:
            stderr = completed.stderr.strip()[:500]
            return {"status": "error", "error": f"Exit {completed.returncode}: {stderr}"}

        try:
            return json.loads(completed.stdout.strip())
        except json.JSONDecodeError:
            return {"status": "error", "error": "Invalid JSON from douyin-parser"}

    @staticmethod
    def _extract_transcript_text(result: dict[str, Any]) -> str:
        """Extract plain text from transcription result."""
        if result.get("status") not in ("success", "partial_success"):
            return ""
        # douyin-skill format
        if isinstance(result.get("text"), str) and result["text"].strip():
            return result["text"].strip()
        # video-parser transcribe format
        if isinstance(result.get("transcript"), str) and result["transcript"].strip():
            return result["transcript"].strip()
        if isinstance(result.get("sentences"), list):
            parts = [s.get("text", "") for s in result["sentences"] if isinstance(s, dict)]
            text = " ".join(parts).strip()
            if text:
                return text
        return ""
