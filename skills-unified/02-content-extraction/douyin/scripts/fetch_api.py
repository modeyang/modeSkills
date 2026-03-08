#!/usr/bin/env python3
"""
Fetch Douyin video info using direct API calls.
"""

import json
import logging
import re
import sys
import requests
from pathlib import Path

logger = logging.getLogger(__name__)

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://www.douyin.com/',
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


def extract_video_id(url: str) -> str:
    """Extract video ID from Douyin URL."""
    # Short URL - need to resolve first
    if 'v.douyin.com' in url:
        try:
            resp = requests.get(url, headers=HEADERS, allow_redirects=True, timeout=10)
            url = resp.url
        except Exception as e:
            logger.error(f"Error resolving short URL: {e}")
    
    # Extract from full URL
    match = re.search(r'/video/(\d+)', url)
    if match:
        return match.group(1)
    
    match = re.search(r'(?:modal_id|vid)=(\d+)', url)
    if match:
        return match.group(1)
    
    return ""


def fetch_video_info(video_id: str) -> dict:
    """Fetch video info from Douyin API."""
    
    # Try different API endpoints
    endpoints = [
        f"https://www.douyin.com/aweme/v1/web/aweme/detail/?aweme_id={video_id}",
        f"https://www.iesdouyin.com/aweme/v1/web/aweme/detail/?aweme_id={video_id}",
    ]
    
    for endpoint in endpoints:
        try:
            logger.info(f"Trying: {endpoint[:80]}...")
            resp = requests.get(endpoint, headers=HEADERS, timeout=15)
            
            if resp.status_code == 200:
                data = resp.json()
                logger.info(f"Got response from API")
                
                # Parse response
                info = parse_aweme_response(data)
                if info:
                    info['video_id'] = video_id
                    return info
                    
        except Exception as e:
            logger.error(f"Error with endpoint: {e}")
            continue
    
    return None


def parse_aweme_response(data: dict) -> dict:
    """Extract video info from API response."""
    try:
        aweme = data.get("aweme_detail") or (data.get("aweme_list") or [None])[0]
        if not aweme:
            return None

        video = aweme.get("video", {})

        # Try different URL sources
        video_url = None
        for key in ["play_addr", "download_addr"]:
            url_list = video.get(key, {}).get("url_list", [])
            if url_list:
                video_url = url_list[0]
                break

        if not video_url:
            bit_rate = video.get("bit_rate", [])
            if bit_rate:
                url_list = bit_rate[0].get("play_addr", {}).get("url_list", [])
                if url_list:
                    video_url = url_list[0]

        stats = aweme.get("statistics", {})
        cover = video.get("cover", {})

        return {
            "id": aweme.get("aweme_id", ""),
            "title": aweme.get("desc", ""),
            "author": aweme.get("author", {}).get("nickname", ""),
            "cover": cover.get("url_list", [""])[0] if cover.get("url_list") else "",
            "video_url": video_url,
            "duration": video.get("duration", 0),
            "statistics": {
                "likes": stats.get("digg_count", 0),
                "comments": stats.get("comment_count", 0),
                "shares": stats.get("share_count", 0),
                "plays": stats.get("play_count", 0),
            },
        }
    except Exception as e:
        logger.error(f"Error parsing response: {e}")
        return None


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    if len(sys.argv) < 2:
        print("Usage: python fetch_api.py <url>")
        sys.exit(1)
    
    url = sys.argv[1]
    
    video_id = extract_video_id(url)
    if not video_id:
        print("Could not extract video ID from URL")
        sys.exit(1)
    
    print(f"Video ID: {video_id}")
    
    info = fetch_video_info(video_id)
    
    if info:
        print("\n" + "="*50)
        print(f"Title: {info.get('title', 'N/A')}")
        print(f"Author: {info.get('author', 'N/A')}")
        print(f"Duration: {info.get('duration', 0)/1000:.1f}s")
        print(f"Likes: {info.get('statistics', {}).get('likes', 0):,}")
        print(f"Comments: {info.get('statistics', {}).get('comments', 0):,}")
        print(f"Shares: {info.get('statistics', {}).get('shares', 0):,}")
        print("="*50)
        
        # Save to file
        output_file = Path(__file__).parent.parent / "data" / f"video_{video_id}.json"
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
        print(f"\nSaved to: {output_file}")
    else:
        print("Failed to fetch video info from API")
        sys.exit(1)


if __name__ == "__main__":
    main()
