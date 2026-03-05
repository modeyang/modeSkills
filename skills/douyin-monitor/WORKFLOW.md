# 抖音监控工作流

> 结合 OpenClaw 内置 `message` 工具实现飞书通知

---

## 架构设计

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│  douyin_monitor │ -> │  OpenClaw Agent  │ -> │  Feishu Message │
│   (数据获取)     │    │  (工作流处理)     │    │   (通知推送)     │
└─────────────────┘    └──────────────────┘    └─────────────────┘
```

**职责分离**：
- **douyin-monitor skill**: 只负责获取抖音数据，输出 JSON
- **OpenClaw Agent**: 解析 JSON，判断是否有新视频，调用 message 工具
- **message 工具**: 通过 agent 关联的飞书 channel 发送通知

---

## 使用方法

### 方式 1：自然语言调用

```
监控抖音博主 https://v.douyin.com/xxx/，有新视频就通知我
```

OpenClaw 会自动：
1. 调用 `douyin_monitor.py` 获取数据
2. 解析 JSON 判断 `has_new_video`
3. 如果有新视频，调用 `message` 工具发送飞书消息

### 方式 2：脚本调用

```bash
# 运行监控
python3 ~/.agents/skills/douyin-monitor/douyin_monitor.py <博主 ID> --simple

# 输出示例（有新视频时）
{
  "has_new_video": true,
  "blogger_id": "MS4wLjABAAAAxxx",
  "latest_video": {
    "title": "视频标题",
    "share_url": "https://...",
    "create_time": 1772700060
  }
}
```

### 方式 3：工作流脚本

```bash
chmod +x ~/.agents/skills/douyin-monitor/workflow_example.sh
~/.agents/skills/douyin-monitor/workflow_example.sh <博主 ID>
```

---

## OpenClaw 工作流示例

### 在 Agent 代码中处理

```python
# 1. 调用监控脚本
result = exec("python3 ~/.agents/skills/douyin-monitor/douyin_monitor.py <博主 ID>")
data = json.loads(result)

# 2. 判断是否有新视频
if data.get('has_new_video'):
    video = data.get('latest_video', {})
    
    # 3. 调用 message 工具发送飞书通知
    message(
        action="send",
        channel="feishu",
        message=f"""🎬 新视频发布

**标题**: {video.get('title', '无标题')}
**链接**: {video.get('share_url', '')}

[点击观看]({video.get('share_url', '')})"""
    )
```

### 定时任务（cron）

```bash
# 每 30 分钟检查一次
*/30 * * * * python3 ~/.agents/skills/douyin-monitor/douyin_monitor.py <博主 ID> --simple | \
  jq -r 'if .has_new_video then "新视频：\(.latest_video.title)" else empty end' | \
  xargs -I {} openclaw message send --channel feishu "{}"
```

---

## 消息格式

### 飞书消息示例

```
🎬 新视频发布

博主：MS4wLjABAAAAxxx...
标题：光模块大涨，为何 CPO 回调，真实逻辑是这样的！
时间：2026-03-05 18:32:28
链接：https://www.iesdouyin.com/share/video/...

📺 [点击观看](https://...)
```

---

## 配置

### 1. 配置 Cookie

```bash
# 编辑 cookie.json
code ~/.agents/skills/douyin-monitor/cookie.json
```

```json
{
  "cookie": "sessionid=xxx;ttwid=xxx;..."
}
```

### 2. 配置监控列表（可选）

```bash
# 创建博主列表
cat > ~/.agents/skills/douyin-monitor/bloggers.json << 'EOF'
[
  "MS4wLjABAAAAxxx",
  "https://v.douyin.com/xxx/"
]
EOF
```

### 3. 设置定时任务

```bash
# 编辑 crontab
crontab -e

# 添加定时检查（每 30 分钟）
*/30 * * * * ~/.agents/skills/douyin-monitor/auto_monitor.sh
```

---

## 输出格式

### 完整输出（默认）

```json
{
  "status": "success",
  "blogger_id": "MS4wLjABAAAAxxx",
  "has_new_video": true,
  "total_videos": 20,
  "latest_video": {
    "video_id": "7613688746688449819",
    "title": "视频标题",
    "create_time": 1772700060,
    "share_url": "https://..."
  },
  "videos": [...]
}
```

### 简化输出（--simple）

```json
{
  "has_new_video": true,
  "blogger_id": "MS4wLjABAAAAxxx",
  "latest_video": {
    "video_id": "7613688746688449819",
    "title": "视频标题",
    "create_time": 1772700060,
    "share_url": "https://..."
  }
}
```

---

## 注意事项

1. **Cookie 有效期**：抖音 Cookie 可能过期，需定期更新
2. **监控频率**：建议不低于 30 分钟/次，避免触发风控
3. **通知频率**：可在工作流中添加去重逻辑，避免重复通知
4. **错误处理**：工作流应处理 API 失败、JSON 解析错误等情况

---

**更新时间**: 2026-03-05
