# Weixin Article CLI Integration Design

Date: 2026-04-03
Status: Draft approved in chat, pending file review

## Goal

Consolidate the WeChat Official Account export capabilities into `weixin-article` as the single maintained implementation, replacing the Bash-heavy `mp-article-exporter` workflow with a Python subcommand CLI that is easier to read, extend, and maintain.

## Scope

In scope:
- Make `weixin-article` the primary implementation
- Introduce a subcommand-based Python CLI
- Absorb the useful `mp-article-exporter` capabilities:
  - search account by keyword
  - search account by article URL
  - list account articles
  - download article content to file
  - query author info
  - query business info
  - monitor new articles by `fakeid`
- Remove the old Bash entrypoints rather than preserving compatibility wrappers
- Support a default monitor state directory with override options

Out of scope:
- Implementing WeChat hot-search support
- Preserving the old shell command interface
- Reworking the remote API contract
- Replacing `wechat-article-search` or `wechat-article-fetcher`

## Why This Change

`mp-article-exporter` proved useful, but its implementation is fragmented across shell scripts, with duplicated request logic, brittle output parsing, and environment-specific assumptions. `weixin-article` already has the better foundation: a Python API client, clearer extension points, and closer alignment with the desired end state.

The integration should keep the proven capabilities while moving them into a single, layered Python implementation.

## Target Structure

`weixin-article/` becomes the only maintained implementation directory for the API-backed workflow.

Planned structure:

```text
weixin-article/
├── SKILL.md
├── pyproject.toml
├── user-data/
├── scripts/
│   ├── cli.py
│   ├── client.py
│   ├── service.py
│   ├── state.py
│   ├── output.py
│   ├── check_recent_articles.py
│   ├── get_jingbei_articles.py
│   └── weixin_api_client.py
└── references/
```

Module responsibilities:
- `client.py`
  Raw HTTP client for `down.mptext.top`, auth handling, low-level request/response behavior.
- `service.py`
  Business operations built on the client, including response normalization.
- `state.py`
  State-file handling for article monitoring.
- `output.py`
  Human-readable and JSON output formatting plus file writing.
- `cli.py`
  Subcommand entrypoint and argument parsing.
- `weixin_api_client.py`
  Reduced to a thin compatibility module or re-export layer inside the new Python structure.

## CLI Design

Primary entrypoint:

```bash
uv run python scripts/cli.py <subcommand> ...
```

Planned subcommands:

```text
search-account <keyword>
search-account-by-url <article_url>
list-articles <fakeid> [--begin N] [--size N] [--json]
download <article_url> [--format html|markdown|text|json] [--output PATH]
author-info <fakeid> [--json]
biz-info <fakeid> [--key X_WECHAT_KEY] [--json]
monitor <fakeid> [--limit N] [--state-dir PATH] [--summary-file PATH] [--json]
```

Output rules:
- Default output is human-readable terminal text
- `--json` returns machine-friendly structured output
- File-oriented commands print absolute output paths
- Error output is explicit and actionable

## Data Model and Normalization

The remote API is not fully stable across docs and runtime responses. The most important normalization layer belongs in `service.py`, not in CLI code.

Normalization rules:
- account search responses are normalized to a list of account records with stable keys:
  - `nickname`
  - `alias`
  - `fakeid`
  - `service_type`
  - `verify_status`
  - `signature`
- article list responses are normalized from the actual `articles` payload into stable article records:
  - `aid`
  - `title`
  - `author_name`
  - `link`
  - `digest`
  - `create_time`
  - `appmsgid`
  - `itemidx`
- monitor logic always works against normalized article records

This keeps the CLI layer free from response-shape branching and prevents the current drift seen in `weixin-article` example scripts.

## Authentication Strategy

Auth source priority:
1. `MPTEXT_API_KEY`
2. `WEIXIN_API_KEY`
3. `~/.claude/.weixin_api_key`

Design rules:
- one helper resolves the current key
- one helper persists a key when explicitly needed
- commands fail with a clear error if auth is required but missing
- non-auth endpoints continue to work without a key

## Monitor Design

The `monitor` subcommand tracks newly published articles for a given `fakeid`.

State behavior:
- default state directory: `weixin-article/user-data/monitor/`
- optional override: `--state-dir`
- state file name derived from `fakeid`
- first run stores the latest seen article marker and returns the initial window
- subsequent runs return only unseen articles

Tracked value:
- prefer `aid` as the stable change marker

Outputs:
- terminal summary by default
- optional summary file
- optional JSON output

## Migration Plan

Implementation migration order:

1. Introduce the new layered Python modules in `weixin-article`
2. Move all useful `mp-article-exporter` behaviors into `service.py` and `cli.py`
3. Update `SKILL.md` to document the new CLI
4. Remove Bash scripts from `mp-article-exporter`
5. Keep only minimal documentation in `mp-article-exporter` stating that the functionality has been consolidated into `weixin-article`

No compatibility wrapper is retained.

## Error Handling

Expected failures should produce structured user-facing errors, not stack traces:
- missing API key
- invalid `fakeid`
- API auth failure
- empty account search result
- empty article list
- download failure
- malformed state file

Behavior:
- catch specific request and parsing errors
- print concise `❌` diagnostics for terminal mode
- return structured JSON errors under `--json`

## Testing Plan

Minimum verification set:
- account search succeeds with a known keyword
- account lookup by article URL succeeds
- article listing succeeds for a known `fakeid`
- article download writes a file
- monitor first run creates state
- monitor second run only returns unseen items
- author info command succeeds
- business info command succeeds when data is available

Operational validation:
- `uv run python scripts/cli.py search-account "人工智能"`
- `uv run python scripts/cli.py search-account-by-url "<mp_url>"`
- `uv run python scripts/cli.py list-articles "<fakeid>"`
- `uv run python scripts/cli.py download "<mp_url>" --format markdown`
- `uv run python scripts/cli.py monitor "<fakeid>"`

## Risks

- The remote API response format may continue drifting from the docs
- Some fields may be absent across accounts or article types
- The monitoring logic depends on `aid` remaining stable and ordered
- Removing the old shell scripts is a breaking change for any external automation still using them

## Recommendation

Proceed with the layered Python integration in `weixin-article`, then delete the old Bash entrypoints from `mp-article-exporter`. This yields a single maintained implementation with clear module boundaries and a CLI that is suitable for both manual usage and future automation.
