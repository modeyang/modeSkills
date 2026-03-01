#!/usr/bin/env python3
"""
Bookmark Analyzer - Analyze your X/Twitter bookmarks with AI

This script fetches all your bookmarks, analyzes them for trends and topics,
and generates a summary report.

Usage:
    python bookmark_analyzer.py [--output report.md] [--max-pages N]

Requirements:
    - Bird CLI installed (npm install -g @steipete/bird)
    - jq for JSON processing (brew install jq on macOS)
"""

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from typing import List, Dict, Any


def run_bird_command(args: List[str]) -> Dict[str, Any]:
    """Run a bird CLI command and return JSON output."""
    try:
        result = subprocess.run(
            ["bird"] + args,
            capture_output=True,
            text=True,
            check=True
        )
        return json.loads(result.stdout)
    except subprocess.CalledProcessError as e:
        print(f"Error running bird command: {e.stderr}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON output: {e}", file=sys.stderr)
        sys.exit(1)


def fetch_bookmarks(max_pages: int = None) -> List[Dict[str, Any]]:
    """Fetch all bookmarks using Bird CLI."""
    print("Fetching bookmarks...", file=sys.stderr)

    args = ["bookmarks", "--all", "--json"]
    if max_pages:
        args.extend(["--max-pages", str(max_pages)])

    bookmarks = run_bird_command(args)
    print(f"Fetched {len(bookmarks)} bookmarks", file=sys.stderr)
    return bookmarks


def analyze_bookmarks(bookmarks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Analyze bookmarks for trends, topics, and statistics."""

    # Statistics
    total = len(bookmarks)
    authors = Counter()
    hourly_distribution = defaultdict(int)
    word_freq = Counter()

    # Metrics
    total_likes = 0
    total_retweets = 0
    total_replies = 0

    for tweet in bookmarks:
        # Author statistics
        author = tweet.get("author", {}).get("username", "unknown")
        authors[author] += 1

        # Time distribution
        created_at = tweet.get("createdAt", "")
        if created_at:
            try:
                dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                hourly_distribution[dt.hour] += 1
            except:
                pass

        # Word frequency (simple tokenization)
        text = tweet.get("text", "")
        words = [w.lower() for w in text.split()
                if len(w) > 3 and not w.startswith(("http", "@", "#"))]
        word_freq.update(words)

        # Engagement metrics
        total_likes += tweet.get("likeCount", 0)
        total_retweets += tweet.get("retweetCount", 0)
        total_replies += tweet.get("replyCount", 0)

    # Calculate averages
    avg_likes = total_likes / total if total > 0 else 0
    avg_retweets = total_retweets / total if total > 0 else 0
    avg_replies = total_replies / total if total > 0 else 0

    # Find peak hours
    peak_hour = max(hourly_distribution.items(), key=lambda x: x[1])[0] if hourly_distribution else None

    return {
        "total_bookmarks": total,
        "top_authors": authors.most_common(10),
        "top_words": word_freq.most_common(20),
        "peak_hour": peak_hour,
        "hourly_distribution": dict(hourly_distribution),
        "engagement": {
            "avg_likes": round(avg_likes, 2),
            "avg_retweets": round(avg_retweets, 2),
            "avg_replies": round(avg_replies, 2),
            "total_likes": total_likes,
            "total_retweets": total_retweets,
            "total_replies": total_replies
        }
    }


def generate_report(analysis: Dict[str, Any], bookmarks: List[Dict[str, Any]]) -> str:
    """Generate a Markdown report from analysis results."""

    report = ["# X/Twitter Bookmark Analysis Report", ""]
    report.append(f"**Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    report.append(f"**Total Bookmarks**: {analysis['total_bookmarks']}")
    report.append("")

    # Engagement metrics
    report.append("## Engagement Statistics")
    report.append("")
    eng = analysis["engagement"]
    report.append(f"- **Average Likes**: {eng['avg_likes']}")
    report.append(f"- **Average Retweets**: {eng['avg_retweets']}")
    report.append(f"- **Average Replies**: {eng['avg_replies']}")
    report.append(f"- **Total Likes**: {eng['total_likes']:,}")
    report.append(f"- **Total Retweets**: {eng['total_retweets']:,}")
    report.append(f"- **Total Replies**: {eng['total_replies']:,}")
    report.append("")

    # Top authors
    report.append("## Top Authors")
    report.append("")
    report.append("| Author | Bookmarks |")
    report.append("|--------|-----------|")
    for author, count in analysis["top_authors"]:
        report.append(f"| @{author} | {count} |")
    report.append("")

    # Top words/topics
    report.append("## Top Topics (by word frequency)")
    report.append("")
    report.append("| Word | Frequency |")
    report.append("|------|-----------|")
    for word, freq in analysis["top_words"]:
        report.append(f"| {word} | {freq} |")
    report.append("")

    # Hourly distribution
    if analysis["peak_hour"] is not None:
        report.append("## Posting Time Distribution")
        report.append("")
        report.append(f"**Peak Hour**: {analysis['peak_hour']}:00 - {analysis['peak_hour']+1}:00 UTC")
        report.append("")

    # Top bookmarks by engagement
    report.append("## Top Bookmarks by Engagement")
    report.append("")

    top_bookmarks = sorted(
        bookmarks,
        key=lambda t: t.get("likeCount", 0) + t.get("retweetCount", 0),
        reverse=True
    )[:10]

    for i, tweet in enumerate(top_bookmarks, 1):
        author = tweet.get("author", {})
        username = author.get("username", "unknown")
        name = author.get("name", "Unknown")
        tweet_id = tweet.get("id", "")
        text = tweet.get("text", "")[:100]
        likes = tweet.get("likeCount", 0)
        retweets = tweet.get("retweetCount", 0)

        report.append(f"### {i}. @{username} ({name})")
        report.append(f"**Engagement**: {likes} likes, {retweets} retweets")
        report.append(f"**URL**: https://x.com/{username}/status/{tweet_id}")
        report.append(f"> {text}...")
        report.append("")

    return "\n".join(report)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze X/Twitter bookmarks and generate a report"
    )
    parser.add_argument(
        "--output", "-o",
        default="bookmark_report.md",
        help="Output file path (default: bookmark_report.md)"
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        help="Maximum pages to fetch (limits API calls)"
    )

    args = parser.parse_args()

    # Fetch bookmarks
    bookmarks = fetch_bookmarks(max_pages=args.max_pages)

    if not bookmarks:
        print("No bookmarks found!", file=sys.stderr)
        sys.exit(1)

    # Analyze
    print("Analyzing bookmarks...", file=sys.stderr)
    analysis = analyze_bookmarks(bookmarks)

    # Generate report
    print("Generating report...", file=sys.stderr)
    report = generate_report(analysis, bookmarks)

    # Write to file
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"✅ Report saved to: {args.output}", file=sys.stderr)
    print(f"📊 Analyzed {analysis['total_bookmarks']} bookmarks", file=sys.stderr)


if __name__ == "__main__":
    main()
