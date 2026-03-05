# MP Article Exporter API Documentation

Base URL: `https://down.mptext.top`

## Authentication

All API endpoints (except `/download`, `/authorinfo`, `/aboutbiz`) require authentication via:

- Header: `X-Auth-Key: your_api_key`
- Or Cookie: `auth-key=your_api_key`

**Note**: API key is obtained by logging into https://down.mptext.top via WeChat QR code. The key is linked to your session and expires when the session expires.

---

## 1. Search Accounts by Keyword

Search WeChat official accounts by name or keyword.

```http
GET /api/public/v1/account?keyword={keyword}&begin={begin}&size={size}
```

**Parameters:**

| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| keyword | string | Yes | - | Search keyword |
| begin | int | No | 0 | Start index (≥0) |
| size | int | No | 5 | Return count (max 20) |

**Response:**

```json
{
  "base_resp": {
    "ret": 0,
    "err_msg": "ok"
  },
  "total": 2,
  "list": [
    {
      "fakeid": "MzA3NzAyMzMyMA==",
      "nickname": "铁路12306",
      "alias": "CRTT12306",
      "round_head_img": "http://...",
      "service_type": 2,
      "signature": "欢迎您关注铁路12306...",
      "verify_status": 2
    }
  ]
}
```

---

## 2. Get Account by Article URL

Query account information from a WeChat article URL.

```http
GET /api/public/v1/accountbyurl?url={encoded_url}
```

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| url | string | Yes | Article URL (URL encoded) |

**Response:** Same format as search accounts.

---

## 3. Get Article List

Fetch historical articles from a specific account.

```http
GET /api/public/v1/article?fakeid={fakeid}&begin={begin}&size={size}
```

**Parameters:**

| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| fakeid | string | Yes | - | Account fakeid |
| begin | int | No | 0 | Start index (≥0) |
| size | int | No | 5 | Return count (max 20) |

**Response:**

```json
{
  "base_resp": {
    "err_msg": "ok",
    "ret": 0
  },
  "articles": [
    {
      "aid": "2247503214_1",
      "title": "我用ChatGPT AI Agent做了一个堆栈模拟器！",
      "cover": "https://mmbiz.qpic.cn/...",
      "link": "https://mp.weixin.qq.com/s/...",
      "digest": "",
      "update_time": 1753666492,
      "appmsgid": 2247503214,
      "itemidx": 1,
      "author_name": "轩辕之风",
      "create_time": 1753666493,
      "copyright_type": 1,
      "appmsg_album_infos": [
        {
          "id": "3457885223537541125",
          "title": "人工智能"
        }
      ],
      "is_deleted": false
    }
  ]
}
```

**Field Descriptions:**

| Field | Description |
|-------|-------------|
| aid | Article unique ID (appmsgid_itemidx) |
| title | Article title |
| cover | Cover image URL |
| link | Article URL |
| digest | Article summary/digest |
| update_time | Last update timestamp |
| create_time | Publish timestamp |
| appmsgid | Message ID |
| itemidx | Item index in message |
| author_name | Author name |
| copyright_type | Copyright type |
| is_deleted | Whether deleted |

---

## 4. Download Article Content

Download article content in various formats. **No API key required.**

```http
GET /api/public/v1/download?url={encoded_url}&format={format}
```

**Parameters:**

| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| url | string | Yes | - | Article URL (URL encoded) |
| format | string | No | html | Output format: html, markdown, text, json |

**Formats:**

- `html`: Full HTML with images
- `markdown`: Markdown format
- `text`: Plain text
- `json`: Structured JSON data

---

## 5. Query Account Author Info (Beta)

Query account author/subject information. **No API key required.**

```http
GET /api/public/beta/authorinfo?fakeid={fakeid}
```

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| fakeid | string | Yes | Account fakeid |

**Response:**

```json
{
  "base_resp": {
    "ret": 0
  },
  "identity_name": "上海市总工会",
  "is_verify": 2,
  "original_article_count": 262
}
```

---

## 6. Query Account Business Info (Beta)

Query detailed account business information. **No API key required.**

```http
GET /api/public/beta/aboutbiz?fakeid={fakeid}&key={optional_key}
```

**Parameters:**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| fakeid | string | Yes | Account fakeid |
| key | string | No | x-wechat-key from WeChat packet capture |

**Response:**

```json
{
  "base_resp": {
    "ret": 0
  },
  "data": {
    "intro": "做一个有存在意义的账号...",
    "wechat": "shengongshewx",
    "type": "其他组织",
    "org": "上海市总工会",
    "ip_wording": {
      "countryName": "中国",
      "provinceName": "上海"
    },
    "auth_3rd_list": [
      {
        "principal": "秀米",
        "appId": "wx19e904724550a41f"
      }
    ]
  }
}
```

---

## Error Codes

| ret | Description |
|-----|-------------|
| 0 | Success |
| -1 | Invalid API key or session expired |
| -2 | Rate limited |
| -3 | Invalid parameters |
| -4 | Resource not found |
| -5 | Server error |

---

## Rate Limits

- Free tier has rate limits
- Large volume users should consider private deployment
- API may become paid in the future
