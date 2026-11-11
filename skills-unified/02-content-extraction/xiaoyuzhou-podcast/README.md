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

## Optional agent profile

The podcast skill stays out of every default profile. To include it in a dry-run deployment explicitly, run `python3 scripts/skill_harness.py deploy plan --target default --profile agent/xiaoyuzhou-podcast`. This opt-in profile extends `agent/global` and adds only `mode/xiaoyuzhou-podcast`; review the plan and conflicts before any separate apply command.

## Scripts

`fetch_episode.sh <podcast-name> [--episode-id ID] [--output-dir DIR]` downloads the latest public RSS episode when no ID is given. For a specific Xiaoyuzhou episode, get the ID with `python3 scripts/fetch_xiaoyuzhou.py <episode-url>` and pass it as `--episode-id ID`; only an RSS item whose `guid`, `link`, or enclosure URL identifies that ID is selected, and no match is an error. It refuses if any expected output or intermediate already exists in the selected output directory. Without an output directory, it creates a unique temporary directory. It follows redirects and honors configured HTTP(S) proxy variables. Confirm the selected episode details before transcription.

`transcribe.py <audio-file> <transcript-path> [model-size]` writes only non-empty transcript output. Its `faster-whisper` dependency is declared in `requirements.txt`; the script reports when it is missing and never installs it automatically. `fetch_xiaoyuzhou.py <episode-url>` validates a Xiaoyuzhou episode URL and prints its episode ID.

No asset files are present in the source package. The included `LICENSE` preserves this repository's MIT license.
