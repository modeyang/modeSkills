---
name: agent-archive
description: Archive granted MemHub and native (Pi, Codex, Workbuddy, Qoder, Grok Bot, agy, Orca, Gemini app) local-day conversations into a checksummed archive.
---

# Agent archive

Preserve local MemHub or native conversations for review. Reads approved sources only: Grok Bot JSON, Antigravity protobuf, Orca `agy-sessions` JSONL, and Gemini app metadata (bodies are encrypted).

1. Pick local date, timezone, optional MemHub DB, and private output dir (default `~/.agent-dailogues/YYYY-MM-DD/`). Never expose conversation content in git.
2. Preview: `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --timezone Asia/Shanghai --memhub-db PATH --output-dir PATH --dry-run --json` (omit `--date` for today). Defaults include Pi, Codex, Workbuddy, Qoder (`~/.qoder/projects`), `agy` (`~/.gemini/antigravity-cli`), `orca` (`~/Library/Application Support/orca/agy-sessions`), `gemini-app` (`~/Library/Caches/com.google.GeminiMacOS`), and Magpie (`~/.config/magpie/{gateway-conversations,memory}`). Override with `--native-root SOURCE=PATH` (scans only listed roots).
3. Remove `--dry-run` to write; inspect `manifest.json` (`coverage.layers`, `coverage.gaps`).
4. Verify offline: `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --output-dir PATH --verify-checksums`.

Private derivative; redaction is best-effort. Atomic swap staging, Grok Bot/Qoder/Magpie/Orca details, and `unrecognized_steps` notes are in [README.md](README.md).

## Machine quick reference (this host)

- Scheduler (`~/.pi/agent/state/scheduler/tasks.json`): `agent-archive-daily-yesterday` (07:20) and `daily-archive-retro-guard-verified` (07:45). Scheduled explicit roots do not yet include `orca` (append `--native-root "orca=$HOME/Library/Application Support/orca/agy-sessions"` manually if desired; not auto-modified).
- Host paths: MemHub `~/.one-memory/one-memory.sqlite3`; Grok Bot `~/Library/Application Support/Grok Bot/sand-client-persistence`; `agy` `~/.gemini/antigravity-cli`; `orca` `~/Library/Application Support/orca/agy-sessions`; `gemini-app` `~/Library/Caches/com.google.GeminiMacOS`.
- Canonical skill: `~/opensrc/modeSkills/skills-unified/03-agent-framework/agent-archive/`.
