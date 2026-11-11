---
name: xiaoyuzhou-podcast
description: Fetch, transcribe, and summarize XiaoyuzhouFM (小宇宙) podcast episodes. Use when the user shares a Xiaoyuzhou episode URL, asks for podcast content, transcription, or a summary. Prefer an available server transcript; use the RSS and local transcription fallback when unavailable. Not for other podcast platforms.
---

# Xiaoyuzhou Podcast

## Overview

Get episode metadata and transcript, then provide a structured summary when requested. Never write into a wiki or ingest content automatically. Put requested output in the user-selected location or stdout. **wiki-ingestor owns any later ingestion.**

## When to Use

Use for Xiaoyuzhou episode URLs, podcast lookup, transcription, or summaries. For other platforms, use their relevant workflow.

## Workflow

1. Extract the episode ID from the URL's final path segment and fetch its metadata.
2. Prefer the available Xiaoyuzhou server transcript. See [fast path](references/fast-path.md). If it is unavailable, use the [manual fallback](references/manual-fallback.md). For a specific episode URL, pass its extracted ID to the RSS helper; never substitute the latest item if that ID is absent.
3. Before local transcription, tell the user it can take 15–30 minutes for an 80-minute episode on CPU. Continue only if requested or accepted.
4. Summarize the transcript if requested. Deliver text to the user-selected location or stdout.
5. If one step fails three times, stop. Report attempted approaches and causes, mark that human help is needed, and wait.

## Boundaries

- Do not write to a wiki, trigger ingestion, or assume any wiki layout. wiki-ingestor handles a separately requested later ingestion.
- Do not assume credentials, profile directories, or private filesystem paths. If the server transcript path is unavailable, use the manual fallback.
- Ask before starting lengthy local transcription; honor a refusal or stop request.

## Verification Checklist

- Confirm the episode title and podcast before processing.
- Confirm transcript text is non-empty and output is delivered where requested.
- Report transcription limits or failures without repeatedly retrying.
