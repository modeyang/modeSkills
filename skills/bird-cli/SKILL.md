---
name: bird-cli
description: This skill should be used when working with X/Twitter (formerly Twitter) for automated posting, reading, or monitoring. Use when the user needs to tweet, reply, search tweets, manage bookmarks, analyze engagement, monitor mentions, or build social media automation workflows. Particularly valuable for AI agents that need to interact with X/Twitter programmatically.
---

# Bird CLI

## Overview

Bird is a fast X/Twitter CLI tool that enables AI agents and automation scripts to interact with X/Twitter programmatically. Use this skill when building social media automation, monitoring systems, or when users need to post, read, or analyze tweets via command line or as a library in code.

## When to Use This Skill

Invoke this skill when the user wants to:

- **Post content**: Tweet, reply, or engage on X/Twitter
- **Monitor activity**: Track mentions, threads, or specific conversations
- **Analyze engagement**: Study bookmarks, likes, or follower patterns
- **Build automation**: Create bots for auto-replies, content scheduling, or social listening
- **Export data**: Extract tweets, threads, or user data in JSON format for analysis
- **Script interactions**: Integrate X/Twitter into workflows, CI/CD pipelines, or data pipelines

## Core Capabilities

### 1. Tweet Operations

Create and send tweets with media support.

**Basic posting:**
```bash
bird tweet "Your tweet content here"
```

**With media (up to 4 images or 1 video):**
```bash
bird tweet "Check this out!" \
  --media image1.png \
  --media image2.png \
  --alt "First image description" \
  --alt "Second image description"
```

**Reply to existing tweets:**
```bash
bird reply 1234567890123456789 "Great point!"
bird reply https://x.com/user/status/1234567890123456789 "I agree"
```

**Supported media formats**: jpg, jpeg, png, webp, gif, mp4, mov

### 2. Reading and Discovery

Fetch tweet content, threads, and conversations.

**Read a single tweet:**
```bash
# Text format
bird read 1234567890123456789

# JSON format (for automation)
bird read 1234567890123456789 --json
```

**Analyze entire threads:**
```bash
bird thread https://x.com/user/status/1234567890123456789 --json
```

**Search tweets:**
```bash
# Basic search
bird search "AI agents" -n 10

# Advanced search with operators
bird search "from:steipete AI" -n 20 --json
bird search "#javascript filter:media" -n 15
```

**Get mentions:**
```bash
# Your mentions
bird mentions -n 10

# Another user's mentions
bird mentions --user @username -n 20 --json
```

### 3. Social Graph Operations

Manage bookmarks and analyze your social network.

**Bookmarks:**
```bash
# Recent bookmarks
bird bookmarks -n 10

# All bookmarks (for analysis)
bird bookmarks --all --json

# Specific folder
bird bookmarks --folder-id 123456789123456789 -n 20

# Remove bookmarks
bird unbookmark 1234567890123456789
bird unbookmark https://x.com/user/status/111 https://x.com/user/status/222
```

**Followers and following:**
```bash
# Your followers
bird followers -n 50 --json

# Users you follow
bird following -n 50 --json

# Another user's network (by user ID)
bird followers --user 12345678 -n 100 --json
```

**Likes:**
```bash
bird likes -n 20 --json
```

### 4. Authentication

Bird uses cookie-based authentication from your browser. No password required.

**Check authentication status:**
```bash
bird whoami     # Show logged-in account
bird check      # Show credential source
```

**Authentication sources (in order of precedence):**

1. CLI flags: `--auth-token`, `--ct0`
2. Environment variables: `AUTH_TOKEN`, `CT0`
3. Browser cookies: Safari, Chrome, Firefox
4. agent-browser CLI: `agent-browser cookies get`

**Override cookie source:**
```bash
bird --cookie-source safari whoami
bird --chrome-profile "Profile 1" tweet "Hello"
```

#### Using agent-browser to Get Auth Cookies

For automated workflows, use `agent-browser` CLI to extract `AUTH_TOKEN` and `CT0` from browser cookies:

```bash
# Get all cookies and extract AUTH_TOKEN and CT0
agent-browser cookies get 2>/dev/null | grep -oE 'auth_token=[^;]+|ct0=[^;]+' | sed 's/=/="/;s/$/"/' | tr '\n' ' '
```

**Quick setup script:**
```bash
#!/bin/bash
# get_x_auth.sh - Extract X auth cookies via agent-browser

COOKIES=$(agent-browser cookies get 2>/dev/null)

AUTH_TOKEN=$(echo "$COOKIES" | grep -oE 'auth_token=[^;]+' | cut -d= -f2)
CT0=$(echo "$COOKIES" | grep -oE 'ct0=[^;]+' | cut -d= -f2)

if [ -n "$AUTH_TOKEN" ]; then
    export AUTH_TOKEN
    echo "AUTH_TOKEN set"
fi

if [ -n "$CT0" ]; then
    export CT0
    echo "CT0 set"
fi

# Use with bird
bird whoami
```

