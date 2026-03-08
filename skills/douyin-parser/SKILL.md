---
description: 抖音链接解析与语音识别工具。解析抖音分享链接获取无水印视频或图文资源，或提取视频中的语音文字内容。使用时需要 DASHSCOPE_API_KEY 环境变量已配置。
authors: [YangGenxing]
version: 1.0.0
keywords: [douyin, tiktok, video, parser, speech-recognition]
---

# douyin-parser

本 Skill 提供抖音链接解析和语音识别功能，基于 video-parser MCP 服务。

## 功能

1. **视频解析** - 使用 `parse_douyin_link` 获取无水印视频下载地址
2. **图文解析** - 使用 `parse_douyin_link` 获取图文内容和图片链接
3. **语音识别** - 使用 `extract_douyin_text` 提取视频语音文字

## 使用方式

### 解析视频/图文链接

输入一个抖音分享链接，调用 MCP 工具解析：

```
输入: 抖音分享链接或包含链接的文本
调用: mcp__video-parser__parse_douyin_link
输出: JSON格式，包含 platform, video_id, caption, url 等字段
```

### 提取语音文字

输入一个抖音视频链接，提取视频中的语音内容：

```
输入: 抖音视频链接
调用: mcp__video-parser__extract_douyin_text
输出: 视频语音的文字内容
```

## 输出格式

所有操作返回 JSON 格式结果，包含以下字段：

### 链接解析结果
```json
{
  "status": "success",
  "type": "video",
  "platform": "douyin",
  "video_id": "7600044395840195886",
  "title": "",
  "caption": "#认知 #科普 #社会百态 #思维 #知识分享",
  "tags": ["认知", "科普", "社会百态", "思维", "知识分享"],
  "url": "https://aweme.snssdk.com/aweme/v1/play/?...",
  "cover": "https://p...",
  "images": []
}
```

### 语音识别结果
```json
{
  "status": "success",
  "type": "speech",
  "platform": "douyin",
  "video_id": "7600044395840195886",
  "text": "提取的语音文字内容...",
  "text_preview": "文本预览摘要..."
}
```

## 完整调用示例

### 1. 解析视频链接
```
输入: https://v.douyin.com/UHFzZM3Olwo/
输出:
{
  "status": "success",
  "type": "video",
  "platform": "douyin",
  "video_id": "7600044395840195886",
  "title": "",
  "caption": "#认知 #科普 #社会百态 #思维 #知识分享",
  "tags": ["认知", "科普", "社会百态", "思维", "知识分享"],
  "url": "https://aweme.snssdk.com/aweme/v1/play/?line=0&...",
  "cover": "https://p...",
  "images": []
}
```

### 2. 提取语音文字
```
输入: https://v.douyin.com/UHFzZM3Olwo/
输出:
{
  "status": "success",
  "type": "speech",
  "platform": "douyin",
  "video_id": "7600044395840195886",
  "text": "大家要听明白一个现实啊...",
  "text_preview": "视频讨论了达沃斯论坛信息屏蔽、种族公平政策等话题..."
}
```

## 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | string | 状态: success/error |
| `type` | string | 类型: video/speech/image |
| `platform` | string | 平台: douyin |
| `video_id` | string | 视频唯一标识 |
| `source_url` | string | 原始分享链接地址 |
| `title` | string | 视频标题（可能为空） |
| `caption` | string | 视频配文/文案 |
| `tags` | array | 话题标签列表 |
| `url` | string | 无水印视频/图片下载地址 |
| `cover` | string | 视频封面图地址 |
| `images` | array | 图文模式的图片列表 |
| `text` | string | 语音识别完整文字内容 |
| `text_preview` | string | 语音文本提炼预览（约50字摘要） |

## 依赖

- **MCP 服务**: video-parser (已在 mcp.json 中配置)
- **环境变量**: `DASHSCOPE_API_KEY` - 阿里云 DashScope API 密钥
- **配置位置**: `~/.claude/mcp.json`

## 🔐 Cookie 支持（可选）

本 Skill 支持使用浏览器 Cookie 获取已登录用户的数据（点赞、关注、收藏列表等）。

### 启用 Cookie 支持

```bash
# 安装 browser-cookie-helper 依赖
pip install browser-cookie3
```

### 使用示例

```python
from browser_cookie_helper import get_session

# 获取带 Cookie 的 Session
session = get_session('douyin.com')

# 获取关注列表
response = session.get('https://www.douyin.com/aweme/v1/web/user/following/list/')

# 获取收藏列表
response = session.get('https://www.douyin.com/aweme/v1/web/aweme/favorites/')
```

### 注意事项

- 首次使用需要授权 Terminal 访问浏览器数据（macOS）
- Cookie 会过期，过期后需在浏览器重新登录
- 请遵守抖音服务条款，合理使用

## 注意事项

- 语音识别默认使用 paraformer-v2 模型
- 解析失败时可能需要检查链接有效性或登录状态
- 大量请求可能触发平台限制，建议合理控制频率
