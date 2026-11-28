# 微信文字消息 S 级信号直接入库

**日期**: 2026-05-19
**触发内容**: 用户粘贴微信文字消息（纯文本，非链接/截图）

---

## 模式识别

用户通过飞书/微信粘贴**纯文字**的投研内容，属于以下 intake 模式的变体：

| 模式 | 特征 | 处理方式 |
|------|------|---------|
| URL 类 | 链接 | 调用对应 provider 摄取 |
| 本地 .md | 已结构化文件 | 直接复制到 raw/transcripts/ |
| **微信文字** | 用户粘贴纯文本 | **直接写入 raw/transcripts/ + extracted** |

## 完整链路（本 session 实操）

### Step 1: Ingest（原始转写）

用户粘贴的文字 → 直接写入 `01_sources/raw/transcripts/transcript_{date}_{标题}.md`

```bash
# 命名规范
vim # 直接用 write_file 写入
# 路径: 01_sources/raw/transcripts/transcript_2026-05-19_AI投资逻辑切换_瓶颈交易.md
```

### Step 2: Extract（抽取笔记）

创建 extracted 笔记，包含：核心判断、瓶颈层级分析表、KPMG 验证、NVDA 财报催化剂

```bash
# 路径: 01_sources/extracted/extracted_2026-05-19_AI投资逻辑切换_瓶颈交易.md
```

### Step 3: Derive + Verify

**S 级结构性信号**的 Derive 有特殊模式：

- 推导结果不是"A股标的"，而是**新的投资逻辑主线**
- 需要判断：是否需要新建 theme 章节、是否需要新建公司卡、是否需要新建 chain
- 本次推导结果：
  - theme 已有：`01_AI算力与基础设施.md` → **追加新章节**
  - ASML 公司卡：**新增**（信号核心锚点，之前不在 KB 中）
  - AVGO 公司卡：**更新**（增加网络交换瓶颈逻辑）
  - chain：**新建** `chain_AI利润池迁移_从算力到瓶颈.md`

**Verify 对于海外公司（ASML/AVGO）的特殊处理**：
- ASML 是 NASDAQ 上市公司，不是 A 股
- Verify 用 MX/hithink **仅用于 A 股公司标的核实**
- 海外公司直接基于内容创建/更新公司卡，不需要 hithink 核实

### Step 4: Knowledge Card

**三种操作并存**（本次）：
1. **Theme 章节追加**：在 `01_AI算力与基础设施.md` 追加"投资逻辑切换"章节
2. **公司卡新增**：`ASML.md`（EUV 光刻机，信号核心锚点）
3. **公司卡更新**：`博通_AVGO.md`（增加瓶颈逻辑章节）

### Step 5: Signal

**S 级信号**（100 分）的特殊处理：
- 命名：`2026-05-19_AI投资逻辑切换_从算力到基础设施瓶颈_S级.md`
- frontmatter 必须包含：`rating: S`、`grade: S`、`expiry: YYYY-11-19`（半年后）
- S 级信号是**顶级结构性信号**，不是具体标的推荐，而是投资逻辑主线的切换

### Step 6: Chain 新建

**什么情况下需要新建 chain**：
- 投资逻辑主线发生切换（如"算力交易"→"基础设施瓶颈交易"）
- 有新的利润池迁移路径描述
- 有新的瓶颈层级分析框架

**Chain 文件标准结构**：
```yaml
---
title: chain_{主题名称}
type: chain
status: active
created: YYYY-MM-DD
source: 来源
tags: [标签]
related_themes: [相关主题]
---
# 标题

## 概述

## 迁移路径（日期更新）

## 瓶颈层级分析

## 验证条件

## 相关信号
```

### Step 7: log.md

**log.md 追加格式**（S 级信号特别标注）：
```markdown
## [YYYY-MM-DD] PROCESSED | {标题}_S级结构性信号

**Rating**: S（顶级结构性信号，100分）
**Signal Decision**: ✅ YES — S级信号，{证据类型}+{分析框架}
**知识库更新**:
| 类型 | 操作 | 文件 |
|------|------|------|
| 原始转写 | 新增 | `01_sources/raw/transcripts/...` |
| 抽取笔记 | 新增 | `01_sources/extracted/...` |
| 主题卡 | 更新 | `01_AI算力与基础设施.md` |
| 公司卡 | 新增×1 / 更新×N | `ASML.md` / `博通_AVGO.md` |
| Chain | 新增×1 | `chain_AI利润池迁移_从算力到瓶颈.md` |
| Signal | 新增×1 | `2026-05-19_AI投资逻辑切换_从算力到基础设施瓶颈_S级.md` |

**核心内容摘要**:
- {3-5条核心数据点}
```

---

## 本次入库文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `01_sources/raw/transcripts/transcript_2026-05-19_AI投资逻辑切换_瓶颈交易.md` | 新增 | 原始文字 |
| `01_sources/extracted/extracted_2026-05-19_AI投资逻辑切换_瓶颈交易.md` | 新增 | 抽取笔记 |
| `01_AI算力与基础设施.md` | 追加章节 | 新增"投资逻辑切换"章节 |
| `ASML.md` | 新增 | EUV 光刻机，信号核心锚点 |
| `博通_AVGO.md` | 更新 | 增加网络交换瓶颈逻辑 |
| `chain_AI利润池迁移_从算力到瓶颈.md` | 新增 | 利润池迁移 chain |
| `2026-05-19_AI投资逻辑切换_从算力到基础设施瓶颈_S级.md` | 新增 | S 级 Signal |

---

## 关键教训

1. **S 级信号的 Derive 结果**不一定是"A股标的"，而是**新的投资逻辑主线**
2. **海外公司（ASML/AVGO）不需要 hithink 核实**，直接基于内容创建/更新公司卡
3. **Chain 新建条件**：有新的利润池迁移路径或瓶颈层级分析框架
4. **Theme 章节追加**：当新逻辑属于已有主题时，追加章节而非新建主题卡
