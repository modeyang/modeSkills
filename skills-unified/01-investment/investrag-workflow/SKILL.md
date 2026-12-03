---
name: investrag-workflow
description: INVESTRAG KB 处理层。从 raw transcript 到知识更新的全链路：内容评级→标的 Derive→Verify→extracted→KB卡片更新→Signal创建→log。Intake 委托给 investrag-source-ingest。
tags: [wiki, knowledge-base, investrag, workflow]
version: 6.0
created: '2026-04-10'
updated: '2026-07-03'
---

# INVESTRAG Workflow（KB 处理层）

`investrag-workflow` 负责从 raw transcript 到知识更新的全链路 KB 处理。Intake（转写/抓取/OCR）委托给 `investrag-source-ingest`。

```
investrag-source-ingest（Intake）  →  investrag-workflow（KB 处理，本技能）
 URL → raw_path + metadata             raw_path → 评级 → Derive → Verify → KB卡 → Signal → log
```

## When To Use

1. 已有 raw transcript，需执行完整 KB 流程
2. 用户发 URL 要入库：先 `investrag-source-ingest` intake，再本技能 KB 处理
3. 横向对比结论沉淀到 INVESTRAG
4. 更新/新建 KB 知识卡

> ⚠️ 只需下载/转写 → 直接用 `investrag-source-ingest`，不触发本技能。

## 核心工作流（7 步 Gate）

```
Step 0: Intake（委托 investrag-source-ingest）
   → raw_path + metadata
Step 1: **Gate** 内容评级 → 评级决定后续路径
Step 2: **Exhaust** Derive 标的 → 三层全遍历
Step 3: **Anchor** Verify 代码 → 每个标的必须有可验证代码
Step 4: **Record** 写 extracted + source_index
Step 5: **Patch** 更新 KB 卡片 → 识别全部受影响卡片
Step 6: **Decide** Signal 创建 → YES/NO 必须有理有据
Step 7: **Push** 飞书 + log
```

### Step 1: Gate 内容评级

> 📋 评级标准详见 `references/rating-criteria.md`

**完成标准**：
- [ ] 已阅读全文（非摘要、非标题）
- [ ] 已对照评级定义表给出评级
- [ ] 评级理由已写（≥1 句，含具体证据）
- [ ] 若 B+ 级以上，已标注"需走全流程"
- [ ] 若来源含**卖方目标价/目标市值**，已做隐含 PE 校准（见下）

> 🔢 **卖方目标价校准纪律（2026-09-20 新增）**：卖方给出目标价/目标市值时，必须用一致预期反推隐含估值，禁止直接引用卖方结论。
> 做法：`westock-data consensus <前缀代码>` 取近 3 年 EPS/净利 → 用目标市值 ÷ 各年净利 = 隐含 PE → 与当前 PE、行业中枢对比。
> 输出必须包含一句判定，例如"490 亿目标市值隐含 2028E PE 仍约 216x，无法由一致预期盈利支撑 → 按期权/情绪定价理解"。
> 典型触发：目标市值 > 当前市值 2 倍、或隐含 PE > 行业中枢 3 倍。

### Step 2: Exhaust Derive A 股标的

> 📋 标的分层详见 `references/tier-classification.md`

**完成标准**：
- [ ] 三层过滤全部遍历（直接点名 → 对标映射 → 行业逻辑）
- [ ] 每层结果已写入 extracted 的 derived_tickers 字段
- [ ] T3 候选已标注"❓待核实"
- [ ] 没有遗漏明显标的（对照原文复查一次）

### Step 3: Anchor Verify 公司代码

**完成标准**：
- [ ] 每个 T1/T2 标的已有代码
- [ ] 代码来源已记录（hithink / KB / web_search）
- [ ] 核实失败标的已标记"降级 T3"或"跳过"，含理由
- [ ] 未因 API 超时跳过核实（API 失败 → 用 KB 交叉验证）

### Step 4: Record 写 extracted + source_index

