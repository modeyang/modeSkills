# 雪球文章 Intake（2026-05-18 更新）

## 结论

雪球文章抓取优先使用 `opencli web read`，XCrawl 作为 fallback。

## 方式一：opencli web read（首选，2026-05-18 验证成功）

```bash
opencli web read --url "https://xueqiu.com/1365949829/388757092"
```

- stdout 返回元信息：`{title, author, status, size, saved}`
- 内容写入 `{agent_knb目录}/web-articles/{标题}/{标题}.md`
- **实际路径**：`/Users/yanggenxing/agent_knb/web-articles/`（`~/.hermes/web-articles/` 是旧版/错误描述）
- 内容长度：16-18KB（XCrawl 仅 218 字节）
- ⚠️ **路径陷阱**：文件保存到 `agent_knb/web-articles/`，而非 `~/.hermes/web-articles/`。如果 `find ~/.hermes/web-articles` 找不到文件，立即搜索 `agent_knb/web-articles`

## 方式二：XCrawl（fallback）

`web_extract` 对 xueqiu.com 返回 Blocked，必须走 XCrawl：

```bash
curl -sS -X POST "https://run.xcrawl.com/v1/scrape" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $APIKEY" \
  -d '{
    "urls": ["https://xueqiu.com/1365949829/388757092"],
    "js_render": {"enabled": true, "wait_until": "networkidle"}
  }'
```

> ⚠️ XCrawl 单独使用 `js_render:{enabled:true}` 对雪球返回内容极少（218字节），`opencli web read` 效果更好。

## 内容读取

```python
import os, json

# 写文件到临时位置再解析（不用管道，大 JSON 会截断）
os.system('curl -sS ... > /tmp/xueqiu_article.json')
with open('/tmp/xueqiu_article.json') as f:
    d = json.load(f)

markdown = d.get('data', {}).get('markdown', '')
print(f"Length: {len(markdown)}")
```

## 历史方案（已过时）

- `opencli browser open` + `extract` — 超时，不推荐
- 直接 urllib — 雪球需要登录 cookie，不推荐
