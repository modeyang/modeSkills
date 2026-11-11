#!/usr/bin/env bash
# Find a public RSS feed and download its latest episode.
# Usage: bash fetch_episode.sh <podcast-name> [--output-dir DIR]
set -euo pipefail

usage() {
    echo "Usage: $0 <podcast-name> [--output-dir DIR]" >&2
    echo "Without --output-dir, files are written to a unique temporary directory." >&2
}

PODCAST_NAME="${1:-}"
shift || true
OUTPUT_DIR=""
if [[ -z "$PODCAST_NAME" || "$PODCAST_NAME" == -* ]]; then
    usage
    exit 2
fi
if [[ -z "$(printf '%s' "$PODCAST_NAME" | tr -d '[:space:]')" || "$PODCAST_NAME" =~ [[:cntrl:]] ]]; then
    echo "Error: podcast name must not contain line breaks or control characters." >&2
    exit 2
fi
while (($#)); do
    case "$1" in
        --output-dir)
            if (($# < 2)) || [[ -z "$2" ]]; then
                echo "Error: --output-dir requires a directory path." >&2
                usage
                exit 2
            fi
            OUTPUT_DIR="$2"
            shift 2
            ;;
        *)
            echo "Error: unknown argument: $1" >&2
            usage
            exit 2
            ;;
    esac
done

if [[ -z "$OUTPUT_DIR" ]]; then
    OUTPUT_DIR=$(mktemp -d "${TMPDIR:-/tmp}/xiaoyuzhou.XXXXXX") || {
        echo "Error: could not create a unique output directory." >&2
        exit 1
    }
else
    mkdir -p "$OUTPUT_DIR" || {
        echo "Error: could not create output directory: $OUTPUT_DIR" >&2
        exit 1
    }
fi
FEED_XML="$OUTPUT_DIR/podcast_feed.xml"
AUDIO_OUT="$OUTPUT_DIR/podcast_episode.m4a"
INFO_OUT="$OUTPUT_DIR/podcast_episode_info.txt"
SEARCH_JSON="$OUTPUT_DIR/.podcast_search.json"
AUDIO_URL_FILE="$OUTPUT_DIR/.podcast_audio_url"
echo "Output directory: $OUTPUT_DIR"
PROXY="${HTTPS_PROXY:-${https_proxy:-${HTTP_PROXY:-${http_proxy:-}}}}"
CURL=(curl --fail --silent --show-error)
if [[ -n "$PROXY" ]]; then CURL+=(-x "$PROXY"); fi

cleanup() { rm -f "$SEARCH_JSON" "$AUDIO_URL_FILE"; }
trap cleanup EXIT

echo "=== Step 1: Search Apple Podcasts for: $PODCAST_NAME ==="
SEARCH_TERM=$(python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1]))' "$PODCAST_NAME") || {
    echo "Error: could not encode podcast name for search." >&2
    exit 1
}
if ! "${CURL[@]}" -L "https://itunes.apple.com/search?term=${SEARCH_TERM}&media=podcast&country=CN&limit=5" -o "$SEARCH_JSON"; then
    echo "Error: podcast search failed; check network access and configured proxy." >&2
    exit 1
fi
FEED_URL=$(python3 - "$SEARCH_JSON" <<'PY'
import json
import sys
from urllib.parse import urlparse

try:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
except (OSError, UnicodeError, json.JSONDecodeError) as exc:
    sys.exit(f"Error: invalid Apple Podcasts search response: {exc}")
results = data.get("results") if isinstance(data, dict) else None
if not isinstance(results, list):
    sys.exit("Error: Apple Podcasts response has no results list.")
for item in results:
    if not isinstance(item, dict):
        continue
    url = item.get("feedUrl")
    parsed = urlparse(url) if isinstance(url, str) else None
    if parsed and parsed.scheme in ("http", "https") and parsed.netloc:
        print(url)
        break
else:
    sys.exit("Error: no valid HTTP(S) RSS feed URL found. Try another show name or provide a public feed.")
PY
) || exit 1

echo "=== Step 2: Download RSS feed ==="
if ! "${CURL[@]}" -L "$FEED_URL" -o "$FEED_XML"; then
    echo "Error: RSS download failed for $FEED_URL; check network access and configured proxy." >&2
    exit 1
fi

echo "=== Step 3: Validate RSS and select latest episode ==="
if ! python3 - "$FEED_XML" "$INFO_OUT" "$AUDIO_URL_FILE" <<'PY'
import sys
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

feed_path, info_path, audio_url_path = sys.argv[1:]
try:
    root = ET.parse(feed_path).getroot()
except (OSError, ET.ParseError) as exc:
    sys.exit(f"Error: could not parse RSS feed {feed_path}: {exc}")
channel = root.find("channel")
if channel is None:
    sys.exit("Error: RSS feed has no channel element.")
items = channel.findall("item")
if not items:
    sys.exit("Error: RSS feed contains no episodes.")
episode = items[0]
title = (episode.findtext("title") or "").strip()
enclosure = episode.find("enclosure")
audio_url = enclosure.get("url", "").strip() if enclosure is not None else ""
parsed = urlparse(audio_url)
if not title:
    sys.exit("Error: latest RSS episode has no title.")
if parsed.scheme not in ("http", "https") or not parsed.netloc:
    sys.exit("Error: latest RSS episode has no valid HTTP(S) enclosure URL (possibly premium-only).")
namespace = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"}
duration = (episode.findtext("itunes:duration", default="", namespaces=namespace) or "").strip() or "Unknown"
pub_date = (episode.findtext("pubDate") or "").strip() or "Unknown"
info = f"标题: {title}\n发布时间: {pub_date}\n时长: {duration}\n音频URL: {audio_url}\n"
try:
    with open(info_path, "w", encoding="utf-8") as f:
        f.write(info)
    with open(audio_url_path, "w", encoding="utf-8") as f:
        f.write(audio_url)
except OSError as exc:
    sys.exit(f"Error: could not write episode metadata: {exc}")
print(info, end="")
PY
then
    exit 1
fi

echo "=== Step 4: Download audio ==="
AUDIO_URL=$(cat "$AUDIO_URL_FILE") || {
    echo "Error: could not read validated audio URL." >&2
    exit 1
}
echo "Downloading audio (commonly 50–200 MB); progress is shown below."
if ! "${CURL[@]}" -L "$AUDIO_URL" -o "$AUDIO_OUT" --progress-bar; then
    echo "Error: audio download failed for $AUDIO_URL; check network access, proxy, and available disk space." >&2
    exit 1
fi

printf '\nDownloaded files:\n  RSS: %s\n  Audio: %s\n  Episode info: %s\n' "$FEED_XML" "$AUDIO_OUT" "$INFO_OUT"
printf 'Next: python3 scripts/transcribe.py %q %q\n' "$AUDIO_OUT" "$OUTPUT_DIR/podcast_transcript.txt"
