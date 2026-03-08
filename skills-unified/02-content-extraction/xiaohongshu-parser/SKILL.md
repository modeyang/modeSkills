---
description: 小红书链接解析工具。解析小红书分享链接获取无水印视频或图文内容，支持提取笔记文案和图片。使用时需要 DASHSCOPE_API_KEY 环境变量已配置。
authors: [YangGenxing]
version: 1.0.0
keywords: [xiaohongshu, xhs, redbook, video, parser]
---

# xiaohongshu-parser

本 Skill 提供小红书链接解析功能，基于 video-parser MCP 服务。

## 功能

1. **视频笔记解析** - 获取无水印视频下载地址
2. **图文笔记解析** - 获取文案和所有图片链接

## 使用方式

输入一个小红书分享链接，调用 MCP 工具解析：

```
输入: 小红书分享链接或包含链接的文本
调用: mcp__video-parser__parse_xhs_link
输出: JSON格式，包含 platform, title, caption, images, video_url 等字段
```

## 输出格式

返回 JSON 格式结果：

```json
{
  "status": "success",
  "type": "video",
  "platform": "xiaohongshu",
  "note_id": "xxx123",
  "title": "笔记标题",
  "caption": "笔记正文内容...",
  "tags": ["标签1", "标签2"],
  "url": "https://...",
  "cover": "https://...",
  "images": [
    "https://xxx1.jpg",
    "https://xxx2.jpg"
  ]
}
```

## 调用示例

```
输入: https://www.xiaohongshu.com/explore/xxx123
输出:
{
  "status": "success",
  "type": "video",
  "platform": "xiaohongshu",
  "note_id": "xxx123",
  "title": "笔记标题",
  "caption": "笔记的正文内容...",
  "tags": ["护肤", "好物分享"],
  "url": "https://...mp4",
  "cover": "https://...jpg",
  "images": []
}
```

## 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | string | 状态: success/error |
| `type` | string | 类型: video/image |
| `platform` | string | 平台: xiaohongshu |
| `note_id` | string | 笔记唯一标识 |
| `source_url` | string | 原始分享链接地址 |
| `title` | string | 笔记标题 |
| `caption` | string | 笔记正文/文案 |
| `tags` | array | 话题标签列表 |
| `url` | string | 视频下载地址（视频笔记） |
| `cover` | string | 笔记封面图地址 |
| `images` | array | 图片链接列表（图文笔记） |

## 依赖

- **MCP 服务**: video-parser (已在 mcp.json 中配置)
- **环境变量**: `DASHSCOPE_API_KEY` - 阿里云 DashScope API 密钥
- **配置位置**: `~/.claude/mcp.json`

## 注意事项

- 视频笔记和图文笔记均支持解析
- 返回的图片链接通常是多张，需要全部获取
- 解析失败时可能需要检查链接有效性或登录状态
