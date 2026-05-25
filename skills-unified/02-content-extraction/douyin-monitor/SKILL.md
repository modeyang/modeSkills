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

## parse-ref 实现关键经验（2026-04-18）

### 1. Path.resolve() 与 ".." 路径陷阱

```python
# ❌ 错误：.resolve() 后 .. 从 cwd 而非脚本位置解析
parser_dir = Path(__file__).resolve().parents[1] / ".." / ".." / "douyin-parser"
# 结果：/Users/yanggenxing/.hermes/skills/douyin-parser（错误！）

# ✅ 正确：使用 Path.home() 构造绝对路径
hermes_skills = Path.home() / ".hermes" / "skills" / "openclaw-imports"
parser_dir = hermes_skills / "douyin-parser"
```

### 2. video-parser CLI 参数结构

```bash
# 正确顺序：parse <platform> <input>，--json 在 platform 之前
uv run video-parser parse --json douyin "https://v.douyin.com/xxx/"
```

- 不支持 `--mode parse`（那是 skill_runner 的参数，不是 CLI）
- `--json` 时返回 machine-readable JSON，包含 `author_sec_uid`

### 3. resolve_blogger_id vs resolve_blogger_from_video

| 方法 | 支持 | 不支持 |
|------|------|--------|
| `resolve_blogger_id()` | `/user/xxx` 主页链接，sec_uid 直传 | 视频页 `/video/xxx`，短链接 `v.douyin.com` |
| `resolve_blogger_from_video()` | 任意包含视频 URL 的文本（短链接/视频页/分享文案） | 图文笔记（返回 error） |

### 4. blogger list 不返回抖音真实昵称（2026-04-18）

**问题**：`blogger list` 和 `monitor latest --all` 都只返回本地存储的 alias（别名），不返回抖音真实昵称。

**原因**：API 响应中不包含博主昵称字段，bloggers.json 只存储 alias。

**解决方案**：

- **有 source_ref（分享链接）的博主**：直接用 `douyin-parser` 解析获取 `author_nickname`
- **sec_uid 直传的博主**（source_ref 是 sec_uid 而非 URL）：无法直接解析，需要找任意一个历史视频链接
  - 从 `user-data/state.json` 中的 `last_seen_video_id` 构造：`https://www.iesdouyin.com/share/video/{video_id}/`
  - 或通过 web_search 搜索别名 + "抖音" 获取真实昵称

**快速命令**：

```bash
# 从历史视频ID获取昵称
VIDEO_ID=$(python3 -c "
import json
with open('~/.hermes/skills/openclaw-imports/douyin-monitor/user-data/state.json') as f:
    data = json.load(f)
# 手动指定 video_id
")
curl -s "https://www.iesdouyin.com/share/video/${VIDEO_ID}/" | grep -o '"nickname":"[^"]*"'
```

**建议**：添加博主时优先使用分享链接（v.douyin.com），而非直接传入 sec_uid，便于后续获取真实昵称。

### 5. --tag 参数不能传逗号分隔的字符串（2026-04-18）

**问题**：`--tag "宏观,财经"` 会被当成单个 tag `"宏观,财经"` 存储。

**原因**：CLI 使用空格 split 解析 tag，逗号不是分隔符。

**正确用法**：多个 tag 用空格分隔
```bash
python3 scripts/main.py blogger add "https://..." --alias "边风炜" --tag "宏观" "财经"
```

**修复已有数据**：直接编辑 `user-data/bloggers.json`，将 `"tags": ["宏观,财经"]` 改为 `"tags": ["宏观", "财经"]`。

### 6. video-parser CLI 不在 PATH 中（2026-04-18）

**问题**：直接执行 `video-parser` 报 "No such file or directory"。

**原因**：video-parser 安装在 douyin-parser skill 目录的 venv 中，不在系统 PATH。

**正确调用**（两种方式）：
```bash
# 方式1：从 douyin-parser 目录执行（推荐）
cd ~/.hermes/skills/openclaw-imports/douyin-parser
uv run video-parser parse --json douyin "https://v.douyin.com/xxx/"

# 方式2：用绝对路径
~/.hermes/skills/openclaw-imports/douyin-parser/.venv/bin/video-parser parse --json douyin "https://..."
```

## monitor latest vs monitor range：关键区别（2026-04-18）

> **必读**：这两个命令有本质区别，混用会导致 batch processing 完全失败。

| 命令 | 用途 | 获取数量 | 典型场景 |
|------|------|---------|---------|
| `monitor latest --all` | 检查**最新**作品 | 每博主约5-20个 | cron job 每日增量 |
| `monitor range --start 2025-01-01 --end 2026-04-18 --all` | 获取**所有**历史视频 | 每博主可达50+ | 批量建库 |

**`monitor latest` 只返回"最近的作品"**：
- 基于 `state.json` 中的 `last_seen_video_id` 判断"最新"
- 适合 cron job 增量监听（每次只处理新增视频）
- **不适合 batch processing**（会漏掉大量历史视频）

**`monitor range` 获取指定日期范围内的所有视频**：
- 适合 INVESTRAG 批量建库（一次性获取所有历史视频）
- 可以跨年查询（2025-01-01 到今天）
- **注意**：大范围查询输出 JSON 可达 80KB+，直接 pipe 到 python 可能超时

### 批量处理历史视频的正确流程

```bash
# 1. 获取所有博主的所有历史视频（一次性）
python scripts/main.py monitor range --start 2025-01-01 --end 2026-04-18 --all > /tmp/all_videos.json

# 2. 如果 JSON太大超时，分博主处理
for blogger in $(python scripts/main.py blogger list | jq -r '.[].alias'); do
    python scripts/main.py monitor range --start 2025-01-01 --end 2026-04-18 --blogger "$blogger" > "/tmp/${blogger}_videos.json"
done

# 3. 解析每个博主的视频列表
for f in /tmp/*_videos.json; do
    python3 -c "
import json, sys
data = json.load(open('$f'))
for b in data.get('bloggers', []):
    for v in b.get('videos', []):
        print(v['aweme_id'], v.get('title',''), v.get('create_time',''))
"
done
```

## 实战经验（2026-04-18）

- **大多数历史视频已经被处理过了**：`monitor range 2025-01-01` 返回的视频，大部分在 `01_sources/extracted/` 已有抽取笔记，batch processing 主要补充漏网视频
- **子辉先生、达总不累**无法处理：bloggers.json 有 sec_uid 但查不到视频，可能是账号异常或 sec_uid 错误
- **输出超时解法**：避免 `monitor range --all | python3 -c "..."` 的管道写法，直接重定向到文件再处理
- **parse-ref 依赖**：`blogger parse-ref` 依赖 `douyin-parser` skill（`~/.hermes/skills/openclaw-imports/douyin-parser/`），无需额外 Cookie，自动解析视频 sec_uid + 昵称
