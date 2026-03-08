# Bird CLI Command Reference

Complete reference for all Bird CLI commands, options, and usage patterns.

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

## Authentication

Bird uses cookie-based authentication from your X/Twitter web session. Credentials are resolved in this order:

1. **CLI flags**: `--auth-token`, `--ct0`
2. **Environment variables**: `AUTH_TOKEN`, `CT0` (fallback: `TWITTER_AUTH_TOKEN`, `TWITTER_CT0`)
3. **Browser cookies**: Extracted via `@steipete/sweet-cookie`

### Browser Cookie Sources

- **Safari**: `~/Library/Cookies/Cookies.binarycookies`
- **Chrome**: `~/Library/Application Support/Google/Chrome/<Profile>/Cookies`
- **Firefox**: `~/Library/Application Support/Firefox/Profiles/<profile>/cookies.sqlite`

### Cookie Source Override

```bash
# Prefer Safari, fallback to Chrome
bird --cookie-source safari --cookie-source chrome whoami

# Use specific Chrome profile
bird --chrome-profile "Profile 1" whoami

# Use specific Firefox profile
bird --firefox-profile "abcd1234.default" whoami
```

## Core Commands

### whoami

Show the logged-in X/Twitter account.

```bash
bird whoami
```

**Output**: Username, display name, and user ID of authenticated account.

### check

Show which credentials are available and where they were sourced.

```bash
bird check
```

**Output**: Authentication method (env vars, browser cookies, etc.) and credential status.

### tweet

Post a new tweet.

```bash
bird tweet "Hello from Bird CLI!"

# With media
bird tweet "Check this out" --media image.png --alt "Screenshot of results"

# Multiple images (up to 4)
bird tweet "Gallery" --media img1.png --media img2.png --media img3.png --alt "Image 1" --alt "Image 2" --alt "Image 3"

# Video (max 1, no mixing with images)
bird tweet "My video" --media video.mp4 --alt "Tutorial video"
```

**Arguments**:
- `<text>`: Tweet content (required)

**Options**:
- `--media <path>`: Attach media file (repeatable, up to 4 images or 1 video)
- `--alt <text>`: Alt text for corresponding `--media` (repeatable)

**Supported formats**: jpg, jpeg, png, webp, gif, mp4, mov

### reply

Reply to an existing tweet.

```bash
bird reply 1234567890123456789 "Great point!"
bird reply https://x.com/user/status/1234567890123456789 "Totally agree"

# With media
bird reply 1234567890123456789 "Here's the proof" --media screenshot.png --alt "Evidence"
```

**Arguments**:
- `<tweet-id-or-url>`: Tweet ID or full URL (required)
- `<text>`: Reply content (required)

**Options**:
- `--media <path>`: Attach media file (repeatable)
- `--alt <text>`: Alt text for media

### read

Fetch tweet content as text or JSON.

```bash
bird read 1234567890123456789
bird read https://x.com/user/status/1234567890123456789

# JSON output
bird read 1234567890123456789 --json

# Shorthand (when only ID/URL provided)
bird 1234567890123456789
bird https://x.com/user/status/1234567890123456789 --json
```

**Arguments**:
- `<tweet-id-or-url>`: Tweet ID or full URL (required)

**Options**:
- `--json`: Output raw JSON instead of formatted text
- `--quote-depth <n>`: Max quoted tweet depth in JSON (default: 1, 0 disables)

**Output** (text mode): Tweet author, timestamp, full text (includes Notes/Articles)

**Output** (JSON mode): See JSON Schema section below

### thread

Show the full conversation thread for a tweet.

```bash
bird thread 1234567890123456789
bird thread https://x.com/user/status/1234567890123456789 --json
```

**Arguments**:
- `<tweet-id-or-url>`: Tweet ID or full URL (required)

**Options**:
- `--json`: Output as JSON array

**Output**: Chronological thread from root tweet to specified tweet

### replies

List replies to a tweet.

```bash
bird replies 1234567890123456789
bird replies https://x.com/user/status/1234567890123456789 --json
```

**Arguments**:
- `<tweet-id-or-url>`: Tweet ID or full URL (required)

**Options**:
- `--json`: Output as JSON array

**Output**: All direct replies to the specified tweet

## Discovery Commands

### search

Search for tweets matching a query.

```bash
bird search "from:steipete" -n 5
bird search "AI agents" -n 10 --json
bird search "#javascript tutorial" -n 20
```

**Arguments**:
- `<query>`: Search query string (required, supports X/Twitter search syntax)

**Options**:
- `-n <count>`: Number of results to return (default: 10)
- `--json`: Output as JSON array

