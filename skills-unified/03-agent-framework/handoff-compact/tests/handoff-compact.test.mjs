import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { after, before, describe, it } from "node:test";

import registerExtension, {
  REQUIRED_SECTIONS,
  SUMMARY_MARKER_CALLOUT,
  SUMMARY_MARKER_COMMENT,
  extractHandoffReadyPath,
  validateHandoffContent,
  validateHandoffFile,
} from "../references/handoff-compact.ts";

const VALID_PLAIN_HANDOFF = [
  "## 待你拍板",
  "- 是否在下周合并 PR #220（来源：https://github.com/modeyang/modeSkills/pull/220）",
  "",
  "## 已上线",
  "- commit fd1e5a6 已合入 main",
  "",
  "## 最近实测数字",
  "- 2026-12-27 门禁测试 66/66 通过（scripts/skill_harness.py）",
  "",
  "## 已知坑",
  "- 无",
  "",
  "## 明确未做",
  "- 本机 ~/.pi/agent/extensions/handoff-compact.ts 待 PR 合并后手动同步",
].join("\n");

const VALID_MARKED_HANDOFF = [
  SUMMARY_MARKER_COMMENT,
  `${SUMMARY_MARKER_CALLOUT} 本文件为上下文压缩前的事实交接摘要，引用事实需核对来源，不得当作原始对话记录。`,
  "",
  VALID_PLAIN_HANDOFF,
].join("\n");

function createMockPi() {
  const commands = new Map();
  const handlers = new Map();
  const pi = {
    registerCommand(name, def) {
      commands.set(name, def);
    },
    on(eventName, handler) {
      const list = handlers.get(eventName) ?? [];
      list.push(handler);
      handlers.set(eventName, list);
    },
  };
  return {
    pi,
    async runCommand(name, args, ctx) {
      const cmd = commands.get(name);
      assert.ok(cmd, `command ${name} not registered`);
      return cmd.handler(args, ctx);
    },
    async emit(eventName, event, ctx) {
      for (const handler of handlers.get(eventName) ?? []) {
        await handler(event, ctx);
      }
    },
  };
}

function createMockCtx() {
  const sentMessages = [];
  const notifications = [];
  const compactCalls = [];
  const statuses = [];

  const ctx = {
    sendUserMessage(msg) {
      sentMessages.push(msg);
    },
    compact(opts) {
      compactCalls.push(opts);
      opts.onComplete?.();
    },
    reload: async () => {},
    getContextUsage: () => undefined,
    ui: {
      notify(message, level) {
        notifications.push({ message, level });
      },
      setStatus(key, value) {
        statuses.push({ key, value });
      },
    },
  };

  return { ctx, sentMessages, notifications, compactCalls, statuses };
}

