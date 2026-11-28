# Douyin 视频转写：video-parser 正确调用方式（2026-05-18 实测）

## video-parser CLI 两种调用方式

### 方式A：cd 到 skill 目录 + uv run（推荐）

```bash
cd ~/.hermes/skills/media/douyin-parser
DASHSCOPE_API_KEY=$(bash -c 'source ~/.config/openclaw/env 2>/dev/null; echo $DASHSCOPE_API_KEY') \
uv run video-parser parse --json douyin "https://v.douyin.com/xxx/"
```

### 方式B：delegate_task 委托 subagent（适合长时间转写）

当主 session 需要避免阻塞时，派生 subagent 执行 parse + transcribe。

**⚠️ subagent 任务 prompt 必须指定正确的 skill 目录路径**：

```
正确的 skill 目录：~/.hermes/skills/media/douyin-parser/
错误的常见写法：~/.hermes/skills/douyin-parser/（不存在）
```

**subagent prompt 模板**：
```bash
cd ~/.hermes/skills/media/douyin-parser
DASHSCOPE_API_KEY=<key> uv run video-parser parse --json douyin "<URL>"
# 然后
DASHSCOPE_API_KEY=<key> uv run video-parser transcribe douyin "<URL>"
```

**⚠️ subagent 输出路径陷阱**：
- subagent 默认写入 `agent_knb/workspace/` 而非 `INVESTRAG/`
- 必须从 `agent_knb/workspace/` 读取转写结果，再手动移动到 `INVESTRAG/01_sources/raw/transcripts/`
- 正确转写文件命名：`douyin_{video_id}_{作者}_{标题关键词}.md`

## 转写验证

```bash
# 检查文件是否生成（非空）
wc -c ~/INVESTRAG/01_sources/raw/transcripts/douyin_{id}_*.md

# 验证内容是转写而非 JSON 错误
head -5 ~/INVESTRAG/01_sources/raw/transcripts/douyin_{id}_*.md
# 正常转写：前几行是 # 标题、## 完整转写文本
# 失败响应：前几行是 HTML 或 JSON error
```

## DASHSCOPE_API_KEY 缺失时的 Fallback（2026-05-22 实测）

当 `video-parser transcribe` 报错 `❌ 未设置环境变量 DASHSCOPE_API_KEY` 时，使用本地 `whisper` CLI 替代：

### Step 1: 获取视频直链
```bash
~/.hermes/skills/media/douyin-parser/.venv/bin/video-parser parse douyin "https://www.douyin.com/video/7641121522845857774" --json
# 返回 JSON 中含 "url": "https://aweme.snssdk.com/aweme/v1/play/?video_id=..."
```

### Step 2: 下载视频
```bash
curl -sL -o /tmp/douyin_video.mp4 "https://aweme.snssdk.com/aweme/v1/play/?video_id=...&ratio=720p&line=0"
ls -lh /tmp/douyin_video.mp4  # 确认文件大小（非空）
```

### Step 3: whisper 本地转写
```bash
whisper "/tmp/douyin_video.mp4" --model tiny --language Chinese --output_format txt --output_dir /tmp/
cat /tmp/douyin_video.txt | head -20
```

**已知限制**：whisper CPU模式转写13MB视频需约5分钟，超时阈值建议300s。

## Fallback 4：browser_navigate 直接抓Douyin页面章节要点（2026-05-22 实测）

当 `video-parser` 不存在 + `opencli web read` 失败时，可用 `browser_navigate` 直接访问 Douyin 视频页面，提取**章节要点**（页面已结构化呈现，无需转写）。

```bash
# Step 1：用 browser_navigate 直接打开视频页（无需登录）
browser_navigate("https://www.douyin.com/video/7642342972378381233")

# Step 2：从页面 accessibility tree 中提取章节要点和标题/作者信息
# 页面包含结构化字段：
#   - heading: 视频标题（含话题标签）
#   - 作者：楼半城
#   - 发布时间：2026-05-21 21:53
#   - 章节要点（StaticText）：完整的定性分析摘要
```

**适用场景**：视频为公开内容（无需登录即可访问）、内容已结构化在页面DOM中、章节要点足够支撑B+/B级定性分析。

**已验证有效**：楼半城「长电科技 vs 通富微电」视频（ID: 7642342972378381233），页面返回完整章节要点。

**提取后处理**：章节要点写入 `raw` + `extracted` 笔记，评级B+级可入库但Signal=NO（有框架无数据）。

## 已知问题

1. video-parser CLI 不在 PATH：必须用完整路径
2. DASHSCOPE_API_KEY 缺失：用 whisper 本地 fallback（见上方）
3. subagent 转写超时：600s 内可能未完成，建议主会话直接用 whisper fallback
4. `browser_navigate` 对需登录的专属会员视频无效（返回空页面），此时需降级到 `opencli web read` 抓缓存文章
