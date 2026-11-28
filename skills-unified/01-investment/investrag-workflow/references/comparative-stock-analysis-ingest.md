# 横向个股对比入库规范

适用场景：用户要求把两个或多个投资标的的横向对比、竞争格局、替代关系、强弱排序保存到 INVESTRAG。

## 目标

不要只保存一份报告到 `INVESTMENT/`。INVESTMENT 是分析产物目录；INVESTRAG 是可检索、可复用的投资知识库。横向对比必须沉淀为：

1. extracted 对比卡：保存可复用结论。
2. source_index：记录本次入库路径和关联对象。
3. company 卡：每个相关公司都要追加相对优势/短板/交易状态/跟踪指标。
4. theme/chain 卡：若对比强化或修正了产业链理解，必须追加主题层结论。

## 推荐路径

```text
INVESTRAG/01_sources/extracted/YYYY-MM-DD_标的A_vs_标的B_投资横向对比.md
INVESTRAG/01_sources/source_index/YYYY-MM-DD_标的A_vs_标的B_投资横向对比.md
INVESTRAG/02_knowledge/companies/<code>_<name>.md
INVESTRAG/02_knowledge/themes/theme_*.md
INVESTRAG/02_knowledge/chains/chain_*.md
```

若原始完整报告已保存到 `INVESTMENT/YYYY-MM-DD/...`，在 extracted/source_index/company/theme 中保留 `source_report` 或“完整报告”链接。

## extracted 对比卡 frontmatter 示例

```yaml
---
title: 标的A vs 标的B：投资横向对比
created: YYYY-MM-DD
updated: YYYY-MM-DD
type: extracted
source_type: analysis
rating: B+
tags: [横向对比, 行业主题, 关键材料/产品]
related_companies:
  - 300811_铂科新材
  - 688786_悦安新材
related_themes:
  - theme_AI服务器电源链_软磁铁氧体
source_report: INVESTMENT/YYYY-MM-DD/个股对比/标的A_vs_标的B_投资横向对比.md
---
```

## extracted 正文结构

```markdown
# 标的A vs 标的B：投资横向对比

## 核心结论
- A = ...
- B = ...
- 中期确定性：...
- 短线右侧强度：...

## 横向对比
| 维度 | A | B | 判断 |
|---|---|---|---|

## A投资要点
- 相对优势
- 相对短板
- 关键验证指标

## B投资要点
- 相对优势
- 相对短板
- 关键验证指标

## 投资分层
- 核心跟踪：...
- 弹性跟踪：...
- 当前买点：...

## 跟踪指标
```

## company 卡追加小节模板

```markdown
---

## YYYY-MM-DD 横向对比：标的A vs 标的B

- source: `01_sources/extracted/YYYY-MM-DD_标的A_vs_标的B_投资横向对比.md`
- 完整报告：`INVESTMENT/YYYY-MM-DD/.../标的A_vs_标的B_投资横向对比.md`
- 核心判断：...
- 相对优势：...
- 相对短板：...
- 交易状态：...
- 投资定位：...
```

## source_index 模板

```markdown
---
title: 标的A vs 标的B：投资横向对比
created: YYYY-MM-DD
updated: YYYY-MM-DD
type: source_index
source_type: user_requested_analysis
status: ingested
rating: B+
---

# 标的A vs 标的B：投资横向对比

## 入库文件
- Extracted：`01_sources/extracted/...md`
- 公司卡A：`02_knowledge/companies/...md`
- 公司卡B：`02_knowledge/companies/...md`
- 主题卡：`02_knowledge/themes/...md`
- 原投资报告：`INVESTMENT/...md`

## 核心索引
一句话概括最重要的投资判断。
```

## 关键坑

- 不要只把内容写到主题卡；用户说“保存到投资知识库”时，company 卡也必须更新。
- 不要只更新被问到的一家公司；横向对比涉及的每个公司都要落一条相对定位。
- 不要把完整长报告原样复制到 company 卡；company 卡只保存可复用摘要和链接。
- 如果已存在公司卡，优先 patch 追加小节；不要创建重复公司文件。
- 如果没有相关 theme/chain，先不强行新建狭窄主题；可只在 company + extracted + source_index 入库，并在后续主题明确时再关联。
