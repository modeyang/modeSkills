---
name: investrag-source-ingest
description: 投资内容摄取适配层。接收 URL / 本地文件 / 图片，自动检测来源类型，调用对应 provider 完成转写/抓取/OCR，输出规范化的 raw transcript 到 INVESTRAG。纯 intake 层，不涉及 KB 写入。
version: 1.0
created: "2026-04-10"
updated: "2026-07-03"
---

# INVESTRAG Source Ingest（Intake 层）

## 角色定位

`investrag-source-ingest` 是 INVESTRAG 内容处理的 **Intake 层**，职责单一：

> 🠖 接收任何外部内容 → 🠖 转写/抓取/OCR → 🠖 输出 raw transcript 到 `01_sources/raw/`

它**不负责**内容评级、标推导、知识卡更新、Signal 创建、日志管理——这些是 `investrag-workflow`（KB 层）的职责。

```
investrag-source-ingest（Intake 层）       investrag-workflow（KB 层）
   URL / 文件 / 图片                           raw_path + metadata JSON
       │                                              │
       ▼                                              ▼
  检测来源                                        内容评级
  → douyin / wechat / x / xueqiu / rss / image     → Derive + Verify
  调用 provider                                    → extracted + source_index
  → video-parser / opencli / mmx-vision / ...      → KB 卡片更新
  ASR 纠错                                         → Signal 创建
  写 raw transcript                                → log / 飞书
       │
       ▼
  输出：{ raw_path, title, author, provider, ... }
```

## 支持的来源类型（Provider Registry）

| Provider ID | 来源 | 检测方式 | 转写方式 |
|------------|------|---------|---------|
| `douyin` | 抖音 `v.douyin.com/*` / `douyin.com/video/*` | 域名匹配 | `video-parser transcribe`（DASHSCOPE_API_KEY） |
| `weixin_article` | 微信公众号 `mp.weixin.qq.com/*` | 域名匹配 | `opencli web read` |
| `xueqiu_article` | 雪球 `xueqiu.com/*` | 域名匹配 | `opencli web read` → XCrawl |
| `x_twitter` | X/Twitter `x.com/*` / `t.co/*` | 域名匹配 | `opencli twitter article/tweets` |
| `bilibili` | B站 `bilibili.com/*` | 域名匹配 | `opencli` / `you-get` |
| `youtube` | YouTube `youtube.com/*` | 域名匹配 | `opencli summarize` / `yt-dlp` |
| `xiaohongshu` | 小红书 | 域名匹配 | `opencli` |
| `rss_feed` | RSS/Atom | 路径匹配 | `blogwatcher-cli` |
| `local_image` | 本地图片 `.png/.jpg/.webp/...` | 后缀匹配 | `tesseract -l chi_sim+eng --psm 6`（默认）/ `hermes vision_analyze`（复杂图） |
| `local_report` | 本地 `.md` 报告 | 后缀匹配 | 直接复制 |
| `generic_url` | 通用网页 | fallback | `opencli summarize` / `jina-reader` |

## I/O 契约

### 输入
```python
# 方式 A：CLI（生产环境）
python scripts/ingest.py \
  --source "https://v.douyin.com/Du5xdVj68wk/" \
  --source-hint douyin \
  --output-root "/Users/yanggenxing/INVESTRAG/01_sources/raw/transcripts"

# 方式 B：Python SDK（同一 repo 内调用）
from investrag_source_ingest.scripts.ingest import ingest_one
result = ingest_one(url, source_hint="douyin")
# result = SingleIngestResult(
#   raw_path=".../raw/transcripts/transcript_2026-07-03_投研笔记_人形机器人总览普及.md",
#   title="人形机器人总览普及",
#   author="投研笔记",
#   provider="douyin",
#   content_kind="text",
#   status="success"
# )
```

### 输出（SingleIngestResult）

| 字段 | 类型 | 说明 |
|------|------|------|
| `raw_path` | `Path` | 写入的 raw transcript 绝对路径 |
| `title` | `str` | 内容标题 |
| `author` | `str` | 作者/发布者 |
| `provider` | `str` | 来源类型（douyin/weixin_article/...） |
| `content_kind` | `str` | 内容类型（text/image/video） |
| `status` | `str` | 处理状态（success/partial_success/error） |
| `error_detail` | `str \| None` | 失败时的错误详情 |
| `asr_corrections` | `list[dict] \| None` | ASR 纠错对照表（如有） |

