#!/usr/bin/env python3
"""
从浏览器提取 Cookie 并保存到文件

使用示例:
    python export_cookies.py --domain bilibili.com
    python export_cookies.py --domain github.com --format netscape
    python export_cookies.py --domain bilibili.com --output ~/.cookies/bilibili.json
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

# 添加 browser-cookie-helper 到路径
script_dir = Path(__file__).parent
sys.path.insert(0, str(script_dir))

try:
    import browser_cookie3
except ImportError:
    print("错误：请先安装依赖 pip install browser-cookie3", file=sys.stderr)
    sys.exit(1)


def get_cookies_for_domain(domain: str, browser: str = 'chrome') -> dict:
    """
    从指定浏览器提取域名的 Cookie
    
    Args:
        domain: 域名（如 bilibili.com）
        browser: 浏览器名称（chrome/firefox/safari）
    
    Returns:
        Cookie 字典
    """
    browsers = {
        'chrome': browser_cookie3.chrome,
        'firefox': browser_cookie3.firefox,
        'safari': browser_cookie3.safari,
    }
    
    if browser not in browsers:
        print(f"错误：不支持的浏览器 '{browser}'", file=sys.stderr)
        print(f"支持的浏览器：{', '.join(browsers.keys())}", file=sys.stderr)
        sys.exit(1)
    
    try:
        cj = browsers[browser]()
        cookies = {}
        for cookie in cj:
            if domain in cookie.domain or cookie.domain.endswith('.' + domain):
                cookies[cookie.name] = cookie.value
        return cookies
    except Exception as e:
        print(f"错误：获取 Cookie 失败 - {e}", file=sys.stderr)
        return {}


def save_cookies_json(cookies: dict, domain: str, output_path: str = None):
    """保存为 JSON 格式"""
    if output_path is None:
        cookie_dir = os.getenv('BROWSER_COOKIE_DIR', 
                               os.path.expanduser('~/.agents/skills/browser-cookie-helper/cookies'))
        output_path = os.path.join(cookie_dir, f'{domain}.cookies.json')
    
    # 确保目录存在
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    data = {
        'domain': domain,
        'updated_at': datetime.now().isoformat(),
        'expires_at': (datetime.now() + timedelta(hours=2)).isoformat(),
        'cookies': cookies
    }
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    
    # 设置文件权限（仅所有者可读写）
    os.chmod(output_path, 0o600)
    
    print(f"✓ Cookie 已保存：{output_path}")
    print(f"  共 {len(cookies)} 个 Cookie")
    print(f"  过期时间：{data['expires_at']}")
    
    return output_path


def save_cookies_netscape(cookies: dict, domain: str, output_path: str = None):
    """保存为 Netscape 格式（兼容 curl）"""
    if output_path is None:
        cookie_dir = os.getenv('BROWSER_COOKIE_DIR',
                               os.path.expanduser('~/.agents/skills/browser-cookie-helper/cookies'))
        output_path = os.path.join(cookie_dir, f'{domain}.cookies.txt')
    
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("# Netscape HTTP Cookie File\n")
        f.write(f"# Domain: {domain}\n")
        f.write(f"# Generated: {datetime.now().isoformat()}\n")
        f.write("#\n")
        
        for name, value in cookies.items():
            # Netscape 格式：domain flag path secure expiry name value
            f.write(f"{domain}\tTRUE\t/\tFALSE\t0\t{name}\t{value}\n")
    
    os.chmod(output_path, 0o600)
    print(f"✓ Cookie 已保存（Netscape 格式）: {output_path}")
    
    return output_path


def main():
    parser = argparse.ArgumentParser(description='从浏览器提取 Cookie 并保存到文件')
    parser.add_argument('--domain', '-d', required=True, help='目标域名（如 bilibili.com）')
    parser.add_argument('--browser', '-b', default='chrome', 
                        choices=['chrome', 'firefox', 'safari'],
                        help='浏览器名称（默认：chrome）')
    parser.add_argument('--format', '-f', default='json',
                        choices=['json', 'netscape'],
                        help='输出格式（默认：json）')
    parser.add_argument('--output', '-o', help='输出文件路径（默认：~/.agents/skills/browser-cookie-helper/cookies/)')
    
    args = parser.parse_args()
    
    print(f"🍪 正在从 {args.browser} 提取 {args.domain} 的 Cookie...")
    
    cookies = get_cookies_for_domain(args.domain, args.browser)
    
    if not cookies:
        print(f"⚠️  未找到 {args.domain} 的 Cookie", file=sys.stderr)
        print(f"   请确保：", file=sys.stderr)
        print(f"   1. {args.browser} 浏览器已安装", file=sys.stderr)
        print(f"   2. 已在 {args.browser} 中登录 {args.domain}", file=sys.stderr)
        print(f"   3. macOS 用户需授权 Terminal 访问浏览器数据", file=sys.stderr)
        sys.exit(1)
    
    if args.format == 'netscape':
        save_cookies_netscape(cookies, args.domain, args.output)
    else:
        save_cookies_json(cookies, args.domain, args.output)
    
    print(f"\n💡 使用示例:")
    default_cookie_dir = os.path.expanduser("~/.agents/skills/browser-cookie-helper/cookies")
    if args.format == 'json':
        out_path = args.output or f"{default_cookie_dir}/{args.domain}.cookies.json"
        print(f"   python -c \"import json; c=json.load(open('{out_path}'))['cookies']\"")
    else:
        out_path = args.output or f"{default_cookie_dir}/{args.domain}.txt"
        print(f"   curl -b {out_path} https://{args.domain}")


if __name__ == '__main__':
    main()
