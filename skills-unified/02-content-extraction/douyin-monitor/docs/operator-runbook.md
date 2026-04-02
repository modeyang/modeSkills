# Douyin Monitor Operator Runbook

Last updated: 2026-03-28

## 1. 目标与范围

本手册用于日常运维 `douyin-monitor`，覆盖：

- cron 定时执行建议
- pending 队列巡检、清理与重试
- 损坏 JSON 自动恢复后的人工处理
- 常见故障排查
- 安全回滚与恢复

默认主入口：

```bash
python scripts/main.py --help
```

## 2. cron 配置建议与示例

### 2.1 基本建议

- 使用 `scripts/main.py` 作为唯一调度入口。
- 将 `DOUYIN_COOKIE` 放到仅运维可读文件（如 `~/.config/douyin-monitor/env`，权限 `600`）。
- 所有 stdout/stderr 落盘到 `user-data/` 下独立日志文件。
- 避免多个 cron 同时写同一业务文件；同类任务尽量错峰。

### 2.2 环境文件示例

```bash
mkdir -p ~/.config/douyin-monitor
cat > ~/.config/douyin-monitor/env <<'EOF'
export SKILL_DIR="$HOME/.agents/skills/douyin-monitor"

# 推荐：自动从浏览器读取 douyin.com Cookie（需本机浏览器已登录抖音）
export DOUYIN_COOKIE_AUTO=1
export DOUYIN_COOKIE_HELPER_DIR="$HOME/.agents/skills/browser-cookie-helper"
export DOUYIN_COOKIE_BROWSER=chrome

# 可选：手动 Cookie（若设置将覆盖自动获取）
# export DOUYIN_COOKIE='sessionid=xxx;ttwid=xxx;...'
EOF
chmod 600 ~/.config/douyin-monitor/env
```

### 2.3 crontab 示例

```cron
# 每 30 分钟检查所有启用博主最新作品
*/30 * * * * . ~/.config/douyin-monitor/env && cd "$SKILL_DIR" && python scripts/main.py monitor latest --all >> user-data/cron-latest.log 2>> user-data/cron-latest.err

# 每天 08:10 重试 pending 队列
10 8 * * * . ~/.config/douyin-monitor/env && cd "$SKILL_DIR" && python scripts/main.py blogger retry-pending >> user-data/cron-pending.log 2>> user-data/cron-pending.err

# 每天 08:20 输出 pending 快照（便于巡检）
20 8 * * * . ~/.config/douyin-monitor/env && cd "$SKILL_DIR" && python scripts/main.py blogger pending list >> user-data/cron-pending-list.log 2>> user-data/cron-pending-list.err
```

## 3. pending queue 日常检查与清理/重试

### 3.1 每日巡检

```bash
python scripts/main.py blogger pending list
```

关注字段：

- `total_pending`: 待处理总数
- `items[].ref`: 失败短链
- `items[].reason`: 失败原因

### 3.2 重试流程

```bash
python scripts/main.py blogger retry-pending
python scripts/main.py blogger pending list
```

判定标准：

- `resolved` 增长：说明短链已可解析，项会自动出队。
- `remaining` 持续不降：进入人工清理或故障排查。

### 3.3 人工清理（保守）

1. 先备份队列文件：
```bash
cp user-data/import-pending.json user-data/import-pending.json.manual-backup.$(date +%Y%m%dT%H%M%S)
```
2. 清空队列（仅在确认短链长期失效时）：
```bash
printf '[]\n' > user-data/import-pending.json
```
3. 立即重新跑一次监控，确认没有新的系统性失败：
```bash
python scripts/main.py monitor latest --all
```

## 4. 损坏 JSON 恢复与 `*.corrupt.*` 备份处理

当 `bloggers.json`、`state.json`、`import-pending.json` 出现 JSON 解析错误时，系统会：

1. 将损坏文件重命名为 `*.corrupt.<timestamp>`
2. 以安全默认值原子重建原文件（`[]` 或 `{}`）

### 4.1 巡检命令

```bash
ls -1 user-data/*.corrupt.* 2>/dev/null || true
```

### 4.2 恢复步骤（建议）

1. 暂停 cron（避免恢复过程中并发写入）。
2. 检查损坏备份内容，判断是否仍可人工修复：
```bash
python3 -m json.tool user-data/bloggers.json.corrupt.<timestamp> >/dev/null
```
3. 若备份可读且数据更完整，先备份当前文件，再覆盖恢复：
```bash
cp user-data/bloggers.json user-data/bloggers.json.pre-restore.$(date +%Y%m%dT%H%M%S)
cp user-data/bloggers.json.corrupt.<timestamp> user-data/bloggers.json
```
4. 运行一致性修复命令：
```bash
python scripts/main.py state migrate --apply
python scripts/main.py state normalize-keys --apply
python scripts/main.py blogger pending list
```
5. 恢复 cron。

## 5. 常见故障排查

### 5.1 Cookie 过期 / 无效

现象：

- 大量请求失败，错误集中在认证相关消息
- 新增博主或监控均失败

处理：

1. 更新 `DOUYIN_COOKIE`（推荐环境变量方式）。
2. 本地快速验证：
```bash
python scripts/main.py monitor latest --all
```
3. 验证成功后再恢复定时任务。

### 5.2 网络错误（超时/连接失败）

现象：

- 间歇性失败，`succeeded` 波动明显
- 某一时段错误激增

处理：

1. 先重试一次同命令确认是否瞬时问题。
2. 检查出口网络、DNS、代理策略。
3. 必要时降低并发任务密度（错峰 cron）。

### 5.3 部分博主失败（其他博主正常）

现象：

- 批量任务仅少量博主失败

处理：

1. 单独定位失败对象：
```bash
python scripts/main.py monitor latest --blogger <alias-or-bid>
```
2. 如果是短链解析问题，走 pending 重试流程。
3. 长期异常可临时禁用该博主，避免影响整体任务：
```bash
python scripts/main.py blogger disable <alias-or-bid>
```

## 6. 安全回滚 / 恢复步骤

### 6.1 发布后异常的标准回滚

1. 暂停所有 cron。
2. 备份当前运行数据：
```bash
tar -czf user-data-backup-$(date +%Y%m%dT%H%M%S).tgz user-data/
```
3. 将代码回到最近已验证提交（例如 Phase 7/Phase 8 验证通过提交）。
4. 运行最小验证：
```bash
uv run pytest tests -q
python3 -m py_compile scripts/*.py tests/*.py douyin_monitor.py
```
5. 先手工执行一次关键命令确认输出正常，再恢复 cron。

### 6.2 数据恢复优先级

1. 优先恢复 `user-data/bloggers.json`（注册表）
2. 其次恢复 `user-data/state.json`（状态）
3. 最后处理 `user-data/import-pending.json`（可重建）

## 7. 值班检查清单

- [ ] `python scripts/main.py blogger pending list` 无异常增长
- [ ] `user-data/*.corrupt.*` 无新增，或新增已处理
- [ ] 最近一次 `monitor latest --all` 返回 JSON 结构完整
- [ ] 定时任务日志无持续认证失败/网络失败