describe("handoff-compact pure validation", () => {
  let tempDir;

  before(async () => {
    tempDir = await mkdtemp(join(tmpdir(), "handoff-compact-test-"));
  });

  after(async () => {
    await rm(tempDir, { recursive: true, force: true });
  });

  it("exposes the five fixed section headings and explicit summary markers", () => {
    assert.deepEqual(REQUIRED_SECTIONS, [
      "## 待你拍板",
      "## 已上线",
      "## 最近实测数字",
      "## 已知坑",
      "## 明确未做",
    ]);
    assert.equal(
      SUMMARY_MARKER_COMMENT,
      "<!-- handoff-compact: summary (not original transcript) -->",
    );
    assert.equal(SUMMARY_MARKER_CALLOUT, "> [交接摘要 · 非原始记录]");
  });

  it("extracts HANDOFF_READY path from assistant text", () => {
    assert.equal(
      extractHandoffReadyPath("HANDOFF_READY /tmp/handoff-20261227.md"),
      "/tmp/handoff-20261227.md",
    );
    assert.equal(
      extractHandoffReadyPath("已完成落盘。\nHANDOFF_READY `/tmp/a.md`\n"),
      "/tmp/a.md",
    );
    assert.equal(
      extractHandoffReadyPath("`HANDOFF_READY /tmp/b.md`"),
      "/tmp/b.md",
    );
    const prevHome = process.env.HOME;
    try {
      process.env.HOME = "/Users/demo";
      assert.equal(
        extractHandoffReadyPath("HANDOFF_READY ~/memory/handoff-20261227.md"),
        "/Users/demo/memory/handoff-20261227.md",
      );
    } finally {
      process.env.HOME = prevHome;
    }
    assert.equal(extractHandoffReadyPath("写入失败，尚未完成"), null);
  });

  it("accepts valid five-section file containing properly closed code blocks", () => {
    const withCodeBlock = [
      VALID_MARKED_HANDOFF,
      "```bash",
      "# ## 假标题不应干扰解析",
      "node --test tests/handoff-compact.test.mjs",
      "```",
    ].join("\n");
    const res = validateHandoffContent(withCodeBlock);
    assert.equal(res.ok, true);
    assert.equal(res.truncated, false);
    assert.equal(res.hasSummaryMarker, true);
  });

  it("rejects directory path as non-regular file", async () => {
    const res = await validateHandoffFile(tempDir);
    assert.equal(res.ok, false);
    assert.ok(res.reasons.some((r) => r.includes("普通文件")));
  });

  it("rejects missing file", async () => {
    const missing = join(tempDir, "does-not-exist.md");
    const res = await validateHandoffFile(missing);
    assert.equal(res.ok, false);
    assert.ok(res.reasons.some((r) => r.includes("不存在")));
  });

  it("rejects empty or whitespace-only file", async () => {
    const emptyFile = join(tempDir, "empty.md");
    await writeFile(emptyFile, "   \n\t\n", "utf8");
    const res = await validateHandoffFile(emptyFile);
    assert.equal(res.ok, false);
    assert.ok(res.reasons.some((r) => r.includes("为空")));
  });

  it("rejects file missing required sections and reports which ones", () => {
    const partial = [
      "## 待你拍板",
      "- 无",
      "## 已上线",
      "- commit abc123",
    ].join("\n");
    const res = validateHandoffContent(partial);
    assert.equal(res.ok, false);
    assert.deepEqual(res.missingSections, [
      "## 最近实测数字",
      "## 已知坑",
      "## 明确未做",
    ]);
  });

  it("rejects file with empty or placeholder-only sections", () => {
    const placeholder = [
      "## 待你拍板",
      "- ...",
      "## 已上线",
      "",
      "## 最近实测数字",
      "- 2026-12-27: 100%",
      "## 已知坑",
      "- 无",
      "## 明确未做",
      "无",
    ].join("\n");
    const res = validateHandoffContent(placeholder);
    assert.equal(res.ok, false);
    assert.deepEqual(res.emptySections, ["## 待你拍板", "## 已上线"]);
  });

  it("rejects marker-only file without the five sections", () => {
    const markerOnly = `${SUMMARY_MARKER_COMMENT}\n${SUMMARY_MARKER_CALLOUT}\n`;
    const res = validateHandoffContent(markerOnly);
    assert.equal(res.ok, false);
    assert.equal(res.hasSummaryMarker, true);
    assert.equal(res.missingSections.length, 5);
  });

  it("rejects truncated file with unclosed code fence or compression marker leak", () => {
    const unclosedFence = [
      VALID_MARKED_HANDOFF,
      "```bash",
      "python3 scripts/skill_harness.py lock check",
    ].join("\n");
    const res1 = validateHandoffContent(unclosedFence);
    assert.equal(res1.ok, false);
    assert.equal(res1.truncated, true);

    const leakedMarker = `${VALID_MARKED_HANDOFF}\n⟪HERMES-CONTEXT-COMPRESSION: 120 of 500 chars omitted.`;
    const res2 = validateHandoffContent(leakedMarker);
    assert.equal(res2.ok, false);
    assert.equal(res2.truncated, true);

    const proseTruncated = `${VALID_MARKED_HANDOFF}\n...[truncated]`;
    const res3 = validateHandoffContent(proseTruncated);
    assert.equal(res3.ok, false);
    assert.equal(res3.truncated, true);
  });

  it("ignores ## headings inside fenced code blocks", () => {
    const fakeHeadingsInCode = [
      "## 待你拍板",
      "```markdown",
      "## 已上线",
      "## 最近实测数字",
      "## 已知坑",
      "## 明确未做",
      "```",
    ].join("\n");
    const res = validateHandoffContent(fakeHeadingsInCode);
    assert.equal(res.ok, false);
    assert.equal(res.missingSections.length, 4);
  });

  it("rejects valid five-section file without explicit summary marker", async () => {
    const plainFile = join(tempDir, "valid-plain.md");
    await writeFile(plainFile, VALID_PLAIN_HANDOFF, "utf8");
    const res = await validateHandoffFile(plainFile);
    assert.equal(res.ok, false);
    assert.equal(res.hasSummaryMarker, false);
    assert.deepEqual(res.missingSections, []);
    assert.deepEqual(res.emptySections, []);
    assert.ok(
      res.reasons.some((r) => r.includes("标记")),
      `expected missing-marker reason, got: ${JSON.stringify(res.reasons)}`,
    );
  });

  it("accepts valid five-section file with explicit summary marker (both, comment-only, or callout-only)", async () => {
    const markedFile = join(tempDir, "valid-marked.md");
    await writeFile(markedFile, VALID_MARKED_HANDOFF, "utf8");
    const res = await validateHandoffFile(markedFile);
    assert.equal(res.ok, true);
    assert.equal(res.hasSummaryMarker, true);
    assert.deepEqual(res.reasons, []);

    const commentOnlyRes = validateHandoffContent(
      `${SUMMARY_MARKER_COMMENT}\n\n${VALID_PLAIN_HANDOFF}`,
    );
    assert.equal(commentOnlyRes.ok, true);
    assert.equal(commentOnlyRes.hasSummaryMarker, true);

    const calloutOnlyRes = validateHandoffContent(
      `${SUMMARY_MARKER_CALLOUT} 交接摘要\n\n${VALID_PLAIN_HANDOFF}`,
    );
    assert.equal(calloutOnlyRes.ok, true);
    assert.equal(calloutOnlyRes.hasSummaryMarker, true);
  });
});

