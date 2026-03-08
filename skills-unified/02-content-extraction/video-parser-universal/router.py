#!/usr/bin/env python3
"""
video-parser-router: 视频解析路由器
自动识别链接平台，调用对应解析器，统一输出格式
"""

import json
import re
import subprocess
import sys
import os

# 平台识别正则
PLATFORM_PATTERNS = {
    'douyin': [
        r'douyin\.com',
        r'v\.douyin\.com',
        r'tiktok\.com',
    ],
    'xiaohongshu': [
        r'xiaohongshu\.com',
        r'xhs\.com\.cn',
        r'xhslink\.com',
    ],
    'bilibili': [
        r'bilibili\.com',
        r'bilivideo\.com',
        r'bilibili\.tv',
    ],
    'youtube': [
        r'youtube\.com',
        r'youtu\.be',
        r'youtube-nocookie\.com',
    ],
}

# 解析器路径
PARSERS = {
    'douyin': {
        'type': 'mcp',
        'tool': 'mcp__video-parser__parse_douyin_link',
        'speech_tool': 'mcp__video-parser__extract_douyin_text',
    },
    'xiaohongshu': {
        'type': 'mcp',
        'tool': 'mcp__video-parser__parse_xhs_link',
    },
    'bilibili': {
        'type': 'script',
        'path': os.path.expanduser('~/.claude/skills/bilibili-parser/bilibili_parser.py'),
    },
    'youtube': {
        'type': 'script',
        'path': os.path.expanduser('~/.claude/skills/youtube-parser/youtube_parser.py'),
    },
}


def detect_platform(url: str) -> str:
    """检测链接所属平台"""
    url = url.lower()
    for platform, patterns in PLATFORM_PATTERNS.items():
        for pattern in patterns:
            if re.search(pattern, url):
                return platform
    return 'generic'


def extract_video_id(url: str, platform: str) -> str:
    """提取视频ID"""
    if platform == 'douyin':
        match = re.search(r'/(\d+)', url)
        return match.group(1) if match else ''
    elif platform == 'xiaohongshu':
        match = re.search(r'note/([a-f0-9]+)', url)
        return match.group(1) if match else ''
    elif platform == 'bilibili':
        match = re.search(r'BV[a-zA-Z0-9]+', url)
        return match.group(0) if match else ''
    elif platform == 'youtube':
        match = re.search(r'[a-zA-Z0-9_-]{11}', url)
        return match.group(0) if match else ''
    return ''


def normalize_output(data: dict, platform: str, source_url: str) -> dict:
    """统一输出格式"""
    if data.get('status') != 'success':
        return {
            'status': 'error',
            'type': 'video',
            'platform': platform,
            'source_url': source_url,
            'error': data.get('error', '解析失败'),
        }

    # 统一字段映射
    normalized = {
        'status': 'success',
        'type': data.get('type', 'video'),
        'platform': platform,
        'video_id': data.get('video_id') or data.get('note_id') or extract_video_id(source_url, platform),
        'source_url': source_url,
        'title': data.get('title', ''),
        'caption': data.get('caption') or data.get('description', ''),
        'tags': data.get('tags', []),
        'url': data.get('url', '') or data.get('video_url', ''),
        'cover': data.get('cover', ''),
        'duration': data.get('duration', 0),
        'view_count': data.get('view_count', 0),
        'author': data.get('author') or data.get('uploader', '') or data.get('channel', ''),
    }

    # 抖音特殊字段
    if platform == 'douyin':
        if 'text' in data:
            normalized['text'] = data['text']
            normalized['text_preview'] = data.get('text_preview', '')

    # 小红书特殊字段
    if platform == 'xiaohongshu':
        normalized['images'] = data.get('images', [])

    return normalized


def parse_with_mcp(tool_name: str, share_link: str) -> dict:
    """通过 MCP 工具解析（由 Claude Code 调用）"""
    # 此函数在 MCP 上下文中由外部调用
    # 返回提示信息
    return {
        'status': 'error',
        'error': f'请使用 {tool_name} MCP 工具解析此链接',
        'hint': '在 Claude Code 中调用对应的 MCP 工具',
    }


def parse_video(source_url: str) -> dict:
    """解析视频（主入口）"""
    if not source_url:
        return {
            'status': 'error',
            'error': '请提供视频链接',
            'source_url': '',
        }

    platform = detect_platform(source_url)

    # 根据平台调用对应解析器
    if platform == 'douyin':
        # 返回 MCP 调用指令，由外部执行
        return {
            'status': 'mcp_required',
            'platform': 'douyin',
            'source_url': source_url,
            'tool': 'mcp__video-parser__parse_douyin_link',
            'speech_tool': 'mcp__video-parser__extract_douyin_text',
            'message': '请手动调用 MCP 工具解析抖音链接',
        }

    elif platform == 'xiaohongshu':
        return {
            'status': 'mcp_required',
            'platform': 'xiaohongshu',
            'source_url': source_url,
            'tool': 'mcp__video-parser__parse_xhs_link',
            'message': '请手动调用 MCP 工具解析小红书链接',
        }

    elif platform == 'bilibili':
        parser_path = PARSERS['bilibili']['path']
        if os.path.exists(parser_path):
            try:
                result = subprocess.run(
                    ['python3', parser_path, source_url],
                    capture_output=True,
                    text=True,
                    timeout=60
                )
                if result.returncode == 0:
                    data = json.loads(result.stdout)
                    return normalize_output(data, 'bilibili', source_url)
            except Exception as e:
                pass
        return {
            'status': 'error',
            'platform': 'bilibili',
            'source_url': source_url,
            'error': 'bilibili-parser 不可用，请安装 you-get',
        }

    elif platform == 'youtube':
        parser_path = PARSERS['youtube']['path']
        if os.path.exists(parser_path):
            try:
                result = subprocess.run(
                    ['python3', parser_path, source_url],
                    capture_output=True,
                    text=True,
                    timeout=60
                )
                if result.returncode == 0:
                    data = json.loads(result.stdout)
                    return normalize_output(data, 'youtube', source_url)
            except Exception as e:
                pass
        return {
            'status': 'error',
            'platform': 'youtube',
            'source_url': source_url,
            'error': 'youtube-parser 不可用，请安装 yt-dlp',
        }

    else:
        # 兜底：使用通用 MCP
        return {
            'status': 'mcp_required',
            'platform': 'generic',
            'source_url': source_url,
            'tool': 'mcp__video-parser__parse_generic_link',
            'message': '请手动调用通用 MCP 工具解析此链接',
        }


def main():
    """主函数"""
    if len(sys.argv) < 2:
        url = sys.stdin.read().strip()
    else:
        url = sys.argv[1]

    if not url:
        print(json.dumps({
            'status': 'error',
            'error': '请提供视频链接'
        }, ensure_ascii=False, indent=2))
        sys.exit(1)

    result = parse_video(url)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
