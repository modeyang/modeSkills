---
name: douyin-parse-transcribe
description: Use when the user wants to parse a Douyin share link, extract a video link or image gallery, or transcribe Douyin speech to text. Also use when the user only sends a Douyin link with no explicit mode; default behavior is parse plus transcribe. Do not use for Xiaohongshu or generic links.
---

# Douyin Parse + Transcribe

This skill only handles Douyin.

## When To Use

Trigger this skill when the user asks to:

- parse a Douyin link
- get a no-watermark Douyin video link
- extract Douyin caption, image gallery, or metadata
- transcribe Douyin speech
- extract Douyin spoken script or subtitles
- handle a raw Douyin link without specifying a mode

Do not use this skill for:

- Xiaohongshu
- generic webpages
- non-Douyin ASR requests

## Default Behavior

If the user only provides a Douyin link, run parse and transcribe together. Image posts return `partial_success` with `transcribe_status=skipped`; explicit transcribe mode reports an error.

Mode mapping:

- Parse only: `--mode parse`
- Transcribe only: `--mode transcribe`
- Parse + transcribe: `--mode auto`

## Preferred Execution Path

Run the bundled script:

```bash
uv run --env-file .env douyin-skill --input "<douyin-link-or-share-text>" --mode auto
```

Optional modes:

```bash
uv run --env-file .env douyin-skill --input "<douyin-link-or-share-text>" --mode parse
uv run --env-file .env douyin-skill --input "<douyin-link-or-share-text>" --mode transcribe
```

If you want one shared tool environment across projects, install it once:

```bash
uv tool install --editable .
douyin-skill --input "<douyin-link-or-share-text>" --mode auto
```

## Output Handling

The script prints JSON. Summarize it for the user as follows:

- If `status` is `success`, provide the parsed result and transcription result if present.
- If `status` is `partial_success`, provide the parsed result first, then clearly explain why transcription was skipped or failed.
- If `type` is `image`, do not claim the content was transcribed.
- If `status` is `error`, explain the error directly and briefly.

Preferred user-facing fields:

- title
- caption
- url
- images and image_count
- image_warning (when some image links are unavailable)
- author_nickname
- create_time_iso
- text
- transcribe_status
- asr_provider (when transcribed: `gemini` or `dashscope`)
- model (ASR model actually used)

## Notes

- Share text, short links and accessible direct post links are supported when the source returns the expected data. Image links may expire and are not guaranteed watermark-free. The caption is the post text, not OCR of the images. An incomplete gallery includes `image_warning`; a gallery with no usable links fails.
- For image-note access limitations and the unimplemented browser fallback, see [Image note access](references/image-note-access.md).
- **ASR backend selection (`DOUYIN_ASR_PROVIDER` / `--provider`)**: supports `auto` (default, prefers Gemini and falls back to DashScope if available), `gemini`, and `dashscope`. Explicit `--model` names (e.g. `gemini-*`, `fun-asr*`, `paraformer*`, `qwen*`) also infer the backend under `auto`.
- **Gemini API config (default primary ASR)**: zero extra SDK dependencies (direct `v1beta` REST via a local direct-connection IPv4-first `requests.Session` with IPv6 fallback and 5s total connect budget, header `x-goog-api-key`; proxy env vars use the standard proxy path). Default model fallback chain is `gemini-flash-latest` -> `gemini-3.5-flash-lite` -> `gemini-flash-lite-latest` (setting `GEMINI_ASR_MODEL` or `--model` overrides with that single model). The transcription prompt targets Simplified Chinese output, corrects only clear homophone/terminology errors when unambiguous, avoids unnecessary mixed scripts, and forbids fabrication. Media is downloaded separately with a mobile `User-Agent` (200 MB cap), extracted to 16kHz mono 48kbps MP3 via `ffmpeg`, sent inline when `<=12MB`, or uploaded via Gemini Files API with guaranteed remote deletion in `finally` / upload failure paths.
- **Key lookup order**: configuration values are read lazily without mutating `os.environ`. `GEMINI_API_KEY` checks process environment -> skill `.env` -> `~/.config/agents/env` (reading only `GEMINI_API_KEY`). `DASHSCOPE_API_KEY` / `DOUYIN_ASR_PROVIDER` / `GEMINI_ASR_MODEL` / `GEMINI_API_BASE_URL` check process environment -> skill `.env`. Parsing images or video metadata needs no key.
- `ffmpeg` is required to extract audio from video streams (e.g., `brew install ffmpeg` on macOS).
- Prefer `uv run --env-file .env` or `uv tool install --editable .` instead of calling `.venv/bin/python` directly.
- The runner also loads `.env` from the skill root as a fallback.
- The underlying implementation lives in `video_parser/` (`gemini_asr.py` handles Gemini ASR).
