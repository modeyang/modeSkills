# Douyin Parse + Transcribe Skill Design

## Goal

Turn this repository into a Codex/Claude Code skill focused only on Douyin parsing and Douyin speech-to-text.

## Scope

V1 covers:

- Parse Douyin share text or links
- Return no-watermark video or image-note metadata
- Transcribe Douyin video speech with DashScope
- Default to parse + transcribe when the user only supplies a Douyin link

V1 excludes:

- Xiaohongshu
- Generic link parsing
- Non-Douyin ASR workflows

## Architecture

The existing `video_parser/` package remains the business-logic layer. The skill adds a thin skill-facing layer:

- `SKILL.md`: trigger rules and operating instructions
- `agents/openai.yaml`: UI metadata
- `scripts/douyin_skill.py`: deterministic skill entrypoint

The script calls `video_parser.core.run_douyin_workflow()` and prints JSON for the agent to summarize.

## Workflow Rules

- `auto`: default, parse first and then transcribe for videos
- `parse`: parse only
- `transcribe`: transcribe only
- If parsed content is an image note, transcription is skipped with an explicit reason
- If parsing succeeds but transcription fails, return `partial_success`

## Output Contract

Primary fields:

- `status`
- `workflow_mode`
- `platform`
- `type`
- `video_id`
- `note_id`
- `title`
- `caption`
- `url`
- `images`
- `text`
- `transcribe_status`
- `transcribe_reason`
- `transcribe_error`

## Validation

- `python3 scripts/douyin_skill.py --help`
- `python3 -m unittest tests/test_douyin_skill.py -v`
- `python3 -m compileall video_parser scripts`
