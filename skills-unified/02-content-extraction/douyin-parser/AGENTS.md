# Repository Guidelines

## Project Structure & Module Organization
This package is a Python CLI for Douyin and Xiaohongshu media extraction. Core code lives in `video_parser/`: `cli.py` defines the command interface, `core.py` contains shared parse/transcribe flows, and `douyin_processor.py`, `douyin_live_processor.py`, `xiaohongshu_processor.py`, and `generic_extractor.py` contain platform-specific logic. Historical scripts and retired topic-specific docs have been moved to `backup/` and should not be treated as the primary interface. Active packaging and contributor docs live in `pyproject.toml`, `skill.json`, `README.md`, `AGENTS.md`, and `CLAUDE.md`. Live transcription development details are in `docs/douyin-live-transcription.md`.

## Build, Test, and Development Commands
Use `uv` for day-to-day work:

```bash
uv sync
uv run video-parser parse douyin "<share-url>"
uv run video-parser parse xhs "<share-url>" --json
DASHSCOPE_API_KEY=... uv run video-parser transcribe douyin "<share-url>"
DASHSCOPE_API_KEY=... uv run video-parser transcribe douyin "<share-url>" --model fun-asr
DASHSCOPE_API_KEY=... uv run video-parser live "https://live.douyin.com/<room-id>" --duration 30
uv run python -m video_parser parse generic "<share-url>"
```

Use `pip install -e .` only if you need an editable install without `uv`. There is no dedicated build pipeline here beyond normal Python packaging via `pyproject.toml`.

## Coding Style & Naming Conventions
Target Python 3.10+ with 4-space indentation and UTF-8 files. Follow existing naming patterns: `snake_case` for modules, functions, and variables; `PascalCase` for classes such as `DouyinProcessor`. Keep platform-specific scraping logic inside processor modules and keep cross-platform orchestration in `video_parser/core.py`. Prefer explicit exception handling and JSON-friendly error payloads over broad `except:` blocks.

**ASR Model Fallback**: When `--model` is not specified, `core.py` uses `MODEL_FALLBACK_LIST` to try models in order: `fun-asr` → `fun-asr-mtl` → `qwen3-asr-flash-filetrans` → `paraformer-8k-v2` → `paraformer-8k-v1`. Quota exhaustion (`AllocationQuota.FreeTierOnly`) and invalid model (`InvalidParameter`) errors trigger immediate fallback; other errors still retry up to 3 times.

## Testing Guidelines
This package does not currently include a committed `tests/` directory. Validate changes by running the server and the relevant CLI flows above, plus targeted module checks when needed:

```bash
uv run python -m video_parser.douyin_processor "<share-url>"
uv run python -m video_parser.xiaohongshu_processor "<share-url>"
```

If you add automated tests, place them in `tests/test_*.py` and focus on parser edge cases, fallback behavior, and transcription failures.

## Commit & Pull Request Guidelines
Match the commit style already used in history: short, imperative subjects with Conventional Commit-style prefixes such as `feat:`, `fix(scope):`, `docs:`, and `refactor(video-parser):`. PRs should explain what changed, why it changed, which commands you ran, and any environment-variable impact. For parsing changes, include a sanitized example of the returned JSON or CLI output.

## Security & Configuration Tips
Load `DASHSCOPE_API_KEY` from the environment only. Never commit real secrets, private media links, or debug output containing tokens.
