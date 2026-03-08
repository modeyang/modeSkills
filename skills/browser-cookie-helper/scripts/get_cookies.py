#!/usr/bin/env python3
"""
Browser Cookie Helper - Extract cookies from local browsers.

Usage:
    python get_cookies.py --domain github.com
    python get_cookies.py --domain github.com --format json
    python get_cookies.py --domain github.com --browser chrome
"""

import argparse
import json
import sys
from typing import Dict, List, Optional

try:
    import browser_cookie3
except ImportError:
    print("Error: browser_cookie3 not installed. Run: pip install browser-cookie3")
    sys.exit(1)

try:
    import requests
except ImportError:
    requests = None


class BrowserCookieError(Exception):
    """Exception raised for cookie extraction errors."""
    pass


def get_browser_func(browser_name: str):
    """Get the browser function by name."""
    browsers = {
        'chrome': browser_cookie3.chrome,
        'firefox': browser_cookie3.firefox,
        'safari': browser_cookie3.safari,
        'edge': browser_cookie3.edge,
        'opera': browser_cookie3.opera,
        'chromium': browser_cookie3.chromium,
    }
    return browsers.get(browser_name.lower())


def get_cookies(domain: str, browser: str = 'chrome') -> Dict[str, str]:
    """
    Extract cookies for a specific domain from the specified browser.
    
    Args:
        domain: Target domain (e.g., 'github.com')
        browser: Browser name ('chrome', 'firefox', 'safari', 'edge', 'all')
    
    Returns:
        Dictionary of cookies {name: value}
    
    Raises:
        BrowserCookieError: If cookie extraction fails
    """
    cookies = {}
    
    if browser.lower() == 'all':
        # Try all browsers
        for browser_name in ['chrome', 'firefox', 'safari', 'edge']:
            try:
                browser_func = get_browser_func(browser_name)
                if browser_func:
                    for cookie in browser_func(domain_name=domain):
                        cookies[cookie.name] = cookie.value
            except Exception:
                continue
    else:
        browser_func = get_browser_func(browser)
        if not browser_func:
            raise BrowserCookieError(f"Unsupported browser: {browser}")
        
        try:
            for cookie in browser_func(domain_name=domain):
                cookies[cookie.name] = cookie.value
        except PermissionError:
            raise BrowserCookieError(
                f"Permission denied. Grant Full Disk Access to Terminal on macOS, "
                f"or check browser is closed."
            )
        except Exception as e:
            raise BrowserCookieError(f"Failed to get cookies: {e}")
    
    return cookies


def get_session(domain: str, browser: str = 'chrome') -> 'requests.Session':
    """
    Create a requests Session with cookies pre-loaded.
    
    Args:
        domain: Target domain
        browser: Browser name
    
    Returns:
        requests.Session with cookies
    """
    if requests is None:
        raise BrowserCookieError("requests library not installed. Run: pip install requests")
    
    session = requests.Session()
    cookies = get_cookies(domain, browser)
    session.cookies.update(cookies)
    return session


def list_cookies(domain: Optional[str] = None, browser: str = 'chrome') -> List[dict]:
    """
    List all cookies with detailed information.
    
    Args:
        domain: Filter by domain (optional)
        browser: Browser name
    
    Returns:
        List of cookie dictionaries
    """
    cookie_list = []
    
    if browser.lower() == 'all':
        browser_names = ['chrome', 'firefox', 'safari', 'edge']
    else:
        browser_names = [browser]
    
    for browser_name in browser_names:
        browser_func = get_browser_func(browser_name)
        if not browser_func:
            continue
        
        try:
            for cookie in browser_func(domain_name=domain):
                cookie_info = {
                    'name': cookie.name,
                    'value': cookie.value,
                    'domain': cookie.domain,
                    'path': cookie.path,
                    'expires': cookie.expires,
                    'secure': cookie.secure,
                    'browser': browser_name,
                }
                cookie_list.append(cookie_info)
        except Exception:
            continue
    
    return cookie_list


def main():
    parser = argparse.ArgumentParser(
        description='Extract cookies from local browsers'
    )
    parser.add_argument(
        '--domain', '-d',
        help='Target domain (e.g., github.com)'
    )
    parser.add_argument(
        '--browser', '-b',
        default='chrome',
        choices=['chrome', 'firefox', 'safari', 'edge', 'opera', 'chromium', 'all'],
        help='Browser to extract from (default: chrome)'
    )
    parser.add_argument(
        '--format', '-f',
        default='simple',
        choices=['simple', 'json', 'requests', 'curl'],
        help='Output format (default: simple)'
    )
    parser.add_argument(
        '--list', '-l',
        action='store_true',
        help='List all cookies with details'
    )
    
    args = parser.parse_args()
    
    try:
        if args.list or args.format == 'json':
            # List detailed cookies
            cookies = list_cookies(args.domain, args.browser)
            
            if args.format == 'json':
                print(json.dumps(cookies, indent=2, ensure_ascii=False))
            else:
                for cookie in cookies:
                    print(f"{cookie['name']}: {cookie['value'][:50]}...")
                    print(f"  Domain: {cookie['domain']}")
                    print(f"  Browser: {cookie['browser']}")
                    print()
        else:
            # Get simple cookie dict
            if not args.domain:
                print("Error: --domain is required unless using --list")
                sys.exit(1)
            
            cookies = get_cookies(args.domain, args.browser)
            
            if args.format == 'simple':
                for name, value in cookies.items():
                    print(f"{name}={value}")
            elif args.format == 'json':
                print(json.dumps(cookies, indent=2, ensure_ascii=False))
            elif args.format == 'requests':
                if requests:
                    session = get_session(args.domain, args.browser)
                    print(f"Session created with {len(session.cookies)} cookies")
                    print("Usage: response = session.get('https://...')")
                else:
                    print("Error: requests library not installed")
                    sys.exit(1)
            elif args.format == 'curl':
                cookie_str = '; '.join(f'{k}={v}' for k, v in cookies.items())
                print(f'-b "{cookie_str}"')
    
    except BrowserCookieError as e:
        print(f"Error: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nCancelled")
        sys.exit(0)


if __name__ == '__main__':
    main()