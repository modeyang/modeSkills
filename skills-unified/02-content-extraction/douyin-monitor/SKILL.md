---
description: 抖音博主批量监听技能。支持添加和移除博主、批量检查最新作品或指定日期范围作品，并输出 JSON 供后续工作流处理。
authors: [TechAlpha]
version: 2.0.0
keywords: [douyin, tiktok, monitor, blogger, batch, workflow, json]
---

# douyin-monitor-skill

轻量级抖音博主批量监听技能。该 skill 只负责抖音数据获取、监听列表管理与状态记录，不负责通知发送。

## 功能

1. **博主管理** - 添加、移除、启用、禁用监听博主
2. **最新作品监听** - 检查相对历史状态新增的视频
3. **日期范围查询** - 返回指定日期或日期范围内的视频
4. **状态持久化** - 记录已处理视频，避免重复处理
5. **批量监控** - 支持同时监控多个已注册博主
6. **JSON 输出** - 结构化输出，方便工作流集成

> 该 skill 把 stdout 视为机器可读输出，通知、转写、推送等动作由外部工作流决定。

## 使用方式

### 基础用法

```bash
# 添加监听博主
python scripts/main.py blogger add "https://v.douyin.com/xxx/" --alias techalpha

# 移除监听博主
python scripts/main.py blogger remove techalpha

# 查看监听列表
python scripts/main.py blogger list

# 批量导入 / 导出监听博主
python scripts/main.py blogger import --file ./bloggers-import.json
python scripts/main.py blogger export --file ./bloggers-export.json
python scripts/main.py blogger import --file ./bloggers-import.json --pending-file ./user-data/import-pending.json
python scripts/main.py blogger pending list
python scripts/main.py blogger retry-pending

# 禁用 / 启用监听
python scripts/main.py blogger disable techalpha
python scripts/main.py blogger enable techalpha

# 查看 / 清理状态
python scripts/main.py state show
python scripts/main.py state clear --blogger techalpha
python scripts/main.py state migrate --apply
python scripts/main.py state normalize-keys --apply
```

### 监控用法

```bash
# 检查所有启用博主的最新作品
python scripts/main.py monitor latest --all

# 检查特定日期的视频
python scripts/main.py monitor date --date 2026-03-28 --blogger techalpha

# 检查日期范围内的视频
python scripts/main.py monitor range --start 2026-03-20 --end 2026-03-28 --all

# 直接检查临时链接，不写入监听列表
python scripts/main.py monitor latest --ref "https://v.douyin.com/xxx/" --dry-run
```

### 自然语言调用

```
添加这个抖音博主到监听列表
移除这个博主
检查所有启用博主有没有新作品
检查 2026-03-28 当天发布的视频
批量检查 3 月 20 日到 3 月 28 日的视频
```

### 工作流集成

```bash
# 1. 先把博主加入监听列表
python3 ~/.agents/skills/douyin-monitor/scripts/main.py blogger add <博主链接> --alias techalpha

# 2. 获取监控结果
RESULT=$(python3 ~/.agents/skills/douyin-monitor/scripts/main.py monitor latest --blogger techalpha)

# 3. 如果有新视频，交给外部工作流
HAS_NEW=$(echo "$RESULT" | jq -r '.summary.new_videos')
if [ "$HAS_NEW" != "0" ]; then
    echo "$RESULT"
fi
```

## 输出格式

### 最新作品输出

```json
{
  "schema_version": "1.0",
  "mode": "latest",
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

### 日期过滤输出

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

## 配置

### Cookie 配置

Cookie 解析优先级：

1. 环境变量 `DOUYIN_COOKIE`
2. 自动 Cookie 获取（`browser-cookie-helper`，默认开启）
3. 本地 `user-data/cookie.json`

手动配置（可选）：

```bash
export DOUYIN_COOKIE='sessionid=xxx;ttwid=xxx;...'
```

自动 Cookie 相关环境变量：

```bash
export DOUYIN_COOKIE_AUTO=1
export DOUYIN_COOKIE_HELPER_DIR="$HOME/.agents/skills/browser-cookie-helper"
export DOUYIN_COOKIE_BROWSER=chrome
export DOUYIN_COOKIE_FORCE_REFRESH=0
```

关闭自动 Cookie（仅使用手动配置）：

```bash
export DOUYIN_COOKIE_AUTO=0
```

本地未跟踪文件 `user-data/cookie.json` 示例：

```json
{
  "cookie": "sessionid=xxx;ttwid=xxx;..."
}
```

### 基础配置

编辑 `config.json`：

```json
{
  "interval_minutes": 30,
  "max_videos_per_blogger": 20,
  "request_timeout_seconds": 15,
  "schema_version": "1.0"
}
```

> 运行时状态、监听列表与日志保存在 `user-data/` 目录，不应提交到仓库。

## 依赖

- Python 3.10+
- requests
- pytest

## 安装

```bash
# 1. 安装依赖
uv sync

# 2. 配置 Cookie（推荐环境变量）
export DOUYIN_COOKIE='sessionid=xxx;ttwid=xxx;...'

# 3. 测试
python scripts/main.py --help
```

## 注意事项

- **Cookie 有效期**：Cookie 可能过期，失效需重新获取
- **监控频率**：建议不低于 30 分钟/次，避免触发风控
- **博主 ID 获取**：从抖音主页链接提取，或直接使用分享链接
- **运行时文件**：`user-data/` 下的文件属于本地运行数据，不应提交
- **主入口**：`scripts/main.py` 是唯一持续演进的接口

## 旧入口迁移与时间线（Phase 7）

- `douyin_monitor.py` 已在 `2026-03-28` 标记弃用，运行时会在 `stderr` 输出迁移提示。
- `--simple` / `--json` 仅作短期兼容，计划在 `2026-06-30` 后移除。
- `douyin_monitor.py` 计划在 `2026-09-30` 后下线，不再保证兼容。

迁移示例：

```bash
# 旧
python douyin_monitor.py --status MS4w.test
# 新
python scripts/main.py state show --blogger MS4w.test

# 旧
python douyin_monitor.py MS4w.test --simple
# 新（使用 jq 构造简化输出）
python scripts/main.py monitor latest --ref MS4w.test \
  | jq '{has_new_video:(.summary.new_videos>0), blogger_id:(.bloggers[0].blogger_id), latest_video:(.bloggers[0].new_videos[0] // null)}'
```
