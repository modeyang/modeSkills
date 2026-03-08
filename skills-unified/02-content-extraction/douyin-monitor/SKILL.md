---
description: 抖音博主视频监控技能。监听指定抖音博主的最新视频发布，自动检测新视频并发送通知。
authors: [TechAlpha]
version: 1.0.0
keywords: [douyin, tiktok, monitor, blogger, video, notification]
---

# douyin-monitor-skill

轻量级抖音博主监控技能，无需额外依赖。

## 功能

1. **博主监控** - 监听指定抖音博主的最新视频
2. **自动检测** - 自动识别新视频发布
3. **状态持久化** - 记录已处理视频，避免重复通知
4. **日期过滤** - 支持按日期范围查询视频
5. **批量监控** - 支持同时监控多个博主
6. **JSON 输出** - 结构化输出，方便工作流集成

> 💡 **通知推送**：本 skill 只负责数据获取，通知由外部工作流通过 OpenClaw 内置的 `message` 工具发送。

## 使用方式

### 基础用法

```bash
# 监控单个博主
python douyin_monitor.py <博主 ID 或链接>

# 简化输出（仅新视频关键信息）
python douyin_monitor.py <博主 ID> --simple

# 批量监控
python douyin_monitor.py --batch <博主列表 JSON 文件>

# 查看状态
python douyin_monitor.py --status

# 清除历史
python douyin_monitor.py --clear
```

### 日期过滤

```bash
# 检查指定日期之后的视频
python douyin_monitor.py <博主 ID> --after 2026-03-01

# 检查特定日期的视频
python douyin_monitor.py <博主 ID> --date 2026-03-04

# 检查日期范围内的视频
python douyin_monitor.py <博主 ID> --start 2026-03-01 --end 2026-03-05
```

### 自然语言调用

```
监控抖音博主 https://v.douyin.com/xxx/
检查博主有没有新视频
批量监控这 3 个博主
查看监控状态
检查 3 月 1 日之后的视频
查看 2026-03-04 当天的视频
```

### 工作流集成

```bash
# 1. 获取监控结果
RESULT=$(python3 ~/.agents/skills/douyin-monitor/douyin_monitor.py <博主 ID>)

# 2. 判断是否有新视频
HAS_NEW=$(echo $RESULT | jq -r '.has_new_video')

# 3. 如果有新视频，发送飞书通知
if [ "$HAS_NEW" = "true" ]; then
    TITLE=$(echo $RESULT | jq -r '.latest_video.title')
    URL=$(echo $RESULT | jq -r '.latest_video.share_url')
    # 通过 OpenClaw message 工具发送
    openclaw message send --channel feishu "🎬 新视频发布：$TITLE - $URL"
fi
```

## 输出格式

### 基础输出

```json
{
  "status": "success",
  "blogger_id": "MS4wLjABAAAAxxx",
  "has_new_video": true,
  "latest_video": {
    "video_id": "7613436533730708774",
    "title": "视频标题",
    "create_time": 1741132972,
    "share_url": "https://..."
  },
  "total_videos": 5
}
```

### 日期过滤输出（返回所有匹配视频）

```json
{
  "status": "success",
  "blogger_id": "MS4wLjABAAAAxxx",
  "has_new_video": true,
  "total_videos": 3,
  "videos": [
    {
      "video_id": "7613436533730708774",
      "title": "视频标题 1",
      "create_time": 1741132972,
      "share_url": "https://..."
    },
    {
      "video_id": "7613436533730708775",
      "title": "视频标题 2",
      "create_time": 1741046572,
      "share_url": "https://..."
    }
  ]
}
```

## 配置

### Cookie 配置

编辑 `cookie.json`：

```json
{
  "cookie": "sessionid=xxx;ttwid=xxx;..."
}
```

### 基础配置

编辑 `config.json`：

```json
{
  "interval_minutes": 30
}
```

> 💡 **通知配置**：本 skill 不处理通知，由外部工作流通过 OpenClaw `message` 工具发送。

## 依赖

- Python 3.8+
- requests (唯一依赖)

## 安装

```bash
# 1. 安装依赖
pip install requests

# 2. 配置 Cookie
cp cookie.json.example cookie.json
# 编辑 cookie.json 填入实际 Cookie

# 3. 测试
python douyin_monitor.py <博主 ID>
```

## 注意事项

- **Cookie 有效期**：Cookie 可能过期，失效需重新获取
- **监控频率**：建议不低于 30 分钟/次，避免触发风控
- **博主 ID 获取**：从抖音主页链接提取，或直接使用分享链接
