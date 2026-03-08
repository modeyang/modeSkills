#!/usr/bin/env python3
"""
雪球内容抓取工具
支持：用户帖子、单篇帖子、组合

前置要求：
    export XUEQIU_COOKIE="xq_a_token=xxx; ..."
"""

import os
import json
import re
import requests
from datetime import datetime
from pathlib import Path

# 配置
BASE_URL = "https://xueqiu.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# 获取 cookie
COOKIE = os.environ.get("XUEQIU_COOKIE", "")
if COOKIE:
    HEADERS["Cookie"] = COOKIE


def make_request(url, referer=None):
    """发送请求，支持 cookie"""
    headers = HEADERS.copy()
    if referer:
        headers["Referer"] = referer

    response = requests.get(url, headers=headers, timeout=30)

    if response.status_code == 302:
        # 重定向，可能是需要登录
        raise Exception(f"需要登录: {url}")

    return response


def parse_status_detail(html):
    """解析帖子详情页"""
    # 提取 JS 数据
    data_match = re.search(r'SNOWMAN\.status\s*=\s*(\{.+?\});', html, re.DOTALL)
    if data_match:
        try:
            data = json.loads(data_match.group(1))
            return data
        except:
            pass

    # 备用：提取文本内容
    title_match = re.search(r'<title[^>]*>([^<]+)</title>', html)
    text_match = re.search(r'<div[^>]*class="article__bd"[^>]*>(.+?)</div>', html, re.DOTALL)

    return {
        "title": title_match.group(1) if title_match else "",
        "raw_html": text_match.group(1) if text_match else ""
    }


def parse_user_statuses(html):
    """解析用户主页"""
    # 提取 JSON 数据
    data_match = re.search(r'location\.href\s*=\s*(\{.+?\});', html, re.DOTALL)

    # 查找所有帖子链接
    status_ids = re.findall(r'/S/(\d+)', html)

    return {
        "status_ids": list(set(status_ids)),
        "raw_html": html[:5000]
    }


def extract_text_from_html(html):
    """从 HTML 提取纯文本"""
    # 移除脚本和样式
    html = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
    html = re.sub(r'<style[^>]*>.*?</style>', '', html, flags=re.DOTALL)

    # 转换标签
    html = re.sub(r'<br\s*/?>', '\n', html)
    html = re.sub(r'</p>', '\n\n', html)
    html = re.sub(r'</div>', '\n', html)
    html = re.sub(r'</h[1-6]>', '\n\n', html)

    # 移除剩余标签
    text = re.sub(r'<[^>]+>', '', html)

    # 清理空白
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = text.strip()

    return text


def fetch_status(status_id):
    """获取单篇帖子"""
    url = f"{BASE_URL}/S/{status_id}"
    print(f"📡 请求: {url}")

    try:
        response = make_request(url)
        data = parse_status_detail(response.text)

        # 提取文本
        text = extract_text_from_html(response.text)

        return {
            "success": True,
            "status_id": status_id,
            "url": url,
            "content": text[:50000],
            "raw_data": data,
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        return {
            "success": False,
            "status_id": status_id,
            "error": str(e)
        }


def fetch_user(user_id):
    """获取用户帖子列表"""
    url = f"{BASE_URL}/u/{user_id}"
    print(f"📡 请求: {url}")

    try:
        response = make_request(url)
        data = parse_user_statuses(response.text)

        return {
            "success": True,
            "user_id": user_id,
            "url": url,
            "status_ids": data["status_ids"][:20],  # 只取前20个
            "raw_html": data["raw_html"][:10000],
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        return {
            "success": False,
            "user_id": user_id,
            "error": str(e)
        }


def save_result(result, output_dir="output"):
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
        print("  python xueqiu.py status <帖子ID>")
        print("  python xueqiu.py user <用户ID>")
        print("")
        print("环境变量:")
        print("  XUEQIU_COOKIE - 登录 cookie (可选但推荐)")
        sys.exit(1)

    command = sys.argv[1]
    target = sys.argv[2] if len(sys.argv) > 2 else ""

    if command == "status":
        result = fetch_status(target)
    elif command == "user":
        result = fetch_user(target)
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
