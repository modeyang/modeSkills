#!/usr/bin/env python3
"""
雪球内容抓取工具 - API 版本
直接调用雪球的 API 接口获取 JSON 数据

API 格式:
    https://xueqiu.com/v4/statuses/show.json?id=xxx
    https://xueqiu.com/v4/users/show.json?id=xxx
"""

import os
import json
import requests
from datetime import datetime
from pathlib import Path

# 配置
BASE_URL = "https://xueqiu.com"
API_URL = "https://xueqiu.com/v4"
OUTPUT_DIR = "output"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://xueqiu.com/",
}


def get_cookies():
    """获取 cookie"""
    cookie_str = os.environ.get("XUEQIU_COOKIE", "")
    if not cookie_str:
        return {}

    cookies = {}
    for item in cookie_str.split(";"):
        item = item.strip()
        if "=" in item:
            name, value = item.split("=", 1)
            cookies[name.strip()] = value.strip()
    return cookies


def fetch_status_api(status_id):
    """通过 API 获取帖子详情"""
    url = f"{API_URL}/statuses/show.json"
    params = {"id": status_id}

    cookies = get_cookies()

    print(f"📡 API 请求: {url}?id={status_id}")

    try:
        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            cookies=cookies,
            timeout=30
        )

        if response.status_code == 403:
            return {
                "success": False,
                "error": "403 Forbidden - 需要登录",
                "suggestion": "请设置 XUEQIU_COOKIE 环境变量"
            }

        if response.status_code != 200:
            return {
                "success": False,
                "error": f"HTTP {response.status_code}"
            }

        data = response.json()

        # 检查是否返回错误
        if isinstance(data, dict) and data.get("error_description"):
            return {
                "success": False,
                "error": data.get("error_description")
            }

        # 提取有用的字段
        result = {
            "success": True,
            "status_id": status_id,
            "url": f"{BASE_URL}/S/{status_id}",
            "data": {
                "id": data.get("id"),
                "text": data.get("text", ""),
                "raw_text": data.get("raw_text", ""),
                "title": data.get("title", ""),
                "description": data.get("description", ""),
                "source": data.get("source", ""),
                "created_at": data.get("created_at"),
                "user_id": data.get("user_id"),
                "user_screen_name": data.get("user_screen_name", ""),
                "reply_count": data.get("reply_count"),
                "repost_count": data.get("repost_count"),
                "like_count": data.get("like_count"),
                "view_count": data.get("view_count"),
                "fav_count": data.get("fav_count"),
            },
            "timestamp": datetime.now().isoformat()
        }

        return result

    except Exception as e:
        return {
            "success": False,
            "status_id": status_id,
            "error": str(e)
        }


def fetch_user_api(user_id):
    """通过 API 获取用户信息"""
    url = f"{API_URL}/users/show.json"
    params = {"id": user_id}

    cookies = get_cookies()

    print(f"📡 API 请求: {url}?id={user_id}")

    try:
        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            cookies=cookies,
            timeout=30
        )

        if response.status_code == 403:
            return {
                "success": False,
                "error": "403 Forbidden - 需要登录"
            }

        data = response.json()

        result = {
            "success": True,
            "user_id": user_id,
            "url": f"{BASE_URL}/u/{user_id}",
            "data": {
                "id": data.get("id"),
                "screen_name": data.get("screen_name", ""),
                "description": data.get("description", ""),
                "followers_count": data.get("followers_count"),
                "friends_count": data.get("friends_count"),
                "statuses_count": data.get("statuses_count"),
                "verified": data.get("verified"),
                "verified_description": data.get("verified_description", ""),
            },
            "timestamp": datetime.now().isoformat()
        }

        return result

    except Exception as e:
        return {
            "success": False,
            "user_id": user_id,
            "error": str(e)
        }


def fetch_user_statuses(user_id, count=20):
    """获取用户的帖子列表"""
    url = f"{API_URL}/statuses/user_timeline.json"
    params = {
        "user_id": user_id,
        "count": count,
        "page": 1
    }

    cookies = get_cookies()

    print(f"📡 API 请求: {url}?user_id={user_id}")

    try:
        response = requests.get(
            url,
            params=params,
            headers=HEADERS,
            cookies=cookies,
            timeout=30
        )

        if response.status_code == 403:
            return {
                "success": False,
                "error": "403 Forbidden - 需要登录"
            }

        data = response.json()

        statuses = []
        if "statuses" in data:
            for s in data["statuses"]:
                statuses.append({
                    "id": s.get("id"),
                    "text": s.get("text", "")[:200],
                    "created_at": s.get("created_at"),
                    "reply_count": s.get("reply_count"),
                    "repost_count": s.get("repost_count"),
                    "like_count": s.get("like_count"),
                })

        result = {
            "success": True,
            "user_id": user_id,
            "url": f"{BASE_URL}/u/{user_id}",
            "statuses": statuses,
            "count": len(statuses),
            "timestamp": datetime.now().isoformat()
        }

        return result

    except Exception as e:
        return {
            "success": False,
            "user_id": user_id,
            "error": str(e)
        }


def save_result(result, output_dir=OUTPUT_DIR):
    """保存结果"""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    if result["success"]:
        key = result.get("status_id") or result.get("user_id")
        filename = f"{output_dir}/{key}.json"
    else:
        filename = f"{output_dir}/error_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"

    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    return filename


def main():
    import sys

    if len(sys.argv) < 2:
        print("用法:")
        print("  python xueqiu_api.py status <帖子ID>")
        print("  python xueqiu_api.py user <用户ID>")
        print("  python xueqiu_api.py statuses <用户ID> [数量]")
        print("")
        print("环境变量:")
        print("  XUEQIU_COOKIE - 登录 cookie (可选)")
        sys.exit(1)

    command = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else ""
    extra = sys.argv[3] if len(sys.argv) > 3 else "20"

    if command == "status":
        result = fetch_status_api(target)
    elif command == "user":
        result = fetch_user_api(target)
    elif command == "statuses":
        result = fetch_user_statuses(target, int(extra))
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
