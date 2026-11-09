"""Independent ASR runner helpers for video transcription."""

from __future__ import annotations

import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

MAX_TRANSCRIPT_EXCERPT = 280
MAX_ERROR_SNIPPET = 200


def _clean_excerpt(value: str, limit: int = MAX_TRANSCRIPT_EXCERPT) -> str:
    condensed = " ".join(value.split())
    return condensed[:limit]


def _trim_text(value: str, limit: int) -> str:
    return value[:limit]


def _base_response(
    *,
    status: str,
    transcript_status: str,
    transcript_excerpt: str = "",
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": status,
        "transcript_status": transcript_status,
        "transcript_excerpt": transcript_excerpt,
        "error": error or "",
    }
    if extra:
        payload.update(extra)
    return payload


def extract_audio_ffmpeg(video_path: str, audio_path: str, timeout_sec: float) -> dict[str, Any]:
    """Extract a mono 16kHz WAV track from `video_path` into `audio_path`."""

    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path is None:
        return _base_response(
            status="unavailable",
            transcript_status="ffmpeg_not_found",
            error="ffmpeg executable missing",
        )

    if not Path(video_path).exists():
        return _base_response(
            status="error",
            transcript_status="video_missing",
            error=f"video not found: {video_path}",
        )

    cmd = [
        ffmpeg_path,
        "-y",
        "-i",
        video_path,
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        audio_path,
    ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
    except subprocess.TimeoutExpired as exc:
        return _base_response(
            status="error",
            transcript_status="ffmpeg_timeout",
            error=f"ffmpeg timed out: {exc}",
        )
    except Exception as exc:  # pragma: no cover - defensive
        return _base_response(
            status="error",
            transcript_status="ffmpeg_exception",
            error=f"ffmpeg failed: {exc}",
        )

    stderr_text = proc.stderr or ""
    stdout_text = proc.stdout or ""
    combined_lower = (stderr_text + "\n" + stdout_text).lower()

    if proc.returncode != 0:
        if "does not contain any stream" in combined_lower or "output file does not contain any stream" in combined_lower or "audio stream not found" in combined_lower:
            return _base_response(
                status="ok",
                transcript_status="no_audio_stream",
                error="no audio stream detected",
            )
        return _base_response(
            status="error",
            transcript_status="ffmpeg_failed",
            error=_trim_text(stderr_text or stdout_text, MAX_ERROR_SNIPPET),
        )

    audio_file = Path(audio_path)
    if not audio_file.exists() or audio_file.stat().st_size == 0:
        return _base_response(
            status="ok",
            transcript_status="no_audio_stream",
            error="extracted audio is empty",
        )

    return _base_response(
        status="ok",
        transcript_status="extracted",
        extra={
            "audio_path": audio_path,
            "ffmpeg_stdout": stdout_text,
            "ffmpeg_stderr": stderr_text,
        },
    )


def run_asr_command(
    command_template: str,
    audio_path: str,
    video_path: str,
    transcript_path: str,
    timeout_sec: float,
) -> dict[str, Any]:
    """Run the given ASR command template and normalize the transcript output."""

    if not command_template:
        raise ValueError("command_template cannot be empty")

    if not Path(audio_path).exists():
        return _base_response(
            status="error",
            transcript_status="audio_missing",
            error=f"audio file missing: {audio_path}",
        )

    try:
        command_text = command_template.format(
            audio_path=audio_path,
            video_path=video_path,
            transcript_path=transcript_path,
        )
    except Exception as exc:
        return _base_response(
            status="error",
            transcript_status="command_format_error",
            error=_trim_text(str(exc), MAX_ERROR_SNIPPET),
        )

    parts = shlex.split(command_text)
    try:
        proc = subprocess.run(parts, capture_output=True, text=True, timeout=timeout_sec)
    except subprocess.TimeoutExpired as exc:
        return _base_response(
            status="error",
            transcript_status="asr_timeout",
            error=f"asr timed out: {exc}",
        )
    except Exception as exc:  # pragma: no cover - defensive
        return _base_response(
            status="error",
            transcript_status="asr_exception",
            error=_trim_text(str(exc), MAX_ERROR_SNIPPET),
        )

    if proc.returncode != 0:
        return _base_response(
            status="error",
            transcript_status="asr_failed",
            error=_trim_text(proc.stderr or proc.stdout or "", MAX_ERROR_SNIPPET),
        )

    transcript_file = Path(transcript_path)
    transcript_content = ""
    if transcript_file.exists() and transcript_file.stat().st_size > 0:
        transcript_content = transcript_file.read_text(encoding="utf-8", errors="ignore")
    elif proc.stdout:
        transcript_content = proc.stdout

    excerpt = _clean_excerpt(transcript_content)
    return _base_response(
        status="ok",
        transcript_status="ok",
        transcript_excerpt=excerpt,
        extra={
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "transcript_path": transcript_path,
        },
    )


def transcribe_video_file(
    video_path: str,
    command_template: str | None,
    timeout_sec: float,
) -> dict[str, Any]:
    """Extract audio, run ASR (if template provided) and return normalized result."""

    if not Path(video_path).exists():
        return _base_response(
            status="error",
            transcript_status="video_missing",
            error=f"video not found: {video_path}",
        )

    if not command_template:
        return _base_response(
            status="pending",
            transcript_status="asr_command_missing",
            error="ASR command template not configured",
        )

    audio_tmp = Path(tempfile.NamedTemporaryFile(prefix="finagent_asr_audio_", suffix=".wav", delete=False).name)
    transcript_tmp = Path(tempfile.NamedTemporaryFile(prefix="finagent_asr_text_", suffix=".txt", delete=False).name)

    try:
        audio_result = extract_audio_ffmpeg(video_path, str(audio_tmp), timeout_sec)
        if audio_result["transcript_status"] == "no_audio_stream":
            return audio_result
        if audio_result["status"] != "ok":
            return audio_result

        return run_asr_command(command_template, str(audio_tmp), video_path, str(transcript_tmp), timeout_sec)
    finally:
        for path in (audio_tmp, transcript_tmp):
            try:
                path.unlink()
            except OSError:
                pass
