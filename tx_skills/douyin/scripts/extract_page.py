#!/usr/bin/env python3
"""
Fetch Douyin video info by extracting from page HTML.
"""

import asyncio
import json
import logging
import re
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


async def fetch_from_page(url: str, timeout: int = 30) -> dict:
    """Fetch video info by extracting from page HTML."""
    import nodriver

    browser = None

    try:
        logger.info(f"Starting browser...")
        browser = await nodriver.start(sandbox=False, headless=True)
        
        tab = browser.main_tab
        
        logger.info(f"Navigating to: {url}")
        await tab.get(url)
        
        # Wait for page to load
        await asyncio.sleep(5)
        
        # Get page HTML
        html = await tab.evaluate("document.documentElement.innerHTML")
        
        # Extract video ID from URL
        video_id_match = re.search(r'/video/(\d+)', tab.url)
        video_id = video_id_match.group(1) if video_id_match else ""
        
        logger.info(f"Video ID: {video_id}")
        logger.info(f"HTML length: {len(html)}")
        
        # Try to find JSON data in the page
        # Look for pattern like: "aweme_detail":{...}
        patterns = [
            r'"aweme_detail"\s*:\s*({[^}]+(?:\{[^}]*\}[^}]*)*})',
            r'"desc"\s*:\s*"([^"]+)"',
            r'"nickname"\s*:\s*"([^"]+)"',
            r'"digg_count"\s*:\s*(\d+)',
            r'"comment_count"\s*:\s*(\d+)',
            r'"play_addr"\s*:\s*{[^}]*"url_list"\s*:\s*\[([^\]]+)\]',
        ]
        
        result = {
            "video_id": video_id,
            "page_url": tab.url,
            "title": "",
            "author": "",
            "video_url": "",
            "statistics": {},
        }
        
        for pattern in patterns:
            matches = re.findall(pattern, html)
            if matches:
                logger.info(f"Pattern matched: {pattern[:50]}... -> {str(matches[0])[:100]}")
        
        # Try to get title from page
        title = await tab.evaluate("document.title")
        result["title"] = title.replace(" - 抖音", "").strip() if title else ""
        
        # Look for meta tags
        og_title = await tab.evaluate("document.querySelector('meta[property=\"og:title\"]')?.content")
        if og_title:
            result["title"] = og_title
        
        og_description = await tab.evaluate("document.querySelector('meta[property=\"og:description\"]')?.content")
        if og_description:
            result["description"] = og_description
        
        # Save HTML for analysis
        html_file = Path(__file__).parent.parent / "data" / f"page_{video_id}.html"
        html_file.parent.mkdir(parents=True, exist_ok=True)
        with open(html_file, 'w', encoding='utf-8') as f:
            f.write(html[:100000])  # Save first 100KB
        logger.info(f"Saved HTML to: {html_file}")
        
        # Look for any JSON-like structures
        json_pattern = r'\{[^{}]*"aweme[^{}]*\}'
        json_matches = re.findall(json_pattern, html)
        if json_matches:
            logger.info(f"Found {len(json_matches)} potential JSON matches")
            for i, match in enumerate(json_matches[:3]):
                logger.info(f"Match {i}: {match[:200]}...")
        
        return result

    except Exception as e:
        logger.error(f"Error: {e}")
        raise
    finally:
        if browser:
            try:
                browser.stop()
            except:
                pass


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    if len(sys.argv) < 2:
        print("Usage: python extract_page.py <url>")
        sys.exit(1)
    
    url = sys.argv[1]
    
    try:
        info = asyncio.run(fetch_from_page(url))
        print("\n" + "="*50)
        print(f"Video ID: {info.get('video_id', 'N/A')}")
        print(f"Title: {info.get('title', 'N/A')}")
        print(f"Page URL: {info.get('page_url', 'N/A')}")
        print("="*50)
        
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
