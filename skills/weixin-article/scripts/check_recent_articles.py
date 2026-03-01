#!/usr/bin/env python3
"""
检查京北月光公众号最近发布的文章
"""

import requests
from pathlib import Path
import urllib.parse

# 配置
BASE_URL = "https://down.mptext.top"
PROVIDED_AUTH_KEY = "5dd0c56c8f8249b6b8d88348a696eccc"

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

def main():
    print("=" * 60)
    print("检查京北月光公众号最近文章")
    print("=" * 60)

    client = {"key": PROVIDED_AUTH_KEY}

    # 搜索公众号
    print("\n正在搜索公众号 '京北月光'...")
    result = search_account(client, "京北月光")

    if result.get("base_resp", {}).get("ret") != 0:
        print(f"搜索失败: {result}")
        return

    accounts = result.get("list", [])
    if not accounts:
        print("未找到公众号")
        return

    print(f"找到公众号: {accounts[0].get('nick_name', 'Unknown')}")
    fakeid = accounts[0].get("fakeid")

    # 获取最近的文章列表
    print(f"\n正在获取最近文章列表...")
    articles_result = get_article_list(client, fakeid)

    if articles_result.get("base_resp", {}).get("ret") != 0:
        print(f"获取文章列表失败: {articles_result}")
        return

    # 打印所有最近文章
    print("\n最近发布的文章:")
    print("-" * 80)

    for item in articles_result.get("list", []):
        for article in item.get("app_msg_ext_info", []):
            title = article.get("title", "Unknown")
            publish_time = article.get("publish_time", "")
            if publish_time:
                date = publish_time[:10]
                time = publish_time[11:19]
                print(f"[{date} {time}] {title}")
            else:
                print(f"[未知日期] {title}")

        # 多图文章
        for article in item.get("app_msg_ext_info", []):
            for multi_article in article.get("multi_app_msg_item_list", []):
                title = multi_article.get("title", "Unknown")
                publish_time = multi_article.get("publish_time", "")
                if publish_time:
                    date = publish_time[:10]
                    time = publish_time[11:19]
                    print(f"[{date} {time}] {title}")
                else:
                    print(f"[未知日期] {title}")

    print("-" * 80)

if __name__ == "__main__":
    main()
