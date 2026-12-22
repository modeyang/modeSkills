---
name: handoff-compact
description: >
  上下文压缩前先落盘固定五段交接文件，再触发上下文压缩（可选 Pi 扩展自动执行）。
  任何 agent 都能按 4 步流程照做；Pi 用户另附带自动压缩与 ≥80% 占用提醒扩展。
  触发词：「交接压缩」「压缩前写交接」「handoff-compact」「上下文快满了怎么办」「/handoff-compact」。
version: 1.0.0
license: MIT
metadata:
  hermes:
    tags: [handoff, compact, context-management, memory, pi-extension, handoff-compact]
---

# handoff-compact

把「写交接文档」与「压缩上下文」串成固定流程：**先让模型把值得保留的事实落盘到 `~/.orca/bots/<bot>/memory/handoff-<YYYYMMDD>.md`，回复一行 `HANDOFF_READY <path>`，再在回合真正空闲后触发上下文压缩**。

设计取舍（源自原 Pi 扩展注释）：写交接必须由模型做（要判断哪些事实值得留），压缩必须由宿主/扩展在真正 idle（`agent_settled`）后执行（避免一轮中途压缩；用户中断则不压缩）。

## 何时使用

- 上下文占用 **≥80%**（或宿主弹出压缩预警）；
- 长会话收尾、切换阶段或交接给另一个 agent / 新会话前；
- 用户明确说 `/handoff-compact`、「交接压缩」、「压缩前写交接」、「上下文快满了怎么办」。

## 参数：`focus`

压缩时重点保留的内容，可通过命令参数或用户补充说明覆盖。

- 默认值：`保留未决事项、实测数字、待决策清单与关键路径`
- 示例：`/handoff-compact 保留 PR #123 的测试失败输出、待确认的 schema 变更与回滚命令`

## 通用 4 步流程（不依赖 Pi，任何 agent 都能照做）

### 第 1 步：解析交接文件路径

目标格式：`~/.orca/bots/<bot>/memory/handoff-<YYYYMMDD>.md`（日期为本地 `YYYYMMDD`）。

`<bot>` 按以下优先级解析（与 Pi 扩展 `handoffDir()` 一致）：

1. **`PI_SESSION_FILE`**：匹配正则 `/--Users-[^/]*?-\.orca-bots-([a-z0-9-]+)--/i` 取第 1 捕获组（Orca 会话里 `cwd` 常指向项目目录而非 bot workspace，因此会话文件编码最可靠）；
2. **当前工作目录 `cwd`**：匹配 `/\/\.orca\/bots\/([^/]+)/` 取第 1 捕获组；
3. **环境变量 `ORCA_BOT_NAME`**；
4. **回落 `master`**。

> **路径只是参考，不是硬依赖**：`~/.orca/bots/<bot>/memory/` 是 Orca bot 环境里的默认落盘位置；非 Orca 环境、目录不存在或不可写时**不必照搬**——写到当前项目的 `memory/`、`$TMPDIR`（通用 `handoff` skill 的做法）或其他顺手位置，或问用户；位置可写时可先 `mkdir -p`。最终把**实际路径**写进第 3 步的 `HANDOFF_READY <path>` 即可。

### 第 2 步：写交接文件（固定五段）

只执行交接落盘：**不要做别的任务，不要调用 subagent**。

写入以下固定五段，只写接手要用的事实，不写过程：

```markdown
## 待你拍板
- ...

## 已上线
- ...

## 最近实测数字
- ...

## 已知坑
- ...

## 明确未做
- ...
```

写作红线：

- 已有产物（代码、报告、PR、diff、ADR 等）**只引用路径或 URL**，不复制正文；
- **严禁写入密钥**（API Key、token、密码、Cookie 或其他凭据 / PII）；
- 若存在用户指定或默认 `focus`，优先确保对应信息完整落盘；
- 某一段确实无内容时保留标题并写 `无`，不要省略五段结构。

### 第 3 步：回复固定回执

写完交接文件后，**只回复一行**：

```text
HANDOFF_READY <path>
```

其中 `<path>` 为实际写入的绝对路径（如 `/Users/you/.orca/bots/master/memory/handoff-20261222.md`）。

### 第 4 步：触发上下文压缩

按当前宿主环境选择对应机制，并传入 `focus`：

