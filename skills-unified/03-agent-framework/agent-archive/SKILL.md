---
name: agent-archive
description: Archive granted local MemHub and configured Grok Bot conversation evidence for a local day into a private, checksummed archive.
---

# Agent archive

Use when asked to preserve local MemHub or Grok Bot conversations for later review. Reads only explicitly supplied sources; Grok Bot support is limited to the JSON format described in the README.

1. Identify the requested local date, timezone, MemHub database and private output directory. Never expose conversation content in published repositories.
2. Run `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --timezone Asia/Shanghai --memhub-db PATH --output-dir PATH --dry-run --json` from this skill directory to preview counts. Add `--native-root grokbot=PATH` to include Grok Bot persistence. Omit `--date` for today in the chosen timezone.
3. Run the same command without `--dry-run` to write the archive. Inspect `manifest.json` and its `coverage.gaps` before using the output. Without `--memhub-db`, the archive reports that MemHub was not configured.

4. Verify an existing date offline with `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --output-dir PATH --verify-checksums`.

The archive is a private derivative. Redaction covers only the prototype's known patterns and cannot guarantee removal of all secrets. Exports are verified in staging before an atomic directory exchange; see [README.md](README.md) for platform and interruption limits.
