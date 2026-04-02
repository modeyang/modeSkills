# 抖音博主监控 - 批量监听 Skill

> 只负责监听列表管理、批量抓取和 JSON 输出，通知与后续处理交给外部工作流

## 安装

```bash
# 1. 安装依赖
uv sync

# 2. （可选）手动配置 Cookie（推荐环境变量）
export DOUYIN_COOKIE='sessionid=xxx;ttwid=xxx;...'

# 或使用本地未跟踪文件
cp user-data/cookie.json.example user-data/cookie.json
```

## 使用

```bash
# 添加监听博主
python scripts/main.py blogger add "https://v.douyin.com/xxx/" --alias techalpha

# 列出监听博主
python scripts/main.py blogger list

# 批量导入 / 导出监听博主
python scripts/main.py blogger import --file ./bloggers-import.json
python scripts/main.py blogger export --file ./bloggers-export.json

# 导入时将短链解析失败项写入待处理队列
python scripts/main.py blogger import --file ./bloggers-import.json --pending-file ./user-data/import-pending.json

# 查看和重试待处理队列
python scripts/main.py blogger pending list
python scripts/main.py blogger retry-pending

# 禁用 / 启用监听
python scripts/main.py blogger disable techalpha
python scripts/main.py blogger enable techalpha

# 查看或清理状态
python scripts/main.py state show
python scripts/main.py state clear --blogger techalpha
python scripts/main.py state migrate --apply
python scripts/main.py state normalize-keys --apply

# 监控所有启用博主的最新作品
python scripts/main.py monitor latest --all

# 监控指定博主的指定日期作品
python scripts/main.py monitor date --date 2026-03-28 --blogger techalpha

# 监控指定日期范围
python scripts/main.py monitor range --start 2026-03-20 --end 2026-03-28 --all

# 不写入注册表，直接检查一个临时链接
python scripts/main.py monitor latest --ref "https://v.douyin.com/xxx/" --dry-run
```

## 自然语言调用

```
添加这个抖音博主到监听列表
移除这个博主
检查所有启用博主有没有新作品
检查 2026-03-28 当天发布的视频
批量检查 3 月 20 日到 3 月 28 日的视频
```

## 配置

### Cookie 配置

优先级如下：

1. 环境变量 `DOUYIN_COOKIE`
2. 自动 Cookie 获取（`browser-cookie-helper`，默认开启）
3. 本地文件 `user-data/cookie.json`

#### 自动 Cookie（默认开启）

当未设置 `DOUYIN_COOKIE` 时，系统会自动尝试从浏览器读取 `douyin.com` Cookie：

- 默认 helper 路径：`~/.agents/skills/browser-cookie-helper`
- 默认浏览器：`chrome`
- 要求：运行机器上的浏览器已登录抖音

可用环境变量：

- `DOUYIN_COOKIE_AUTO`：是否启用自动获取（默认 `1`）
- `DOUYIN_COOKIE_HELPER_DIR`：helper 目录（默认 `~/.agents/skills/browser-cookie-helper`）
- `DOUYIN_COOKIE_BROWSER`：浏览器（`chrome/firefox/safari/edge`）
- `DOUYIN_COOKIE_FORCE_REFRESH`：是否强制刷新（默认 `0`）
- `DOUYIN_COOKIE_DOMAIN`：目标域名（默认 `douyin.com`）
- `DOUYIN_COOKIE_HELPER_CACHE_DIR`：helper 缓存目录（可选）

自动化监控推荐配置示例：

```bash
export DOUYIN_COOKIE_AUTO=1
export DOUYIN_COOKIE_HELPER_DIR="$HOME/.agents/skills/browser-cookie-helper"
export DOUYIN_COOKIE_BROWSER=chrome
```

如果你希望完全手动管理 Cookie，可关闭自动获取：

```bash
export DOUYIN_COOKIE_AUTO=0
```

可选本地文件：`user-data/cookie.json`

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

### 运行时文件

- `user-data/bloggers.json`：监听博主注册表
- `user-data/import-pending.json`：导入失败待处理队列
- `user-data/state.json`：监控状态
- `user-data/monitor.log`：运行日志
- `user-data/cookie.json`：本地 Cookie 文件（可选，且不应提交）

## 输出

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
  "bloggers": [
    {
      "blogger_id": "MS4wLjABAAAAxxx",
      "alias": "techalpha",
      "status": "success",
      "matched_videos": [],
      "new_videos": [],
      "error": null,
      "state": {
        "previous_last_seen_video_id": null,
        "current_last_seen_video_id": "7613436533730708774",
        "updated": false
      }
    }
  ]
}
```

## 验证

```bash
python3 scripts/main.py --help
uv run pytest tests -q
python3 -m py_compile scripts/*.py tests/*.py douyin_monitor.py
```

## 变更记录

- 分阶段变更记录见 `CHANGELOG.md`
- 运维手册见 `docs/operator-runbook.md`
- 发布说明见 `docs/release-notes-2026-03-28.md`

## 过渡说明

- `scripts/main.py` 是主接口，后续功能仅在该入口扩展。
- 根目录的 `douyin_monitor.py` 为兼容入口，保留但已弃用；弃用提示仅输出到 `stderr`，不会污染 `stdout` JSON。

### 弃用时间线（Phase 7）

- `2026-03-28`：`douyin_monitor.py` 进入弃用期，运行时输出迁移提示。
- `2026-06-30`：`--simple` / `--json` 兼容参数保留截止日期（之后计划移除）。
- `2026-09-30`：`douyin_monitor.py` 兼容入口计划下线日期（之后不再保证可用）。

### 迁移步骤

1. 先确认新命令入口：`python scripts/main.py --help`
2. 将旧入口调用逐步替换为 `scripts/main.py`
3. 从调用脚本中移除 `--json`，并把 `--simple` 改为 `jq` 后处理

### 命令迁移示例

```bash
# 旧：查看状态
python douyin_monitor.py --status MS4w.test
# 新：
python scripts/main.py state show --blogger MS4w.test

# 旧：清理状态
python douyin_monitor.py --clear MS4w.test
# 新：
python scripts/main.py state clear --blogger MS4w.test

# 旧：日期范围检查
python douyin_monitor.py MS4w.test --start 2026-03-20 --end 2026-03-28
# 新：
python scripts/main.py monitor range --start 2026-03-20 --end 2026-03-28 --ref MS4w.test

# 旧：简化输出（--simple）
python douyin_monitor.py MS4w.test --simple
# 新：用 jq 显式构造简化输出
python scripts/main.py monitor latest --ref MS4w.test \
  | jq '{has_new_video:(.summary.new_videos>0), blogger_id:(.bloggers[0].blogger_id), latest_video:(.bloggers[0].new_videos[0] // null)}'
```

## 文件结构

```text
douyin-monitor/
├── SKILL.md
├── README.md
├── scripts/          # 新的模块化实现与 CLI
├── tests/            # 自动化测试
├── docs/             # 设计文档与实施计划
└── user-data/        # 本地运行数据（不提交）
```