**Search operators**:
- `from:username`: Tweets from specific user
- `to:username`: Tweets mentioning user
- `#hashtag`: Tweets with hashtag
- `"exact phrase"`: Exact match
- `filter:media`: Only tweets with media
- `filter:links`: Only tweets with links
- `lang:en`: Language filter

### mentions

Find tweets mentioning a user.

```bash
# Your mentions (authenticated user)
bird mentions -n 5

# Another user's mentions
bird mentions --user @steipete -n 10 --json
```

**Options**:
- `--user <@handle>`: Target user (default: authenticated user)
- `-n <count>`: Number of results (default: 10)
- `--json`: Output as JSON array

## Social Commands

### bookmarks

List your bookmarked tweets.

```bash
# Recent bookmarks
bird bookmarks -n 5

# Specific bookmark folder
bird bookmarks --folder-id 123456789123456789 -n 5

# All bookmarks (with pagination)
bird bookmarks --all --json

# All bookmarks with page limit
bird bookmarks --all --max-pages 2 --json
```

**Options**:
- `-n <count>`: Number of bookmarks to return (default: 10)
- `--folder-id <id>`: Specific bookmark folder ID (from URL: `https://x.com/i/bookmarks/<folder-id>`)
- `--all`: Fetch all bookmarks (ignores `-n`)
- `--max-pages <n>`: Limit pagination when using `--all` (requires `--all`)
- `--json`: Output as JSON array

### unbookmark

Remove one or more bookmarks.

```bash
# Single bookmark
bird unbookmark 1234567890123456789
bird unbookmark https://x.com/user/status/1234567890123456789

# Multiple bookmarks
bird unbookmark 1234567890123456789 9876543210987654321
bird unbookmark https://x.com/user/status/111 https://x.com/user/status/222
```

**Arguments**:
- `<tweet-id-or-url...>`: One or more tweet IDs or URLs

### likes

List your liked tweets.

```bash
bird likes -n 5
bird likes -n 20 --json
```

**Options**:
- `-n <count>`: Number of likes to return (default: 10)
- `--json`: Output as JSON array

### following

List users you (or another user) follow.

```bash
# Your following
bird following -n 20

# Another user's following (by user ID)
bird following --user 12345678 -n 10 --json
```

**Options**:
- `--user <userId>`: Target user ID (default: authenticated user)
- `-n <count>`: Number of users to return (default: 20)
- `--json`: Output as JSON array

### followers

List users following you (or another user).

```bash
# Your followers
bird followers -n 20

# Another user's followers (by user ID)
bird followers --user 12345678 -n 10 --json
```

**Options**:
- `--user <userId>`: Target user ID (default: authenticated user)
- `-n <count>`: Number of users to return (default: 20)
- `--json`: Output as JSON array

## Advanced Commands

### query-ids

Inspect or refresh cached GraphQL query IDs.

```bash
# Show current query IDs
bird query-ids

# Force refresh from X web bundles
bird query-ids --fresh

# JSON output
bird query-ids --json
```

**Options**:
- `--fresh`: Force refresh query IDs from X/Twitter web client bundles
- `--json`: Output as JSON

**Background**: X rotates GraphQL query IDs frequently. Bird ships with baseline mappings and can auto-refresh them from X's public web bundles. Cache location: `~/.config/bird/query-ids-cache.json` (TTL: 24h).

**Auto-recovery**: On GraphQL 404 errors (invalid query ID), Bird automatically forces a refresh and retries.

## Global Options

These options work with all commands:

### Authentication

- `--auth-token <token>`: Set `auth_token` cookie manually
- `--ct0 <token>`: Set `ct0` cookie manually
- `--cookie-source <safari|chrome|firefox>`: Choose browser cookie source (repeatable, order matters)
- `--chrome-profile <name>`: Chrome profile for cookie extraction
- `--firefox-profile <name>`: Firefox profile for cookie extraction
- `--cookie-timeout <ms>`: Cookie extraction timeout for keychain/OS helpers (milliseconds)

### Request Options

- `--timeout <ms>`: Abort requests after timeout (milliseconds)
- `--quote-depth <n>`: Max quoted tweet depth in JSON output (default: 1, 0 disables)

### Output Options

- `--plain`: Stable output (no emoji, no color) - ideal for scripts
- `--no-emoji`: Disable emoji output
- `--no-color`: Disable ANSI colors (or set `NO_COLOR=1` env var)
- `--json`: Output as JSON (available for most commands)

### Media Options

- `--media <path>`: Attach media file (repeatable, up to 4 images or 1 video)
- `--alt <text>`: Alt text for corresponding `--media` (repeatable)

## Configuration File

Config precedence: **CLI flags > env vars > project config > global config**

### Locations

- **Global**: `~/.config/bird/config.json5`
- **Project**: `./.birdrc.json5`

### Example Config

