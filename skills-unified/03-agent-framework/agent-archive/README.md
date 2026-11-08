# agent-archive

Archives granted MemHub SQLite evidence into `OUTPUT_DIR/YYYY-MM-DD/`, with session Markdown, an index, and a manifest containing SHA-256 checksums. Database reads use SQLite read-only mode, `query_only`, and one transaction. A revoked grant excludes the entire source. Local-day windows use IANA timezones and are half-open.

From this directory, run without installation:

```sh
PYTHONPATH=scripts python3 -m agent_archive.cli --date 2026-10-26 \
  --timezone Asia/Shanghai --memhub-db /path/to/memhub.sqlite \
  --output-dir /private/archive --dry-run --json
```

Remove `--dry-run` to write. Alternatively install the package and run `agent-archive` or `python -m agent_archive.cli`. The default output is `user-data/agent-archive`, ignored by this repository; any custom output location must be kept private. `--memhub-db` is optional; without it, coverage explicitly reports the missing source. Errors return a nonzero exit code. Test with `python -m pytest tests` using synthetic local data.

Grok Bot JSON persistence can be included with `--native-root grokbot=/path/to/app-data` (or the `sand-client-persistence` directory itself). The supported synthetic schema is `{"value":{"entries":[...]}}`, with `timestampMs`, `role` (`user` or `assistant`) or `type` (`scheduled_routine` or `routine`), `text`/`content`, and optional `attachments`. Attachment fields are limited to name, filename, mimeType, contentType, url, id and size; data URLs and binary fields are excluded. The real application format has not been verified; unsupported blobs and entries are counted in native coverage and reported as gaps. An unavailable root is reported as a gap. Only explicitly configured Grok Bot data is read.

MemHub and the Grok Bot JSON fixture format are implemented. Redaction is best effort and covers the prototype's existing patterns, not every credential. Per-file replacement and publishing the manifest last do not guarantee an atomic whole-day snapshot: interruption can leave a previous manifest alongside changed files. Repeated exports preserve unlisted old files. Verify the manifest's hashes before use; other native sources, snapshot staging and a checksum verification command are future work.
