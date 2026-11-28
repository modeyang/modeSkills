---
name: douyin-monitor
description: 抖音博主监听、内容提取、投资内容与 AI 技术汇总技能。用于管理博主、维护 SQLite 状态、启动本地 Dashboard、生成最近 24/48/72 小时投资或 AI 内容综述，并导出 Markdown、JSON、HTML 报告。
authors: [TechAlpha]
version: 3.1.0
keywords: [douyin, monitor, blogger, sqlite, dashboard, investment, ai, summary, markdown, json, html]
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

# 导出投资内容 Markdown
uv run scripts/export_summary.py --kind invest --hours 24 --format markdown

# 导出 AI 技术 JSON
uv run scripts/export_summary.py --kind ai --hours 72 --format json --output user-data/reports/ai-72h.json

# 导出投资 + AI HTML
uv run scripts/export_summary.py --kind both --hours 24 --format html --output user-data/reports/douyin-24h.html
```

面板只监听 `127.0.0.1`。解析器优先读取 `DOUYIN_PARSER_DIR`，随后检查受支持的本地安装位置。Cookie、日志、数据库和其他运行时文件只保存在本机且不得提交。

## 功能说明

- **视频链接新增博主**: `blogger parse-ref` 支持短链接、视频页 URL、含口令噪声的分享文本，自动提取 URL 并解析博主 sec_uid + 昵称；`--add` 可直接入库。
- **自定义日期范围同步**: `monitor range --start --end` 支持任意日期窗口（如近 30 天），可指定单个博主或 `--all`。
- **博主介绍自动获取**: 新增博主时自动拉取抖音 signature 作为介绍；`blogger refresh-profiles` 可批量为已有博主补充介绍（默认只刷新介绍为空的，`--all` 刷新全部）。
- **投资与 AI 汇总导出**: `scripts/export_summary.py` 复用 `scripts/content_summary.py`，支持 `--kind invest|ai|both`、`--hours 24|48|72`、`--blogger-id`、`--tag` 和 `--format markdown|json|html`。
- **输出模板**: Markdown、HTML/CSS 和 JSON 示例模板位于 `templates/`；修改版式优先修改模板，不重复实现分析逻辑。汇总结果属于内容样本研究，不构成具体买卖、仓位或投资建议。
- **取数通道（`fetch_mode`）**: 抖音已对 `aweme/post` 启用 Argus 请求签名校验（缺 `a_bogus`/`msToken`/`uifid`/`webid`/`timestamp`/`fp`/`x-secsdk-web-signature` 任一即被 403 拦截，且 `a_bogus` 会被真实校验，纯 HTTP 无法本地生成）。因此取数有两种通道：
  - `http`：只用 `requests` 打签名接口（历史行为）。
  - `browser`：用 `bsk` 驱动**用户已登录的 Chrome** 打开博主主页，取出页面自身发出的已签名请求 URL，再由 HTTP 侧原样回放（签名算法变更无需改代码）。
  - `auto`（默认）：先试 `http`，命中 Argus 拦截后本 run 内自动切 `browser`。`browser` 不可用或捕获失败时，再兜底用 `ego-browser` 打开博主主页、读取页面已渲染的作品链接，并逐条用解析器核对作者与发布时间。
  配置来源：`config.json` 的 `fetch_mode`，或环境变量 `DOUYIN_FETCH_MODE`；`bsk` 路径可用 `DOUYIN_BSK_BIN` 覆盖（默认探测 `~/.local/bin/bsk`）。
  **ego-browser 兜底只读取页面当前已渲染的作品**：不滚动、无法证明分页或日期覆盖完整，因此结果状态为 `partial`（`error.code=incomplete_capture`），视频仍可入库，但**不推进**最新作品水位。
  **`browser`/`auto` 回退的前提是 Chrome 保持打开并已连接 browser-skill 扩展、`bsk` 守护进程可用**；不满足时报 `browser_unavailable`，不会静默降级为不完整结果。

## 必须遵守的规则

1. `stdout` 必须保持为有效 JSON，诊断信息写入 `stderr`。
2. 大结果必须写入文件并返回文件路径，避免把大量内容直接写入输出。
3. 遇到 WAF 或反爬失败必须明确报告，不得把不完整结果描述为完整结果。
4. 解析器路径必须通过发现机制解析，不得硬编码用户绝对路径。

完整启动、HTTP 写操作、安全同步和恢复说明见 `README.md` 与 `docs/operator-runbook.md`。
