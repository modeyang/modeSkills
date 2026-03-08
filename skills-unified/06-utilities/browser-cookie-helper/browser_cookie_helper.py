"""
Browser Cookie Helper - 按需请求式 API

使用示例:
    from browser_cookie_helper import get_cookies
    
    # 自动检查缓存，过期自动刷新
    cookies = get_cookies('bilibili.com')
    
    # 强制刷新（忽略缓存）
    cookies = get_cookies('bilibili.com', force_refresh=True)
"""

import os
import json
from datetime import datetime, timedelta
from pathlib import Path

# 默认配置
DEFAULT_COOKIE_DIR = os.path.expanduser(
    '~/.agents/skills/browser-cookie-helper/cookies'
)
DEFAULT_TTL_HOURS = 2  # Cookie 默认有效期 2 小时


class CookieError(Exception):
    """Cookie 获取错误"""
    pass


def is_cookie_expired(cookie_data: dict) -> bool:
    """检查 Cookie 是否过期"""
    if 'expires_at' not in cookie_data:
        # 没有过期时间，默认 2 小时后过期
        try:
            updated_at = datetime.fromisoformat(cookie_data.get('updated_at', datetime.now().isoformat()))
            return datetime.now() - updated_at > timedelta(hours=DEFAULT_TTL_HOURS)
        except:
            return True
    
    try:
        expires_at = datetime.fromisoformat(cookie_data['expires_at'])
        return datetime.now() > expires_at
    except:
        return True


def load_cookie_from_file(domain: str, cookie_dir: str = None) -> dict:
    """从文件加载 Cookie"""
    if cookie_dir is None:
        cookie_dir = DEFAULT_COOKIE_DIR
    
    cookie_file = Path(cookie_dir) / f'{domain}.cookies.json'
    
    if not cookie_file.exists():
        return None
    
    try:
        with open(cookie_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"警告：读取 Cookie 文件失败 - {e}")
        return None


def save_cookie_to_file(domain: str, cookies: dict, cookie_dir: str = None):
    """保存 Cookie 到文件"""
    if cookie_dir is None:
        cookie_dir = DEFAULT_COOKIE_DIR
    
    # 确保目录存在
    os.makedirs(cookie_dir, exist_ok=True)
    
    cookie_file = Path(cookie_dir) / f'{domain}.cookies.json'
    
    data = {
        'domain': domain,
        'updated_at': datetime.now().isoformat(),
        'expires_at': (datetime.now() + timedelta(hours=DEFAULT_TTL_HOURS)).isoformat(),
        'cookies': cookies
    }
    
    with open(cookie_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    
    # 设置文件权限（仅所有者可读写）
    os.chmod(cookie_file, 0o600)
    
    return cookie_file


def extract_cookies_from_browser(domain: str, browser: str = 'chrome') -> dict:
    """从浏览器提取 Cookie"""
    try:
        import browser_cookie3
    except ImportError:
        raise CookieError("请先安装依赖：pip install browser-cookie3")
    
    browsers = {
        'chrome': browser_cookie3.chrome,
        'firefox': browser_cookie3.firefox,
        'safari': browser_cookie3.safari,
        'edge': browser_cookie3.edge,
    }
    
    if browser not in browsers:
        raise CookieError(f"不支持的浏览器：{browser}（支持：{', '.join(browsers.keys())}）")
    
    try:
        cj = browsers[browser]()
        cookies = {}
        
        for cookie in cj:
            if domain in cookie.domain or cookie.domain.endswith('.' + domain):
                cookies[cookie.name] = cookie.value
        
        return cookies
    
    except Exception as e:
        raise CookieError(f"从 {browser} 提取 Cookie 失败：{e}")


def get_cookies(domain: str, browser: str = 'chrome', 
                cookie_dir: str = None, force_refresh: bool = False) -> dict:
    """
    获取 Cookie（自动缓存 + 过期检测）
    
    Args:
        domain: 域名（如 bilibili.com）
        browser: 浏览器名称（chrome/firefox/safari/edge）
        cookie_dir: Cookie 缓存目录
        force_refresh: 是否强制刷新（忽略缓存）
    
    Returns:
        Cookie 字典 {'DedeUserID': 'xxx', ...}
    
    使用示例:
        # 自动检查缓存，过期自动刷新
        cookies = get_cookies('bilibili.com')
        
        # 强制刷新
        cookies = get_cookies('bilibili.com', force_refresh=True)
    """
    # Step 1: 检查本地缓存
    if not force_refresh:
        cookie_data = load_cookie_from_file(domain, cookie_dir)
        if cookie_data and not is_cookie_expired(cookie_data):
            # 缓存有效，直接返回
            return cookie_data['cookies']
    
    # Step 2: 从浏览器提取新的 Cookie
    cookies = extract_cookies_from_browser(domain, browser)
    
    if not cookies:
        raise CookieError(f"无法从浏览器获取 {domain} 的 Cookie（可能未登录）")
    
    # Step 3: 保存到文件
    save_cookie_to_file(domain, cookies, cookie_dir)
    
    return cookies


def get_session(domain: str, browser: str = 'chrome',
               cookie_dir: str = None, force_refresh: bool = False):
    """
    获取带 Cookie 的 requests Session
    
    Args:
        domain: 域名
        browser: 浏览器名称
        cookie_dir: Cookie 缓存目录
        force_refresh: 是否强制刷新
    
    Returns:
        requests.Session 对象
    
    使用示例:
        session = get_session('github.com')
        response = session.get('https://api.github.com/user')
    """
    import requests
    
    cookies = get_cookies(domain, browser, cookie_dir, force_refresh)
    
    session = requests.Session()
    for name, value in cookies.items():
        session.cookies.set(name, value)
    
    return session


# CLI 入口
if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='获取 Cookie（自动缓存）')
    parser.add_argument('--domain', '-d', required=True, help='目标域名')
    parser.add_argument('--browser', '-b', default='chrome', help='浏览器名称')
    parser.add_argument('--force-refresh', '-f', action='store_true', help='强制刷新')
    
    args = parser.parse_args()
    
    try:
        cookies = get_cookies(args.domain, browser=args.browser, force_refresh=args.force_refresh)
        print(json.dumps({'success': True, 'cookies': cookies}, indent=2))
    except CookieError as e:
        print(json.dumps({'success': False, 'error': str(e)}), indent=2)
