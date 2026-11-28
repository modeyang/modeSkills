# 雪球文章 Trim 起点 + 命名规范 + XCrawl 路径选择（2026-06-05 实测）

## 场景

雪球链接（`https://xueqiu.com/{user_id}/{article_id}`）作为 INVESTRAG 输入源。
XCrawl 抓取后返回的 markdown 包含雪球首页的导航/股票代码链接/讨论区/热股榜/常见问题等大量噪音，**必须 trim 到 `# 标题` 起始位置**。

## XCrawl 调用模式

```bash
ARTICLE_URL="https://xueqiu.com/9951187724/392952918"
APIKEY=$(node -e "console.log(JSON.parse(require('fs').readFileSync(process.env.HOME+'/.xcrawl/config.json','utf8')).apiKey)")

# 文件式响应（不要用 $() 管道，JSON 大会截断）
curl -sS -X POST "https://run.xcrawl.com/v1/scrape" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer ${APIKEY}" \
  -d "{\"url\":\"${ARTICLE_URL}\",\"mode\":\"sync\",\"output\":{\"formats\":[\"markdown\"]},\"js_render\":{\"enabled\":true,\"wait_until\":\"networkidle\"}}" \
  -o /tmp/xueqiu_resp.json
```

**关键参数**：
- `mode: "sync"`（不是 async，async 返回 null scrape_id）
- `js_render: {enabled: true, wait_until: "networkidle"}`（必须！无 js_render 时 WAF 编码 renderData，markdown 长度 ≈ 0）
- API key 字段名是 `apiKey` 不是 `XCRAWL_API_KEY`

## 解析 + Trim

```python
import json

with open("/tmp/xueqiu_resp.json") as f:
    d = json.load(f)

# 响应结构：{"status": "success", "data": {"markdown": "..."}, "metadata": {...}}
md = d["data"]["markdown"]

# 1. 检查 markdown 长度（< 1000 字符 → WAF 拦截失败）
if len(md) < 1000:
    print(f"❌ WAF 拦截，markdown 长度仅 {len(md)}")
    # 需要切换 browser 或换 IP

# 2. Trim 到 # 标题 起始位置（避免保存雪球首页导航）
title_idx = md.find("# ")
if title_idx > 0:
    md = md[title_idx:]
# 实际案例：原 14438 字符 → trim 后 13659 字符（去掉 779 字符首页导航）

# 3. 写入 raw transcript
import os
from datetime import datetime
TS = datetime.now().strftime("%Y%m%d%H%M%S")
raw_path = f"/Users/yanggenxing/INVESTRAG/01_sources/raw/transcripts/{TS}_xueqiu_{article_id}_{title_slug}.md"
with open(raw_path, "w") as f:
    f.write(md)
```

## 命名规范

```
{TS}_xueqiu_{article_id}_{标题slug}.md
```

**字段含义**：
- `TS`: YYYYMMDDHHMMSS（24小时制，python `datetime.now().strftime("%Y%m%d%H%M%S")`）
- `article_id`: 雪球文章 ID（URL 末段数字），保证唯一性
- `标题slug`: 简短英文/中文摘要（30字符内），不要含特殊字符

**实例**：
```
20260605002440_xueqiu_392952918_Alphabet_2026Q1_特别电话会议_中文翻译.md
```

**extracted 命名**（与 raw 区别）：
```
{TS}_xueqiu_{article_id}_{标题slug}_extracted.md
```

**source_index 命名**：
```
{YYYY-MM-DD}_xueqiu_{article_id}_{标题slug}.md
```

**Signal 命名**（B+/A- 级）：
```
{YYYY-MM-DD}_xueqiu_{article_id}_{标题slug}_{tier}.md
```

## XCrawl 失败模式（参考 xueqiu-article-extract 技能）

| 失败模式 | 根因 | 防御 |
|---------|------|------|
| markdown 长度 ≈ 0 | WAF 编码 renderData | 加 `js_render: {enabled: true}` |
| `scrape_id: null` | async 模式 bug | 改 sync 模式 |
| `Blocked: URL targets a private or internal network` | web_extract 拦截 | 直接 XCrawl，不要 web_extract |
| `XCrawl screenshot returns 70 bytes` | 雪球屏蔽截图 | 正常现象，markdown 仍可提取 |

## 信号识别（标题快速评级）

雪球文章的标题格式通常揭示内容深度：

| 标题模式 | 评级 | 处理 |
|---------|------|------|
| "XXX电话会议内容汇总" | A- | 完整 investrag-workflow（本次案例） |
| "XXX深度研究" / "XXX投资逻辑分析" | A | 完整工作流 + 五维分析 |
| "XXX产业链梳理" | A- | 完整工作流 |
| "XXX涨价潮" / "XXX风口" | B+ | 完整工作流 |
| "今天加仓XXX" / "今日盘面复盘" | C | 仅 raw + log |

## 本次案例（2026-06-05）

- **链接**: https://xueqiu.com/9951187724/392952918
- **作者**: MZInvest商业和投资
- **标题**: 谷歌特别电话会：探讨人工智能驱动的增长、基础设施投资与战略重点领域（我们要钱来了）
- **XCrawl 响应大小**: 30110 bytes
- **Trim 前**: 14438 字符（含首页导航 779 字符）
- **Trim 后**: 13659 字符
- **最终 raw 大小**: 27076 bytes（utf-8 编码后）

**Signal 评级**: A-（官方权威 Capex 指引 + 股权融资 + A股映射 25 只标的三梯队）

## 验证清单

- [ ] `len(md) > 1000`（避免 WAF 拦截）
- [ ] `md[0:100]` 包含 `# 标题` 起始（已 trim）
- [ ] `raw_path` 不含 `/` / 特殊字符（unix 文件名合法）
- [ ] 命名包含 article_id（保证唯一性）
- [ ] 落盘后 `os.path.getsize(raw_path) > 10000`（避免空文件）
