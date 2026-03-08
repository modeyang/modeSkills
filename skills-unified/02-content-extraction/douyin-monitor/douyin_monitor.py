#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
抖音博主监控 - 轻量级版本
无需 MCP，直接运行
"""

import json
import sys
import argparse
import requests
from datetime import datetime, timedelta
from pathlib import Path

# 配置
SKILL_DIR = Path(__file__).parent
STATE_FILE = SKILL_DIR / "state.json"
CONFIG_FILE = SKILL_DIR / "config.json"
COOKIE_FILE = SKILL_DIR / "cookie.json"
LOG_FILE = SKILL_DIR / "monitor.log"

# 阿里百炼 API Key（用于语音识别）
DASHSCOPE_API_KEY = "sk-4f186c2918f04402aac4eac0f8fcc813"

# 抖音 API
DOUYIN_API_BASE = "https://www.douyin.com/aweme/v1/web"


def log(message):
    """日志记录"""
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    log_line = f"[{timestamp}] {message}"
    print(log_line)
    
    # 写入日志文件
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(log_line + '\n')


def parse_date(date_str):
    """解析日期字符串为 datetime 对象"""
    formats = [
        '%Y-%m-%d',
        '%Y/%m/%d',
        '%Y%m%d',
        '%Y-%m-%d %H:%M:%S',
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    raise ValueError(f"无法解析日期：{date_str}")


def filter_videos_by_date(videos, start_date=None, end_date=None):
    """根据日期过滤视频"""
    if not start_date and not end_date:
        return videos
    
    filtered = []
    for video in videos:
        create_time = video.get('create_time', 0)
        video_datetime = datetime.fromtimestamp(create_time)
        
        if start_date and video_datetime < start_date:
            continue
        if end_date and video_datetime > end_date:
            continue
        filtered.append(video)
    
    return filtered


def load_cookie():
    """加载 Cookie 配置"""
    if COOKIE_FILE.exists():
        with open(COOKIE_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)
            return config.get('cookie', '')
    return ''


def load_state():
    """加载状态"""
    if STATE_FILE.exists():
        with open(STATE_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def save_state(state):
    """保存状态"""
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def load_config():
    """加载配置"""
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}


def extract_blogger_id(url_or_id):
    """从链接或 ID 提取博主 ID"""
    if url_or_id.startswith('http'):
        import re
        # 从链接提取
        match = re.search(r'/user/([a-zA-Z0-9_-]+)', url_or_id)
        if match:
            return match.group(1)
        # 尝试从短链接重定向提取
        try:
            response = requests.get(url_or_id, allow_redirects=True, timeout=10)
            match = re.search(r'/user/([a-zA-Z0-9_-]+)', response.url)
            if match:
                return match.group(1)
        except:
            pass
    return url_or_id


def fetch_blogger_videos(user_id, count=10):
    """获取博主视频列表"""
    cookie = load_cookie()
    
    url = f"{DOUYIN_API_BASE}/aweme/post/"
    params = {
        'sec_user_id': user_id,
        'count': count,
        'max_cursor': 0,
        'locate_query': 'false',
        'show_live_replay_strategy': '1',
        'need_time_list': '1',
        'time_list_query': '0',
        'pull_item_type': '2',
        'aid': '6383',
    }
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Referer': f'https://www.douyin.com/user/{user_id}',
    }
    
    if cookie:
        # Cookie 中的中文需要 URL 编码
        cookie_encoded = cookie.encode('utf-8').decode('latin-1')
        headers['Cookie'] = cookie_encoded
    
    try:
        response = requests.get(url, params=params, headers=headers, timeout=15)
        
        if response.status_code == 200:
            data = response.json()
            
            if 'aweme_list' in data:
                videos = []
                for aweme in data['aweme_list']:
                    video = {
                        'video_id': aweme.get('aweme_id', ''),
                        'title': aweme.get('desc', '无标题'),
                        'create_time': aweme.get('create_time', 0),
                        'share_url': aweme.get('share_url', ''),
                        'cover': aweme.get('video', {}).get('cover', {}).get('url_list', [''])[0] if aweme.get('video') else '',
                    }
                    videos.append(video)
                return videos
        return []
    except Exception as e:
        log(f"获取视频失败：{e}")
        return []


# 通知功能已移除，由外部工作流处理
# 使用 OpenClaw 内置的 message 工具发送飞书消息


def check_blogger(blogger_id, start_date=None, end_date=None):
    """检查博主新视频"""
    user_id = extract_blogger_id(blogger_id)
    log(f"检查博主：{user_id}")
    
    # 加载状态
    state = load_state()
    last_video_id = state.get(user_id, {}).get('last_video_id', '')
    
    # 获取视频列表（获取更多以支持日期过滤）
    videos = fetch_blogger_videos(user_id, count=20)
    
    if not videos:
        return {
            "status": "error",
            "message": "无法获取视频列表，请检查 Cookie 是否有效"
        }
    
    # 根据日期过滤
    if start_date or end_date:
        videos = filter_videos_by_date(videos, start_date, end_date)
        log(f"日期过滤后剩余 {len(videos)} 个视频")
    
    if not videos:
        return {
            "status": "success",
            "blogger_id": user_id,
            "has_new_video": False,
            "total_videos": 0,
            "message": "指定日期范围内无视频"
        }
    
    latest_video = videos[0]
    latest_video_id = latest_video['video_id']
    
    # 检查新视频（如果有日期过滤，只检查是否有视频）
    if start_date or end_date:
        has_new = len(videos) > 0
    else:
        has_new = latest_video_id != last_video_id
    
    result = {
        "status": "success",
        "blogger_id": user_id,
        "has_new_video": has_new,
        "total_videos": len(videos),
        "latest_video": latest_video,
        "videos": videos  # 返回所有匹配的视频
    }
    
    # 更新状态（仅在没有日期过滤时更新）
    if has_new and not start_date and not end_date:
        state[user_id] = {
            'last_video_id': latest_video_id,
            'last_check': datetime.now().isoformat(),
            'total_videos': state.get(user_id, {}).get('total_videos', 0) + 1
        }
        save_state(state)
        log(f"✅ 发现新视频：{latest_video_id}")
    elif has_new:
        log(f"✅ 发现 {len(videos)} 个视频（日期范围内）")
    else:
        log("ℹ️  无新视频")
    
    return result


def get_status(blogger_id=None):
    """获取监控状态"""
    state = load_state()
    
    if blogger_id:
        user_id = extract_blogger_id(blogger_id)
        return {
            "status": "success",
            "blogger_id": user_id,
            "data": state.get(user_id, {})
        }
    
    return {
        "status": "success",
        "total_bloggers": len(state),
        "bloggers": state
    }


def clear_history(blogger_id=None):
    """清除监控历史"""
    if blogger_id:
        user_id = extract_blogger_id(blogger_id)
        state = load_state()
        if user_id in state:
            del state[user_id]
            save_state(state)
            return {"status": "success", "message": f"已清除博主 {user_id} 的监控历史"}
        return {"status": "error", "message": "博主不存在"}
    else:
        save_state({})
        return {"status": "success", "message": "已清空所有监控历史"}


def main():
    parser = argparse.ArgumentParser(description='抖音博主监控')
    parser.add_argument('blogger_id', nargs='?', help='博主 ID 或链接')
    parser.add_argument('--batch', help='批量监控（JSON 文件路径）')
    parser.add_argument('--status', action='store_true', help='查看监控状态')
    parser.add_argument('--clear', action='store_true', help='清除监控历史')
    
    # 日期过滤参数
    parser.add_argument('--after', help='检查指定日期之后的视频 (YYYY-MM-DD)')
    parser.add_argument('--date', help='检查特定日期的视频 (YYYY-MM-DD)')
    parser.add_argument('--start', help='开始日期 (YYYY-MM-DD)')
    parser.add_argument('--end', help='结束日期 (YYYY-MM-DD)')
    
    # 输出控制
    parser.add_argument('--json', action='store_true', help='输出 JSON 格式（默认）')
    parser.add_argument('--simple', action='store_true', help='输出简化格式（仅新视频）')
    
    args = parser.parse_args()
    
    # 解析日期参数
    start_date = None
    end_date = None
    
    try:
        if args.after:
            start_date = parse_date(args.after)
        if args.date:
            date = parse_date(args.date)
            start_date = date
            end_date = date + timedelta(days=1)  # 包含当天
        if args.start:
            start_date = parse_date(args.start)
        if args.end:
            end_date = parse_date(args.end) + timedelta(days=1)  # 包含当天
    except ValueError as e:
        print(json.dumps({"status": "error", "message": str(e)}, ensure_ascii=False, indent=2))
        return
    
    # 查看状态
    if args.status:
        result = get_status()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    
    # 清除历史
    if args.clear:
        result = clear_history(args.blogger_id if hasattr(args, 'blogger_id') else None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    
    # 批量监控
    if args.batch:
        with open(args.batch, 'r', encoding='utf-8') as f:
            blogger_ids = json.load(f)
        
        results = []
        for blogger_id in blogger_ids:
            result = check_blogger(blogger_id, start_date, end_date)
            results.append({
                "blogger_id": blogger_id,
                "has_new_video": result.get('has_new_video', False),
                "status": result.get('status', 'error')
            })
        
        print(json.dumps({
            "status": "success",
            "count": len(blogger_ids),
            "results": results
        }, ensure_ascii=False, indent=2))
        return
    
    # 单个博主监控
    if args.blogger_id:
        result = check_blogger(args.blogger_id, start_date, end_date)
        
        # 简化输出模式（仅当有新视频时输出关键信息）
        if args.simple and result.get('has_new_video'):
            simplified = {
                "has_new_video": True,
                "blogger_id": result.get('blogger_id'),
                "latest_video": result.get('latest_video')
            }
            print(json.dumps(simplified, ensure_ascii=False, indent=2))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    
    # 无参数时显示帮助
    parser.print_help()


if __name__ == "__main__":
    main()
