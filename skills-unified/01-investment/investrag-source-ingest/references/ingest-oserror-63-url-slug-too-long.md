# investrag-source-ingest 实战问题记录

## 问题：URL过长导致文件名超限（OSError 63）

**触发条件**：处理完整抖音分享链接（含大量 query params）

**症状**：
```
OSError: [Errno 63] File name too long: 
'douyin-https-www-iesdouyin-com-share-video-7634760981424441577-region-cn-mid-...（整个URL转为slug后超过255字符）
```

**根因**：`ingest.py` 的 `_collision_safe_path` 函数将 `provider_id + request.source` 完整URL转为slug后超长

**解法（已验证）**：
不调用 ingest.py，直接用 video_id 作为文件名：
```bash
# 直接创建原始文件，文件名用 video_id
/Users/yanggenxing/INVESTRAG/01_sources/raw/transcripts/douyin_{video_id}.md

# extracted 文件名
/Users/yanggenxing/INVESTRAG/01_sources/extracted/asset_YYYYMMDD_博主名_标题_videoid.md
```

**判断标准**：
- URL slug 预计超过 200 字符 → 直接用 video_id 命名，跳过 ingest.py
- ingest.py 已报 OSError → 立即切换手动写入

## 问题：transcribe返回空输出

**症状**：`uv run video-parser transcribe --json douyin "URL"` 返回 exit 0 但 stdout 为空

**解法**：
1. 检查 results/ 目录是否有新文件（`ls -lt results/ | head`）
2. 直接 browser_navigate 视频页获取标题和标签
3. 基于标题+标签+搜索补充创建 Fallback 转写文件
4. 标注 `status: transcript_fallback`

## 问题：douyin-parser 符号链接不存在

**症状**：`~/.hermes/skills/.archive/douyin-parser` 路径不存在

**正确路径**：`~/.hermes/skills/media/douyin-parser/`

**注意**：之前误以为 `.archive/douyin-parser` 或 `openclaw-imports/` 是正确路径，实际 douyin-parser 在 `media/` 下

## 验证命令

```bash
# 验证 ingest.py 路径
ls ~/.hermes/skills/.archive/investrag-source-ingest/scripts/ingest.py

# 验证 douyin-parser 路径
ls ~/.hermes/skills/media/douyin-parser/.venv/bin/video-parser

# 验证转写结果目录
ls -lt ~/.hermes/skills/media/douyin-parser/results/ | head -3
```
