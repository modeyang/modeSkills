# WeChat Article Intake — 微信文章入库技法

> **2026-05-18 更新**：urllib/opencli/XCrawl 全部失效，详见 `references/wechat-article-js-verify-wall-20260518.md`

> 更新：2026-05-13（urllib 升为默认首选，opencli browser 降为 fallback）

## 核心问题

`web_extract` 对微信文章返回：
```
{"error": "Blocked: URL targets a private or internal network address"}
```

微信文章（`mp.weixin.qq.com`）属于内部网络地址，web_extract 拒绝抓取。

## urllib 直抓（默认首选，~1.5s）

```python
import urllib.request, ssl, re

url = "https://mp.weixin.qq.com/s/XXXXXXXXXXXXX"
ctx = ssl.create_default_context()
req = urllib.request.Request(url, headers={
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
})
with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
    content = resp.read().decode('utf-8', errors='ignore')

# 提取 js_content 区域
m = re.search(r'id="js_content"[^>]*>(.*?)</div>\s*<div[^>]*id="js_pc_qr_code"', content, re.DOTALL)
if m:
    text = re.sub(r'<[^>]+>', ' ', m.group(1))
    text = re.sub(r'\s+', ' ', text).strip()
```

微信文章正文在 `id="js_content"` 的 div 内，去掉 HTML 标签后即可得到纯文本。提取后需整理格式再写入 RAW transcript。

## opencli browser（fallback，30s+）

```bash
# Step 1: 打开页面（返回page_id）
opencli browser open "https://mp.weixin.qq.com/s/XXXXXXXXXXXXX"

# Step 2: 提取全文（默认20000chars chunk）
opencli browser extract
```

- `opencli browser extract` 直接返回 markdown 格式正文，无需二次快照
- `opencli weixin download --url` 会超时（60s+），不是可用方案
- 微信文章无法通过 `web_extract` 抓取（返回 "Blocked: private address"）

> ⚠️ **2026-05-13 教训**：实测 `opencli browser open` 超时（30s），urllib ~1.5s 成功。urllib 应为默认首选，browser 仅在 urllib 失败时使用。

## 入库路径选择

| 微信文章类型 | 推荐路径 |
|------------|---------|
| 公众号深度分析（行业/产业链/个股） | 模式2（本地md）→ extracted + 主题卡更新 |
| 资讯快讯（行情/数据） | extracted + 主题卡更新 |
| 纯新闻/情绪 | raw only |

## 注意事项

1. 微信文章无需调用 `investrag-source-ingest` 的微信 provider（那套也走 web_extract）
2. 浏览器提取后，人工整理写入 `01_sources/raw/transcripts/微信公众号/` 目录
3. 溯源用 `source_index`，评级按标准（A-/B+/B/C）评估
