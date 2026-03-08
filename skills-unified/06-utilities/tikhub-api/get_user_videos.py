#!/usr/bin/env python3
"""
TikHub API 抖音视频获取工具
需要先在 https://tikhub.io 注册获取 API Key
邀请码: 1wRL8eQk
"""

import requests
import json
import sys
import os
import datetime
import argparse

# API 配置
TIKHUB_API_KEY = os.environ.get('TIKHUB_API_KEY', '')  # 从环境变量获取
BASE_URL = "https://api.tikhub.io/api/v1"

def get_user_videos(sec_user_id: str, api_key: str = None, count: int = 30):
    """获取用户视频列表"""
    if not api_key:
        api_key = TIKHUB_API_KEY
    
    if not api_key:
        raise ValueError("请设置 TIKHUB_API_KEY 环境变量或在参数中提供 API Key")
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    url = f"{BASE_URL}/douyin/user/videos/"
    params = {
        "sec_user_id": sec_user_id,
        "count": count
    }
    
    response = requests.get(url, headers=headers, params=params)
    
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Error: {response.status_code}")
        print(response.text)
        return None

def get_user_info(sec_user_id: str, api_key: str = None):
    """获取用户信息"""
    if not api_key:
        api_key = TIKHUB_API_KEY
    
    if not api_key:
        raise ValueError("请设置 TIKHUB_API_KEY 环境变量")
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    url = f"{BASE_URL}/douyin/user/info/"
    params = {"sec_user_id": sec_user_id}
    
    response = requests.get(url, headers=headers, params=params)
    
    if response.status_code == 200:
        return response.json()
    else:
        print(f"Error: {response.status_code}")
        print(response.text)
        return None

def main():
    parser = argparse.ArgumentParser(description='TikHub API 抖音视频获取工具')
    parser.add_argument('sec_user_id', help='抖音用户 sec_user_id')
    parser.add_argument('-k', '--api-key', help='TikHub API Key')
    parser.add_argument('-c', '--count', type=int, default=30, help='获取视频数量')
    parser.add_argument('--info', action='store_true', help='只获取用户信息')
    
    args = parser.parse_args()
    
    api_key = args.api_key or TIKHUB_API_KEY
    
    if not api_key:
        print("错误: 请设置 TIKHUB_API_KEY 环境变量")
        print("\n使用方法:")
        print("1. 访问 https://tikhub.io 注册账号")
        print("2. 使用邀请码: 1wRL8eQk 获取 $2 额度")
        print("3. 获取 API Key 后设置:")
        print("   export TIKHUB_API_KEY='你的APIKey'")
        print("   python get_user_videos.py <sec_user_id>")
        sys.exit(1)
    
    if args.info:
        data = get_user_info(args.sec_user_id, api_key)
    else:
        data = get_user_videos(args.sec_user_id, api_key, args.count)
    
    if data:
        print(json.dumps(data, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
