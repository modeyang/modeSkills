# agent-archive

Archives granted MemHub SQLite evidence and approved native JSONL mirrors from Pi, Codex, and Workbuddy into `OUTPUT_DIR/YYYY-MM-DD/`, with session Markdown, an index, and a manifest containing SHA-256 checksums. Database reads use SQLite read-only mode, `query_only`, and one transaction. A revoked grant excludes the entire MemHub source. Local-day windows use IANA timezones and are half-open.

From this directory, run without installation:

```sh
PYTHONPATH=scripts python3 -m agent_archive.cli --date 2026-10-26 \
  --timezone Asia/Shanghai --memhub-db /path/to/memhub.sqlite \
  --native-root pi=/path/to/pi/sessions \
  --output-dir /private/archive --dry-run --json
```

Remove `--dry-run` to write. Alternatively install the package and run `agent-archive` or `python -m agent_archive.cli`. The default output root is `~/.agent-dailogues`, outside the repository, with each archive written directly under `~/.agent-dailogues/YYYY-MM-DD/`; an explicit `--output-dir PATH` overrides the root. Keep any custom output location private. Prepare this user-level directory on a new machine; do not point the default or an override at a Git worktree. `--memhub-db` is optional; without it, coverage explicitly reports the missing MemHub source. Native roots default to `~/.pi/agent/sessions`, `~/.codex/sessions`, `~/.workbuddy/projects`, and `~/.qoder/projects`. Repeated `--native-root SOURCE=PATH` options override roots for approved sources; when supplied, only the named roots are scanned. Errors return a nonzero exit code. Run `python -m pytest tests` for the offline synthetic suite.

Verify an existing date offline with `PYTHONPATH=scripts python3 -m agent_archive.cli --date YYYY-MM-DD --output-dir /private/archive --verify-checksums` (add `--json` for machine-readable output). Verification checks every listed file and rejects unlisted files; the manifest itself is not authenticated.

Exports are built and verified in a sibling staging directory, then published with an atomic directory exchange when a date already exists. Replacement removes all old files, including files not listed in the old manifest. Atomic exchange requires filesystem support on macOS or Linux; unsupported systems fail without changing the previous snapshot. Cleanup handles normal exceptions, Ctrl-C and default SIGTERM, but a forced kill or machine crash can leave a staging directory. Readers that open multiple paths across a swap must coordinate with publishers or open every needed file before the swap to avoid mixing generations; the exchanged old directory is removed after publication. No reader-side generation-pinning protocol exists yet.

Grok Bot JSON persistence can be included with `--native-root grokbot=/path/to/app-data` (or the `sand-client-persistence` directory itself). The adapter reads `value.entries` in both flat `message` form and nested `kind: "send-message"` form, including structured content text, `kind: "event"` entries, and `kind: "user-attachment"` metadata. Attachment fields are limited to name, filename, mimeType, contentType, url, id, size and type; data URLs and binary fields are excluded. Unsupported blobs and entries are reported as gaps. An unavailable root is reported as a gap. Only explicitly configured Grok Bot data is read.

Native JSONL records keep their original line as `verbatim`, with origin path, line number, and SHA-256 provenance. Reads stop at the initial file-size cutoff; growth and skipped unterminated tails appear in native coverage. A JSONL symlink that escapes its approved root fails the run; an escaping Grok Bot blob is skipped and reported as a gap. MemHub and native records remain separate even when their session IDs match.

Qoder defaults to `~/.qoder/projects` and can be overridden with `--native-root qoder=/path/to/projects`. The supported synthetic input is JSONL, with one event per line, `type: "message"` for messages and optional `threadId`/`thread_id` (or `sessionId`/`session_id`) for thread identity; absent IDs treat the file as one thread. Structural events, including those with timestamps, receive only a local date when preceding and following timestamped messages with content in the same file and thread are ordered and fall on that same local date. Their exact time remains unknown; a bound is used only for sorting. Head, tail, invalid, reversed and cross-day bounds remain unassignable. The manifest counts fallbacks for the selected date and unassignable events across all scanned files, and reports a gap when any are unassignable. Real Qoder storage formats and DST-boundary behavior have not been verified; unsupported formats are not covered.

Redaction is best effort and covers the known secret shapes, not every credential.

Antigravity (`agy`) defaults to `~/.gemini/antigravity-cli` and can be overridden with `--native-root agy=/path/to/antigravity-data-directory`; any directory holding `conversations/*.db` works, including `~/.gemini/antigravity` and `~/.gemini/antigravity-ide`. Each conversation database is opened read-only and every step's protobuf payload is decoded into one record: user prompt, assistant text with its reasoning, tool-call name and arguments, and subagent messages. The workspace folder from `conversation_summaries.db` is used as the project; conversation titles are not read. Steps whose payload carries no decoded text (status and system steps) are counted as `unrecognized_steps` and reported as a gap, so an upstream field rename surfaces as a gap instead of as silently missing content. `--native-root agy` covers the CLI, IDE and app data of Antigravity because all three share this layout.

The Gemini macOS app defaults to `--native-root gemini-app=~/Library/Caches/com.google.GeminiMacOS`. Its `Gemini/*/ChatInfo2.store` keeps chat and message metadata beside encrypted message bodies (`ZENCRYPTEDPROTOBYTES`), so only chat and message counts are recorded: this source exports no records and the manifest reports the gap together with the encrypted-body count. Gemini app message content is not recoverable locally.