**Note**: Ensure Chrome is running with remote debugging (`chrome --remote-debugging-port=9222`) or use `agent-browser` which manages its own browser instance.

### 5. Output Formats

Control output for human reading or machine processing.

**JSON mode (for automation):**
```bash
bird read 1234567890123456789 --json | jq '.author.username'
bird search "AI" -n 5 --json | jq '.[].text'
```

**Plain mode (for scripts, no emoji/color):**
```bash
bird tweet "Automated tweet" --plain
```

**Quote depth control:**
```bash
# Include nested quoted tweets
bird read 1234567890123456789 --json --quote-depth 2

# Disable quoted tweets
bird read 1234567890123456789 --json --quote-depth 0
```

## Automation Workflows

This skill includes example automation scripts in `scripts/` directory.

### Bookmark Analysis

Analyze your bookmarks for trends, top authors, and engagement patterns.

**Run the analyzer:**
```bash
python scripts/bookmark_analyzer.py --output report.md
```

**With pagination limit:**
```bash
python scripts/bookmark_analyzer.py --max-pages 5 --output analysis.md
```

**Output includes:**
- Engagement statistics (avg likes, retweets, replies)
- Top authors you bookmark most
- Topic analysis by word frequency
- Posting time distribution
- Top bookmarks by engagement

**Use case**: Regular analysis of saved content to identify learning patterns, influential voices, or trending topics in your network.

### Auto-Reply Bot

Monitor mentions and automatically reply based on keyword matching.

**Configuration** (`assets/auto_reply_config.json`):
```json
{
  "keywords": {
    "help": "Thanks for reaching out! Check our docs at https://example.com/docs",
    "demo": "Try our demo at https://example.com/demo",
    "bug": "Please file a bug report at https://github.com/org/repo/issues"
  },
  "check_interval": 300,
  "max_replies_per_run": 5
}
```

**Run once (test mode):**
```bash
python scripts/auto_reply.py --config config.json --dry-run --once
```

**Run continuously:**
```bash
python scripts/auto_reply.py --config config.json
```

**Use case**: Customer support automation, community management, FAQ responses for product launches.

### Thread Monitoring

Monitor a specific thread for new replies and get notifications.

**Run the monitor:**
```bash
bash scripts/thread_monitor.sh 1234567890123456789 60
# Or with URL
bash scripts/thread_monitor.sh https://x.com/user/status/1234567890123456789
```

**Features:**
- Real-time notification of new replies
- Tracks seen replies to avoid duplicates
- macOS notification support (via osascript)
- Configurable check interval

**Use case**: Monitor product announcements, track customer feedback, follow high-engagement threads.

## Working with JSON Output

Bird provides rich JSON output for automation and data analysis.

### Tweet Object Schema

```json
{
  "id": "1234567890123456789",
  "text": "Full tweet text including Notes/Articles",
  "author": {
    "username": "steipete",
    "name": "Peter Steinberger"
  },
  "authorId": "12345678",
  "createdAt": "2025-01-08T10:30:00.000Z",
  "replyCount": 5,
  "retweetCount": 12,
  "likeCount": 45,
  "conversationId": "1234567890123456789",
  "inReplyToStatusId": "1111111111111111111",
  "quotedTweet": { /* nested tweet object */ }
}
```

### User Object Schema

```json
{
  "id": "12345678",
  "username": "steipete",
  "name": "Peter Steinberger",
  "description": "Building AI tools",
  "followersCount": 5432,
  "followingCount": 234,
  "isBlueVerified": true,
  "profileImageUrl": "https://pbs.twimg.com/...",
  "createdAt": "2009-03-15T12:00:00.000Z"
}
```

### Processing Examples

**Extract usernames from search:**
```bash
bird search "AI agents" -n 20 --json | jq -r '.[].author.username' | sort -u
```

**Calculate average engagement:**
```bash
bird bookmarks --all --json | jq '[.[].likeCount] | add / length'
```

**Find high-engagement tweets:**
```bash
bird search "machine learning" -n 50 --json | \
  jq '[.[] | select(.likeCount > 100)] | sort_by(.likeCount) | reverse'
```

## Configuration

### Global Config

Create `~/.config/bird/config.json5` for persistent settings:

```json5
{
  // Cookie preferences (order matters)
  cookieSource: ["safari", "chrome", "firefox"],

  // Browser profiles (if using multiple)
  chromeProfile: "Default",

  // Request settings
  timeoutMs: 30000,
  quoteDepth: 1,

  // Output preferences
  plain: false,
  noEmoji: false,
  noColor: false
}
```

