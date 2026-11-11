# Manual fallback: RSS and local transcription

Use this path when no server transcript is available or the fast-path CLI cannot be used. It needs `curl` and Python 3; local transcription also needs `faster-whisper`, model download space, and enough time and disk for the audio.

## Find and download an episode

1. Search Apple Podcasts/iTunes for the show and verify the matching show name and RSS feed with the user. iTunes Search usually works without a proxy. If it has no matching feed, stop and ask for a known RSS URL or another source.
2. Check with the user before downloading audio. Episodes commonly use 50–200 MB. The bundled helper's current behavior is:

   ```bash
   bash scripts/fetch_episode.sh "<podcast name>"
   ```

   For a specific Xiaoyuzhou episode URL, extract the requested ID and pass it to the helper:

   ```bash
   EPISODE_ID=$(python3 scripts/fetch_xiaoyuzhou.py "<episode URL>")
   bash scripts/fetch_episode.sh "<podcast name>" --episode-id "$EPISODE_ID"
   ```

   It picks the first search result with a valid HTTP(S) feed URL, then selects only an RSS item whose `guid`, `link`, or enclosure URL identifies the requested ID. If none matches, it fails without substituting the latest item. Use the no-ID command above only when no specific episode was requested; this preserves latest-episode behavior. The helper refuses to run if an expected output or intermediate file already exists in the output directory. Verify the selected show, episode title, date, duration, and audio URL in the output before continuing. Without `--output-dir`, the script writes intermediate and audio files to a unique temporary directory it prints at the end; pass `--output-dir DIR` to place them in a specific directory. If that behavior is unsuitable, do not run the helper; retrieve the selected RSS item and audio with user-approved commands and paths.
3. RSS or audio hosts may be blocked by the network. Use an already configured proxy only when the user/environment provides one. Follow redirects when fetching the feed or audio. If access remains blocked, stop and report it rather than repeatedly retrying.

## Transcribe locally

Before starting, tell the user that an 80-minute episode can take about 15–30 minutes on CPU. Do not begin without acceptance. Select the transcript output location with the user, then run:

```bash
python3 scripts/transcribe.py <audio-file> <user-selected-transcript-path> [tiny|small|medium|large]
```

The default model is `small`; `medium` can improve quality but takes longer. The script uses CPU/int8 and never installs `faster-whisper`; if the import is missing, install it through the user's chosen environment workflow or stop and do not run the helper. An empty transcript produces an error and no output file rather than fabricated content.

Review the transcript for non-empty text, timestamps, and obvious omissions. Provide the transcript or requested summary at the user's selected location, or stdout. There is no wiki write or automatic ingestion; wiki-ingestor owns any later ingestion requested separately.

## Hard stop

After three failures in the same step, stop. Summarize each attempted method and its failure, state that human assistance is needed, and wait. Do not work around a blocked or missing transcript with unbounded retries.
