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

## Script notes

`fetch_episode.sh` currently writes intermediate feed, episode, and info files under `/tmp` and can replace those files on a later run. `transcribe.py` takes an explicit transcript output path; its `faster-whisper` dependency is declared in `requirements.txt`, and it reports a missing install without installing packages itself. Review these source behaviors before running scripts in a constrained environment; ticket #99 will refine the helpers.

No asset files are present in the source package. The included `LICENSE` preserves this repository's MIT license.
