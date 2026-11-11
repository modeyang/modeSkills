# Xiaoyuzhou Podcast

Standalone skill package for retrieving XiaoyuzhouFM episode metadata, using available server transcripts, and falling back to RSS audio plus local transcription.

## Contents

- `SKILL.md` — trigger conditions, workflow, boundaries, and hard stop.
- `references/fast-path.md` — server transcript workflow.
- `references/manual-fallback.md` — RSS and local transcription workflow.
- `references/troubleshooting.md` — failure diagnosis and escalation.
- `scripts/` — source helper scripts included for follow-up refinement in ticket #99.

## Use

Read `SKILL.md` first. Prefer a server transcript if the CLI is available and already authorized. If it is unavailable, use the manual fallback and warn about transcription time before running local transcription.

Deliver the requested transcript or summary to the location the user selects, or to stdout. This package does not ingest into a wiki; wiki-ingestor owns any separately requested later ingestion.

## Scripts

`fetch_episode.sh <podcast-name> [--output-dir DIR]` downloads the latest public RSS episode. Without an output directory, it creates a unique temporary directory; with one, it writes `podcast_feed.xml`, `podcast_episode.m4a`, and `podcast_episode_info.txt` there. It follows redirects and honors configured HTTP(S) proxy variables. Confirm the selected episode details before transcription.

`transcribe.py <audio-file> <transcript-path> [model-size]` writes only non-empty transcript output. Its `faster-whisper` dependency is declared in `requirements.txt`; the script reports when it is missing and never installs it automatically. `fetch_xiaoyuzhou.py <episode-url>` validates a Xiaoyuzhou episode URL and prints its episode ID.

No asset files are present in the source package. The included `LICENSE` preserves this repository's MIT license.