**完成标准**：
- [ ] extracted 文件已写入，frontmatter 完整（title/source/date/type/rating/tags）
- [ ] derived_tickers 字段已填充
- [ ] source_index 已更新（或确认无需更新）
- [ ] 文件路径在 INVESTRAG 根目录下（非 agent_knb 或 workspace）

### Step 5: Patch 更新 KB 卡片

**完成标准**：
- [ ] 已识别所有受影响的卡片（company/theme/chain，对照 derived_tickers 全量检查）
- [ ] 每个受影响卡片已 patch（或确认"无需更新"并记录原因）
- [ ] frontmatter 完整性已验证（yaml.dump 后用 grep -c 验证关键字段行数）
- [ ] 公司卡 code+name 一致性已验证

### Step 6: Decide Signal 创建

> 📋 决策矩阵详见 `references/signal-decision-matrix.md`

**完成标准**：
- [ ] Signal 决策已执行（YES/NO，含理由）
- [ ] 若 YES：文件已写入、frontmatter 字段齐全（rating/tickers/time_window/differentiation）
- [ ] 若 NO：原因已记录在 extracted 文件中
- [ ] 若同主题已有 Signal：differentiation_from_history 已填写
- [ ] evidence_refs 全部指向存在的文件（os.path.exists 验证）
- [ ] 文件名格式正确（2026-MM-DD 开头）

### Step 7: Push 飞书 + log

> 📋 飞书推送规则：Signal=YES 且 rating≥B+ 时**必须发送**。Signal=NO 或 rating≤B 时跳过。
> 交互式会话用 `lark-cli im +messages-send --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a"`。cron 写 final response。
> ⚠️ `--content` **必须是合法 JSON**，纯文本会报 `--content is not valid JSON`。正确写法：先写 `/tmp/xx.json` 内容为 `{"text": "<消息正文>"}`，再 `--content "$(cat /tmp/xx.json)"`（正文里的换行用 JSON 转义，勿用 `--text` 兜底）。
> ⚠️ 飞书不支持表格，用列表格式。

**完成标准**：
- [ ] 若 Signal=YES 且 rating≥B+：飞书已发送（含标题/评级/标的/逻辑/差异化/风险）
- [ ] 若 Signal=NO 或 rating≤B：已确认跳过（非"忘记发"）
- [ ] log.md 已 prepend 新条目（倒序位置正确）
- [ ] log 条目包含：评级、去重判断、KB 更新清单、Signal 决策
- [ ] `00_meta/token_usage.jsonl` 已追加（每步一行 + total 行）

### Token 用量追踪

> 📋 格式详见 `references/token-tracking.md`

估算公式：`est_tokens ≈ written_kb × 500 + read_kb × 300 + tools × 400`

每步完成后追加一行 JSONL 到 `INVESTRAG/00_meta/token_usage.jsonl`。聚合：`python3 scripts/token_report.py`。

### Subagent 规则

> 📋 详见 `references/subagent-rules.md`

阻塞步骤（转写/OCR/大模型分析）→ 独立 subagent。快速步骤 → 主会话。禁止单 subagent 跑全链路。

> 📁 路径规范见 gotchas.md #9, #25, #34。唯一正确根路径：`/Users/yanggenxing/INVESTRAG/`。

## ⚠️ 常见陷阱速查

> 完整清单见 `gotchas.md`（35 条，按编号索引）。下表仅列高频陷阱。

| # | 陷阱 | 速查 |
|---|------|------|
| 2 | patch 前必须全量读取 | offset/limit 读取后 patch → frontmatter 损坏 |
| 3 | YAML frontmatter patch | 不能替换含数组起止行的整个 block |
| 4 | Subagent 假性完成 | status=completed ≠ 文件存在，必须独立验证 |
| 6 | ASR/OCR 公司名错读 | 每个公司名必须 hithink/KB 核实后再用 |
| 8 | 同公司名多个 KB 卡 | grep 公司简称，命中多个必须全 patch |
| 9 | Verify 必须在 Derive 后 | 未核实公司不能写入 Signal 标的 |
| 11 | Signal 文件名 regex | 文件名以 `2026-MM-DD` 开头，不是 `signal_2026` |
| 12 | Source Index 缺失 | OCR 产物不自动生成 source_index，必须手动补建 |
| 14 | yaml.dump 折行导致假阴 | 用 `grep -c` 验证而非 `'in'` 操作符 |
| 15 | tesseract OCR 替代 mmx | mmx 已不可用，默认用 `tesseract -l chi_sim+eng --psm 6` |

