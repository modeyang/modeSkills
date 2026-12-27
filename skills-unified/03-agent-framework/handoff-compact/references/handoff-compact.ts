// /handoff-compact [重点保留什么]
// 一个命令做两件事：先让 agent 把交接写进 ~/.orca/bots/<bot>/memory/handoff-<日期>.md，
// 这一轮跑完并在检查点校验通过后自动触发上下文压缩。压缩指令带上用户给的重点。
//
// 设计取舍：
// 1. 写交接必须由模型做（要判断哪些事实值得留），压缩必须由扩展做
//    （slash 命令无法自己触发 /compact）。所以 command 只负责发指令 + 挂旗，
//    agent_settled（真正 idle）时再校验并压缩，避免在一轮中途压。
// 2. 压缩前记忆检查点门禁（借鉴 Hermes memory_manager.py on_pre_compress 协议）：
//    未确认交接文件真实落盘、非空且五段齐全，禁止触发压缩，防止丢失未决事项与实测事实。
// 3. 显式非散文摘要标记 + 不写半截防护（借鉴 Hermes compression_marker.py 与
//    context_compressor.py）：使用 HTML 注释 + 固定前缀引用块标明「非原始记录」，
//    避免后续会话把摘要误当原始对话/工具输出，同时避免裸 `...[truncated]` 散文标记被模型
//    模仿写回正文；检测到截断（stopReason=length / 未闭合代码围栏 / 缺段 / 无回执）一律不压缩。

import { readFile, stat, writeFile } from "node:fs/promises";

export const DEFAULT_FOCUS = "保留未决事项、实测数字、待决策清单与关键路径";

export const REQUIRED_SECTIONS = [
  "## 待你拍板",
  "## 已上线",
  "## 最近实测数字",
  "## 已知坑",
  "## 明确未做",
] as const;

// 显式非散文标记：明确区分压缩交接摘要与原始记录，防止后续轮次把摘要误当原始事实或模仿散文省略符。
export const SUMMARY_MARKER_COMMENT =
  "<!-- handoff-compact: summary (not original transcript) -->";
export const SUMMARY_MARKER_CALLOUT = "> [交接摘要 · 非原始记录]";

const TRUNCATION_LEAK_PATTERNS = [
  /⟪HERMES-CONTEXT-COMPRESSION:/i,
  /\.\.\.\[truncated\]/i,
];

const PLACEHOLDER_LINE_RE =
  /^(?:[-*+]\s*)?(?:\.{2,}|…+)?\s*$/;

export type HandoffValidationResult = {
  ok: boolean;
  reasons: string[];
  missingSections: string[];
  emptySections: string[];
  hasSummaryMarker: boolean;
  truncated: boolean;
};

type State = {
  focus: string | null;
  warned: boolean;
  expectedFile: string | null;
  readyPath: string | null;
  sawAssistantMessage: boolean;
  truncatedReply: boolean;
};

// 80% 就提示一次，压缩完成后重新计。阈值写死：宁可早提醒，不想错过。
const WARN_PERCENT = 80;
const globalKey = "__piHandoffCompactState";

function getState(): State {
  const g = globalThis as Record<string, unknown>;
  let s = g[globalKey] as State | undefined;
  if (!s) {
    s = {
      focus: null,
      warned: false,
      expectedFile: null,
      readyPath: null,
      sawAssistantMessage: false,
      truncatedReply: false,
    };
    g[globalKey] = s;
  }
  return s;
}

function clearPendingHandoff(state: State): void {
  state.focus = null;
  state.expectedFile = null;
  state.readyPath = null;
  state.sawAssistantMessage = false;
  state.truncatedReply = false;
}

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