| 宿主 / 环境 | 压缩方式 |
| :--- | :--- |
| **Pi（已装 `handoff-compact.ts` 扩展）** | 无需手动操作：扩展挂好 `focus` 旗标，在 `agent_settled`（真正 idle）时自动调 `ctx.compact({ customInstructions: focus })`；若本轮被中断（`aborted`）则跳过压缩 |
| **Pi（未装扩展）** | 用户或宿主执行 `/compact <focus>` |
| **Claude Code / Codex / Antigravity 等** | 宿主执行自带 `/compact`（附 `focus` 作为保留重点）或 summarize 流程 |
| **无压缩能力的宿主** | 提示用户手动压缩或新开会话，首条消息引用 `HANDOFF_READY <path>` 的文件 |

## Pi 用户：扩展源码与可选增强

- **本机原路径**：`~/.pi/agent/extensions/handoff-compact.ts`（110 行）
- **随技能附带副本**：[`references/handoff-compact.ts`](./references/handoff-compact.ts)（与原文件一致，供复制到其他机器/环境安装）

### 注册命令

| 命令 | 说明 |
| :--- | :--- |
| `/handoff-compact [focus]` | 给 agent 发交接指令（第 1–3 步）并挂 `focus` 旗标，等本轮 `agent_settled` 后自动压缩 |
| `/reload-runtime` | 调用 `ctx.reload()` 重载扩展/技能/提示词/主题/上下文文件（RPC 聊天模式没有内建 TUI `/reload`，用此等价入口） |

### 自动监控与事件钩子

| 事件 | 行为 |
| :--- | :--- |
| `agent_end` | 若 `ctx.getContextUsage()?.percent` 有值，落盘 `~/.pi/agent/ctx-usage.json`（含 `tokens`、`contextWindow`、`percent`、`at`、`pid`，失败静默忽略不影响告警）；若未挂 `focus` 且未提醒过，更新状态栏 `ctx <N>%`，当占用 **≥80%**（`WARN_PERCENT = 80`）时提醒一次建议 `/handoff-compact` |
| `session_start` | 重置 `warned = false` |
| `session_compact` | 重置 `warned = false` 并清除状态栏 `ctx` |
| `agent_settled` | 若挂有 `focus`：若 `event?.aborted` 为真则清空旗标**不压缩**；否则清空旗标并调 `ctx.compact({ customInstructions: focus })`，完成后通知结果 |

实现细节备注：

- 状态保存在 `globalThis.__piHandoffCompactState`（`{ focus, warned }`）。
- 原文件第 2 行注释写着 `~/.orca/bots/master/memory/handoff-<日期>.md`，实际代码走 `handoffDir()` 动态解析 bot 名，仅在取不到时回落 `master`。

### 复制到其他机器 / 其他环境

- **Pi 环境**：将本技能的 `references/handoff-compact.ts` 复制到目标机器的 `~/.pi/agent/extensions/handoff-compact.ts`，然后执行 `/reload` 或聊天内 `/reload-runtime` 即可生效。
- **非 Pi agent 环境**：**不需要安装 `.ts` 扩展**，直接加载本 `SKILL.md` 并按「通用 4 步流程」执行，压缩步骤映射到该宿主自己的 compact / summarize 能力。

## 关联：与 `handoff` skill 的区别

本机已有 mattpocock 的通用 [`handoff`](~/.agents/skills/handoff/SKILL.md) skill，二者定位不同，**互不替换**：

| 维度 | `handoff`（mattpocock） | `handoff-compact`（本技能） |
| :--- | :--- | :--- |
| 落盘位置 | 临时目录（`$TMPDIR` / `/tmp` / `%TEMP%`），不写 workspace | `~/.orca/bots/<bot>/memory/handoff-<YYYYMMDD>.md` |
| 文档结构 | 自由摘要 + 含 `suggested skills` 段 | 固定五段（待你拍板 / 已上线 / 最近实测数字 / 已知坑 / 明确未做） |
| 回执与压缩 | 无固定回执，不含上下文压缩 | 回复 `HANDOFF_READY <path>` + 第 4 步触发压缩（Pi 扩展自动） |
| 占用监控 | 无 | Pi 扩展含 ≥80% 提醒与 `~/.pi/agent/ctx-usage.json` 落盘 |
| 适用场景 | 跨会话/跨 agent 临时交接 | Orca bot 记忆留存 + 上下文满载瘦身 |
