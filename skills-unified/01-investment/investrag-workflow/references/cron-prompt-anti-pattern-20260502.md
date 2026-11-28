# Cron Job Prompt Anti-Pattern (2026-05-02)

## 核心教训

**症状**：cron job 加载了完整的 `investrag-workflow` skill，prompt 描述了工作流步骤，但 agent 读取 skill 文档后直接输出 `[SILENT]`，什么都没有执行。

**根因**：prompt 是"描述型"的——告诉 agent "你应该执行工作流"，但 agent 理解这是在给它"提供背景知识"，而不是"立即执行任务"。加上下文中存在 `SILENT: If there is nothing new to report, respond with exactly "[SILENT]"` 的指令，agent 判定"既然 skill 文档里没有新的动作指示，就返回 [SILENT]"。

**错误 prompt 结构**：
```markdown
## 定时任务：财经博主抖音监控 + INVESTRAG工作流

### 任务目标
每小时检查财经博主抖音视频，对新视频执行完整INVESTRAG知识库工作流...

---

[IMPORTANT: The user has invoked the "investrag-workflow" skill...]
---
# INVESTRAG Workflow v3.7
[完整的 skill 文档内容，3000+ 字]
---

The user has provided the following instruction: [SILENT if nothing to do]

[SILENT]
```

**正确 prompt 结构**：
```markdown
## 定时任务：财经博主抖音监控 + INVESTRAG工作流

### 任务目标
每小时检查财经博主抖音视频，有新视频则执行完整INVESTRAG工作流。

---

## 第一步：执行环境加载

```bash
cd ~/.hermes/skills/media/douyin-monitor && \
bash -c 'source ~/.config/openclaw/env && python scripts/main.py monitor latest --all'
```

**解析输出**：
- `new_videos == 0` → 输出 [SILENT] 终止
- `new_videos > 0` → 继续下一步
```

---

## 关键区别

| 类型 | 特征 | 结果 |
|------|------|------|
| **描述型** | "你应该执行工作流" + 加载完整 skill 文档 | agent 阅读后返回 [SILENT] |
| **机器执行型** | 实际的 bash 命令 + 明确的输出解析 | agent 真正执行脚本 |

## 修复后的 cron job 关键约束

1. **禁止在 prompt 中加载完整 skill 文档**：把 skill 文档压缩为"关键约束 + 调用命令"，不需要描述性内容
2. **每个步骤必须是可执行的命令**：不只是"执行 Step X"，而是 `bash -c 'source ... && python scripts/...'`
3. **输出解析必须明确**：告诉 agent 如何从 stdout 提取关键字段（new_videos 等）
4. **条件分支必须明确**：`if [ "$NEW" -gt 0 ]; then ...; else echo "[SILENT]"; fi`

## 验证方法

修改 cron job prompt 后，手动执行 `cron job run` 并检查：
1. 输出文件大小是否 > 10KB（真正执行了）
2. 是否包含实际命令输出（而非只有 skill 文档）
3. `videos.processed` 标志是否被更新
