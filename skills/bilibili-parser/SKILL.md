---
description: B站（哔哩哔哩）视频解析工具。解析B站视频获取封面、标题、描述、标签等信息，支持获取视频下载地址。使用 you-get 或 B站官方API进行解析。
authors: [YangGenxing]
version: 1.0.0
keywords: [bilibili, b站, video, parser, download]
---

# bilibili-parser

本 Skill 提供 B 站（哔哩哔哩）视频解析功能。

## 功能

1. **视频信息解析** - 获取视频标题、描述、封面、标签、播放量等
2. **视频下载** - 获取无水印视频下载地址

## 使用方式

输入 B 站视频链接，调用脚本解析：

```
输入: B站视频链接
调用: bilibili_parser.py
输出: JSON格式，包含 video_id, title, cover, description, tags, url 等字段
```

## 输出格式

返回 JSON 格式结果：

```json
{
  "status": "success",
  "type": "video",
  "platform": "bilibili",
  "video_id": "BV1fkzpB8EqD",
  "source_url": "https://www.bilibili.com/video/BV1fkzpB8EqD/",
  "title": "视频标题",
  "description": "视频描述内容...",
  "tags": ["标签1", "标签2"],
  "cover": "https://xxx.jpg",
  "url": "https://xxx.mp4",
  "duration": 120,
  "view_count": 10000,
  "author": "UP主名称"
}
```

## 调用示例

```
输入: https://www.bilibili.com/video/BV1fkzpB8EqD/
输出:
{
  "status": "success",
  "type": "video",
  "platform": "bilibili",
  "video_id": "BV1fkzpB8EqD",
  "source_url": "https://www.bilibili.com/video/BV1fkzpB8EqD/",
  "title": "视频标题",
  "description": "视频描述...",
  "tags": ["科技", "数码"],
  "cover": "https://i0.hdslb.com/xxx.jpg",
  "url": "https://xxx.com/xxx.mp4",
  "duration": 180,
  "view_count": 50000,
  "author": "UP主"
}
```

## 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `status` | string | 状态: success/error |
| `type` | string | 类型: video |
| `platform` | string | 平台: bilibili |
| `video_id` | string | 视频BV号 |
| `source_url` | string | 原始分享链接地址 |
| `title` | string | 视频标题 |
| `description` | string | 视频描述 |
| `tags` | array | 话题标签列表 |
| `cover` | string | 视频封面图地址 |
| `url` | string | 视频下载地址 |
| `duration` | number | 视频时长（秒） |
| `view_count` | number | 播放量 |
| `author` | string | UP主名称 |

## 使用场景

| 场景 | 推荐工具 |
|------|---------|
| 抖音链接 | douyin-parser |
| 小红书链接 | xiaohongshu-parser |
| B站链接 | bilibili-parser |
| 未知平台 | video-parser-universal |

## 依赖

- **you-get**: 视频下载工具 (`pip3 install you-get`)
- **uv**: Python 包管理器 (已安装)

## 安装依赖

```bash
pip3 install you-get
```

## 🔐 Cookie 支持（可选）

本 Skill 支持使用浏览器 Cookie 获取已登录用户的数据（收藏夹、历史记录、关注列表等）。

### 启用 Cookie 支持

```bash
# 安装 browser-cookie-helper 依赖
pip install browser-cookie3
```

### 使用示例

```python
from browser_cookie_helper import get_session

# 获取带 Cookie 的 Session
session = get_session('bilibili.com')

# 获取收藏夹
response = session.get('https://api.bilibili.com/x/v3/fav/folder/created/list-all')

# 获取观看历史
response = session.get('https://api.bilibili.com/x/v2/history')
```

### 注意事项

- 首次使用需要授权 Terminal 访问浏览器数据（macOS）
- Cookie 会过期，过期后需在浏览器重新登录
- 请遵守 B 站服务条款，合理使用

## 注意事项

- 部分视频可能需要 B 站登录状态才能下载
- 大会员专属视频可能无法解析
- 大量请求可能触发 B 站反爬限制
