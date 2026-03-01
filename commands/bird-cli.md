---
description: Enhanced Twitter/X CLI with automatic cookie management. Automatically extracts AUTH_TOKEN and CT0 from Chrome browser, caches them for reuse, and refreshes when expired.
---

# Bird CLI - Auto-Cookie Edition

An enhanced Twitter/X command-line tool that automatically manages authentication cookies.

## Features

- 🔑 **Auto Cookie Extraction**: Automatically extracts AUTH_TOKEN and CT0 from Chrome browser
- 💾 **Smart Caching**: Stores cookies in `~/.bird_auth` for reuse
- 🔄 **Auto Refresh**: Detects expired cookies and refreshes automatically
- 🚀 **Transparent**: Use exactly like the original `bird` command

## Installation

```bash
# Install dependencies
pip3 install browser-cookie3
```

## Usage

```bash
# Use exactly like the original bird command
/bird-cli tweet "Hello from Twitter!"
/bird-cli search "AI agents" -n 10
/bird-cli whoami
/bird-cli read 1234567890
```

## How It Works

1. **First Run**: Extracts cookies from Chrome and saves to `~/.bird_auth`
2. **Subsequent Runs**: Loads cached cookies and validates them
3. **If Expired**: Automatically re-extracts from Chrome
4. **All Commands**: Work transparently without manual configuration

## Authentication Flow

```
┌─────────────────────────────────────────────────────────────┐
│  User runs: /bird-cli search "AI"                           │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│  Check ~/.bird_auth exists?                                 │
│  ├─ Yes → Load and validate with 'bird whoami'             │
│  └─ No  → Extract from Chrome using browser-cookie3        │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│  Cookies valid?                                            │
│  ├─ Yes → Execute command with cached cookies              │
│  └─ No  → Re-extract from Chrome and retry                 │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│  Save to ~/.bird_auth and execute command                  │
└─────────────────────────────────────────────────────────────┘
```

## Available Commands

All original `bird` commands are supported:

### Posting
- `tweet <text>` - Post a new tweet
- `reply <id> <text>` - Reply to a tweet

### Reading
- `read <id>` - Read a tweet
- `thread <id>` - Get full conversation
- `search <query>` - Search tweets
- `mentions` - Get mentions

### Social
- `followers` - List followers
- `following` - List following
- `bookmarks` - Get bookmarks
- `likes` - Get liked tweets

### Lists
- `lists` - List your lists
- `list-timeline <id>` - Get tweets from a list

### Utility
- `whoami` - Show authenticated account
- `check` - Check credential status

## Examples

```bash
# Post a tweet
/bird-cli tweet "Hello, world!"

# Search tweets
/bird-cli search "AI agents" -n 20 --json

# Read a tweet
/bird-cli read 2009071549706588353

# Get list timeline
/bird-cli list-timeline 2002410599381393796 -n 50

# Get bookmarks
/bird-cli bookmarks -n 20 --json
```

## Troubleshooting

### "Failed to extract cookies"
- Ensure you're logged into https://x.com in Chrome
- Try restarting Chrome
- Check that `browser-cookie3` is installed: `pip3 list | grep browser`

### "Authentication failed"
- Cookies may have expired - script will auto-refresh
- Try manually: `rm ~/.bird_auth` and run command again

### Chrome not found
- The script looks for Chrome in default macOS location
- Make sure Chrome is your default browser or logged in

## File Locations

- **Auth cache**: `~/.bird_auth`
- **Script**: `~/.claude/commands/scripts/bird-cli.sh`

## Dependencies

- **bird**: `npm install -g @steipete/bird`
- **Python**: `pip3 install browser-cookie3`