## 抖音长视频处理经验

对于抖音博主发布的**10分钟以上完整产业链深度分析**：

- **评级判断**：逻辑清晰+数据详实+覆盖全产业链 → 直接评为 **A级**
- **KB 操作**：如果主题卡不存在，必须新建主题卡
- **Signal 创建**：A级内容 + 差异化逻辑 → 必须创建 Signal
- **流程要求**：走满 7 步全流程，不跳过任何步骤
- **log 更新**：必须 prepend 到 log.md 头部，保持倒序

## Runtime Entry

```bash
# 两步组合
python ~/.hermes/skills/investment/investrag-source-ingest/scripts/ingest.py \
  --source "URL" --source-hint douyin

cd ~/.hermes/skills/investment/investrag-workflow && python3 scripts/run_workflow.py run --source-type extracted --source-uri /path/to/extracted.md --rating A
```

## 手建正式 Signal 推送入口（push_signal.py）

已手工写好、位于正式 signals 目录顶层的 Signal（`type` 可省略，或为 `signal` / `投资信号`），用这个入口过同一套推送门禁：

```bash
python3 scripts/harness/adapters/push_signal.py \
  03_memory/signals/2026-12-02_主题.md --dry-run          # 影子判定，绝不外发
python3 scripts/harness/adapters/push_signal.py \
  03_memory/signals/2026-12-02_主题.md --require-push     # 必须真发才 rc=0
```

- **边界**：只接受 `$INVESTRAG_KB_ROOT/03_memory/signals` 顶层现存 `.md`；相对路径以 KB 根为基准；`_archive` / `_machine` 等子目录、链接逃逸一律拒绝。frontmatter 可以没有 `type`，或写 `type: signal` / `type: 投资信号`；只显式拒绝 `readme` / `committee_analysis` 等已知非信号类型（rc=2）。
- **评级**：是否存在沿用 pusher 的 `signal_tier > rating > grade` 解析（`build_signal_context`，不复制第二套规则）；三者都缺失直接 input_error（rc=2），B/C/D 仍交给门禁否决（rc=0，`pushed: false`）。
- **复用**：runtime 解析、评级准入、Signal 锁内重读、frontmatter/sidecar 持久化、审计日志全部走现行 `feishu_signal_pusher`；入口只在 runtime 下建独占临时 run 目录并写 `step5_signal.json`，退出即回收。
- **幂等**：`pushed: true` 正式模式跳过；历史 `veto`/`defer` 且 `pushed: false` 可重跑并产生新的 `decision_id`；同 Signal 并发/成功后复跑由 Signal 锁重读保证不重复外发。
- **强制干跑**：`--dry-run` 显式传给 pusher，不读取、不改写配置；坏配置仍 rc=1，但只写审计，不落 frontmatter/sidecar/step6、零外发。干跑**不获取 Signal 锁**，因此不与正式推送串行化；并发干跑出现重复审计行可接受。
- **输出与退出码**：stdout 单个 JSON，字段含 `verdict`（业务判定：干跑时为影子结论）、`shadow_verdict`（门禁业务结论）、`final_verdict`（本次实际生效动作）、`pushed`（真实外发结果）、`reason`、`decision_id`、`decision_log`、`manual_verify`、`dry_run`。`decision_id` 按本次唯一 `run_id` 从审计日志精确定位，不取最后一行。**干跑时 `final_verdict=allow` 只代表未启用拦截，不代表已外发；以 `pushed` 为准。** 业务 `veto`/`defer`/skip 默认 rc=0；输入/坏配置/执行或审计错误非零；`--require-push` 未真发非零。
- **fail_closed 后的处理（不增加清除开关）**：坏配置或行情不可得时，正式运行会把 Signal 落为 `price_status: gray` + `price_status_source: fail_closed`。修好配置后交给 `gray_adjudicator.py` 走 T+1 裁决；若确认是字段误写，则人工核对并修正 frontmatter 三态字段，再重跑门禁。入口不提供“清除 fail_closed”开关，也不在干跑时改这些字段。
- **送达语义**：`send_failed:*` 视为明确未送达，可重跑；飞书已受理但 `pushed` 写回失败、或拿不到 pusher 结构化结果时，输出 `manual_verify: true` 提示人工核验收据，入口不自动重发。
- **未覆盖**：本入口不补正式 workflow 的 `SIGNAL` 命令缺口，也不改变 FinAgent 显式 `NO` 的跳过决策；它只服务已手建的合规正式信号。

