# agent-archive

Archives granted MemHub SQLite evidence and approved native JSONL mirrors from Pi, Codex, and Workbuddy into `OUTPUT_DIR/YYYY-MM-DD/`, with session Markdown, an index, and a manifest containing SHA-256 checksums. Database reads use SQLite read-only mode, `query_only`, and one transaction. A revoked grant excludes the entire MemHub source. Local-day windows use IANA timezones and are half-open.

From this directory, run without installation:

```sh
PYTHONPATH=scripts python3 -m agent_archive.cli --date 2026-10-26 \
  --timezone Asia/Shanghai --memhub-db /path/to/memhub.sqlite \
  --native-root pi=/path/to/pi/sessions \
  --output-dir /private/archive --dry-run --json
```

Remove `--dry-run` to write. Alternatively install the package and run `agent-archive` or `python -m agent_archive.cli`. The default output is `user-data/agent-archive`, ignored by this repository; any custom output location must be kept private. `--memhub-db` is optional; without it, coverage explicitly reports the missing MemHub source. Native roots default to `~/.pi/agent/sessions`, `~/.codex/sessions`, and `~/.workbuddy/projects`. Repeated `--native-root SOURCE=PATH` options override roots for approved sources; when supplied, only the named roots are scanned. Errors return a nonzero exit code. Run `python -m pytest tests` for the offline synthetic suite.

Native records keep their original JSONL line as `verbatim`, with origin path, line number, and SHA-256 provenance. Reads stop at the initial file-size cutoff; growth and skipped unterminated tails appear in native coverage. A symlink that escapes its approved root fails the run. MemHub and native records remain separate even when their session IDs match. Redaction is best effort and uses only the existing patterns, not every credential. Per-file replacement and publishing the manifest last do not guarantee an atomic whole-day snapshot: interruption can leave a previous manifest alongside changed files. Repeated exports preserve unlisted old files. Verify the manifest's hashes before use; whole-generation staging and a checksum verification command remain future work.
