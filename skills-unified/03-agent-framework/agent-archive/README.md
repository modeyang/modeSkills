# agent-archive

Archives granted MemHub SQLite evidence into `OUTPUT_DIR/YYYY-MM-DD/`, with session Markdown, an index, and a manifest containing SHA-256 checksums. Database reads use SQLite read-only mode, `query_only`, and one transaction. A revoked grant excludes the entire source. Local-day windows use IANA timezones and are half-open.

From this directory, run without installation:

```sh
PYTHONPATH=scripts python3 -m agent_archive.cli --date 2026-10-26 \
  --timezone Asia/Shanghai --memhub-db /path/to/memhub.sqlite \
  --output-dir /private/archive --dry-run --json
```

Remove `--dry-run` to write. Alternatively install the package and run `agent-archive` or `python -m agent_archive.cli`. The default output is `user-data/agent-archive`, ignored by this repository; any custom output location must be kept private. `--memhub-db` is optional; without it, coverage explicitly reports the missing source. Errors return a nonzero exit code. Test with `python -m pytest tests` using synthetic local data.

Verify an existing date offline with `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --output-dir /private/archive --verify-checksums` (add `--json` for machine-readable output). Verification checks every listed file and rejects unlisted files; the manifest itself is not authenticated.

Exports are built and verified in a sibling staging directory, then published with an atomic directory exchange when a date already exists. Replacement removes all old files, including files not listed in the old manifest. Atomic exchange requires filesystem support on macOS or Linux; unsupported systems fail without changing the previous snapshot. Cleanup handles normal exceptions, Ctrl-C and default SIGTERM, but a forced kill or machine crash can leave a staging directory. Readers that open multiple paths across a swap must coordinate with publishers or open every needed file before the swap to avoid mixing generations; the exchanged old directory is removed after publication.

Only the MemHub slice is implemented. Redaction is best effort and covers the prototype's existing patterns, not every credential. Native sources are future work.
