---
created: 2026-06-06
title: A 级结构化投资文章完整入库工作流（10公司 + 8 赛道 + 16 Q&A 模式）
case: 微信公众号「大猫每日信息」《特斯拉机器人交流纪要》2026-06-06
---

# A 级结构化投资文章完整入库工作流

## 适用场景

当入库内容满足以下**全部 4 个条件**时，按本工作流处理：

| 条件 | 判定标准 | 案例 |
|------|----------|------|
| 1. 内容结构化 | 含 Q&A 列表 / 赛道分项 / 标的列表 | 16 个 Q&A |
| 2. 覆盖多标的 | ≥ 8 家公司 | 10 家 |
| 3. 覆盖多环节 | ≥ 5 个独立细分赛道 | 8 大零部件 |
| 4. 给出硬数据 | 含定量 ASP / 产能 / 排产 / 时间表 | ASP 15000 元、100万谐波、Q3 1000+、Q4 3000-5000台 |

**典型来源**：
- 公众号深度纪要（产业调研/电话会议/产业链拆解）
- 卖方深度报告的精简版
- KOL 主题长文（≥ 3000 字 + 多 Q&A 格式）

**典型反例**（走普通 workflow）：
- 抖音短视频（无论长短）→ 走 B+ 流程
- 单一公司分析 → 走公司卡 patch 流程
- 行情复盘 → 走 C 级快速流程

## 与普通 investrag-workflow 的差异

普通 7 步流程适合通用内容。本 A 级工作流是它的**子集 + 强化**：

| 维度 | 普通流程 | A 级结构化文章 |
|------|----------|----------------|
| 评级 | 自动判定 | **手动锁定 A**（结构化内容本身就是 A 级证据） |
| 标的确认 | Derive + Verify | **文章直接点名**（跳过 Derive），但仍需 Verify |
| Signal 数量 | 1 篇内容 1 个 Signal | **1 篇内容 1 个聚合 Signal**（强相关内容不拆） |
| 公司卡 | 看是否有提及 | **10 家公司全部 patch**（含已有/新建两种） |
| 主题卡 | 视情况 | **必建 1-2 个**（主题 + 产业链） |
| 产业链卡 | 视情况 | **必建 1 个 chain 卡**（最容易被忽略但价值最高） |
| 五维分析 | 必做派生 subagent | **A 级结构化内容不重复做五维**（文章本身就是高质量分析） |
| log 记录 | 简略 | **完整含 10 公司核实 + 8 赛道清单** |

## 完整 8 步流程

### Step 1: 抓取 raw transcript

**首选**：uv weixin-article CLI 或 opencli web read

**如果失败**（uv 工具 dylib 错误 / 微信反爬）：
- **fallback 1**：浏览器 console 抽取 `js_content` 区域
  - `document.querySelectorAll('#js_content p')` → 逐个 innerText
  - 记录 content_source: browser_console_fallback
- **fallback 2**：直接 urllib 抓 HTML 后 Python HTMLParser 解析
  - 详见 `references/weixin-article-js-verify-wall-20260518.md`

**⚠️ 微信文章去重**：前端渲染 bug 可能让 Q&A 出现两次，必须去重保留一份。检测：grep 文章正文相同 Q 编号出现 2 次 → 删除第二份。

**文件命名**：`raw/transcripts/YYYY-MM-DD_transcript_{平台}_{标题}_{作者}.md`

### Step 2: 写入 extracted 笔记（核心步骤）

**frontmatter 必含字段**：

```yaml
---
memory_id: extracted_YYYY-MM-DD_{平台}_{标题}_{作者}
memory_type: extracted
title: {标题}
source_url: {原文URL}
source_platform: 微信公众号
source_author: {作者}
extracted_date: YYYY-MM-DD
content_source: {uv weixin-article | browser_console_fallback | urllib_fallback}
rating: A
grade: A
time_window: {2026 Q3 - 2027}
framework_refs: []
evidence_refs:
  - ../raw/transcripts/{transcript文件名}
mentioned_companies:
  - name: {公司名（hithink核实后）}
    code: {代码.SH/SZ}
    sector: {行业}
    tier: T1 | T2 | T3
    role: {一句话配套角色}
    asp: {ASP数值或null}
tags: [...]
---
```

