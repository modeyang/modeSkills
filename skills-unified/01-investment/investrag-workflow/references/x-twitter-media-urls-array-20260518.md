# X/Twitter media_urls Array Pattern (2026-05-18)

## Discovery

When using `opencli twitter tweets <username> --limit N -f json`, each tweet dict contains:

```json
{
  "id": "2056077808238260423",
  "text": "...",
  "has_media": true,
  "media_urls": [
    "https://pbs.twimg.com/media/HIimy2nagAAfz9J.jpg"
  ]
}
```

## Key Insight

- `has_media: true` only tells you media exists
- The **actual image URLs** are in the `media_urls[]` array
- This array is returned directly in the JSON from `tweets` command — no need for a separate API call

## Workflow

```bash
# 1. Get tweets
opencli twitter tweets <username> --limit 20 -f json > /tmp/tweets.json

# 2. Parse JSON, find target tweet ID
python3 -c "
import json, sys
data = json.load(open('/tmp/tweets.json'))
for t in data:
    if str(t.get('id')) == 'TARGET_ID':
        print('FOUND')
        print('media_urls:', t.get('media_urls', []))
        break
"

# 3. Download image from media_urls[0]
curl -sL "https://pbs.twimg.com/media/XXX.jpg" -o /tmp/image.jpg

# 4. OCR with mmx vision
timeout 45 mmx vision describe --image /tmp/image.jpg --prompt "..." 2>&1 | \
  python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('content','NO CONTENT'))"
```

## Why media_urls is better than has_media

| Field | What it tells you | What it doesn't tell you |
|-------|------------------|------------------------|
| `has_media` | Boolean — media present? | Nothing about the actual URL |
| `media_urls[]` | Full PBS image URLs | Nothing else needed |

## Reference

- Parent skill: `investrag-workflow`
- Related ref: `references/x-twitter-image-tweet-extraction-20260517.md` (earlier approach, predates `media_urls` discovery)