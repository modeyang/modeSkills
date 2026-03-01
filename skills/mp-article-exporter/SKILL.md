---
name: mp-article-exporter
description: "Export WeChat MP (公众号) articles via mptext.top API. Use when user needs to: (1) Search WeChat official accounts by keyword, (2) Get account info from article URL, (3) Fetch article lists from accounts, (4) Download articles in HTML/Markdown/Text/JSON formats, (5) Query account author info. Requires API key from https://down.mptext.top"
metadata:
  {
    "openclaw":
      {
        "emoji": "📰",
        "requires": { "env": ["MPTEXT_API_KEY"] },
      },
  }
---

# MP Article Exporter

Export WeChat MP (公众号) articles via mptext.top API.

## Prerequisites

1. Visit https://down.mptext.top and login via WeChat QR code
2. Get API key from dashboard (auto-refreshed on login)
3. Set environment variable: `export MPTEXT_API_KEY=your_api_key`

**Note**: API key is linked to website session. When login expires, API key becomes invalid.

## Quick Start

```bash
# Search accounts by keyword
./scripts/search_account.sh "铁路12306"

# Get account info from article URL
./scripts/get_account_by_url.sh "https://mp.weixin.qq.com/s/xxx"

# Fetch articles from account
./scripts/fetch_articles.sh "MzA3NzAyMzMyMA==" 0 10

# Download article content
./scripts/download_article.sh "https://mp.weixin.qq.com/s/xxx" markdown

# Query account author info
./scripts/get_author_info.sh "MzA3NzAyMzMyMA=="
```

## Available Scripts

| Script | Purpose |
|--------|---------|
| `search_account.sh` | Search accounts by keyword |
| `get_account_by_url.sh` | Get account info from article URL |
| `fetch_articles.sh` | Fetch article list from account |
| `fetch_new_articles.sh` | Fetch only new articles (with state tracking) |
| `download_article.sh` | Download article in various formats |
| `download_content.sh` | Download raw article content |
| `get_author_info.sh` | Query account author information |
| `get_business_info.sh` | Query account business information |

## API Overview

Base URL: `https://down.mptext.top`

Authentication: Via `X-Auth-Key` header

### Endpoints

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/api/public/v1/account` | GET | Yes | Search accounts by keyword |
| `/api/public/v1/accountbyurl` | GET | Yes | Get account by article URL |
| `/api/public/v1/article` | GET | Yes | Get article list from account |
| `/api/public/v1/download` | GET | No | Download article content |
| `/api/public/beta/authorinfo` | GET | No | Query account author info |
| `/api/public/beta/aboutbiz` | GET | No | Query account business info |

## Scheduled Monitoring

For automated monitoring tasks, see `/root/clawd/crons/` directory.

Example: `crons/cailianshe-monitor/` - Monitors 财联社 and 口罩哥研报60秒 accounts.

## References

- [API Documentation](references/api_docs.md) - Full API reference
- [Configuration](references/config.json) - Skill configuration
