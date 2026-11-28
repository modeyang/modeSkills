# Feishu Push in Cron Mode — Updated 2026-05-13

**Date**: 2026-05-11 (written), 2026-05-12 (updated), 2026-05-13 (clarified delivery mechanics)

## Two Delivery Mechanisms

### 1. ACP sendMessage (still blocked in cron)
- Used for: **individual Signal push** (B+/A- tier) in interactive sessions
- Status: ❌ `sendMessage not available` in non-interactive/cron contexts
- Note: `feishu-message-sending` skill uses ACP sendMessage — same limitation applies

### 2. Cron deliver=feishu:modeClub (now active)
- Used for: **batch processing report** (entire job output)
- Status: ✅ Entire job output delivered as Feishu message
- Format: whatever the agent writes as final output — **must be Feishu-compatible**

## How Cron Output Delivery Actually Works

When invoked as a scheduled cron job with `DELIVER=feishu`:
1. The agent writes its final report as a direct response (no explicit send_message call needed)
2. The system automatically routes that response to the configured destination (modeClub)
3. **ACP sendMessage is NOT called** — delivery is handled by the cron infrastructure

**What this means for the agent running in cron mode:**
- Do NOT call `send_message` (it will fail with `sendMessage not available`)
- Instead, write the complete Feishu-formatted report as your final response
- The cron infrastructure delivers it automatically
- Signal files are written to KB as normal (pushed=false, updated later in interactive session if needed)

**Cron vs Interactive distinction:**
- **Interactive session**: agent can call ACP sendMessage directly → B+/A- signals pushed immediately
- **Cron job**: agent writes report as response → cron infrastructure delivers → individual Signal push deferred

## Feishu Markdown Format Rule (CRITICAL for batch reports)

**飞书不支持 `|---|` 表格语法，渲染为纯文本。**

cron deliver=feishu 任务必须在输出末尾使用飞书兼容格式：

格式模板：
**处理量**
- 扫描范围：xxx
- 已处理：N张新图片

**评级分布**
- A-：N 个 ✅ 新建
- B+：N 个 ✅ 新建
- B：N 个 ❌ 不入库Signal

**知识库更新**
- extracted：N 个
- source_index：N 个
- 公司卡更新：N 个
- 主题卡更新：N 个
- Signal 新建：N 个

**Signal 列表**
• Signal标题1（A-）：核心内容
• Signal标题2（B+）：核心内容

## Practical Implications

- 每日图片OCR提取 cron：B+/A- Signal 不单独推送，但 batch 报告会自动送达 modeClub
- 财经博主抖音监控 cron：同上
- Signal 文件 pushed=false，在交互式会话中手动更新或推送

## Recommendation

OCR cron job deliver is `feishu:modeClub`。确保 agent 输出的报告使用飞书兼容 Markdown（无 pipe 表格）。Individual Signal Feishu push 仍需在交互式会话中完成。
