#!/usr/bin/env python3
"""
transcribe.py — Step 5: Transcribe podcast audio with faster-whisper.

Usage:
    python3 transcribe.py <audio_file> <output_file> [model_size]

Examples:
    python3 transcribe.py /tmp/podcast_episode.m4a /tmp/podcast_transcript.txt
    python3 transcribe.py /tmp/podcast_episode.m4a /tmp/podcast_transcript.txt medium
"""

import importlib
import os
import sys
import warnings

warnings.filterwarnings("ignore")


def main():
    if len(sys.argv) < 3:
        print("Usage: transcribe.py <audio_file> <output_file> [model_size]")
        print("  model_size: tiny, small (default), medium, large")
        return 1

    audio_path = sys.argv[1]
    output_path = sys.argv[2]
    model_size = sys.argv[3] if len(sys.argv) > 3 else "small"

    try:
        with open(audio_path, "rb"):
            pass
    except OSError as exc:
        print(f"❌ Audio file is missing or unreadable: {exc}")
        return 1

    if os.path.lexists(output_path):
        print(f"❌ Transcript output already exists: {output_path}")
        return 1

    try:
        whisper = importlib.import_module("faster_whisper")
    except ModuleNotFoundError as exc:
        print(f"❌ Transcription dependency is missing ({exc.name}). Install requirements.txt in the selected Python environment.")
        return 1

    try:
        print(f"Loading model: {model_size} (CPU, int8)...")
        model = whisper.WhisperModel(model_size, device="cpu", compute_type="int8")

        print(f"Transcribing: {audio_path}")
        segments, info = model.transcribe(
            audio_path,
            language="zh",
            beam_size=5,
            vad_filter=True,
        )

        print(f"Language detected: {info.language} | Duration: {info.duration:.1f}s")
        lines = [
            f"[{segment.start:.1f}s-{segment.end:.1f}s] {segment.text.strip()}\n"
            for segment in segments
            if segment.text and segment.text.strip()
        ]
        if not lines:
            print("❌ No transcript text was produced; no output file was written.")
            return 1
        with open(output_path, "x", encoding="utf-8") as transcript:
            transcript.writelines(lines)
        print("".join(lines), end="", flush=True)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"❌ Transcription or output failed: {exc}")
        return 1

    print(f"\n✅ Transcribed -> {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
