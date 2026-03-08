#!/usr/bin/env python3
"""
Fetch Douyin video info using browser automation.
"""

import asyncio
import json
import logging
import re
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


async def fetch_video_info(url: str, timeout: int = 60) -> dict:
    """Fetch video info from Douyin URL."""
    import nodriver
    from nodriver import cdp

    browser = None
    video_data = {}

    try:
        logger.info(f"Starting browser...")
        browser = await nodriver.start(sandbox=False, headless=True)
        
        tab = browser.main_tab
        
        # Enable network monitoring
        await tab.send(cdp.network.enable())
        
        api_responses = []
        request_map = {}

        def on_request(event: cdp.network.RequestWillBeSent):
            req_url = event.request.url
            if "aweme/v1/web/aweme/detail" in req_url:
                request_map[event.request_id.to_json()] = req_url
                logger.info(f"Found API request: {req_url}")

        async def on_response(event: cdp.network.ResponseReceived):
            req_id = event.request_id.to_json()
            if req_id in request_map:
                try:
                    body_result = await tab.send(cdp.network.get_response_body(event.request_id))
                    if body_result and body_result[0]:
                        api_responses.append(json.loads(body_result[0]))
                        logger.info(f"Captured API response")
                except Exception as e:
                    logger.error(f"Error getting response body: {e}")

        tab.add_handler(cdp.network.RequestWillBeSent, on_request)
        tab.add_handler(cdp.network.ResponseReceived, on_response)

        logger.info(f"Navigating to: {url}")
        await tab.get(url)
        
        # Wait for API response
        for i in range(timeout):
            await asyncio.sleep(1)
            if api_responses:
                await asyncio.sleep(2)
                break
            if i % 10 == 0:
                logger.info(f"Waiting for API response... {i}s")

        current_url = tab.url
        logger.info(f"Final URL: {current_url}")

        # Extract video ID from URL
        video_id_match = re.search(r'/video/(\d+)', current_url)
        video_id = video_id_match.group(1) if video_id_match else ""
        logger.info(f"Video ID: {video_id}")

        # Parse API response
        if api_responses:
            for resp in api_responses:
                data = parse_aweme_response(resp)
                if data:
                    video_data = data
                    break

        # Fallback: try to extract from page content
        if not video_data.get("video_url"):
            logger.info("Trying to extract from page content...")
            page_source = await tab.evaluate("document.documentElement.innerHTML")
            
            # Try to find video data in page
            patterns = [
                r'"play_addr":\s*{[^}]*"url_list":\s*\[([^\]]+)\]',
                r'"download_addr":\s*{[^}]*"url_list":\s*\[([^\]]+)\]',
            ]
            
            for pattern in patterns:
                match = re.search(pattern, page_source)
                if match:
                    logger.info(f"Found match with pattern: {pattern[:50]}")
                    break

        # Get page title as fallback
        if not video_data.get("title"):
            title = await tab.evaluate("document.title")
            video_data["title"] = title.replace(" - 抖音", "").strip() if title else ""

        video_data["video_id"] = video_id
        video_data["page_url"] = current_url

        return video_data

    except Exception as e:
        logger.error(f"Error: {e}")
        raise
    finally:
        if browser:
            try:
                browser.stop()
            except:
                pass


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

        if not video_url:
            return None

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
        print("Usage: python fetch_info.py <url>")
        sys.exit(1)
    
    url = sys.argv[1]
    
    try:
        info = asyncio.run(fetch_video_info(url))
        print("\n" + "="*50)
        print(f"Video ID: {info.get('video_id', 'N/A')}")
        print(f"Title: {info.get('title', 'N/A')}")
        print(f"Author: {info.get('author', 'N/A')}")
        print(f"Duration: {info.get('duration', 0)/1000:.1f}s")
        print(f"Likes: {info.get('statistics', {}).get('likes', 0):,}")
        print(f"Comments: {info.get('statistics', {}).get('comments', 0):,}")
        print(f"Shares: {info.get('statistics', {}).get('shares', 0):,}")
        print(f"Video URL: {info.get('video_url', 'N/A')}")
        print("="*50)
        
        # Save to file
        output_file = Path(__file__).parent.parent / "data" / f"video_{info.get('video_id', 'info')}.json"
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
        print(f"\nSaved to: {output_file}")
        
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
