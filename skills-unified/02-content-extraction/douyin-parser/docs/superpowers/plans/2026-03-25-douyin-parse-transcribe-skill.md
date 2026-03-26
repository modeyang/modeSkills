# Douyin Parse + Transcribe Skill Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Codex/Claude Code skill for Douyin parsing and Douyin speech-to-text on top of the existing `video_parser` package.

**Architecture:** Keep `video_parser/` as the core logic layer, add a deterministic workflow helper in `video_parser/core.py`, then expose it through `scripts/douyin_skill.py` and a concise `SKILL.md`. The skill should only target Douyin and default to parse + transcribe.

**Tech Stack:** Python 3.10+, stdlib `argparse`/`json`/`unittest`, existing `requests` and `dashscope`

---

### Task 1: Add the workflow helper

**Files:**
- Modify: `video_parser/core.py`
- Test: `tests/test_douyin_skill.py`

- [ ] Add `run_douyin_workflow()` with `auto`, `parse`, and `transcribe` modes.
- [ ] Return `partial_success` when parsing succeeds but transcription is skipped or fails.
- [ ] Keep Xiaohongshu and generic helpers untouched.

### Task 2: Add the skill runner

**Files:**
- Create: `scripts/douyin_skill.py`
- Test: `tests/test_douyin_skill.py`

- [ ] Add a script entrypoint with `--input`, `--mode`, and `--model`.
- [ ] Load `.env` from the repo root before invoking transcription.
- [ ] Print UTF-8 JSON only.

### Task 3: Add the skill metadata

**Files:**
- Create: `SKILL.md`
- Create: `agents/openai.yaml`

- [ ] Write a concise skill description with Douyin-only trigger rules.
- [ ] Document the default `auto` behavior.
- [ ] Add UI-facing metadata in `agents/openai.yaml`.

### Task 4: Verify

**Files:**
- Modify: `README.md`
- Test: `tests/test_douyin_skill.py`

- [ ] Add a short README note that the repo now includes a Douyin-focused skill.
- [ ] Run `python3 scripts/douyin_skill.py --help`.
- [ ] Run `python3 -m unittest tests/test_douyin_skill.py -v`.
- [ ] Run `python3 -m compileall video_parser scripts`.