**结构化章节（8 段）**：

1. **评级与时间窗口** — 评级 / 时间窗口 / 来源 / 抓取方式
2. **N 大零部件赛道格局**（或主题拆解）— 每个赛道一节
3. **10 家公司分级** — Tier 1/2/3 + 每家核心配套数据
4. **V3 排产时间线**（或类似定量时间表）
5. **核心投资逻辑** — 短期 + 中长期 + 预期差
6. **风险点** — 6+ 条分类风险
7. **与已有证据的衔接** — 与历史文章/公司的关联
8. **mentioned_companies 结构化字段**（YAML block）

### Step 3: Signal 创建（聚合模式）

**文件名**：`signals/YYYY-MM-DD_{标题}_{评级}.md`
**A 级必含字段**：
- `memory_id: signal_YYYY-MM-DD_{title}`
- `memory_type: signal`
- `title: {title}`
- `grade: A` / `rating: A`
- `status: active`
- `validity_period: 6-12个月`
- `time_window: {具体时间窗口}`
- `sectors: [...]`
- `tags: [...]`
- `source: {平台+作者+日期}`
- `source_url: {URL}`
- `extracted_ref: ../01_sources/extracted/{extracted文件名}`
- `transcript_ref: ../01_sources/raw/transcripts/{transcript文件名}`
- `chain_ref: ./chains/chain_{title}.md`（如有）
- `companies: {tier1/tier2/tier3 分层}`

**Signal 核心结构**（与 extracted 不重复）：
1. 评级与时间窗口
2. **Signal 核心论点** — 3-4 个论点（每个含表格/数据）
3. **关键 Triggers** — 事件驱动节点表
4. **预期差**（vs 市场认知）— 6 维表格
5. **核心标的与赛道分级**
6. **风险点** — 6+ 条
7. **验证条件 Checklist** — 7+ 个具体可验证项
8. **关联证据** — 与 extracted/chain/transcript 的双向链接

**Signal vs Extracted 边界**：
- **extracted** = 内容本身的结构化摘录（含 Q&A 全部内容）
- **Signal** = 投资观点 + Triggers + 预期差 + 验证清单（独立于 raw content）

**禁止内容重复**：Signal 不要全文照抄 extracted 的 Q&A。Q&A 在 extracted 里，Signal 只引用关键数据点。

### Step 4: 产业链卡（chains/）

**最容易遗漏的步骤，但 A 级必须建**。

**文件**：`03_memory/chains/chain_{主题名}.md`

**结构**：
1. 概览（含排产时间线 ASCII 图）
2. **8 大零部件赛道**（每节含：技术规格 + 头部配套表 + 关键数据 + 协同配套）
3. **V3 排产时间线**（独立一节，带 ASCII flow）
4. **ASP 与产能数据汇总**（一表汇总所有硬数据）
5. **PPA 协议签署规则总结**（或类似元规则）
6. **投资逻辑总结**（短期/中长期/预期差）
7. **关联信号**（指向 Signal + Extracted + Transcript）

**frontmatter**：
- `memory_id: chain_{title}`
- `memory_type: chain`
- `title: {title}`
- `framework_refs: []`
- `evidence_refs: [4-5 个核心 extracted 路径]`

### Step 5: 主题卡（themes/）

**2 张主题卡**：
1. **品牌主题卡**：`theme_{主题名}.md`（例：`theme_特斯拉机器人.md`）
   - 核心判断 + 时间线 + 8 赛道 + 标的分级 + Triggers + 风险
2. **结构拆解卡**：`{主题细分}_{细分名}.md`（例：`optimus_V3_产业链.md`）
   - 产业链结构（ASCII tree）+ PPA 规则 + 排产时间线

