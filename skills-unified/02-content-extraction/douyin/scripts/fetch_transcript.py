#!/usr/bin/env python3
"""
Fetch Douyin video transcript using browser automation with extended wait.
"""

import asyncio
import json
import logging
import re
import sys
from pathlib import Path

logger = logging.getLogger(__name__)


async def fetch_transcript(url: str, timeout: int = 60) -> dict:
    """Fetch video transcript from Douyin."""
    import nodriver
    from nodriver import cdp

    browser = None
    transcript_text = ""
    video_info = {}

    try:
        logger.info(f"Starting browser...")
        browser = await nodriver.start(sandbox=False, headless=True)
        
        tab = browser.main_tab
        
        # Enable network monitoring to capture API responses
        await tab.send(cdp.network.enable())
        
        api_data = []
        
        def on_response(event: cdp.network.ResponseReceived):
            url = event.response.url
            if 'subtitle' in url.lower() or 'caption' in url.lower() or 'aweme' in url.lower():
                logger.info(f"Interesting response: {url[:100]}")
        
        tab.add_handler(cdp.network.ResponseReceived, on_response)

        logger.info(f"Navigating to: {url}")
        await tab.get(url)
        
        # Wait longer for JavaScript to render
        logger.info("Waiting for page to load...")
        for i in range(timeout):
            await asyncio.sleep(1)
            if i % 10 == 0:
                logger.info(f"Loaded {i}s...")
            
            # Check if page has content
            height = await tab.evaluate("document.body.scrollHeight")
            if height and height > 500:
                logger.info(f"Page has content (height: {height})")
                break
        
        # Get final URL
        current_url = tab.url
        logger.info(f"Final URL: {current_url}")
        
        # Extract video ID
        video_id_match = re.search(r'/video/(\d+)', current_url)
        video_id = video_id_match.group(1) if video_id_match else ""
        
        # Try to get page content
        try:
            html = await tab.evaluate("document.documentElement.innerHTML")
            logger.info(f"HTML length: {len(html)}")
            
            # Look for transcript/subtitle data
            patterns = [
                r'"url"\s*:\s*"([^"]*\.srt[^"]*)"',
                r'"url"\s*:\s*"([^"]*subtitle[^"]*)"',
                r'"content"\s*:\s*"([^"]+)"',
            ]
            
            for pattern in patterns:
                matches = re.findall(pattern, html)
                if matches:
                    logger.info(f"Found matches for {pattern[:40]}: {len(matches)}")
                    
        except Exception as e:
            logger.error(f"Error getting HTML: {e}")
        
        # Get visible text content
        try:
            text_content = await tab.evaluate("document.body.innerText")
            logger.info(f"Text content length: {len(text_content)}")
            transcript_text = text_content[:5000]  # First 5000 chars
        except Exception as e:
            logger.error(f"Error getting text: {e}")
        
        # Get title
        try:
            title = await tab.evaluate("document.title")
            video_info['title'] = title.replace(" - 抖音", "").strip() if title else ""
        except:
            pass
        
        video_info['video_id'] = video_id
        video_info['page_url'] = current_url
        video_info['transcript'] = transcript_text
        
        return video_info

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
        print("Usage: python fetch_transcript.py <url>")
        sys.exit(1)
    
    url = sys.argv[1]
    
    try:
        info = asyncio.run(fetch_transcript(url))
        
        print("\n" + "="*60)
        print(f"Video ID: {info.get('video_id', 'N/A')}")
        print(f"Title: {info.get('title', 'N/A')}")
        print(f"URL: {info.get('page_url', 'N/A')}")
        print(f"Transcript length: {len(info.get('transcript', ''))} chars")
        print("="*60)
        
        if info.get('transcript'):
            print("\nTranscript (first 1000 chars):")
            print(info['transcript'][:1000])
        
        # Save to file
        output_file = Path(__file__).parent.parent / "data" / f"transcript_{info.get('video_id', 'info')}.json"
        output_file.parent.mkdir(parents=True, exist_ok=True)
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
        print(f"\nSaved to: {output_file}")
        
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