function today(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}`;
}

function hasMeaningfulBody(lines: string[]): boolean {
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    if (/^<!--.*-->$/.test(line)) continue;
    if (PLACEHOLDER_LINE_RE.test(line)) continue;
    return true;
  }
  return false;
}

export function validateHandoffContent(content: string): HandoffValidationResult {
  const normalized = (content ?? "").replace(/\r\n?/g, "\n");
  const hasSummaryMarker =
    normalized.includes(SUMMARY_MARKER_COMMENT) ||
    normalized.includes(SUMMARY_MARKER_CALLOUT);

  if (!normalized.trim()) {
    return {
      ok: false,
      reasons: ["交接文件内容为空"],
      missingSections: [...REQUIRED_SECTIONS],
      emptySections: [],
      hasSummaryMarker,
      truncated: false,
    };
  }

  const lines = normalized.split("\n");
  let fenceChar: string | null = null;
  let fenceLen = 0;

  const sectionBodies = new Map<string, string[]>();
  let currentHeading: string | null = null;

  for (const line of lines) {
    const trimmed = line.trim();
    const fenceMatch = trimmed.match(/^(`{3,}|~{3,})/);
    if (fenceMatch) {
      const marker = fenceMatch[1];
      if (!fenceChar) {
        fenceChar = marker[0];
        fenceLen = marker.length;
      } else if (
        marker[0] === fenceChar &&
        marker.length >= fenceLen &&
        trimmed.slice(marker.length).trim() === ""
      ) {
        fenceChar = null;
        fenceLen = 0;
      }
      if (currentHeading !== null) {
        sectionBodies.get(currentHeading)?.push(line);
      }
      continue;
    }

    if (!fenceChar) {
      const headingMatch = line.match(/^##\s+(.+?)\s*$/);
      if (headingMatch) {
        currentHeading = `## ${headingMatch[1].trim()}`;
        if (!sectionBodies.has(currentHeading)) {
          sectionBodies.set(currentHeading, []);
        }
        continue;
      }
    }

    if (currentHeading !== null) {
      sectionBodies.get(currentHeading)?.push(line);
    }
  }

  const missingSections: string[] = [];
  const emptySections: string[] = [];

  for (const section of REQUIRED_SECTIONS) {
    const body = sectionBodies.get(section);
    if (!body) {
      missingSections.push(section);
    } else if (!hasMeaningfulBody(body)) {
      emptySections.push(section);
    }
  }

  const hasUnclosedFence = fenceChar !== null;
  const hasTruncationLeak = TRUNCATION_LEAK_PATTERNS.some((re) => re.test(normalized));
  const truncated = hasUnclosedFence || hasTruncationLeak;

  const reasons: string[] = [];
  if (missingSections.length > 0) {
    reasons.push(`缺少必填段落：${missingSections.join("、")}`);
  }
  if (emptySections.length > 0) {
    reasons.push(`以下段落为空或仅含占位符（无内容请写「无」）：${emptySections.join("、")}`);
  }
  if (hasUnclosedFence) {
    reasons.push("检测到未闭合的代码块，交接文件疑似被截断");
  }
  if (hasTruncationLeak) {
    reasons.push("检测到截断残留标记，交接文件不完整");
  }

  return {
    ok: reasons.length === 0,
    reasons,
    missingSections,
    emptySections,
    hasSummaryMarker,
    truncated,
  };
}

export async function validateHandoffFile(filePath: string): Promise<HandoffValidationResult> {
  const trimmed = (filePath ?? "").trim();
  if (!trimmed) {
    return {
      ok: false,
      reasons: ["未提供交接文件路径"],
      missingSections: [...REQUIRED_SECTIONS],
      emptySections: [],
      hasSummaryMarker: false,
      truncated: false,
    };
  }

  try {
    const info = await stat(trimmed);
    if (!info.isFile()) {
      return {
        ok: false,
        reasons: [`交接路径不是普通文件：${trimmed}`],
        missingSections: [...REQUIRED_SECTIONS],
        emptySections: [],
        hasSummaryMarker: false,
        truncated: false,
      };
    }
    const content = await readFile(trimmed, "utf8");
    return validateHandoffContent(content);
  } catch (err: any) {
    const reason =
      err?.code === "ENOENT"
        ? `交接文件不存在：${trimmed}`
        : `读取交接文件失败（${err?.message ?? String(err)}）：${trimmed}`;
    return {
      ok: false,
      reasons: [reason],
      missingSections: [...REQUIRED_SECTIONS],
      emptySections: [],
      hasSummaryMarker: false,
      truncated: false,
    };
  }
}

function extractAssistantText(message: any): string {
  if (!message) return "";
  if (typeof message.content === "string") return message.content;
  if (Array.isArray(message.content)) {
    return message.content
      .filter((block: any) => block?.type === "text" && typeof block?.text === "string")
      .map((block: any) => block.text)
      .join("\n");
  }
  return "";
}

export function extractHandoffReadyPath(text: string): string | null {
  if (!text) return null;
  let found: string | null = null;
  for (const rawLine of text.replace(/\r\n?/g, "\n").split("\n")) {
    let line = rawLine.trim();
    if (line.startsWith("`") && line.endsWith("`") && line.length >= 2) {
      line = line.slice(1, -1).trim();
    }
    const m = line.match(/^HANDOFF_READY\s+(.+)$/);
    if (!m) continue;
    let candidate = m[1].trim();
    if (
      (candidate.startsWith("`") && candidate.endsWith("`")) ||
      (candidate.startsWith('"') && candidate.endsWith('"')) ||
      (candidate.startsWith("'") && candidate.endsWith("'"))
    ) {
      candidate = candidate.slice(1, -1).trim();
    }
    if (!candidate) continue;
    if (candidate.startsWith("~/") && process.env.HOME) {
      candidate = `${process.env.HOME}${candidate.slice(1)}`;
    }
    found = candidate;
  }
  return found;
}

