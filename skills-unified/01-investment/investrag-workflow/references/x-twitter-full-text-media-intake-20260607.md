# X/Twitter full-text + media intake fallback (2026-06-07)

## Trigger

Use this when `opencli twitter article <tweet_id> -f json` returns an empty array/empty stdout, but the URL is a normal public X/Twitter post.

## Pattern

1. Extract `<username>` and `<tweet_id>` from the URL.
2. Run timeline fallback:
   ```bash
   opencli twitter tweets <username> --limit 30 -f json > /tmp/<username>_tweets.json
   ```
3. Parse JSON and match the target `id` exactly. Do not rely on timestamp or text similarity.
4. Use the matched tweet's `text` as raw transcript if it is complete enough for investment analysis.
5. If `has_media: true`, download every URL in `media_urls[]` into `01_sources/raw/assets/` and list them in raw/extracted/source_index frontmatter.
6. OCR media only when the image contains incremental information not present in tweet text. If tweet text already contains the full article/analysis, media OCR is optional and should not block the workflow; mark the media as saved but not core evidence.
7. Continue normal Derive → Verify → Update → Signal → log.

## Pitfalls

- `article` returning empty does not mean the tweet is unavailable; `tweets` may still return the full post text plus media URLs.
- Do not fabricate OCR content if image OCR is unavailable. Save the asset and base the analysis only on extracted tweet text.
- Exact ID match is mandatory; timeline output includes neighboring tweets and same-author reposts.

## 2026-06-07 example

URL: `https://x.com/aiwangupiao/status/2063570428426403865?s=20`

- `opencli twitter article 2063570428426403865 -f json` returned empty.
- `opencli twitter tweets aiwangupiao --limit 30 -f json` returned the target tweet with 2518 characters of text and one media URL.
- The tweet text itself contained the complete一体化电感产业链拆解, so the workflow proceeded from text. The image was downloaded into raw assets and referenced, but not used as core evidence.
- Verification caught one mismatch: 原文“创智科技” queried as A股 returned “创识科技(300941)”; because name mismatched, it was left unverified and excluded from Signal targets.