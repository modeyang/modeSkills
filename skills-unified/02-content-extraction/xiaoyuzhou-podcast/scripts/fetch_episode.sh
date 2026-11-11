#!/usr/bin/env bash
# fetch_episode.sh — Steps 1-4: Find RSS URL → Download XML → Parse latest episode → Download audio
# Usage: bash fetch_episode.sh "<podcast-name>"
# Example: bash fetch_episode.sh "忽左忽右"
#
# Output files:
#   /tmp/podcast_feed.xml           RSS XML
#   /tmp/podcast_episode.m4a       Latest episode audio
#   /tmp/podcast_episode_info.txt  Title / duration / audio URL

set -euo pipefail

PODCAST_NAME="${1:-}"
PROXY="${HTTP_PROXY:-}"
FEED_XML="/tmp/podcast_feed.xml"
AUDIO_OUT="/tmp/podcast_episode.m4a"
INFO_OUT="/tmp/podcast_episode_info.txt"

if [[ -z "${PODCAST_NAME}" ]]; then
    echo "Usage: $0 <podcast-name>"
    echo "Example: $0 忽左忽右"
    exit 1
fi

echo "=== Step 1: iTunes Search API (direct, no proxy) ==="
SEARCH_RESULT=$(curl -s "https://itunes.apple.com/search?term=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote('${PODCAST_NAME}'))")&media=podcast&country=CN&limit=5")

echo "Search results:"
echo "${SEARCH_RESULT}" | python3 -c "
import json, sys
data = json.load(sys.stdin)
results = data.get('results', [])
if not results:
    print('No results found.')
    exit(1)
for i, r in enumerate(results):
    print(f\"  [{i}] {r['collectionName']} -> {r.get('feedUrl', 'N/A')}\")
"

FEED_URL=$(echo "${SEARCH_RESULT}" | python3 -c "
import json, sys
data = json.load(sys.stdin)
results = data.get('results', [])
for r in results:
    url = r.get('feedUrl', '')
    if url:
        print(url)
        break
")

if [[ -z "${FEED_URL}" ]]; then
    echo "❌ No RSS Feed URL found for podcast「${PODCAST_NAME}」."
    exit 1
fi

echo ""
echo "✅ Found RSS Feed: ${FEED_URL}"

echo ""
echo "=== Step 2: Download RSS XML ==="
curl ${PROXY:+-x "${PROXY}"} -L "${FEED_URL}" -o "${FEED_XML}" --silent --show-error
echo "✅ RSS downloaded: $(wc -c < "${FEED_XML}") bytes"

echo ""
echo "=== Step 3: Parse latest episode ==="
python3 - <<'PYEOF'
import xml.etree.ElementTree as ET

FEED_XML = "/tmp/podcast_feed.xml"
INFO_OUT  = "/tmp/podcast_episode_info.txt"

tree = ET.parse(FEED_XML)
root = tree.getroot()
ns = {'itunes': 'http://www.itunes.com/dtds/podcast-1.0.dtd'}

channel = root.find('channel')
items   = channel.findall('item')

if not items:
    print("❌ No episodes found in RSS.")
    exit(1)

latest     = items[0]
title      = latest.find('title').text or "Unknown"
enclosure  = latest.find('enclosure')
audio_url  = enclosure.get('url') if enclosure is not None else None
dur_el     = latest.find('itunes:duration', ns)
duration   = dur_el.text if dur_el is not None else "Unknown"
pub_date   = latest.findtext('pubDate', default='Unknown')

if not audio_url:
    print("❌ No audio URL in latest episode (may be premium-only).")
    exit(1)

info = f"""标题: {title}
发布时间: {pub_date}
时长: {duration}
音频URL: {audio_url}
"""
print(info)
with open(INFO_OUT, "w", encoding="utf-8") as f:
    f.write(info)
with open("/tmp/_podcast_audio_url.txt", "w") as f:
    f.write(audio_url)
PYEOF

echo ""
echo "=== Step 4: Download audio ==="
AUDIO_URL=$(cat /tmp/_podcast_audio_url.txt)
echo "Audio URL: ${AUDIO_URL}"
echo "⚠️  Downloading ~50-200MB, please wait..."
curl ${PROXY:+-x "${PROXY}"} -L "${AUDIO_URL}" -o "${AUDIO_OUT}" --progress-bar

echo ""
echo "✅ All done!"
echo "   RSS XML     : ${FEED_XML}"
echo "   Audio      : ${AUDIO_OUT}"
echo "   Info       : ${INFO_OUT}"
echo ""
echo "Next: python3 scripts/transcribe.py ${AUDIO_OUT} /tmp/podcast_transcript.txt"
