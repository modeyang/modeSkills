// /handoff-compact [重点保留什么]
// 一个命令做两件事：先让 agent 把交接写进 ~/.orca/bots/master/memory/handoff-<日期>.md，
// 这一轮跑完后自动触发上下文压缩。压缩指令带上用户给的重点。
//
// 设计取舍：写交接必须由模型做（要判断哪些事实值得留），压缩必须由扩展做
// （slash 命令无法自己触发 /compact）。所以 command 只负责发指令 + 挂旗，
// agent_settled（真正 idle）时再压缩，避免在一轮中途压。

// 按当前 bot 解析目录：Orca 会给每个 bot 一个 workspace（~/.orca/bots/<name>），
// 写死 master 会让其它 bot 的交接落错地方。取不到就退回 master。
function handoffDir(): string {
  // cwd 在 Orca bot 会话里是项目目录（如 ~/INVESTRAG），不是 bot workspace，
  // 所以不能只看 cwd。PI_SESSION_FILE 的目录名是 workspace 路径编码，最可靠。
  const enc = process.env.PI_SESSION_FILE ?? "";
  const fromSession = enc.match(/--Users-[^/]*?-\.orca-bots-([a-z0-9-]+)--/i)?.[1];
  const fromCwd = process.cwd().match(/\/\.orca\/bots\/([^/]+)/)?.[1];
  const bot = fromSession ?? fromCwd ?? process.env.ORCA_BOT_NAME ?? "master";
  return `${process.env.HOME}/.orca/bots/${bot}/memory`;
}

// 80% 就提示一次，压缩完成后重新计。阈值写死：宁可早提醒，不想错过。
const WARN_PERCENT = 80;

type State = { focus: string | null; warned: boolean };
const globalKey = "__piHandoffCompactState";
const state: State = ((globalThis as any)[globalKey] ??= { focus: null, warned: false });

function today(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}`;
}

export default function (pi) {
  // RPC 模式（Orca 的 bot 聊天）没有内建 /reload，它是 TUI 命令。
  // 但 RPC 会分发扩展命令，所以这里注册一个等价入口：
  pi.registerCommand("reload-runtime", {
    description: "重载扩展/技能/提示词/主题/上下文文件（等价 TUI 的 /reload，可在聊天里用）",
    handler: async (_args, ctx) => {
      await ctx.reload();
    },
  });

  pi.registerCommand("handoff-compact", {
    description: "先把交接写入 memory/handoff-<日期>.md，然后压缩上下文",
    handler: async (args, ctx) => {
      const focus = (args ?? "").trim();
      state.focus = focus || "保留未决事项、实测数字、待决策清单与关键路径";
      const file = `${handoffDir()}/handoff-${today()}.md`;

      ctx.sendUserMessage(
        [
          "现在执行交接落盘，不要做别的任务，不要调用 subagent。",
          `把本次会话写成交接文件：${file}`,
          "固定五段，只写接手要用的事实、不写过程：",
          "## 待你拍板 / ## 已上线 / ## 最近实测数字 / ## 已知坑 / ## 明确未做",
          "已有产物用路径或 URL 引用，不复制正文；不写密钥。",
          "然后只回复一行：HANDOFF_READY " + file,
          `压缩时要重点保留：${state.focus}`,
        ].join("\n"),
      );
    },
  });

  // 上下文占用 ≥80% 提示一次（压缩或新会话后重置）
  pi.on("agent_end", async (_event, ctx) => {
    const usage = ctx.getContextUsage?.();
    if (!usage?.percent) return;
    // 落盘一份，供外部（master 用 bash / 看板）读取；否则占用只能显示在 TUI 页脚里
    try {
      const { writeFile } = await import("node:fs/promises");
      await writeFile(
        `${process.env.HOME}/.pi/agent/ctx-usage.json`,
        JSON.stringify({ tokens: usage.tokens, contextWindow: usage.contextWindow, percent: usage.percent, at: new Date().toISOString(), pid: process.pid }, null, 1),
      );
    } catch { /* 落盘失败不影响告警 */ }
    if (state.focus || state.warned) return;
    ctx.ui.setStatus("ctx", `ctx ${Math.round(usage.percent)}%`);
    if (usage.percent < WARN_PERCENT) return;
    state.warned = true;
    ctx.ui.notify(
      `上下文已占 ${Math.round(usage.percent)}%（约 ${Math.round((usage.tokens ?? 0) / 1000)}k / ${Math.round(usage.contextWindow / 1000)}k），建议 /handoff-compact`,
      "warning",
    );
  });

  pi.on("session_start", async () => {
    state.warned = false;
  });

  pi.on("session_compact", async (_event, ctx) => {
    state.warned = false;
    ctx.ui.setStatus("ctx", undefined);
  });

  pi.on("agent_settled", async (event, ctx) => {
    if (!state.focus) return;
    if (event?.aborted) {
      state.focus = null; // 用户中断了，不压缩
      return;
    }
    const focus = state.focus;
    state.focus = null;
    ctx.compact({
      customInstructions: focus,
      onComplete: () => ctx.ui.notify("交接已写入，上下文已压缩", "info"),
      onError: (err) => ctx.ui.notify(`压缩失败：${err.message}`, "error"),
    });
  });
}
