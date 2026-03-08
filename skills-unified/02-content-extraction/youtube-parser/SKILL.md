---
description: YouTube视频解析工具。解析YouTube视频获取标题、描述、标签、封面等信息，支持获取视频下载地址。使用 yt-dlp 进行解析。
authors: [YangGenxing]
version: 1.0.0
keywords: [youtube, video, parser, download, yt-dlp]
---

# youtube-parser

本 Skill 提供 YouTube 视频解析功能。

## 功能

1. **视频信息解析** - 获取视频标题、描述、标签、封面、时长等
2. **视频下载** - 获取无水印视频下载地址

## 使用方式

输入 YouTube 视频链接，调用脚本解析：

```
输入: YouTube视频链接
调用: youtube_parser.py
输出: JSON格式，包含 video_id, title, description, tags, cover, url 等字段
```

## 输出格式

返回 JSON 格式结果：

```json
{
  "status": "success",
  "type": "video",
  "platform": "youtube",
  "video_id": "y8CLBqvcDjY",
  "source_url": "https://www.youtube.com/watch?v=y8CLBqvcDjY",
  "title": "视频标题",
  "description": "视频描述内容...",
  "tags": ["标签1", "标签2"],
  "cover": "https://img.youtube.com/vi/y8CLBqvcDjY/maxresdefault.jpg",
  "url": "https://...mp4",
  "duration": 300,
  "view_count": 10000,
  "channel": "频道名称"
}
```

## 调用示例

```
输入: https://www.youtube.com/watch?v=y8CLBqvcDjY
输出:
{
  "status": "success",
  "type": "video",
  "platform": "youtube",
  "video_id": "y8CLBqvcDjY",
  "source_url": "https://www.youtube.com/watch?v=y8CLBqvcDjY",
  "title": "黄金、白银闪崩！史诗级暴跌！背后发生了什么？",
  "description": "视频描述...",
  "tags": ["财经", "黄金"],
  "cover": "https://img.youtube.com/vi/y8CLBqvcDjY/maxresdefault.jpg",
  "url": "https://...mp4",
  "duration": 600,
  "view_count": 50000,
  "channel": "频道名称"
}
```

## 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | string | 状态: success/error |
| `type` | string | 类型: video |
| `platform` | string | 平台: youtube |
| `video_id` | string | 视频ID (11字符) |
| `source_url` | string | 原始分享链接地址 |
| `title` | string | 视频标题 |
| `description` | string | 视频描述 |
| `tags` | array | 话题标签列表 |
| `cover` | string | 视频封面图地址 |
| `url` | string | 视频下载地址 |
| `duration` | number | 视频时长（秒） |
| `view_count` | number | 播放量 |
| `channel` | string | 频道名称 |

## 使用场景

| 场景 | 推荐工具 |
|------|---------|
| 抖音链接 | douyin-parser |
| 小红书链接 | xiaohongshu-parser |
| B站链接 | bilibili-parser |
| YouTube链接 | youtube-parser |
| 未知平台 | video-parser-universal |

## 依赖

- **yt-dlp**: 视频下载工具
- **uv**: Python 包管理器 (已安装)

## 安装依赖

```bash
uv pip install yt-dlp --system --break-system-packages
```

## 常用命令

```bash
# 只下载音频 (MP3)
yt-dlp -x --audio-format mp3 <url>

# 下载最佳质量视频
yt-dlp -f best <url>

# 下载指定格式
yt-dlp -f "bestvideo[ext=mp4]+bestaudio[ext=m4a]" <url>

# 查看可用格式
yt-dlp --list-formats <url>
```

## 注意事项

- 部分视频可能受地区限制
- 版权保护视频可能无法下载
- 大量请求可能触发 YouTube 反爬限制
