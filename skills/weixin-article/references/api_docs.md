# WeChat Official Account Article Export API Reference

**Base URL:** `https://down.mptext.top`

**Documentation:** https://down.mptext.top/dashboard/api

## Authentication

All API endpoints (except where noted) require authentication via API key.

**Methods to provide auth key:**
1. Custom request header `X-Auth-Key`
2. Cookie named `auth-key`

**Getting the key:**
- Login at https://down.mptext.top via QR code scan
- Key is automatically refreshed and integrated with website login
- Key expires when website session expires

**Note:** API access is currently free but may become paid in the future. For high-volume usage, consider private deployment.

---

## API Endpoints

### 1. Search Account by Keyword

Search for WeChat Official Accounts by name or keyword.

**Endpoint:** `GET /api/public/v1/account`

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| keyword | String | Yes | - | Search keyword (account name) |
| begin | Int | No | 0 | Start index (>= 0) |
| size | Int | No | 5 | Result count (max: 20) |

**Example:**
```bash
curl -H "X-Auth-Key: YOUR_KEY" \
  "https://down.mptext.top/api/public/v1/account?keyword=技术&begin=0&size=10"
```

---

### 2. Search Account by Article URL

Find the account that published a specific article.

**Endpoint:** `GET /api/public/v1/accountbyurl`

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| url | String | Yes | Article URL |

---

### 3. Get Article List

Retrieve historical articles from a WeChat Official Account.

**Endpoint:** `GET /api/public/v1/article`

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| fakeid | String | Yes | - | WeChat Official Account ID |
| begin | Int | No | 0 | Start index (>= 0) |
| size | Int | No | 5 | Message count (max: 20) |

**Note:** One "message" may contain multiple articles.

---

### 4. Download Article Content

Download article content in various formats.

**Endpoint:** `GET /api/public/v1/download`

**Authentication:** NOT required

**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| url | String | Yes | - | Article URL (URL-encoded) |
| format | String | No | html | Output format: `html`, `markdown`, or `text` |

**Example:**
```bash
curl "https://down.mptext.top/api/public/v1/download?url=https%3A%2F%2Fmp.weixin.qq.com%2Fs%2FXXX&format=markdown"
```

---

### 5. Get Author Information

Query WeChat Official Account owner information.

**Endpoint:** `GET /api/public/beta/authorinfo`

**Authentication:** NOT required

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| fakeid | String | Yes | WeChat Official Account ID |

---

### 6. Get Business Entity Information

Query WeChat Official Account business entity information.

**Endpoint:** `GET /api/public/beta/aboutbiz`

**Authentication:** NOT required

**Parameters:**
| Name | Type | Required | Description |
|------|------|----------|-------------|
| fakeid | String | Yes | WeChat Official Account ID |
| key | String | No | x-wechat-key from WeChat packet capture |

---

## Common fakeid Source

The `fakeid` (account ID) is typically obtained from:
1. Search account results (API endpoint 1 or 2)
2. WeChat article URL parameters
3. WeChat app packet capture

---

## Response Format

All endpoints return JSON. Check response for success/error status.

Example success response structure:
```json
{
  "code": 0,
  "message": "success",
  "data": { ... }
}
```

---

## Rate Limits

- Maximum `size` parameter is 20 for list endpoints
- Implement pagination using `begin` parameter
- Consider rate limiting for high-volume requests

---

## Error Handling

Common HTTP status codes:
- `200`: Success
- `401`: Authentication failed/invalid key
- `429`: Rate limit exceeded
- `500`: Server error

Always check response status and handle errors appropriately.