**差异**：品牌主题卡 = 投资视角；结构卡 = 产业链视角。两者互补。

### Step 6: 公司卡 patch（10 家公司）

**两种 patch 模式**：

| 公司卡状态 | 模式 | 关键陷阱 |
|-----------|------|----------|
| **已存在** | patch YAML frontmatter 追加 evidence_refs + sources + tags + updated | 见下"patch YAML 陷阱" |
| **不存在** | write_file 新建 | 5 段最小结构 |

**patch 5 家已存在公司卡的统一模式**：
1. 用 patch 增加 1 条 evidence_refs 条目（必须含日期 + 简短描述）
2. 同步追加 tags（"Optimus V3"、"Tier1" 等）
3. 更新 `updated:` 字段到 YYYY-MM-DD
4. 增加"## 特斯拉机器人 V3 配套（YYYY-MM-DD）"正文章节（如原文较短则追加）
5. 末尾追加"## Evidence Refs"和"## 相关主题"章节

**⚠️ patch YAML 关键陷阱**（2026-06-06 实测）：
- 已有卡的 YAML 格式可能不一致（flow sequence `[a, b]` vs block `- a\n- b`）
- 用 patch 替换数组起始行 + 全部内容时，**新增条目会被插入 frontmatter 中部而非末尾**
- **正确做法**：用 `read_file` 不带 limit 全量读取 → patch 精确**单行 value 替换** → 立即 `read_file(limit=25)` 验证 frontmatter 闭合

**新建公司卡的 frontmatter 必含字段**：
```yaml
---
code: '{6位数字}'
created: 'YYYY-MM-DD'
evidence_refs:
  - 01_sources/extracted/{extracted文件名} [YYYY-MM-DD]
    {核心配套内容摘要}
industry: {行业}
name: {公司名}
sources:
  - {来源}_{作者}_YYYY-MM-DD [YYYY-MM-DD] {核心内容}
tags:
- 机器人
- ...
updated: 'YYYY-MM-DD'
---
```

### Step 7: Verify 10 家公司（hithink 批量）

**必须**：用 `hithink-basicinfo-query` 的 cli.py 批量核实 10 家公司（见同名 skill）。

**关键陷阱**（2026-06-06 实测）：
- hithink 返回 code_count > 0 ≠ 核实通过，**必须比对股票简称**与目标公司是否一致
- **公司简称 vs 行业称呼**陷阱：博主原文写"恒力液压"（行业习惯），hithink 返回"恒立液压"（公司官方简称 601100.SH）— **公司卡命名以 hithink 核实后的官方简称为准**
- "日盈电子" A 股上市确认 = 603286.SH（核实时容易误以为非上市）
- 已上市确认后，公司卡 `code: '603286'` 用 6 位数字（不含 .SH/.SZ 后缀）

**Verify 决策矩阵**（详见 `hithink-basicinfo-query`）：
- code_count=0 / 完全无关 / 一字之差 / 完全一致
- 名称一字之差时检查行业是否一致
- 二次验证：hithink-market-query 查公司主营对比原文

### Step 8: log.md 记录

**追加格式**（统一模板）：

```markdown

### 微信公众号入库：{标题}（{作者}）{评级}完整
- 文章链接：{URL}
- 评级：A
- 主题：{主题1} / {主题2} / {主题3}
- 来源：{平台} + {N}个Q&A
- 抓取方式：{content_source}
- 完整覆盖：{N}大赛道 + {M}家公司
- 核心标的（{M}家）：
  - Tier 1：{公司1}({代码})、{公司2}({代码})、...
  - Tier 2：{公司1}({代码})、...
  - Tier 3：{公司1}({代码})、...
- 关键数据：{3-5个硬数据点}
- 时间窗口：{具体窗口}
- 预期差：{一句话}
- 公司核实：{M}/{M} 全部 hithink 核实通过
- 备注：{特殊处理点}
- 文件清单：
  - raw transcript: ...
  - extracted: ...
  - Signal: ...
  - 产业链: ...
  - 主题卡: ...
  - 公司卡: {N} 家 patch + {M} 家新增
```