export default function (pi: any) {
  // RPC 模式（Orca 的 bot 聊天）没有内建 /reload，它是 TUI 命令。
  // 但 RPC 会分发扩展命令，所以这里注册一个等价入口：
  pi.registerCommand("reload-runtime", {
    description: "重载扩展/技能/提示词/主题/上下文文件（等价 TUI 的 /reload，可在聊天里用）",
    handler: async (_args: any, ctx: any) => {
      await ctx.reload();
    },
  });

  pi.registerCommand("handoff-compact", {
    description: "先把交接写入 memory/handoff-<日期>.md，校验完整后再压缩上下文",
    handler: async (args: any, ctx: any) => {
      const state = getState();
      const focus = (args ?? "").trim();
      const file = `${handoffDir()}/handoff-${today()}.md`;

      state.focus = focus || DEFAULT_FOCUS;
      state.expectedFile = file;
      state.readyPath = null;
      state.sawAssistantMessage = false;
      state.truncatedReply = false;

      ctx.sendUserMessage(
        [
          "现在执行交接落盘，不要做别的任务，不要调用 subagent。",
          `把本次会话写成交接文件：${file}`,
          "文件顶部必须包含显式非原始记录标记：",
          SUMMARY_MARKER_COMMENT,
          `${SUMMARY_MARKER_CALLOUT} 本文件为上下文压缩前的事实交接摘要，引用事实需核对所附来源，不得当作原始对话记录。`,
          "固定五段，只写接手要用的事实、不写过程（每段必须有内容，确实无内容写「无」）：",
          REQUIRED_SECTIONS.join(" / "),
          "引用事实必须附来源（文件路径 / commit / 实测数字 / 时间）；已有产物用路径或 URL 引用，不复制正文；严禁写入密钥。",
          "写完后先自检文件存在、非空且五段齐全；若写入失败、缺段或被截断，禁止回复 HANDOFF_READY，先补写完整。",
          "确认完整后再只回复一行：HANDOFF_READY " + file,
          `压缩时要重点保留：${state.focus}`,
        ].join("\n"),
      );
    },
  });

  // 监听交接轮次的 assistant 回复，提取 HANDOFF_READY <path> 与截断信号
  pi.on("message_end", async (event: any) => {
    const state = getState();
    if (!state.focus) return;
    const msg = event?.message;
    if (msg?.role !== "assistant") return;

    state.sawAssistantMessage = true;
    if (msg?.stopReason === "length" || msg?.finishReason === "length") {
      state.truncatedReply = true;
      return;
    }

    const text = extractAssistantText(msg);
    const parsedPath = extractHandoffReadyPath(text);
    if (parsedPath) {
      state.readyPath = parsedPath;
      state.truncatedReply = false;
    }
  });

  // 上下文占用 ≥80% 提示一次（压缩或新会话后重置）
  pi.on("agent_end", async (_event: any, ctx: any) => {
    const state = getState();
    const usage = ctx.getContextUsage?.();
    if (!usage?.percent) return;
    // 落盘一份，供外部（master 用 bash / 看板）读取；否则占用只能显示在 TUI 页脚里
    try {
      await writeFile(
        `${process.env.HOME}/.pi/agent/ctx-usage.json`,
        JSON.stringify(
          {
            tokens: usage.tokens,
            contextWindow: usage.contextWindow,
            percent: usage.percent,
            at: new Date().toISOString(),
            pid: process.pid,
          },
          null,
          1,
        ),
      );
    } catch {
      /* 落盘失败不影响告警 */
    }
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
    const state = getState();
    state.warned = false;
    clearPendingHandoff(state);
  });

  pi.on("session_compact", async (_event: any, ctx: any) => {
    const state = getState();
    state.warned = false;
    ctx.ui.setStatus("ctx", undefined);
  });

  pi.on("agent_settled", async (event: any, ctx: any) => {
    const state = getState();
    if (!state.focus) return;

    const pending = {
      focus: state.focus,
      expectedFile: state.expectedFile,
      readyPath: state.readyPath,
      sawAssistantMessage: state.sawAssistantMessage,
      truncatedReply: state.truncatedReply,
    };
    clearPendingHandoff(state);

    if (event?.aborted) {
      return; // 用户中断了，不压缩
    }

    if (pending.truncatedReply) {
      ctx.ui.notify(
        "交接回复疑似被截断（length stop），已取消压缩。请补写完整交接文件后重新执行 /handoff-compact。",
        "warning",
      );
      return;
    }

    if (pending.sawAssistantMessage && !pending.readyPath) {
      ctx.ui.notify(
        "未检测到 HANDOFF_READY <path> 回执，已取消压缩。请确认交接文件已落盘完整后重新执行 /handoff-compact。",
        "warning",
      );
      return;
    }

    const targetPath = pending.readyPath ?? pending.expectedFile ?? "";
    const validation = await validateHandoffFile(targetPath);
    if (!validation.ok) {
      ctx.ui.notify(
        `压缩已取消（压缩前检查点未通过）：${validation.reasons.join("；")}。请先补写交接文件（${targetPath || "未指定路径"}）后再压缩。`,
        "warning",
      );
      return;
    }

    ctx.compact({
      customInstructions: pending.focus,
      onComplete: () => ctx.ui.notify("交接已校验落盘，上下文已压缩", "info"),
      onError: (err: any) => ctx.ui.notify(`压缩失败：${err.message}`, "error"),
    });
  });
}
