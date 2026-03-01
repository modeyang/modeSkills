#!/bin/bash
# Bird CLI wrapper with automatic cookie management
# Automatically extracts AUTH_TOKEN and CT0 from Chrome browser

# Configuration
AUTH_CACHE_FILE="$HOME/.bird_auth"
PYTHON_COOKIE_EXTRACTOR="$HOME/.claude/commands/scripts/extract_twitter_cookies.py"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Create Python extractor if not exists
create_python_extractor() {
    cat > "$PYTHON_COOKIE_EXTRACTOR" << 'PYEOF'
import browser_cookie3
import sys
import json

def extract_cookies():
    try:
        cookies = browser_cookie3.chrome(domain_name='x.com')
        auth_token = None
        ct0 = None

        for cookie in cookies:
            if cookie.name == 'auth_token' and cookie.value:
                auth_token = cookie.value
            elif cookie.name == 'ct0' and cookie.value:
                ct0 = cookie.value

        if auth_token and ct0:
            # Output as JSON for reliable parsing
            print(json.dumps({
                "AUTH_TOKEN": auth_token,
                "CT0": ct0,
                "status": "success"
            }))
            return 0
        else:
            print(json.dumps({
                "status": "error",
                "message": "Could not find both auth_token and ct0",
                "has_auth_token": bool(auth_token),
                "has_ct0": bool(ct0)
            }))
            return 1

    except Exception as e:
        print(json.dumps({
            "status": "error",
            "message": str(e)
        }))
        return 1

if __name__ == "__main__":
    sys.exit(extract_cookies())
PYEOF

    chmod +x "$PYTHON_COOKIE_EXTRACTOR"
}

# Extract cookies from Chrome
extract_cookies() {
    echo -e "${YELLOW}🔑 Extracting Twitter cookies from Chrome...${NC}" >&2

    # Ensure Python extractor exists
    create_python_extractor

    # Check if browser-cookie3 is installed
    if ! python3 -c "import browser_cookie3" 2>/dev/null; then
        echo -e "${RED}❌ browser-cookie3 not installed${NC}" >&2
        echo -e "${YELLOW}Installing browser-cookie3...${NC}" >&2
        pip3 install browser-cookie3 -q || {
            echo -e "${RED}❌ Failed to install browser-cookie3${NC}" >&2
            echo -e "${YELLOW}Please run: pip3 install browser-cookie3${NC}" >&2
            return 1
        }
    fi

    # Extract cookies
    local result
    result=$(python3 "$PYTHON_COOKIE_EXTRACTOR" 2>/dev/null)

    if [ $? -ne 0 ]; then
        echo -e "${RED}❌ Failed to extract cookies${NC}" >&2
        echo -e "${YELLOW}💡 Make sure you're logged into https://x.com in Chrome${NC}" >&2
        return 1
    fi

    # Parse JSON result
    local auth_token
    local ct0
    auth_token=$(echo "$result" | python3 -c "import sys, json; data=json.load(sys.stdin); print(data.get('AUTH_TOKEN', ''))" 2>/dev/null)
    ct0=$(echo "$result" | python3 -c "import sys, json; data=json.load(sys.stdin); print(data.get('CT0', ''))" 2>/dev/null)

    if [ -z "$auth_token" ] || [ -z "$ct0" ]; then
        echo -e "${RED}❌ Could not extract complete cookies${NC}" >&2
        return 1
    fi

    # Save to cache file
    cat > "$AUTH_CACHE_FILE" << EOF
export AUTH_TOKEN="$auth_token"
export CT0="$ct0"
EOF

    echo -e "${GREEN}✅ Cookies extracted and cached${NC}" >&2
    return 0
}

# Load cookies from cache
load_cached_cookies() {
    if [ ! -f "$AUTH_CACHE_FILE" ]; then
        return 1
    fi

    source "$AUTH_CACHE_FILE"
    [ -n "$AUTH_TOKEN" ] && [ -n "$CT0" ]
}

# Validate cookies by checking if bird whoami works
validate_cookies() {
    local auth_token="$1"
    local ct0="$2"

    local result
    result=$(AUTH_TOKEN="$auth_token" CT0="$ct0" bird whoami 2>&1)

    if echo "$result" | grep -q "@"; then
        return 0
    else
        return 1
    fi
}

# Main execution
main() {
    local command_args=("$@")

    # Try cached cookies first
    if load_cached_cookies; then
        if validate_cookies "$AUTH_TOKEN" "$CT0"; then
            # Cookies are valid, use them
            AUTH_TOKEN="$AUTH_TOKEN" CT0="$CT0" bird "${command_args[@]}"
            return $?
        else
            echo -e "${YELLOW}⚠️  Cached cookies expired, refreshing...${NC}" >&2
        fi
    fi

    # Extract fresh cookies
    if ! extract_cookies; then
        echo -e "${RED}❌ Failed to authenticate${NC}" >&2
        return 1
    fi

    # Load freshly extracted cookies
    load_cached_cookies

    # Execute bird command with fresh cookies
    AUTH_TOKEN="$AUTH_TOKEN" CT0="$CT0" bird "${command_args[@]}"
}

# Run main function
main "$@"
