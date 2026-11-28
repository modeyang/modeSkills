# Douyin Monitor

Repository-owned Douyin blogger monitoring and local management dashboard. SQLite is the canonical store; commands keep `stdout` machine-readable JSON so external workflows can consume results reliably.

## Install

```bash
uv sync
uv run python scripts/main.py --help
```

Cookie values are local runtime secrets. Prefer environment variables, never commit a populated `.env` or `user-data/cookie.json`, and keep all generated state under `user-data/` out of source control.

## Command line

The CLI uses `user-data/monitor.db` through SQLite by default:

```bash
uv run python scripts/main.py blogger add "https://v.douyin.com/example/" --alias example
uv run python scripts/main.py blogger list
uv run python scripts/main.py monitor latest --all
uv run python scripts/main.py monitor date --date 2026-07-27 --blogger example
uv run python scripts/main.py monitor range --start 2026-07-20 --end 2026-07-27 --all
uv run python scripts/main.py state show
```

The file-backed JSON implementation remains available only as an explicit compatibility mode. Because `--backend` is a global option, place it before the command:

```bash
uv run python scripts/main.py --backend json blogger list
```

## Local dashboard

Start the management dashboard with either entry point:

```bash
uv run python -m web.server
./scripts/start_dashboard.command
```

Both accept `--port`, `--no-open`, and `--db`. For example:

```bash
./scripts/start_dashboard.command --port 8765 --no-open
```

Open `http://127.0.0.1:8765/`. The server is fixed to `127.0.0.1`; it does not accept a public bind address and does not install wildcard CORS.

API semantics are deliberate:

- `GET` routes are read-only.
- Blogger creation, full scans, and per-blogger sync use `POST`.
- Blogger edits use `PUT`; removal uses `DELETE`.
- A conflicting active scan returns HTTP `409`; invalid input and missing bloggers use controlled HTTP errors.

Do not convert a mutation to `GET`, expose the service beyond loopback, or place it behind a public tunnel without a separately reviewed authentication design.

## Fetch fallback and result coverage

`fetch_mode=auto` tries the existing HTTP endpoint first, then the signed `bsk` channel. If the signed browser channel is unavailable/cannot capture or there is no Cookie, it invokes the local `ego-browser` CLI, reads video links currently rendered on the public blogger profile, and verifies each through the discovered `douyin-parser` installation. This fallback uses the already-installed Ego Lite runtime; it adds no Python package.

Ego capture is best-effort: it does not scroll or prove page exhaustion. Returned videos are reported with blogger status `partial` and `error.code=incomplete_capture`; these records may be stored for inspection, but the latest-seen checkpoint is deliberately not advanced. A partial run is not evidence that no other videos exist. `fetch_mode=http` and explicit `fetch_mode=browser` retain their existing behavior.

## Parser discovery

Video-link-to-blogger resolution runs the separate `douyin-parser` skill. Set an explicit local location when it is not installed in a supported discovery path:

```bash
export DOUYIN_PARSER_DIR="/path/to/douyin-parser"
```

The resolver checks `DOUYIN_PARSER_DIR` first, then the supported local Hermes layouts, and reports all checked paths when none exists. No machine-specific parser path is embedded in this repository.

## Safe database synchronization

The Hermes database merge tool is read-only by default. Always inspect its JSON plan before applying it:

```bash
uv run python scripts/sync_from_hermes.py \
  --source /path/to/source-monitor.db \
  --destination user-data/monitor.db
```

Apply the reviewed plan explicitly:

```bash
uv run python scripts/sync_from_hermes.py \
  --source /path/to/source-monitor.db \
  --destination user-data/monitor.db \
  --apply
```

`--apply` creates and integrity-checks a timestamped SQLite backup next to the destination before inserting missing rows. The merge is insert-only: destination values are preserved, unresolved ownership remains a reported conflict, and a follow-up dry run should report zero resolvable pending inserts.

Only database records are eligible for this synchronization. Cookies, logs, WAL/SHM files, local tool metadata, caches, and bulk Hermes reference notes are excluded.

## Durable workflow rules

- Keep command `stdout` as valid JSON; diagnostics belong on `stderr`.
- Write large results to files and return their paths instead of flooding command output.
- Report WAF or anti-bot failures explicitly; never present partial results as complete.
- Discover parser locations through the configured resolver; never hard-code a user path.

## Scope boundary

INVESTRAG processing is out of scope for this release. Transcript production, historical Signal scans, and notification workflows are also deferred to a separate project. This skill only monitors Douyin, stores its own state, and serves its loopback management interface.

## Verify

Run these checks from the skill root:

```bash
uv run pytest tests -q
python3 -m py_compile scripts/*.py web/*.py tests/*.py douyin_monitor.py
git -C ../../.. diff --check -- skills-unified/02-content-extraction/douyin-monitor
```

Operational recovery and security details are in `docs/operator-runbook.md`; changes are recorded in `CHANGELOG.md`.
