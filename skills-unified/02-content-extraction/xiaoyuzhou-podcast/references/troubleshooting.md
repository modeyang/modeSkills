# Troubleshooting

| Symptom | Likely cause | Response |
|---|---|---|
| Server transcript unavailable | This episode may not have a transcript, or the CLI is not usable in the current environment. | Use the manual RSS fallback. Do not request, create, or expose credentials or private profile paths. |
| iTunes search has no matching show/feed | Show name variation, regional catalog availability, or no public RSS listing. | Try one alternate spelling or ask for an official RSS URL. Stop after three attempts at this step. |
| RSS request returns 403, HTML, or empty content | Network policy or feed host blocks the request; a redirect may not have been followed. | Follow redirects; use an already configured proxy if available. If still blocked, stop and report the response. |
| RSS item has no enclosure | Premium-only episode or non-standard feed. | Check another listed episode or ask for an official feed. Do not guess an audio URL. |
| Audio download is tiny or looks like HTML | A redirect or error page was saved instead of audio. | Verify HTTP result, follow redirects, and check the file before transcription. Avoid repeated downloads. |
| Transcription takes a long time | Local CPU transcription is resource-intensive; an 80-minute episode may take 15–30 minutes with `small`. | Warn before starting. Stop if the user declines. `medium` takes longer. |
| `faster_whisper` import fails | Dependency is not available in the selected Python environment. | Follow the user's environment installation policy, or stop. The included script may attempt an automatic install. |
| Transcript is empty or inaccurate | Poor source audio, unsupported content, or model quality. | Check the audio and transcript; report limitations. Do not claim a verified transcript if output is incomplete. |

## Handling failures

Stop after three failures within one step. Report the step, methods tried, observable error, and that human intervention is needed. Avoid repeated retries against a known SPA page or blocked endpoint.

## Output and ingestion

Keep transcript and summary output at the user's selected destination or stdout. Do not write to a wiki or trigger ingestion. wiki-ingestor owns any later ingestion requested separately.
