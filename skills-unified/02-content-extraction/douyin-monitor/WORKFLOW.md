# 抖音监控工作流

> `douyin-monitor` 负责监听列表管理、批量抓取和 JSON 输出，通知与后续处理由外部工作流决定

---

## 架构设计

```text
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│ scripts/main.py │ -> │  Workflow / Agent │ -> │ Downstream Step │
│   (数据获取)      │    │  (JSON 解析)       │    │ (通知/转写/存储) │
└─────────────────┘    └──────────────────┘    └─────────────────┘
```

**职责分离**：

- **douyin-monitor skill**：管理监听博主、获取抖音数据、输出 JSON
- **外部工作流**：解析 JSON，决定是否通知、转写、入库或推送

---

## 使用方法

### 方式 1：自然语言调用

```text
添加抖音博主到监听列表，然后如果有新视频就交给后续流程处理
```

OpenClaw 会自动：

1. 调用 `scripts/main.py blogger add ...` 或使用已有监听列表
2. 调用 `scripts/main.py monitor latest --all` 获取数据
3. 解析 JSON 判断 `summary.new_videos`
4. 如果有新视频，把结果转交给通知或其他后续步骤

### 方式 2：脚本调用

```bash
# 先添加监听博主
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger add <博主链接> --alias techalpha

# 再运行监控
python3 ~/.agents/skills/douyin-monitor/scripts/main.py monitor latest --blogger techalpha
```

输出示例：

```json
{
  "schema_version": "1.0",
  "mode": "latest",
  "summary": {
    "new_videos": 1
  },
  "bloggers": [
    {
      "alias": "techalpha",
      "new_videos": [
        {
          "title": "视频标题",
          "share_url": "https://...",
          "create_time": 1772700060
        }
      ]
    }
  ]
}
```

### 方式 3：指定日期或日期范围

```bash
python3 ~/.agents/skills/douyin-monitor/scripts/main.py monitor date --date 2026-03-28 --all
python3 ~/.agents/skills/douyin-monitor/scripts/main.py monitor range --start 2026-03-20 --end 2026-03-28 --all
```

### 方式 4：工作流脚本

```bash
chmod +x ~/.agents/skills/douyin-monitor/workflow_example.sh
~/.agents/skills/douyin-monitor/workflow_example.sh --all
```

---

## OpenClaw 工作流示例

### 在 Agent 代码中处理

```python
exec("python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger add <博主链接> --alias techalpha")
result = exec("python3 ~/.agents/skills/douyin-monitor/scripts/main.py monitor latest --blogger techalpha")
data = json.loads(result)

if data.get("summary", {}).get("new_videos", 0) > 0:
    blogger = data.get("bloggers", [])[0]
    for video in blogger.get("new_videos", []):
        process(video)
```

### 定时任务（cron）

```bash
# 每 30 分钟检查一次，把新视频 JSON 交给下游
*/30 * * * * python3 ~/.agents/skills/douyin-monitor/scripts/main.py monitor latest --all | \
  jq -c 'select(.summary.new_videos > 0)'
```

---

## 下游处理示例

下游可以基于 JSON 结果自由决定：

- 发送通知
- 拉取视频详情
- 触发 ASR
- 写入数据库

---

## 配置

### 1. 配置 Cookie

```bash
export DOUYIN_COOKIE='sessionid=xxx;ttwid=xxx;...'
```

也可以使用本地未跟踪文件：`user-data/cookie.json`

### 2. 配置监控列表

```bash
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger add <博主链接> --alias techalpha
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger add <博主链接> --alias macroview

# 或从文件导入
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger import --file ./bloggers-import.json
# 导入失败短链会写入待处理队列
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger import --file ./bloggers-import.json --pending-file ./user-data/import-pending.json
# 查看或重试待处理短链
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger pending list
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger retry-pending
```

### 3. 设置定时任务

```bash
crontab -e

# 添加定时检查（每 30 分钟）
*/30 * * * * ~/.agents/skills/douyin-monitor/auto_monitor.sh
```

---

## 输出格式

### 最新作品输出（`monitor latest`）

```json
{
  "schema_version": "1.0",
  "mode": "latest",
  "requested_at": "2026-03-28T12:00:00+08:00",
  "summary": {
    "total_bloggers": 1,
    "succeeded": 1,
    "failed": 0,
    "matched_videos": 1,
    "new_videos": 1,
    "state_updated": 0
  },
  "bloggers": []
}
```

### 指定日期输出（`monitor date` / `monitor range`）

```json
{
  "schema_version": "1.0",
  "mode": "date",
  "summary": {
    "matched_videos": 2
  },
  "bloggers": []
}
```

---

## 注意事项

1. **Cookie 有效期**：抖音 Cookie 可能过期，需定期更新
2. **监控频率**：建议不低于 30 分钟/次，避免触发风控
3. **输出约束**：标准输出用于 JSON，日志会输出到 stderr 和 `user-data/monitor.log`
4. **错误处理**：工作流应处理 API 失败、JSON 解析错误等情况