```json5
{
  // Authentication (if not using browser cookies)
  auth_token: "your_auth_token_here",
  ct0: "your_ct0_token_here",

  // Cookie preferences
  cookieSource: ["safari", "chrome"],
  chromeProfile: "Default",
  cookieTimeoutMs: 5000,

  // Request settings
  timeoutMs: 30000,
  quoteDepth: 2,

  // Output preferences
  plain: false,
  noEmoji: false,
  noColor: false
}
```

### Environment Shortcuts

- `BIRD_TIMEOUT_MS`: Request timeout
- `BIRD_COOKIE_TIMEOUT_MS`: Cookie extraction timeout
- `BIRD_QUOTE_DEPTH`: Quote depth for JSON output
- `BIRD_QUERY_IDS_CACHE`: Override query IDs cache path

## JSON Schema

### Tweet Objects

When using `--json` with read/replies/thread/search/mentions/bookmarks/likes:

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Tweet ID |
| `text` | string | Full tweet text (includes Note/Article content) |
| `author` | object | `{ username, name }` |
| `authorId` | string? | Author's user ID |
| `createdAt` | string | ISO 8601 timestamp |
| `replyCount` | number | Number of replies |
| `retweetCount` | number | Number of retweets |
| `likeCount` | number | Number of likes |
| `conversationId` | string | Thread conversation ID |
| `inReplyToStatusId` | string? | Parent tweet ID (if reply) |
| `quotedTweet` | object? | Embedded quote (same schema, depth controlled by `--quote-depth`) |

Example:

```json
{
  "id": "1234567890123456789",
  "text": "This is a tweet about AI agents",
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
  "inReplyToStatusId": null,
  "quotedTweet": null
}
```

### User Objects

When using `--json` with following/followers:

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | User ID |
| `username` | string | Username/handle |
| `name` | string | Display name |
| `description` | string? | User bio |
| `followersCount` | number? | Followers count |
| `followingCount` | number? | Following count |
| `isBlueVerified` | boolean? | Blue verified flag |
| `profileImageUrl` | string? | Profile image URL |
| `createdAt` | string? | Account creation timestamp |

Example:

```json
{
  "id": "12345678",
  "username": "steipete",
  "name": "Peter Steinberger",
  "description": "Building AI tools",
  "followersCount": 5432,
  "followingCount": 234,
  "isBlueVerified": true,
  "profileImageUrl": "https://pbs.twimg.com/profile_images/...",
  "createdAt": "2009-03-15T12:00:00.000Z"
}
```

## Exit Codes

- **0**: Success
- **1**: Runtime error (network, auth, rate limit, etc.)
- **2**: Invalid usage/validation (bad arguments, invalid user handle, etc.)

## Rate Limits

Bird uses X/Twitter's internal GraphQL API, which can be rate limited:

- **429 errors**: Rate limit exceeded - wait and retry
- **Auto-recovery**: On query ID 404, Bird auto-refreshes and retries
- **Fallback**: For write operations (tweet/reply), Bird falls back to legacy API on error 226 ("automated request")

## Error Handling

### Common Errors

**Authentication failed**:
```bash
# Check credentials
bird check

# Try specific cookie source
bird --cookie-source safari whoami

# Use env vars
export AUTH_TOKEN="your_token"
export CT0="your_ct0"
bird whoami
```

**Query ID invalid (404)**:
```bash
# Force refresh query IDs
bird query-ids --fresh
```

**Rate limited (429)**:
- Wait a few minutes and retry
- Reduce request frequency
- Consider using multiple accounts

**Media upload failed**:
- Check file format (jpg, png, webp, gif, mp4, mov)
- Verify file size (images <5MB, videos <512MB recommended)
- Ensure correct number (≤4 images or 1 video)

## Best Practices

### For Automation

1. **Use `--json` flag** for reliable parsing
2. **Use `--plain` flag** for stable output (no emoji/color changes)
3. **Check exit codes** in scripts
4. **Set timeouts** via `--timeout` or config
5. **Handle rate limits** with exponential backoff
6. **Use env vars** for credentials (not CLI flags in logs)

### For Scripting

```bash
# Get tweet as JSON
tweet_data=$(bird read 1234567890123456789 --json)

# Extract fields with jq
author=$(echo "$tweet_data" | jq -r '.author.username')
likes=$(echo "$tweet_data" | jq -r '.likeCount')

# Check exit code
if bird tweet "Hello" --plain; then
  echo "Tweet posted successfully"
else
  echo "Tweet failed with code $?"
fi
```

### For Reliability

1. **Refresh query IDs regularly** (especially after X updates)
2. **Use browser cookies** instead of hardcoded tokens when possible
3. **Test with `bird check`** before automation
4. **Monitor for GraphQL 404s** (indicates query ID rotation)
5. **Implement retry logic** for transient failures
