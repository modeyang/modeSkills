#!/usr/bin/env python3
"""
Auto-Reply Bot - Monitor mentions and auto-reply based on keywords

This script monitors your X/Twitter mentions and automatically replies
when specific keywords are detected.

Usage:
    python auto_reply.py --config config.json [--dry-run]

Config format (config.json):
    {
      "keywords": {
        "help": "Thanks for reaching out! How can I help you?",
        "demo": "You can try the demo at https://example.com/demo",
        "docs": "Check out our docs: https://example.com/docs"
      },
      "check_interval": 300,
      "max_replies_per_run": 5
    }

Requirements:
    - Bird CLI installed and authenticated
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from typing import Dict, List, Any, Optional


def load_config(config_path: str) -> Dict[str, Any]:
    """Load configuration from JSON file."""
    try:
        with open(config_path, "r") as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Config file not found: {config_path}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Invalid JSON in config file: {e}", file=sys.stderr)
        sys.exit(1)


def run_bird_command(args: List[str], return_json: bool = True) -> Any:
    """Run a bird CLI command."""
    try:
        result = subprocess.run(
            ["bird"] + args,
            capture_output=True,
            text=True,
            check=True
        )

        if return_json:
            return json.loads(result.stdout)
        return result.stdout

    except subprocess.CalledProcessError as e:
        print(f"Error running bird command: {e.stderr}", file=sys.stderr)
        return None
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON: {e}", file=sys.stderr)
        return None


def get_mentions(count: int = 10) -> List[Dict[str, Any]]:
    """Fetch recent mentions."""
    print(f"Fetching {count} recent mentions...", file=sys.stderr)
    mentions = run_bird_command(["mentions", "-n", str(count), "--json"])
    return mentions if mentions else []


def check_keywords(text: str, keywords: Dict[str, str]) -> Optional[str]:
    """Check if text contains any keywords and return the response."""
    text_lower = text.lower()

    for keyword, response in keywords.items():
        if keyword.lower() in text_lower:
            return response

    return None


def post_reply(tweet_id: str, text: str, dry_run: bool = False) -> bool:
    """Post a reply to a tweet."""
    if dry_run:
        print(f"[DRY RUN] Would reply to {tweet_id}: {text}", file=sys.stderr)
        return True

    print(f"Replying to {tweet_id}...", file=sys.stderr)
    result = run_bird_command(
        ["reply", tweet_id, text, "--plain"],
        return_json=False
    )

    return result is not None


def load_replied_tweets(state_file: str) -> set:
    """Load IDs of tweets we've already replied to."""
    try:
        with open(state_file, "r") as f:
            data = json.load(f)
            return set(data.get("replied_tweets", []))
    except FileNotFoundError:
        return set()
    except json.JSONDecodeError:
        print("Warning: Invalid state file, starting fresh", file=sys.stderr)
        return set()


def save_replied_tweets(state_file: str, replied_tweets: set):
    """Save IDs of tweets we've replied to."""
    with open(state_file, "w") as f:
        json.dump({
            "replied_tweets": list(replied_tweets),
            "last_updated": datetime.now().isoformat()
        }, f, indent=2)


def process_mentions(
    config: Dict[str, Any],
    state_file: str,
    dry_run: bool = False
) -> int:
    """Process mentions and reply to matching ones."""

    # Load state
    replied_tweets = load_replied_tweets(state_file)
    keywords = config.get("keywords", {})
    max_replies = config.get("max_replies_per_run", 5)

    # Fetch mentions
    mentions = get_mentions(count=20)

    if not mentions:
        print("No mentions found", file=sys.stderr)
        return 0

    print(f"Processing {len(mentions)} mentions...", file=sys.stderr)

    replies_sent = 0
    new_replied_tweets = set()

    for mention in mentions:
        tweet_id = mention.get("id")
        text = mention.get("text", "")
        author = mention.get("author", {}).get("username", "unknown")

        # Skip if already replied
        if tweet_id in replied_tweets:
            continue

        # Check for keywords
        response = check_keywords(text, keywords)

        if response:
            print(f"\n🎯 Matched tweet from @{author}:", file=sys.stderr)
            print(f"   Text: {text[:80]}...", file=sys.stderr)
            print(f"   Response: {response[:80]}...", file=sys.stderr)

            # Post reply
            if post_reply(tweet_id, response, dry_run=dry_run):
                replies_sent += 1
                new_replied_tweets.add(tweet_id)

                # Stop if we've hit the limit
                if replies_sent >= max_replies:
                    print(f"\n⚠️  Reached max replies limit ({max_replies})", file=sys.stderr)
                    break

            # Rate limiting
            if not dry_run:
                time.sleep(2)  # 2 seconds between replies

    # Update state
    if new_replied_tweets:
        replied_tweets.update(new_replied_tweets)
        save_replied_tweets(state_file, replied_tweets)

    return replies_sent


def main():
    parser = argparse.ArgumentParser(
        description="Monitor mentions and auto-reply based on keywords"
    )
    parser.add_argument(
        "--config", "-c",
        required=True,
        help="Path to config JSON file"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't actually post replies, just show what would be posted"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run once and exit (don't loop)"
    )
    parser.add_argument(
        "--state-file",
        default="auto_reply_state.json",
        help="Path to state file (default: auto_reply_state.json)"
    )

    args = parser.parse_args()

    # Load config
    config = load_config(args.config)

    print("🤖 Auto-Reply Bot Started", file=sys.stderr)
    print(f"Keywords: {', '.join(config.get('keywords', {}).keys())}", file=sys.stderr)
    print(f"Dry run: {args.dry_run}", file=sys.stderr)
    print("")

    # Run once or loop
    if args.once:
        replies = process_mentions(config, args.state_file, dry_run=args.dry_run)
        print(f"\n✅ Sent {replies} replies", file=sys.stderr)
    else:
        interval = config.get("check_interval", 300)
        print(f"Check interval: {interval} seconds", file=sys.stderr)
        print("Press Ctrl+C to stop", file=sys.stderr)
        print("")

        try:
            while True:
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                print(f"\n[{timestamp}] Checking mentions...", file=sys.stderr)

                replies = process_mentions(config, args.state_file, dry_run=args.dry_run)
                print(f"Sent {replies} replies", file=sys.stderr)

                print(f"Sleeping for {interval} seconds...", file=sys.stderr)
                time.sleep(interval)

        except KeyboardInterrupt:
            print("\n\n🛑 Bot stopped by user", file=sys.stderr)
            sys.exit(0)


if __name__ == "__main__":
    main()
