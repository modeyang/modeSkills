---
name: handoff-compact
description: >
  上下文压缩前强制执行记忆检查点门禁：先落盘带显式非原始记录标记的固定五段交接文件并校验完整（未落盘/缺段/截断禁止压缩），再触发上下文压缩（可选 Pi 扩展自动校验并压缩）。
  任何 agent 都能按 4 步流程照做；Pi 用户另附带自动校验压缩与 ≥80% 占用提醒扩展。
  触发词：「交接压缩」「压缩前写交接」「handoff-compact」「上下文快满了怎么办」「/handoff-compact」。
version: 1.1.0
license: MIT
metadata:
  hermes:
    tags: [handoff, compact, context-management, memory, pi-extension, handoff-compact, checkpoint]
---

# handoff-compact

把「压缩前记忆检查点」「写交接文档」与「压缩上下文」串成硬门禁流程：**先让模型把值得保留的事实落盘到 `~/.orca/bots/<bot>/memory/handoff-<YYYYMMDD>.md`，校验文件存在、非空、带显式非原始记录标记、五段齐全且无截断后再回复一行 `HANDOFF_READY <path>`，最后在回合真正空闲（`agent_settled`）且收到本轮回执与门禁通过后触发上下文压缩**。

设计取舍与背景（源自 Pi 扩展注释与 Hermes 机制借鉴）：
- **职责分离**：写交接由模型做（判断哪些事实值得留），压缩由宿主/扩展在 `agent_settled`（真正 idle）后执行（避免回合中途压缩；用户中断则跳过）。
- **压缩前记忆检查点门禁**（借鉴 Hermes `memory_manager.py` 的 `on_pre_compress` 协议）：**未落盘不压缩**——在确认交接文件真实落盘且完整前禁止触发压缩，防止未决事项与实测数字在压缩后永久丢失。
- **显式非散文标记 + 不写半截**（借鉴 Hermes `compression_marker.py` 与 `context_compressor.py`）：顶部加机器可读的非散文标记声明「非原始记录」，既防止后续会话把压缩摘要当成原始对话/工具输出，也避免裸散文省略符（如 `...[truncated]`）被模型模仿并写回业务文件；检测到截断、空段、缺段或缺少回执时一律禁止压缩。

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

> **路径只是参考，不是硬依赖**：非 Orca 环境、目录不存在或不可写时不必照搬——可写到当前项目 `memory/`、`$TMPDIR` 或其他可写位置（可先 `mkdir -p`），最终把**实际绝对路径**写进第 3 步的 `HANDOFF_READY <path>` 即可。

### 第 2 步：写交接文件（显式标记 + 固定五段）

只执行交接落盘：**不要做别的任务，不要调用 subagent**。

写入以下顶部显式标记与固定五段，只写接手要用的事实，不写过程：

```markdown
<!-- handoff-compact: summary (not original transcript) -->
> [交接摘要 · 非原始记录] 本文件为上下文压缩前的事实交接摘要，引用事实需核对所附来源，不得当作原始对话记录。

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

写作与完整性红线：

- **显式标记（硬门禁）**：顶部建议同时保留 `<!-- handoff-compact: summary (not original transcript) -->` 与 `> [交接摘要 · 非原始记录]`，校验门禁强制要求至少包含其中之一以明确区分摘要与原始对话/工具输出；无显式标记的交接文件会被拒绝并取消压缩；
- **事实带来源**：关键结论与数字必须附可追溯来源（文件路径 / commit / 实测数字 / 时间），不得把摘要当原始事实二次外推；
- **已有产物不复制**：代码、报告、PR、diff、ADR 等**只引用路径或 URL**，不复制正文；
- **严禁写入密钥**：禁止写入 API Key、token、密码、Cookie 或其他凭据 / PII；
- **五段齐全、不写半截**：每段必须有实际内容（确实无内容时保留标题并写 `无`，禁止留空或保留 `- ...` 占位符），禁止留下未闭合代码块或 `...[truncated]` 截断残留；
- 若存在用户指定或默认 `focus`，优先确保对应信息完整落盘。

### 第 3 步：检查点自检并回复固定回执（未落盘不压缩）

写入完成后，**必须先自检交接文件满足以下全部检查点**：

1. 文件确实存在于目标路径且为普通文件；
2. 文件非空，顶部包含显式非原始记录标记（`<!-- handoff-compact: summary (not original transcript) -->` 或 `> [交接摘要 · 非原始记录]`，建议同时保留两行）；
3. 五段标题（`## 待你拍板` / `## 已上线` / `## 最近实测数字` / `## 已知坑` / `## 明确未做`）全部齐全，且每段均含实际内容或明确写 `无`（无空段、无纯占位符）；
4. 内容完整无截断（代码块均已闭合，无截断/拒绝残留）。

- **校验未通过（写入失败 / 缺标记 / 缺段 / 空段 / 被截断）**：**禁止回复 `HANDOFF_READY`**，也不得进入第 4 步压缩；必须先补写并重新确认完整。
- **校验全部通过**：**只回复一行**：

```text
HANDOFF_READY <path>
```

其中 `<path>` 为实际写入的绝对路径（如 `/Users/you/.orca/bots/master/memory/handoff-20261227.md`）。

### 第 4 步：校验通过后触发上下文压缩

