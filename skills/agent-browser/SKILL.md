---
name: agent-browser
description: Browser automation CLI for AI agents. Use when the user needs to interact with websites, including navigating pages, filling forms, clicking buttons, taking screenshots, extracting data, testing web apps, or automating any browser task. Triggers include requests to "open a website", "fill out a form", "click a button", "take a screenshot", "scrape data from a page", "test this web app", "login to a site", "automate browser actions", or any task requiring programmatic web interaction.
allowed-tools: Bash(agent-browser:*)
---

# Browser Automation with agent-browser

## Core Workflow

Every browser automation follows this pattern:

1. **Navigate**: `agent-browser open <url>`
2. **Snapshot**: `agent-browser snapshot -i` (get element refs like `@e1`, `@e2`)
3. **Interact**: Use refs to click, fill, select
4. **Re-snapshot**: After navigation or DOM changes, get fresh refs

```bash
agent-browser open https://example.com/form
agent-browser snapshot -i
# Output: @e1 [input type="email"], @e2 [input type="password"], @e3 [button] "Submit"

agent-browser fill @e1 "user@example.com"
agent-browser fill @e2 "password123"
agent-browser click @e3
agent-browser wait --load networkidle
agent-browser snapshot -i  # Check result
```

## Essential Commands

```bash
# Navigation
agent-browser open <url>              # Navigate (aliases: goto, navigate)
agent-browser back                    # Go back
agent-browser forward                 # Go forward
agent-browser reload                  # Reload page
agent-browser close                   # Close browser

# Snapshot
agent-browser snapshot -i             # Interactive elements with refs (recommended)
agent-browser snapshot -i -c          # Compact output
agent-browser snapshot -s "#selector" # Scope to CSS selector

# Interaction (use @refs from snapshot)
agent-browser click @e1               # Click element
agent-browser dblclick @e1            # Double-click
agent-browser fill @e2 "text"         # Clear and type text
agent-browser type @e2 "text"         # Type without clearing
agent-browser select @e1 "option"     # Select dropdown option
agent-browser check @e1               # Check checkbox
agent-browser uncheck @e1             # Uncheck checkbox
agent-browser hover @e1               # Hover element
agent-browser drag @e1 @e2            # Drag and drop
agent-browser upload @e1 file.pdf     # Upload files
agent-browser press Enter             # Press key
agent-browser scroll down 500         # Scroll page
agent-browser scrollintoview @e1      # Scroll element into view

# Get information
agent-browser get text @e1            # Get element text
agent-browser get html @e1            # Get innerHTML
agent-browser get value @e1           # Get input value
agent-browser get attr @e1 href       # Get attribute
agent-browser get url                 # Get current URL
agent-browser get title               # Get page title
agent-browser get count ".item"       # Count matching elements
agent-browser get box @e1             # Get bounding box
agent-browser get styles @e1          # Get computed styles

# Check state
agent-browser is visible @e1          # Check if visible
agent-browser is enabled @e1          # Check if enabled
agent-browser is checked @e1          # Check if checked

# Wait
agent-browser wait @e1                # Wait for element
agent-browser wait 2000               # Wait milliseconds
agent-browser wait --text "Success"   # Wait for text
agent-browser wait --url "**/page"    # Wait for URL pattern
agent-browser wait --load networkidle # Wait for network idle

# Capture
agent-browser screenshot              # Screenshot to temp dir
agent-browser screenshot --full       # Full page screenshot
agent-browser screenshot --annotate   # Labeled screenshot for vision models
agent-browser pdf output.pdf          # Save as PDF
```

## Common Patterns

### Form Submission

```bash
agent-browser open https://example.com/signup
agent-browser snapshot -i
agent-browser fill @e1 "Jane Doe"
agent-browser fill @e2 "jane@example.com"
agent-browser select @e3 "California"
agent-browser check @e4
agent-browser click @e5
agent-browser wait --load networkidle
```

### Authentication with Auth Vault

```bash
# Save credentials for a site
agent-browser auth save myapp --url https://app.example.com --username user@example.com
# Password will be prompted securely, or use --password-stdin

# Login using saved credentials
agent-browser auth login myapp

# List saved auth profiles
agent-browser auth list

# Delete a profile
agent-browser auth delete myapp
```

