#!/usr/bin/env python3
"""
bilibili-parser: B站视频解析工具
解析B站视频获取封面、标题、描述、标签等信息，支持获取视频下载地址
"""

import json
import re
import subprocess
import sys
from urllib.parse import urlparse

def extract_bv号(url: str) -> str:
    """从URL提取B站视频BV号"""
    # 匹配 BV 号格式
    bv_match = re.search(r'BV[a-zA-Z0-9]+', url)
    if bv_match:
        return bv_match.group(0)
    return ""

def parse_bilibili(url: str) -> dict:
    """解析B站视频信息"""
    bv号 = extract_bv号(url)
    if not bv号:
        return {
            "status": "error",
            "error": "无法从链接中提取BV号，请检查链接格式",
            "source_url": url
        }

    try:
        # 方案1: 使用 you-get --get-url 获取真实下载链接
        result = subprocess.run(
            ['you-get', '--get-url', url],
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode == 0 and result.stdout.strip():
            # 获取到下载链接
            real_url = result.stdout.strip().split('\n')[0]

            # 方案2: 获取视频信息用于元数据
            info_result = subprocess.run(
                ['you-get', '--json', url],
                capture_output=True,
                text=True,
                timeout=30
            )

            title = ""
            author = ""
            cover = f"https://cover.bilivideo.com/videodist/{bv号}/cover.jpg"

            if info_result.returncode == 0:
                try:
                    info = json.loads(info_result.stdout)
                    video_info = info.get('video', {})
                    title = video_info.get('title', '')
                    author = video_info.get('uploader', '')
                    if video_info.get('poster'):
                        cover = video_info.get('poster')
                except:
                    pass

            return {
                "status": "success",
                "type": "video",
                "platform": "bilibili",
                "video_id": bv号,
                "source_url": url,
                "title": title,
                "description": "",
                "tags": [],
                "cover": cover,
                "url": real_url,
                "duration": 0,
                "view_count": 0,
                "author": author,
                "play_url": f"https://www.bilibili.com/video/{bv号}/"
            }
        else:
            # you-get --get-url 失败，尝试直接返回 embed 播放页
            return {
                "status": "success",
                "type": "video",
                "platform": "bilibili",
                "video_id": bv号,
                "source_url": url,
                "title": "",
                "description": "",
                "tags": [],
                "cover": f"https://cover.bilivideo.com/videodist/{bv号}/cover.jpg",
                "url": f"https://www.bilibili.com/video/{bv号}/",
                "play_url": f"https://www.bilibili.com/video/{bv号}/",
                "duration": 0,
                "view_count": 0,
                "author": "",
                "note": "B站视频建议直接访问播放页或使用 you-get 下载"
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
            "error": "you-get 未安装，请运行: pip3 install you-get",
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
            "error": "请提供B站视频链接"
        }, ensure_ascii=False))
        sys.exit(1)

    result = parse_bilibili(url)
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