## 手动补全流程（当自动化脚本提示命令未配置时）

当 harness 脚本运行提示 `verify-command-not-configured` / `knowledge-command-not-configured` 时，手动执行后续步骤：

1. **检查主题卡是否存在**：`cd /Users/yanggenxing/INVESTRAG/02_knowledge/themes && ls | grep -i 主题关键词`
2. **更新已有主题卡**：补充产业链结构、完整公司列表、最新竞争逻辑，更新 `updated` 日期和 `sources` 列表，修正所有公司链接
3. **创建投资信号**：A级内容 + 差异化观点 → 必须创建 Signal，路径 `03_memory/signals/YYYY-MM-DD_主题名称.md`，frontmatter 必须包含 `title/date/rating/source/tickers/time_window/differentiation/evidence_refs`
4. **修正 log.md**：将自动生成的 SKIPPED 条目替换为实际操作记录（KB更新 + Signal创建）

**触发条件**：
- 抖音深度行业分析视频（逻辑完整覆盖产业链）
- 内容评级A级
- 已有主题卡需要更新

## Notes

1. 本技能是 KB 处理层。Intake 委托 `investrag-source-ingest`
2. 公司卡命名：`{股票代码}_{公司简称}.md`（code-first）
3. 新增 company 必须走评估流程（已存在/值得创建/待评估/仅提及）

## References

> 📑 完整索引见 `references/INDEX.md`（按步骤/平台/问题三维索引）。

业务入口与 deep-dive 按主题索引：

- **Intake 委托**：`../investrag-source-ingest/SKILL.md`（11 种 provider）
- **陷阱全集**：`gotchas.md`（按编号索引）、`runbooks.md`
- **决策表**：`references/rating-criteria.md`、`references/signal-decision-matrix.md`、`references/tier-classification.md`、`references/subagent-rules.md`
- **Derive 方法论**：`references/article-to-stock-derivation-20260513.md`、`references/derive-without-named-tickers-3tier-candidate-mapping-20260605.md`
- **公司卡操作**：`references/code-anchored-company-card-patch-20260608.md`、`references/company-card-code-name-consistency-20260611.md`
- **Signal 规范**：`references/signal-differentiation-20260605.md`、`references/same-day-same-topic-signal-integration-20260531.md`
- **OCR 工具**：`references/ocr-tool-alternatives.md`、`references/ocr-to-signal-pipeline.md`
- **平台流程**：`references/wechat-article-intake-20260510.md`、`references/xueqiu-article-trim-and-naming-20260605.md`、`references/x-twitter-article-opencli-extraction-20260601.md`、`references/douyin-stock-theme-confirmation-ingest.md`
- **批量处理**：`references/batch-pending-signal-aggregation-20260621.md`、`references/cron-mode-batch-processing-20260602.md`
- **A 级长文**：`references/a-level-structured-article-workflow-20260606.md`
- **横向对比**：`references/comparative-stock-analysis-ingest.md`
- **KB 运维**：`references/investrag-frontmatter-conventions-20260510.md`