### State Persistence

```bash
# Login once and save state
agent-browser open https://app.example.com/login
agent-browser snapshot -i
agent-browser fill @e1 "$USERNAME"
agent-browser fill @e2 "$PASSWORD"
agent-browser click @e3
agent-browser wait --url "**/dashboard"
agent-browser state save auth.json

# Reuse in future sessions
agent-browser state load auth.json
agent-browser open https://app.example.com/dashboard

# Or use --session-name for auto-save/restore
agent-browser --session-name myapp open https://app.example.com
```

### Data Extraction

```bash
agent-browser open https://example.com/products
agent-browser snapshot -i
agent-browser get text @e5           # Get specific element text
agent-browser get text body > page.txt  # Get all page text

# JSON output for parsing
agent-browser snapshot -i --json
agent-browser get text @e1 --json
```

### Parallel Sessions

```bash
agent-browser --session site1 open https://site-a.com
agent-browser --session site2 open https://site-b.com

agent-browser --session site1 snapshot -i
agent-browser --session site2 snapshot -i

agent-browser session list
```

### Tabs Management

```bash
agent-browser tab                    # List tabs
agent-browser tab new https://example.com  # New tab
agent-browser tab 2                  # Switch to tab 2
agent-browser tab close              # Close current tab
```

### Visual Browser (Debugging)

```bash
agent-browser --headed open https://example.com
agent-browser highlight @e1          # Highlight element
agent-browser record start demo.webm # Record session
agent-browser record stop            # Stop recording
```

### Screenshots with Annotations

```bash
agent-browser open https://example.com
agent-browser screenshot --annotate  # Labeled screenshot for vision models
```

### Local Files (PDFs, HTML)

```bash
# Open local files with file:// URLs
agent-browser --allow-file-access open file:///path/to/document.pdf
agent-browser --allow-file-access open file:///path/to/page.html
agent-browser screenshot output.png
```

### Network Interception

```bash
# Block requests
agent-browser network route "**/analytics.js" --abort

# Mock API responses
agent-browser network route "**/api/data" --body '{"result":"mocked"}'

# View tracked requests
agent-browser network requests
agent-browser network requests --filter api
```

### Cookies and Storage

```bash
agent-browser cookies                 # Get all cookies
agent-browser cookies set name value  # Set cookie
agent-browser cookies clear           # Clear cookies
agent-browser storage local           # Get localStorage
agent-browser storage local set key value  # Set localStorage
```

### iOS Simulator (Mobile Safari)

```bash
# List available iOS simulators
agent-browser -p ios device list

# Launch Safari on a specific device
agent-browser -p ios --device "iPhone 16 Pro" open https://example.com

# Same workflow as desktop - snapshot, interact, re-snapshot
agent-browser -p ios snapshot -i
agent-browser -p ios tap @e1          # Tap (alias for click)
agent-browser -p ios fill @e2 "text"
agent-browser -p ios swipe up         # Mobile-specific gesture

# Take screenshot
agent-browser -p ios screenshot mobile.png

# Close session (shuts down simulator)
agent-browser -p ios close
```

**Requirements:** macOS with Xcode, Appium (`npm install -g appium && appium driver install xcuitest`)

### Diff Comparisons

```bash
agent-browser diff snapshot           # Compare current vs last snapshot
agent-browser diff screenshot --baseline baseline.png  # Compare screenshots
agent-browser diff url https://a.com https://b.com     # Compare two pages
```

## Ref Lifecycle (Important)

Refs (`@e1`, `@e2`, etc.) are invalidated when the page changes. Always re-snapshot after:

- Clicking links or buttons that navigate
- Form submissions
- Dynamic content loading (dropdowns, modals)

```bash
agent-browser click @e5              # Navigates to new page
agent-browser snapshot -i            # MUST re-snapshot
agent-browser click @e1              # Use new refs
```

## Semantic Locators (Alternative to Refs)

When refs are unavailable or unreliable, use semantic locators:

```bash
agent-browser find text "Sign In" click
agent-browser find text "Sign In" click --exact      # Exact match
agent-browser find label "Email" fill "user@test.com"
agent-browser find role button click --name "Submit"
agent-browser find placeholder "Search" type "query"
agent-browser find testid "submit-btn" click
agent-browser find first ".item" click
agent-browser find last ".item" click
```

## JavaScript Evaluation

```bash
# Simple expressions
agent-browser eval "document.title"

# Complex scripts - use base64 or stdin
agent-browser eval -b "ZG9jdW1lbnQucXVlcnlTZWxlY3RvcignW3NyYyo9Il9uZXh0Il0nKQ=="

# Or pipe via stdin for multiline
cat <<'EOF' | agent-browser eval --stdin
const links = document.querySelectorAll('a');
Array.from(links).map(a => a.href);
EOF
```

## Debugging Tools

```bash
agent-browser console                 # View console messages
agent-browser console --clear         # Clear console
agent-browser errors                  # View page errors
agent-browser errors --clear          # Clear errors
agent-browser trace start             # Start Playwright trace
agent-browser trace stop trace.zip    # Save trace
agent-browser profiler start          # Start Chrome DevTools profile
agent-browser profiler stop profile.json  # Save profile
```

## Global Options

```bash
--session <name>           Isolated session
--profile <path>           Persistent browser profile
--state <path>             Load storage state from JSON
--headed                   Show browser window (not headless)
--cdp <port>               Connect via Chrome DevTools Protocol
--auto-connect             Auto-discover running Chrome
--proxy <server>           Proxy server URL
--headers <json>           HTTP headers scoped to URL's origin
--extension <path>         Load browser extensions (repeatable)
--ignore-https-errors      Ignore SSL certificate errors
--allow-file-access        Allow file:// URLs
--color-scheme dark|light  Color scheme preference
--download-path <path>     Default download directory
--session-name <name>      Auto-save/restore session state
--json                     JSON output
--debug                    Debug output
```

## Deep-Dive Documentation

| Reference | When to Use |
|-----------|-------------|
| [references/commands.md](references/commands.md) | Full command reference with all options |
| [references/snapshot-refs.md](references/snapshot-refs.md) | Ref lifecycle, invalidation rules, troubleshooting |
| [references/session-management.md](references/session-management.md) | Parallel sessions, state persistence, concurrent scraping |
| [references/authentication.md](references/authentication.md) | Login flows, OAuth, 2FA handling, state reuse |
| [references/video-recording.md](references/video-recording.md) | Recording workflows for debugging and documentation |
| [references/proxy-support.md](references/proxy-support.md) | Proxy configuration, geo-testing, rotating proxies |

## Ready-to-Use Templates

| Template | Description |
|----------|-------------|
| [templates/form-automation.sh](templates/form-automation.sh) | Form filling with validation |
| [templates/authenticated-session.sh](templates/authenticated-session.sh) | Login once, reuse state |
| [templates/capture-workflow.sh](templates/capture-workflow.sh) | Content extraction with screenshots |

```bash
./templates/form-automation.sh https://example.com/form
./templates/authenticated-session.sh https://app.example.com/login
./templates/capture-workflow.sh https://example.com ./output
```

## Command Chaining

Chain commands with `&&` in a single shell call:

```bash
agent-browser open example.com && agent-browser wait --load networkidle && agent-browser snapshot -i
agent-browser fill @e1 "user@example.com" && agent-browser fill @e2 "pass" && agent-browser click @e3
```

## Environment Variables

```bash
AGENT_BROWSER_SESSION           # Default session name
AGENT_BROWSER_HEADED=true       # Show browser window
AGENT_BROWSER_PROXY             # Proxy server URL
AGENT_BROWSER_PROFILE           # Browser profile path
AGENT_BROWSER_STATE             # Storage state file
AGENT_BROWSER_JSON=true         # JSON output
AGENT_BROWSER_DEBUG=true        # Debug output
AGENT_BROWSER_COLOR_SCHEME      # dark or light
AGENT_BROWSER_DOWNLOAD_PATH     # Download directory
AGENT_BROWSER_SESSION_NAME      # Auto-save session name
```