## 调用示例

### 抖音视频
```bash
python scripts/ingest.py \
  --source "https://v.douyin.com/Du5xdVj68wk/" \
  --source-hint douyin
# → raw/transcripts/transcript_2026-07-03_投研笔记_人形机器人总览普及.md
```

### 微信公众号文章
```bash
python scripts/ingest.py \
  --source "https://mp.weixin.qq.com/s/xxx" \
  --source-hint weixin_article
# → raw/transcripts/wechat_2026-07-03_标题.md
```

### 雪球文章
```bash
python scripts/ingest.py \
  --source "https://xueqiu.com/xxx" \
  --source-hint xueqiu_article
# → raw/transcripts/xueqiu_2026-07-03_标题.md
```

### X/Twitter 推文
```bash
python scripts/ingest.py \
  --source "https://x.com/user/status/123" \
  --source-hint x_twitter
# → raw/transcripts/x_123_user_标题.md
```

### 本地图片（OCR）
```bash
# 默认：tesseract（本地，最快）
python scripts/ingest.py \
  --source "/path/to/微信图片_20260703.png" \
  --source-hint local_image
# → raw/transcripts/asset_0300_微信图片_20260703.md

# 更多 OCR 方案见：../investrag-workflow/references/ocr-tool-alternatives.md
```

### 自动检测来源
```bash
# 不加 --source-hint，自动匹配域名
python scripts/ingest.py \
  --source "https://v.douyin.com/Du5xdVj68wk/"
# → 自动识别为 douyin provider
```

## 从 investrag-workflow 调用

```python
# investrag-workflow/scripts/run_workflow.py

from investrag_source_ingest.scripts.ingest import ingest_one

def run_workflow(source: str, source_hint: str | None = None):
    # Step 0: Intake（委托给 source-ingest）
    raw_result = ingest_one(source, source_hint=source_hint)
    if raw_result.status == "error":
        raise RuntimeError(f"Intake failed: {raw_result.error_detail}")
    
    # Step 1-6: KB 处理
    raw_path = raw_result.raw_path
    # ... 内容评级、Derive、Verify、Update、Signal、Log
```

## 已知问题

### douyin provider `--env-file` 失效（已修复 2026-07-05）

~~`ingest.py` 使用 `uv run --env-file .env` 时，`DASHSCOPE_API_KEY` 在部分上下文（cron/subagent/execute_code）中不会传入子进程。~~

**已修复**：改为 `bash -c` 内联注入，三级降级读取：
1. `~/.hermes/skills/media/douyin-parser/.env`（skill 专用）
2. `~/.hermes/.env`（全局 backup）
3. `os.environ["DASHSCOPE_API_KEY"]`（系统环境变量）

### douyin 无降级策略（2026-07-05）

transcribe 失败后**不再降级**到 parse/opencli/generic_url。这些降级路径只能拿到标题和话题标签，内容失真，会导致下游 investrag-workflow 基于残缺内容做错误判断。

失败时行为：
1. 快速 parse 获取标题/作者（无需 API key）
2. 写入 `failed_douyin.json`（结构化失败记录，位于 skill 根目录）
3. 抛出 `RuntimeError`，停止入库

```json
// failed_douyin.json 结构
[{
  "url": "https://v.douyin.com/xxx/",
  "title": "视频标题",
  "author": "作者",
  "error": "Connection timed out after 90s",
  "failed_at": "2026-07-05T04:01:48Z",
  "retry_count": 0,
  "last_retry_at": null,
  "status": "pending"
}]
```

Harness Agent 审计：读 `failed_douyin.json` → 过滤 `status: pending` → 修复后重跑 ingest。成功后更新 `status: resolved`。

### 抖音 WAF 间歇性拦截
`douyin-monitor` SKILL.md 记录了详细的 WAF 拦截模式和两段式解法。

## References

- KB 层入口：`../investrag-workflow/SKILL.md`
- provider 注册表：`scripts/providers.py`
- provider 扩展指南：`../investrag-source-ingest-provider/SKILL.md`