describe("handoff-compact Pi extension checkpoint gate", () => {
  let tempDir;
  let origHome;

  before(async () => {
    tempDir = await mkdtemp(join(tmpdir(), "handoff-compact-ext-"));
    origHome = process.env.HOME;
    process.env.HOME = tempDir;
  });

  after(async () => {
    process.env.HOME = origHome;
    delete globalThis.__piHandoffCompactState;
    await rm(tempDir, { recursive: true, force: true });
  });

  it("does NOT compact when HANDOFF_READY points to a missing file", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, sentMessages, notifications, compactCalls } = createMockCtx();

    await harness.runCommand("handoff-compact", "保留测试结论", ctx);
    assert.equal(sentMessages.length, 1);
    assert.ok(sentMessages[0].includes(SUMMARY_MARKER_COMMENT));
    assert.ok(sentMessages[0].includes("禁止回复 HANDOFF_READY"));

    const missingPath = join(tempDir, "missing-handoff.md");
    await harness.emit(
      "message_end",
      { message: { role: "assistant", content: `HANDOFF_READY ${missingPath}` } },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);

    assert.equal(compactCalls.length, 0);
    assert.ok(
      notifications.some((n) => n.level === "warning" && n.message.includes("不存在")),
    );
  });

  it("does NOT compact when handoff file is empty or missing sections", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, notifications, compactCalls } = createMockCtx();

    const incompleteFile = join(tempDir, "incomplete.md");
    await writeFile(incompleteFile, "## 待你拍板\n- 无\n", "utf8");

    await harness.runCommand("handoff-compact", "", ctx);
    await harness.emit(
      "message_end",
      {
        message: {
          role: "assistant",
          content: [{ type: "text", text: `HANDOFF_READY ${incompleteFile}` }],
        },
      },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);

    assert.equal(compactCalls.length, 0);
    assert.ok(
      notifications.some(
        (n) => n.level === "warning" && n.message.includes("## 已上线"),
      ),
    );
  });

  it("does NOT compact when assistant reply omits HANDOFF_READY or stops on length", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, notifications, compactCalls } = createMockCtx();

    const validFile = join(tempDir, "valid-but-no-receipt.md");
    await writeFile(validFile, VALID_MARKED_HANDOFF, "utf8");

    // Case A: assistant replies without HANDOFF_READY
    await harness.runCommand("handoff-compact", "保留重点A", ctx);
    await harness.emit(
      "message_end",
      { message: { role: "assistant", content: "写入中途失败，暂未完成。" } },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);
    assert.equal(compactCalls.length, 0);
    assert.ok(
      notifications.some(
        (n) => n.level === "warning" && n.message.includes("HANDOFF_READY"),
      ),
    );

    // Case B: assistant reply truncated (stopReason=length)
    notifications.length = 0;
    await harness.runCommand("handoff-compact", "保留重点B", ctx);
    await harness.emit(
      "message_end",
      {
        message: {
          role: "assistant",
          stopReason: "length",
          content: `HANDOFF_READY ${validFile}`,
        },
      },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);
    assert.equal(compactCalls.length, 0);
    assert.ok(
      notifications.some((n) => n.level === "warning" && n.message.includes("截断")),
    );
  });

  it("does NOT compact when HANDOFF_READY points to a five-section file missing explicit summary marker", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, notifications, compactCalls } = createMockCtx();

    const plainFile = join(tempDir, "unmarked-five-section.md");
    await writeFile(plainFile, VALID_PLAIN_HANDOFF, "utf8");

    await harness.runCommand("handoff-compact", "保留 PR #220 证据", ctx);
    await harness.emit(
      "message_end",
      { message: { role: "assistant", content: `HANDOFF_READY ${plainFile}` } },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);

    assert.equal(compactCalls.length, 0);
    assert.ok(
      notifications.some((n) => n.level === "warning" && n.message.includes("标记")),
      `expected missing-marker warning, got: ${JSON.stringify(notifications)}`,
    );
  });

  it("compacts normally when HANDOFF_READY points to a valid five-section file with explicit summary marker", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, notifications, compactCalls } = createMockCtx();

    // Marked five-section file with custom focus
    const markedFile1 = join(tempDir, "valid-marked-ext-1.md");
    await writeFile(markedFile1, VALID_MARKED_HANDOFF, "utf8");
    await harness.runCommand("handoff-compact", "保留 PR #220 证据", ctx);
    await harness.emit(
      "message_end",
      { message: { role: "assistant", content: `HANDOFF_READY ${markedFile1}` } },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);

    assert.equal(compactCalls.length, 1);
    assert.equal(compactCalls[0].customInstructions, "保留 PR #220 证据");
    assert.ok(notifications.some((n) => n.level === "info"));

    // Marked five-section file with default focus
    const markedFile2 = join(tempDir, "valid-marked-ext-2.md");
    await writeFile(markedFile2, VALID_MARKED_HANDOFF, "utf8");
    await harness.runCommand("handoff-compact", "", ctx);
    await harness.emit(
      "message_end",
      { message: { role: "assistant", content: `HANDOFF_READY ${markedFile2}` } },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: false }, ctx);

    assert.equal(compactCalls.length, 2);
    assert.equal(
      compactCalls[1].customInstructions,
      "保留未决事项、实测数字、待决策清单与关键路径",
    );
  });

  it("skips compaction silently when event.aborted is true", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, notifications, compactCalls } = createMockCtx();

    const markedFile = join(tempDir, "valid-aborted.md");
    await writeFile(markedFile, VALID_MARKED_HANDOFF, "utf8");
    await harness.runCommand("handoff-compact", "保留重点", ctx);
    await harness.emit(
      "message_end",
      { message: { role: "assistant", content: `HANDOFF_READY ${markedFile}` } },
      ctx,
    );
    await harness.emit("agent_settled", { aborted: true }, ctx);

    assert.equal(compactCalls.length, 0);
    assert.equal(notifications.length, 0);
  });

  it("does NOT compact when settled without HANDOFF_READY even if a valid handoff file already exists at expected path", async () => {
    delete globalThis.__piHandoffCompactState;
    const harness = createMockPi();
    registerExtension(harness.pi);
    const { ctx, sentMessages, notifications, compactCalls } = createMockCtx();

    await harness.runCommand("handoff-compact", "无回执不得回退旧文件", ctx);
    assert.equal(sentMessages.length, 1);

    const pathMatch = sentMessages[0].match(/把本次会话写成交接文件：([^\n]+)/);
    assert.ok(pathMatch, "expected handoff path in command prompt");
    const expectedPath = pathMatch[1].trim();
    assert.ok(
      expectedPath.startsWith(tempDir),
      `expected path inside tempDir (${tempDir}), got: ${expectedPath}`,
    );

    // Pre-populate a valid today's handoff file at expectedPath
    await mkdir(dirname(expectedPath), { recursive: true });
    await writeFile(expectedPath, VALID_MARKED_HANDOFF, "utf8");
    const preCheck = await validateHandoffFile(expectedPath);
    assert.equal(preCheck.ok, true);

    // Settle with NO message_end / NO HANDOFF_READY receipt -> must NOT compact
    await harness.emit("agent_settled", { aborted: false }, ctx);
    assert.equal(compactCalls.length, 0);
    assert.ok(
      notifications.some(
        (n) => n.level === "warning" && n.message.includes("HANDOFF_READY"),
      ),
      `expected missing-receipt warning, got: ${JSON.stringify(notifications)}`,
    );
  });
});
