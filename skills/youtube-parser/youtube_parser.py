#!/usr/bin/env python3
"""
youtube-parser: YouTube视频解析工具
解析YouTube视频获取标题、描述、封面、标签等信息，支持获取视频下载地址
"""

import json
import re
import subprocess
import sys
from urllib.parse import urlparse, parse_qs

def extract_video_id(url: str) -> str:
    """从URL提取YouTube视频ID"""
    patterns = [
        r'(?:v=|/v/|youtu\.be/)([a-zA-Z0-9_-]{11})',
        r'watch\?v=([a-zA-Z0-9_-]{11})',
        r'youtu\.be/([a-zA-Z0-9_-]{11})',
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return ""

def parse_youtube(url: str) -> dict:
    """解析YouTube视频信息"""
    video_id = extract_video_id(url)
    if not video_id:
        return {
            "status": "error",
            "error": "无法从链接中提取视频ID，请检查链接格式",
            "source_url": url
        }

    try:
        # 方案1: 使用 yt-dlp --get-url 获取真实下载链接
        result = subprocess.run(
            ['yt-dlp', '--get-url', '-f', 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best', url],
            capture_output=True,
            text=True,
            timeout=30
        )

        real_url = ""
        if result.returncode == 0 and result.stdout.strip():
            real_url = result.stdout.strip().split('\n')[0]

        # 方案2: 获取视频信息用于元数据
        info_result = subprocess.run(
            ['yt-dlp', '--dump-json', '--no-download', url],
            capture_output=True,
            text=True,
            timeout=30
        )

        title = ""
        description = ""
        tags = []
        duration = 0
        view_count = 0
        channel = ""
        cover = f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"

        if info_result.returncode == 0:
            try:
                info = json.loads(info_result.stdout)
                title = info.get('title', '')
                description = info.get('description', '')[:500] if info.get('description') else ''
                tags = info.get('tags', [])
                duration = info.get('duration', 0)
                view_count = info.get('view_count', 0)
                channel = info.get('uploader', '') or info.get('channel', '')
                # 获取缩略图
                thumbnails = info.get('thumbnails', [])
                if thumbnails:
                    for t in thumbnails:
                        if t.get('url') and 'maxres' in t.get('url', ''):
                            cover = t.get('url')
                            break
            except:
                pass

        return {
            "status": "success",
            "type": "video",
            "platform": "youtube",
            "video_id": video_id,
            "source_url": url,
            "title": title,
            "description": description,
            "tags": tags,
            "cover": cover,
            "url": real_url if real_url else f"https://www.youtube.com/embed/{video_id}",
            "play_url": f"https://www.youtube.com/watch?v={video_id}",
            "duration": duration,
            "view_count": view_count,
            "channel": channel
        }

    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "error": "解析超时，请稍后重试",
            "source_url": url
        }
    except json.JSONDecodeError:
        return {
            "status": "error",
            "error": "解析返回数据格式错误",
            "source_url": url
        }
    except FileNotFoundError:
        return {
            "status": "error",
            "error": "yt-dlp 未安装，请运行: uv pip install yt-dlp --system --break-system-packages",
            "source_url": url
        }
    except Exception as e:
        return {
            "status": "error",
            "error": f"解析失败: {str(e)}",
            "source_url": url
        }

    except subprocess.TimeoutExpired:
        return {
            "status": "error",
            "error": "解析超时，请稍后重试",
            "source_url": url
        }
    except json.JSONDecodeError:
        return {
            "status": "error",
            "error": "解析返回数据格式错误",
            "source_url": url
        }
    except FileNotFoundError:
        return {
            "status": "error",
            "error": "yt-dlp 未安装，请运行: uv pip install yt-dlp --system --break-system-packages",
            "source_url": url
        }
    except Exception as e:
        return {
            "status": "error",
            "error": f"解析失败: {str(e)}",
            "source_url": url
        }

def main():
    """主函数"""
    if len(sys.argv) < 2:
        # 从标准输入读取 URL
        url = sys.stdin.read().strip()
    else:
        url = sys.argv[1]

    if not url:
        print(json.dumps({
            "status": "error",
            "error": "请提供YouTube视频链接"
        }, ensure_ascii=False))
        sys.exit(1)

    result = parse_youtube(url)
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
