---
description: 抖音博主批量监听与本地管理技能。用于管理博主、检查最新或指定日期范围作品、维护 SQLite 状态，以及启动仅回环访问的管理面板。
authors: [TechAlpha]
version: 3.0.0
keywords: [douyin, monitor, blogger, sqlite, dashboard, json]
---

# douyin-monitor

管理抖音博主监听列表、抓取作品并维护本地状态。SQLite 是默认权威存储；`--backend json` 仅用于显式兼容。通知、转写和 INVESTRAG 处理不属于本技能范围。

## 核心流程

```bash
# 安装与检查
uv sync
uv run python scripts/main.py --help

# 管理博主
uv run python scripts/main.py blogger add "<抖音链接>" --alias <别名>
uv run python scripts/main.py blogger parse-ref "<视频链接或口令文本>" --add <别名> --tag <标签>
uv run python scripts/main.py blogger refresh-profiles
uv run python scripts/main.py blogger refresh-profiles --all
uv run python scripts/main.py blogger list
uv run python scripts/main.py blogger disable <别名或ID>
uv run python scripts/main.py blogger enable <别名或ID>

# 执行监控
uv run python scripts/main.py monitor latest --all
uv run python scripts/main.py monitor date --date YYYY-MM-DD --blogger <别名或ID>
uv run python scripts/main.py monitor range --start YYYY-MM-DD --end YYYY-MM-DD --all
uv run python scripts/main.py monitor range --start YYYY-MM-DD --end YYYY-MM-DD --blogger <别名或ID>

# 内容提取（解析+转写，保存到 user-data/extracted/）
uv run python scripts/main.py monitor extract --all --limit 10
uv run python scripts/main.py monitor extract --blogger <别名或ID>
uv run python scripts/main.py monitor extract --video <video_id>

# 显式 JSON 兼容模式
uv run python scripts/main.py --backend json blogger list

# 启动本地管理面板
./scripts/start_dashboard.command --no-open
```

面板只监听 `127.0.0.1`。解析器优先读取 `DOUYIN_PARSER_DIR`，随后检查受支持的本地安装位置。Cookie、日志、数据库和其他运行时文件只保存在本机且不得提交。

## 功能说明

- **视频链接新增博主**: `blogger parse-ref` 支持短链接、视频页 URL、含口令噪声的分享文本，自动提取 URL 并解析博主 sec_uid + 昵称；`--add` 可直接入库。
- **自定义日期范围同步**: `monitor range --start --end` 支持任意日期窗口（如近 30 天），可指定单个博主或 `--all`。
- **博主介绍自动获取**: 新增博主时自动拉取抖音 signature 作为介绍；`blogger refresh-profiles` 可批量为已有博主补充介绍（默认只刷新介绍为空的，`--all` 刷新全部）。

## 必须遵守的规则

1. `stdout` 必须保持为有效 JSON，诊断信息写入 `stderr`。
2. 大结果必须写入文件并返回文件路径，避免把大量内容直接写入输出。
3. 遇到 WAF 或反爬失败必须明确报告，不得把不完整结果描述为完整结果。
4. 解析器路径必须通过发现机制解析，不得硬编码用户绝对路径。

完整启动、HTTP 写操作、安全同步和恢复说明见 `README.md` 与 `docs/operator-runbook.md`。