**注意**：用 `cat >> log.md` 追加（不 prepend），保持时间倒序的最新条目在底部。
（主 investrag-workflow 提到 prepend，但本 A 级批量入库是**当日新事件链**的最后一条，append 是正确的。）

## 与五维分析的关系

**A 级结构化内容通常不重复做五维分析**：

| 内容类型 | 五维分析 |
|----------|---------|
| 抖音短内容 B+ 提及公司 | ✅ 必做 |
| A 级结构化文章（10 家公司） | ❌ 跳过（文章本身已含五维数据） |
| 卖方深度报告 | ❌ 跳过（报告本身就是五维） |

**判定原则**：原文是否已经含「天花板/商业模式/竞争格局/产业链/宏观」五维中**至少 4 维**？是 → 跳过五维；否 → 派生 subagent 补做。

## 与 portfolio 的衔接

A 级内容创建完成后，**触发 portfolio-signal-bridge 的扫描**：

```bash
# 假设已有持仓表 latest-holdings.json
python3 ~/.hermes/skills/investment/portfolio-signal-bridge/scripts/scan.py \
  --signal 03_memory/signals/2026-06-06_特斯拉机器人V3产业链纪要_A级.md
```

如果持仓中含 10 家公司任意一家，自动生成"持仓异动 → Signal 触发"通知。

## 完整文件清单（10 家公司案例）

参考本次 2026-06-06 特斯拉机器人交流纪要入库：

| 类型 | 数量 | 路径模板 |
|------|------|----------|
| raw transcript | 1 | `01_sources/raw/transcripts/YYYY-MM-DD_transcript_{平台}_{标题}_{作者}.md` |
| extracted | 1 | `01_sources/extracted/YYYY-MM-DD_extracted_{平台}_{标题}_{作者}.md` |
| Signal | 1 | `03_memory/signals/YYYY-MM-DD_{标题}_{评级}.md` |
| Chain 产业链 | 1 | `03_memory/chains/chain_{主题名}.md` |
| Theme 主题卡 | 2 | `02_knowledge/themes/theme_{主题}.md` + `02_knowledge/themes/{主题细分}_{细分名}.md` |
| Company 公司卡 | 10 (5 patch + 5 new) | `02_knowledge/companies/{code}_{name}.md` |
| log.md | 1 append | `log.md` 末尾追加 ~25 行 |

**总计**：15 个文件，~5-10 分钟主会话可完成（无需 subagent）。

## 性能与时间预期

- Step 1 抓取：10s (uv) / 60s (浏览器 console fallback) / 5s (urllib)
- Step 2 extracted：30s (write_file)
- Step 3 Signal：30s
- Step 4 Chain：30s
- Step 5 Theme 2 个：60s
- Step 6 Company 10 个：120s (5 patch + 5 new)
- Step 7 Verify 10 公司：30s (hithink batch)
- Step 8 log.md：10s

**总计**：5-7 分钟（10 家公司模式）。

## 与现有 reference 的关系

不重复以下已有 reference：
- `weixin-article-urllib-fallback-20260513.md` — urllib 抓取细节
- `weixin-article-js-verify-wall-20260518.md` — 浏览器 console 抽取细节
- `multi-theme-article-split-20260525.md` — 多主题文章拆分（本工作流是单主题强聚合的反例）
- `multi-company-card-patch-20260523.md` — 多公司卡 patch 通用方法
- `missing-company-cards-discovery-20260519.md` — 缺失公司卡检测

**本 reference 的独占价值**：
- A 级判定 4 条件（首次显式定义）
- A 级 Signal vs Extracted 边界规则
- A 级不重做五维的判定原则
- 5 patch + 5 new 公司卡的具体 YAML 模式
- industry-name vs official-name 公司简称陷阱
