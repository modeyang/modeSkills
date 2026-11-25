---
name: agent-archive
description: Archive granted local MemHub and configured native (Pi, Codex, Workbuddy, Qoder, Grok Bot, Antigravity agy, Gemini app) conversation evidence for a local day into a private, checksummed archive.
---

# Agent archive

Use when asked to preserve local MemHub or native conversations (Pi, Codex, Workbuddy, Qoder, Grok Bot, Antigravity `agy`, Gemini app) for later review. Reads only explicitly supplied or approved sources; Grok Bot supports flat and nested JSON entries described in the README, Antigravity steps are protobuf-decoded, and Gemini app message bodies are encrypted so only metadata is counted.

1. Identify the requested local date, timezone, optional MemHub database, and private output directory. The default output root is `~/.agent-dailogues`, outside the repository, with each archive written directly under `~/.agent-dailogues/YYYY-MM-DD/`; an explicit `--output-dir` overrides the root. Never expose conversation content in published repositories.
2. Run `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --timezone Asia/Shanghai --memhub-db PATH --output-dir PATH --dry-run --json` from this skill directory to preview counts. Omit `--date` for today in the chosen timezone. Native roots default to the approved user directories: Pi, Codex, Workbuddy, Qoder at `~/.qoder/projects`, Antigravity at `~/.gemini/antigravity-cli` (`agy=PATH` also accepts `~/.gemini/antigravity` or `~/.gemini/antigravity-ide`), and the Gemini app cache at `~/Library/Caches/com.google.GeminiMacOS`. For synthetic fixtures or alternate locations, pass one or more `--native-root SOURCE=PATH` options (e.g. `pi=PATH`, `qoder=PATH`, `grokbot=PATH`, `agy=PATH`, `gemini-app=PATH`). When overrides are provided, only those roots are scanned. Add `--native-root grokbot=PATH` to include Grok Bot persistence. The Gemini app source records chat/message counts only; it never exports message text because the app stores it encrypted.
3. Run the same command without `--dry-run` to write the archive. Inspect `manifest.json`, especially `coverage.layers` and `coverage.gaps`, before using the output. Without `--memhub-db`, only the MemHub layer is absent; native mirrors are still scanned.

4. Verify an existing date offline with `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --output-dir PATH --verify-checksums`.

The archive is a private derivative. Redaction covers only the prototype's known patterns and cannot guarantee removal of all secrets. Exports are verified in staging before an atomic directory exchange; see [README.md](README.md) for platform and interruption limits.

Magpie sources default to `~/.config/magpie/gateway-conversations` and `~/.config/magpie/memory`. Explicit `--native-root magpie-conversations=PATH` and `--native-root magpie-memory=PATH` select alternate roots. Memory index hashes are verified before export. Gateway logs have short retention; backfill available dates promptly with `--date YYYY-MM-DD`, retaining all desired root arguments because overrides replace the default set.

## Machine quick reference (this host)

- Daily automation: `agent-archive-daily-yesterday` archives yesterday at 07:20 (memhub + pi/codex/workbuddy/qoder/grokbot/agy/gemini-app roots) and `daily-archive-retro-guard-verified` checks archive checksums and the reflection marker at 07:45 (see `~/.pi/agent/state/scheduler/tasks.json`). Invoke this skill manually only for ad-hoc dates or backfill.
- Update the daily scheduler command by appending `--native-root "magpie-conversations=$HOME/.config/magpie/gateway-conversations" --native-root "magpie-memory=$HOME/.config/magpie/memory"` to its existing root arguments; overrides scan only the named roots. Backfill the remaining recent dates immediately, before gateway retention removes them.
- Concrete params on this host: MemHub DB `~/.one-memory/one-memory.sqlite3`; Grok Bot root `~/Library/Application Support/Grok Bot/sand-client-persistence`; Antigravity root `~/.gemini/antigravity-cli`; Gemini app root `~/Library/Caches/com.google.GeminiMacOS`. A bare run without `--native-root grokbot=...` will still report the "Grok Bot not configured" gap by design (only explicitly approved sources are read).
- Antigravity steps without decoded text (status/system steps) surface as `unrecognized_steps` plus a gap; a large count means the protobuf layout moved and the decoder in `gemini_clients.py` needs revisiting.
- `agy` has no export subcommand, so archive it only through this skill. One-off run:
  `cd ~/opensrc/modeSkills/skills-unified/03-agent-framework/agent-archive && PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --native-root "agy=$HOME/.gemini/antigravity-cli" --native-root "gemini-app=$HOME/Library/Caches/com.google.GeminiMacOS" --output-dir "$HOME/.agent-dailogues"`
- Canonical copy: this skill directory is a symlink to `~/opensrc/modeSkills/skills-unified/03-agent-framework/agent-archive/` (git-tracked there). The former `~/agent_tech/scripts/agent_archive/` flat-layout copy has been removed; keep the canonical skill as the only source.
