# Douyin Monitor Operator Runbook

Last updated: 2026-07-26

## 1. Operating boundary

This repository is the canonical implementation. It manages Douyin bloggers, videos, monitor state, and a local dashboard backed by SQLite.

The following are outside this release: INVESTRAG processing, transcript production, historical Signal scans, and notifications. Do not add local Hermes runtime metadata or operational reference collections to the repository. Cookies, logs, database WAL/SHM files, caches, and populated runtime databases are local-only.

## 2. Install and configure

From the skill root:

```bash
uv sync
cp .env.example .env
set -a
. ./.env
set +a
```

The application reads environment variables; it does not load `.env` automatically. Source the file as shown above before starting a command or configure the same values in the supervising service. Keep `.env` local and restrict its permissions when it contains a Cookie:

```bash
chmod 600 .env
```

Core environment settings are documented in `.env.example`. `DOUYIN_PARSER_DIR` may point to a local `douyin-parser` skill directory. When it is unset, the client discovers supported installation layouts and reports the paths it checked if discovery fails.

Never put Cookie contents, API credentials, or other secret-like values in tracked documentation, examples, logs, or command output.

## 3. Storage contract

SQLite at `user-data/monitor.db` is the default authoritative store:

```bash
uv run python scripts/main.py blogger list
uv run python scripts/main.py state show
```

The former JSON store remains available for compatibility only:

```bash
uv run python scripts/main.py --backend json blogger list
```

Do not alternate backends unintentionally: they are separate stores and do not synchronize automatically.

## 4. Start and stop the dashboard

Use either supported foreground entry point:

```bash
uv run python -m web.server --port 8765
./scripts/start_dashboard.command --port 8765
```

For unattended browser behavior while retaining foreground logs:

```bash
./scripts/start_dashboard.command --port 8765 --no-open
```

The launcher resolves its own installation directory, checks for `uv`, and replaces itself with the server process. It does not use `nohup`, create hidden log files, or embed a machine-specific path. Stop it with `Ctrl-C` or the service manager supervising the foreground process.

The server always binds to `127.0.0.1`; verify it locally:

```bash
curl --fail http://127.0.0.1:8765/api/health
```

Do not expose the port on a public interface or install wildcard CORS. Remote access requires a separate authentication and threat-model review.

## 5. HTTP safety contract

HTTP methods reflect whether an action changes state:

- `GET` routes inspect health, bloggers, videos, statistics, scan status, or preview data without changing monitor records.
- `POST /api/blogger` creates a blogger.
- `PUT /api/blogger/{id}` updates a blogger.
- `DELETE /api/blogger/{id}` removes a blogger.
- `POST /api/scan` starts a full scan.
- `POST /api/blogger/{id}/sync` starts a single-blogger sync.

Never replace a mutating request with `GET`. Clients should treat HTTP `409` as an already-running scan and handle controlled `404`/`422` responses without retry storms.

## 6. Safe database synchronization

The database merge utility plans only unless `--apply` is present. Use explicit paths during operator work:

```bash
uv run python scripts/sync_from_hermes.py \
  --source /path/to/source-monitor.db \
  --destination user-data/monitor.db
```

Review the JSON report before continuing. Confirm the source/destination totals, pending inserts, and conflicts. Empty, unknown, ambiguous, or orphaned ownership must remain a conflict; do not edit the source merely to force a larger imported count.

Apply only the reviewed plan:

```bash
uv run python scripts/sync_from_hermes.py \
  --source /path/to/source-monitor.db \
  --destination user-data/monitor.db \
  --apply
```

Before inserting, the tool creates an integrity-checked `monitor.backup-<timestamp>.db` beside the destination. It inserts missing rows only and preserves existing destination values. Run the dry-run command again after apply; resolvable pending inserts should be zero, while unresolved conflicts remain explicit.

Only the compatible SQLite records are merged. Do not copy cookies, logs, WAL/SHM files, `.omc`, `.omx`, caches, virtual environments, local tool metadata, or any file from Hermes `references/`.

### Restore a synchronization backup

1. Stop dashboard and monitor writers.
2. Preserve the current destination under a new diagnostic name.
3. Copy the selected timestamped backup to `user-data/monitor.db`.
4. Run `PRAGMA integrity_check` or the automated test suite before restarting writers.
5. Start the dashboard and verify `/api/health`, blogger totals, and a read-only list query.

Never overwrite the only backup, and never restore while another process is writing the database.

## 7. Output and failure handling

The CLI treats `stdout` as its JSON contract. Send operator diagnostics to `stderr`. For large history results, redirect to a file and pass the file path onward:

```bash
uv run python scripts/main.py monitor range \
  --start 2026-07-01 --end 2026-07-27 --all \
  > user-data/range-2026-07.json
```

If Douyin returns WAF or anti-bot behavior, report that failure explicitly. Do not label a partial response as complete, and do not keep retrying at high frequency. Revalidate local Cookie configuration, reduce request frequency, and rerun a small scoped request first.

## 8. Routine checks

```bash
uv run python scripts/main.py blogger list
uv run python scripts/main.py state show
uv run pytest tests -q
python3 -m py_compile scripts/*.py web/*.py tests/*.py douyin_monitor.py
git -C ../../.. diff --check -- skills-unified/02-content-extraction/douyin-monitor
```

Operator checklist:

- [ ] Dashboard health responds only on the loopback address.
- [ ] CLI output parses as JSON and contains no diagnostics on `stdout`.
- [ ] SQLite is the intended active backend.
- [ ] Parser discovery succeeds or reports its checked paths clearly.
- [ ] WAF/authentication failures are visible and not counted as complete results.
- [ ] Runtime files and populated secrets remain untracked.
