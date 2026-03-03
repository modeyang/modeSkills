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

1. CLI flags: \`--auth-token\`, \`--ct0\`
2. Environment variables: \`AUTH_TOKEN\`, \`CT0\`
3. Browser cookies: Safari, Chrome, Firefox
4. Config file: \`~/.config/bird/config.json5\`

#### 🔑 Quick Authentication (Recommended)

When bird-cli skill or other methods fail to authorize, use this command to automatically extract auth cookies from Chrome:

\`\`\`bash
bird --cookie-source chrome whoami
\`\`\`

This will:
1. Read cookies from Chrome's cookie database
2. Extract \`auth_token\` and \`ct0\` automatically
3. Verify authentication by showing your account info

**Prerequisites:**
- You must be logged into [x.com](https://x.com) in Chrome
- Chrome should be installed at the default location

**Other browser sources:**
\`\`\`bash
# Safari (requires keychain access permission)
bird --cookie-source safari whoami

# Firefox
bird --cookie-source firefox whoami

# Multiple sources (tries in order)
bird --cookie-source chrome --cookie-source safari whoami
\`\`\`

**Specify Chrome profile:**
\`\`\`bash
bird --chrome-profile "Profile 1" whoami
bird --chrome-profile "Default" whoami
\`\`\`

#### Manual Cookie Authentication

If browser extraction doesn't work, you can manually provide cookies:

**Via CLI flags:**
\`\`\`bash
bird --auth-token "your_auth_token" --ct0 "your_ct0" whoami
\`\`\`

**Via environment variables:**
\`\`\`bash
export AUTH_TOKEN="your_auth_token"
export CT0="your_ct0"
bird whoami
\`\`\`

**Via config file** (\`~/.config/bird/config.json5\`):
\`\`\`json5
{
  authToken: "your_auth_token",
  ct0: "your_ct0"
}
\`\`\`

#### How to Get Cookies Manually

1. Log into [x.com](https://x.com) in your browser
2. Open Developer Tools (F12 or Cmd+Option+I)
3. Go to **Application** → **Cookies** → \`https://x.com\`
4. Find and copy \`auth_token\` and \`ct0\` values

### 5. Output Formats

Control output for human reading or machine processing.

**JSON mode (for automation):**
\`\`\`bash
bird read 1234567890123456789 --json | jq '.author.username'
bird search "AI" -n 5 --json | jq '.[].text'
\`\`\`

**Plain mode (for scripts, no emoji/color):**
\`\`\`bash
bird tweet "Automated tweet" --plain
\`\`\`

## Configuration

Create \`~/.config/bird/config.json5\` for persistent settings:

\`\`\`json5
{
  // Cookie preferences (order matters)
  cookieSource: ["safari", "chrome", "firefox"],

  // Browser profiles (if using multiple)
  chromeProfile: "Default",

  // Request settings
  timeoutMs: 30000,
  quoteDepth: 1
}
\`\`\`

## Error Handling

**Authentication failed:**
\`\`\`bash
# Check credential source
bird check

# Try specific browser
bird --cookie-source chrome whoami
\`\`\`

**Rate limiting (429 error):**
- Wait a few minutes before retrying
- Implement exponential backoff in automation scripts

**Query ID invalid (404 error):**
\`\`\`bash
bird query-ids --fresh
\`\`\`

## Installation

\`\`\`bash
# Homebrew (macOS)
brew install steipete/tap/bird

# npm
npm install -g @steipete/bird
\`\`\`

## Additional Resources

- **GitHub**: https://github.com/steipete/bird
- **npm**: https://www.npmjs.com/package/@steipete/bird
- **Website**: https://bird.fast
