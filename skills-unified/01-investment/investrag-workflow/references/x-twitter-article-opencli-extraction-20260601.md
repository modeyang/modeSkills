# X/Twitter URL — opencli twitter article 提取法（2026-06-01 确认）

## 标准流程

当用户提供 `https://x.com/<username>/status/<tweet_id>` 格式的链接时：

```bash
# ✅ 首选：直接用 tweet ID 提取完整内容（无需登录）
opencli twitter article <tweet_id> -f json 2>/dev/null | python3 -c "
import json, sys
d = json.load(sys.stdin)
if d:
    print(d[0].get('content', 'NO CONTENT'))
else:
    print('EMPTY')
"

# ✅ Fallback：tweets 时间线匹配（当 article 无结果时）
opencli twitter tweets <username> --limit 20 -f json 2>/dev/null | python3 -c "
import json, sys
data = json.load(sys.stdin)
for t in data:
    tid = str(t.get('id',''))
    text = t.get('text','')[:200]
    print(f'ID: {tid}'); print(f'Text: {text}'); print('---')
"
```

## 适用场景

| 场景 | 工具 | 说明 |
|------|------|------|
| 长文推文（公众号/报告） | `opencli twitter article <id>` | 直接获取完整正文 |
| 含图片的推文 | `opencli twitter tweets` + `media_urls[]` | 从 media_urls 取 PBS 图片 URL → `curl -sL` 下载 → `mmx vision describe` OCR |
| 推文含平台内短链（t.co/XXX） | 解链后重试 `opencli twitter tweets` | 短链展开后再匹配 ID |

## 本次案例

- URL: `https://x.com/AStockLink/status/2061052340367749624`
- 提取: `opencli twitter article 2061052340367749624`
- 结果: ✅ 成功返回长江电子杨洋团队关于精测电子的研报全文（约500字）
- 评级: B+

## 与 web_extract 的区别

| 工具 | x.com 行为 | 适用性 |
|------|-----------|--------|
| `web_extract` | 返回 `Blocked` | ❌ 对 x.com 无效 |
| `opencli twitter article` | 直接拉取正文 | ✅ 首选 |
| `opencli twitter tweets` | 时间线 JSON | ✅ tweet ID fallback |

## 文件命名约定

从 X/Twitter 提取的内容入库时：

- **raw transcript**: `x_{tweet_id}_{author}_{标题}_{YYYYMMDD}.md`
- **extracted**: `x_{tweet_id}_{author}_{标的}_extracted.md`
- **source_index**: `x_{tweet_id}_{author}.md`

示例（本案）：
```
01_sources/raw/transcripts/x_AStockLink_长江电子_精测电子_20260531.md
01_sources/extracted/x_2061052340367749624_AStockLink_精测电子_extracted.md
01_sources/source_index/x_2061052340367749624_AStockLink.md
```

## 已知限制

- `opencli twitter article` 需要有效的 cookie 认证（非 X API key）
- 部分私密推文无法提取
- 视频类推文只返回文本，不含视频内容