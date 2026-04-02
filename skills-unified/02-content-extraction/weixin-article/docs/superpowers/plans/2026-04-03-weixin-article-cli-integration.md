# Weixin Article CLI Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild `weixin-article` as the single Python implementation for WeChat Official Account export workflows and remove the old Bash-based `mp-article-exporter` entrypoints.

**Architecture:** Split the implementation into a low-level API client, a service layer that normalizes the remote API responses, and a subcommand CLI that handles input, formatting, and file output. Keep auth resolution and monitor state management centralized so operational behavior is consistent across commands.

**Tech Stack:** Python 3.10+, `requests`, `argparse`, `pathlib`, `json`

---

### Task 1: Create the New Python Module Layout

**Files:**
- Create: `weixin-article/scripts/client.py`
- Create: `weixin-article/scripts/service.py`
- Create: `weixin-article/scripts/state.py`
- Create: `weixin-article/scripts/output.py`
- Create: `weixin-article/scripts/cli.py`
- Modify: `weixin-article/scripts/weixin_api_client.py`

- [ ] Step 1: Create focused modules for auth, API calls, service logic, state, output, and CLI.
- [ ] Step 2: Keep `weixin_api_client.py` as a thin compatibility layer over the new client/service code.
- [ ] Step 3: Ensure all imports work under `uv run python scripts/cli.py ...`.

### Task 2: Normalize API Behaviors in the Service Layer

**Files:**
- Modify: `weixin-article/scripts/client.py`
- Modify: `weixin-article/scripts/service.py`

- [ ] Step 1: Add auth resolution using `MPTEXT_API_KEY`, `WEIXIN_API_KEY`, then `~/.claude/.weixin_api_key`.
- [ ] Step 2: Implement raw client methods for search, URL reverse lookup, article list, download, author info, and biz info.
- [ ] Step 3: Normalize account and article payloads so CLI code does not branch on API shape.
- [ ] Step 4: Add structured error handling for auth failures, missing data, and bad responses.

### Task 3: Build the Subcommand CLI

**Files:**
- Modify: `weixin-article/scripts/cli.py`
- Modify: `weixin-article/scripts/output.py`

- [ ] Step 1: Implement subcommands:
  - `search-account`
  - `search-account-by-url`
  - `list-articles`
  - `download`
  - `author-info`
  - `biz-info`
  - `monitor`
- [ ] Step 2: Support readable terminal output by default and `--json` for machine-readable output.
- [ ] Step 3: Make file-writing commands print absolute output paths.

### Task 4: Add Monitor State Management

**Files:**
- Modify: `weixin-article/scripts/state.py`
- Modify: `weixin-article/scripts/service.py`
- Modify: `weixin-article/scripts/cli.py`

- [ ] Step 1: Store monitor state under `weixin-article/user-data/monitor/` by default.
- [ ] Step 2: Allow overriding state directory via CLI argument.
- [ ] Step 3: Track latest seen `aid` per `fakeid`.
- [ ] Step 4: Return only unseen articles on subsequent runs.

### Task 5: Update Existing Helper Scripts

**Files:**
- Modify: `weixin-article/scripts/check_recent_articles.py`
- Modify: `weixin-article/scripts/get_jingbei_articles.py`

- [ ] Step 1: Repoint these scripts to the new service layer instead of raw duplicated request code.
- [ ] Step 2: Preserve their current workflow while removing duplicated parsing logic.

### Task 6: Update Skill Documentation

**Files:**
- Modify: `weixin-article/SKILL.md`
- Modify: `weixin-article/references/api_docs.md`

- [ ] Step 1: Document the new subcommand-based CLI.
- [ ] Step 2: Remove or correct drifted descriptions about response shapes where needed.
- [ ] Step 3: Clearly state that `weixin-article` is now the primary maintained entrypoint.

### Task 7: Retire mp-article-exporter Shell Entry Points

**Files:**
- Modify: `mp-article-exporter/SKILL.md`
- Modify: `mp-article-exporter/README.md`
- Delete: `mp-article-exporter/scripts/download_article.sh`
- Delete: `mp-article-exporter/scripts/download_content.sh`
- Delete: `mp-article-exporter/scripts/fetch_articles.sh`
- Delete: `mp-article-exporter/scripts/fetch_new_articles.sh`
- Delete: `mp-article-exporter/scripts/get_account_by_url.sh`
- Delete: `mp-article-exporter/scripts/get_author_info.sh`
- Delete: `mp-article-exporter/scripts/get_business_info.sh`
- Delete: `mp-article-exporter/scripts/search_account.sh`

- [ ] Step 1: Remove the Bash scripts.
- [ ] Step 2: Replace docs with a short migration note pointing to `weixin-article`.
- [ ] Step 3: Keep only reference material that still adds value.

### Task 8: Validate the Integrated Workflow

**Files:**
- Modify: `progress.md`
- Modify: `findings.md`

- [ ] Step 1: Run `uv run python scripts/cli.py search-account "人工智能"`.
- [ ] Step 2: Run `uv run python scripts/cli.py search-account-by-url "<mp_url>"`.
- [ ] Step 3: Run `uv run python scripts/cli.py list-articles "<fakeid>"`.
- [ ] Step 4: Run `uv run python scripts/cli.py download "<mp_url>" --format markdown`.
- [ ] Step 5: Run `uv run python scripts/cli.py monitor "<fakeid>"` twice to verify state behavior.
- [ ] Step 6: Record outcomes and remaining risks.