**前提**：仅当第 3 步检查点校验通过且已输出有效 `HANDOFF_READY <path>` 后，才允许触发压缩（非 Pi 宿主同样遵守「未校验通过不压缩」原则）。按当前宿主环境选择对应机制并传入 `focus`：

| 宿主 / 环境 | 压缩方式 |
| :--- | :--- |
| **Pi（已装 `handoff-compact.ts` 扩展）** | 扩展挂好 `focus`，监听 `message_end` 提取本轮 `HANDOFF_READY <path>` 与截断信号；在 `agent_settled` 时必须已收到本轮 `HANDOFF_READY <path>` 回执（无回执直接取消，绝不回退校验当日已有文件），并校验回执目标文件存在、非空、含显式非原始记录标记、五段齐全且无截断——**任一失败则取消压缩并弹窗提示缺什么**；仅全部通过且非 `event.aborted` 时自动调 `ctx.compact({ customInstructions: focus })` |
| **Pi（未装扩展）** | 先人工/工具确认交接文件通过第 3 步检查点，再执行 `/compact <focus>` |
| **Claude Code / Codex / Antigravity 等** | 先确认交接文件已落盘完整，再执行宿主自带 `/compact`（附 `focus`）或 summarize 流程 |
| **无压缩能力的宿主** | 校验文件完整后，提示用户手动压缩或新开会话，首条消息引用 `HANDOFF_READY <path>` 的文件 |

## Pi 用户：扩展源码、测试与分发

- **随技能附带权威副本**：[`references/handoff-compact.ts`](./references/handoff-compact.ts)
- **本机部署目标路径**：`~/.pi/agent/extensions/handoff-compact.ts`
- **自动化测试**：[`tests/handoff-compact.test.mjs`](./tests/handoff-compact.test.mjs)

### 注册命令与事件钩子

| 入口 | 行为 |
| :--- | :--- |
| `/handoff-compact [focus]` | 发送含显式标记、来源与「未写完禁发回执」要求的交接指令，记录 `focus` |
| `/reload-runtime` | 调用 `ctx.reload()` 重载扩展/技能/提示词/主题/上下文文件（RPC 聊天模式等价 `/reload`） |
| `message_end` | 当 `state.focus` 激活时，检测 assistant 回复是否出现 `stopReason=length` 截断并提取 `HANDOFF_READY <path>` |
| `agent_end` | 落盘 `~/.pi/agent/ctx-usage.json`；未挂 `focus` 且未提醒过时更新状态栏 `ctx <N>%`，≥80% 提醒 `/handoff-compact` |
| `session_start` / `session_compact` | 重置 `warned = false`（`session_start` 同步清理未完成交接状态；`session_compact` 清除状态栏） |
| `agent_settled` | 若 `event?.aborted` 则静默清空不压缩；否则执行检查点门禁（截断信号 / 缺失本轮 `HANDOFF_READY <path>` 回执时直接取消、不回退校验当日已有文件 / `validateHandoffFile` 校验存在、非空、含显式非原始记录标记、五段非空、无未闭合代码块与截断残留），任一失败**不压缩**并 `ctx.ui.notify(..., "warning")` 指明缺项；全部通过后调用 `ctx.compact` |

### 运行自检测试

使用 Node.js 内置测试运行器（需 Node 22.18+ / 24+ 原生 TypeScript 擦除支持，零第三方依赖）：

```bash
node --test skills-unified/03-agent-framework/handoff-compact/tests/handoff-compact.test.mjs
```

### 同步 / 复制到本机或其他环境

- **Pi 环境**：合入 `main` 后，将仓库中的 `references/handoff-compact.ts` 复制到 `~/.pi/agent/extensions/handoff-compact.ts`，然后在聊天里执行 `/reload-runtime`（或 TUI `/reload`）生效：
  ```bash
  cp skills-unified/03-agent-framework/handoff-compact/references/handoff-compact.ts ~/.pi/agent/extensions/handoff-compact.ts
  ```
- **技能软链**：`~/.agents/skills/handoff-compact` 指向主仓 `skills-unified/03-agent-framework/handoff-compact`，主仓拉取最新 `main` 后自动生效。
- **非 Pi agent 环境**：无需安装 `.ts` 扩展，直接加载本 `SKILL.md` 并按「通用 4 步流程」执行即可。

## 关联：与 `handoff` skill 的区别

本机已有 mattpocock 的通用 `handoff` skill，二者定位不同，**互不替换**：

| 维度 | `handoff`（mattpocock） | `handoff-compact`（本技能） |
| :--- | :--- | :--- |
| 落盘位置 | 临时目录（`$TMPDIR` / `/tmp` / `%TEMP%`） | `~/.orca/bots/<bot>/memory/handoff-<YYYYMMDD>.md` |
| 文档结构与标记 | 自由摘要 + `suggested skills` | 显式「非原始记录」标记 + 固定五段 + 事实附来源 |
| 压缩前门禁 | 无 | 检查点门禁校验收到本轮 `HANDOFF_READY <path>` 回执（无回执不回退旧文件）且文件存在/非空/带显式标记/五段齐全/无截断后才压缩 |
| 占用监控 | 无 | Pi 扩展含 ≥80% 提醒与 `~/.pi/agent/ctx-usage.json` 落盘 |
