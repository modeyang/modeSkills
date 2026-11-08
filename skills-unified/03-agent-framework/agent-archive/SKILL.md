---
name: agent-archive
description: Archive granted local MemHub and approved Pi, Codex, and Workbuddy JSONL conversation evidence for a local day into a private, checksummed archive.
---

# Agent archive

Use when asked to preserve local MemHub or native Pi, Codex, and Workbuddy conversations for later review.

1. Identify the requested local date, timezone, optional MemHub database, and private output directory. Never expose conversation content in published repositories.
2. Run `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --timezone Asia/Shanghai --memhub-db PATH --output-dir PATH --dry-run --json` from this skill directory to preview counts. Omit `--date` for today in the chosen timezone. Native roots default to the approved user directories; for synthetic fixtures or alternate locations, pass one or more `--native-root pi=PATH`, `--native-root codex=PATH`, or `--native-root workbuddy=PATH` options. When overrides are provided, only those roots are scanned.
3. Run the same command without `--dry-run` to write the archive. Inspect `manifest.json`, especially `coverage.layers.native_jsonl` and `coverage.gaps`, before using the output. Without `--memhub-db`, only the MemHub layer is absent; native mirrors are still scanned.

The archive is a private derivative. Redaction covers only the prototype's known patterns and cannot guarantee removal of all secrets. Individual files are replaced atomically and the manifest is written last; interruption can leave a mixed snapshot. See [README.md](README.md) for details.
