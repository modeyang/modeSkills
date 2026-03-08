---
description: 视频解析路由器。自动识别链接平台并调用对应的解析器，统一输出格式。支持抖音、小红书、B站、YouTube等平台，一站式完成视频解析。
authors: [YangGenxing]
version: 2.0.0
keywords: [video, parser, router, unified, multi-platform]
---

# video-parser-router

本 Skill 提供统一的视频解析入口，自动识别链接平台并调用对应的解析器，输出统一格式。

## 功能

1. **智能识别** - 自动检测链接所属平台
2. **路由分发** - 调用对应平台的解析工具
3. **统一输出** - 所有平台返回标准化 JSON 格式

## 使用方式

输入任意平台的视频链接：

```
输入: 任意平台视频链接
调用: router.py
输出: JSON格式，统一字段结构
```

## 支持平台

| 平台 | 解析工具 | 依赖 |
|------|---------|------|
| 抖音 | douyin-parser MCP | DASHSCOPE_API_KEY |
| 小红书 | xiaohongshu-parser MCP | DASHSCOPE_API_KEY |
| B站 | bilibili-parser (you-get) | you-get |
| YouTube | youtube-parser (yt-dlp) | yt-dlp |
| 其他 | video-parser MCP (兜底) | DASHSCOPE_API_KEY |

## 输出格式

所有平台返回统一 JSON 结构：

```json
{
  "status": "success",
  "type": "video",
  "platform": "douyin",
  "video_id": "7600044395840195886",
  "source_url": "https://v.douyin.com/xxx/",
  "title": "视频标题",
  "caption": "视频配文...",
  "tags": ["标签1", "标签2"],
  "url": "https://...",
  "cover": "https://...",
  "duration": 120,
  "view_count": 10000,
  "author": "作者名称"
}
```

## 调用示例

```
输入: https://v.douyin.com/UHFzZM3Olwo/
输出:
{
  "status": "success",
  "type": "video",
  "platform": "douyin",
  "video_id": "7600044395840195886",
  "source_url": "https://v.douyin.com/UHFzZM3Olwo/",
  "title": "",
  "caption": "#认知 #科普 #...",
  "tags": ["认知", "科普"],
  "url": "https://aweme.snssdk.com/...",
  "cover": "https://...",
  "duration": 0,
  "view_count": 0,
  "author": ""
}
```

## 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | string | 状态: success/error |
| `type` | string | 类型: video/image/speech |
| `platform` | string | 平台: douyin/xiaohongshu/bilibili/youtube/generic |
| `video_id` | string | 视频唯一标识 |
| `source_url` | string | 原始分享链接地址 |
| `title` | string | 视频/图文标题 |
| `caption` | string | 配文内容 |
| `tags` | array | 话题标签列表 |
| `url` | string | 视频或图片下载地址 |
| `cover` | string | 封面图地址 |
| `duration` | number | 视频时长（秒） |
| `view_count` | number | 播放量/阅读量 |
| `author` | string | 作者/UP主名称 |
| `text` | string | 语音识别文字（仅抖音） |
| `text_preview` | string | 语音文本预览（仅抖音） |

## 使用场景

| 场景 | 推荐命令 |
|------|---------|
| 任意平台统一解析 | `/video-parser-router <链接>` |
| 明确平台快速解析 | `/douyin-parser` / `/xiaohongshu-parser` 等 |
| 兜底解析未知平台 | `/video-parser-router <链接>` |

## 依赖

| 依赖 | 安装命令 |
|------|---------|
| DASHSCOPE_API_KEY | mcp.json 配置 |
| you-get | `uv pip install you-get --system --break-system-packages` |
| yt-dlp | `uv pip install yt-dlp --system --break-system-packages` |

## 工作流程

```
输入链接
    ↓
识别平台 (douyin/xhs/bilibili/youtube)
    ↓
调用对应解析器
    ↓
统一格式转换
    ↓
输出标准化 JSON
```

## 注意事项

- 自动识别失败时使用兜底解析
- 部分平台需要登录状态才能获取完整信息
- 大量请求可能触发平台反爬限制