Use the template in `assets/config.json5` as a starting point.

### Environment Variables

```bash
# Authentication
export AUTH_TOKEN="your_auth_token"
export CT0="your_ct0_token"

# Settings
export BIRD_TIMEOUT_MS=30000
export BIRD_QUOTE_DEPTH=2
export BIRD_QUERY_IDS_CACHE=/custom/path/cache.json
```

## Error Handling

### Common Issues

**Authentication failed:**
```bash
# Check credential source
bird check

# Try specific browser
bird --cookie-source safari whoami
```

**Rate limiting (429 error):**
- Wait a few minutes before retrying
- Implement exponential backoff in automation scripts
- Reduce request frequency

**Query ID invalid (404 error):**
```bash
# Force refresh GraphQL query IDs
bird query-ids --fresh
```

**Media upload failed:**
- Verify file format (jpg, png, webp, gif, mp4, mov)
- Check file size (images <5MB, videos <512MB recommended)
- Ensure correct count (≤4 images or 1 video)

### Exit Codes

- **0**: Success
- **1**: Runtime error (network, auth, rate limit)
- **2**: Invalid usage (bad arguments, validation error)

Use in scripts:
```bash
if bird tweet "Test" --plain; then
  echo "Success"
else
  echo "Failed with code $?"
fi
```

## Advanced Usage

### Query ID Management

X/Twitter rotates GraphQL query IDs frequently. Bird handles this automatically but you can manage manually:

```bash
# View current query IDs
bird query-ids

# Force refresh
bird query-ids --fresh
```

**Auto-recovery**: On GraphQL 404 errors, Bird automatically refreshes and retries.

### Search Operators

Advanced search syntax for powerful queries:

```bash
# From specific user
bird search "from:username" -n 10

# To specific user (mentions)
bird search "to:username" -n 10

# With hashtag
bird search "#hashtag" -n 20

# Exact phrase
bird search '"exact phrase here"' -n 15

# With media only
bird search "keyword filter:media" -n 10

# With links only
bird search "keyword filter:links" -n 10

# Language filter
bird search "keyword lang:en" -n 10
```

### Scripting Best Practices

1. **Use `--json` flag** for reliable parsing
2. **Use `--plain` flag** for stable output (no emoji/color)
3. **Check exit codes** for error handling
4. **Set timeouts** via `--timeout` or config
5. **Handle rate limits** with exponential backoff
6. **Use env vars** for credentials (not CLI flags in logs)

Example robust script:
```bash
#!/bin/bash
set -e

# Fetch with error handling
if ! TWEETS=$(bird search "AI agents" -n 10 --json --plain); then
  echo "Error fetching tweets" >&2
  exit 1
fi

# Process with jq
echo "$TWEETS" | jq -r '.[] | "\(.author.username): \(.text)"'
```

## Library Usage

Bird can be used as a Node.js/TypeScript library:

```typescript
import { BirdClient } from '@steipete/bird';

const client = new BirdClient({
  authToken: process.env.AUTH_TOKEN,
  ct0: process.env.CT0
});

// Post a tweet
await client.tweet("Hello from code!");

// Read a tweet
const tweet = await client.read("1234567890123456789");
console.log(tweet.text);

// Search
const results = await client.search("AI agents", { count: 10 });
```

Refer to the package documentation for full API reference.

## Resources

### Scripts

This skill includes automation scripts:

1. **bookmark_analyzer.py**: Analyze bookmarks for trends and engagement
2. **auto_reply.py**: Monitor mentions and auto-reply based on keywords
3. **thread_monitor.sh**: Monitor threads for new replies with notifications
4. **get_x_auth.sh**: Extract AUTH_TOKEN and CT0 from browser via agent-browser

**Get auth cookies from browser:**
```bash
# Source the script to set AUTH_TOKEN and CT0 environment variables
source scripts/get_x_auth.sh

# Now bird commands will work
bird whoami
bird tweet "Hello from automation!"
```

All scripts include detailed usage instructions in their headers.

### References

- **commands.md**: Comprehensive command reference with all options and examples

### Assets

- **config.json5**: Global configuration template
- **auto_reply_config.json**: Auto-reply bot configuration template

## Installation

```bash
# npm
npm install -g @steipete/bird

# pnpm
pnpm add -g @steipete/bird

# bun
bun add -g @steipete/bird

# Homebrew (macOS)
brew install steipete/tap/bird

# One-shot (no install)
bunx @steipete/bird whoami
```

## Additional Resources

- **GitHub**: https://github.com/steipete/bird
- **npm**: https://www.npmjs.com/package/@steipete/bird
- **Website**: https://bird.fast
