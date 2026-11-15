---
name: agent-archive
description: Archive granted local MemHub and configured native (Pi, Codex, Workbuddy, Grok Bot) conversation evidence for a local day into a private, checksummed archive.
---

# Agent archive

Use when asked to preserve local MemHub or native conversations (Pi, Codex, Workbuddy, Qoder, Grok Bot) for later review. Reads only explicitly supplied or approved sources; Grok Bot supports flat and nested JSON entries described in the README.

1. Identify the requested local date, timezone, optional MemHub database, and private output directory. The default output root is `~/.agent-dailogues`, outside the repository, with each archive written directly under `~/.agent-dailogues/YYYY-MM-DD/`; an explicit `--output-dir` overrides the root. Never expose conversation content in published repositories.
2. Run `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --timezone Asia/Shanghai --memhub-db PATH --output-dir PATH --dry-run --json` from this skill directory to preview counts. Omit `--date` for today in the chosen timezone. Native roots default to the approved user directories, including Qoder at `~/.qoder/projects`; for synthetic fixtures or alternate locations, pass one or more `--native-root SOURCE=PATH` options (e.g. `pi=PATH`, `qoder=PATH`, `grokbot=PATH`). When overrides are provided, only those roots are scanned. Add `--native-root grokbot=PATH` to include Grok Bot persistence.
3. Run the same command without `--dry-run` to write the archive. Inspect `manifest.json`, especially `coverage.layers` and `coverage.gaps`, before using the output. Without `--memhub-db`, only the MemHub layer is absent; native mirrors are still scanned.

4. Verify an existing date offline with `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --output-dir PATH --verify-checksums`.

The archive is a private derivative. Redaction covers only the prototype's known patterns and cannot guarantee removal of all secrets. Exports are verified in staging before an atomic directory exchange; see [README.md](README.md) for platform and interruption limits.

## Machine quick reference (this host)

- Daily automation: `agent-archive-daily-yesterday` archives yesterday at 07:20 (memhub + pi/codex/workbuddy/qoder/grokbot roots) and `daily-archive-retro-guard-verified` checks archive checksums and the reflection marker at 07:45 (see `~/.pi/agent/state/scheduler/tasks.json`). Invoke this skill manually only for ad-hoc dates or backfill.
- Concrete params on this host: MemHub DB `~/.one-memory/one-memory.sqlite3`; Grok Bot root `~/Library/Application Support/Grok Bot/sand-client-persistence`. A bare run without `--native-root grokbot=...` will still report the "Grok Bot not configured" gap by design (only explicitly approved sources are read).
- Canonical copy: this skill directory is a symlink to `~/opensrc/modeSkills/skills-unified/03-agent-framework/agent-archive/` (git-tracked there). The former `~/agent_tech/scripts/agent_archive/` flat-layout copy has been removed; keep the canonical skill as the only source.
