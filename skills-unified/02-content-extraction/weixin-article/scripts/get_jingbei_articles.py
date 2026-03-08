#!/usr/bin/env python3
"""
京北月光公众号文章获取脚本
用法:
    1. 先访问 https://down.mptext.top/dashboard/api 扫码登录获取新的API密钥
    2. 将新的API密钥保存到 ~/.claude/.weixin_api_key
    3. 运行: python3 get_jingbei_articles.py
"""

import json
import requests
from pathlib import Path
from datetime import datetime
import urllib.parse

# 配置
AUTH_KEY_FILE = Path.home() / ".claude" / ".weixin_api_key"
OUTPUT_DIR = Path("/Users/yanggenxing/Documents/Obsidian Vault/DiaryFinance/2026-01-25/Assets")
BASE_URL = "https://down.mptext.top"
TARGET_DATE = "2026-01-25"
# 使用提供的API密钥
PROVIDED_AUTH_KEY = "5dd0c56c8f8249b6b8d88348a696eccc"

def get_auth_key():
    """获取保存的API密钥"""
    if AUTH_KEY_FILE.exists():
        return AUTH_KEY_FILE.read_text().strip()
    return None

def search_account(client, keyword):
    """搜索公众号"""
    url = f"{BASE_URL}/api/public/v1/account"
    params = {"keyword": keyword, "begin": 0, "size": 5}
    resp = requests.get(url, params=params, headers={"X-Auth-Key": client["key"]})
    return resp.json()

def get_article_list(client, fakeid, begin=0, size=20):
    """获取公众号文章列表"""
    url = f"{BASE_URL}/api/public/v1/article"
    params = {"fakeid": fakeid, "begin": begin, "size": size}
    resp = requests.get(url, params=params, headers={"X-Auth-Key": client["key"]})
    return resp.json()

def download_article(url, format="markdown"):
    """下载文章内容"""
    download_url = f"{BASE_URL}/api/public/v1/download"
    params = {"url": urllib.parse.quote(url), "format": format}
    resp = requests.get(download_url, params=params)
    return resp.text

def sanitize_filename(title):
    """清理文件名"""
    # 移除非法字符
    invalid_chars = r'[<>:"/\\|?*]'
    import re
    filename = re.sub(invalid_chars, '', title)
    # 限制长度
    return filename[:50] if len(filename) > 50 else filename

def main():
    print("=" * 60)
    print("京北月光公众号文章获取脚本")
    print("=" * 60)

    # 使用提供的API密钥或从文件读取
    auth_key = PROVIDED_AUTH_KEY
    if not auth_key:
        auth_key = get_auth_key()

    if not auth_key:
        print("错误: 未找到API密钥")
        print("请访问 https://down.mptext.top/dashboard/api 扫码登录获取密钥")
        print("然后将密钥保存到:", AUTH_KEY_FILE)
        return

    print(f"已加载API密钥: {auth_key[:8]}...")
    client = {"key": auth_key}

    # 搜索公众号
    print("\n正在搜索公众号 '京北月光'...")
    result = search_account(client, "京北月光")

    if result.get("base_resp", {}).get("ret") != 0:
        print(f"搜索失败: {result}")
        print("API密钥可能已过期，请重新登录获取")
        return

    accounts = result.get("list", [])
    if not accounts:
        print("未找到公众号")
        return

    print(f"找到公众号: {accounts[0].get('nick_name', 'Unknown')}")
    fakeid = accounts[0].get("fakeid")

    # 获取文章列表
    print(f"\n正在获取文章列表...")
    articles_result = get_article_list(client, fakeid)

    if articles_result.get("base_resp", {}).get("ret") != 0:
        print(f"获取文章列表失败: {articles_result}")
        return

    # 筛选目标日期的文章
    print(f"目标日期: {TARGET_DATE}")
    target_articles = []

    for item in articles_result.get("list", []):
        for article in item.get("app_msg_ext_info", []):
            publish_date = article.get("publish_time", "")[:10]  # YYYY-MM-DD格式
            if publish_date == TARGET_DATE:
                target_articles.append(article)

        # 也检查多图文章
        for article in item.get("app_msg_ext_info", []):
            for multi_article in article.get("multi_app_msg_item_list", []):
                publish_date = multi_article.get("publish_time", "")[:10]
                if publish_date == TARGET_DATE:
                    target_articles.append(multi_article)

    print(f"找到 {len(target_articles)} 篇{TARGET_DATE}发布的文章")

    # 确保输出目录存在
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 下载每篇文章
    for i, article in enumerate(target_articles, 1):
        title = article.get("title", f"article_{i}")
        url = article.get("link", "")

        print(f"\n[{i}/{len(target_articles)}] 正在下载: {title}")

        try:
            content = download_article(url, "markdown")

            # 保存文件
            filename = sanitize_filename(title)
            filepath = OUTPUT_DIR / f"{filename}.md"
            filepath.write_text(content)
            print(f"已保存: {filepath}")
        except Exception as e:
            print(f"下载失败: {e}")

    print("\n" + "=" * 60)
    print("下载完成!")
    print(f"文章保存在: {OUTPUT_DIR}")
    print("=" * 60)

if __name__ == "__main__":
    main()
