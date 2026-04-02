---
name: weixin-article
description: Manage and export WeChat Official Account articles. Use this skill when users need to search WeChat accounts, retrieve article lists, download article content (HTML/Markdown/Text), or query account information. Integrates with the WeChat article export API at https://down.mptext.top.
---

# WeChat Article Export

## Overview

Enable search, retrieval, and export of WeChat Official Account (公众号) articles through the external API service at https://down.mptext.top. Supports searching accounts by keyword or article URL, fetching historical article lists, and downloading content in multiple formats.

**Prerequisites:**
- API authentication key from https://down.mptext.top (obtain by QR code login)
- For high-volume usage: consider private deployment

## Quick Start

### Obtain API Key

1. Visit https://down.mptext.top
2. Scan QR code to login with WeChat
3. The API key is automatically available after login
4. Key is refreshed with each login and expires when session expires

**Note:** Currently free, but may become paid. API key is transmitted via `X-Auth-Key` header or `auth-key` cookie.

---

## Core Capabilities

### 1. Search WeChat Official Accounts

Find accounts by keyword or article URL.

**Use when:** User wants to find a specific WeChat Official Account or identify which account published an article.

**Methods:**
- **By keyword:** Search account names using the `search-account` CLI subcommand
- **By article URL:** Identify account from article URL using `search-account-by-url`

**Example workflow:**
```
User: "搜索公众号 '科技观察'"
→ Use search_account_by_keyword("科技观察")
→ Returns account list with fakeid, name, alias
```

---

### 2. Get Article List

Retrieve historical articles from a specific account.

**Use when:** User needs to browse or analyze articles from a WeChat Official Account.

**Method:** `list-articles <fakeid> [--begin N] [--size N]`

**Key parameters:**
- `fakeid`: Account ID (from search results)
- `begin`: Pagination start index (default: 0)
- `size`: Messages to return (max: 20, one message may contain multiple articles)

**Example workflow:**
```
User: "获取这个公众号的文章列表"
→ First search to get fakeid
→ Then call get_article_list(fakeid, size=20)
→ Returns article list with titles, URLs, publish dates
```

---

### 3. Download Article Content

Download full article content in various formats.

**Use when:** User wants to save or analyze article content.

**Method:** `download <article_url> [--format markdown] [--output PATH]`

**Supported formats:**
- `html`: Full HTML with styling
- `markdown`: Converted Markdown (recommended for analysis)
- `text`: Plain text only

**Note:** This endpoint does NOT require authentication.

**Example workflow:**
```
User: "下载这篇文章的Markdown格式"
→ Extract article URL from article list
→ Call download_article(url, "markdown")
→ Save or display content
```

---

### 4. Query Account Information

Get WeChat Official Account owner details.

**Use when:** User needs account verification or business entity information.

**Methods:**
- `author-info <fakeid>`: Get author/owner information
- `biz-info <fakeid> [--key X_WECHAT_KEY]`: Get business entity info

**Note:** `author-info` is currently usable without auth in practice. `biz-info` is less stable and should not be assumed to be unauthenticated despite older docs claiming so.

---

## CLI Entry Point

The primary interface is the subcommand CLI:

```bash
uv run weixin-article search-account "科技观察"
uv run weixin-article search-account-by-url "https://mp.weixin.qq.com/s/xxx"
uv run weixin-article list-articles <fakeid>
uv run weixin-article download "https://mp.weixin.qq.com/s/xxx" --format markdown
uv run weixin-article author-info <fakeid>
uv run weixin-article biz-info <fakeid>
uv run weixin-article monitor <fakeid> --summary-file ./summary.txt
```

`scripts/weixin_api_client.py` remains only as a thin compatibility wrapper for direct Python API use.

## Common Workflows

### Workflow: Export All Articles from an Account

```
1. Search account by keyword → get fakeid
2. Loop through article list with pagination (begin += size)
3. For each article:
   a. Download content in Markdown format
   b. Save to file with title as filename
4. Compile into archive or export as needed
```

### Workflow: Analyze Article Topics

```
1. Get article list from target account
2. Download articles in Markdown format
3. Use LLM or NLP tools to extract topics/keywords
4. Generate summary report
```

### Workflow: Monitor New Articles

```
1. Store previously fetched article URLs
2. Periodically call get_article_list()
3. Compare with stored URLs to identify new articles
4. Download and process new content
```

---

## Using the Python Script

**Programmatic usage:**
```python
from scripts.weixin_api_client import WeixinArticleClient

client = WeixinArticleClient(auth_key="your_key_here")
accounts = client.search_account_by_keyword("科技")
articles = client.get_article_list(accounts[0]["fakeid"])
content = client.download_article(articles[0]["url"], "markdown")
```

---

## Error Handling

**Common issues:**
- **401 Unauthorized:** API key expired or invalid → Auto-refresh key (see Token Auto-Refresh section)
- **429 Rate Limit:** Too many requests → Implement backoff/delay
- **Invalid fakeid:** Account not found → Re-search to get correct ID

**Best practices:**
- Cache account search results to avoid repeated API calls
- Use pagination for large article lists
- Handle network errors with retry logic
- Validate URLs before download operations

---

## Token Auto-Refresh

When API calls return **401 Unauthorized**, refresh the API key and retry the command.

### Automatic Refresh Process

1. **Detect Token Expiry**: API returns 401 status code
2. **Fetch New Key**: Navigate to https://down.mptext.top/dashboard/api and click "查询API密钥" button
3. **Save to Local**: Store the new key in `~/.claude/.weixin_api_key`
4. **Retry Request**: Run the CLI command again with the refreshed key

### Manual Key Refresh

If you need to manually refresh the API key:

```bash
# Option 1: Use browser tool
1. Navigate to https://down.mptext.top/dashboard/api
2. Login with WeChat QR code
3. Click "查询API密钥" button
4. Copy the displayed API key

# Option 2: Update the local key file directly
printf '%s' "YOUR_NEW_KEY" > ~/.claude/.weixin_api_key
```

### Key Storage

The API key is stored at:
- **Path**: `~/.claude/.weixin_api_key`
- **Format**: Plain text file containing only the key

---

## API Limits and Notes

- Maximum `size` parameter: 20 for list endpoints
- Download endpoint: No authentication required
- Author/Biz info endpoints: No authentication required
- Authentication key: Synced with website login session
- Current status: Free (may change to paid)
- High volume: Consider private deployment

---

## Resources

### scripts/weixin_api_client.py

Python API client with full implementation of all endpoints. Includes:

- `WeixinArticleClient` class with all API methods
- CLI interface for direct execution
- Proper error handling and type hints
- Can be executed standalone or imported as module

**When to use:**
- Direct programmatic access to the API
- Building automation scripts
- Batch operations on articles/accounts

### references/api_docs.md

This reference has been replaced by `references/API_MPText.md`.

Use `references/API_MPText.md` as the verified reference because it reflects actual 2026-04-03 endpoint behavior, including:

- `/api/public/v1/article` returning `articles`
- `/api/public/v1/accountbyurl` being unstable on real samples
- `/api/public/beta/aboutbiz` drifting from the older “no auth required” claim

The older static API summary is no longer the preferred source of truth.

**When to use:**
- Need detailed API parameter reference
- Understanding response structures
- Building custom integrations
