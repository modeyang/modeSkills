# FinAgent Monitor 项目交接

> 重建说明：原 `/tmp/finagent-monitor-handoff-2026-09-21.md` 已不存在，本文件依据当前会话中已验证的项目状态重建。详细代码变更以 Git 提交和当前文件为准，不在此复制 diff。

## 当前状态

- 工作目录：`/Users/yanggenxing/agent_knb/skills/finagent-monitor`
- 分支：`main`
- GitHub：`main` 已与 `origin/main` 同步
- 关键提交：`c866865e feat(finagent): route investment signals through workflow`
- Dashboard 当前由 macOS 用户级 launchd 管理
- Dashboard 地址：`http://127.0.0.1:8766`

## 已完成改造

### Dashboard 看板

关键文件：

- `dashboard/app.py`
- `dashboard/queries.py`
- `dashboard/templates/index.html`
- `dashboard/static/dashboard.js`
- `dashboard/static/dashboard.css`
- `dashboard/tests/test_app.py`
- `dashboard/tests/test_queries.py`

已完成：

- SQLite 查询改为只读，不在请求期间创建表或索引。
- 新增只读 API：`/api/health`、`/api/runs`、`/api/sources`、`/api/events`。
- 首页增加数据健康条、数据数量、最新时间和默认投资视图契约。
- 默认投资视图为最近 24 小时、已有 Signal、score >= 60。
- 保留 Feed、报告、博主、Trace Detail 功能。
- Dashboard 只绑定本机回环地址，不应直接暴露公网。

### INVESTRAG 入库链路

关键文件：

- `scripts/fact_signal_invest_analyzer.py`
- `scripts/investrag_workflow_bridge.py`
- `scripts/finagent-invest-analyze.sh`
- `AGENTS.md`
- `SKILL.md`
- `scripts/v3/README.md`

已完成：

- A/B 级信号不再由 analyzer 直接写 `03_memory/signals`。
- analyzer 通过 `/Users/yanggenxing/.hermes/skills/investment/investrag-workflow/scripts/run_workflow.py` 调用 Harness。
- workflow adapter 负责 raw、source_index、extracted、evidence、signal 和 memory decision 的关联产物。
- 保留 `fact_signal_id`、`event_key`、`source_refs`、`evidence_refs`、`expiry`、`trigger`、`invalid_if` 和验证状态。
- workflow 失败时不推进 analyzer 状态游标。
- analyzer 默认禁用 Signal Feishu push，避免 `--apply` 隐式发送消息。
- 单一 FinAgent 来源不会自动伪造 chain/framework，memory 阶段记录 deferred decision。

### Dashboard launchd 服务

关键文件：

- `references/com.nexalpha.finagent-monitor.dashboard.plist`
- `scripts/finagent-dashboard-service.sh`

服务信息：

- Label：`com.nexalpha.finagent-monitor.dashboard`
- 端口：`8766`
- 工作目录：当前项目目录
- 日志：`logs/finagent-dashboard.log`、`logs/finagent-dashboard-error.log`
- 用户级 LaunchAgent，不需要 sudo

启停命令：

```bash
bash scripts/finagent-dashboard-service.sh install
bash scripts/finagent-dashboard-service.sh status
bash scripts/finagent-dashboard-service.sh restart
bash scripts/finagent-dashboard-service.sh stop
bash scripts/finagent-dashboard-service.sh uninstall
```

当前已验证服务处于 running，`/api/health` 返回 `status: ok`，8766 端口监听正常。

## 验证结果

已通过：

```text
Dashboard tests: 44 passed
FinAgent v3 tests: 54 passed
Python syntax checks: passed
plist validation: passed
shell syntax checks: passed
adapter isolated E2E: passed
git diff --check: passed
```

已验证的健康数据曾包括：约 2.4 万条入库内容、2.4 万条 Signal、2.3 万事件、DLQ pending 为 0。实时数值应以 `/api/health` 为准。

## 当前未提交文件

最近检查时，以下属于本地未提交状态：

- `README.md`
- `references/com.nexalpha.finagent-monitor.dashboard.plist`
- `scripts/finagent-dashboard-service.sh`
- `.DS_Store`
- `MEMORY.md`
- `scripts/daily_news_brief.sh`
- `scripts/v3/data/feedback_weights.json`
- `scripts/v3/data/finagent_monitor_v3.db`
- `.workbuddy-ai/`

不要提交生产 SQLite、个人 MEMORY、`.DS_Store`、运行时目录或 `.workbuddy-ai/`。

## 后续建议

1. 先审阅并提交 Dashboard 服务相关三个目标文件及 README 的端口更新。
2. 为 `scripts/investrag_workflow_bridge.py` 增加专门单元测试，覆盖幂等、缺失 adapter、非法 JSON、evidence 引用和 workflow 失败游标不推进。
3. 生产执行 analyzer `--apply` 前，使用隔离 KB root 和 Harness DB 验证当前 INVESTRAG schema。
4. Dashboard 全量 Feed 查询可能很慢；默认投资视图性能正常，但无筛选全量 Feed 需要限制时间窗口和分页。
5. 不要修改当前 launchd 服务端口回到 8765，除非先确认端口释放。

## 推荐后续技能

- `handoff`：继续维护本交接文档。
- `finagent-monitor`：运行采集、Dashboard 和监控链路。
- `investrag-workflow`：验证完整 KB 入库链路。
- `tdd`：为 workflow adapter 增加测试。
- `diagnosing-bugs`：排查 Dashboard、launchd 或 workflow 失败。
- `code-review`：提交服务文件前审查改动。

## 敏感信息说明

本交接文档不包含 API key、密码、token 或个人隐私信息。Dashboard 仅绑定 `127.0.0.1`，不应未经安全审查暴露到公网。
