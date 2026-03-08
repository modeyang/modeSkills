#!/usr/bin/env python3
"""
雪球内容抓取工具 - 浏览器版本
使用 Playwright 执行 JS，获取渲染后的内容

前置要求：
    pip install playwright
    playwright install chromium
"""

import os
import json
import re
from pathlib import Path
from datetime import datetime
from playwright.sync_api import sync_playwright

# 配置
OUTPUT_DIR = "output"
COOKIE_FILE = "cookie.json"


def get_cookie_from_env():
    """从环境变量获取 cookie"""
    cookie_str = os.environ.get("XUEQIU_COOKIE", "")
    if not cookie_str:
        return []

    cookies = []
    for item in cookie_str.split(";"):
        item = item.strip()
        if "=" in item:
            name, value = item.split("=", 1)
            cookies.append({
                "name": name.strip(),
                "value": value.strip(),
                "domain": ".xueqiu.com"
            })
    return cookies


def save_cookie_to_file(cookies, filepath=COOKIE_FILE):
    """保存 cookie 到文件"""
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(cookies, f, ensure_ascii=False, indent=2)


def load_cookie_from_file(filepath=COOKIE_FILE):
    """从文件加载 cookie"""
    if os.path.exists(filepath):
        with open(filepath, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def extract_text_from_page(page):
    """从渲染后的页面提取文本"""
    # 尝试获取文章内容
    content = page.evaluate("""
        () => {
            // 尝试多种选择器
            const selectors = [
                '.article__bd',
                '.status__content',
                '.timeline__content',
                'article',
                '.main',
                'body'
            ];

            for (const sel of selectors) {
                const el = document.querySelector(sel);
                if (el && el.textContent.trim().length > 100) {
                    return {
                        text: el.textContent.trim(),
                        html: el.innerHTML
                    };
                }
            }

            // 兜底：返回 body
            return {
                text: document.body.textContent.trim(),
                html: document.body.innerHTML
            };
        }
    """)

    return content


def fetch_status_browser(status_id, cookie=None):
    """使用浏览器获取帖子内容"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080}
        )

        # 设置 cookie
        if cookie:
            context.add_cookies(cookie)
        elif os.environ.get("XUEQIU_COOKIE"):
            cookie = get_cookie_from_env()
            if cookie:
                context.add_cookies(cookie)

        page = context.new_page()

        url = f"https://xueqiu.com/S/{status_id}"
        print(f"📡 访问: {url}")

        try:
            # 访问页面，等待渲染
            page.goto(url, wait_until="networkidle", timeout=30000)

            # 等待内容加载
            page.wait_for_timeout(2000)  # 等待 JS 渲染

            # 检查是否需要登录
            login_check = page.evaluate("""
                () => {
                    return document.textContent.includes('登录') &&
                           document.textContent.includes('注册');
                }
            """)

            if login_check:
                print("⚠️  可能需要登录")
                # 尝试获取 cookie
                page_cookie = context.cookies()
                save_cookie_to_file(page_cookie)
                print(f"💾 已保存当前 cookie 到 {COOKIE_FILE}")

            # 提取内容
            content = extract_text_from_page(page)

            result = {
                "success": True,
                "status_id": status_id,
                "url": url,
                "text": content.get("text", "")[:50000],
                "timestamp": datetime.now().isoformat()
            }

        except Exception as e:
            result = {
                "success": False,
                "status_id": status_id,
                "error": str(e)
            }

        finally:
            browser.close()

        return result


def fetch_user_browser(user_id, cookie=None):
    """使用浏览器获取用户主页"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )

        if cookie:
            context.add_cookies(cookie)

        page = context.new_page()
        url = f"https://xueqiu.com/u/{user_id}"
        print(f"📡 访问: {url}")

        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(2000)

            # 提取帖子列表
            statuses = page.evaluate("""
                () => {
                    const items = document.querySelectorAll('.timeline__item, .status-item');
                    return Array.from(items).slice(0, 10).map(item => ({
                        id: item.dataset.id || '',
                        text: item.textContent.substring(0, 200),
                        link: item.querySelector('a[href*="/S/"]')?.href || ''
                    }));
                }
            """)

            result = {
                "success": True,
                "user_id": user_id,
                "url": url,
                "statuses": statuses,
                "timestamp": datetime.now().isoformat()
            }

        except Exception as e:
            result = {
                "success": False,
                "user_id": user_id,
                "error": str(e)
            }

        finally:
            browser.close()

        return result


def save_result(result, output_dir=OUTPUT_DIR):
    """保存结果"""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    if result["success"]:
        filename = f"{output_dir}/{result.get('status_id', result.get('user_id', 'unknown'))}.json"
    else:
        filename = f"{output_dir}/error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    return filename


def main():
    import sys

    if len(sys.argv) < 2:
        print("用法:")
        print("  python xueqiu_browser.py status <帖子ID>")
        print("  python xueqiu_browser.py user <用户ID>")
        print("")
        print("环境变量:")
        print("  XUEQIU_COOKIE - 登录 cookie")
        sys.exit(1)

    command = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else ""

    # 加载 cookie
    cookie = load_cookie_from_file()

    if command == "status":
        result = fetch_status_browser(target, cookie)
    elif command == "user":
        result = fetch_user_browser(target, cookie)
    else:
        print(f"未知命令: {command}")
        sys.exit(1)

    # 打印结果
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # 保存
    filename = save_result(result)
    print(f"\n💾 结果已保存: {filename}")


if __name__ == "__main__":
    main()
