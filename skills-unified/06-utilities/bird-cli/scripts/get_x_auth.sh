#!/bin/bash
# get_x_auth.sh - Extract X/Twitter auth cookies via agent-browser
# Usage: source this script before running bird commands

# Get cookies from agent-browser
COOKIES=$(agent-browser cookies get 2>/dev/null)

if [ -z "$COOKIES" ]; then
    echo "Error: No cookies retrieved. Make sure Chrome is running with remote debugging."
    echo "Start Chrome with: /Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome --remote-debugging-port=9222"
    return 1 2>/dev/null || exit 1
fi

# Extract AUTH_TOKEN
AUTH_TOKEN=$(echo "$COOKIES" | grep -oE 'auth_token=[^;]+' | cut -d= -f2)

# Extract CT0
CT0=$(echo "$COOKIES" | grep -oE 'ct0=[^;]+' | cut -d= -f2)

# Export or report
if [ -n "$AUTH_TOKEN" ]; then
    export AUTH_TOKEN
    echo "AUTH_TOKEN extracted successfully"
else
    echo "Warning: AUTH_TOKEN not found in cookies"
fi

if [ -n "$CT0" ]; then
    export CT0
    echo "CT0 extracted successfully"
else
    echo "Warning: CT0 not found in cookies"
fi

# Show current auth status
if command -v bird &> /dev/null; then
    echo ""
    echo "Checking bird auth status..."
    bird check 2>/dev/null || true
fi

# Cleanup
unset COOKIES
