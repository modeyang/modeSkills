# Fast path: server transcript

Use Xiaoyuzhou's available `opencli` integration when it can retrieve the episode's server transcript. This avoids downloading audio and running a local speech model.

## Steps

1. Read the episode ID from the final path segment of the provided `xiaoyuzhoufm.com/episode/...` URL. If the user provided only a show name, ask which episode they want or identify a specific episode first.
2. Check the episode metadata and confirm the title, show, and duration:

   ```text
   opencli xiaoyuzhou episode <episode-id> -f yaml
   ```

3. Request its transcript:

   ```text
   opencli xiaoyuzhou transcript <episode-id> --output <user-selected-location> -f yaml
   ```

   The transcript command returns transcript text plus status and segment metadata. Use the output location selected by the user; if no file is requested, present the result in the conversation/stdout. Do not send it to a wiki or start ingestion.

4. If the command reports that no server transcript is available, or this CLI is unavailable or not authorized in the current environment, use [manual fallback](manual-fallback.md). Do not seek or create credentials as part of this workflow.

## Summary

When asked, summarize the transcript with:

- Episode topic in one or two sentences.
- Main points with timestamps.
- Five to ten keywords.
- Two or three notable quotations with timestamps.

Keep the full transcript separate from the summary unless the user asks for both. Respect the chosen output location or return the result in stdout.
